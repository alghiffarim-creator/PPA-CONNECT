import React from 'react'
import { QRCodeSVG } from 'qrcode.react'

export function AuthenticatorSetup({account, secret, children}) {
  const issuer = encodeURIComponent('PPA CONNECT')
  const email = encodeURIComponent(account.trim().toLowerCase())
  const uri = `otpauth://totp/${issuer}:${email}?secret=${encodeURIComponent(secret)}&issuer=${issuer}&algorithm=SHA1&digits=6&period=30`
  return <div>
    <p>Di Google Authenticator, ketuk <strong>+</strong>, pilih <strong>Pindai kode QR</strong>, lalu arahkan kamera ke kode ini.</p>
    <QRCodeSVG value={uri} size={244} marginSize={4} level="M"
      title="Kode QR untuk mendaftarkan PPA CONNECT di Authenticator"
      style={{display:'block', maxWidth:'100%', height:'auto', margin:'12px auto', borderRadius:8}} />
    <p>Selesaikan dalam 10 menit. Jangan bagikan QR atau kunci ini.</p>
    <details style={{margin:'12px 0'}}>
      <summary style={{cursor:'pointer'}}>Pakai satu HP? Tampilkan kunci manual</summary>
      <p>Pilih kunci berbasis waktu untuk {account}.</p>
      <code style={{display:'block',overflowWrap:'anywhere',userSelect:'all'}}>{secret}</code>
      {children}
    </details>
  </div>
}
