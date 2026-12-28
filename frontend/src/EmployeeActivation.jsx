import React, {useRef, useState} from 'react'
import './protection.css'

export function EmployeeActivation({invitation}) {
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [message, setMessage] = useState('')
  const input = useRef(null)
  const pending = useRef(false)

  async function send(action) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setMessage('')
    const payload = {invitation}
    if (action === 'activate') payload.otp = input.current.value
    input.current.value = ''
    try {
      const response = await fetch('/api/auth/employee/' + action, {
        method:'POST', credentials:'omit', cache:'no-store',
        headers:{'Content-Type':'application/json','X-PPA-Client':'web'},
        body:JSON.stringify(payload)
      })
      const result = await response.json().catch(() => ({}))
      if (!response.ok) throw Error(typeof result.detail === 'string' ? result.detail : 'Permintaan gagal. Silakan coba lagi.')
      if (action === 'activate' && result.activated) {
        history.replaceState(null, '', '/')
        setDone(true)
      } else if (action === 'resend' && result.pending) {
        setMessage('Kode baru dikirim. Masukkan kode dari email terbaru.')
      } else throw Error('Status belum diketahui. Coba lagi.')
    } catch (err) {
      setMessage(err.message)
      input.current?.focus()
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return <main className="factor-page"><section className="factor-card">
    <strong>PPA CONNECT</strong>
    {done ? <>
      <h1>Akun berhasil diaktifkan</h1>
      <p>Masuk dengan email dan sandi sementara dari admin. Ganti sandi saat pertama kali masuk.</p>
      <a href="/" style={{color:'white'}}>Masuk ke PPA CONNECT</a>
    </> : <>
      <h1>Aktivasi akun karyawan</h1>
      <p>Masukkan kode enam digit dari email undangan. Kode berlaku 5 menit. Jangan bagikan kode kepada siapa pun.</p>
      <form onSubmit={event => { event.preventDefault(); send('activate') }}>
        <label>Kode OTP email
          <input ref={input} inputMode="numeric" autoComplete="one-time-code" required
            readOnly={busy} maxLength={6} pattern="[0-9]{6}" placeholder="6 digit" autoFocus/>
        </label>
        {message && <p role="status">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Memproses…' : 'Aktifkan akun'}</button>
        <button type="button" className="secondary" disabled={busy} onClick={() => send('resend')}>Kirim ulang kode</button>
        <small>Periksa folder spam. Kode baru bisa diminta setiap 60 detik. Jika tautan kedaluwarsa, hubungi admin.</small>
      </form>
    </>}
  </section></main>
}
