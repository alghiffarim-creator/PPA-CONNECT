"""Offline extraction only. Run on a trusted host with a private, encrypted disk."""
import argparse
import pyvips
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
        if not entry['original']:
            # Restore the compact pixels in the format expected by the old key and MIME.
            data = archive.read(entry['webp'])
            photo = pyvips.Image.webpload_buffer(data)
            suffix = target.suffix.lower()
            with target.open('xb') as output:
                if suffix=='.webp':
                    output.write(data)
                elif suffix in ('.jpg','.jpeg'):
                    output.write(photo.jpegsave_buffer(Q=90))
                elif suffix in ('.gif','.png'):
                    output.write(photo.write_to_buffer(suffix))
                else:
                    raise ValueError('unknown photo extension')
            continue
        with target.open('xb') as output:
            for ref in entry['original']:
                output.write(archive.read(ref))
        if entry.get('webp'):
            small = destination/'previews'/(key+'.webp')
            small.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            with small.open('xb') as output:
                output.write(archive.read(entry['webp']))
    if index.get('missing_photos'):
        (destination/'MISSING_PHOTOS').write_text('\n'.join(index['missing_photos']))
        raise RuntimeError('Partial archive. Check MISSING_PHOTOS before restoring.')
    (destination/'COMPLETE').touch(exist_ok=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('slot',help='UTC YYYYMMDD-00 or YYYYMMDD-12, optional -before and -kb')
    parser.add_argument('output',type=Path)
    parser.add_argument('--recovery',action='store_true',help='Read from the secondary bucket')
    args = parser.parse_args()
    if not re.fullmatch(r'\d{8}-(00|12)(-before)?(-kb)?',args.slot):
        parser.error('Invalid backup slot')
    os.umask(0o077)
    cipher = Fernet(os.environ['PPA_BACKUP_KEY'])
    extract(backup.recovery_store(cipher) if args.recovery else backup.Archive(storage.s3_client(),cipher),
            backup.INDEX+args.slot+'.fernet', args.output)
