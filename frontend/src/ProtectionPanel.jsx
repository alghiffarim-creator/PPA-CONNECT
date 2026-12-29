import React,{useEffect,useState} from 'react'
import './protection.css'

export function ProtectionPanel({auth,user}){
  const [info,setInfo]=useState(null)
  useEffect(()=>{
    if(user.role!=='admin')return
    let live=true
    async function check(){
      try{const d=await auth('/api/admin/protection');if(live)setInfo(d)}
      catch{if(live)setInfo(null)}
    }
    check();const id=setInterval(check,60000)
    return ()=>{live=false;clearInterval(id)}
  },[user.id,user.role])
  return <section className="enterprise-section">
    {info&&<><h3>Pemantauan keamanan</h3>
      {info.auth_alert&&<p role="alert">Lonjakan percobaan masuk gagal. Periksa log audit dan sesi aktif.</p>}
      {(!info.backup_fresh||info.scanner_stale)&&<p role="alert">Periksa usia backup dan pembaruan antivirus.</p>}
      {(!info.email_ready||info.last_delivery===false)&&<p role="alert">Periksa pengiriman OTP. Periksa folder spam jika kode belum diterima.</p>}
      <p>OTP email terakhir sejak server aktif · {info.last_delivery==null?'Belum ada pengiriman':info.last_delivery?'Diterima layanan email':'Gagal dikirim'}</p>
      <p>Pengiriman gagal dalam 15 menit · {info.delivery_errors}</p>
      <p>Login gagal dalam 15 menit terakhir · {info.failures}</p>
      <p>Backup terakhir · {info.last_backup?new Date(info.last_backup*1000).toLocaleString('id-ID'):'Menunggu verifikasi'}</p>
      {Object.entries({Database:info.archive,Lampiran:info.media,'Cadangan Railway':info.recovery,Antivirus:info.scanner}).map(([label,value])=>
        <div className="security-line" key={label}><b>{label}</b><span>{value==='verified'?'Terverifikasi':value==='configured'?'Siap':'Periksa · '+value}</span></div>)}</>}
    <h3>Login aplikasi Radar</h3>
    <p>Masukkan email dan password akun yang sudah aktif di web. Akses aplikasi hanya untuk Radar selama shift. Berbagi lokasi tetap memerlukan persetujuan.</p>
  </section>
}
