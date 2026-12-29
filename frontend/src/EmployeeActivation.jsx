import {useOtpTimer, retrySeconds} from './otpTimer.js'
import React, {useRef, useState} from 'react'
import './protection.css'

export function EmployeeActivation({invitation, change=false}) {
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  const [message, setMessage] = useState('')
  const password = useRef(null)
  const input = useRef(null)
  const [timer, startTimer] = useOtpTimer('activation')
  const pending = useRef(false)

  async function send(action) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setMessage('')
    const payload = {invitation}
    if (action === 'activate') payload.otp = input.current.value
    if (change) {payload.password=password.current.value; password.current.value=''}
    if (action === 'activate') input.current.value = ''
    try {
      const response = await fetch('/api/auth/employee/' + (change ? 'change-email' : action), {
        method:'POST', credentials:'omit', cache:'no-store',
        headers:{'Content-Type':'application/json','X-PPA-Client':'web'},
        body:JSON.stringify(payload)
      })
      const result = await response.json().catch(() => ({}))
      if (action === 'resend' && retrySeconds(response)) {
        startTimer(retrySeconds(response))
        return
      }
      if (!response.ok) throw Error(typeof result.detail === 'string' ? result.detail : 'Permintaan gagal. Silakan coba lagi.')
      if (action === 'activate' && result.activated) {
        history.replaceState(null, '', '/')
        setDone(result.active === false ? 'inactive' : true)
      } else if (action === 'resend' && result.pending) {
        input.current.value = ''
        startTimer()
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
      <h1>{change ? 'Email berhasil diganti' : 'Akun berhasil diaktifkan'}</h1>
      {change ? <p>{done === 'inactive' ? 'Hubungi admin untuk mengaktifkan kembali akun.' : 'Masuk kembali dengan email baru dan password akun Anda.'}</p> :
      <p>Masuk dengan email dan sandi sementara dari admin. Ganti sandi saat pertama kali masuk.</p>}
      <a href="/" style={{color:'white'}}>Masuk ke PPA CONNECT</a>
    </> : <>
      <h1>{change ? 'Konfirmasi email baru' : 'Aktivasi akun karyawan'}</h1>
      <p>Masukkan kode enam digit dari email. Kode berlaku 5 menit. Jangan bagikan kode kepada siapa pun.</p>
      <form onSubmit={event => { event.preventDefault(); send('activate') }}>
        <label>Kode OTP email
          <input ref={input} inputMode="numeric" autoComplete="one-time-code" required
            readOnly={busy} maxLength={6} pattern="[0-9]{6}" placeholder="6 digit" autoFocus/>
        </label>
        {change && <label>Password akun karyawan
          <input ref={password} type="password" autoComplete="current-password" required readOnly={busy}/>
        </label>}
        {message && <p role="status">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Memproses…' : change ? 'Ganti email' : 'Aktifkan akun'}</button>
        {change ? <small>Setelah email berubah, semua sesi lama berakhir. Minta admin mengirim ulang jika kode kedaluwarsa.</small> : <><button type="button" className="secondary" disabled={busy || !!timer} onClick={() => send('resend')}>{timer ? 'Kirim ulang dalam '+timer : 'Kirim ulang kode'}</button>
        <small>Periksa folder spam. Kode baru bisa diminta setiap 60 detik. Jika tautan kedaluwarsa, hubungi admin.</small></>}
      </form>
    </>}
  </section></main>
}
