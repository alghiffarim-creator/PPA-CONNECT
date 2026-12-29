"""Opt-in Olm/Megolm relay. No room keys, message text or attachment names."""
import base64
import secrets
import json
import os
import re
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, String, Text
from sqlalchemy.exc import IntegrityError

from . import main as m, storage, antivirus


class Device(m.Base):
    __tablename__ = "sealed_devices"
    uid = Column(Integer, primary_key=True)
    did = Column(String(32), nullable=False, unique=True)
    identity = Column(Text, nullable=False)
    prekeys = Column(Text, nullable=False)


class Event(m.Base):
    __tablename__ = "sealed_events"
    id = Column(Integer, primary_key=True)
    nonce = Column(String(32), nullable=False, unique=True)
    room = Column(String(80), nullable=False, index=True)
    sender = Column(Integer, nullable=False)
    audience = Column(Text, nullable=False)
    encrypted = Column(Text, nullable=False)
    packets = Column(Text, nullable=False)
    file_key = Column(String(80))


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Publish(Strict):
    did: str = Field(pattern=r'^[a-f0-9]{32}$')
    identity: dict | None = None
    prekeys: dict = Field(max_length=100)
    password: str = Field(default="", max_length=256)
    otp: str = Field(default="", max_length=100)
    replace: bool = False


class Megolm(Strict):
    algorithm: Literal["m.megolm.v1.aes-sha2"]
    ciphertext: str = Field(pattern=r'^[A-Za-z0-9+/]+$', min_length=80, max_length=65536)
    device_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    sender_key: str = Field(pattern=r'^[A-Za-z0-9+/]{43}$')
    session_id: str = Field(pattern=r'^[A-Za-z0-9+/]{43}$')


class Envelope(Strict):
    room: str = Field(max_length=80)
    nonce: str = Field(pattern=r'^[a-f0-9]{32}$')
    audience: dict[str, str] = Field(max_length=100)
    encrypted: Megolm
    packets: dict = Field(max_length=100)
    blob: str | None = Field(default=None, max_length=13981040, pattern=r'^[A-Za-z0-9+/]+={0,2}$')


class Claims(Strict):
    room: str
    devices: dict[str, str] = Field(max_length=99)


def actor(user=Depends(m.current_user)):
    if os.getenv("PPA_SEALED_CHAT") != "1":
        raise HTTPException(404, "Kanal belum tersedia.")
    return user


def mx(uid):
    return f"@{uid}:ppa.local"


def check(ok):
    if not ok:
        raise HTTPException(400, "Paket terenkripsi tidak valid.")


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def members(db, uid, room):
    check(matches(room, r"(d[1-9][0-9]{0,9}_[1-9][0-9]{0,9}|g[1-9][0-9]{0,9})"))
    if room.startswith("g"):
        gid = int(room[1:])
        m.group_access(db, uid, gid)
        ids = {r.user_id for r in db.query(m.GroupMember).filter_by(group_id=gid)}
    else:
        a, b = map(int, room[1:].split("_"))
        ids = {a, b}
        if uid not in ids or a >= b:
            raise HTTPException(403, "Akses ditolak.")
    return sorted(i for i, in db.query(m.User.id).filter(m.User.id.in_(ids), m.User.active.is_(True)))


def directory(db, ids, lock=False):
    q = db.query(Device).filter(Device.uid.in_(ids)).order_by(Device.uid)
    return {mx(d.uid): d for d in (q.with_for_update() if lock else q)}


def signature(obj, name, did):
    sigs = obj.get("signatures")
    label = "ed25519:" + did
    check(isinstance(sigs, dict) and set(sigs) == {name} and isinstance(sigs[name], dict)
          and set(sigs[name]) == {label} and matches(sigs[name][label], r"[a-zA-Z0-9+/]{86}"))


@m.app.post("/api/sealed/device")
def publish(data: Publish, db=Depends(m.db_session), user=Depends(actor), creds=Depends(m.session_credentials)):
    m.enforce_limit(m.actions, (user.id, "sealed_publish"), 30, 60)
    did, name = data.did, mx(user.id)
    if data.identity:
        i = data.identity
        check(set(i) == {"keys","algorithms","device_id","user_id","signatures"}
              and i["user_id"] == name and i["device_id"] == did
              and isinstance(i["keys"],dict) and set(i["keys"]) == {"ed25519:"+did, "curve25519:"+did}
              and all(matches(v, r"[a-zA-Z0-9+/]{43}") for v in i["keys"].values())
              and isinstance(i["algorithms"],list)
              and sorted(str(a) for a in i["algorithms"]) == ["m.megolm.v1.aes-sha2","m.olm.v1.curve25519-aes-sha2"])
        signature(i, name, did)
    for key, value in data.prekeys.items():
        check(matches(key, r"signed_curve25519:[a-zA-Z0-9+/]{1,64}") and isinstance(value, dict)
              and set(value) == {"key","signatures"} and matches(value["key"],r"[a-zA-Z0-9+/]{43}"))
        signature(value, name, did)
    if data.identity:
        m.reauthenticate(db, user, data.password, data.otp, "device", creds)
    row = db.query(Device).filter_by(uid=user.id).with_for_update().first()
    if not row or row.did != did:
        if not data.identity or (row and not data.replace):
            raise HTTPException(409, "Perangkat berbeda. Verifikasi penggantian perangkat.")
        m.audit(db,user.id,"device_replace" if row else "device_enroll",user.id)
        row = row or Device(uid=user.id)
        row.did, row.identity, row.prekeys = did, json.dumps(data.identity), "{}"
        db.add(row)
    elif data.identity:
        check(json.loads(row.identity) == data.identity)
    keys = json.loads(row.prekeys)
    keys.update(data.prekeys)
    check(len(keys) <= 100)
    row.prekeys = json.dumps(keys)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Perangkat sudah terdaftar.")
    return {"one_time_key_counts":{"signed_curve25519":len(keys)}}


