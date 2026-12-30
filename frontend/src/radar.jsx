import React, {useEffect, useRef, useState} from 'react';
import {CalendarPlus, RefreshCw, MapPinOff} from 'lucide-react';
import './radar.css';
import {FReference, FStudy} from './FStudy';

import {centroid,local,fromLocal} from './waraGeometry';

const site = 'mess-wara';
const endpoint = '/api/admin/field/' + site;

// App refreshes its session helper on render. Only restart a read when its scope changes.
function useRadarRead(path, auth, scope, refresh = 0, interval = 0) {
  const reader = useRef(auth);
  reader.current = auth;
  const [result, setResult] = useState(null);
  useEffect(() => {
    if (!scope) return;
    const controller = new AbortController();
    let timer, pending = false, failures = 0;
    async function read() {
      clearTimeout(timer);
      if (pending || controller.signal.aborted || (interval && document.hidden)) return;
      pending = true;
      const sent = performance.now();
      try {
        const data = await reader.current(path, {signal: controller.signal});
        failures = 0;
        if (!controller.signal.aborted) setResult({scope, data, sent});
      } catch (error) {
        failures = Math.min(3, failures + 1);
        if (!controller.signal.aborted) setResult({scope, error: error.message});
      } finally {
        pending = false;
        if (interval && !controller.signal.aborted && !document.hidden)
          timer = setTimeout(read, interval * 2 ** failures);
      }
    }
    read();
    if (interval) document.addEventListener('visibilitychange', read);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', read);
    };
  }, [scope, path, refresh, interval]);
  return scope && result?.scope === scope ? result : null;
}

export function useRadarAccess(user, token, auth) {
  const scope = user?.role === 'admin' && token ? token : null;
  const result = useRadarRead('/api/field/me/radar-access', auth, scope);
  return (result?.data?.sites || []).filter(id => id === site);
}

const wita=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Makassar',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const tones = {'Terjadwal': '#4088df', 'Dalam shift': '#1aaf88', 'Istirahat': '#d99825', 'Selesai': '#8191a6'};

function Portrait({person}) {
  const [broken, setBroken] = useState('');
  const initials = person.name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('');
  return <span className="radar-portrait" aria-hidden="true">{person.avatar && broken !== person.avatar
      ? <img alt="" src={person.avatar} onError={() => setBroken(person.avatar)}/>
      : initials}</span>;
}

function quality(position) {
  return position.accuracy > 15 ? 'Estimasi luas' : position.accuracy > 5 ? 'Estimasi' : 'GPS baik';
}

function Marker({person, selected, select, offset}) {
  const {x, y, zone} = person.position;
  return <button type="button" className="map-person" data-check={person.confirmation && !person.response ? "alert" : undefined} data-estimate={person.position.accuracy > 5} data-wide={person.position.accuracy > 15} data-model={person.position.model} data-shift={person.id} aria-pressed={selected}
    style={{translate:offset+'px 0',left: (x-120) / 680 * 100 + '%', top: (y-10) / 790 * 100 + '%'}}
    aria-label={person.name + ', ' + quality(person.position) + ', ' + zone} onClick={() => select(person.id)}>
    <Portrait person={person}/>
    <b>{person.name.split(' ')[0]}{person.position.accuracy>5 && ' · ±'+person.position.accuracy+' m'}</b>
  </button>;
}

const sharingLabels = {
  visible: 'Live',
  estimate: 'Estimasi',
  stopped: 'Shift selesai',
  paused: 'Istirahat',
  scheduled: 'Belum mulai',
  uncertain: 'Lokasi belum pasti · Pin disembunyikan',
  waiting: 'Menunggu GPS',
  unavailable: 'Offline · GPS tidak tersedia',
  idle: 'Berbagi lokasi dihentikan',
  expired: 'Koneksi terputus',
  offline: 'Offline',
};

