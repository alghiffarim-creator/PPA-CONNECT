import React, {useEffect, useRef, useState} from 'react';
import {MapPin} from 'lucide-react';

import {inParking, fromLocal} from './waraGeometry';

const endpoint = '/api/field/me/radius';

function locate({latitude, longitude, accuracy}, plan) {
  const {projection, margin} = plan;
  const [lat,lon] = projection.referenceLatLon;
  const [m,n] = projection.metresPerDegreeLatLon;
  const north = (latitude-lat)*m, east = (longitude-lon)*n;
  if (![north,east,accuracy].every(Number.isFinite) || accuracy <= 0 || accuracy > 8)
    return 'GPS belum cukup akurat.';
  const xy = fromLocal([north,east],projection);
  if (!inParking(xy,accuracy,plan))
    return 'Di luar zona atau terlalu dekat batas parkir. GPS ±'+Math.ceil(accuracy)+' m ditambah margin peta '+margin.toFixed(1)+' m.';
  return {east,north,accuracy};
}

export function RadiusShare({auth}) {
  const reader = useRef(auth);
  reader.current = auth;
  const [info, setInfo] = useState(null);
  const [message, setMessage] = useState('');
  const [sharing, setSharing] = useState(false);
  const session = useRef(null);

  function stop(reason) {
    const run = session.current;
    if (!run) return;
    session.current = null;
    clearTimeout(run.end);
    clearInterval(run.interval);
    clearTimeout(run.timeout);
    if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
    if (run.key) run.send('stop', {key: run.key}).catch(() => {});
    setSharing(false);
    setMessage(reason);
  }

  useEffect(() => {
    let closed = false, pending = false;
    async function refresh() {
      if (closed || document.hidden || pending) return;
      pending = true;
      try {
        const data = await reader.current(endpoint);
        if (closed) return;
        setInfo(data);
        if (session.current && (!data.seconds || data.shift !== session.current.shift || data.plan?.version !== session.current.version))
          stop('Shift dijeda atau selesai.');
      } catch {
        if (!closed) {
          stop('Koneksi terputus. Berbagi berhenti.');
          setInfo(null);
        }
      } finally {pending = false;}
    }
    function pause() {stop('Berbagi dijeda. Mulai kembali saat siap.');}
    function visibility() {if (document.hidden) pause(); else refresh();}
    refresh();
    const interval = setInterval(refresh, 15000);
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('pagehide', pause);
    window.addEventListener('offline', pause);
    return () => {
      closed = true;
      clearInterval(interval);
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pagehide', pause);
      window.removeEventListener('offline', pause);
      pause();
    };
  }, []);

  async function start() {
    const plan = info?.plan;
    if (!plan || !window.confirm(
      'Bagikan titik GPS dan profil kepada admin radar Wara saat shift aktif di parkir internal? Hanya posisi terakhir hingga 45 detik. Tekan Hentikan berbagi atau tinggalkan Beranda untuk berhenti.'
    )) return;
    if (session.current || document.hidden || !info?.seconds) return;
    if (!navigator.geolocation || !window.isSecureContext) {
      setMessage('GPS memerlukan browser yang mendukung lokasi dan HTTPS.');
      return;
    }
    const shift = info.shift;
    const run = {shift, version: plan.version, sequence: 0, last: -Infinity, send: (action, fields) =>
      auth(endpoint + '/' + action, {method: 'POST', keepalive: action === 'stop',
        body: JSON.stringify({shift, ...fields})})};
    session.current = run;
    setSharing(true);
    setMessage('Memeriksa shift dan izin lokasi…');
    function limit(seconds, sent) {
      clearTimeout(run.end);
      run.deadline = sent + seconds * 1000;
      run.end = setTimeout(() => {
        if (session.current === run) stop('Jeda atau akhir shift. Berbagi berhenti.');
      }, Math.max(0, run.deadline - performance.now()));
    }
    function fail() {
      if (session.current === run) stop('Status tidak dapat diperbarui. Berbagi berhenti.');
    }
    function watchdog() {
      clearTimeout(run.timeout);
      run.timeout = setTimeout(fail, 35000);
    }
    async function sample(position) {
      if (session.current !== run) return;
      const now = performance.now();
      if (document.hidden || now >= run.deadline) return stop('Berbagi dijeda.');
      const reading = locate(position.coords, plan);
      if (typeof reading === 'string') return stop(reading+' Berbagi berhenti.');
      if (Math.abs(Date.now() - position.timestamp) > 10000) return stop('GPS kedaluwarsa.');
      if (run.pending || now - run.last < 12000) return;
      run.last = now;
      run.pending = true;
      try {
        const fields = {key: run.key, sequence: ++run.sequence};
        fields.position = {...reading, sampled: Math.trunc(position.timestamp)};
        const result = await run.send('inside', fields);
        if (session.current !== run) return;
        limit(result.seconds, now);
        watchdog();
        setMessage(result.visible ? 'Berbagi aktif · Parkir internal' : 'Bacaan pertama diterima. Tunggu konfirmasi GPS berikutnya.');
      } catch {fail();}
      finally {run.pending = false;}
    }
    function watch() {
      if (session.current !== run) return;
      if (document.hidden || performance.now() >= run.deadline) return stop('Berbagi dijeda.');
      if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
      run.watch = navigator.geolocation.watchPosition(sample, error => {
        if (session.current === run)
          stop(error.code === 1 ? 'Izin lokasi ditolak atau dicabut.' : 'GPS tidak tersedia. Berbagi berhenti.');
      }, {enableHighAccuracy: true, maximumAge: 0, timeout: 12000});
    }
    try {
      const sent = performance.now();
      watchdog();
      const result = await run.send('start', {precise:true,version:plan.version});
      if (session.current !== run) return;
      run.key = result.key;
      limit(result.seconds, sent);
      run.interval = setInterval(watch, 15000);
      watch();
    } catch {fail();}
  }

  if (!info?.shift) return null;
  return <section className="radius-share">
    <div><strong><MapPin size={17}/> Mess Wara · {info.status} · sampai {info.end} WITA</strong>
      <p>Hanya parkir internal sisi jauh dari gerbang. Admin radar melihat foto profil dan titik terakhir selama maksimal 45 detik. Berbagi berhenti saat meninggalkan Beranda atau jeda shift.</p>
      <strong role="status">{message || (info.seconds > 0 && !info.plan ? 'Zona belum tersedia.' : '')}</strong>
    </div>
    {sharing ? <button className="secondary" onClick={() => stop('Berbagi dihentikan.')}>Hentikan berbagi</button>
      : info.seconds > 0 && info.plan && <button className="primary" onClick={start}>Mulai berbagi lokasi</button>}
  </section>;
}
