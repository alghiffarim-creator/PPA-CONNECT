"""V2.9 second-factor, browser sessions, and protected backup helpers."""
import re
import zlib
import unicodedata
import base64, hashlib, hmac, json, os, secrets, struct, time, tempfile, subprocess, shutil, io, zipfile
from pathlib import Path
from . import antivirus
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from fastapi import HTTPException

COOKIE = '__Host-ppa_session'
BROWSER_HEADER = 'X-PPA-Client'
BACKUP_MAGIC = b'PPABACKUP1\x00'
BACKUP_MAX = 128 * 1024 * 1024


def browser_write(request):
    # Custom header is not CORS-safelisted; reject ordinary cross-site forms.
    if request.headers.get(BROWSER_HEADER) != 'web' or request.headers.get('sec-fetch-site') not in (None, 'same-origin'):
        raise HTTPException(403, 'Permintaan browser tidak diizinkan')
    origin = request.headers.get('origin')
    if origin and origin != f'{request.url.scheme}://{request.headers.get("host", "")}' :
        raise HTTPException(403, 'Origin browser tidak sesuai')


def browser_https(request):
    if request.url.scheme != 'https':
        raise HTTPException(400, 'Login browser V2.9 memerlukan HTTPS tepercaya. Buka alamat https:// dari Vite.')


def fernet(server_secret):
    key = hmac.new(server_secret.encode(), b'ppa/v29/mfa/v1', hashlib.sha256).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def seal(server_secret, uid, secret):
    return fernet(server_secret).encrypt(f'{uid}:{secret}'.encode()).decode()


def unseal(server_secret, uid, ciphertext):
    try:
        v = fernet(server_secret).decrypt(ciphertext.encode()).decode()
        prefix, secret = v.split(':', 1)
        if prefix != str(uid): raise ValueError()
        return secret
    except (InvalidToken, ValueError, AttributeError):
        raise HTTPException(503, 'Kunci autentikator tidak dapat dibaca. Hubungi administrator server.')


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp(secret, step):
    raw = base64.b32decode(secret)
    digest = hmac.new(raw, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f'{(int.from_bytes(digest[offset:offset+4], "big") & 0x7fffffff) % 1000000:06d}'


def matching_step(secret, code, now=None):
    code = str(code).strip()
    if len(code) != 6 or not code.isascii() or not code.isdigit(): return None
    step = int(time.time() if now is None else now) // 30
    for candidate in (step, step-1, step+1):
        if candidate >= 0 and hmac.compare_digest(totp(secret, candidate), code): return candidate
    return None


def recovery_digest(server_secret, uid, code):
    clean = str(code).strip().upper().replace('-', '')
    return hmac.new(server_secret.encode(), f'ppa/recovery/v1/{uid}/{clean}'.encode(), hashlib.sha256).hexdigest()


def new_recovery(server_secret, uid):
    codes = ['-'.join([v[:4],v[4:8],v[8:12],v[12:]]) for v in (secrets.token_hex(8).upper() for _ in range(8))]
    return codes, json.dumps([recovery_digest(server_secret,uid,c) for c in codes])


def backup_key(passphrase, salt):
    return Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode())


def encrypt_backup(data, passphrase):
    if len(data)>BACKUP_MAX: raise ValueError('Backup terlalu besar')
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    header = BACKUP_MAGIC+salt+nonce
    return header+AESGCM(backup_key(passphrase,salt)).encrypt(nonce,data,header)


def decrypt_backup(data, passphrase):
    n=len(BACKUP_MAGIC)
    if not data.startswith(BACKUP_MAGIC) or len(data)>BACKUP_MAX+n+44 or len(data)<n+44: raise ValueError('Format backup tidak valid')
    salt,nonce=data[n:n+16],data[n+16:n+28]
    return AESGCM(backup_key(passphrase,salt)).decrypt(nonce,data[n+28:],data[:n+28])


def scanner_state():
    if antivirus.compact_av.enabled():
        return 'configured' if antivirus.compact_av.ready() else 'unavailable'
    if os.getenv('PPA_CLAMD_HOST'):
        try:
            antivirus.check_database()
            return 'configured'
        except (ValueError, OSError, OverflowError):
            return 'unavailable'
    if antivirus.required() and not os.getenv('PPA_CLAMSCAN','').strip():
        return 'unavailable'
    exe=os.getenv('PPA_CLAMSCAN','').strip()
    return 'off' if not exe else 'configured' if (Path(exe).is_file() or shutil.which(exe)) else 'unavailable'


def upload_name(filename):
    name = Path((filename or "").replace("\\", "/")).name
    if (not name or len(name) > 250 or name != name.rstrip(" .") or ":" in name
            or any(unicodedata.category(c) in {"Cc", "Cf"} for c in name)
            or re.search(r"\.(?:exe|scr|bat|cmd|msi|vbs|ps1|hta|lnk|jar|js)\.", name, re.I)):
        raise HTTPException(400, "Nama file tidak aman. Ganti nama file sebelum mengunggah.")
    return name


# Reject explicit active PDF actions in addition to the antivirus verdict.
PDF_ACTION = re.compile(rb"/(?:JavaScript|JS|Launch|EmbeddedFile|RichMedia|SubmitForm|ImportData|XFA)(?=[\s/<>\[\](){}%]|$)")