function SharingStatus({person, sent}) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (!person.radius_seconds) return;
    const timer = setInterval(()=>tick(n=>n+1),1000);
    return () => clearInterval(timer);
  }, [person.radius_seconds]);
  const elapsed = Math.max(0,(performance.now()-sent)/1000);
  const state = person.status === 'Selesai' ? 'stopped'
    : person.status === 'Terjadwal' ? 'scheduled'
    : person.status === 'Istirahat' ? 'paused'
    : !person.radius_seconds ? (person.signal==='late' ? 'expired' : person.signal || 'idle')
    : elapsed >= person.radius_seconds || (person.position && person.position.age + elapsed >= 45) ? 'expired'
    : person.share_state === 'visible' && !person.position ? 'unavailable'
    : person.share_state === 'visible' && person.position.accuracy > 5 ? 'estimate'
    : person.share_state || 'waiting';
  return <div className="wara-presence" data-state={state}>
    <Portrait person={person}/>
    <div><strong>{person.name}</strong>
      <div className="wara-state">{sharingLabels[state]}{(state==='visible' || state==='estimate') && ' · ±'+person.position.accuracy+' m'}</div>
      {person.last_fix && <div>Pembaruan terakhir {wita.format(person.last_fix)} WITA</div>}
      {person.radius_seconds > elapsed && person.update_age != null &&
        <div>Update {Math.floor(person.update_age+elapsed)} detik lalu</div>}
    </div>
  </div>;
}

function rangePoints(estimate,plan) {
    if (!estimate?.radius || !plan.matrixXY1_to_NE_m) return null;
    const [north,east] = local([estimate.x,estimate.y],plan);
    return Array.from({length:64},(_,i)=>{
      const a=i*Math.PI/32;
      if (estimate.axes) {
        const [u,v]=estimate.axes;
        return [estimate.x,estimate.y].map((x,j)=>x+u[j]*Math.cos(a)+v[j]*Math.sin(a));
      }
      if (estimate.radiusPt) return [estimate.x+estimate.radiusPt*Math.cos(a),estimate.y+estimate.radiusPt*Math.sin(a)];
      return fromLocal([north+estimate.radius*Math.cos(a),east+estimate.radius*Math.sin(a)],plan);
    }).join(' ');
}

