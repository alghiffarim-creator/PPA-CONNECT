import React, {useEffect, useRef, useState} from 'react';
import {MapPin} from 'lucide-react';

const endpoint = '/api/field/me/radius';
const center = {lat: -2.1810347, lon: 115.4366752};
const radius = 153;

// WGS84 local tangent plane at Spotlight.
function classify({latitude, longitude, accuracy}, zones) {
  const north = (latitude - center.lat) * 110576;
  const east = (longitude - center.lon) * 111239;
  const distance = Math.hypot(north, east);
  if (distance > radius) return 'Di luar radius. Berbagi berhenti.';
  if (!Number.isFinite(distance) || !(accuracy > 0) || accuracy > 30 || distance + accuracy > radius)
    return 'Posisi belum cukup pasti. Berbagi berhenti.';
  if (!zones) return {};
  if (!zones.some(z => Math.hypot(east-z.east, north-z.north) + accuracy <= z.radius))
    return 'Di luar zona kerja terverifikasi. Berbagi berhenti.';
  return {east, north, accuracy};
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
        if (session.current && (!data.seconds || data.shift !== session.current.shift))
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

  async function start(precise = false) {
    const zones = precise ? info?.zones : null;
    if (precise && (!zones?.length || !window.confirm(
      'Bagikan posisi aktual kepada admin PPA Tanjung selama Beranda terbuka? Posisi terakhir ditampilkan maksimal 45 detik. Hentikan sebelum memasuki area privat.'
    ))) return;
    if (session.current || document.hidden || !info?.seconds) return;
    if (!navigator.geolocation || !window.isSecureContext) {
      setMessage('GPS memerlukan browser yang mendukung lokasi dan HTTPS.');
      return;
    }
    const shift = info.shift;
    const run = {shift, sequence: 0, last: -Infinity, send: (action, fields) =>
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
      const reading = classify(position.coords, zones);
      if (typeof reading === 'string') return stop(reading);
      if (Math.abs(Date.now() - position.timestamp) > 10000 || run.pending || now - run.last < 12000) return;
      run.last = now;
      run.pending = true;
      try {
        const fields = {key: run.key, sequence: ++run.sequence};
        if (precise) fields.position = {...reading, sampled: Math.trunc(position.timestamp)};
        const result = await run.send('inside', fields);
        if (session.current !== run) return;
        limit(result.seconds, now);
        watchdog();
        setMessage(precise ? 'Posisi aktual sedang dibagikan' : 'Berbagi aktif · Dalam radius 153 m');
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
      const result = await run.send('start', precise ? {precise: true} : {});
      if (session.current !== run) return;
      run.key = result.key;
      limit(result.seconds, sent);
      run.interval = setInterval(watch, 15000);
      watch();
    } catch {fail();}
  }

  if (!info?.shift) return null;
  return <section className="radius-share">
    <div><strong><MapPin size={17}/> PPA Tanjung · {info.status} · sampai {info.end} WITA</strong>
      <p>HP memeriksa GPS selama Beranda terbuka. Mode status radius 153 m menyimpan koordinat di HP. Status kedaluwarsa dalam 45 detik.</p>
      {info.zones?.length > 0 && <p>Jika memilih posisi aktual, admin site dapat melihat titik terakhir di zona kerja selama maksimal 45 detik.</p>}
      <p>Aktifkan di area kerja. Jeda sebelum masuk mess, masjid, atau ruang privat. Jeda otomatis 12.00–13.00 WITA.</p>
      <strong role="status">{message}</strong>
    </div>
    {sharing ? <button className="secondary" onClick={() => stop('Berbagi dihentikan.')}>Hentikan berbagi</button>
      : info.seconds > 0 && <>
          <button className="primary" onClick={() => start()}>Bagikan status radius</button>
          {info.zones?.length > 0 && <button className="secondary" onClick={() => start(true)}>Bagikan posisi aktual</button>}
        </>}
  </section>;
}
