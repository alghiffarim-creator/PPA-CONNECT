"""Short-lived browser login challenges, delivered over the Resend HTTPS API."""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import time

from fastapi import HTTPException
from sqlalchemy import Column, Integer, String
from . import main as m


class Challenge(m.Base):
    __tablename__ = 'email_login_challenges'
    uid = Column(Integer, primary_key=True)
    nonce = Column(String(64), nullable=False)
    digest = Column(String(64), nullable=False)
    issued = Column(Integer, nullable=False)
    attempts = Column(Integer, nullable=False)


def address(value):
    return bool(re.fullmatch(r"[a-zA-Z0-9._%+'-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}", value))


def ready():
    return bool(os.getenv('RESEND_API_KEY', '').strip() and address(os.getenv('PPA_EMAIL_FROM', '').strip()))


def deliver(recipient, code):
    body = json.dumps({
        'from': os.environ['PPA_EMAIL_FROM'].strip(), 'to': [recipient],
        'subject': 'Kode masuk PPA CONNECT',
        'text': f'Kode masuk PPA CONNECT Anda {code}. Berlaku 5 menit untuk satu kali masuk. '
                'Jangan bagikan kode ini kepada siapa pun. Jika Anda tidak meminta kode, '
                'segera ubah password melalui situs resmi dan hubungi admin.'
    })
    conn = http.client.HTTPSConnection('api.resend.com', timeout=7)
    try:
        conn.request('POST', '/emails', body, headers={
            'Authorization': 'Bearer '+os.environ['RESEND_API_KEY'].strip(),
            'Content-Type': 'application/json', 'User-Agent': 'PPA-Connect/3.0.9'})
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
    if row and now-row.issued < 60:
        raise HTTPException(429, 'Tunggu satu menit sebelum meminta kode baru.')
    if not ready() or not address(user.email):
        raise HTTPException(503, 'Pengiriman OTP email belum tersedia. Gunakan Passkey atau hubungi admin.')
    m.enforce_limit(m.actions, ('email-send',user.id), 5, 3600)
    m.enforce_limit(m.actions, 'email-total', 60, 3600)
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
        raise HTTPException(503, 'Kode belum terkirim. Coba lagi nanti atau gunakan Passkey.') from None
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
