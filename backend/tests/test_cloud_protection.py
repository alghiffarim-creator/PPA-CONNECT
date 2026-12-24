import io
import unittest
from unittest.mock import Mock, patch
from cryptography.fernet import Fernet
from fastapi import HTTPException
from app import cloud_backup as backup, compact_av as av


class CloudProtection(unittest.TestCase):
    def test_verified_slot_and_no_cleartext(self):
        cipher, client = Fernet(Fernet.generate_key()), Mock()
        client.list_objects_v2.return_value = {}
        def fetch(**kwargs):
            return {'Body':io.BytesIO(client.put_object.call_args.kwargs['Body'])}
        client.get_object.side_effect = fetch
        with patch.object(backup,'dump',return_value=b'PGDMP-example') as dump, patch.object(backup,'verify') as verify:
            backup.snapshot(None,cipher,client,1800000000)
            obj = client.put_object.call_args.kwargs
            self.assertNotIn(b'PGDMP',obj['Body'])
            self.assertEqual(cipher.decrypt(obj['Body']),b'PGDMP-example')
            client.list_objects_v2.return_value = {'Contents':[{'Key':obj['Key']}]}
            backup.snapshot(None,cipher,client,1800000000)
            dump.assert_called_once()
            self.assertEqual(verify.call_count,3)
            client.put_object.assert_called_once()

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
