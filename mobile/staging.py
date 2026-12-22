"""USB-only local staging. Never read a production DSN or bind to a public interface."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

import uvicorn
from fastapi.staticfiles import StaticFiles

root = Path(__file__).resolve().parents[1]
work = root / "mobile" / ".staging"
work.mkdir(mode=0o700, exist_ok=True)
os.chdir(work)
if not (root / "frontend/dist/index.html").exists():
    sys.exit("Build frontend terlebih dahulu.")
if not os.environ.get("PPA_WARA_REFERENCE") or not os.environ.get("ADMIN_PASSWORD"):
    sys.exit("Isi PPA_WARA_REFERENCE dan ADMIN_PASSWORD staging.")
secret = work / "session.key"
if not secret.exists():
    with secret.open("x") as out:
        secret.chmod(0o600)
        out.write(secrets.token_hex(48))
os.environ.update(PPA_MODE="local", PPA_STORAGE="local", DATABASE_URL="sqlite:///./stage.db", SECRET_KEY=secret.read_text(),
                  PPA_UPLOAD_DIR=str(work / "uploads"), PPA_WARA_LIVE="compound-v2",
                  ADMIN_EMAIL="admin@ppa.local", PPA_WARA_RADAR_ADMIN_IDS="1",
                  FRONTEND_ORIGIN="https://localhost:8443")
if not Path("server.crt").exists():
    def openssl(*args):
        subprocess.run(["openssl", *args], check=True, stderr=subprocess.DEVNULL)
    openssl("req","-x509","-newkey","rsa:3072","-nodes","-days","14","-subj","/CN=PPA Radar USB Test",
            "-addext","basicConstraints=critical,CA:TRUE","-keyout","ca.key","-out","ca.crt")
    openssl("req","-newkey","rsa:2048","-nodes","-subj","/CN=localhost","-keyout","server.key","-out","server.csr")
    Path("ext").write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n")
    openssl("x509","-req","-in","server.csr","-CA","ca.crt","-CAkey","ca.key","-CAcreateserial",
            "-days","14","-extfile","ext","-out","server.crt")
    Path("ca.key").unlink()

sys.path.insert(0,str(root / "backend"))
from app.main import app
from app import wara
if not wara.PLAN:
    sys.exit("Referensi tidak valid.")
app.mount("/",StaticFiles(directory=root / "frontend/dist",html=True))
uvicorn.run(app, host="127.0.0.1", port=8443, ssl_keyfile="server.key", ssl_certfile="server.crt",
            access_log=False, proxy_headers=False)
