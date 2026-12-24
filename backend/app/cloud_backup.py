"""Streaming PostgreSQL + immutable private media, authenticated before publication."""
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy import text

from . import storage, media_crypto
from .encrypt_history import migrate

ROOT = 'private-db/v2/'
INDEX = ROOT+'snapshots/'
PARTS = ROOT+'parts/'
CHUNK = 700_000
PHOTO_TYPES = {'.jpeg','.jpg','.webp','.png','.gif'}
state = history = media = recovery = 'disabled'
last_verified = 0
log = logging.getLogger('uvicorn.error')


def fresh():
    return bool(last_verified and -60 <= time.time()-last_verified <= 13*3600)


def dump(url, snapshot_id):
    env = dict(PGHOST=url.host, PGPORT=str(url.port or 5432), PGDATABASE=url.database,
               PGUSER=url.username, PGPASSWORD=url.password, PGSSLMODE=url.query['sslmode'],
               PGCONNECT_TIMEOUT='10', PGOPTIONS='-c default_transaction_read_only=on',
               PATH=os.environ['PATH'])
    if url.query.get('sslrootcert'):
        env['PGSSLROOTCERT'] = url.query['sslrootcert']
    args = ['pg_dump','-Fc','-w','--lock-wait-timeout=10s','--snapshot='+snapshot_id]
    with subprocess.Popen(args,env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(1800, proc.kill)
        timer.start()
        try:
            while data := proc.stdout.read(CHUNK):
                yield data
            if proc.wait():
                raise RuntimeError('dump failed')
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def verify_dump(parts):
    # Parse the complete custom archive, including its data streams, without executing SQL.
    with subprocess.Popen(['pg_restore','--exit-on-error','--file=/dev/null'],stdin=subprocess.PIPE,
                          stderr=subprocess.DEVNULL,env={'PATH':os.environ['PATH']}) as proc:
        try:
            for data in parts:
                proc.stdin.write(data)
            proc.stdin.close()
            if proc.wait(timeout=90):
                raise RuntimeError('unreadable archive')
        finally:
            if proc.poll() is None:
                proc.kill()


def sources(conn):
    rows = conn.execute(text("""
        SELECT 'attachments/', storage_key FROM attachments
        UNION ALL SELECT 'attachments/', file_key FROM sealed_events
        UNION ALL SELECT 'company/', storage_key FROM company_files
        UNION ALL SELECT 'news/', storage_key FROM workspace_news
        UNION ALL SELECT 'moments/', storage_key FROM workspace_moments
        UNION ALL SELECT 'profiles/', substr(avatar,8) FROM profile_extras WHERE avatar LIKE 'object:%'
        UNION ALL SELECT 'profiles/', substr(cover,8) FROM profile_extras WHERE cover LIKE 'object:%'
    """))
    return sorted({prefix+key for prefix,key in rows if key})


class PhotoUnavailable(ValueError):
    pass


def compact(raw):
    try:
        result = subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('photo_copy.py'))],
                                input=raw,capture_output=True,timeout=15,env={},check=True)
        return result.stdout
    except (OSError,subprocess.SubprocessError):
        return b''


def references(index):
    yield from index['db']
    for entry in index['files'].values():
        yield from entry['original']
        if entry.get('webp'):
            yield entry['webp']


