"""Exercise real PostgreSQL dump and restore on a disposable Unix socket only."""
import io
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text, URL
import pyvips
from app import cloud_backup as backup, media_crypto, restore_archive


def drill(root):
    os.environ['PPA_CHAT_KEYS'] = Fernet.generate_key().decode()
    bindir = Path(subprocess.check_output(['pg_config','--bindir'], text=True).strip())
    os.environ['PATH'] = str(bindir)+':'+os.environ['PATH']
    db = root/'db'
    def run(*cmd):
        subprocess.run(cmd, check=True, timeout=90, cwd=root)
    run('initdb','-D',db,'-U','drill','-A','trust','--locale=C','-E','UTF8')
    run('pg_ctl','-D',db,'-l',root/'postgres.log','-o',f"-h '' -k {root}",'-w','start')
    try:
        def engine(name):
            return create_engine(URL.create('postgresql+psycopg',username='drill',
                password='dummy',host=str(root),database=name,query={'sslmode':'disable'}))
        src = engine('postgres')
        with src.begin() as conn:
            conn.execute(text("CREATE TABLE drill(id integer PRIMARY KEY, message text)"))
            conn.execute(text("INSERT INTO drill VALUES(1,'synthetic')"))
        client = Mock()
        blobs = {}
        client.get_paginator.return_value.paginate.return_value = []
        client.put_object.side_effect = lambda **kw: blobs.update({kw['Key']:kw['Body']})
        client.get_object.side_effect = lambda **kw: {'Body':io.BytesIO(blobs[kw['Key']])}
        archive = backup.Archive(client,Fernet(Fernet.generate_key()))
        photo = pyvips.Image.black(2400,1800,bands=3).pngsave_buffer()
        files = {'attachments/a.png':photo, 'company/b.txt':b'sample'}
        for key, value in files.items():
            blobs[key] = media_crypto.seal(key,value)
        name = backup.INDEX+'drill'
        with patch.object(backup,'sources',return_value=list(files)):
            if not archive.snapshot(src,name):
                raise RuntimeError('Incomplete snapshot')
        image = archive.manifest(name)['files']['attachments/a.png']
        if image['original'] or not 0 < len(archive.read(image['webp'])) <= 650_000:
            raise RuntimeError('Expected compact photo only')
        if media_crypto.unpack('attachments/a.png',blobs['attachments/a.png'],len(photo)) != photo:
            raise RuntimeError('Chat original changed')
        out = root/'restored'
        restore_archive.extract(archive,name,out)
        if not (out/'COMPLETE').is_file():
            raise RuntimeError('Missing restore marker')
        for key in files:
            restored = (out/'media'/key).read_bytes()
            resealed = media_crypto.seal(key,restored)
            if media_crypto.unpack(key,resealed,len(restored)) != restored:
                raise RuntimeError('Unable to reopen restored attachment')
        run('createdb','-h',root,'-U','drill','restored')
        run('pg_restore','-h',root,'-U','drill','-d','restored','--exit-on-error',out/'postgres.dump')
        with engine('restored').connect() as conn:
            if conn.scalar(text('SELECT message FROM drill WHERE id=1')) != 'synthetic':
                raise RuntimeError('Row missing')
        if (out/'media/company/b.txt').read_bytes() != b'sample' or pyvips.Image.new_from_file(str(out/'media/attachments/a.png')).width != 1600:
            raise RuntimeError('Invalid media')
        print('PASS: restored row, document and compact photo')
    finally:
        run('pg_ctl','-D',db,'-m','fast','-w','stop')


if __name__ == '__main__':
    for name in list(os.environ):
        if name.startswith('PG'):
            os.environ.pop(name)
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        drill(Path(tmp))
