import React, {useState} from 'react'
import {useOtpTimer} from './otpTimer'

export function EmailProof({auth, user, action, required=false, disabled=false, value, onChange}) {
  const [time, start] = useOtpTimer('security:'+user.id+':'+action)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function send(event) {
    const password = event.currentTarget.form.elements.namedItem('password').value
    if (!password) return setMessage('Isi password akun saat ini terlebih dahulu.')
    setBusy(true)
    setMessage('')
    try {
      const result = await auth('/api/security/email/send', {
        method:'POST', body:JSON.stringify({action,password})
      })
      start(result.retry_after)
      setMessage('OTP dikirim ke '+user.email+'. Berlaku 5 menit di browser ini.')
    } catch(e) {
      if (e.retryAfter) start(e.retryAfter)
      setMessage(e.message)
    } finally {setBusy(false)}
  }
  return <>
    <button type="button" className="secondary" disabled={disabled||busy||!!time} onClick={send}>
      {busy?'Mengirim…':time?'Kirim ulang dalam '+time:'Kirim OTP ke email'}
    </button>
    {message && <small role="status">{message}</small>}
    <label>OTP email{!required && ' untuk pendaftaran perangkat'}
      <input name="otp" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6}
        disabled={disabled} required={required} value={value} onChange={onChange}/>
    </label>
  </>
}
