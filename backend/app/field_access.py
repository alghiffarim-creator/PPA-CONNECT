"""Radar-only sessions and web security dashboard."""
import time

from fastapi import Depends
from sqlalchemy import func, Column, Integer, String

from . import main as m
from .alerts import FAILURES, signals


class Pairing(m.Base):
    __tablename__ = 'field_pairings'
    uid = Column(Integer,primary_key=True)
    sid = Column(String(64),nullable=False)
    digest = Column(String(64),nullable=False)
    expires = Column(Integer,nullable=False)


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
