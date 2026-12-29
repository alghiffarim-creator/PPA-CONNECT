import {EmailProof} from './SecurityEmail.jsx'
import React, {useEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {LockKeyhole, LockKeyholeOpen} from 'lucide-react';
import './sealed.css';

export function ChatSecurity({auth, user, users, peer, group}) {
  const [visible, show] = useState(false);
  const room = group ? 'g'+group.id : peer ? 'd'+[peer,user.id].sort((a,b)=>a-b).join('_') : '';
  const members = group?.member_ids || [user.id,peer];
  return <>
    <button className="icon-btn" type="button" aria-label="Keamanan pesan" title="Chat biasa · belum E2EE"
      onClick={()=>show(true)}><LockKeyholeOpen size={17}/></button>
    {visible && createPortal(<Panel key={user.id+room+members.join(',')} {...{auth,user,users,room,members}}
      title={group?.name || users.find(u=>u.id===peer)?.name || 'Umum'} close={()=>show(false)}/>,document.body)}
  </>;
}

function Panel({auth,user,users,room,members,title,close}) {
  const dialog=useRef(null), channel=useRef(null), running=useRef(false), release=useRef(null);
  const [files,allowFiles]=useState(false);
  const [available,setAvailable]=useState(false), [busy,setBusy]=useState(false);
  const [roster,setRoster]=useState(null), [rows,setRows]=useState([]), [error,setError]=useState('');
  const label=id=>users.find(u=>u.id===id)?.name || (id===user.id ? user.name : 'ID '+id);
  const active=roster?.every(d=>d.trusted && d.key);
  useEffect(()=>{
    dialog.current.showModal();
    let live=true;
    if(room) auth('/api/sealed/directory?room='+room).then(info=>{if(live){allowFiles(info.attachments_allowed===true);setAvailable(true);}})
      .catch(()=>{if(live)setError('Kanal terenkripsi tidak tersedia untuk percakapan ini.');});
    return ()=>{live=false;release.current?.();};
  },[]);
  async function task(fn) {
    if(running.current)return;
    running.current=true;setBusy(true);setError('');
    try{await fn();}
    catch(e){setError(e.status || e.message?.startsWith('Gunakan ') ? e.message :
      'Proses gagal. Periksa frasa, perangkat, keanggotaan dan koneksi. Pesan tidak dialihkan ke chat biasa.');}
    finally{running.current=false;setBusy(false);}
  }
  function unlock(e){
    e.preventDefault();
    const fields=Object.fromEntries(new FormData(e.currentTarget));
    e.currentTarget.reset();
    task(async()=>{
      if(!navigator.locks || !window.isSecureContext)throw Error('Gunakan browser modern melalui HTTPS.');
      await new Promise((resolve,reject)=>{
        navigator.locks.request('ppa.sealed.'+user.id,{ifAvailable:true},async lock=>{
          if(!lock)throw Error('Gunakan satu tab untuk kanal ini.');
          const {openChannel}=await import('./sealed');
          const c=await openChannel({auth,id:user.id,room,members,...fields,replace:!!fields.replace});
          if(!dialog.current){c.close();return resolve();}
          channel.current=c;setRoster(c.roster());
          const hold=new Promise(finish=>{release.current=finish;});
          resolve();
          await hold;
          c.close();
        }).catch(reject);
      });
    });
  }
  async function sync(){
    const batch=await channel.current.read();
    if(batch.length)setRows(old=>old.concat(batch));
  }
  useEffect(()=>{
    if(!active)return;
    const poll=()=>{if(!document.hidden)task(sync);};
    const start=setTimeout(poll,100), interval=setInterval(poll,8000);
    return ()=>{clearTimeout(start);clearInterval(interval);};
  },[active]);
  function send(e){
    e.preventDefault();
    const form=e.currentTarget;
    const text=form.elements.body.value, file=form.elements.attachment?.files[0];
    if(!text.trim() && !file)return;
    task(async()=>{
      await channel.current.send(text,file);
      form.reset();
      await sync();
    });
  }
  function download(row){
    task(async()=>{
      const buffer=await channel.current.download(row);
      const url=URL.createObjectURL(new Blob([buffer],{type:'application/octet-stream'}));
      const a=document.createElement('a');
      a.href=url;a.download=row.file.name.replace(/[\\/\u0000-\u001f\u202a-\u202e]/g,'_');
      a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
    });
  }
  return <dialog className="sealed" ref={dialog} aria-label="Keamanan pesan" onCancel={close}>
    <header><strong>{title}</strong><button className="secondary" onClick={close}>Tutup</button></header>
    <p>Chat biasa memakai enkripsi di database. Server tetap dapat membaca pesan. Untuk enkripsi ujung ke ujung, gunakan kanal khusus di chat pribadi atau grup.</p>
    {available && <>
      <h3>Kanal terenkripsi</h3>
      <p>Pesan dari panel ini dienkripsi ujung ke ujung di perangkat. Verifikasi perangkat setiap peserta sebelum mengirim.</p>
      {!roster ? <form onSubmit={unlock} autoComplete="off">
        <label>Frasa kunci lokal (minimal 16 karakter)<input name="passphrase" type="password" required minLength={16} autoComplete="new-password"/></label>
        <p>Simpan frasa secara aman. Kehilangan frasa atau data browser dapat menghilangkan akses riwayat. Reset akun tidak memulihkan kunci.</p>
        <label>Password PPA untuk pendaftaran perangkat<input name="password" type="password" autoComplete="off"/></label>
        <EmailProof action="device" auth={auth} user={user} disabled={busy}/>
        <label><input type="checkbox" name="replace"/> Ganti perangkat lama. Perangkat baru tidak memperoleh riwayat lama.</label>
        <button className="primary" disabled={busy}>Buka penyimpanan kunci</button>
      </form> : <>
        <details open={!active}><summary>Verifikasi perangkat ({roster.length})</summary>
          <p>Cocokkan seluruh sidik jari dengan pemilik perangkat secara langsung atau melalui panggilan tepercaya.</p>
          {roster.map(d=><div className="sealed-key" key={d.id}><b>{label(d.id)} · #{d.id}</b>
            <code>{d.key||'Belum terdaftar'}</code>
            {d.key && !d.trusted && <button className="secondary" disabled={busy}
              onClick={()=>task(async()=>setRoster(await channel.current.verify(d.id)))}>Sidik jari cocok</button>}
          </div>)}
        </details>
        {active && <>
          <button className="secondary" disabled={busy} onClick={()=>task(sync)}>Perbarui pesan</button>
          <div className="sealed-list">{rows.map(r=><article key={r.id}>
            <strong>{label(r.sender)}</strong>
            {r.failed ? <p>Pesan tidak dapat diverifikasi atau dibuka.</p> : <>
              <small><LockKeyhole size={13}/> Pesan terverifikasi di perangkat</small>
              <p>{r.body}</p>
              {r.file && !files && <small>Lampiran diblokir karena tidak dapat dipindai.</small>}
              {r.file && files && <button className="secondary" disabled={busy} onClick={()=>download(r)}>Unduh · {r.file.name}</button>}
            </>}
          </article>)}</div>
          <form onSubmit={send}><textarea aria-label="Pesan kanal" name="body" placeholder="Tulis pesan" maxLength={4000} disabled={busy}/>
            {files ? <><input name="attachment" type="file" disabled={busy}/>
            <small>Maksimal 10 MiB setelah enkripsi. Server tidak memindai isi file terenkripsi. Buka hanya file tepercaya.</small></> : <small>Hanya teks. Antivirus server tidak dapat memeriksa lampiran terenkripsi.</small>}
            <button className="primary" disabled={busy}>Kirim di kanal terenkripsi</button>
          </form>
        </>}
      </>}
    </>}
    {error && <p role="alert">{error}</p>}
  </dialog>;
}
