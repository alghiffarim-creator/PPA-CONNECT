import React, {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {motion} from 'motion/react';
import {
  AudioLines,
  Video,
  Phone,
  PhoneOff,
  Mic,
  MicOff,
  VideoOff,
  Volume2,
  SwitchCamera,
  Maximize,
  Minimize,
  MonitorUp,
  MonitorOff,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Expand,
  Shrink,
  ArrowDownLeft,
  ArrowUpRight,
  X,
  Headphones,
  Signal,
} from 'lucide-react';
import {CallSession, duration} from './call-session';
import './calls.css';

const phases = {
  incoming: 'Panggilan masuk',
  outgoing: 'Memanggil…',
  ringing: 'Berdering…',
  connecting: 'Menghubungkan…',
  connected: 'Terhubung',
  reconnecting: 'Menghubungkan kembali…',
  ended: 'Panggilan berakhir',
};
const outcomes = {
  missed: 'Tidak terjawab',
  declined: 'Ditolak',
  cancelled: 'Dibatalkan',
  ended: 'Selesai',
  ringing: 'Berdering',
  accepted: 'Diterima',
};
const spring = {type: 'spring', stiffness: 380, damping: 30};

export function useCalls(uid, auth, chime) {
  const [view, setView] = useState(null);
  const active = useRef(null),
    poll = useRef(null);
  const [version, setVersion] = useState(0);
  function refresh() {
    if (active.current?.ready && !active.current.closed) active.current.wake();
    else poll.current?.();
  }
  useEffect(() => {
    if (!uid) return;
    let live = true,
      running = false,
      again = false,
      timer,
      lastRing = 0,
      unreachable = 0;
    async function tick() {
      if (!live || (active.current?.ready && !active.current.closed)) return;
      if (running) {
        again = true;
        return;
      }
      clearTimeout(timer);
      running = true;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);
      try {
        const row = await auth('/api/calls/incoming', {signal: controller.signal});
        if (!live) return;
        unreachable = 0;
        const session = active.current;
        if (
          session &&
          !session.closed &&
          !session.ready &&
          !session.caller &&
          session.id !== row?.id &&
          !session.pc
        ) {
          session.finish('Panggilan tidak lagi berdering', false);
        }
        if (!session) {
          if (row && Date.now() - lastRing > 2300) {
            lastRing = Date.now();
            chime();
          }
          setView((v) =>
            row
              ? v?.incoming?.id === row.id
                ? v
                : {
                    phase: 'incoming',
                    incoming: row,
                    kind: row.kind,
                    peer: {id: row.caller_id, name: row.caller_name},
                  }
              : v?.phase === 'incoming'
                ? null
                : v,
          );
        }
      } catch {
        if (live && ++unreachable >= 3 && !active.current) setView(null);
      } finally {
        clearTimeout(timeout);
        running = false;
        if (live) timer = setTimeout(tick, again ? 50 : 2500);
        again = false;
      }
    }
    poll.current = tick;
    const leave = () => active.current?.finish();
    window.addEventListener('pagehide', leave);
    window.addEventListener('online', refresh);
    document.addEventListener('visibilitychange', refresh);
    tick();
    return () => {
      live = false;
      poll.current = null;
      clearTimeout(timer);
      window.removeEventListener('pagehide', leave);
      window.removeEventListener('online', refresh);
      document.removeEventListener('visibilitychange', refresh);
      leave();
      active.current = null;
      setView(null);
    };
  }, [uid]);
  useEffect(() => {
    if (view?.phase !== 'ended') return;
    const timer = setTimeout(dismiss, view.message === 'Panggilan berakhir' ? 1100 : 4500);
    return () => clearTimeout(timer);
  }, [view?.phase]);
  function dismiss() {
    if (active.current?.closed) active.current = null;
    setView(null);
    setVersion((n) => n + 1);
    refresh();
  }
  function launch(peer, kind, incoming, decline = false) {
    if (active.current) return;
    const session = new CallSession(auth, (patch) => {
      if (active.current !== session) return;
      setView((v) => ({...v, ...patch}));
    });
    active.current = session;
    if (decline) {
      session.id = incoming.id;
      session.finish('Panggilan ditolak');
    } else session.start(peer, kind, incoming);
  }
  return {
    view,
    session: active.current,
    refresh,
    launch,
    dismiss,
    version,
    patch: (patch) => setView((v) => v && {...v, ...patch}),
  };
}

