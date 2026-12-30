import React, {useEffect, useRef, useState} from 'react';
import {MapPin} from 'lucide-react';

import {indoorFilter} from './waraGeometry';

const fullPolicy = 'wara-k6-include-musala-v1';
const endpoint = '/api/field/me/radius';

export function RadiusShare({auth, home, userId, onSharing}) {
  const storageKey = 'wara.web.10.2.' + userId;
  function save(run) {
    if (!run?.key) return;
    if (run.includeMusala) { forget(); return; }
    // Same-tab reload only. Never persist coordinates or authentication credentials.
    const {shift, version, key, sequence, expires} = run;
    try { sessionStorage.setItem(storageKey, JSON.stringify({shift, version, key, sequence, expires})); } catch {}
  }
  function forget() {
    try { sessionStorage.removeItem(storageKey); } catch {}
  }
  const reader = useRef(auth);
  reader.current = auth;
  const [info, setInfo] = useState(null);
  const [message, setMessage] = useState('');
  const [sharing, setSharing] = useState(false);
  const [stationary, setStationary] = useState(false);
  const [include,setInclude] = useState(false);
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

  useEffect(()=>{
    onSharing?.(sharing)
    const halt=()=>stop('Berbagi dihentikan.')
    window.addEventListener('ppa-stop-sharing',halt)
    return ()=>window.removeEventListener('ppa-stop-sharing',halt)
  },[sharing,onSharing])

  function stop(reason) {
    const run = session.current;
    if (!run) return;
    run.audio?.close().catch(()=>{});
    setPrompt(null);
    session.current = null;
    clearTimeout(run.end);
    forget();
    clearTimeout(run.retry);
    clearInterval(run.interval);
    clearTimeout(run.timeout);
    if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
    if (run.key) run.send('stop', {key: run.key}).catch(() => {});
    setInclude(false);
    setSharing(false);
    setMessage(reason);
    setNotice(true);
  }

  useEffect(() => {
    let closed = false, pending = false;
    let saved;
    // A new tab opened from this one can inherit a copy of sessionStorage.
    const navigation = performance.getEntriesByType?.('navigation')[0];
    if (navigation?.type === 'reload' || navigation?.type === 'back_forward' || document.wasDiscarded) {
      try { saved = JSON.parse(sessionStorage.getItem(storageKey)); } catch {}
    } else forget();
    function background() {
      const run = session.current;
      if (run) run.away = true;
    }
    async function refresh() {
      if (closed || document.hidden || pending || (!onHome.current && !session.current && !saved)) return;
      const run = session.current;
      pending = true;
      try {
        const data = await reader.current(endpoint);
        if (closed || run !== session.current) return;
        if (!data.seconds || data.musala_policy !== fullPolicy) setInclude(false);
        setInfo(data);
        if (run && !matches(data, run)) stop('Shift dijeda atau selesai.');
        if (!run && saved && !document.hidden) {
          const previous = saved;
          saved = null;
          forget();
          if (previous.expires > Date.now() && matches(data, previous) && previous.key?.length === 32 &&
              Number.isSafeInteger(previous.sequence)) start(previous, data);
        }
      } catch (error) {
        if (!closed && run === session.current) {
          run?.disconnect(error);
          setInfo(null);
        }
      } finally {pending = false;}
    }
    function resume() {
      if (document.hidden) return;
      const run = session.current;
      if (!run) return refresh();
      if (run.away || run.retry || Date.now()-run.updated > 35000) run.reconnect();
    }
    function visibility() {if (document.hidden) background(); else resume();}
    function offline() {session.current?.disconnect();}
    refreshNow.current = refresh;
    refresh();
    const interval = setInterval(refresh, 15000);
    const events = {pagehide: background, pageshow: resume, focus: resume, offline, online: resume};
    document.addEventListener('visibilitychange', visibility);
    for (const [name, fn] of Object.entries(events)) window.addEventListener(name, fn);
    return () => {
      closed = true;
      refreshNow.current = null;
      clearInterval(interval);
      document.removeEventListener('visibilitychange', visibility);
      for (const [name, fn] of Object.entries(events)) window.removeEventListener(name, fn);
      stop('Sesi berakhir.');
    };
  }, []);

  function matches(data, run) {
    return data.seconds > 0 && data.shift === run.shift && data.plan?.version === run.version &&
      (!run.includeMusala || data.musala_policy === fullPolicy) && data.plan.policy === 'wara-k6-musala' && data.plan.scope === 'compound-v2';
  }

  async function start(previous, data = info) {
    const plan = data?.plan;
    if (plan?.policy !== 'wara-k6-musala') {
      setMessage('Peta berubah. Muat ulang halaman sebelum berbagi.');
      return;
    }
    const includeMusala = !previous && include && data.musala_policy === fullPolicy;
    if (plan?.scope !== 'compound-v2' || !previous && !window.confirm(
      'Sesi web menggantikan sesi aplikasi. Bagikan perkiraan posisi GPS dan profil kepada admin radar Wara selama shift di dalam pagar Mess Wara? Admin melihat status sesi meski pin disembunyikan. ' + (includeMusala ? 'Posisi di area musala juga terlihat oleh admin selama sesi ini.' : 'Area musala tetap dikecualikan.') + ' Lokasi di hunian, klinik dan tempat istirahat dapat terlihat saat berbagi. Penghitung diam dapat aktif di sana. Pin kembali setelah dua bacaan aman. GPS kurang akurat dapat ditampilkan sebagai estimasi yang diperhalus. Keluar pagar mengakhiri sesi. Hanya posisi terakhir hingga 45 detik. Berbagi tetap berjalan saat membuka Chat atau menu lain di PPA Connect. Tekan Hentikan berbagi untuk berhenti. Jika browser mengizinkan, GPS tetap dibagikan saat tab tersembunyi. Jika dijeda, GPS tersambung otomatis saat tab ini aktif atau dimuat ulang selama sesi dan shift masih berlaku.'
    )) return;
    if (session.current || document.hidden || !data?.seconds) return;
    if (!navigator.geolocation || !window.isSecureContext) {
      setMessage('GPS memerlukan browser yang mendukung lokasi dan HTTPS.');
      return;
    }
    const shift = data.shift;
    let filter = indoorFilter(plan,includeMusala);
    const run = {shift, includeMusala, version: plan.version, sequence: previous?.sequence ?? 0, last: -Infinity,
      epoch: 0, delay: 2000, updated: Date.now(), disconnect, reconnect,
      send: (action, fields) => reader.current(endpoint + '/' + action, {
        method: 'POST', keepalive: action === 'stop',
        body: JSON.stringify({shift, ...fields})})};
    if (sound && window.AudioContext) {
      try { run.audio = new AudioContext(); run.audio.resume().catch(()=>{}); } catch {}
    }
    session.current = run;
    setNotice(false);
    setInclude(false);
    setSharing(true);
    setMessage('Memeriksa shift dan izin lokasi…');
    function limit(seconds, sent) {
      clearTimeout(run.end);
      run.expires = Math.min(run.expires ?? Infinity, sent + seconds * 1000);
      run.end = setTimeout(() => {
        if (session.current === run) stop('Jeda atau akhir shift. Berbagi berhenti.');
      }, Math.max(0, run.expires - Date.now()));
    }
    function active() {
      if (session.current !== run) return false;
      if (Date.now() < run.expires) return true;
      stop('Jeda atau akhir shift. Berbagi berhenti.');
      return false;
    }
    function reset() {
      run.epoch++;
      clearTimeout(run.retry);
      clearTimeout(run.timeout);
      clearInterval(run.interval);
      if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
      run.watch = run.retry = null;
      run.pending = run.visible = run.masked = false;
      run.last = -Infinity;
      filter = indoorFilter(plan,includeMusala);
      setPrompt(null);
    }
    function disconnect(error) {
      if (session.current !== run) return;
      if (!run.key || (error?.status >= 400 && error.status < 500 && error.status !== 429 && error.status !== 408))
        return stop('Sesi GPS tidak berlaku. Periksa izin dan shift di Beranda.');
      reset();
      setMessage('Koneksi terputus. Mencoba lagi otomatis saat tab aktif.');
      run.retry = setTimeout(reconnect, run.delay);
      run.delay = Math.min(30000, run.delay * 2);
    }
    function watchdog() {
      clearTimeout(run.timeout);
      run.updated = Date.now();
      run.timeout = setTimeout(() => {
        if (document.hidden && run.key) run.away = true;
        else disconnect();
      }, 35000);
    }
    async function reconnect() {
      if (!run.key || document.hidden || !active()) return;
      reset();
      run.away = false;
      const epoch = run.epoch;
      const current = () => epoch === run.epoch && active();
      setMessage('Memeriksa sesi dan meminta GPS terbaru…');
      watchdog();
      try {
        const state = await reader.current(endpoint);
        if (!current()) return;
        if (!matches(state, run)) return stop('Shift dijeda atau selesai.');
        let permission;
        try { permission = await navigator.permissions?.query({name: 'geolocation'}); } catch {}
        if (!current()) return;
        if (permission?.state === 'denied') return stop('Izin lokasi dicabut.');
        // Revalidate only this key, clear old pin and idle time before acquiring fresh fixes.
        const sent = Date.now();
        const sequence = ++run.sequence;
        save(run);
        const result = await run.send('inside', {key:run.key,sequence,unavailable:true});
        if (!current()) return;
        beginWatch(result.seconds, sent);
      } catch (error) {if (current()) disconnect(error);}
    }
    function beginWatch(seconds, sent) {
      limit(seconds, sent);
      save(run);
      if (!active()) return;
      watchdog();
      if (document.hidden) {run.away = true; return;}
      if (!navigator.onLine) return disconnect();
      run.after = Date.now();
      setMessage('Menunggu bacaan GPS baru…');
      run.interval = setInterval(watch, 12500);
      watch();
    }
    async function sample(position) {
      if (!active()) return;
      const now = Date.now();
      if (now-run.updated > 35000 || (run.away && !document.hidden)) {
        if (document.hidden) {run.away = true; return;}
        return reconnect();
      }
      if (position && position.timestamp < run.after) return;
      const fresh = position && Number.isFinite(position.timestamp) &&
        now-position.timestamp <= 10000 && position.timestamp <= now+1000;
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
      const epoch = run.epoch, sequence = ++run.sequence;
      save(run);
      run.pending = true;
      try {
        const fields = {key:run.key,sequence};
        if (valid) fields.position = {...reading.position,sampled:Math.trunc(position.timestamp)};
        else if (!fresh) fields.unavailable = true;
        const result = await run.send('inside',fields);
        if (!active() || epoch !== run.epoch || sequence !== run.sequence) return;
        run.delay = 2000;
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
      } catch (error) {
        if (epoch === run.epoch && sequence === run.sequence && active()) {
          if (error?.status === 409 && valid) reconnect();
          else disconnect(error);
        }
      } finally {if (epoch === run.epoch && sequence === run.sequence) run.pending = false;}
    }
    function watch() {
      if (!active() || document.hidden) return;
      if (Date.now()-run.updated > 35000) return reconnect();
      if (run.watch != null) navigator.geolocation.clearWatch(run.watch);
      if (run.last !== -Infinity && Date.now()-run.last > 21000 && !run.pending) sample(null);
      const epoch = run.epoch;
      run.watch = navigator.geolocation.watchPosition(position => {
        if (run.epoch === epoch) sample(position);
      }, error => {
        if (session.current !== run || run.epoch !== epoch) return;
        if (error.code === 1) stop('Izin lokasi ditolak atau dicabut.');
        else sample(null);
      }, {enableHighAccuracy: true, maximumAge: 0, timeout: 12000});
    }
    if (previous) {
      run.key = previous.key;
      run.expires = previous.expires;
      limit(data.seconds, Date.now());
      return reconnect();
    }
    try {
      const sent = Date.now();
      watchdog();
      const result = await run.send('start', {stationary,accepted_policy:includeMusala ? fullPolicy : plan.policy,precise:true,version:plan.version,scope:plan.scope});
      if (session.current !== run) return run.send('stop',{key:result.key}).catch(()=>{});
      run.key = result.key;
      beginWatch(result.seconds, sent);
    } catch (error) {disconnect(error);}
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
    <span role="status">{sharing ? (session.current?.includeMusala ? 'GPS Wara · Musala disertakan · ' : 'GPS Wara · Web · ') : ''}{message}</span>
    {sharing && prompt && <div className="wara-question" role="alert"><strong>Admin · {prompt.reason}</strong>
      {['Sedang bekerja','Bekerja di tempat','Istirahat','Perlu bantuan'].map(a=>
        <button key={a} className="secondary" onClick={()=>reply(a)}>{a==='Istirahat'?'Istirahat dan berhenti berbagi':a}</button>)}</div>}
    {sharing ? <button className="secondary" onClick={() => stop('Berbagi dihentikan.')}>Hentikan berbagi</button>
      : <button className="secondary" onClick={() => setNotice(false)}>Tutup</button>}
  </section>;
  if (!home || !info?.shift) return null;
  return <section className="radius-share location-start">
    <div><strong><MapPin size={17}/> Mess Wara · {info.status} · sampai {info.end} WITA</strong>
      <p>Radar V10.2 · Berpindah tab tidak mengakhiri sesi. Browser bisa menjeda GPS. Saat tab ini aktif kembali, GPS tersambung otomatis jika sesi masih berlaku. Agar tetap aktif saat layar terkunci, mulai dari aplikasi PPA Radar V10 yang terpasang di HP. Jangan mulai lagi di browser karena sesi web akan menggantikan sesi aplikasi. GPS kurang akurat bisa tampil sebagai estimasi.  Cakupan seluruh kompleks di dalam pagar Mess Wara. Musala dikecualikan kecuali Anda memilih untuk menyertakannya. Saat berbagi, posisi di hunian, klinik, dan tempat istirahat juga bisa terlihat. Pin disembunyikan saat batas belum pasti atau jangkauan GPS menyentuh area yang dikecualikan. Admin radar melihat foto profil dan titik terakhir selama maksimal 45 detik. Berbagi berlanjut di Chat dan menu lain. Sesi berhenti saat jeda atau akhir shift. Jika tab ditutup sepenuhnya, mulai lagi dari Beranda.</p>
      <p>Setelah 20 menit tanpa perpindahan terukur, admin dapat meminta konfirmasi selama tab aktif.</p>
      {info.seconds > 0 && info.musala_policy === fullPolicy && <label>
        <input type="checkbox" autoComplete="off" checked={include} onChange={e=>setInclude(e.target.checked)}/>
        {' '}Sertakan area musala untuk sesi ini. Admin dapat melihat posisi Anda di sana. Setelah memuat ulang, mulai sesi baru.
      </label>}
      <label><input type="checkbox" checked={stationary} onChange={e=>setStationary(e.target.checked)}/> Tugas stasioner · tanpa hitungan diam</label>
      <label><input type="checkbox" checked={sound} onChange={e=>setSound(e.target.checked)}/> Izinkan nada konfirmasi di tab ini</label>
      <strong role="status">{message || (info.seconds > 0 && !info.plan ? 'Zona belum tersedia.' : '')}</strong>
    </div>
    {info.seconds > 0 && info.plan?.scope === "compound-v2" && <button className="primary" onClick={() => start()}>Mulai di browser ini</button>}
  </section>;
}
