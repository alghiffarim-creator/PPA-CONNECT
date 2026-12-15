import React, {useEffect, useRef, useState} from 'react';
import {CalendarPlus, RefreshCw, MapPinOff} from 'lucide-react';
import './radar.css';

const site = 'ppa-tanjung';
const endpoint = '/api/admin/field/' + site;

// App refreshes its session helper on render. Only restart a read when its scope changes.
function useRadarRead(path, auth, scope, refresh = 0) {
  const reader = useRef(auth);
  reader.current = auth;
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!scope) return;
    const controller = new AbortController();
    const sent = performance.now();
    reader.current(path, {signal: controller.signal}).then(data => {
      if (!controller.signal.aborted) setResult({scope, data, sent});
    }).catch(error => {
      if (!controller.signal.aborted) setResult({scope, error: error.message});
    });
    return () => controller.abort();
  }, [scope, path, refresh]);
  return scope && result?.scope === scope ? result : null;
}

export function useRadarAccess(user, token, auth) {
  const scope = user?.role === 'admin' && token ? token : null;
  const result = useRadarRead('/api/field/me/radar-access', auth, scope);
  return Boolean(result?.data?.sites?.includes(site));
}

const tones = {'Terjadwal': '#4088df', 'Dalam shift': '#1aaf88', 'Istirahat': '#d99825', 'Selesai': '#8191a6'};

function MapPanel({src}) {
  const [zoom, setZoom] = useState(1);
  const viewport = useRef(null);
  return <section className="radar-map">
    <header><strong>Denah PPA Tanjung</strong><div>
      <button disabled={zoom === 1} onClick={() => setZoom(zoom - .5)} aria-label="Perkecil">−</button>
      <button disabled={zoom === 3} onClick={() => setZoom(zoom + .5)} aria-label="Perbesar">+</button>
      <button onClick={() => {setZoom(1); viewport.current.scrollTo(0, 0);}}>Reset</button>
    </div></header>
    <div ref={viewport} className="radar-viewport" tabIndex={0} aria-label="Denah skematik PPA Tanjung">
      <svg viewBox="0 0 660 668.6" style={{width: zoom * 100 + '%'}} role="img" aria-label="Gudang di atas, gerbang di bawah">
        <image href={src} x="-84" y="-147" width="1100" height="900"/>
      </svg>
    </div>
    <footer><MapPinOff size={16}/> Denah skematik · Koordinat karyawan tetap di HP</footer>
  </section>;
}

function ShiftForm({users, day, busy, submit, close}) {
  return <form className="radar-form" onSubmit={e => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget));
    submit({day, ...values, user_id: Number(values.user_id)});
  }}>
    <label>Karyawan<select name="user_id" required defaultValue="">
      <option value="" disabled>Pilih akun aktif</option>
      {users.filter(u => u.active).map(u => <option value={u.id} key={u.id}>{u.name} · {u.department} (#{u.id})</option>)}
    </select></label>
    <label>Mulai<input required type="time" name="start" max="16:49"/></label>
    <label>Selesai<input required type="time" name="end" defaultValue="16:50" max="16:50"/></label>
    <label>Tugas lapangan<input required name="assignment" maxLength={120} placeholder="Contoh: Inspeksi gudang"/></label>
    <div><button type="button" className="secondary" disabled={busy} onClick={close}>Batal</button>
      <button className="primary" disabled={busy}>{busy ? 'Menyimpan…' : 'Simpan shift'}</button></div>
  </form>;
}

function RadiusStatus({person, sent}) {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (!person.radius_seconds) return;
    const timer = setInterval(() => setNow(performance.now()), 500);
    return () => clearInterval(timer);
  }, [person.radius_seconds]);
  if (person.status !== 'Dalam shift') return null;
  const fresh = person.radius_seconds > 0 && Math.max(now, performance.now()) < sent + person.radius_seconds * 1000;
  return <p className={fresh ? 'radius-valid' : ''}>{fresh ? 'HP melaporkan dalam radius 153 m' : 'Status radius belum tersedia'}</p>;
}

