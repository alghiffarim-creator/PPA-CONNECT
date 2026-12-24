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

    def test_snapshot_age_survives_restart(self):
        with patch.object(backup,'last_verified',100000):
            with patch.object(backup.time,'time',return_value=100000+12*3600):
                self.assertTrue(backup.fresh())
            with patch.object(backup.time,'time',return_value=100000+14*3600):
                self.assertFalse(backup.fresh())

    def test_backup_formats(self):
        from pyvips import Image
        source=Image.black(1280,720,bands=3)
        for suffix in ('.gif','.jpg','.png','.webp'):
            data=backup.compact(source.write_to_buffer(suffix))
            self.assertEqual(Image.webpload_buffer(data).width,1280)
            self.assertLessEqual(len(data),650000)
        self.assertEqual(backup.compact(b'invalid'),b'')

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

    def test_compact_only_and_live_original(self):
        import os
        from pyvips import Image
        out = io.BytesIO()
        out.write(Image.new_from_memory(os.urandom(900*900*3),900,900,3,'uchar').pngsave_buffer())
        self.objects['attachments/photo.png'] = out.getvalue()
        entry = self.archive.file('attachments/photo.png')
        self.assertEqual(entry['original'],[])
        self.assertEqual(self.objects['attachments/photo.png'],out.getvalue())
        self.assertEqual(len([k for k in self.objects if k.startswith(backup.PARTS)]),1)
        old = dict(entry,original=['legacy-full-part'])
        reused = self.archive.file('attachments/photo.png',old)
        self.assertEqual(list(backup.references({'db':[], 'files':{'photo':reused}})),[entry['webp']])
        self.assertLess(len(self.archive.read(entry['webp'])),650001)
        self.assertTrue(all(len(v)<1000000 for k,v in self.objects.items() if k.startswith(backup.PARTS)))

    def test_small_photo_and_restored_mime(self):
        from pyvips import Image
        from app.restore_archive import extract
        import tempfile
        from pathlib import Path
        out = io.BytesIO()
        out.write(Image.black(100,80,bands=3).jpegsave_buffer())
        key = 'attachments/small.jpg'
        self.objects[key] = out.getvalue()
        entry = self.archive.file(key,{'original':['old']})
        self.assertEqual(entry['original'],[])
        index = {'db':[self.archive.part(b'pg')],'files':{key:entry}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.archive,'manifest',return_value=index):
            folder = Path(tmp)/'restore'
            extract(self.archive,'slot',folder)
            restored = Image.jpegload_buffer((folder/'media'/key).read_bytes())
            self.assertEqual((restored.width,restored.height),(100,80))

    def test_failed_conversion_never_uploads_original(self):
        self.objects['attachments/photo.png'] = b'bad'
        with patch.object(backup,'compact',return_value=b''), self.assertRaises(ValueError):
            self.archive.file('attachments/photo.png')
        self.assertEqual(list(self.objects),['attachments/photo.png'])

    def test_bad_photo_cannot_block_database_backup(self):
        name = backup.INDEX+'partial'
        engine = unittest.mock.MagicMock()
        self.objects['attachments/bad.jpg'] = b'bad'
        with patch.object(backup,'dump',return_value=[b'PGDMP-example']), \
                patch.object(backup,'sources',return_value=['attachments/bad.jpg']), \
                patch.object(backup,'compact',return_value=b''), \
                patch.object(backup,'verify_dump',side_effect=lambda parts: list(parts)):
            self.assertFalse(self.archive.snapshot(engine,name))
            self.assertFalse(self.archive.snapshot(engine,name))
        saved = self.archive.manifest(name)
        self.assertEqual(saved['missing_photos'],['attachments/bad.jpg'])
        self.assertEqual(self.archive.read(saved['db'][0]),b'PGDMP-example')

    def test_files_and_animation_preserved(self):
        for key in ['company/file.pdf','attachments/voice.wav','attachments/video.mp4','attachments/moving.gif']:
            self.objects[key] = b'media'
            with patch.object(backup,'compact',return_value=b'ANIMATED'):
                entry = self.archive.file(key)
            self.assertEqual(self.archive.read(entry['original'][0]),b'media')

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
