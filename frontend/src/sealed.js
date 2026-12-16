// The SDK owns identity keys, Olm sessions, the Megolm ratchet and its IndexedDB store.
import * as C from '@matrix-org/matrix-sdk-crypto-wasm';

const mx = id => '@' + id + ':ppa.local';
const uid = id => new C.UserId(mx(id));
const roomId = room => new C.RoomId('!' + room + ':ppa.local');
const json = obj => ({method:'POST', body:JSON.stringify(obj)});
const encode = bytes => {
  let binary = '';
  for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
  return btoa(binary);
};
const decode = input => Uint8Array.from(atob(input), c => c.charCodeAt(0));
const uuid = () => crypto.randomUUID().replaceAll('-', '');
const check = (ok, message='Verifikasi gagal. Pengiriman dihentikan.') => {
  if (!ok) throw Error(message);
};

export async function sealFile(file, nonce) {
  check(file.size > 0 && file.size <= 10485760 - 16, 'Gunakan lampiran yang setelah enkripsi tidak melebihi 10 MiB.');
  const key = await crypto.subtle.generateKey({name:'AES-GCM',length:256},true,['encrypt']);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const bytes = await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:new TextEncoder().encode(nonce)},
    key, await file.arrayBuffer());
  return {blob:encode(new Uint8Array(bytes)), file:{name:file.name,iv:encode(iv),
    key:encode(new Uint8Array(await crypto.subtle.exportKey('raw', key)))}};
}

export async function openFile(blob, file, nonce) {
  const key = await crypto.subtle.importKey('raw',decode(file.key),'AES-GCM',false,['decrypt']);
  return crypto.subtle.decrypt({name:'AES-GCM',iv:decode(file.iv),additionalData:new TextEncoder().encode(nonce)},
    key, decode(blob));
}