export function RadarPage({auth, users}) {
  const [day, setDay] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [query, search] = useState('');
  const [status, setStatus] = useState('');
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const reload = () => setRefresh(n => n + 1);
  const path = endpoint + '/overview' + (day ? '?day=' + day : '');
  const result = useRadarRead(path, auth, path, refresh);
  useEffect(() => {
    const timer = setInterval(() => {if (!document.hidden) reload();}, 15000);
    window.addEventListener('focus', reload);
    return () => {clearInterval(timer); window.removeEventListener('focus', reload);};
  }, []);
  async function save(values, cancelId) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (cancelId) await auth(endpoint + '/shifts/' + cancelId, {method: 'DELETE'});
      else await auth(endpoint + '/shifts', {method: 'POST', body: JSON.stringify(values)});
      setEditing(false);
      search('');
      setStatus('');
      reload();
    } catch (err) {setError(err.message);}
    finally {setBusy(false);}
  }
  if (result?.error) return <div role="alert">{result.error} <button onClick={reload}>Coba lagi</button></div>;
  if (!result?.data) return <p role="status">Memuat jadwal…</p>;
  const data = result.data;
  const people = data.people.filter(p => p.name.toLowerCase().includes(query.trim().toLowerCase())
    && (!status || p.status === status));
  return <div className="radar-board">
    <header><b>PPA Tanjung</b> Jadwal lapangan · Diperbarui {data.clock} WITA
      <button onClick={reload} aria-label="Perbarui jadwal"><RefreshCw size={16}/></button></header>
    <div className="radar-filters">
      <label>Tanggal shift<input type="date" value={data.day} disabled={busy || editing}
        onChange={e => {setDay(e.target.value); setError('');}}/></label>
      <label>Cari nama<input value={query} onChange={e => search(e.target.value)}/></label>
      <label>Status<select aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">Semua status</option>
        {Object.keys(tones).map(s => <option key={s}>{s}</option>)}</select></label>
    </div>
    <div className="radar-kpis">
      <span><strong>{data.people.length}</strong>Total shift</span>
      {['Dalam shift','Istirahat'].map(s => <span key={s}><strong>{data.people.filter(p => p.status === s).length}</strong>{s}</span>)}
    </div>
    <div className="radar-layout">
      <aside><h3>Penugasan lapangan</h3>
        <p>Istirahat 12.00–13.00 · Selesai maksimal 16.50 WITA</p>
        {editing ? <ShiftForm day={data.day} users={users} submit={save} busy={busy}
          close={() => {setEditing(false); setError('');}}/> :
          <button className="primary" disabled={busy || data.day < data.today}
            onClick={() => {setDay(data.day); setEditing(true); setError('');}}>
            <CalendarPlus size={17}/> Tambah shift</button>}
        {error && <p role="alert">{error}</p>}
        {!people.length && <p role="status">{data.people.length ? 'Tidak ada hasil untuk filter ini.' : 'Belum ada penugasan pada tanggal ini.'}</p>}
        {people.map(p => <section key={p.id}>
          <strong>{p.name}</strong>
          <small style={{borderLeftColor: tones[p.status]}}>{p.status} · {p.start}–{p.end} WITA</small>
          <p>{p.assignment}</p>
          <RadiusStatus person={p} sent={result.sent}/>
          {p.status !== 'Selesai' && !editing && <button className="secondary" disabled={busy} onClick={() => {
            if (window.confirm('Batalkan shift ' + p.name + ' tanggal ' + data.day + ' pukul ' + p.start + '?')) save(null, p.id);
          }}>Batalkan shift</button>}
        </section>)}
      </aside>
      <MapPanel src={data.map}/>
    </div>
  </div>;
}
