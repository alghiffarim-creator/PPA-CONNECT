# PPA CONNECT V3.0 - Cloud Ready / Online Beta

V3.0 is based on the V2.9 source archive. All existing UI modules are retained. This is a **cloud deployment candidate for synthetic-data testing**, not an audited production release. No account, message, private document, actual credential, or certificate from the local installation is included.

## Architecture

- GitHub private repository: source only.
- Render: one Docker Web Service (Singapore, Free for testing), single Uvicorn worker. Vite builds the React app; FastAPI serves the built static frontend, `/api` and `/ws` on the same HTTPS origin.
- Neon PostgreSQL: SQLAlchemy with psycopg, pre-ping, bounded connection pool, automatic initial table creation. Cloud enforces certificate/host verification, preserves channel binding from the connection string and disables automatic prepared statements for pooled connections.
- Neon Object Storage: existing `uploads` private bucket in the same branch, S3 SigV4 path-style using boto3. Separate prefixes for attachments, company, news, moments and profiles. The API checks authorization BEFORE reading bytes. No public bucket, direct browser credentials or presigned URLs. File limit stays 10 MB; range requests are supported via bounded whole-object reads and local slicing.
- Browser login: existing secure HttpOnly/SameSite cookie, CSRF/origin validation, mandatory TOTP 2FA for admin and department_admin, optional for staff, revocable sessions. Cloud startup fails without the required stable server secret, DB/storage configuration, and initial unique admin password. No default cloud admin. FastAPI docs disabled in cloud. Render host/origin checks and HSTS/CSP. Deployment uses Render's managed TLS ingress; do not expose the raw HTTP container port directly or connect other untrusted private services. Rate limits remain per process, and the cloud IP limiter uses the socket peer (may be shared behind the edge) rather than trusting arbitrary forwarded headers. WebSocket and presence are single-process; do not scale workers/instances without shared messaging and rate-limit architecture.
- Web Push: stable VAPID key derived with a separate HMAC label from SECRET_KEY, so it can survive an ephemeral filesystem restart. Re-register notifications on the new domain. Set real admin email or `PPA_PUSH_CONTACT=mailto:...`. Delivery needs a running backend, internet, browser/OS permission, and external push endpoints. User sessions expire after 12 hours as before.
- Optional TURN REST-compatible short-lived credentials endpoint; a TURN service is not provisioned. Voice/video across different networks is not guaranteed without TURN. No default third-party STUN service. No GPS tracking.

## First online deployment

Follow `DEPLOY-RENDER.md`. Extract this archive into a **new clean folder**, not over the live local project, and upload only this source. Keep the GitHub repository private. Do not upload local data, credentials, or certificates.

**Cloud starts with a new database.** This package does not copy the local SQLite accounts, messages, 2FA configuration, or files to Neon. The existing local server is unaffected. Migrate only after IT approval, taking verified backups and testing an explicit migration plan. Do not import the SQLite database itself as a PostgreSQL database.

## Local development (optional)

The original SQLite/file mode remains supported (`PPA_MODE=local`, default). For local use, copy the source only into a separate working directory or backup before replacing an existing local install. Keep the existing `backend/ppa_connect.db`, `backend/uploads`, `.session-key`, `.push-vapid.pem`, `.ppa-certs`, `.venv` and `node_modules` private. `INSTALL-V3.0.cmd` is only for the local Windows environment, not needed by Render. From backend:

```
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1 --ws-max-size 16384 --no-server-header --reload
```

From frontend:

```
npm.cmd ci
npm.cmd run dev -- --host 0.0.0.0
```

Keep mkcert trust/HTTPS for local browser mode. Render provides its own HTTPS and requires no mkcert files.

## Verification and known limits

Local integration suite: 15 tests passed in disposable SQLite, including 12 V2.9 regression tests and 3 cloud-specific tests. Cloud-specific tests compile model DDL for PostgreSQL, check boto3 client settings, simulate Render TLS ingress and WebSocket cookie auth, and use an in-memory S3 mock for uploads, media reads, byte ranges, authorization and deletion. JSX syntax checked for 9 files. No live PostgreSQL/Neon storage connection, actual Web Push, complete Vite build, Docker build, or Render deploy was verified here: npm and psycopg packages were not cached, and no user cloud credentials were supplied. Check deployment logs and conduct end-to-end tests before using.

Free Render can sleep after idle and loses local files on restart/redeploy. All new cloud app media uses remote storage; local temp files are only transient. Do not use Free for official business operations. A storage cleanup failure can leave an inaccessible orphan object; monitor storage quota and clean up under IT control. Expired Moments are hidden immediately by API, physical cleanup happens on later Moments requests. Local encrypted SQLite backup works as before; the UI explicitly disables it for PostgreSQL. Cloud DB/storage backups, restore drills, real malware scanning, encrypted data retention policy, independent security review, dependency audit and load testing are still required. Web Push and calls may not wake a sleeping server. There is no E2EE. Do not use real company data before approval.

References: https://render.com/docs/web-services ; https://render.com/docs/blueprint-spec ; https://render.com/docs/free ; https://neon.com/docs/storage/get-started ; https://neon.com/docs/storage/authentication .
