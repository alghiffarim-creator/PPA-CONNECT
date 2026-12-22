import React, {useEffect, useRef, useState} from 'react';
import {MapPin} from 'lucide-react';

import {indoorFilter} from './waraGeometry';

const endpoint = '/api/field/me/radius';

export function RadiusShare({auth, home}) {
  const reader = useRef(auth);
  reader.current = auth;
  const [info, setInfo] = useState(null);
  const [message, setMessage] = useState('');
  const [sharing, setSharing] = useState(false);
  const [stationary, setStationary] = useState(false);
  const [sound, setSound] = useState(false);
  const [prompt, setPrompt] = useState(null);
  const session = useRef(null);
  const onHome = useRef(home);
  onHome.current = home;
  const refreshNow = useRef(null);
  const [notice, setNotice] = useState(false);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(false), 7000);
    return () => clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (home) refreshNow.current?.();
  }, [home]);

  function stop(reason) {
    const run = session.current;
    if (!run) return;
    run.audio?.close().catch(()=>{});
    setPrompt(null);
    session.current = null;
    clearTimeout(run.end);
    clearInterval(run.interval);
    clearTimeout(run.timeout);
    if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
    if (run.key) run.send('stop', {key: run.key}).catch(() => {});
    setSharing(false);
    setMessage(reason);
    setNotice(true);
  }

  useEffect(() => {
    let closed = false, pending = false;
    async function refresh() {
      if (closed || document.hidden || pending || (!onHome.current && !session.current)) return;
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
    function pause() {stop('Berbagi berhenti. Mulai lagi dari Beranda.');}
    function visibility() {if (document.hidden) pause(); else refresh();}
    refreshNow.current = refresh;
    refresh();
    const interval = setInterval(refresh, 15000);
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('pagehide', pause);
    window.addEventListener('offline', pause);
    return () => {
      closed = true;
      refreshNow.current = null;
      clearInterval(interval);
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pagehide', pause);
      window.removeEventListener('offline', pause);
      pause();
    };
  }, []);

  async function start() {
    const plan = info?.plan;
    if (plan?.policy !== 'wara-k6-musala') {
      setMessage('Peta berubah. Muat ulang halaman sebelum berbagi.');
      return;
    }
    if (plan?.scope !== 'compound-v2' || !window.confirm(
      'Sesi web menggantikan sesi aplikasi dan akan berhenti saat Anda meninggalkan tab. Bagikan perkiraan posisi GPS dan profil kepada admin radar Wara selama shift di dalam pagar Mess Wara? Admin melihat status sesi meski pin disembunyikan. Hanya musala yang dikecualikan. Lokasi di hunian, klinik dan tempat istirahat dapat terlihat saat berbagi. Penghitung diam dapat aktif di sana. Pin kembali setelah dua bacaan aman. GPS kurang akurat dapat ditampilkan sebagai estimasi yang diperhalus. Keluar pagar mengakhiri sesi. Hanya posisi terakhir hingga 45 detik. Berbagi tetap berjalan saat membuka Chat atau menu lain di PPA Connect. Tekan Hentikan berbagi untuk berhenti. Sesi berakhir saat tab disembunyikan atau ditutup.'
    )) return;
    if (session.current || document.hidden || !info?.seconds) return;
    if (!navigator.geolocation || !window.isSecureContext) {
      setMessage('GPS memerlukan browser yang mendukung lokasi dan HTTPS.');
      return;
    }
    const shift = info.shift;
    const filter = indoorFilter(plan);
    const run = {shift, version: plan.version, sequence: 0, last: -Infinity, send: (action, fields) =>
      auth(endpoint + '/' + action, {method: 'POST', keepalive: action === 'stop',
        body: JSON.stringify({shift, ...fields})})};
    if (sound && window.AudioContext) {
      try { run.audio = new AudioContext(); run.audio.resume().catch(()=>{}); } catch {}
    }
    session.current = run;
    setNotice(false);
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
      const fresh = position && Number.isFinite(position.timestamp) &&
        Date.now()-position.timestamp <= 10000 && position.timestamp <= Date.now()+1000;
      const reading = filter(fresh ? position.coords : null, fresh ? position.timestamp : Date.now());
      if (reading.status === 'duplicate') return;
      if (reading.status === 'outside') return stop('Di luar pagar Mess Wara. Berbagi dihentikan.');
      const valid = reading.status === 'inside';
      const accuracy = reading.position?.accuracy ?? position?.coords?.accuracy;
      const quality = Number.isFinite(accuracy) && accuracy>0 ? '±'+Math.ceil(accuracy)+' m' : 'belum stabil';
      if (!valid) {
        setPrompt(null);
        const reason = reading.status === 'weak' ? 'Menunggu GPS lebih akurat'
          : reading.status === 'edge' ? 'GPS belum bisa memastikan posisi di dalam pagar'
          : 'Jangkauan GPS menyentuh musala';
        setMessage(reason+' · GPS '+quality+' · margin lokal '+plan.localMargin+' m, global '+plan.margin+'–'+plan.maxMargin+' m. Pin disembunyikan. Mencoba lagi otomatis.');
      }
      // An unsafe reading supersedes even an in-flight update. The server enforces sequence order.
      if (valid && (run.pending || (!run.masked && now-run.last < (run.visible ? 4000 : 10500)))) return;
      if (!valid && run.masked && now-run.last < 10500) return;
      run.masked = !valid;
      if (!valid) run.visible = false;
      run.last = now;
      const sequence = ++run.sequence;
      run.pending = true;
      try {
        const fields = {key:run.key,sequence};
        if (valid) fields.position = {...reading.position,sampled:Math.trunc(position.timestamp)};
        else if (!fresh) fields.unavailable = true;
        const result = await run.send('inside',fields);
        if (session.current !== run || sequence !== run.sequence) return;
        run.visible = valid && result.visible;
        limit(result.seconds,now);
        watchdog();
        setPrompt(result.prompt?.id === run.answered ? null : result.prompt);
        if (result.prompt?.ring && run.rang !== result.prompt.id && run.audio?.state === 'running') {
          run.rang = result.prompt.id;
          const ac = run.audio;
          const tone = ac.createOscillator(), gain = ac.createGain();
          const t = ac.currentTime;
          tone.frequency.value = 660;
          tone.connect(gain).connect(ac.destination);
          gain.gain.setValueAtTime(0,t);
          for(const d of [0,.4,1.2,1.6]){
            gain.gain.setValueAtTime(0,t+d);
            gain.gain.linearRampToValueAtTime(.07,t+d+.03);
            gain.gain.linearRampToValueAtTime(0,t+d+.28);
          }
          tone.start();tone.stop(t+2);
        }
        if (valid) setMessage(result.visible ? (accuracy>5?'Foto tampil sebagai estimasi · Hitungan diam nonaktif · GPS ':'Berbagi aktif · Mess Wara · GPS ')+quality
          : 'Bacaan pertama diterima. Tunggu konfirmasi GPS berikutnya.');
      } catch {if (sequence === run.sequence) fail();}
      finally {if (sequence === run.sequence) run.pending = false;}
    }
    function watch() {
      if (session.current !== run) return;
      if (document.hidden || performance.now() >= run.deadline) return stop('Berbagi dijeda.');
      if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
      if (run.last !== -Infinity && performance.now()-run.last > 21000 && !run.pending) sample(null);
      run.watch = navigator.geolocation.watchPosition(sample, error => {
        if (session.current !== run) return;
        if (error.code === 1) stop('Izin lokasi ditolak atau dicabut.');
        else sample(null);
      }, {enableHighAccuracy: true, maximumAge: 0, timeout: 12000});
    }
    try {
      const sent = performance.now();
      watchdog();
      const result = await run.send('start', {stationary,accepted_policy:plan.policy,precise:true,version:plan.version,scope:plan.scope});
      if (session.current !== run) return;
      run.key = result.key;
      limit(result.seconds, sent);
      run.interval = setInterval(watch, 12500);
      watch();
    } catch {fail();}
  }

  async function reply(answer) {
    const run = session.current;
    if (!run || !prompt) return;
    try {
      await run.send('reply',{key:run.key,episode:prompt.id,answer});
      if (session.current !== run) return;
      if (answer==='Istirahat') return stop('Istirahat · berbagi lokasi dihentikan.');
      run.answered=prompt.id;
      setPrompt(null);
      setMessage('Jawaban dikirim · '+answer);
    } catch {if (session.current===run) setMessage('Jawaban belum terkirim. Periksa sesi berbagi.');}
  }

  if (sharing || notice) return <section className="location-strip" aria-label="Berbagi lokasi Wara">
    <MapPin size={17} aria-hidden="true"/>
    <span role="status">{sharing ? 'GPS Wara V10 · Web · ' : ''}{message}</span>
    {sharing && prompt && <div className="wara-question" role="alert"><strong>Admin · {prompt.reason}</strong>
      {['Sedang bekerja','Bekerja di tempat','Istirahat','Perlu bantuan'].map(a=>
        <button key={a} className="secondary" onClick={()=>reply(a)}>{a==='Istirahat'?'Istirahat dan berhenti berbagi':a}</button>)}</div>}
    {sharing ? <button className="secondary" onClick={() => stop('Berbagi dihentikan.')}>Hentikan berbagi</button>
      : <button className="secondary" onClick={() => setNotice(false)}>Tutup</button>}
  </section>;
  if (!home || !info?.shift) return null;
  return <section className="radius-share location-start">
    <div><strong><MapPin size={17}/> Mess Wara · {info.status} · sampai {info.end} WITA</strong>
      <p>Radar V10 · GPS web berhenti saat tab ditinggalkan. Agar tetap aktif saat layar terkunci, mulai dari aplikasi PPA Radar V10 yang terpasang di HP. Jangan mulai lagi di browser karena sesi web akan menggantikan sesi aplikasi. GPS kurang akurat bisa tampil sebagai estimasi.  Cakupan seluruh kompleks di dalam pagar Mess Wara. Hanya musala yang dikecualikan. Saat berbagi, posisi di hunian, klinik, dan tempat istirahat juga bisa terlihat. Pin disembunyikan saat batas belum pasti atau jangkauan GPS menyentuh musala. Admin radar melihat foto profil dan titik terakhir selama maksimal 45 detik. Berbagi berlanjut di Chat dan menu lain. Sesi berhenti saat tab disembunyikan, ditutup, atau shift dijeda.</p>
      <p>Setelah 20 menit tanpa perpindahan terukur, admin dapat meminta konfirmasi selama tab aktif.</p>
      <label><input type="checkbox" checked={stationary} onChange={e=>setStationary(e.target.checked)}/> Tugas stasioner · tanpa hitungan diam</label>
      <label><input type="checkbox" checked={sound} onChange={e=>setSound(e.target.checked)}/> Izinkan nada konfirmasi di tab ini</label>
      <strong role="status">{message || (info.seconds > 0 && !info.plan ? 'Zona belum tersedia.' : '')}</strong>
    </div>
    {info.seconds > 0 && info.plan?.scope === "compound-v2" && <button className="primary" onClick={start}>Mulai di browser ini</button>}
  </section>;
}
