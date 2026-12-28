import React, {useRef, useState} from 'react'
import {startAuthentication} from '@simplewebauthn/browser'
import {FirstFactorSetup} from './ProtectionPanel.jsx'

const post = (body = {}) => ({method: 'POST', headers: {'X-PPA-Invite':'1'}, body: JSON.stringify(body)})
const endpoint = '/api/admin/users'

export function EmployeeCreate({auth, user, form, close, saved, children, tr}) {
  const [step, setStep] = useState('edit')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef(false)
  const code = useRef(null)

  function back() {
    if (pending.current) return
    setError('')
    if (step === 'edit') close()
    else setStep('edit')
  }

  async function submit(event) {
    event.preventDefault()
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    try {
      let result
      if (step === 'edit' && form.role === 'staff') {
        result = await auth(endpoint + '/invite-staff', post(form))
      } else if (step === 'edit') {
        const {method} = await auth(endpoint + '/verification', post())
        if (method !== 'session') {
          if (!['setup', 'totp', 'passkey'].includes(method)) throw Error('Metode verifikasi tidak tersedia.')
          setStep(method)
          return
        }
        result = await auth(endpoint, post(form))
      } else {
        let proof
        if (step === 'totp') {
          proof = {otp: code.current.value}
          code.current.value = ''
        } else {
          const optionsJSON = await auth(endpoint + '/verification/passkey', post())
          proof = {assertion: await startAuthentication({optionsJSON})}
        }
        result = await auth(endpoint + '/verified', post({employee: form, ...proof}))
      }
      saved(result)
    } catch (e) {
      if (e.status === 409) setStep('edit')
      setError(e.name === 'NotAllowedError' ? 'Verifikasi dibatalkan. Silakan coba lagi.' : e.message)
      code.current?.focus()
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  if (step === 'setup') return <div className="modal-back" role="dialog" aria-modal="true" aria-label="Siapkan Authenticator">
    <FirstFactorSetup data={{uid: user.id}} auth={auth} employee
      close={success => setStep(success ? 'totp' : 'edit')}/>
  </div>

  const edit = step === 'edit'
  return <div className="modal-back" onClick={back}>
    <form className="modal stack" onSubmit={submit} onClick={e => e.stopPropagation()}
      role="dialog" aria-modal="true" aria-labelledby="emp-title" aria-busy={busy}>
      <div className="modal-head">
        <h2 id="emp-title">{edit ? tr('Tambah karyawan', 'Add employee') : tr('Verifikasi admin', 'Verify admin')}</h2>
        <button type="button" className="icon-btn" disabled={busy} onClick={back} aria-label={edit ? 'Tutup' : 'Kembali'}>×</button>
      </div>
      {edit ? <fieldset className="stack" disabled={busy} style={{border:0,padding:0,margin:0,minWidth:0}}>
        {children}
        <small style={{overflowWrap:'anywhere'}}>{form.role === 'staff' ? 'Klik Simpan akun untuk langsung mengirim OTP ke ' : 'Setelah verifikasi admin, OTP dikirim ke '}{form.email || 'email karyawan'}. Karyawan memasukkan kode sendiri melalui tautan di email.</small>
      </fieldset> : <>
        <p style={{overflowWrap:'anywhere'}}>Kirim undangan ke <strong>{form.email}</strong> ({form.role})</p>
        {step === 'totp' ? <>
          <label>Kode Authenticator admin
            <input ref={code} autoFocus required type="text" inputMode="numeric" autoComplete="one-time-code"
              pattern="[0-9]{6}" maxLength={6} placeholder="6 digit" readOnly={busy}/>
          </label>
          <small>Gunakan kode terbaru untuk akun admin. Jika baru mengaktifkan 2FA, tunggu kode berikutnya.</small>
        </> : <p>Konfirmasi dengan Passkey akun admin yang sedang digunakan.</p>}
      </>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Memproses…' : edit ? tr('Simpan akun','Save account') :
        step === 'totp' ? 'Verifikasi dan kirim OTP' : 'Gunakan Passkey dan kirim OTP'}</button>
      {!edit && <button type="button" className="secondary" disabled={busy} onClick={back}>Kembali ke formulir</button>}
    </form>
  </div>
}
