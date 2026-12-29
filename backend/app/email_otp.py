"""Short-lived browser login challenges, delivered over Resend or Gmail API."""
import base64
from email.message import EmailMessage
from email.policy import SMTP
from urllib.parse import urlencode
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import time

from fastapi import HTTPException
from sqlalchemy import Column, Integer, String
from . import main as m


SEND_WINDOW = 300
RESEND_DELAY = 60


def check_resend(now, issued):
    remaining = min(RESEND_DELAY, RESEND_DELAY - (now - issued))
    if remaining > 0:
        raise HTTPException(429, "Tunggu sebelum meminta kode baru.",
                            headers={"Retry-After": str(remaining)})


class Challenge(m.Base):
    __tablename__ = 'email_login_challenges'
    uid = Column(Integer, primary_key=True)
    nonce = Column(String(64), nullable=False)
    digest = Column(String(64), nullable=False)
    issued = Column(Integer, nullable=False)
    attempts = Column(Integer, nullable=False)


def address(value):
    return bool(re.fullmatch(r"[a-zA-Z0-9._%+'-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}", value))


GMAIL_SCOPE = 'https://www.googleapis.com/auth/gmail.send'


def provider():
    return os.getenv('PPA_EMAIL_PROVIDER', 'resend').strip().lower()


def ready():
    if not address(os.getenv('PPA_EMAIL_FROM', '').strip()):
        return False
    if provider() == 'gmail':
        return all(os.getenv(name, '').strip() for name in (
            'GMAIL_CLIENT_ID', 'GMAIL_CLIENT_SECRET', 'GMAIL_REFRESH_TOKEN'))
    return provider() == 'resend' and bool(os.getenv('RESEND_API_KEY', '').strip())


