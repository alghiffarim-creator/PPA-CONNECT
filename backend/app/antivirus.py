"""Clamd INSTREAM over loopback or an isolated Railway private network."""
import calendar
import os
import re
import socket
import struct
import time
from threading import BoundedSemaphore

from fastapi import HTTPException

from . import cloud, compact_av

slots = BoundedSemaphore(2)


def required():
    return cloud.CLOUD or compact_av.enabled() or bool(os.getenv("PPA_CLAMD_HOST") or os.getenv("PPA_CLAMSCAN"))


def exchange(command, data=None):
    host = os.environ.get("PPA_CLAMD_HOST", "")
    if host not in ("127.0.0.1", "::1", "localhost", "clamav") and not (
        os.getenv("RAILWAY_PROJECT_ID") and re.fullmatch(r"[a-z0-9-]+\.railway\.internal", host)
    ):
        raise ValueError("Clamd requires private networking")
    port = int(os.getenv("PPA_CLAMD_PORT", "3310"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    with socket.create_connection((host, port), timeout=3) as sock:
        sock.settimeout(15)
        sock.sendall(command)
        if data is not None:
            for start in range(0, len(data), 65536):
                chunk = data[start:start + 65536]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(bytes(4))
        reply = b""
        while len(reply) < 1024:
            block = sock.recv(1024 - len(reply))
            if not block:
                break
            reply += block
            if reply.endswith(b"\0"):
                return reply[:-1]
        raise ValueError("Incomplete scanner reply")


def check_database():
    version = exchange(b"zVERSION\0").decode("ascii")
    stamp = time.strptime(version.split("/", 2)[-1], "%a %b %d %H:%M:%S %Y")
    if not -3600 <= time.time() - calendar.timegm(stamp) <= 7 * 86400:
        raise ValueError("Stale signatures")


def scan(data):
    if not slots.acquire(timeout=2):
        raise HTTPException(503, "Antivirus sibuk. Coba lagi sebentar.")
    try:
        check_database()
        result = exchange(b"zINSTREAM\0", data)
        if result.endswith(b" FOUND"):
            raise HTTPException(400, "File ditolak oleh pemindai keamanan.")
        if result != b"stream: OK":
            raise ValueError("Scan incomplete")
    except (ValueError, OSError, OverflowError):
        raise HTTPException(503, "Antivirus belum siap. Akses file diblokir.") from None
    finally:
        slots.release()
