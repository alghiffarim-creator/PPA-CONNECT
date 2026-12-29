import io
import unittest
import zipfile
from unittest.mock import patch

from fastapi import HTTPException
from test_messaging import app
from app import enterprise as ent


class UploadPolicy(unittest.TestCase):
    def test_name(self):
        self.assertEqual(ent.upload_name("Laporan 1.2.pdf"), "Laporan 1.2.pdf")
        for name in ("file.exe.pdf", "file.txt.", "file\u202etxt.pdf", "a:b.pdf"):
            with self.assertRaises(HTTPException):
                ent.upload_name(name)

    @patch.object(ent, "scan_bytes")
    def test_shared_validation(self, scanner):
        for ext in (".png", ".gif", ".jpg", ".webp", ".mp3", ".webm", ".wav"):
            with self.assertRaises(HTTPException):
                ent.scan_upload(b"sample text", ext)
        with self.assertRaises(HTTPException):
            ent.scan_upload(b"%PDF-1.7\n/EmbeddedFile\n", ".pdf")
        scanner.assert_not_called()
        document = b"%PDF-1.7\n%%EOF"
        ent.scan_upload(document, ".pdf")
        scanner.assert_called_once_with(document)

    @patch.object(ent, "scan_bytes")
    def test_office_package(self, scanner):
        def package(marker):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr("[Content_Types].xml", marker)
                archive.writestr("word/document.xml", "<document/>")
            return buffer.getvalue()

        for tag in ("macroEnabled", "activeX", "oleObject", "externalLink"):
            with self.assertRaises(HTTPException):
                ent.scan_upload(package(tag), ".docx")
        scanner.assert_not_called()
        ent.scan_upload(package("<Types/>"), ".docx")
        scanner.assert_called_once()

    def test_scanner_unavailable_stops_upload(self):
        with patch.object(ent.antivirus.compact_av, 'enabled', return_value=True), \
                patch.object(ent.antivirus.compact_av, 'ready', return_value=False):
            with self.assertRaises(HTTPException) as caught:
                ent.scan_upload(b"test", ".txt")
            self.assertEqual(caught.exception.status_code, 503)