function Portrait({person}) {
  return (
    <span className="pc-face">
      {person?.avatar ? (
        <img src={person.avatar} alt="" />
      ) : (
        person?.name
          ?.trim()
          .split(/\s+/)
          .slice(0, 2)
          .map((s) => s[0])
          .join('')
          .toUpperCase() || 'P'
      )}
    </span>
  );
}

function useColor(src) {
  const [color, set] = useState('78 131 179');
  useEffect(() => {
    set('78 131 179');
    if (!src) return;
    const img = new Image();
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 24;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, 24, 24);
        const pixels = ctx.getImageData(0, 0, 24, 24).data,
          bins = new Map();
        for (let i = 0; i < pixels.length; i += 4) {
          const rgb = [...pixels.slice(i, i + 3)];
          if (pixels[i + 3] < 128 || Math.max(...rgb) < 28 || Math.min(...rgb) > 235) continue;
          const key = rgb.map((n) => n >> 5).join('');
          const bin = bins.get(key) || {n: 0, rgb: [0, 0, 0]};
          bin.n++;
          rgb.forEach((n, j) => (bin.rgb[j] += n));
          bins.set(key, bin);
        }
        const best = [...bins.values()].sort((a, b) => b.n - a.n)[0];
        if (best) set(best.rgb.map((n) => Math.round(n / best.n)).join(' '));
      } catch {}
    };
    img.src = src;
    return () => {
      img.onload = null;
    };
  }, [src]);
  return color;
}

function Backdrop({person}) {
  const tone = useColor(person.avatar);
  return (
    <div className="pc-haze" style={{'--tone': tone}}>
      {person.avatar && <img src={person.avatar} alt="" />}
    </div>
  );
}

function Clock({since, endedAt}) {
  const [t, set] = useState(Date.now);
  useEffect(() => {
    if (!since || endedAt) return;
    set(Date.now());
    const id = setInterval(() => set(Date.now()), 500);
    return () => clearInterval(id);
  }, [since, endedAt]);
  const display = duration(Math.max(0, Math.floor(((endedAt || t) - (since || t)) / 1000)));
  return (
    <time className="pc-time">
      {[...display].map((d, i) => (
        <span key={i + '-' + d}>{d}</span>
      ))}
    </time>
  );
}

// Sample the received audio without a second playback path or React renders per frame.
function Meter({view, root, compact = false, enabled}) {
  const bars = useRef();
  useEffect(() => {
    const ctx = view.audio,
      track = view.remote?.getAudioTracks()[0],
      el = root.current;
    if (!ctx || !track || !el || ctx.state === 'closed') return;
    const node = ctx.createMediaStreamSource(new MediaStream([track]));
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    node.connect(analyser);
    const buffer = new Uint8Array(512),
      children = [...bars.current.children];
    let until = 0;
    const id = setInterval(
      () => {
        if (document.hidden) return;
        analyser.getByteTimeDomainData(buffer);
        let energy = 0;
        const size = Math.floor(buffer.length / children.length);
        children.forEach((bar, i) => {
          let sample = 0;
          for (let j = i * size; j < (i + 1) * size; j++) sample += (buffer[j] - 128) ** 2;
          energy += sample;
          if (enabled) bar.style.transform = 'scaleY(' + Math.min(1, 0.1 + Math.sqrt(sample / size) * 0.085) + ')';
        });
        if (energy / buffer.length > 7) until = Date.now() + 320;
        el.classList.toggle('pc-speaking', until > Date.now());
      },
      enabled ? 65 : 220,
    );
    return () => {
      clearInterval(id);
      node.disconnect();
      analyser.disconnect();
      el.classList.remove('pc-speaking');
    };
  }, [view.remote, view.audio, compact, enabled, root]);
  return (
    <span ref={bars} aria-hidden className="pc-meter">
      {Array.from({length: compact ? 9 : 31}, (_, i) => (
        <i key={i} />
      ))}
    </span>
  );
}

