"""Private S3 storage; authorize at API route before reading object bytes."""
import os, re, logging
from pathlib import Path
from urllib.parse import urlsplit, quote
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from .cloud import CLOUD
from . import antivirus, enterprise, media_crypto
from sqlalchemy import (MetaData, Table, Column, String, Integer, LargeBinary,
                        CheckConstraint, select, func, text, create_engine)

LIMIT=10*1024*1024
ROOT=Path(os.getenv('PPA_UPLOAD_DIR',str(Path(__file__).resolve().parent.parent/'uploads')))
MODE=os.getenv('PPA_STORAGE','s3' if CLOUD else 'local')
if MODE not in ('s3','postgres','local') or (CLOUD and MODE=='local'):
    raise RuntimeError('Invalid storage mode; cloud requires s3 or postgres')
S3_MODE=MODE=='s3'
POSTGRES_MODE=MODE=='postgres'
# Deliberately small beta-only logical payload quota, not a disk usage guarantee.
DB_QUOTA=50*1024*1024
DB_ENGINE=None
OBJECTS=Table('ppa_private_objects', MetaData(),
    Column('object_key',String(100),primary_key=True),
    Column('size',Integer,nullable=False),Column('data',LargeBinary,nullable=False),
    CheckConstraint('size > 0 AND size <= 10485760',name='ppa_object_size_valid'))

def object_mode():return S3_MODE or POSTGRES_MODE

def backend_name():return 'postgres' if POSTGRES_MODE else 'neon' if S3_MODE else 'local'

def db_engine():
    if DB_ENGINE is None:raise RuntimeError('Private database storage not initialized')
    return DB_ENGINE

def db_put(k,data):
    # Serialize writers in PostgreSQL; concurrent requests cannot exceed quota.
    # A separate small pool avoids waiting for the caller's ORM session.
    with db_engine().begin() as conn:
        if conn.dialect.name=='postgresql':
            conn.execute(text('LOCK TABLE ppa_private_objects IN SHARE ROW EXCLUSIVE MODE'))
        elif conn.dialect.name=='sqlite':
            # Only used by offline adapter tests.
            conn.exec_driver_sql('BEGIN IMMEDIATE')
        else:raise RuntimeError('Unsupported object storage database')
        total=conn.scalar(select(func.coalesce(func.sum(OBJECTS.c.size),0)))
        if total+len(data)>DB_QUOTA:raise HTTPException(507,'Kuota file uji coba 50 MB penuh. Hubungi administrator.')
        conn.execute(OBJECTS.insert().values(object_key=k,size=len(data),data=data))

def db_read(k):
    with db_engine().connect() as conn:
        row=conn.execute(select(OBJECTS.c.size,OBJECTS.c.data).where(OBJECTS.c.object_key==k)).first()
    if row is None:raise HTTPException(404,'File tidak ditemukan')
    if not 0<row.size<=LIMIT or len(row.data)!=row.size:raise RuntimeError('Invalid private object size')
    return bytes(row.data)
BUCKET=os.getenv('PPA_STORAGE_BUCKET','uploads')
CLIENT=None

def s3_client():
    global CLIENT
    if CLIENT is not None:return CLIENT
    import boto3
    from botocore.config import Config
    endpoint=os.getenv('AWS_ENDPOINT_URL_S3') or os.getenv('AWS_ENDPOINT_URL','')
    region=os.getenv('AWS_REGION') or os.getenv('AWS_DEFAULT_REGION','')
    aid=os.getenv('AWS_ACCESS_KEY_ID','');secret=os.getenv('AWS_SECRET_ACCESS_KEY','')
    u=urlsplit(endpoint)
    if not (u.scheme=='https' and u.hostname and u.hostname.endswith('.neon.tech') and u.username is None and u.password is None and u.port in (None,443) and u.path in ('','/') and not u.query and not u.fragment and region and aid and secret and BUCKET):
        raise RuntimeError('Neon storage configuration incomplete (check AWS_* and PPA_STORAGE_BUCKET)')
    CLIENT=boto3.client('s3',endpoint_url=endpoint,region_name=region,aws_access_key_id=aid,aws_secret_access_key=secret,config=Config(signature_version='s3v4',s3={'addressing_style':'path'},connect_timeout=5,read_timeout=20,retries={'mode':'standard','total_max_attempts':2},request_checksum_calculation='when_required',response_checksum_validation='when_required'))
    return CLIENT

def check_ready(engine=None):
    global DB_ENGINE
    if POSTGRES_MODE:
        if engine is None or engine.dialect.name!='postgresql':
            raise RuntimeError('PPA_STORAGE=postgres requires PostgreSQL')
        if DB_ENGINE is None:
            DB_ENGINE=create_engine(engine.url,connect_args={'prepare_threshold':None,'connect_timeout':10},pool_size=1,max_overflow=1,pool_timeout=10,pool_pre_ping=True,hide_parameters=True)
        OBJECTS.metadata.create_all(DB_ENGINE)
        with DB_ENGINE.connect() as conn:conn.execute(select(OBJECTS.c.object_key).limit(1))
        return
    if S3_MODE:
        try:s3_client().list_objects_v2(Bucket=BUCKET,MaxKeys=1)
        except Exception as exc:
            # Only allow known S3 error codes into logs; never log response contents.
            response = getattr(exc, 'response', {})
            code = response.get('Error', {}).get('Code') if isinstance(response, dict) else None
            allowed = ('AccessDenied', 'InvalidAccessKeyId', 'SignatureDoesNotMatch', 'NoSuchBucket', 'InvalidToken', 'ExpiredToken', 'InvalidRequest', 'NotImplemented', 'MethodNotAllowed', 'AuthorizationHeaderMalformed', '403', '404', '401', '501', '400')
            logging.getLogger('uvicorn.error').error('PPA STORAGE CHECK FAILED: type=%s code=%s', type(exc).__name__, code if code in allowed else 'unavailable')
            raise RuntimeError('Neon storage unavailable; verify endpoint, bucket and scoped storage credentials') from None

