import React,{useEffect,useState} from 'react';
import {Bell,BellRing,Smartphone,Volume2} from 'lucide-react';
const post=data=>({method:'POST',body:JSON.stringify(data)});
const supported=()=>window.isSecureContext&&'serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window;
function bytes(s){return Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-s.length%4)%4)),c=>c.charCodeAt(0))}
function equalKey(sub,key){const a=sub.options?.applicationServerKey;if(!a)return true;const b=new Uint8Array(a);return b.length===key.length&&b.every((v,i)=>v===key[i])}
async function registration(){
 await navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'});
 let timer;try{return await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Service worker belum aktif. Muat ulang aplikasi.')),10000)})])}finally{clearTimeout(timer)}
}
export async function disableBrowserPush(){
 if(!supported())return;
 try{const r=await navigator.serviceWorker.getRegistration('/');const sub=await r?.pushManager.getSubscription();if(sub)await sub.unsubscribe()}catch{}
 try{await navigator.clearAppBadge?.()}catch{}
}
export function PushSettings({auth,user,sound,toggleSound,testSound,onActive}){
 const [reg,setReg]=useState(null),[key,setKey]=useState(null),[sub,setSub]=useState(null),[registered,setRegistered]=useState(false),[busy,setBusy]=useState(true),[message,setMessage]=useState(''),[failure,setFailure]=useState('');
 const [reload,setReload]=useState(0);
 useEffect(()=>{if(!busy)onActive?.(registered)},[registered,busy]);
 useEffect(()=>{let live=true;async function init(){setBusy(true);setFailure('');setReg(null);setKey(null);setRegistered(false);try{
 if(!supported())throw Error(!window.isSecureContext?'Gunakan HTTPS yang dipercaya perangkat.':'Browser belum mendukung Web Push. Di iPhone, pasang PPA CONNECT ke Layar Utama dan buka dari ikonnya.');
 const cfg=await auth('/api/push/config');if(!cfg.available)throw Error(cfg.reason||'Web Push belum tersedia');
 const r=await registration(),s=await r.pushManager.getSubscription(),k=bytes(cfg.public_key);
 const active=s&&equalKey(s,k)?await auth('/api/push/status',post({endpoint:s.endpoint})):null;
 if(live){setReg(r);setKey(k);setSub(s);setRegistered(!!active?.registered&&Notification.permission==='granted');if(Notification.permission==='denied')setFailure('Izin notifikasi diblokir. Izinkan melalui pengaturan situs atau aplikasi HP.');}
 }catch(e){if(live)setFailure(e.message)}finally{if(live)setBusy(false)}}init();return()=>{live=false}},[user.id,reload]);
 async function enable(){if(!reg||!key||busy)return;setBusy(true);setMessage('');setFailure('');try{
 if(Notification.permission==='denied')throw Error('Izin diblokir. Ubah izin notifikasi di pengaturan browser/HP.');
 if(sub&&!equalKey(sub,key)){await sub.unsubscribe();setSub(null);setRegistered(false);setMessage('Kunci server berubah. Tekan Aktifkan sekali lagi.');return}
 // subscribe is invoked directly by the button gesture, not from an automatic effect.
 const s=sub||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});setSub(s);
 await auth('/api/push/subscribe',post(s.toJSON()));setRegistered(true);setMessage('Notifikasi perangkat aktif. Tekan Tes notifikasi HP lalu kunci layar.');
 }catch(e){setFailure(e.message||'Gagal mengaktifkan notifikasi');setRegistered(false)}finally{setBusy(false)}}
 async function disable(){if(!sub||busy)return;setBusy(true);setFailure('');setMessage('');try{await auth('/api/push/unsubscribe',post({endpoint:sub.endpoint}));setRegistered(false);await sub.unsubscribe();setSub(null);setMessage('Notifikasi perangkat dinonaktifkan.')}catch(e){setFailure(e.message)}finally{setBusy(false)}}
 async function test(){if(!registered||!sub||busy)return;setBusy(true);setFailure('');setMessage('');try{await auth('/api/push/test',post({endpoint:sub.endpoint}));setMessage('Layanan push menerima tes. Periksa notifikasi sistem; bunyi mengikuti volume dan mode HP.')}catch(e){setFailure(e.message)}finally{setBusy(false)}}
 return <div className="notification-settings"><h3><BellRing size={19}/> Notifikasi & suara</h3><div className="notify-setting-row"><Volume2 size={23}/><div><b>Suara saat aplikasi terbuka</b><small>Nada pesan dan panggilan masuk. Ketuk aplikasi sekali untuk mengizinkan audio.</small></div><button type="button" role="switch" aria-checked={sound} className={'notify-switch '+(sound?'on':'')} onClick={toggleSound} aria-label="Suara notifikasi"><span/></button></div><button type="button" className="secondary" onClick={testSound}><Volume2 size={17}/> Tes nada pesan</button><hr/><div className="notify-setting-row"><Smartphone size={23}/><div><b>Notifikasi saat layar terkunci</b><small>Web Push · Pesan, panggilan, tugas baru · Android / iPhone PWA</small></div><span className={'notify-state '+(registered?'enabled':'')}>{registered?'Aktif':busy?'Memeriksa…':'Belum aktif'}</span></div><p>Notifikasi hanya menampilkan informasi umum, tanpa isi pesan atau nama pengirim. Server dan perangkat harus terhubung internet. Izin, bunyi, getaran dan mode Jangan Ganggu diatur oleh sistem HP. Daftarkan ulang setelah login baru (sesi 12 jam).</p><div className="settings-row notify-buttons">{registered?<button type="button" disabled={busy} className="secondary" onClick={disable}>Nonaktifkan perangkat</button>:<button type="button" disabled={busy||!key||!reg} className="primary" onClick={enable}><Bell size={17}/> Aktifkan notifikasi HP</button>}<button type="button" className="secondary" disabled={busy||!registered} onClick={test}>Tes notifikasi HP</button><button type="button" className="secondary" disabled={busy} onClick={()=>setReload(x=>x+1)}>Periksa ulang</button></div>{failure&&<div className="notify-help"><p role="alert" className="notify-failure">{failure}</p>{failure.includes('INSTALL-V3.0')&&<small>Di laptop server, matikan Python lalu jalankan INSTALL-V3.0.cmd dari folder PPA-CONNECT. Setelah berhasil, hidupkan backend kembali. Tidak perlu memasang ulang mkcert.</small>}</div>}{message&&<p role="status" className="notify-success">{message}</p>}</div>
}
