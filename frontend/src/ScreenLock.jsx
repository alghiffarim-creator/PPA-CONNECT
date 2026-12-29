import {useOtpTimer} from './otpTimer.js'
import React, {useEffect, useLayoutEffect, useRef, useState} from 'react'
import {startAuthentication} from '@simplewebauthn/browser'
import './screen-lock.css'

const post = data => ({method:'POST',body:JSON.stringify(data)})
const delay = 300000

export function useBackgroundLock(token, auth) {
  const [locked, setLocked] = useState(false)
  useEffect(()=>{
    if (!token) return
    let active = true, timer, sequence = Promise.resolve()
    const key = 'ppa.hidden.' + token
    function change() {
      const hidden = document.hidden
      const now = Date.now()
      let since = now
      try {
        since = Number(localStorage.getItem(key)) || now
        if (hidden) localStorage.setItem(key, String(since))
        else localStorage.removeItem(key)
      } catch {}
      clearTimeout(timer)
      if (now - since >= delay) setLocked(true)
      if (hidden) timer = setTimeout(()=>setLocked(true), Math.max(0,delay-(now-since)))
      sequence = sequence.then(async()=>{
        if (!active) return
        const result = await auth('/api/security/visibility', {...post({hidden}),keepalive:true})
        if (active && result.locked) setLocked(true)
      }).catch(()=>{})
    }
    change()
    document.addEventListener('visibilitychange', change)
    window.addEventListener('pageshow', change)
    return ()=>{
      active=false
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', change)
      window.removeEventListener('pageshow', change)
    }
  },[token])
  return [locked,setLocked]
}