def new_key(name):
    # The database key, not a storage response header, requires authentication.
    return 'v1-'+name if S3_MODE and (CLOUD or os.getenv('PPA_CHAT_KEYS')) else name


def object_key(root,key):
    if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}',key):raise HTTPException(404,'File tidak ditemukan')
    root=Path(root).resolve();base=ROOT.resolve()
    if root==base:prefix='attachments'
    elif root.parent==base and root.name in ('company','news','moments','profiles'):prefix=root.name
    else:raise HTTPException(404,'File tidak ditemukan')
    return prefix+'/'+key

def local_path(root,key):
    object_key(root,key);root=Path(root).resolve();p=(root/key).resolve()
    if p.parent!=root:raise HTTPException(404,'File tidak ditemukan')
    return p

def put(root,key,data):
    k=object_key(root,key)
    if not data or len(data)>LIMIT:raise HTTPException(400,'File kosong atau terlalu besar')
    if POSTGRES_MODE:
        try:db_put(k,data)
        except HTTPException:raise
        except Exception:raise HTTPException(503,'Penyimpanan database tidak tersedia. Upload dibatalkan.') from None
        return
    if not S3_MODE:
        p=local_path(root,key);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return
    try:
        if CLOUD or os.getenv('PPA_CHAT_KEYS'):
            data = media_crypto.seal(k, data)
        s3_client().put_object(Bucket=BUCKET,Key=k,Body=data,ContentType='application/octet-stream')
    except Exception:raise HTTPException(503,'Penyimpanan cloud tidak tersedia. Upload dibatalkan.') from None

def delete(root,key):
    if not key:return
    try:
        if POSTGRES_MODE:
            with db_engine().begin() as conn:conn.execute(OBJECTS.delete().where(OBJECTS.c.object_key==object_key(root,key)))
        elif S3_MODE:s3_client().delete_object(Bucket=BUCKET,Key=object_key(root,key))
        else:local_path(root,key).unlink(missing_ok=True)
    except Exception:
        # DB authorization is removed first; orphan files need maintenance.
        logging.getLogger('uvicorn.error').warning('Private storage cleanup failed; check orphan files.')

def read_bytes(root,key):
    k=object_key(root,key)
    if not object_mode():
        p=local_path(root,key)
        if not p.is_file() or p.stat().st_size>LIMIT:
            raise HTTPException(404,'File tidak ditemukan')
        return p.read_bytes()
    try:
        if POSTGRES_MODE:data=db_read(k)
        else:
            obj=s3_client().get_object(Bucket=BUCKET,Key=k);body=obj['Body']
            try:
                maximum = LIMIT + media_crypto.OVERHEAD
                size = int(obj['ContentLength'])
                if size > maximum:
                    raise ValueError('size')
                raw = body.read(maximum+1)
                if len(raw) != size:
                    raise ValueError('incomplete read')
                data = media_crypto.unpack(k, raw, LIMIT)
            finally:body.close()
    except HTTPException:raise
    except Exception as e:
        code=getattr(e,'response',{}).get('Error',{}).get('Code')
        if code in ('NoSuchKey','NotFound','404'):raise HTTPException(404,'File tidak ditemukan') from None
        raise HTTPException(503,'Penyimpanan cloud tidak tersedia') from None
    return data

def response(root,key,request=None,filename=None,media_type='application/octet-stream',content_disposition_type='inline',headers=None):
    k=object_key(root,key);h=dict(headers or {})
    h.update({'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; sandbox"})
    if not object_mode() and not antivirus.required():
        p=local_path(root,key)
        if not p.is_file():raise HTTPException(404,'File tidak ditemukan')
        return FileResponse(p,filename=filename,media_type=media_type,content_disposition_type=content_disposition_type,headers=h)
    data=read_bytes(root,key)
    enterprise.scan_bytes(data)
    if filename:h['Content-Disposition']=content_disposition_type+"; filename*=UTF-8''"+quote(filename,safe='')
    h['Accept-Ranges']='bytes';status=200;n=len(data)
    # Files capped at 10 MB; single byte ranges support seeking, with no public URLs.
    r=request.headers.get('range') if request else None
    if r:
        m=re.fullmatch(r'bytes=(\d{0,12})-(\d{0,12})',r)
        if not m or not any(m.groups()) or not n:return Response(status_code=416,headers={**h,'Content-Range':f'bytes */{n}'})
        a,b=m.groups();start=int(a) if a else max(0,n-int(b));end=min(n-1,int(b)) if a and b else n-1
        if start>end or start>=n:return Response(status_code=416,headers={**h,'Content-Range':f'bytes */{n}'})
        h['Content-Range']=f'bytes {start}-{end}/{n}';data=data[start:end+1];status=206
    return Response(data,status_code=status,media_type=media_type,headers=h)
