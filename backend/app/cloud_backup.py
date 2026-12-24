"""Private PostgreSQL snapshots. Only encrypted archives leave the app."""
import logging
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from cryptography.fernet import Fernet
from . import storage

PREFIX = 'private-db/v1/'
LIMIT = 16 * 1024 * 1024
state = 'disabled'
log = logging.getLogger('uvicorn.error')


def dump(url):
    env = dict(PGHOST=url.host, PGPORT=str(url.port or 5432), PGDATABASE=url.database,
               PGUSER=url.username, PGPASSWORD=url.password, PGSSLMODE=url.query['sslmode'],
               PGCONNECT_TIMEOUT='10', PGOPTIONS='-c default_transaction_read_only=on',
               PATH=os.environ['PATH'])
    if url.query.get('sslrootcert'):
        env['PGSSLROOTCERT'] = url.query['sslrootcert']
    with subprocess.Popen(['pg_dump','-Fc','-w','--lock-wait-timeout=10s'],
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        timer = threading.Timer(180, proc.kill)
        timer.start()
        try:
            data = proc.stdout.read(LIMIT + 1)
            if len(data) > LIMIT or proc.wait() or not data.startswith(b'PGDMP'):
                raise RuntimeError('dump')
            return data
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def verify(cipher, blob):
    plain = cipher.decrypt(blob)
    listing = subprocess.run(['pg_restore','--list'], input=plain, capture_output=True,
                             timeout=60, check=True, env={'PATH':os.environ['PATH']}).stdout
    if not all(b'TABLE DATA public '+name+b' ' in listing for name in (b'users',b'messages',b'attachments')):
        raise RuntimeError('archive')


def snapshot(url, cipher, client, now):
    stamp = datetime.fromtimestamp(now, timezone.utc)
    name = PREFIX + stamp.strftime('%Y%m%d') + ('-00' if stamp.hour < 12 else '-12') + '.dump.fernet'
    bucket = storage.BUCKET
    exists = client.list_objects_v2(Bucket=bucket, Prefix=name, MaxKeys=1)
    if not any(item['Key']==name for item in exists.get('Contents', [])):
        blob = cipher.encrypt(dump(url))
        verify(cipher, blob)
        client.put_object(Bucket=bucket, Key=name, Body=blob, ContentType='application/octet-stream')
        del blob
    response = client.get_object(Bucket=bucket, Key=name)
    try:
        verify(cipher, response['Body'].read(2 * LIMIT))
    finally:
        response['Body'].close()
    # Prune only this job's authenticated, expired archives after a verified copy.
    for item in client.list_objects_v2(Bucket=bucket,Prefix=PREFIX).get('Contents', []):
        key = item['Key']
        if key != name and key.startswith(PREFIX) and key.endswith('.dump.fernet') and now-item['LastModified'].timestamp()>7*86400:
            old = client.get_object(Bucket=bucket,Key=key)
            try:
                cipher.extract_timestamp(old['Body'].read(2 * LIMIT))
            finally:
                old['Body'].close()
            client.delete_object(Bucket=bucket, Key=key)


def worker(url):
    global state
    cipher = Fernet(os.environ['PPA_BACKUP_KEY'])
    while True:
        try:
            start = time.time()
            snapshot(url, cipher, storage.s3_client(), start)
            state = 'verified'
            log.info('PPA database archive verified')
            time.sleep(max(1, (int(start // 43200)+1)*43200 - time.time()))
        except Exception as exc:
            state = 'retry'
            log.error('PPA backup failed (%s), retry in 15 minutes', type(exc).__name__)
            time.sleep(900)


def start(url):
    global state
    if os.getenv('PPA_BACKUP_KEY') and storage.S3_MODE and url.get_backend_name()=='postgresql':
        state = 'pending'
        threading.Thread(target=worker,args=(url,),daemon=True).start()