function Control({icon: Icon, label, onClick, tone = '', caption, disabled, pressed}) {
  const enabled = React.useContext(Animations);
  function magnet(e) {
    if (!enabled || e.pointerType !== 'mouse') return;
    const b = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.translate = [e.clientX - b.x - b.width / 2, e.clientY - b.y - b.height / 2]
      .map((v) => v * 0.12 + 'px')
      .join(' ');
  }
  return (
    <motion.button
      type="button"
      className={'pc-key ' + tone}
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      disabled={disabled}
      onPointerMove={magnet}
      onPointerLeave={(e) => (e.currentTarget.style.translate = '')}
      whileTap={enabled ? {scale: 0.86} : undefined}
      whileHover={enabled ? {scale: 1.06} : undefined}
      transition={spring}
      onClick={() => {
        navigator.vibrate?.(10);
        onClick();
      }}
    >
      <Icon size={22} strokeWidth={1.85} />
      {caption && <small>{caption}</small>}
    </motion.button>
  );
}
const Animations = React.createContext(false);

function Feed({stream, person, live, screen, small, local}) {
  const el = useRef();
  const [ready, setReady] = useState(false);
  useLayoutEffect(() => {
    const v = el.current;
    setReady(false);
    if (!stream) return;
    v.srcObject = stream;
    v.play().catch(() => {});
    return () => {
      v.srcObject = null;
    };
  }, [stream]);
  return (
    <div
      className={'pc-feed ' + (live && ready ? 'live' : '') + (small ? ' small' : '')}
      data-source={local ? 'local' : 'remote'}
    >
      <video
        ref={el}
        muted
        playsInline
        autoPlay
        onPlaying={() => setReady(true)}
        style={{objectFit: screen ? 'contain' : 'cover'}}
      />
      <div className="pc-privacy">
        <Backdrop person={person} />
        <Portrait person={person} />
        <span>
          {live ? <Video size={16} /> : <VideoOff size={16} />}
          {!small && (live ? 'Menunggu video' : 'Kamera nonaktif')}
        </span>
      </div>
    </div>
  );
}

function Vision({view, self, peer, hidden}) {
  const area = useRef(),
    pip = useRef(),
    drag = useRef(),
    tap = useRef(0);
  const [swap, setSwap] = useState(false),
    [large, setLarge] = useState(false);
  const [corner, setCorner] = useState('br');
  const local = {
    stream: view.local,
    person: self,
    live: !!view.local,
    local: true,
    screen: view.media === 'screen',
  };
  const remote = {
    stream: view.remote,
    person: peer,
    live: view.remoteMedia ? view.remoteMedia !== 'off' : true,
    screen: view.remoteMedia === 'screen',
  };
  function down(e) {
    if (e.target.closest('button') || !e.isPrimary) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const b = pip.current.getBoundingClientRect();
    drag.current = {x: e.clientX, y: e.clientY, left: b.x, top: b.y};
  }
  function move(e) {
    const d = drag.current;
    if (!d || !e.isPrimary) return;
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 6) return;
    d.moved = true;
    const a = area.current.getBoundingClientRect(),
      p = pip.current;
    const clamp = (x, max) => Math.max(0, Math.min(x, max));
    p.style.transition = 'none';
    p.style.left = clamp(d.left + dx - a.x, a.width - p.offsetWidth) + 'px';
    p.style.top = clamp(d.top + dy - a.y, a.height - p.offsetHeight) + 'px';
    p.style.transform = 'none';
  }
  function up(e) {
    const d = drag.current;
    if (!d || !e.isPrimary) return;
    drag.current = null;
    if (d.moved) {
      const p = pip.current,
        a = area.current.getBoundingClientRect(),
        b = p.getBoundingClientRect();
      const corner =
        (b.y + b.height / 2 < a.y + a.height / 2 ? 't' : 'b') +
        (b.x + b.width / 2 < a.x + a.width / 2 ? 'l' : 'r');
      p.style.transition = '';
      p.style.left = p.style.top = p.style.transform = '';
      setCorner(corner);
      tap.current = 0;
    } else if (e.type !== 'pointercancel') {
      if (Date.now() - tap.current < 350) {
        setSwap((s) => !s);
        tap.current = 0;
      } else tap.current = Date.now();
    }
  }
  return (
    <>
      <Feed {...(swap ? local : remote)} />
      <div className="pc-rail" ref={area} inert={hidden}>
        <div
          className={'pc-pip ' + corner + (large ? ' large' : '')}
          ref={pip}
          role="group"
          tabIndex={0}
          aria-label="Ketuk dua kali atau tekan Enter untuk menukar video"
          title="Ketuk dua kali untuk menukar video"
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={up}
          onKeyDown={(e) => {
            if (e.target === e.currentTarget && e.key === 'Enter') setSwap((s) => !s);
          }}
        >
          <Feed {...(swap ? remote : local)} small />
          <span className="pc-pip-label">{swap ? peer.name : 'Anda'}</span>
          <Control
            label={large ? 'Perkecil pratinjau' : 'Perbesar pratinjau'}
            icon={large ? Shrink : Expand}
            onClick={() => setLarge(!large)}
          />
        </div>
      </div>
    </>
  );
}

