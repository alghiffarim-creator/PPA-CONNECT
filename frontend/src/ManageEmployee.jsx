import {useOtpTimer} from './otpTimer.js'
import React, {useEffect, useRef, useState} from 'react'

const labels = {
  revoke: ['Cabut sesi', 'Cabut sesi'],
  edit: ['Edit data karyawan', 'Simpan'],
  email: ['Ganti email', 'Kirim OTP ke email baru'],
  reset: ['Reset password', 'Reset password'],
  remove: ['Hapus karyawan', 'Hapus akun']
}

export function ManageEmployee({account, self, auth, close, saved}) {
  const dialog = useRef(null)
  const [mode, setMode] = useState(account.deviceSession ? 'revoke' : 'edit')
  const [form, setForm] = useState(account)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [timer, startTimer] = useOtpTimer('change:' + account.id)
  const staff = account.role === 'staff'
  const confirm = mode === 'revoke' || mode === 'reset' || mode === 'remove' ||
    (mode === 'edit' && (!staff || form.role !== 'staff' || form.active !== account.active))

  useEffect(() => {
    const el = dialog.current
    el.showModal()
    return () => el.close()
  }, [])

  function choose(next) {
    setError('')
    setMode(next)
  }

  async function submit(event) {
    event.preventDefault()
    if (busy || (mode === 'email' && timer)) return
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    const base = '/api/admin/accounts/' + account.id
    const [path, method, data, notice] = {
      revoke: ['/api/admin/sessions/'+account.id, 'DELETE', fields, 'Sesi dicabut.'],
      edit: [base, 'PUT', {...form, ...fields}, 'Data karyawan disimpan.'],
      email: [base + '/email', 'POST', fields, 'OTP dikirim. Email berubah setelah karyawan mengonfirmasi.'],
      reset: [base + '/reset-password', 'POST', fields, 'Password sementara disimpan.'],
      remove: [base, 'DELETE', {...fields, email:account.email}, 'Akun dihapus dari daftar dan akses dicabut.']
    }[mode]
    setBusy(true)
    setError('')
    try {
      await auth(path, {method, body:JSON.stringify(data)})
      if (mode === 'email') startTimer()
      saved(notice)
    } catch (e) {
      if (mode === 'email' && e.retryAfter) startTimer(e.retryAfter)
      else setError(e.message)
      setBusy(false)
    }
  }

  return <dialog ref={dialog} aria-labelledby="staff-heading" onCancel={e=>{e.preventDefault(); if (!busy) close()}}
    style={{width:'min(92vw,460px)',margin:'auto',padding:0,border:0,borderRadius:18,background:'var(--soft)',color:'inherit',maxHeight:'90dvh'}}>
    <form className="stack admin-edit" style={{margin:0,padding:22}} onSubmit={submit} key={mode}>
      <h2 id="staff-heading">{labels[mode][0]}</h2>
      <div style={{overflowWrap:'anywhere'}}><b>{account.name}</b><br/>{account.deviceSession ? account.device : account.email}</div>
      {mode === 'edit' && <>
        {staff && <button type="button" className="secondary" disabled={busy} onClick={()=>choose('email')}>Ganti email</button>}
        <label>Nama<input required maxLength={120} value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></label>
        <label>Departemen<input required maxLength={100} value={form.department} onChange={e=>setForm({...form,department:e.target.value})}/></label>
        <label>Peran<select disabled={self} value={form.role} onChange={e=>setForm({...form,role:e.target.value})}>
          <option value="staff">Staff</option><option value="department_admin">Admin departemen</option><option value="admin">Admin</option>
        </select></label>
        <label><input type="checkbox" disabled={self} checked={form.active} onChange={e=>setForm({...form,active:e.target.checked})}/> Aktif</label>
        {account.department !== form.department || account.role !== form.role || account.active !== form.active ?
          <small>Perubahan ini mengakhiri sesi karyawan dan mencabut Passkey lama.</small> : null}
      </>}
      {mode === 'email' && <>
        <label>Email baru<input type="email" name="email" required maxLength={190} defaultValue={account.pending_email || ''}/></label>
        <p>Karyawan membuka tautan di email baru dan memasukkan OTP serta password akunnya dalam 5 menit. Email lama tetap berlaku sampai konfirmasi.</p>
        <small>Riwayat chat tetap tersimpan. Semua sesi dan Passkey lama dicabut setelah konfirmasi. Perubahan lain di formulir edit tidak ikut disimpan.</small>
      </>}
      {mode === 'reset' && <>
        <label>Password sementara<input name="password" type="password" required minLength={14} maxLength={256} autoComplete="new-password"/></label>
        <small>Berlaku 24 jam dan wajib diganti saat masuk. Sesi dan Passkey lama dicabut.</small>
      </>}
      {mode === 'remove' && <p>Akun hilang dari daftar dan seluruh akses dicabut. Riwayat chat tetap tersimpan. Jika hanya berganti alamat, pilih Ganti email agar karyawan tetap punya akses ke riwayatnya.</p>}
      {confirm && <label>Password admin<input type="password" required name="admin_password" autoComplete="current-password"/></label>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy || (mode === 'email' && !!timer)} style={mode==='remove'?{background:'#b42336',color:'white'}:{}}>{mode === 'email' && timer ? 'Kirim ulang dalam '+timer : busy?'Memproses…':labels[mode][1]}</button>
      {mode==='edit' && !self && <button className="secondary" type="button" disabled={busy} onClick={()=>choose('reset')}>Reset password</button>}
      {mode==='edit' && staff && <button className="secondary" type="button" disabled={busy} onClick={()=>choose('remove')}>Hapus karyawan</button>}
      <button className="secondary" type="button" disabled={busy} onClick={()=>mode==='edit'||mode==='revoke'?close():choose('edit')}>{mode==='edit'||mode==='revoke'?'Batal':'Kembali'}</button>
    </form>
  </dialog>
}