function MapPanel({plan, people, sent, enabled, selected, select, auth, reload, scan}) {
  const [feedback, report] = useState('');
  const [reason, choose] = useState('Konfirmasi tugas');
  const [pending, wait] = useState(false);
  async function confirmTask(p) {
    if (pending || !window.confirm('Kirim permintaan kepada '+p.name+'? Pastikan aman untuk dihubungi. Nada hanya berbunyi jika diizinkan dan tab aktif.')) return;
    wait(true);
    try {
      await auth(endpoint+'/confirm',{method:'POST',body:JSON.stringify({shift:p.id,episode:p.confirmation,reason})});
      report('Permintaan masuk antrean. Menunggu pembaruan HP.');
    } catch(e) {report(e.message)}
    finally {wait(false);reload()}
  }
  const [cx,cy] = plan.fence.length ? centroid(plan.fence) : [444,402];
  const [zoom, setZoom] = useState(1);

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
  const estimate = person?.position;
  useEffect(()=>{
    report('');
    if(selected!=null) viewport.current?.querySelector('[data-shift="'+selected+'"]')?.scrollIntoView({block:'nearest',inline:'nearest'});
  },[selected,person?.confirmation]);
  const offsets = new Map();
  const placed = [];
  const scale = (viewport.current?.querySelector('.map-stage')?.clientWidth || 440)/680;
  visible.forEach(p=>{
    const x=(p.position.x-120)*scale, y=p.position.y*scale;
    let dx=0;
    for(let i=0;i<visible.length*2+1;i++){
      const move=Math.ceil(i/2)*(i%2?1:-1)*65;
      if(x+move>22 && x+move<680*scale-22 && placed.every(([a,b])=>Math.abs(x+move-a)>58||Math.abs(y-b)>71)){dx=move;break}
    }
    placed.push([x+dx,y]);offsets.set(p.id,dx);
  });
  return <section className="radar-map">
    <header><strong>Mess Adaro Wara</strong><div>
      <button disabled={zoom === 1} onClick={() => setZoom(zoom - .5)} aria-label="Perkecil">−</button>
      <button disabled={zoom === 3} onClick={() => setZoom(zoom + .5)} aria-label="Perbesar">+</button>
      <button onClick={() => {setZoom(1); viewport.current.scrollTo(0, 0);}}>Reset</button>
    </div></header>
    {plan.fMapGuides?.length === 9 && <FStudy plan={plan}/>}
    <details className="radius-roster"><summary>{active.length} berbagi · {visible.length} pin terlihat · Info GPS</summary>

      <p>{enabled ? 'Cincin kuning menandai estimasi di atas ±5 m. Di atas ±15 m, estimasi tergolong luas. Garis menunjukkan jangkauan GPS beserta margin denah. Pin disembunyikan bila jangkauan menyentuh pagar. Area musala hanya terlihat jika pengguna menyertakannya saat mulai berbagi.' : 'Konfigurasi zona belum tersedia.'}</p>
      <div className="wara-legend" aria-label="Status berbagi">
        <span>Live</span><span>Estimasi</span><span>Koneksi terputus</span><span>Offline</span><span>Berbagi dihentikan</span>
        
      </div>
      {enabled && plan.checkErrorsM && <details><summary>Margin lokal {plan.localMargin} m · Global {plan.margin}–{plan.maxMargin} m</summary>
        <p>Kalibrasi K1–K6. Posisi K6 sepanjang jalan antara Staf 3 dan Mess F masih perkiraan. Selisih uji lokal U1 {plan.checkErrorsM.U1} m dan U2 {plan.checkErrorsM.U2} m. Di luar segitiga, posisi memakai perkiraan global. Margin adalah parameter filter, bukan jaminan akurasi GPS. Selisih di lokasi lain bisa lebih besar.</p>
      </details>}
      {visible.map(p => <button key={p.id} onClick={()=>{select(p.id); viewport.current.querySelector('[data-shift="'+p.id+'"]')?.scrollIntoView({block:"nearest",inline:"nearest"});}} aria-pressed={p.id===selected}>{p.name}</button>)}
    </details>
    <div ref={viewport} className="radar-viewport" tabIndex={0} aria-label="Denah Mess Adaro Wara">
      <div className="map-stage" style={{width: zoom * 100 + '%',maxWidth:zoom===1?'56dvh':undefined,margin:'auto'}}>
        <svg viewBox="120 10 680 790" role="img" aria-label="Gerbang di bawah, parkir internal kanan bawah">
          <image href={plan.map} x="120" y="10" width="680" height="790"/>
          <clipPath id="wara-live-fence"><polygon points={plan.fence.join(' ')}/></clipPath>
          <g clipPath="url(#wara-live-fence)">
            {scan && <g transform={'translate('+cx+' '+cy+')'}><g className="wara-sweep">
              {Array.from({length:36},(_,i)=><path key={i} transform={'rotate('+i*1.5+')'} d="M0 0 L540 0 L540 15 Z" fill="#009e82" opacity={.008*i}/>)}
              <path transform="rotate(54)" d="M0 0 H540" stroke="#00866e" strokeWidth="2"/></g></g>}
            <circle className={scan?'live-wave':''} cx={cx} cy={cy} r="20" fill="none" stroke="#0d9488" strokeWidth="2"/>
            <polygon points={plan.fence.join(' ')} fill="#16b981" fillOpacity=".035" stroke="#007354" strokeWidth="2" strokeDasharray="6 3"/>
            {visible.filter(p=>p.id===selected || p.position.accuracy>5).map(p=>{
              const tone=p.position.accuracy>5?'#b28700':'#008867';
              return <polygon key={p.id} data-gps-range="" points={rangePoints(p.position,plan)}
                fill={tone} fillOpacity={p.id===selected ? .19 : .09} stroke={tone} strokeDasharray={p.id===selected?'none':'6 4'} strokeWidth="2"/>;
            })}
          </g>
          {plan.fMapGuides?.length === 9 && <FReference points={plan.fMapGuides} labels={zoom >= 2}/>}
          {visible.map(p=>offsets.get(p.id)!==0 && <line key={p.id} x1={p.position.x} y1={p.position.y} x2={p.position.x+offsets.get(p.id)/scale} y2={p.position.y} stroke="#213b55" strokeWidth="2"/>)}
          <circle cx={cx} cy={cy} r="6" stroke="white" strokeWidth="2" fill="#ea681f"/>
        </svg>
        {visible.map(p => <Marker offset={offsets.get(p.id)} key={p.id} person={p} selected={p.id === selected} select={select}/>)}
      </div>
    </div>
    <footer aria-live="polite">
      {person ? <div className="map-detail">
        <strong>{person.name} · {quality(estimate)} · {person.position.zone}</strong>
        <span>{person.assignment} · {person.start}–{person.end} WITA</span>
        <span>Ketidakpastian lokasi ±{person.position.accuracy} m · Margin peta {estimate.margin} m · Radius perkiraan {Math.ceil(estimate.radius)} m · {Math.floor(person.position.age + elapsed)} detik lalu</span>
        {estimate.accuracy>5 && <span>Estimasi GPS · Penghitung diam nonaktif</span>}
        {person.confirmation && <div className="wara-check"><strong>{person.response || 'Perlu konfirmasi'} · {Math.floor(person.still/60)} menit tanpa perpindahan terukur</strong>
          {!person.response && <><select aria-label="Alasan" value={reason} onChange={e=>choose(e.target.value)}><option>Konfirmasi tugas</option><option>Pemeriksaan kondisi</option></select>
          <button disabled={pending} onClick={()=>confirmTask(person)}>Deringkan HP</button></>}
          <small>{person.response ? 'Konfirmasi terkait posisi saat ini.' : feedback || 'Posisi tetap perlu dikonfirmasi. Nada mengikuti izin dan tab aktif.'}</small></div>}
        <button onClick={() => select(null)}>Tutup detail</button>
      </div> : visible.length ? <span>{visible.length} posisi · Ketuk penanda untuk detail</span>
      : <><MapPinOff size={16}/> Belum ada pin. Lihat status GPS di Penugasan lapangan.</>}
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
    <label>Tugas lapangan<input required name="assignment" maxLength={120} placeholder="Contoh: Inspeksi area mess"/></label>
    <div><button type="button" className="secondary" disabled={busy} onClick={close}>Batal</button>
      <button className="primary" disabled={busy}>{busy ? 'Menyimpan…' : 'Simpan shift'}</button></div>
  </form>;
}