export function CallSurface({calls, user, users, enabled}) {
  const {view} = calls;
  if (!view) return null;
  const peer = users.find((p) => p.id === view.peer.id) || view.peer;
  return (
    <Animations.Provider value={enabled}>
      <Surface calls={calls} self={user} peer={peer} enabled={enabled} />
    </Animations.Provider>
  );
}

function Surface({calls, self, peer, enabled}) {
  const {view: v, session: s, patch} = calls;
  const root = useRef(),
    sound = useRef(),
    hideTimer = useRef();
  const [blocked, setBlocked] = useState(false),
    [quiet, setQuiet] = useState(false),
    [cinema, setCinema] = useState(false);
  const [full, setFull] = useState(false),
    [outputs, setOutputs] = useState(null),
    [sink, setSink] = useState('');
  const incoming = v.phase === 'incoming',
    ended = v.phase === 'ended',
    vision = v.kind === 'video',
    mini = v.mini;
  const stage = vision && !!v.since && !ended,
    sharing = v.media === 'screen';
  const label = phases[v.phase];
  const hidden = stage && !mini && !blocked && !outputs && !v.issue && (quiet || cinema);
  const anim = enabled ? spring : {duration: 0};
  function activity() {
    clearTimeout(hideTimer.current);
    setQuiet(false);
    if (stage && !mini)
      hideTimer.current = setTimeout(() => {
        if (!root.current?.querySelector('button:focus-visible')) setQuiet(true);
      }, 4200);
  }
  function exitCinema() {
    setCinema(false);
    activity();
  }
  useEffect(() => {
    activity();
    function key(e) {
      if (cinema || e.key === 'Escape') exitCinema();
      else activity();
    }
    function changed() {
      setFull(!!document.fullscreenElement);
      exitCinema();
    }
    document.addEventListener('keydown', key);
    document.addEventListener('fullscreenchange', changed);
    return () => {
      document.removeEventListener('keydown', key);
      document.removeEventListener('fullscreenchange', changed);
      clearTimeout(hideTimer.current);
    };
  }, [stage, mini, cinema]);
  useLayoutEffect(() => {
    if (mini) return;
    const app = document.getElementById('root'),
      last = document.activeElement;
    app.inert = true;
    root.current?.focus({preventScroll: true});
    return () => {
      app.inert = false;
      last?.focus({preventScroll: true});
    };
  }, [mini]);
  function play() {
    v.audio?.resume().catch(() => {});
    const audio = sound.current;
    if (audio?.srcObject)
      audio
        .play()
        .then(() => setBlocked(false))
        .catch((e) => {
          if (e.name !== 'AbortError') setBlocked(true);
        });
  }
  useEffect(() => {
    const audio = sound.current;
    if (!v.remote?.getAudioTracks().length) return;
    audio.srcObject = new MediaStream(v.remote.getAudioTracks());
    play();
    return () => {
      audio.srcObject = null;
    };
  }, [v.remote]);
  async function choose(id) {
    try {
      await sound.current.setSinkId(id);
      setSink(id);
    } catch {
      patch({issue: 'Keluaran audio tidak tersedia. Periksa izin browser.'});
    }
    setOutputs(null);
  }
  async function output() {
    try {
      if (navigator.mediaDevices.selectAudioOutput)
        return choose((await navigator.mediaDevices.selectAudioOutput()).deviceId);
      const list = await navigator.mediaDevices.enumerateDevices();
      setOutputs(list.filter((d) => d.kind === 'audiooutput' && d.deviceId));
    } catch (e) {
      if (e.name !== 'NotAllowedError') patch({issue: 'Pemilihan keluaran audio tidak tersedia.'});
    }
  }
  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await root.current.requestFullscreen();
    } catch {
      patch({issue: 'Layar penuh tidak tersedia pada browser ini.'});
    }
  }
  const micIcon = v.muted ? MicOff : Mic;
  const time = <Clock since={v.since} endedAt={v.endedAt} />;
  const meter = <Meter view={v} compact={mini || vision} root={root} enabled={enabled} />;
  const layout = enabled ? 'ppa-call' : undefined;
  const picture = (
    <div className="pc-focus">
      <div className="pc-orbit">
        <Portrait person={peer} />
      </div>
    </div>
  );
  const accept = (decline) => calls.launch(peer, v.kind, v.incoming, decline);
  const end = (
    <Control
      label={incoming ? 'Tolak' : 'Akhiri panggilan'}
      caption={incoming ? 'Tolak' : undefined}
      tone="danger"
      icon={PhoneOff}
      onClick={() => (incoming ? accept(true) : s.finish())}
    />
  );
  const mic = (
    <Control
      label={v.muted ? 'Aktifkan mikrofon' : 'Bisukan mikrofon'}
      caption={!vision && (v.muted ? 'Aktifkan' : 'Bisukan')}
      pressed={!!v.muted}
      disabled={!s?.mic}
      icon={micIcon}
      onClick={() => s.mute()}
    />
  );
  const speaker = typeof HTMLMediaElement.prototype.setSinkId === 'function' && (
    <Control
      label="Keluaran audio"
      caption={!vision && 'Audio'}
      icon={Volume2}
      pressed={!!sink}
      onClick={output}
    />
  );
  const minimize = (
    <Control
      label="Minimalkan"
      icon={ChevronDown}
      onClick={() => {
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
        setCinema(false);
        setOutputs(null);
        patch({mini: true});
      }}
    />
  );
  return (
    <>
      <audio ref={sound} data-call-audio autoPlay playsInline />
      {mini ? (
        <div className="pc-mini-space">
          <motion.button
            ref={root}
            className="pc-mini"
            layoutId={layout}
            initial={enabled ? {opacity: 0, y: -12} : false}
            animate={{opacity: 1, y: 0}}
            transition={anim}
            aria-label={'Perbesar panggilan dengan ' + peer.name}
            onClick={() => {
              play();
              patch({mini: false});
            }}
          >
            <Portrait person={peer} />
            {v.since ? time : <span>{label}</span>}
            {meter}
            {React.createElement(micIcon, {size: 17, className: v.muted ? 'off' : ''})}
            <ChevronUp size={16} />
          </motion.button>
        </div>
      ) : (
        createPortal(
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={vision ? 'PPA Vision Call' : 'PPA Voice Call'}
            ref={root}
            tabIndex={-1}
            layoutId={layout}
            initial={enabled ? {opacity: 0, scale: 0.966} : false}
            animate={{opacity: 1, scale: 1}}
            transition={anim}
            className={
              'pc-call ' +
              (vision ? 'vision' : 'voice') +
              (stage ? ' stage' : '') +
              (hidden ? ' quiet' : '') +
              (cinema ? ' cinema' : '')
            }
            data-phase={v.phase}
            onPointerMove={activity}
            onPointerDown={(e) => {
              if (cinema) exitCinema();
              else activity();
            }}
            onFocus={activity}
          >
            {!stage && <Backdrop person={peer} />}
            {stage && <Vision view={v} self={self} peer={peer} hidden={cinema} />}
            <div className="pc-head" inert={hidden}>
              <span className="pc-brand">
                {vision ? <Video size={18} /> : <AudioLines size={19} />} PPA <b>{vision ? 'VISION' : 'VOICE'}</b>
              </span>
              {stage && (
                <div className="pc-identity">
                  <b>{peer.name}</b>
                  {time}
                  {meter}
                </div>
              )}
              {stage && (
                <span
                  className="pc-quality"
                  title={v.rtt != null ? Math.round(v.rtt * 1000) + ' ms' : 'Kualitas koneksi'}
                >
                  <Signal size={17} />
                  {v.quality || '…'}
                </span>
              )}
              {!vision && !incoming && !ended && minimize}
              {vision && !stage && !incoming && !ended && minimize}
            </div>
            {!stage && (
              <div className="pc-center">
                {picture}
                <h2>{peer.name}</h2>
                <div className="pc-status" role="status" key={v.phase}>
                  {v.message || label}
                  {!!v.since && time}
                </div>
                {!vision && meter}
              </div>
            )}
            {stage && v.phase !== 'connected' && (
              <div className="pc-status pc-alert" role="status">
                {label}
              </div>
            )}
            {!ended && (
              <div className="pc-notes" role="status">
                {blocked && (
                  <button onClick={play}>
                    <Headphones size={17} /> Ketuk untuk mendengar audio
                  </button>
                )}
                {(v.warning || v.mediaWarning) && <span>{v.warning || v.mediaWarning}</span>}
                {v.issue && (
                  <button onClick={() => patch({issue: ''})}>
                    {v.issue}
                    <X size={16} />
                  </button>
                )}
                {outputs && (
                  <div className="pc-outputs">
                    <button onClick={() => choose('')}>Audio sistem</button>
                    {outputs.map((o, i) => (
                      <button key={o.deviceId} onClick={() => choose(o.deviceId)}>
                        {o.label || 'Audio ' + (i + 1)}
                      </button>
                    ))}
                    <button onClick={() => setOutputs(null)}>Batal</button>
                  </div>
                )}
              </div>
            )}
            <div className="pc-controls" inert={hidden}>
              {ended ? (
                <Control icon={X} label="Tutup" onClick={calls.dismiss} />
              ) : incoming ? (
                <div className="pc-answer">
                  {end}
                  <Control
                    tone="answer"
                    icon={vision ? Video : Phone}
                    label="Terima"
                    caption="Terima"
                    onClick={() => accept(false)}
                  />
                </div>
              ) : !vision ? (
                <>
                  <div className="pc-row">
                    {mic}
                    {speaker}
                    <Control
                      label="Aktifkan video"
                      caption="Video"
                      disabled={!v.since || v.busy}
                      icon={Video}
                      onClick={() => s.change('camera')}
                    />
                  </div>
                  {end}
                </>
              ) : (
                <div className="pc-dock">
                  {mic}
                  <Control
                    label={v.local ? 'Matikan kamera' : 'Aktifkan kamera'}
                    pressed={!v.local}
                    disabled={sharing || v.busy || !s?.ready}
                    icon={v.local ? Video : VideoOff}
                    onClick={() => s.change('camera')}
                  />
                  {speaker}
                  <Control
                    label="Ganti kamera"
                    disabled={sharing || !v.local || v.busy || !stage}
                    icon={SwitchCamera}
                    onClick={() => s.change('flip')}
                  />
                  {navigator.mediaDevices?.getDisplayMedia && (
                    <Control
                      label={sharing ? 'Berhenti berbagi' : 'Bagikan layar'}
                      disabled={!stage || v.busy}
                      pressed={sharing}
                      icon={sharing ? MonitorOff : MonitorUp}
                      onClick={() => s.change('share')}
                    />
                  )}
                  {document.fullscreenEnabled && (
                    <Control
                      label={full ? 'Keluar layar penuh' : 'Layar penuh'}
                      icon={full ? Minimize : Maximize}
                      onClick={fullscreen}
                    />
                  )}
                  <Control
                    label="Mode sinematik"
                    disabled={!stage}
                    icon={Clapperboard}
                    onClick={() => setCinema(true)}
                  />
                  {stage && minimize}
                  {end}
                </div>
              )}
            </div>
          </motion.div>,
          document.body,
        )
      )}
    </>
  );
}

