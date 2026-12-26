"""A verified web session can authorize one mobile Radar login, without exposing its cookie."""
import hashlib
import hmac
import secrets
import time

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, Column, Integer, String

from . import main as m
from .alerts import FAILURES, signals


class Pairing(m.Base):
    __tablename__ = 'field_pairings'
    uid = Column(Integer,primary_key=True)
    sid = Column(String(64),nullable=False)
    digest = Column(String(64),nullable=False)
    expires = Column(Integer,nullable=False)


def digest(uid,code):
    return hmac.new(m.SECRET_KEY.encode(),f'field:{uid}:{code}'.encode(),hashlib.sha256).hexdigest()


@m.app.post('/api/security/field-code')
def create(request: Request,user=Depends(m.current_user),creds=Depends(m.session_credentials),db=Depends(m.db_session)):
    token = m.decode_token(creds.credentials)
    if request.headers.get('authorization') or not token.get('verified'):
        raise HTTPException(403,'Masuk kembali dengan passkey atau 2FA.')
    m.enforce_limit(m.actions,(user.id,'field_code'),4,300)
    factor = db.get(m.AccountMFA,user.id)
    if factor and factor.secret:
        raise HTTPException(409,'Masukkan kode Authenticator langsung di aplikasi Radar.')
    code = f'{secrets.randbelow(10**8):08d}'
    db.merge(Pairing(uid=user.id,sid=token['sid'],digest=digest(user.id,code),expires=int(time.time())+120))
    m.audit(db,user.id,'field_code_created')
    db.commit()
    return {'code':code}


def consume(db,uid,code):
    row = db.get(Pairing,uid,with_for_update=True)
    if not row or row.expires <= time.time() or not hmac.compare_digest(row.digest,digest(uid,code.strip())):
        return False
    if not m.valid_session(db,uid,row.sid) or m.session_guard.locked(db,row.sid):
        return False
    db.delete(row)
    m.audit(db,uid,'field_code_used')
    return True


@m.app.get('/api/admin/protection')
def protection(user=Depends(m.account_admin),db=Depends(m.db_session)):
    cutoff = int(time.time())-900
    counts = dict(db.query(m.AuditEvent.action, func.count(m.AuditEvent.id)).filter(
        m.AuditEvent.created >= cutoff, m.AuditEvent.action.in_(FAILURES + ('email_delivery_failed',))
    ).group_by(m.AuditEvent.action).all())
    return {**signals.status(), 'failures':sum(counts.get(key,0) for key in FAILURES),
            'delivery_errors':counts.get('email_delivery_failed',0),
            'backup_fresh':m.cloud_backup.fresh(), 'email_ready':m.email_otp.ready(),
            'archive':m.cloud_backup.state,'media':m.cloud_backup.media,
            'recovery':m.cloud_backup.recovery,'scanner':m.ent.scanner_state(),
            'history':m.cloud_backup.history, 'scanner_stale':m.compact_av.stale(), 'last_backup':m.cloud_backup.last_verified}
