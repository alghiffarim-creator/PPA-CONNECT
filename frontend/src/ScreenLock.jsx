import React, {useEffect, useLayoutEffect, useRef, useState} from 'react'
import {LockKeyhole} from 'lucide-react'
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

export function ScreenLock({auth, unlock, logout, sharing}) {
  const node=useRef(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const attempted=useRef(false)
  useLayoutEffect(()=>{
    const el=node.current
    el.showModal()
    document.body.classList.add('ppa-locked')
    return ()=>{el.close();document.body.classList.remove('ppa-locked')}
  },[])
  async function verify(proof) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      if (proof) await auth('/api/security/unlock/password',post(proof))
      else {
        const optionsJSON=await auth('/api/security/unlock/options',post({}))
        const credential=await startAuthentication({optionsJSON:{...optionsJSON,hints:['client-device']}})
        await auth('/api/security/unlock/passkey',post(credential))
      }
      if (!document.hidden) unlock()
    } catch(e) {
      setError(e.status?e.message:'Verifikasi belum berhasil. Coba lagi atau gunakan password.')
    } finally {setBusy(false)}
  }
  useEffect(()=>{
    function resume(){
      if (document.hidden || attempted.current || !window.PublicKeyCredential) return
      attempted.current=true
      verify()
    }
    resume()
    document.addEventListener('visibilitychange',resume)
    return ()=>document.removeEventListener('visibilitychange',resume)
  },[])
  return <dialog className="screen-lock" ref={node} onCancel={e=>e.preventDefault()} aria-labelledby="lock-title">
    <section>
      <LockKeyhole size={32}/>
      <h2 id="lock-title">PPA CONNECT terkunci</h2>
      <p>Verifikasi akun untuk kembali ke aplikasi.</p>
      {window.PublicKeyCredential&&<button className="primary" disabled={busy} onClick={()=>verify()}>Buka dengan passkey</button>}
      <form className="stack" onSubmit={e=>{
        e.preventDefault()
        const proof=Object.fromEntries(new FormData(e.currentTarget))
        e.currentTarget.reset()
        verify(proof)
      }}>
        <label>Password akun<input type="password" name="password" required autoComplete="current-password"/></label>
        <label>Kode 2FA jika aktif<input name="otp" autoComplete="one-time-code" maxLength={24}/></label>
        <button disabled={busy} className="secondary">Buka dengan password</button>
      </form>
      {error&&<p role="alert">{error}</p>}
      {sharing&&<button className="secondary" onClick={()=>window.dispatchEvent(new Event('ppa-stop-sharing'))}>Hentikan berbagi lokasi</button>}
      <button className="secondary" onClick={logout}>Keluar</button>
    </section>
  </dialog>
}

export function SessionAlert({auth, token, openSettings}) {
  const [alert,setAlert]=useState(null)
  const dismissed=useRef('')
  useEffect(()=>{
    let active=true, pending=false
    async function check(){
      if (document.hidden || pending) return
      pending=true
      try {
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
  },[token])
  if(!alert)return null
  const hide=()=>{dismissed.current=alert.id;setAlert(null)}
  return <aside className="session-alert" role="alert">
    Ada sesi lain yang masuk pada {new Date(alert.created*1000).toLocaleString('id-ID')}.
    <button onClick={()=>{hide();openSettings()}}>Periksa sesi</button>
    <button onClick={hide}>Tutup</button>
  </aside>
}
