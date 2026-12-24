import io
import os
import unittest
from unittest.mock import Mock, patch
from cryptography.fernet import Fernet
from app import storage, media_crypto as crypto, cloud_backup


class MediaProtection(unittest.TestCase):
    def setUp(self):
        self.old = Fernet.generate_key().decode()
        self.enterContext(patch.dict(os.environ, PPA_CHAT_KEYS=self.old))

    def test_rotation_path_tamper_and_legacy(self):
        plain = b'private example'
        blob = crypto.seal('attachments/a', plain)
        self.assertNotIn(plain, blob)
        self.assertNotEqual(blob, crypto.seal('attachments/a', plain))
        with self.assertRaises(ValueError):
            crypto.unpack('attachments/v1-a', plain, 100)
        new = Fernet.generate_key().decode()
        os.environ['PPA_CHAT_KEYS'] = new + ',' + self.old
        for item in (plain, blob):
            self.assertEqual(crypto.unpack('attachments/a', item, len(plain)), plain)
        for path, data in [('company/a', blob), ('attachments/a', blob[:-1])]:
            with self.assertRaises(ValueError):
                crypto.unpack(path, data, 100)
        os.environ['PPA_CHAT_KEYS'] = new
        with self.assertRaises(ValueError):
            crypto.unpack('attachments/a', blob, 100)

    def test_storage_to_backup(self):
        client = Mock()
        objects = {}
        client.put_object.side_effect = lambda **kw: objects.update({kw['Key']:kw['Body']})
        def get(**kw):
            data = objects[kw['Key']]
            return dict(Body=io.BytesIO(data), ContentLength=len(data))
        client.get_object.side_effect = get
        with patch.multiple(storage, S3_MODE=True, POSTGRES_MODE=False, CLIENT=client):
            data = b'private document'
            storage.put(storage.ROOT, 'a.txt', data)
            self.assertNotIn(data, objects['attachments/a.txt'])
            self.assertEqual(storage.read_bytes(storage.ROOT, 'a.txt'), data)
            archive = cloud_backup.Archive(client,Fernet(Fernet.generate_key()))
            entry = archive.file('attachments/a.txt')
            self.assertEqual(archive.read(entry['original'][0]), data)
