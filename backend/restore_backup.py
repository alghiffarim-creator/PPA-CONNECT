"""Offline decrypt-to-NEW-file only; never overwrite a live database."""
from pathlib import Path
from getpass import getpass
import argparse, sqlite3, tempfile, os, shutil
from contextlib import closing
from app.enterprise import decrypt_backup, BACKUP_MAX

def main():
    p=argparse.ArgumentParser(description='Verify and decrypt a V2.9 SQLite backup to a new file.')
    p.add_argument('backup',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    if a.output.exists():p.error('Output already exists. Choose a NEW file. Never use the live database.')
    if not a.backup.is_file() or a.backup.stat().st_size>BACKUP_MAX+128:p.error('Invalid backup size or path.')
    phrase=getpass('Backup passphrase: ')
    try:data=decrypt_backup(a.backup.read_bytes(),phrase)
    except Exception:p.error('Decryption failed: wrong passphrase or corrupt backup.')
    if not data.startswith(b'SQLite format 3\x00'):p.error('Backup is not a SQLite database.')
    # Verify the authenticated snapshot before publishing; no overwrite.
    fd,temp=tempfile.mkstemp(suffix='.db')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
        with closing(sqlite3.connect(temp)) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':p.error('SQLite integrity check failed.')
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'login_sessions' in tables:db.execute('UPDATE login_sessions SET revoked=1')
            if 'push_devices' in tables:db.execute('DELETE FROM push_devices')
            db.commit()
        out=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(out,'wb') as dst,open(temp,'rb') as src:shutil.copyfileobj(src,dst)
        print('OK. Decrypted to a NEW file:',a.output)
    finally:Path(temp).unlink(missing_ok=True)
if __name__=='__main__':main()