export function RadarPage({auth, users, access}) {
  const plan = useRadarRead(endpoint+'/plan', auth, access.includes(site) ? site : null);
  const board=useRef(null);
  const [team, showTeam]=useState(true);
  const [scan, setScan]=useState(true);
  const [wide, expand]=useState(false);
  async function toggleFull(){
    if (wide && document.fullscreenElement===board.current) await document.exitFullscreen().catch(()=>{});
    else if (!wide && board.current?.requestFullscreen) await board.current.requestFullscreen().catch(()=>{});
    expand(!wide);
  }
  useEffect(()=>{
    const changed=()=>expand(document.fullscreenElement===board.current);
    document.addEventListener('fullscreenchange',changed);
    return ()=>document.removeEventListener('fullscreenchange',changed);
  },[]);
  const [selected, select]=useState(null);
  const [clock, setClock]=useState(Date.now);
  useEffect(()=>{
    const id=setInterval(()=>setClock(Date.now()),1000);
    const exit=e=>{if(e.key==='Escape'&&!document.fullscreenElement)expand(false)};
    window.addEventListener('keydown',exit);
    return ()=>{clearInterval(id);window.removeEventListener('keydown',exit)};
  },[]);
  const [day, setDay] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [query, search] = useState('');
  const [status, setStatus] = useState('');
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const reload = () => setRefresh(n => n + 1);
  const path = endpoint + '/overview' + (day ? '?day=' + day : '');
  const result = useRadarRead(path, auth, path, refresh, 5000);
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
  if (plan?.error) return <p role="alert">{plan.error}</p>;
  if (!plan?.data) return <p role="status">Memuat denah Wara…</p>;
  if (result?.error) return <div role="alert">{result.error} <button onClick={reload}>Coba lagi</button></div>;
  if (!result?.data) return <p role="status">Memuat jadwal…</p>;
  const data = result.data;
  const people = data.people.filter(p => p.name.toLowerCase().includes(query.trim().toLowerCase())
    && (!status || p.status === status));
  const elapsed=(performance.now()-result.sent)/1000;
  const active=data.people.filter(p=>p.status==='Dalam shift');
  const sharing=active.filter(p=>p.radius_seconds>elapsed);
  const pins=sharing.filter(p=>data.position_enabled && p.position && p.position.age+elapsed<45);
  const checks=pins.filter(p=>p.confirmation && !p.response);
  return <div ref={board} className={'radar-board wara12'+(wide?' expanded':'')+(team?'':' no-team')}>
    <header><b>Live Radar {plan.data.calibration} · Mess Wara</b>
      <time>{wita.format(clock)} WITA</time>
      <button aria-pressed={team} onClick={()=>showTeam(!team)}>Tim</button>
      <button aria-pressed={scan} onClick={()=>setScan(!scan)}>Sapuan</button>
      <button onClick={toggleFull}>{wide?'Kembali':'Layar penuh'}</button>
      <button onClick={reload} aria-label="Perbarui jadwal"><RefreshCw size={16}/></button>
    </header>
    <div className="radar-filters">
      <label>Tanggal shift<input type="date" value={data.day} disabled={busy || editing}
        onChange={e => {setDay(e.target.value); setError('');}}/></label>
      <label>Cari nama<input value={query} onChange={e => search(e.target.value)}/></label>
      <label>Status<select aria-label="Status" value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">Semua status</option>
        {Object.keys(tones).map(s => <option key={s}>{s}</option>)}</select></label>
    </div>
    <div className="radar-kpis">
      <span><strong>{active.length}</strong>Dalam shift</span>
      <span><strong>{sharing.length}</strong>Berbagi</span>
      <span><strong>{pins.length}</strong>Pin terlihat</span>
      <button disabled={!checks.length} onClick={()=>{search('');setStatus('');select(checks[0].id);showTeam(true)}}><strong>{checks.length}</strong>Perlu konfirmasi</button>
    </div>
    <div className="radar-layout">
      <MapPanel key={data.day} selected={selected} select={select} auth={auth} reload={reload} scan={scan}
        plan={plan.data} sent={result.sent} enabled={data.position_enabled}
        people={people.map(p => ({...p, avatar: users.find(u => u.id === p.user_id)?.avatar}))}/>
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
          {p.status === 'Dalam shift'
            ? <SharingStatus person={{...p,avatar:users.find(u=>u.id===p.user_id)?.avatar}} sent={result.sent}/>
            : <strong>{p.name}</strong>}
          <small style={{borderLeftColor: tones[p.status]}}>{p.status} · {p.start}–{p.end} WITA</small>
          <p>{p.assignment}</p>
          {pins.includes(p) && <button className="secondary" aria-pressed={selected===p.id} onClick={()=>{select(p.id);board.current.querySelector('.radar-map')?.scrollIntoView({block:'nearest'})}}>
            {p.response || (p.confirmation?'Perlu konfirmasi':'Lihat pin')}</button>}

          {p.status !== 'Selesai' && !editing && <button className="secondary" disabled={busy} onClick={() => {
            if (window.confirm('Batalkan shift ' + p.name + ' tanggal ' + data.day + ' pukul ' + p.start + '?')) save(null, p.id);
          }}>Batalkan shift</button>}
        </section>)}
      </aside>
    </div>
  </div>;
}