class Archive:
    def __init__(self, client, cipher):
        self.s3 = client
        self.cipher = cipher
        self.bucket = storage.BUCKET

    def listing(self, prefix):
        for page in self.s3.get_paginator('list_objects_v2').paginate(Bucket=self.bucket,Prefix=prefix):
            yield from page.get('Contents',[])

    def get(self, name, limit):
        body = self.s3.get_object(Bucket=self.bucket,Key=name)['Body']
        try:
            value = body.read(limit+1)
            if not value or len(value)>limit:
                raise ValueError('object size')
            return value
        finally:
            body.close()

    def put(self, name, data):
        self.s3.put_object(Bucket=self.bucket, Key=name, Body=data, ContentType='application/octet-stream')

    def part(self, data):
        if not 0 < len(data) <= CHUNK:
            raise ValueError('chunk size')
        blob = self.cipher.encrypt(data)
        digest = hashlib.sha256(blob).hexdigest()
        self.put(PARTS+digest,blob)
        return digest

    def read(self, digest):
        if not re.fullmatch('[0-9a-f]{64}',digest):
            raise ValueError('invalid reference')
        blob = self.get(PARTS+digest,999999)
        if hashlib.sha256(blob).hexdigest()!=digest:
            raise ValueError('incorrect part')
        return self.cipher.decrypt(blob)

    def manifest(self, name):
        data = json.loads(self.cipher.decrypt(self.get(name,32*1024**2)))
        if data['name']!=name or not data['db']:
            raise ValueError('incorrect index')
        return data

    def media_bytes(self, key):
        raw = self.get(key, storage.LIMIT + media_crypto.OVERHEAD)
        return media_crypto.unpack(key, raw, storage.LIMIT)

    def file(self, key, prior=None):
        if not re.fullmatch(r'(attachments|company|news|moments|profiles)/[A-Za-z0-9][A-Za-z0-9._-]{0,79}',key):
            raise ValueError('invalid media key')
        photo = Path(key).suffix.lower() in PHOTO_TYPES
        if prior and (not photo or prior.get('kind')=='animation'):
            return prior
        if photo:
            # Reuse the previous thumbnail, dropping every reference to full resolution.
            if prior and prior.get('webp'):
                return {'original':[], 'webp':prior['webp']}
            raw = self.media_bytes(key)
            small = compact(raw)
            if small != b'ANIMATED':
                if not (12 < len(small) <= 650_000 and small[:4]==b'RIFF' and small[8:12]==b'WEBP'):
                    raise PhotoUnavailable('photo conversion failed')
                return {'original':[], 'webp':self.part(small)}
            if prior:
                return dict(prior,kind='animation')
        else:
            raw = self.media_bytes(key)
        return {'kind':'animation' if photo else 'file',
                'original':[self.part(raw[i:i+CHUNK]) for i in range(0,len(raw),CHUNK)]}

    def verify(self, index):
        verify_dump(self.read(digest) for digest in index['db'])
        for entry in index['files'].values():
            for digest in entry['original']:
                self.read(digest)
            if entry.get('webp'):
                small = self.read(entry['webp'])
                if not (12 < len(small) <= 650_000 and small[:4]==b'RIFF' and small[8:12]==b'WEBP'):
                    raise ValueError('invalid photo')
            elif not entry['original']:
                raise ValueError('missing media')

    def snapshot(self, engine, name):
        names = sorted((item['Key'] for item in self.listing(INDEX)), key=lambda n:n.removesuffix('.fernet'))
        if name in names:
            saved = self.manifest(name)
            self.verify(saved)
            return not saved.get('missing_photos')
        previous = self.manifest(names[-1])['files'] if names else {}
        with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn:
            conn.execute(text('SET TRANSACTION READ ONLY'))
            snap = conn.scalar(text('SELECT pg_export_snapshot()'))
            keys = sources(conn)
            db = [self.part(block) for block in dump(engine.url,snap)]
        if not db:
            raise RuntimeError('empty dump')
        files, missing = {}, []
        for key in keys:
            try:
                files[key] = self.file(key, previous.get(key))
            except PhotoUnavailable:
                # A malformed upload must not prevent other media or DB recovery.
                missing.append(key)
        index = dict(name=name,db=db,files=files,missing_photos=missing,created=int(time.time()))
        self.verify(index)
        self.put(name,self.cipher.encrypt(json.dumps(index,separators=(',',':')).encode()))
        if self.manifest(name)!=index:
            raise ValueError('index verification failed')
        return not missing

    def prune(self, now, current):
        # The caller holds the database advisory lock. Keep all shared parts still in use.
        live = set()
        expired = []
        for item in self.listing(INDEX):
            key = item['Key']
            index = self.manifest(key)
            if key!=current and now-item['LastModified'].timestamp()>7*86400:
                expired.append(key)
            else:
                live.update(references(index))
        if not live:
            return
        for key in expired:
            self.s3.delete_object(Bucket=self.bucket,Key=key)
        for item in self.listing(PARTS):
            digest = item['Key'][len(PARTS):]
            if (re.fullmatch('[0-9a-f]{64}',digest) and digest not in live
                    and now-item['LastModified'].timestamp()>7*86400):
                self.s3.delete_object(Bucket=self.bucket,Key=item['Key'])
        for item in self.listing('private-db/v1/'):
            key = item['Key']
            if re.fullmatch(r'private-db/v1/\d{8}-(00|12)\.dump\.fernet',key) and now-item['LastModified'].timestamp()>7*86400:
                self.cipher.extract_timestamp(self.get(key,24*1024**2))
                self.s3.delete_object(Bucket=self.bucket,Key=key)