@m.app.get("/api/sealed/directory")
def devices(room: str, db=Depends(m.db_session), user=Depends(actor)):
    ids = members(db,user.id,room)
    rows = directory(db,ids)
    return {"attachments_allowed":not antivirus.required(), "members":ids, "devices":{k:json.loads(v.identity) for k,v in rows.items()},
            "count":len(json.loads(rows[mx(user.id)].prekeys)) if mx(user.id) in rows else 0}


@m.app.post("/api/sealed/claim")
def claim(data: Claims, db=Depends(m.db_session), user=Depends(actor)):
    m.enforce_limit(m.actions,(user.id,"sealed_claim"),30,60)
    rows = directory(db,members(db,user.id,data.room),True)
    check(mx(user.id) in rows)
    result = {}
    for name, did in data.devices.items():
        check(name in rows and name != mx(user.id) and rows[name].did == did)
        row = rows[name]
        keys = json.loads(row.prekeys)
        if not keys:
            raise HTTPException(409,"Minta penerima membuka kanal untuk mengisi kunci publik.")
        k,v = keys.popitem()
        result[name] = {did:{k:v}}
        row.prekeys = json.dumps(keys)
    db.commit()
    return {"one_time_keys":result,"failures":{}}


@m.app.post("/api/sealed/send")
def send(data: Envelope, db=Depends(m.db_session), user=Depends(actor)):
    m.enforce_limit(m.actions,(user.id,"sealed_send"),30,60)
    ids = members(db,user.id,data.room)
    rows = directory(db,ids,True)
    if len(ids)<2 or len(ids)!=len(rows) or data.audience!={k:v.did for k,v in rows.items()}:
        raise HTTPException(409,"Anggota atau perangkat berubah. Verifikasi kembali.")
    def curve(row):
        return json.loads(row.identity)["keys"]["curve25519:"+row.did]
    sender = rows[mx(user.id)]
    check(data.encrypted.device_id==sender.did and data.encrypted.sender_key==curve(sender))
    check(set(data.packets)==set(rows)-{mx(user.id)})
    for name,p in data.packets.items():
        key = curve(rows[name])
        check(isinstance(p,dict) and set(p)=={"algorithm","ciphertext","sender_key","org.matrix.msgid"}
              and p["algorithm"]=="m.olm.v1.curve25519-aes-sha2" and p["sender_key"]==curve(sender)
              and matches(p["org.matrix.msgid"],r"[0-9a-fA-F-]{32,36}")
              and isinstance(p["ciphertext"],dict) and set(p["ciphertext"])=={key})
        c = p["ciphertext"][key]
        check(isinstance(c,dict) and set(c)=={"type","body"} and c["type"] in (0,1)
              and matches(c["body"], r"[A-Za-z0-9+/]{80,8192}"))
    file_key = None
    if data.blob is not None:
        if antivirus.required():
            raise HTTPException(403,"Lampiran E2EE tidak dapat dipindai. Kirim teks saja.")
        m.enforce_limit(m.actions,(user.id,"sealed_upload"),20,60)
        try:
            raw = base64.b64decode(data.blob,validate=True)
        except ValueError:
            raise HTTPException(400, "Lampiran tidak valid.")
        check(16 < len(raw) <= storage.LIMIT)
        file_key = storage.new_key("sealed-" + secrets.token_hex(24))
    row = Event(room=data.room, sender=user.id, nonce=data.nonce, audience=json.dumps(data.audience),
                packets=json.dumps(data.packets), encrypted=data.encrypted.model_dump_json(), file_key=file_key)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409,"Pesan telah diterima.")
    if file_key:
        storage.put(storage.ROOT, file_key, raw)
    db.commit()
    return {"id":row.id}


@m.app.get("/api/sealed/history")
def history(room:str, after:int=0, db=Depends(m.db_session), user=Depends(actor)):
    members(db,user.id,room)
    own = db.get(Device,user.id)
    if not own:
        raise HTTPException(403,"Daftarkan perangkat.")
    q = db.query(Event.id,Event.nonce,Event.sender,Event.audience,Event.encrypted,Event.packets)
    rows = q.filter(Event.room==room,Event.id>after).order_by(Event.id).limit(50).all()
    return {"next":rows[-1].id if rows else after, "more":len(rows)==50, "events":[
        {"id":r.id,"nonce":r.nonce,"sender":r.sender,"encrypted":json.loads(r.encrypted),
         "packet":json.loads(r.packets).get(mx(user.id))}
        for r in rows if json.loads(r.audience).get(mx(user.id))==own.did]}


@m.app.get("/api/sealed/file/{eid}")
def download(eid:int, db=Depends(m.db_session), user=Depends(actor)):
    row = db.get(Event,eid)
    own = db.get(Device,user.id)
    if not row or not own or not row.file_key or json.loads(row.audience).get(mx(user.id))!=own.did:
        raise HTTPException(404,"File tidak tersedia.")
    members(db,user.id,row.room)
    if antivirus.required():
        raise HTTPException(403,"Lampiran E2EE tidak dapat dipindai.")
    return {"blob":base64.b64encode(storage.read_bytes(storage.ROOT,row.file_key)).decode("ascii")}
