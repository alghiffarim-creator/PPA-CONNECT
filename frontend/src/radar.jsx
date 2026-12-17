import React, {useEffect, useRef, useState} from 'react';
import {CalendarPlus, RefreshCw, MapPinOff} from 'lucide-react';
import './radar.css';

const WaraPreview = React.lazy(() => import('./WaraPreview.jsx'));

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
  return (result?.data?.sites || []).filter(id => id === site || id === 'wara-preview');
}

const tones = {'Terjadwal': '#4088df', 'Dalam shift': '#1aaf88', 'Istirahat': '#d99825', 'Selesai': '#8191a6'};

function Portrait({person}) {
  const [broken, setBroken] = useState('');
  const initials = person.name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('');
  return <span className="radar-portrait" aria-hidden="true">{person.avatar && broken !== person.avatar
      ? <img alt="" src={person.avatar} onError={() => setBroken(person.avatar)}/>
      : initials}</span>;
}

function Marker({person, selected, select}) {
  const {x, y, zone} = person.position;
  return <button type="button" className="map-person" aria-pressed={selected}
    style={{left: x / 660 * 100 + '%', top: y / 668.6 * 100 + '%'}}
    aria-label={person.name + ', ' + zone} onClick={() => select(person.id)}>
    <Portrait person={person}/>
    <b>{person.name.split(' ')[0]}</b>
  </button>;
}

function MapPanel({src, people, sent, enabled}) {
  const [zoom, setZoom] = useState(1);
  const [selected, select] = useState(null);
  const viewport = useRef(null);
  const [, tick] = useState(0);
  const hasPoints = people.some(p => p.radius_seconds > 0);
  useEffect(() => {
    if (!hasPoints) return;
    const timer = setInterval(() => tick(n => n + 1), 500);
    return () => clearInterval(timer);
  }, [hasPoints]);
  const elapsed = (performance.now() - sent) / 1000;
  const active = people.filter(p => p.status === 'Dalam shift' && p.radius_seconds > elapsed);
  const visible = active.filter(p => enabled && p.position && p.position.age + elapsed < 45);
  const person = visible.find(p => p.id === selected);
  return <section className="radar-map">
    <header><strong>Denah PPA Tanjung</strong><div>
      <button disabled={zoom === 1} onClick={() => setZoom(zoom - .5)} aria-label="Perkecil">−</button>
      <button disabled={zoom === 3} onClick={() => setZoom(zoom + .5)} aria-label="Perbesar">+</button>
      <button onClick={() => {setZoom(1); viewport.current.scrollTo(0, 0);}}>Reset</button>
    </div></header>
    <div className="radius-roster">
      <strong>Dalam radius 153 m · {active.length}</strong>
      {!enabled && <p>Posisi GPS belum ditampilkan. Batas zona kerja dan kalibrasi denah masih perlu diverifikasi.</p>}
      {active.map(p => <details key={p.id}>
        <summary><Portrait person={p}/>{p.name}</summary>
        <p>{p.assignment} · {p.start}–{p.end} WITA</p>
      </details>)}
    </div>
    <div ref={viewport} className="radar-viewport" tabIndex={0} aria-label="Denah skematik PPA Tanjung">
      <div className="map-stage" style={{width: zoom * 100 + '%'}}>
        <svg viewBox="0 0 660 668.6" role="img" aria-label="Gudang di atas, gerbang di bawah">
          <image href={src} x="-84" y="-147" width="1100" height="900"/>
        </svg>
        {visible.map(p => <Marker key={p.id} person={p} selected={p.id === selected} select={select}/>)}
      </div>
    </div>
    <footer aria-live="polite">
      {person ? <div className="map-detail">
        <strong>{person.name} · {person.position.zone}</strong>
        <span>{person.assignment} · {person.start}–{person.end} WITA</span>
        <span>Ketelitian GPS ±{person.position.accuracy} m · {Math.floor(person.position.age + elapsed)} detik lalu</span>
        <button onClick={() => select(null)}>Tutup detail</button>
      </div> : visible.length ? <span>{visible.length} posisi · Ketuk penanda untuk detail</span>
      : <><MapPinOff size={16}/> Belum ada posisi yang dapat ditampilkan. Status radius saja tidak menampilkan titik.</>}
    </footer>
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

export function RadarPage({auth, users, access}) {
  const [preview, setPreview] = useState(false);
  const tanjung = access.includes(site);
  const wara = access.includes('wara-preview');
  const demo = wara && (preview || !tanjung);
  return <>
    {tanjung && wara && <div className="wara-tabs" role="group" aria-label="Tampilan radar">
      <button aria-pressed={!demo} onClick={() => setPreview(false)}>PPA Tanjung</button>
      <button aria-pressed={demo} onClick={() => setPreview(true)}>Pratinjau Wara · DEMO</button>
    </div>}
    {demo ? <DemoPlan auth={auth}/> : tanjung && <TanjungPage auth={auth} users={users}/>}
  </>;
}

function DemoPlan({auth}) {
  const path = '/api/admin/field/wara-preview/plan';
  const [version, refresh] = useState(0);
  const result = useRadarRead(path, auth, path, version);
  useEffect(() => {
    const recheck = () => refresh(n => n + 1);
    const timer = setInterval(recheck, 45000);
    window.addEventListener('focus', recheck);
    return () => {clearInterval(timer); window.removeEventListener('focus', recheck);};
  }, []);
  if (!result) return <p role="status">Memuat pratinjau Wara…</p>;
  if (!result.data?.demo) return <p role="alert">Pratinjau tidak tersedia. Periksa akses Wara.</p>;
  return <React.Suspense fallback={<p role="status">Memuat editor Wara…</p>}>
    <WaraPreview plan={result.data}/>
  </React.Suspense>;
}

function TanjungPage({auth, users}) {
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
      <MapPanel key={data.day} src={data.map} sent={result.sent} enabled={data.position_enabled}
        people={people.map(p => ({...p, avatar: users.find(u => u.id === p.user_id)?.avatar}))}/>
    </div>
  </div>;
}
