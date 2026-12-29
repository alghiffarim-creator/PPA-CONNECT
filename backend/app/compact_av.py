"""Bounded-memory ClamAV profile for a single small application instance."""
import hashlib
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from fastapi import HTTPException

root = Path('/app/clam')
lock = threading.Lock()
stamp = 0
profile = None
log = logging.getLogger('uvicorn.error')


def enabled():
    return os.getenv('PPA_COMPACT_AV') == '1' and not (os.getenv('PPA_CLAMD_HOST') or os.getenv('PPA_CLAMSCAN'))


def stale():
    return enabled() and (not stamp or time.time()-stamp > 3*86400)


def ready():
    return profile is not None and -3600 <= time.time()-stamp <= 7*86400


def command(args, **kwargs):
    return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          env={'PATH':os.environ['PATH'],'HOME':'/home/ppa','LANG':'C'}, **kwargs)


def run_scan(directory, data):
    result = command(['clamscan','--database='+directory,'--no-summary','--alert-encrypted=yes',
                      '--alert-exceeds-max=yes','--max-scansize=80M','--max-filesize=16M',
                      '--max-recursion=12','--max-files=2500','-'],input=data,timeout=45)
    if result.returncode == 1:
        raise HTTPException(400,'Berkas ditolak oleh antivirus.')
    result.check_returncode()


clean = {}


def scan(data):
    if not lock.acquire(timeout=15):
        raise HTTPException(503,'Pemindai sibuk. Coba lagi.')
    try:
        if not ready():
            raise HTTPException(503,'Pembaruan antivirus diperlukan.')
        digest = hashlib.sha256(data).digest()
        if digest not in clean:
            run_scan(profile.name, data)
            if len(clean) >= 512:
                clean.pop(next(iter(clean)))
            clean[digest] = True
    except (OSError,subprocess.SubprocessError):
        raise HTTPException(503,'Antivirus tidak tersedia.') from None
    finally:
        lock.release()


def install():
    global stamp, profile
    daily = root/'daily.cld'
    if not daily.exists():
        daily = root/'daily.cvd'
    with daily.open('rb') as stream:
        updated = int(stream.read(512).strip().split(b':')[-1])
    if updated == stamp or not -3600 <= time.time()-updated <= 7*86400:
        return
    candidate = tempfile.TemporaryDirectory()
    with tempfile.TemporaryDirectory() as work:
        for db in [root/'main.cvd',daily]:
            command(['sigtool','--unpack='+str(db)], cwd=work, timeout=120, check=True)
        for pattern in ('*.hsb','*.hdb','*.ndb','*.fp'):
            for path in Path(work).glob(pattern):
                path.rename(Path(candidate.name)/path.name)
        for name in ('main.hsb','daily.hsb','main.ndb','daily.ndb'):
            if not (Path(candidate.name)/name).stat().st_size:
                raise ValueError('Missing signatures')
    with lock:
        run_scan(candidate.name,b'PPA scanner readiness check')
        profile, stamp = candidate, updated
        clean.clear()
    log.info('PPA ClamAV compact profile ready')


def worker(check_release=None):
    while True:
        try:
            before = stamp
            install()
            if check_release and stamp != before:
                verify_release(check_release)
            before = stamp
            command(['freshclam','--config-file=/app/freshclam.conf','--update-db=daily'],
                    timeout=240,check=True)
            install()
            if check_release and stamp != before:
                verify_release(check_release)
        except Exception as exc:
            log.warning('PPA ClamAV refresh failed (%s)', type(exc).__name__)
        time.sleep(6*3600)


def verify_release(check_release):
    # A rejected download must not stop signature refreshes or the chat service.
    try:
        check_release()
        log.info("Radar APK passed server antivirus and digest verification")
    except Exception as exc:
        log.warning("Radar APK verification unavailable (%s)", type(exc).__name__)
