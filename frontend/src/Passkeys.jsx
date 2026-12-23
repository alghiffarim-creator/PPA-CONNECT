import React, {useEffect, useState} from 'react'
import {Fingerprint, KeyRound} from 'lucide-react'
import {browserSupportsWebAuthn, startAuthentication, startRegistration} from '@simplewebauthn/browser'
import './passkeys.css'

const post = (data = {}) => ({method:'POST', body: JSON.stringify(data)})
const supported = () => window.isSecureContext && browserSupportsWebAuthn()
const explain = error => {
  if (error.name === 'InvalidStateError') return 'Passkey ini sudah terdaftar.'
  if (error.name !== 'Error') return 'Verifikasi dibatalkan atau tidak tersedia. Coba lagi atau gunakan password.'
  return error.message
}

export function PasskeyLogin({auth, busy, setBusy, setError, complete, tr}) {
  if (!supported()) return null
  async function signIn() {
    setBusy(true)
    setError('')
    try {
      const optionsJSON = await auth('/api/auth/passkey/options', post(), '')
      const credential = await startAuthentication({optionsJSON})
      complete(await auth('/api/auth/passkey/login', post(credential), ''))
    } catch (e) {setError(explain(e))}
    finally {setBusy(false)}
  }
  return <div className="pk-choice">
    <button type="button" disabled={busy} onClick={signIn}>
      <Fingerprint size={22}/>{tr('Masuk dengan passkey','Sign in with a passkey')}
    </button>
    <small>{tr('PIN, sidik jari, atau wajah sesuai perangkat.','Use your device PIN, fingerprint or face.')}</small>
    <span>{tr('atau gunakan password','or use your password')}</span>
  </div>
}

export function PasskeySettings({auth, hasMfa}) {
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
      if (action === 'add') {
        const optionsJSON = await auth(route + '/register', post(proof))
        const credential = await startRegistration({optionsJSON})
        await auth(route + '/confirm', post(credential))
        setNotice('Passkey aktif. Saat masuk berikutnya, pilih Masuk dengan passkey.')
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
      <p>Masuk tanpa mengetik password. Perangkat menawarkan PIN, sidik jari, wajah, atau kunci keamanan yang tersedia.</p>
    </div></div>
    {items.map(item => <div className="pk-row" key={item.id}>
      <span>Passkey #{item.id} · {new Date(item.created*1000).toLocaleString('id-ID')}</span>
      <button className="secondary" disabled={busy} onClick={()=>{setAction(item.id);setNotice('')}}>Cabut</button>
    </div>)}
    {action === null ? supported()
      ? <button className="secondary" onClick={()=>{setAction('add');setNotice('')}}>Tambahkan passkey</button>
      : <p>Gunakan browser yang mendukung passkey melalui HTTPS.</p>
    : <form key={action} className="stack" onSubmit={submit}>
      <p>{action==='add'?'Konfirmasi akun terlebih dahulu. Masukkan PIN hanya di dialog perangkat.':'Cabut passkey #'+action+' dan tutup semua sesi lain?'}</p>
      <label>Password akun<input type="password" name="password" required autoComplete="current-password"/></label>
      {hasMfa && <label>Kode Authenticator atau pemulihan<input name="otp" required autoComplete="one-time-code"/></label>}
      <div className="enterprise-actions">
        <button disabled={busy} className="primary">{busy?'Memproses…':action==='add'?'Daftarkan passkey':'Konfirmasi pencabutan'}</button>
        <button className="secondary" type="button" disabled={busy} onClick={()=>setAction(null)}>Batal</button>
      </div>
    </form>}
    {notice && <p role="status">{notice}</p>}
  </section>
}