def recovery_store(cipher):
    import boto3
    from botocore.config import Config
    def setting(key):
        return os.environ['PPA_RECOVERY_'+key]
    endpoint = setting('ENDPOINT').rstrip('/')
    if endpoint != 'https://t3.storageapi.dev':
        raise ValueError('Unexpected recovery endpoint')
    client = boto3.client('s3',endpoint_url=endpoint,region_name=setting('REGION'),
        aws_access_key_id=setting('ACCESS_KEY_ID'),aws_secret_access_key=setting('SECRET_ACCESS_KEY'),
        config=Config(signature_version='s3v4',s3={'addressing_style':'virtual'},
            request_checksum_calculation='when_required',response_checksum_validation='when_required',
            connect_timeout=5,read_timeout=25,retries={'total_max_attempts':2}))
    destination = Archive(client,cipher)
    destination.bucket = setting('BUCKET')
    return destination


def replicate(source, destination, current, now):
    # Copy only ciphertext. No active files or database secrets are sent to the mirror.
    index = source.manifest(current)
    existing = {row['Key'] for row in destination.listing(PARTS)}
    for part in set(references(index)):
        if not re.fullmatch('[0-9a-f]{64}',part):
            raise ValueError('invalid reference')
        key = PARTS+part
        if key not in existing:
            destination.put(key, source.get(key,999999))
    destination.verify(index)
    destination.put(current,source.get(current,32*1024**2))
    if destination.manifest(current)!=index:
        raise RuntimeError('incomplete replica')
    destination.prune(now,current)


def run(engine,tables,archive,now,check_history=True):
    global history,media,state,recovery,last_verified
    stamp = datetime.fromtimestamp(now, timezone.utc)
    slot = INDEX+stamp.strftime('%Y%m%d')+('-00' if stamp.hour<12 else '-12')
    with engine.begin() as guard:
        if not guard.scalar(text('SELECT pg_try_advisory_xact_lock(774319028)')):
            raise RuntimeError('backup already running')
        if check_history:
            history = 'checking'
            if any(migrate(engine,tables).values()):
                history = 'protecting'
                if not archive.snapshot(engine,slot+'-before-kb.fernet'):
                    raise RuntimeError('incomplete migration checkpoint')
                history = 'migrating'
                migrate(engine,tables,True)
                if any(migrate(engine,tables).values()):
                    raise RuntimeError('history incomplete')
            history = 'verified'
        current = slot+'-kb.fernet'
        complete = archive.snapshot(engine,current)
        media = 'verified' if complete else 'partial'
        state = 'verified'
        # Rechecking an old slot after a restart must not reset its age.
        last_verified = archive.manifest(current).get('created',int(now//43200)*43200)
        archive.prune(now,current)
        if os.getenv('PPA_RECOVERY_BUCKET'):
            recovery = 'copying'
            try:
                replicate(archive,recovery_store(archive.cipher),current,now)
                recovery = media
            except Exception as exc:
                recovery = 'retry'
                log.error('PPA mirror failed (%s)',type(exc).__name__)


def worker(engine,tables):
    global state,media
    while True:
        try:
            now = time.time()
            archive = Archive(storage.s3_client(),Fernet(os.environ['PPA_BACKUP_KEY']))
            run(engine,tables,archive,now,history!='verified')
            log.info('PPA database verified, media status %s',media)
            delay = max(1,(int(now//43200)+1)*43200-time.time())
            time.sleep(min(delay,900) if recovery=='retry' else delay)
        except Exception as exc:
            state = media = 'retry'
            log.error('PPA backup failed (%s), retry in 15 minutes',type(exc).__name__)
            time.sleep(900)


def start(engine,tables):
    global state,history,media
    if os.getenv('PPA_BACKUP_KEY') and storage.S3_MODE and engine.url.get_backend_name()=='postgresql':
        state = media = history = 'pending'
        threading.Thread(target=worker,args=(engine,tables),daemon=True).start()
