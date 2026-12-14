"""Private S3 storage; authorize at API route before reading object bytes."""
import os, re, logging
from pathlib import Path
from urllib.parse import urlsplit, quote
from fastapi import HTTPException
from fastapi.responses import FileResponse, Response
from .cloud import CLOUD

LIMIT=10*1024*1024
ROOT=Path(os.getenv('PPA_UPLOAD_DIR',str(Path(__file__).resolve().parent.parent/'uploads')))
S3_MODE=CLOUD or os.getenv('PPA_STORAGE','local')=='s3'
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

def check_ready():
    if S3_MODE:
        try:s3_client().list_objects_v2(Bucket=BUCKET,MaxKeys=1)
        except Exception as exc:
            # Only allow known S3 error codes into logs; never log response contents.
            response = getattr(exc, 'response', {})
            code = response.get('Error', {}).get('Code') if isinstance(response, dict) else None
            allowed = ('AccessDenied', 'InvalidAccessKeyId', 'SignatureDoesNotMatch', 'NoSuchBucket', 'InvalidToken', 'ExpiredToken', 'InvalidRequest', 'NotImplemented', 'MethodNotAllowed', 'AuthorizationHeaderMalformed', '403', '404', '401', '501', '400')
            logging.getLogger('uvicorn.error').error('PPA STORAGE CHECK FAILED: type=%s code=%s', type(exc).__name__, code if code in allowed else 'unavailable')
            raise RuntimeError('Neon storage unavailable; verify endpoint, bucket and scoped storage credentials') from None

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
    if not S3_MODE:
        p=local_path(root,key);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);return
    try:s3_client().put_object(Bucket=BUCKET,Key=k,Body=data,ContentType='application/octet-stream')
    except Exception:raise HTTPException(503,'Penyimpanan cloud tidak tersedia. Upload dibatalkan.') from None

def delete(root,key):
    if not key:return
    try:
        if S3_MODE:s3_client().delete_object(Bucket=BUCKET,Key=object_key(root,key))
        else:local_path(root,key).unlink(missing_ok=True)
    except Exception:
        # DB authorization is removed first; orphan files need maintenance.
        logging.getLogger('uvicorn.error').warning('Private storage cleanup failed; check orphan files.')

def response(root,key,request=None,filename=None,media_type='application/octet-stream',content_disposition_type='inline',headers=None):
    k=object_key(root,key);h=dict(headers or {})
    h.update({'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-store','Content-Security-Policy':"default-src 'none'; sandbox"})
    if not S3_MODE:
        p=local_path(root,key)
        if not p.is_file():raise HTTPException(404,'File tidak ditemukan')
        return FileResponse(p,filename=filename,media_type=media_type,content_disposition_type=content_disposition_type,headers=h)
    try:
        obj=s3_client().get_object(Bucket=BUCKET,Key=k);body=obj['Body']
        try:
            if int(obj.get('ContentLength',LIMIT+1))>LIMIT:raise ValueError('size')
            data=body.read(LIMIT+1)
            if len(data)>LIMIT:raise ValueError('size')
        finally:body.close()
    except Exception as e:
        code=getattr(e,'response',{}).get('Error',{}).get('Code')
        if code in ('NoSuchKey','NotFound','404'):raise HTTPException(404,'File tidak ditemukan') from None
        raise HTTPException(503,'Penyimpanan cloud tidak tersedia') from None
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
