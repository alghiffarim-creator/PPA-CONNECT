import React, {useEffect, useState, useRef} from 'react'
import {Fingerprint, KeyRound} from 'lucide-react'
import {browserSupportsWebAuthn, startAuthentication, startRegistration} from '@simplewebauthn/browser'
import './passkeys.css'

const post = (data = {}) => ({method:'POST', body: JSON.stringify(data)})
const supported = () => window.isSecureContext && browserSupportsWebAuthn()
// Public credential IDs only. The server still requires a verified WebAuthn assertion.
const localKey = 'ppa.platform-credential-ids'
function localIds() {
  try {
    const ids = JSON.parse(localStorage.getItem(localKey) || '[]')
    return ids.filter(id => typeof id === 'string' && /^[a-zA-Z0-9_-]{1,1400}$/.test(id)).slice(0, 8)
  } catch { return [] }
}
function remember(id) {
  try { localStorage.setItem(localKey, JSON.stringify([...new Set([id, ...localIds()])].slice(0, 8))) }
  catch { /* Storage is optional, synced credentials still work. */ }
}
function useDevice() {
  const [available, setAvailable] = useState(null)
  useEffect(() => {
    if (supported() && PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable) {
      PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable().then(setAvailable).catch(() => {})
    }
  }, [])
  return available
}
const explain = error => {
  if (error.name === 'InvalidStateError') return 'Passkey ini sudah terdaftar.'
  if (error.name !== 'Error') return 'Verifikasi dibatalkan atau tidak tersedia. Coba lagi atau gunakan password.'
  return error.message
}

export function PasskeyLogin({auth, busy, setBusy, setError, complete, tr}) {
  const device = useDevice()
  if (!supported()) return null
  async function signIn(local) {
    setBusy(true)
    setError('')
    try {
      const optionsJSON = await auth('/api/auth/passkey/options', post(), '')
      if (local) {
        optionsJSON.hints = ['client-device']
        const ids = localIds()
        if (ids.length) optionsJSON.allowCredentials = ids.map(id => ({type:'public-key', id, transports:['internal']}))
      }
      const credential = await startAuthentication({optionsJSON})
      complete(await auth('/api/auth/passkey/login', post(credential), ''))
    } catch (e) {setError(explain(e))}
    finally {setBusy(false)}
  }
  return <div className="pk-choice">
    {device === false
      ? <small>{tr('Kunci layar belum tersedia di browser ini. Coba Chrome di HP dengan PIN aktif.', 'Device verification unavailable. Try Chrome on your phone with a screen lock.')}</small>
      : <>
        <button type="button" disabled={busy} onClick={()=>signIn(true)}>
          <Fingerprint size={22}/>{tr('Passkey di perangkat ini','Passkey on this device')}
        </button>
        <small>{tr('PIN atau biometrik yang diizinkan perangkat.', 'Use your screen lock or supported biometrics.')}</small>
        {!localIds().length && <small>{tr('Baru pertama kali? Masuk dengan password, lalu buka Pengaturan → Passkey.', 'First time? Sign in with your password, then open Settings → Passkey.')}</small>}
      </>}
    <button className="pk-other" type="button" disabled={busy} onClick={()=>signIn(false)}>
      {tr('Passkey lain atau kunci keamanan','Other passkey or security key')}
    </button>
    <span>{tr('atau gunakan password','or use your password')}</span>
  </div>
}