function Lines() {
  return (
    <svg className="pc-art" viewBox="0 0 600 260" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id="pc-wave">
          <stop stopColor="#38bdf8" stopOpacity="0" />
          <stop offset=".43" stopColor="#38bdf8" />
          <stop offset=".74" stopColor="#55f5c5" />
          <stop offset="1" stopColor="#34d399" stopOpacity=".35" />
        </linearGradient>
      </defs>
      {Array.from({length: 30}, (_, i) => (
        <path
          key={i}
          d={'M0 150 Q135 ' + (40 + i * 6) + ' 220 133 T390 ' + (112 + i * 2) + ' T640 ' + (65 + i * 6)}
          stroke="url(#pc-wave)"
          strokeOpacity={0.26 + i * 0.012}
        />
      ))}
    </svg>
  );
}

export function CallsPage({calls, auth, user, users, report}) {
  const [rows, setRows] = useState([]),
    [peer, setPeer] = useState('');
  useEffect(() => {
    let live = true;
    const load = () =>
      auth('/api/calls')
        .then((d) => {
          if (live) setRows(d);
        })
        .catch((e) => {
          if (live) report(e.message);
        });
    load();
    const timer = setInterval(load, 15000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [calls.version, user.id]);
  const picked = users.find((p) => p.id === Number(peer));
  return (
    <div className="workspace-stack pc-page">
      <section className="pc-launch">
        <Lines />
        <span>
          <AudioLines size={18} /> PPA CONNECT
        </span>
        <h2>Hubungi rekan kerja</h2>
        <select value={peer} aria-label="Pilih karyawan" onChange={(e) => setPeer(e.target.value)}>
          <option value="">Pilih karyawan</option>
          {users
            .filter((p) => p.id !== user.id)
            .map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} · {p.department}
              </option>
            ))}
        </select>
        <div>
          <button disabled={!picked || !!calls.view} onClick={() => calls.launch(picked, 'audio')}>
            <Phone size={18} />
            Suara
          </button>
          <button disabled={!picked || !!calls.view} onClick={() => calls.launch(picked, 'video')}>
            <Video size={19} />
            Video
          </button>
        </div>
        {!window.isSecureContext && <p>Mikrofon dan kamera memerlukan HTTPS tepercaya.</p>}
      </section>
      <article className="setting-card workspace-detail">
        <h3>Riwayat panggilan</h3>
        {rows.map((row) => {
          const out = row.caller_id === user.id,
            name = out ? row.callee_name : row.caller_name;
          const person = users.find((p) => p.id === (out ? row.callee_id : row.caller_id)) || {name};
          const Arrow = out ? ArrowUpRight : ArrowDownLeft;
          return (
            <div className="pc-record" key={row.id}>
              <Portrait person={person} />
              <div>
                <b>{name}</b>
                <small>
                  <Arrow size={14} />
                  {out ? 'Keluar' : 'Masuk'} · {outcomes[row.outcome || row.state]}
                  {row.accepted_at && row.finished_at
                    ? ' · ' + duration(Math.max(0, row.finished_at - row.accepted_at))
                    : ''}
                </small>
              </div>
              <time>
                {new Date(row.created * 1000).toLocaleString('id-ID', {dateStyle: 'short', timeStyle: 'short'})}
              </time>
              <button
                className="icon-btn"
                disabled={!person.id || !!calls.view}
                aria-label={'Hubungi kembali ' + name}
                onClick={() => calls.launch(person, row.kind)}
              >
                {row.kind === 'video' ? <Video size={20} /> : <Phone size={19} />}
              </button>
            </div>
          );
        })}
        {!rows.length && <p>Belum ada panggilan.</p>}
      </article>
    </div>
  );
}
