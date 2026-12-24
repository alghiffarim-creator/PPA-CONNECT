import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from test_messaging import app
from app import main, enterprise, antivirus, chat_crypto, storage
from app.encrypt_history import migrate


class ProtectionTests(unittest.TestCase):
    def test_database_and_history(self):
        engine = create_engine('sqlite://')
        main.Base.metadata.create_all(engine)
        for table, fields in [(main.Message.__table__, {}), (main.GroupPost.__table__, {'group_id': 1})]:
            with engine.begin() as db:
                db.execute(table.insert().values(sender_id=1, body='uji 🔑', **fields))
                raw = db.exec_driver_sql(f'SELECT body FROM {table.name}').scalar_one()
                self.assertTrue(raw.startswith(chat_crypto.PREFIX))
                self.assertNotIn('uji', raw)
                self.assertEqual(db.scalar(select(table.c.body)), 'uji 🔑')
                db.exec_driver_sql(f"UPDATE {table.name} SET body='lama'")
            self.assertEqual(migrate(engine,[table]), {table.name:1})
            self.assertEqual(migrate(engine,[table],True), {table.name:1})
            self.assertEqual(migrate(engine,[table],True), {table.name:0})
            with engine.connect() as db:
                self.assertEqual(db.scalar(select(table.c.body)), 'lama')
        engine.dispose()

    def test_keys_and_integrity(self):
        old, new = (Fernet.generate_key().decode() for _ in range(2))
        def field(keys):
            with patch.dict(os.environ, {'PPA_CHAT_KEYS':keys}):
                return chat_crypto.ChatText(chat_crypto.keyring('', True),'messages')
        with self.assertRaises(RuntimeError):
            field('')
        token = field(old).process_bind_param('hello', None)
        self.assertEqual(field(new+','+old).process_result_value(token,None),'hello')
        with self.assertRaises(InvalidToken):
            field(new).process_result_value(token,None)
        with self.assertRaises(InvalidToken):
            field(old).process_result_value(token[:30]+'!'+token[31:],None)

    def test_cloud_blocks_unscanned_files(self):
        with patch.object(antivirus.cloud,'CLOUD',True), patch.dict(os.environ,{'PPA_CLAMD_HOST':'','PPA_CLAMSCAN':''}):
            self.assertEqual(enterprise.scanner_state(),'unavailable')
            with self.assertRaises(HTTPException) as err:
                enterprise.scan_upload(b'hello','.txt')
            self.assertEqual(err.exception.status_code,503)
            with patch.object(storage,'read_bytes',return_value=b'hello'), self.assertRaises(HTTPException) as err:
                storage.response(storage.ROOT,'old.txt')
            self.assertEqual(err.exception.status_code,503)

    def test_stream_verdict(self):
        with patch.dict(os.environ,{'PPA_CLAMD_HOST':'localhost'}):
            with patch.object(antivirus,'exchange',return_value=b'ClamAV 1/1/Mon Jan  1 00:00:00 2024'):
                self.assertEqual(enterprise.scanner_state(),'unavailable')
            with patch.object(antivirus,'check_database'):
                for result, status in [(b'stream: fixture FOUND',400),(b'ERROR',503),(b'',503)]:
                    with patch.object(antivirus,'exchange',return_value=result), self.assertRaises(HTTPException) as err:
                        enterprise.scan_bytes(b'example')
                    self.assertEqual(err.exception.status_code,status)
                with patch.object(antivirus,'exchange',return_value=b'stream: OK'):
                    enterprise.scan_bytes(b'example')