export function PasskeySettings({auth, hasMfa}) {
  const device = useDevice()
  const [items,setItems] = useState([])
  const [action,setAction] = useState(null)
  const [busy,setBusy] = useState(false)
  const [notice,setNotice] = useState('')
  const route = '/api/security/passkeys'
  useEffect(() => {
    let active = true
    auth(route).then(rows => {if (active) setItems(rows)})
      .catch(e => {if (active) setNotice(e.message)})
    return () => {active=false}
  }, [])
  async function submit(e) {
    e.preventDefault()
    if (busy) return
    const proof = Object.fromEntries(new FormData(e.currentTarget))
    e.currentTarget.reset()
    setBusy(true)
    setNotice('')
    try {
      if (typeof action === 'string') {
        const optionsJSON = await auth(route + '/register', post(proof))
        await enroll(auth, optionsJSON, action === 'add')
        setNotice(action === 'add' ? 'Passkey aktif. Pilih Passkey di perangkat ini saat masuk.' : 'Passkey aktif. Pilih Passkey lain saat masuk.')
      } else {
        await auth(route + '/' + action + '/remove', post(proof))
        setNotice('Passkey dicabut dan sesi lain ditutup.')
      }
      setAction(null)
      setItems(await auth(route))
    } catch(e) {setNotice(explain(e))}
    finally {setBusy(false)}
  }
  return <section className="enterprise-section pk-settings">
    <div className="enterprise-heading"><KeyRound size={24}/><div>
      <h3>Passkey</h3>
      <p>Untuk HP ini, daftarkan kunci layar. Android menentukan apakah PIN, sidik jari, atau pengenalan wajah bisa digunakan.</p>
    </div></div>
    {items.map(item => <div className="pk-row" key={item.id}>
      <span>Passkey #{item.id} · {new Date(item.created*1000).toLocaleString('id-ID')}</span>
      <button className="secondary" disabled={busy} onClick={()=>{setAction(item.id);setNotice('')}}>Cabut</button>
    </div>)}
    {action === null ? supported()
      ? <div className="enterprise-actions">
          {device === false ? <p>Verifikasi perangkat tidak terdeteksi. Aktifkan kunci layar dan buka situs ini di Chrome.</p>
          : <button className="primary" onClick={()=>{setAction('add');setNotice('')}}>Daftarkan perangkat ini</button>}
          <button className="secondary" onClick={()=>{setAction('other');setNotice('')}}>Gunakan perangkat lain atau kunci keamanan</button>
        </div>
      : <p>Gunakan browser yang mendukung passkey melalui HTTPS.</p>
    : <form key={action} className="stack" onSubmit={submit}>
      <p>{action==='other'?'Konfirmasi akun untuk mendaftarkan passkey lain.':action==='add'?'Konfirmasi akun terlebih dahulu. Masukkan PIN hanya di dialog perangkat.':'Cabut passkey #'+action+' dan tutup semua sesi lain?'}</p>
      <label>Password akun<input type="password" name="password" required autoComplete="current-password"/></label>
      {hasMfa && <label>Kode Authenticator atau pemulihan<input name="otp" required autoComplete="one-time-code"/></label>}
      <div className="enterprise-actions">
        <button disabled={busy} className="primary">{busy?'Memproses…':typeof action==='string'?'Daftarkan passkey':'Konfirmasi pencabutan'}</button>
        <button className="secondary" type="button" disabled={busy} onClick={()=>setAction(null)}>Batal</button>
      </div>
    </form>}
    {notice && <p role="status">{notice}</p>}
  </section>
}

async function enroll(auth, optionsJSON, local) {
  if (local) {
    optionsJSON = {...optionsJSON, hints:['client-device'], authenticatorSelection:{
      ...optionsJSON.authenticatorSelection, authenticatorAttachment:'platform'
    }}
  }
  const credential = await startRegistration({optionsJSON})
  await auth('/api/security/passkeys/confirm', post(credential))
  if (local) remember(credential.id)
}

export function canOfferPasskey() {
  return supported() && (navigator.userAgentData?.mobile ||
    /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1))
}

const skipKey = uid => 'ppa.passkey-offer.skip.' + uid
export function shouldPrompt({user, passkey_options: options}) {
  if (!options || !canOfferPasskey()) return false
  try { if (localStorage.getItem(skipKey(user.id))) return false } catch {}
  const ids = localIds()
  return !options.excludeCredentials?.some(key => ids.includes(key.id))
}

export function PasskeyOffer({options, auth, done, user, tr}) {
  const dialog = useRef(null)
  const device = useDevice()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [expired,setExpired] = useState(false)
  useEffect(() => {
    const timer = setTimeout(()=>setExpired(true), options.timeout - 2000)
    return ()=>clearTimeout(timer)
  }, [options])
  useEffect(()=>{
    if (device !== true) return
    const node = dialog.current
    node.showModal()
    return ()=>node.close()
  }, [device])
  function skip() {
    if (busy) return
    try { localStorage.setItem(skipKey(user.id), '1') } catch {}
    done(false)
  }
  async function register() {
    setBusy(true)
    setError('')
    try {
      await enroll(auth, options, true)
      done(true)
    } catch(e) {
      setError(explain(e))
      if (e.status || e.name === 'InvalidStateError') setExpired(true)
    } finally {setBusy(false)}
  }
  if (device !== true) return null
  return <dialog ref={dialog} className="pk-offer" aria-labelledby="pk-title"
      onCancel={e=>{e.preventDefault();skip()}}>
    <div className="pk-symbol"><Fingerprint size={34}/></div>
    <h2 id="pk-title">{tr('Daftarkan passkey di HP ini?', 'Set up a passkey on this phone?')}</h2>
    <p>{tr('Lain kali, masuk dengan PIN, sidik jari, atau wajah sesuai dukungan HP. Gunakan HP pribadi saja.', 'Next time, use your screen lock or supported biometrics. Only set this up on your own phone.')}</p>
    <p className="pk-account">{user.email}</p>
    {error&&<p role="alert">{error}</p>}
    {expired&&!busy&&<p>{tr('Lanjutkan pendaftaran melalui Pengaturan → Passkey.', 'Continue in Settings → Passkey.')}</p>}
    {(!expired||busy)&&<button className="pk-yes" disabled={busy} onClick={register}>
      {busy?tr('Menunggu verifikasi…','Waiting for verification…'):tr('Daftarkan passkey','Set up passkey')}
    </button>}
    <button disabled={busy} onClick={skip}>{tr('Nanti saja','Not now')}</button>
  </dialog>
}