def google_post(host, path, body, headers):
    conn = http.client.HTTPSConnection(host, timeout=7)
    try:
        conn.request('POST', path, body, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            # Do not expose Google responses, tokens or mail content.
            logging.getLogger('uvicorn.error').warning(
                'PPA Gmail rejected host=%s status=%d', host, response.status)
            raise RuntimeError('Google request rejected')
        return json.loads(response.read(65536))
    finally:
        conn.close()


def gmail_send(sender, recipient, subject, text):
    # Only a short-lived access token goes to the mail endpoint.
    data = google_post('oauth2.googleapis.com', '/token', urlencode({
        'client_id': os.environ['GMAIL_CLIENT_ID'].strip(),
        'client_secret': os.environ['GMAIL_CLIENT_SECRET'].strip(),
        'refresh_token': os.environ['GMAIL_REFRESH_TOKEN'].strip(),
        'grant_type': 'refresh_token',
    }), {'Content-Type': 'application/x-www-form-urlencoded'})
    if not data.get('access_token') or data.get('scope', GMAIL_SCOPE) != GMAIL_SCOPE:
        raise RuntimeError('Unexpected Gmail authorization')
    msg = EmailMessage(policy=SMTP)
    msg['From'] = f'PPA CONNECT <{sender}>'
    msg['To'] = recipient
    msg['Subject'] = subject
    msg.set_content(text)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode('ascii')
    result = google_post('gmail.googleapis.com', '/gmail/v1/users/me/messages/send',
                         json.dumps({'raw': raw}), {'Content-Type': 'application/json',
                         'Authorization': 'Bearer '+data['access_token']})
    if not result.get('id'):
        raise RuntimeError('Missing Gmail message ID')


def deliver(recipient, code, *, invite_url=None, screen_unlock=False, change_url=None, security_action=None):
    if not ready() or not address(recipient):
        raise RuntimeError('Email configuration unavailable')
    sender = os.environ['PPA_EMAIL_FROM'].strip()
    subject = 'Kode masuk PPA CONNECT'
    text = (f'Kode masuk PPA CONNECT Anda {code}. Berlaku 5 menit untuk satu kali masuk. '
            'Jangan bagikan kode ini kepada siapa pun. Jika Anda tidak meminta kode, '
            'segera ubah password melalui situs resmi dan hubungi admin.')
    if security_action:
        subject = 'Konfirmasi keamanan PPA CONNECT'
        text = (f'Kode untuk {security_action} adalah {code}. Berlaku 5 menit di browser yang meminta. '
                'Jangan berikan kode kepada siapa pun. Jika tidak meminta, hubungi admin.')
    elif screen_unlock:
        subject = 'Kode buka layar PPA CONNECT'
        text = (f'Kode untuk membuka layar PPA CONNECT Anda adalah {code}. '
                'Gunakan di browser yang meminta kode dalam 5 menit. '
                'Jangan bagikan kode ini kepada siapa pun. Jika bukan Anda yang meminta, '
                'abaikan kode ini dan periksa sesi perangkat Anda.')
    elif change_url:
        subject = 'Konfirmasi perubahan email PPA CONNECT'
        text = (f'Buka {change_url}\n\nMasukkan OTP {code} dan password akun Anda di situs '
                'PPA CONNECT dalam 5 menit untuk mengganti email. Semua sesi lama akan berakhir. '
                'Jangan bagikan kode atau password. Abaikan jika Anda tidak meminta perubahan.')
    elif invite_url:
        subject = 'Aktivasi akun karyawan PPA CONNECT'
        text = (f'Admin mengundang Anda untuk mengaktifkan akun PPA CONNECT.\n\n'
                f'Buka tautan berikut di browser Anda (berlaku 24 jam)\n{invite_url}\n\n'
                f'Masukkan kode aktivasi {code} dalam 5 menit. Kode ini hanya untuk aktivasi. '
                'Jangan berikan kode atau tautan kepada siapa pun, termasuk admin. '
                'Abaikan pesan ini jika Anda tidak mengenali undangan tersebut.')
    if provider() == 'gmail':
        return gmail_send(sender, recipient, subject, text)
    body = json.dumps({'from': sender, 'to': [recipient], 'subject': subject, 'text': text})
    conn = http.client.HTTPSConnection('api.resend.com', timeout=7)
    try:
        conn.request('POST', '/emails', body, headers={
            'Authorization': 'Bearer '+os.environ['RESEND_API_KEY'].strip(),
            'Content-Type': 'application/json', 'User-Agent': 'PPA-Connect/3.0.10'})
        response = conn.getresponse()
        if response.status not in (200, 201, 202):
            raise RuntimeError('Email provider rejected delivery')
    finally:
        conn.close()


def digest(user, nonce, code):
    payload = json.dumps(['ppa/email/v1', user.id, user.email, user.password_hash,
                          user.role, nonce, code]).encode()
    return hmac.new(m.SECRET_KEY.encode(), payload, hashlib.sha256).hexdigest()


def send(db, user):
    now = int(time.time())
    row = db.get(Challenge, user.id)
    if row and row.issued:
        check_resend(now, row.issued)
    if not ready() or not address(user.email):
        raise HTTPException(503, 'Pengiriman OTP email belum tersedia. Hubungi admin.')
    m.enforce_limit(m.actions, ('email-send',user.id), 5, SEND_WINDOW)
    m.enforce_limit(m.actions, 'email-total', 60, SEND_WINDOW)
    code = f'{secrets.randbelow(1000000):06d}'
    nonce = secrets.token_hex(24)
    destination = user.email
    uid = user.id
    db.merge(Challenge(uid=uid, nonce=nonce, issued=now, attempts=0,
                       digest=digest(user, nonce, code)))
    db.commit()  # Release user row lock before calling the mail provider.
    try:
        deliver(destination, code)
    except Exception:
        db.query(Challenge).filter_by(uid=uid, nonce=nonce).delete()
        m.audit(db, uid, 'email_delivery_failed')
        db.commit()
        raise HTTPException(503, 'Kode belum terkirim. Coba lagi nanti.') from None
    m.audit(db, uid, 'email_requested')
    db.commit()
    return {'email_challenge':nonce}


def verify(db, user, nonce, code):
    if not ready():
        raise HTTPException(503, "OTP email belum aktif.")
    q = db.query(Challenge).filter_by(uid=user.id, nonce=nonce).filter(
        Challenge.issued > int(time.time())-300, Challenge.attempts < 5)
    row = q.with_for_update().first()
    if row and re.fullmatch('[0-9]{6}',code) and hmac.compare_digest(row.digest,digest(user,nonce,code)):
        if q.delete(synchronize_session=False) == 1:
            m.audit(db, user.id, 'email_verified')
            return
    elif row:
        q.update({Challenge.attempts:Challenge.attempts+1},synchronize_session=False)
    m.audit(db, user.id, 'email_failed')
    db.commit()
    raise HTTPException(401, 'Kode email salah, sudah dipakai, atau kedaluwarsa.')


def self_test():
    # A new operator-provided run ID permits one test to the sender only.
    # Never create a usable challenge or a session from this path.
    log = logging.getLogger('uvicorn.error')
    run_id = os.getenv('PPA_GMAIL_SELF_TEST', '').strip()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{8,48}',run_id):
        return
    try:
        if provider() != 'gmail' or not ready():
            log.warning('PPA Gmail self-test configuration incomplete')
            return
        with m.SessionLocal() as db:
            if db.get_bind().dialect.name == 'postgresql':
                from sqlalchemy import text
                db.execute(text('SELECT pg_advisory_xact_lock(774319031)'))
            if db.query(m.AuditEvent).filter_by(action='gmail_probe',target=run_id).first():
                return
            m.audit(db,0,'gmail_probe',run_id)
            db.commit()
        sender = os.environ['PPA_EMAIL_FROM'].strip()
        gmail_send(sender, sender, 'PPA CONNECT | Uji pengiriman OTP',
                   'Pengiriman uji Gmail API. Pesan ini tidak memuat kode login aktif.')
        log.info('PPA Gmail self-test accepted by Gmail API')
    except Exception as exc:
        log.warning('PPA Gmail self-test failed (%s)', type(exc).__name__)
