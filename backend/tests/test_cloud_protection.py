import io
import unittest
from unittest.mock import Mock, patch
from cryptography.fernet import Fernet
from fastapi import HTTPException
from app import cloud_backup as backup, compact_av as av


class CloudProtection(unittest.TestCase):
    def setUp(self):
        self.objects = {}
        client = Mock()
        client.put_object.side_effect = lambda **kw: self.objects.update({kw['Key']:kw['Body']})
        client.get_object.side_effect = lambda **kw: {'Body':io.BytesIO(self.objects[kw['Key']])}
        client.get_paginator.return_value.paginate.side_effect = lambda **kw: [
            {'Contents':[{'Key':k} for k in self.objects if k.startswith(kw['Prefix'])]}]
        self.archive = backup.Archive(client,Fernet(Fernet.generate_key()))

    def test_verified_slot_and_no_cleartext(self):
        engine = Mock()
        engine.connect.return_value.execution_options.return_value = unittest.mock.MagicMock()
        name = backup.INDEX+'slot'
        with patch.object(backup,'dump',return_value=[b'PGDMP-example']) as dump, \
                patch.object(backup,'sources',return_value=[]), \
                patch.object(backup,'verify_dump',side_effect=lambda parts: list(parts)) as verify:
            self.archive.snapshot(engine,name)
            self.archive.snapshot(engine,name)
            dump.assert_called_once()
            self.assertEqual(verify.call_count,2)
            self.assertFalse(any(b'PGDMP' in v for v in self.objects.values()))
            ref = self.archive.manifest(name)['db'][0]
            self.assertEqual(self.archive.read(ref),b'PGDMP-example')
            self.objects[backup.PARTS+ref] = b'corrupt'
            with self.assertRaises(ValueError):
                self.archive.snapshot(engine,name)

    def test_exact_original_and_small_copy(self):
        import os
        from PIL import Image
        out = io.BytesIO()
        Image.frombytes('RGB',(900,900),os.urandom(900*900*3)).save(out,'PNG')
        self.objects['attachments/photo.png'] = out.getvalue()
        entry = self.archive.file('attachments/photo.png')
        self.assertEqual(b''.join(self.archive.read(k) for k in entry['original']),out.getvalue())
        self.assertLess(len(self.archive.read(entry['webp'])),700000)
        self.assertTrue(all(len(v)<1000000 for k,v in self.objects.items() if k.startswith(backup.PARTS)))

    def test_offline_extraction(self):
        import tempfile
        from pathlib import Path
        from app.restore_archive import extract
        a = self.archive
        entry = {'original':[a.part(b'first'),a.part(b'second')],'webp':a.part(b'small')}
        index = {'db':[a.part(b'pg')],'files':{'attachments/test.png':entry}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(a,'manifest',return_value=index):
            folder = Path(tmp)/'restore'
            extract(a,'slot',folder)
            self.assertTrue((folder/'COMPLETE').exists())
            self.assertEqual((folder/'media/attachments/test.png').read_bytes(),b'firstsecond')
            self.assertEqual((folder/'previews/attachments/test.png.webp').read_bytes(),b'small')
            with self.assertRaises(FileExistsError):
                extract(a,'slot',folder)

    def test_failed_backup_prevents_migration(self):
        engine = unittest.mock.MagicMock()
        archive = Mock()
        archive.snapshot.side_effect = IOError()
        with patch.object(backup,'migrate',return_value={'messages':3}) as migrate:
            with self.assertRaises(IOError):
                backup.run(engine,[],archive,1800000000)
            migrate.assert_called_once_with(engine,[])

    def test_cache_and_expiry(self):
        with patch.object(av,'profile',Mock()), patch.object(av,'stamp',av.time.time()), \
                patch.object(av,'clean',{}), patch.object(av,'run_scan') as scan:
            av.scan(b'private')
            av.scan(b'private')
            scan.assert_called_once()
            scan.side_effect = HTTPException(400)
            for _ in range(2):
                with self.assertRaises(HTTPException):
                    av.scan(b'blocked')
            self.assertEqual(scan.call_count,3)
            with patch.object(av,'stamp',0), self.assertRaises(HTTPException):
                av.scan(b'private')
