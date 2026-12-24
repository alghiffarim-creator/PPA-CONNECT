"""Offline extraction only. Run on a trusted host with a private, encrypted disk."""
import argparse
import os
from pathlib import Path
import re

from cryptography.fernet import Fernet
from . import cloud_backup as backup, storage


def extract(archive, name, destination):
    index = archive.manifest(name)
    destination.mkdir(mode=0o700,exist_ok=False)
    with (destination/'postgres.dump').open('xb') as output:
        for ref in index['db']:
            output.write(archive.read(ref))
    for key,entry in index['files'].items():
        if not re.fullmatch(r'(attachments|company|news|moments|profiles)/[A-Za-z0-9][A-Za-z0-9._-]{0,79}',key):
            raise ValueError('invalid media key')
        target = destination/'media'/key
        target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with target.open('xb') as output:
            for ref in entry['original']:
                output.write(archive.read(ref))
        if entry.get('webp'):
            small = destination/'previews'/(key+'.webp')
            small.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with small.open('xb') as output:
                output.write(archive.read(entry['webp']))
    (destination/'COMPLETE').touch(exist_ok=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('slot',help='UTC YYYYMMDD-00 or YYYYMMDD-12, optional -before')
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r'\d{8}-(00|12)(-before)?',args.slot):
        parser.error('Invalid backup slot')
    os.umask(0o077)
    extract(backup.Archive(storage.s3_client(),Fernet(os.environ['PPA_BACKUP_KEY'])),
            backup.INDEX+args.slot+'.fernet', args.output)
