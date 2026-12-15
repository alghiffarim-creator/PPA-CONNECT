import React, {useEffect, useRef, useState} from 'react';
import './radar.css';

const site = 'ppa-tanjung';
const endpoint = '/api/admin/field/' + site + '/demo';

// App refreshes its session helper on render. Only restart a read when its scope changes.
function useRadarRead(path, auth, scope) {
  const reader = useRef(auth);
  reader.current = auth;
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!scope) return;
    const controller = new AbortController();
    reader.current(path, {signal: controller.signal}).then(data => {
      if (!controller.signal.aborted) setResult({scope, data});
    }).catch(error => {
      if (!controller.signal.aborted) setResult({scope, error: error.message});
    });
    return () => controller.abort();
  }, [scope, path]);
  return scope && result?.scope === scope ? result : null;
}

export function useRadarAccess(user, token, auth) {
  const scope = user?.role === 'admin' && token ? token : null;
  const result = useRadarRead('/api/field/me/radar-access', auth, scope);
  return Boolean(result?.data?.sites?.includes(site));
}

const tones = {'Aktif': '#15744c', 'Perlu verifikasi': '#936200', 'GPS tidak pasti': '#53657b'};
const initials = name => name.split(' ').map(word => word[0]).join('');
function MapPanel({data, people, selected, select}) {
  const [zoom, setZoom] = useState(1);
  const viewport = useRef(null);
  function resize(level) {
    setZoom(Math.min(3, Math.max(1, level)));
    if (level <= 1) viewport.current?.scrollTo(0, 0);
  }
  return <section className="radar-map">
    <header><strong>Denah PPA Tanjung</strong><div>
      <button disabled={zoom === 1} onClick={() => resize(zoom - .5)} aria-label="Perkecil">−</button>
      <button disabled={zoom === 3} onClick={() => resize(zoom + .5)} aria-label="Perbesar">+</button>
      <button onClick={() => resize(1)}>Reset</button>
    </div></header>
    <div ref={viewport} className="radar-viewport" tabIndex={0} aria-label="Denah yang dapat digeser saat diperbesar">
      <svg viewBox="0 0 660 668.6" style={{width: zoom * 100 + '%'}} aria-label="Posisi simulasi">
        <image href={data.map} x="-84" y="-147" width="1100" height="900"/>
        {people.filter(person => person.point).map(person =>
          <g key={person.id} transform={'translate(' + person.point.join(' ') + ')'}
            role="button" tabIndex={0} aria-label={person.name + ', ' + person.status}
            aria-pressed={selected?.id === person.id} onClick={() => select(person.id)}
            onKeyDown={e => {if (['Enter', ' '].includes(e.key)) {e.preventDefault(); select(person.id);}}}>
            <title>{person.name} · {person.status} · {person.sample}</title>
            <circle r={selected?.id === person.id ? 19 : 16} fill={tones[person.status]} stroke="white" strokeWidth="3"/>
            <text textAnchor="middle" y="5" fill="white" fontSize="14" fontWeight="700">{initials(person.name)}</text>
          </g>)}
      </svg>
    </div>
    <footer><div className="radar-legend" aria-label="Legenda status">
      {Object.entries(tones).map(([label, color]) => <span key={label}><i style={{background: color}}/>{label}</span>)}
    </div>Belakang / gudang di atas · Depan / gerbang di bawah<br/>Luas acuan ±4.412,6 m² · Denah skematik</footer>
  </section>;
}

export function RadarPage({auth}) {
  const [attempt, retry] = useState(1);
  const result = useRadarRead(endpoint, auth, attempt);
  const [query, search] = useState('');
  const [shift, setShift] = useState('');
  const [status, setStatus] = useState('');
  const [id, select] = useState(null);
  if (result?.error) return <div role="alert">{result.error} <button onClick={() => retry(attempt + 1)}>Coba lagi</button></div>;
  if (!result?.data) return <p role="status">Memuat denah…</p>;
  const data = result.data;
  const people = data.people.filter(p => p.name.toLowerCase().includes(query.trim().toLowerCase())
    && (!shift || p.shift === shift) && (!status || p.status === status));
  const person = people.find(p => p.id === id) || people[0];
  return <div className="radar-board">
    <header><b>DEMO</b> PPA Tanjung · Snapshot simulasi {data.snapshot}</header>
    <div className="radar-kpis">
      <span><strong>{data.people.length}</strong>Karyawan simulasi</span>
      <span><strong>{data.people.filter(p => p.point).length}</strong>Posisi valid</span>
      <span><strong>{data.people.filter(p => p.status === 'Perlu verifikasi').length}</strong>Perlu verifikasi</span>
    </div>
    <div className="radar-filters">
      <label>Cari nama<input value={query} onChange={e => search(e.target.value)}/></label>
      <label>Shift<select aria-label="Shift" value={shift} onChange={e => setShift(e.target.value)}><option value="">Semua shift</option>
        {['Pagi','Siang'].map(s => <option key={s}>{s}</option>)}</select></label>
      <label>Status<select aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}><option value="">Semua status</option>
        {Object.keys(tones).map(s => <option key={s}>{s}</option>)}</select></label>
    </div>
    <div className="radar-layout">
      <MapPanel data={data} people={people} selected={person} select={select}/>
      <aside><h3>Karyawan lapangan</h3>{people.map(p =>
        <button key={p.id} aria-pressed={person?.id === p.id} onClick={() => select(p.id)}>
          <strong>{p.name}</strong><small style={{borderLeftColor: tones[p.status]}}>{p.status}</small>
        </button>)}
        {person ? <section aria-live="polite"><h3>{person.name}</h3>
          <p>{person.zone || 'Posisi belum dapat dipastikan'} · Shift {person.shift}</p>
          <p>Sampel {person.sample} WITA{person.accuracy && ' · Akurasi ±' + person.accuracy + ' m'}</p>
          {person.status === 'Perlu verifikasi' && <p>Posisi relatif tetap selama 20 menit. Menunggu konfirmasi tugas.</p>}
        </section> : <p role="status">Tidak ada hasil untuk filter ini.</p>}
      </aside>
    </div>
    <footer>Radius acuan 153,08 m dari Spotlight · Istirahat 12.00–13.00 · Selesai 16.50 WITA</footer>
  </div>;
}