export function ScreenLock({accountId, auth, unlock, logout, sharing}) {
  const node = useRef(null)
  const field = useRef(null)
  const pending = useRef(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [email, setEmail] = useState(false)
  const [sent, setSent] = useState(false)
  const [remaining, startTimer] = useOtpTimer('unlock:' + accountId)
  useLayoutEffect(() => {
    const el = node.current
    el.showModal()
    document.body.classList.add('ppa-locked')
    return () => {el.close(); document.body.classList.remove('ppa-locked')}
  }, [])
  function choose(useEmail) {
    if (pending.current) return
    setEmail(useEmail)
    setError('')
  }
  async function verify(method) {
    if (pending.current || (method === 'send' && remaining)) return
    pending.current = true
    setBusy(method)
    setError('')
    const value = field.current?.value
    if (method !== 'send' && field.current) field.current.value = ''
    const send = (action, body = {}) => auth('/api/security/unlock/' + action, post(body))
    try {
      if (method === 'send') {
        const result = await send('email/send')
        if (field.current) field.current.value = ''
        startTimer(result.retry_after)
        setSent(true)
        return
      }
      if (method === 'password') await send('password', {password: value})
      else if (method === 'otp') await send('email/verify', {otp: value})
      else {
        const optionsJSON = await send('options')
        const credential = await startAuthentication({optionsJSON})
        await send('passkey', credential)
      }
      unlock()
    } catch (e) {
      if (method === 'send' && e.retryAfter) {
        startTimer(e.retryAfter)
        return
      }
      setError(e.status ? e.message : method === 'passkey' ?
        'Passkey tidak tersedia atau dibatalkan. Pilih password atau OTP email.' :
        'Tidak dapat terhubung. Periksa jaringan dan coba lagi.')
    } finally {
      pending.current = false
      setBusy('')
    }
  }
  const method = !email ? 'password' : sent ? 'otp' : 'send'
  return <dialog className="screen-lock" ref={node} onCancel={e=>e.preventDefault()} aria-labelledby="lock-title">
    <section>
      <div className="unlock-brand">PPA CONNECT</div>
      <h2 id="lock-title">Layar terkunci</h2>
      <p>Verifikasi akun untuk melanjutkan sesi ini.</p>
      <div className="unlock-switch" role="group" aria-label="Metode verifikasi">
        <button type="button" disabled={!!busy} aria-pressed={!email} onClick={()=>choose(false)}>Password akun</button>
        <button type="button" disabled={!!busy} aria-pressed={email} onClick={()=>choose(true)}>OTP email</button>
      </div>
      <form className="stack" onSubmit={e=>{e.preventDefault(); verify(method)}}>
        {!email ? <label>Password akun
          <input key="password" ref={field} readOnly={!!busy} type="password" autoComplete="current-password"
            maxLength={256} required placeholder="Masukkan password"/>
        </label> : sent ? <>
          <p role="status">Kode dikirim ke email akun Anda. Gunakan dalam 5 menit di browser ini.</p>
          <label>Kode OTP
            <input key="code" ref={field} readOnly={!!busy} inputMode="numeric" autoComplete="one-time-code"
              placeholder="6 digit" pattern="[0-9]{6}" maxLength={6} required autoFocus/>
          </label>
        </> : <p>Kami akan mengirim kode 6 digit ke alamat email yang terdaftar di akun Anda.</p>}
        {error && <p role="alert">{error}</p>}
        <button type="submit" className="primary" disabled={!!busy || (method === 'send' && !!remaining)}>
          {method === 'send' && remaining ? 'Kirim ulang dalam '+remaining : busy === 'send' ? 'Mengirim…' : busy ? 'Memverifikasi…' : method === 'send' ? 'Kirim OTP ke email' : 'Buka layar'}
        </button>
        {email && sent && <button type="button" disabled={!!busy || !!remaining} onClick={()=>verify('send')}>
          {remaining ? 'Kirim ulang dalam '+remaining : 'Kirim ulang kode'}
        </button>}
      </form>
      {window.PublicKeyCredential && <button className="secondary" disabled={!!busy} onClick={()=>verify('passkey')}>Buka dengan Passkey</button>}
      {sharing && <button className="secondary" onClick={()=>window.dispatchEvent(new Event('ppa-stop-sharing'))}>Hentikan berbagi lokasi</button>}
      <button className="unlock-out" disabled={!!busy} onClick={logout}>Keluar dari akun</button>
    </section>
  </dialog>
}

export function SessionAlert({auth, token, openSettings, admin}) {
  const [warning,setWarning]=useState('')
  const [alert,setAlert]=useState(null)
  const dismissed=useRef('')
  useEffect(()=>{
    let active=true, pending=false
    async function check(){
      if (document.hidden || pending) return
      pending=true
      try {
        if(admin){
          try{
            const d=await auth('/api/admin/protection')
            const problems=[]
            if(d.failures>=5)problems.push('login gagal berulang')
            if(d.scanner!=='configured')problems.push('antivirus belum siap')
            if(d.scanner_stale)problems.push('periksa pembaruan antivirus')
            if([d.archive,d.media,d.recovery,d.history].some(v=>['retry','partial','disabled'].includes(v)) ||
              (d.last_backup && Date.now()/1000-d.last_backup>46800))problems.push('backup perlu diperiksa')
            if(active)setWarning(problems.join(', '))
          }catch{if(active)setWarning('status perlindungan belum tersedia')}
        }
        const sessions=await auth('/api/security/sessions')
        const here=sessions.find(s=>s.current)
        const newer=sessions.find(s=>!s.current && s.created >= (here?.created ?? 0))
        if (active) setAlert(newer && newer.id!==dismissed.current?newer:null)
      } catch {} finally {pending=false}
    }
    check()
    const id=setInterval(check,60000)
    document.addEventListener('visibilitychange',check)
    return ()=>{active=false;clearInterval(id);document.removeEventListener('visibilitychange',check)}
  },[token,admin])
  if(!alert && !warning)return null
  const hide=()=>{dismissed.current=alert?.id;setAlert(null);setWarning('')}
  return <aside className="session-alert" role="alert">
    {warning&&<span>Perhatian admin · {warning}.</span>}
    {alert&&<span>Ada sesi lain yang masuk pada {new Date(alert.created*1000).toLocaleString('id-ID')}.</span>}
    <button onClick={()=>{hide();openSettings()}}>{warning?'Buka keamanan':'Periksa sesi'}</button>
    <button onClick={hide}>Tutup</button>
  </aside>
}