export async function openChannel({auth, id, room, members, passphrase, password, otp, replace=false}) {
  await C.initAsync();
  const slot = 'ppa.device.v1.' + id;
  const did = (replace ? null : localStorage.getItem(slot)) || uuid();
  check(passphrase.length >= 16 && passphrase !== password,'Gunakan frasa perangkat tersendiri minimal 16 karakter.');
  const machine = await C.OlmMachine.initialize(uid(id),new C.DeviceId(did),slot+'.'+did,passphrase);
  const api = (path, body) => auth('/api/sealed/'+path, body ? json(body) : {});
  const ack = (r, response) => machine.markRequestAsSent(r.id,r.type,JSON.stringify(response));
  const directory = () => api('directory?room='+encodeURIComponent(room));
  const name = mx(id);
  const identity = machine.identityKeys.ed25519.toBase64();
  const devices = new Map();
  const ids = () => members.map(uid);
  let initial, after = 0;
  const handled = new Set();
  async function refresh() {
    const state = await directory();
    check(state.members.length===members.length && state.members.every(i=>members.includes(i)),
      'Keanggotaan berubah. Buka kembali percakapan.');
    const roster = state.devices;
    check(roster[name]?.device_id===did && roster[name].keys['ed25519:'+did]===identity,
      'Perangkat tidak lagi terdaftar.');
    const audience = Object.fromEntries(Object.entries(roster).map(([k,v])=>[k,v.device_id]));
    const signature = JSON.stringify(roster);
    check(!initial || signature===initial,'Daftar perangkat berubah. Tutup dan periksa ulang.');
    initial = signature;
    const query = machine.queryKeysForUsers(ids());
    await ack(query, {failures:{},device_keys:Object.fromEntries(Object.entries(roster)
      .map(([key,v])=>[key,{[v.device_id]:v}]))});
    devices.clear();
    for (const i of members) {
      const row = roster[mx(i)];
      if(!row) continue;
      const known = (await machine.getUserDevices(uid(i))).devices();
      check(known.length===1,'Daftar perangkat belum konsisten.');
      const d = known[0];
      check(d.deviceId.toString()===row.device_id && d.ed25519Key?.toBase64()===row.keys['ed25519:'+row.device_id]
        && d.curve25519Key?.toBase64()===row.keys['curve25519:'+row.device_id]);
      devices.set(i,d);
    }
    return audience;
  }
  function roster() {
    return members.map(i=>({id:i,key:devices.get(i)?.ed25519Key?.toBase64(),
      trusted:i===id || Boolean(devices.get(i)?.isLocallyTrusted())}));
  }
  async function publish() {
    for(const request of await machine.outgoingRequests()) {
      if(request.type!==C.RequestType.KeysUpload) continue;
      const b=JSON.parse(request.body);
      const response=await api('device',{did,identity:b.device_keys,prekeys:b.one_time_keys||{},
        ...(b.device_keys ? {password,otp,replace} : {})});
      await ack(request,response);
      localStorage.setItem(slot,did);
    }
  }
  try {
    const state = await directory();
    if (!replace && state.devices[name]) check(state.devices[name].device_id===did,
      'Perangkat lain terdaftar. Gunakan penggantian hanya jika diperlukan.');
    await publish();
    password = otp = passphrase = '';
    await refresh();
    await machine.receiveSyncChanges('[]',new C.DeviceLists(),new Map([['signed_curve25519',state.devices[name] && !replace ? state.count : 50]]));
    await publish();
  } catch(e) {machine.close();throw e;}
  async function send(body, file) {
    check(body.length<=4000 && (body.trim() || file));
    const audience=await refresh();
    check(members.length>1 && roster().every(d=>d.trusted && d.key),'Verifikasi semua perangkat dahulu.');
    const nonce=uuid();
    const attachment=file ? await sealFile(file,nonce) : {};
    const missing=await machine.getMissingSessions(ids());
    if(missing) {
      const wanted=JSON.parse(missing.body).one_time_keys;
      const claims={};
      for (const [key,values] of Object.entries(wanted)) {
        check(Object.keys(values).length===1 && values[audience[key]]);
        claims[key]=audience[key];
      }
      await ack(missing,await api('claim',{room,devices:claims}));
    }
    // Force a fresh Megolm session for every message, also after membership changes.
    await machine.invalidateGroupSession(roomId(room));
    const settings = new C.EncryptionSettings();
    settings.historyVisibility=C.HistoryVisibility.Joined;
    settings.rotationPeriodMessages=1n;
    settings.sharingStrategy=C.CollectStrategy.onlyTrustedDevices();
    const requests=await machine.shareRoomKey(roomId(room),ids(),settings);
    const packets={};
    for(const r of requests) {
      for (const [key,values] of Object.entries(JSON.parse(r.body).messages)) {
        check(key!==name && Object.keys(values).length===1 && values[audience[key]]);
        packets[key]=values[audience[key]];
      }
    }
    check(Object.keys(packets).length===members.length-1);
    const encrypted=JSON.parse(await machine.encryptRoomEvent(roomId(room),'m.room.message',
      JSON.stringify({msgtype:'m.text',body,nonce,room,sender:id,file:attachment.file})));
    await api('send',{room,nonce,encrypted,audience,packets,blob:attachment.blob});
    for(const r of requests) await ack(r,{});
  }
  async function read() {
    await refresh();
    const output=[];
    for(let n=0;n<10;n++) {
      const page=await api('history?room='+room+'&after='+after);
      for(const row of page.events) {
        if(handled.has(row.nonce)) continue;
        const d=devices.get(row.sender);
        if (d && row.sender!==id && !d.isLocallyTrusted()) return output;
        const sender=mx(row.sender);
        const curve=d.curve25519Key.toBase64();
        try {
          check(row.encrypted.sender_key===curve && row.encrypted.device_id===d.deviceId.toString());
          if(row.packet) {
            check(row.packet.sender_key===curve && row.packet.algorithm==='m.olm.v1.curve25519-aes-sha2');
            await machine.receiveSyncChanges(JSON.stringify([{type:'m.room.encrypted',sender,content:row.packet}]),
              new C.DeviceLists(),new Map());
          }
          const decrypted=await machine.decryptRoomEvent(JSON.stringify({type:'m.room.encrypted',sender,
            content:row.encrypted,event_id:'$'+row.nonce,origin_server_ts:0}),roomId(room),
            new C.DecryptionSettings(C.TrustRequirement.Untrusted));
          check(decrypted.senderCurve25519Key===curve && decrypted.senderClaimedEd25519Key===d.ed25519Key.toBase64()
            && decrypted.senderDevice?.toString()===d.deviceId.toString() && !decrypted.forwarder);
          const value=JSON.parse(decrypted.event).content;
          check(value.room===room && value.sender===row.sender && value.nonce===row.nonce && typeof value.body==='string');
          output.push({...value,id:row.id});
        } catch {output.push({id:row.id,sender:row.sender,failed:true});}
        handled.add(row.nonce);
        after=row.id;
      }
      after=page.next;
      if(!page.more)break;
    }
    return output;
  }
  return {roster,send,read,close:()=>machine.close(),
    verify:async i=>{await devices.get(i).setLocalTrust(C.LocalTrust.Verified);return roster();},
    download:async row=>openFile((await api('file/'+row.id)).blob,row.file,row.nonce)};
}
