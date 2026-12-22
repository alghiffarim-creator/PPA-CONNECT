import React, {useState} from 'react';

export function OwnTracks({info, auth, refresh, stationary}) {
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [resume, setResume] = useState(false);
  const ot = info.owntracks;
  const plan = info.plan;
  function download() {
    const config = {
      _type:'configuration', mode:3, url:location.origin+'/api/owntracks',
      username:'ppa', deviceId:'iphone', tid:'IP', auth:true, usePassword:true, password,
      cmd:false, allowRemoteLocation:false, remoteConfiguration:false, extendedData:false,
      encryptionKey:'', httpHeaders:'', monitoring:0, adapt:0, locatorDisplacement:0, locatorInterval:15
    };
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(config)], {type:'application/octet-stream'}));
    a.download = 'PPA-Radar.otrc';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href), 30000);
  }
  async function send(action, fields={}) {
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      const result = await auth('/api/field/me/radius/owntracks/'+action,
        {method:'POST',body:JSON.stringify(fields)});
      setPassword(result.password || '');
      setMessage(action==='stop' ? 'Akses dicabut. Matikan lokasi OwnTracks di iPhone sekarang.' :
        action==='reply' ? 'Jawaban diterima.' : result.password ? 'Unduh konfigurasi sekarang.' :
        'Sesi dimulai. Pastikan OwnTracks dalam mode Move.');
      await refresh();
    } catch (error) {
      setMessage(error.message || 'Periksa koneksi dan status sesi.');
    } finally {setBusy(false);}
  }
  function start() {
    if (!ot.paired && !window.confirm('Saya setuju menguji OwnTracks di iPhone pribadi. Data GPS termasuk zona privat dan luar shift bisa sampai ke server untuk disaring dan dibuang. Saya akan mematikan OwnTracks sendiri. Ini menggantikan sesi GPS lain.')) return;
    send('start',{shift:info.shift, version:plan.version, accepted_policy:plan.policy, scope:plan.scope,
      precise:true, stationary, auto_resume:resume, consent:'personal-server-filter-v1'});
  }
  return <div className="ot-pilot">
    <strong>OwnTracks iPhone · Uji pribadi V10.3</strong>
    <p>Admin Wara bisa melihat posisi di dalam pagar, termasuk hunian dan klinik. Koordinat di sekitar musala, saat istirahat dan di luar shift bisa sampai ke server lalu dibuang. Hentikan GPS sendiri di iPhone. Sesi ini menggantikan GPS web atau aplikasi lain.</p>
    {!ot.assigned && <p>Tambahkan akun sendiri ke shift hari ini di Radar Wara sebelum mulai.</p>}
    {info.shift && <p>{info.status} · sampai {info.end} WITA</p>}
    {ot.active && <strong role="status">{!info.seconds ? 'Radar dijeda' : ot.live ? 'Pin tampil' :
      ot.received ? 'Menunggu dua bacaan GPS aman' : 'Menunggu kiriman OwnTracks'}</strong>}
    {ot.last>0 && <p>GPS aman terakhir · {new Date(ot.last).toLocaleTimeString('id-ID',{timeZone:'Asia/Makassar'})} WITA</p>}
    {!ot.active && info.seconds>0 && plan && <>
      <label><input type="checkbox" checked={resume} onChange={e=>setResume(e.target.checked)}/> Izinkan Radar lanjut otomatis pukul 13.00 WITA jika masih dalam shift</label>
      <button className="primary" disabled={busy} onClick={start}>Setuju &amp; mulai OwnTracks</button>
    </>}
    {ot.prompt && <div>{ot.prompt.reason}
      {['Sedang bekerja','Bekerja di tempat','Perlu bantuan'].map(answer=>
        <button className="secondary" key={answer} disabled={busy} onClick={()=>send('reply',{shift:info.shift,episode:ot.prompt.id,answer})}>{answer}</button>)}</div>}
    {message && <p role="status">{message}</p>}
    {password && <>
      <button className="primary" onClick={download}>Unduh PPA-Radar.otrc</button>
      <p>File berisi kunci pribadi. Buka dari File → Bagikan → OwnTracks. Impor, lalu hapus file dari Unduhan dan Baru Dihapus. Jangan bagikan ke orang lain.</p>
    </>}
    {(ot.active || ot.paired || password) && <>
      <p>Di OwnTracks pilih Move saat bekerja. Aktifkan Selalu dan Lokasi Tepat. Saat selesai pilih Quiet dan ubah izin ke Tidak Pernah. Jika file hilang, cabut akses lalu mulai ulang.</p>
      <button className="secondary" disabled={busy} onClick={()=>send('stop')}>Hentikan Radar &amp; cabut akses</button>
    </>}
  </div>;
}