def scan_upload(data, ext):
    """Validate structure before submitting any bytes to ClamAV."""
    signatures = {".png": data.startswith(b"\x89PNG\r\n\x1a\n"), ".jpg": data.startswith(b"\xff\xd8\xff"), ".jpeg": data.startswith(b"\xff\xd8\xff"), ".gif": data[:6] in (b"GIF87a",b"GIF89a"), ".webp": data[:4]==b"RIFF" and data[8:12]==b"WEBP"}
    if ext in signatures and not signatures[ext]: raise HTTPException(400, "Isi gambar tidak sesuai ekstensi")
    audio_signatures = {".webm": data.startswith(b"\x1a\x45\xdf\xa3"), ".ogg": data.startswith(b"OggS"), ".m4a": data[4:8] == b"ftyp", ".wav": data[:4] == b"RIFF" and data[8:12] == b"WAVE", ".3gp": data[4:8] == b"ftyp", ".aac": len(data)>1 and data[0]==255 and data[1]&0xF0==0xF0, ".mp3": data.startswith(b"ID3") or (len(data)>1 and data[0]==255 and data[1]&0xE0==0xE0)}
    if ext in audio_signatures and not audio_signatures[ext]: raise HTTPException(400, "Isi audio tidak sesuai ekstensi")
    if ext == '.mp4' and data[4:8] != b'ftyp':
        raise HTTPException(400, 'Isi video tidak sesuai ekstensi.')
    if ext in ('.txt', '.csv') and (b'\0' in data or data.lstrip().lower().startswith((b'<html',b'<!doctype html',b'<script',b'<svg'))):
        raise HTTPException(400, 'Berkas teks berisi data biner atau markup aktif.')
    # Disallow executables disguised by extension and legacy Office macros in new uploads.
    if data.startswith((b'MZ',b'\x7fELF',b'#!')):
        raise HTTPException(400,'Isi file tidak diizinkan')
    if ext=='.pdf' and not data.startswith(b'%PDF-'):
        raise HTTPException(400,'Isi PDF tidak sesuai ekstensi')
    if ext == '.pdf' and PDF_ACTION.search(data):
        raise HTTPException(400, 'PDF berisi tindakan aktif atau lampiran. Ekspor ulang sebagai PDF statis.')
    if ext in ('.doc','.xls'):
        raise HTTPException(400,'Format Office lama tidak diterima. Simpan sebagai DOCX atau XLSX tanpa macro.')
    if ext in ('.docx','.xlsx','.pptx'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                rows=z.infolist(); names={r.filename for r in rows}
                expected={'.docx':'word/document.xml','.xlsx':'xl/workbook.xml','.pptx':'ppt/presentation.xml'}[ext]
                if len(names) != len(rows) or len(rows)>2000 or sum(r.file_size for r in rows)>64*1024*1024 or '[Content_Types].xml' not in names or expected not in names: raise ValueError()
                if len({n.casefold() for n in names}) != len(rows):
                    raise ValueError()
                for r in rows:
                    if (r.orig_filename != r.filename or chr(92) in r.filename
                            or r.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                            or (r.external_attr >> 16) & 0o170000 == 0o120000):
                        raise ValueError()
                    low=r.filename.lower();parts=low.replace('\\','/').split('/')
                    if ('..' in parts or low.startswith('/') or ':' in low or r.flag_bits&1
                            or low.startswith(('word/embeddings/', 'xl/embeddings/', 'ppt/embeddings/'))
                            or '/activex/' in low or 'vbaproject' in low or '/embeddings/' in low or low.endswith(('.exe','.dll','.js','.vbs','.bin','.ps1','.cmd','.bat','.lnk','.hta','.jar'))): raise ValueError()
                # Inspect package metadata without extracting any archive to disk.
                manifest = z.getinfo('[Content_Types].xml')
                if manifest.file_size > 1024 * 1024:
                    raise ValueError()
                types = z.read(manifest).replace(bytes([0]), b'').lower()
                if any(tag in types for tag in (b'macroenabled', b'vbaproject', b'activex',
                                                 b'oleobject', b'macrosheet', b'externallink')):
                    raise ValueError()
        except (ValueError,zipfile.BadZipFile,RuntimeError,EOFError,OSError,zlib.error):
            raise HTTPException(400,'Dokumen Office tidak valid atau berisi komponen yang diblokir')
    scan_bytes(data)


def scan_bytes(data):
    if antivirus.compact_av.enabled():
        return antivirus.compact_av.scan(data)
    if not antivirus.required():
        return
    if os.getenv('PPA_CLAMD_HOST'):
        return antivirus.scan(data)
    exe=os.getenv('PPA_CLAMSCAN','').strip()
    if scanner_state()!='configured':raise HTTPException(503,'Pemindai file belum tersedia. Hubungi IT.')
    fd,name=tempfile.mkstemp()
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
        try:
            r=subprocess.run([exe,'--no-summary','--fail-if-cvd-older-than=7','--alert-encrypted=yes','--alert-exceeds-max=yes',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
        except (OSError,subprocess.TimeoutExpired):raise HTTPException(503,'Pemindai file gagal. Upload dibatalkan.')
        if r.returncode==1:raise HTTPException(400,'File ditolak oleh pemindai keamanan')
        if r.returncode!=0:raise HTTPException(503,'Pemindai file gagal. Upload dibatalkan.')
    finally:Path(name).unlink(missing_ok=True)
