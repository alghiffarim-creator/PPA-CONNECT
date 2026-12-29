import React,{useEffect,useState} from 'react'
import {enroll} from './Passkeys'
import './protection.css'

const post=body=>({method:'POST',body:JSON.stringify(body)})

export function FirstFactorSetup({data,auth,close,employee=false,emailReady=false}) {
  const [error,setError]=useState(''), [busy,setBusy]=useState(false)
  const [manual,setManual]=useState(!data.options), [setup,setSetup]=useState(null)
  const [codes,setCodes]=useState([]), [password,setPassword]=useState(''), [otp,setOtp]=useState('')
  const call=(path,opts)=>auth(path,opts,String(data.uid))
  async function task(fn){
    setBusy(true);setError('')
    try{await fn()}catch(e){setError(e.status?e.message:'Pendaftaran dibatalkan atau perangkat belum mendukung. Coba lagi atau pilih Authenticator.')}
    finally{setBusy(false)}
  }
  function register(local){
    task(async()=>{
      await enroll(call,data.options,local)
      close('Passkey tersimpan. Tekan tombol Passkey untuk masuk.')
    })
  }
  function confirm(e){
    e.preventDefault()
    task(async()=>{
      if(!setup)setSetup(await call('/api/security/mfa/setup',post({password})))
      else{
        const d=await call('/api/security/mfa/confirm',post({password,otp}))
        setSetup(null);setPassword('');setOtp('');setCodes(d.recovery_codes)
      }
    })
  }
  return <main className="factor-page" style={employee ? {height:"auto",maxHeight:"90dvh",maxWidth:"100%",padding:0,borderRadius:20} : undefined}><section className="factor-card">
    <strong>PPA CONNECT</strong>
    {codes.length ? <>
      <h1>Simpan kode pemulihan</h1><p>Simpan di tempat aman. Setiap kode hanya berlaku sekali.</p>
      <pre>{codes.join('\n')}</pre>
      <button className="primary" onClick={()=>close('2FA aktif. Masuk dengan password dan kode Authenticator baru.')}>Sudah disimpan</button>
    </> : <>
      <h1>{employee?'Siapkan Authenticator admin':'Amankan akun kerja'}</h1>
      <p>{employee?'Selesaikan dalam 10 menit. Data karyawan tetap di formulir. Aktivasi mengakhiri sesi perangkat lain dan login email berikutnya akan diganti dengan Authenticator.':'Pilih satu cara verifikasi dalam 10 menit. Akses data kerja terbuka setelah masuk kembali.'}</p>
      {!employee && emailReady && !setup && <button className="primary" disabled={busy}
        onClick={()=>close('Masukkan password baru lalu pilih Kirim OTP ke email.')}>Lanjut dengan OTP email</button>}
      {data.options&&<>
        <button className="secondary" disabled={busy} onClick={()=>register(true)}>Daftar passkey di perangkat ini</button>
        <small>Gunakan wajah, sidik jari atau PIN sesuai dukungan perangkat.</small>
        <button className="secondary" disabled={busy} onClick={()=>register(false)}>Passkey lain atau kunci keamanan</button>
      </>}
      {!manual ? <button className="secondary" disabled={busy} onClick={()=>setManual(true)}>Gunakan Authenticator</button> :
        <form onSubmit={confirm}>
          <label>Konfirmasi password saat ini<input required type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>
          {setup&&<><p>Tambahkan {setup.account} di Authenticator dengan kunci berbasis waktu ini. Jangan bagikan kunci.</p>
          <code>{setup.secret}</code><label>Kode Authenticator<input required inputMode="numeric" pattern="[0-9]{6}" value={otp} onChange={e=>setOtp(e.target.value)}/></label></>}
          <button className="primary" disabled={busy}>{setup?'Aktifkan 2FA':'Siapkan Authenticator'}</button>
        </form>}
      {error&&<p role="alert">{error}</p>}
      <button className="secondary" disabled={busy} onClick={()=>close('')}>{employee?'Kembali ke formulir':'Kembali ke login'}</button>
    </>}
  </section></main>
}

export function ProtectionPanel({auth,user}){
  const [code,setCode]=useState(''),[error,setError]=useState(''),[info,setInfo]=useState(null)
  useEffect(()=>{
    if(!code)return
    const timer=setTimeout(()=>setCode(''),120000)
    const hide=()=>{if(document.hidden)setCode('')}
    document.addEventListener('visibilitychange',hide)
    return ()=>{clearTimeout(timer);document.removeEventListener('visibilitychange',hide)}
  },[code])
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
  async function generate(){
    setError('');setCode('')
    try{setCode((await auth('/api/security/field-code',post({}))).code)}
    catch(e){setError(e.message)}
  }
  return <section className="enterprise-section">
    {info&&<><h3>Pemantauan keamanan</h3>
      {info.auth_alert&&<p role="alert">Lonjakan percobaan masuk gagal. Periksa log audit dan sesi aktif.</p>}
      {(!info.backup_fresh||info.scanner_stale)&&<p role="alert">Periksa usia backup dan pembaruan antivirus.</p>}
      {(!info.email_ready||info.last_delivery===false)&&<p role="alert">Periksa pengiriman OTP. Gunakan passkey jika email belum diterima.</p>}
      <p>OTP email terakhir sejak server aktif · {info.last_delivery==null?'Belum ada pengiriman':info.last_delivery?'Diterima layanan email':'Gagal dikirim'}</p>
      <p>Pengiriman gagal dalam 15 menit · {info.delivery_errors}</p>
      <p>Login gagal dalam 15 menit terakhir · {info.failures}</p>
      <p>Backup terakhir · {info.last_backup?new Date(info.last_backup*1000).toLocaleString('id-ID'):'Menunggu verifikasi'}</p>
      {Object.entries({Database:info.archive,Lampiran:info.media,'Cadangan Railway':info.recovery,Antivirus:info.scanner}).map(([label,value])=>
        <div className="security-line" key={label}><b>{label}</b><span>{value==='verified'?'Terverifikasi':value==='configured'?'Siap':'Periksa · '+value}</span></div>)}</>}
    <h3>Login aplikasi Radar</h3>
    <p>Jika memakai passkey, buat kode lalu masukkan di kolom OTP aplikasi Radar bersama password. Jika 2FA aktif, gunakan kode Authenticator.</p>
    <button className="secondary" onClick={generate}>Buat kode Radar</button>
    {code&&<p role="status"><b>{code}</b> · Sekali pakai selama 2 menit. Jangan bagikan kode. Catat sebelum pindah aplikasi.</p>}
    {error&&<p role="alert">{error}</p>}
  </section>
}
