import React,{useEffect,useRef,useState} from 'react';
import {motion,useReducedMotion} from 'motion/react';
import {Mic,MicOff,Video,VideoOff,Phone,PhoneOff,Minimize2,Maximize2,FlipHorizontal2,Monitor,Volume2,Clapperboard,Scaling} from 'lucide-react';
import {CallSession,duration,post} from './call-session';
import './calls.css';

function Portrait({person}){
  return <span className="ppa-portrait">{person?.avatar?<img src={person.avatar} alt=""/>:person?.name?.trim().split(/\s+/).slice(0,2).map(n=>n[0]).join('')||'P'}</span>;
}
function Wave({stream,onVoice}){
  const canvas=useRef(null);
  useEffect(()=>{
    if(!stream?.getAudioTracks().length)return;
    const Audio=window.AudioContext||window.webkitAudioContext;
    if(!Audio)return;
    const ctx=new Audio(), analyser=ctx.createAnalyser(),source=ctx.createMediaStreamSource(stream);
    analyser.fftSize=256;source.connect(analyser);
    const data=new Uint8Array(256),brush=canvas.current.getContext('2d');
    let talking=false;
    function draw(){
      analyser.getByteTimeDomainData(data);
      let peak=0;
      brush.clearRect(0,0,120,32);brush.strokeStyle='#8ce9d7';brush.lineWidth=2;brush.beginPath();
      for(let i=0;i<120;i++){const v=(data[i*2]-128)/128;peak=Math.max(peak,Math.abs(v));if(i)brush.lineTo(i,16+v*28);else brush.moveTo(i,16+v*28);}
      brush.stroke();
      if(talking!==(peak>.045)){talking=!talking;onVoice(talking);}
    }
    const resume=()=>ctx.resume().catch(()=>{});
    resume();document.addEventListener('pointerdown',resume);
    const timer=setInterval(draw,80);
    return ()=>{clearInterval(timer);document.removeEventListener('pointerdown',resume);source.disconnect();analyser.disconnect();ctx.close().catch(()=>{});onVoice(false);};
  },[stream,onVoice]);
  return <canvas ref={canvas} width="120" height="32" className="ppa-wave" aria-hidden="true"/>;
}
function profileColor(event){
  const image=event.currentTarget,stage=image.parentElement;
  const canvas=document.createElement('canvas');canvas.width=canvas.height=16;
  const context=canvas.getContext('2d');
  try{
    context.drawImage(image,0,0,16,16);
    const pixels=context.getImageData(0,0,16,16).data,bins=new Map();
    for(let i=0;i<pixels.length;i+=4){
      if(pixels[i+3]<128)continue;
      const rgb=[pixels[i],pixels[i+1],pixels[i+2]].map(value=>Math.min(255,32+64*Math.floor(value/64)));
      const key=rgb.join(' ');bins.set(key,(bins.get(key)||0)+1);
    }
    const dominant=[...bins].sort((a,b)=>b[1]-a[1])[0];
    if(dominant)stage.style.setProperty('--portrait-color','rgb('+dominant[0]+')');
  }catch{/* Cross-origin images retain the blurred photo backdrop. */}
}
function Feed({stream,person,enabled}){
  const el=useRef(null);
  useEffect(()=>{if(el.current)el.current.srcObject=stream||null;},[stream,enabled]);
  return enabled?<video ref={el} autoPlay muted playsInline/>:<div className="ppa-private">
    {person?.avatar&&<img className="ppa-haze" src={person.avatar} alt="" onLoad={profileColor}/>}
    <Portrait person={person}/><small><VideoOff size={14}/> Kamera nonaktif</small></div>;
}
function Tool({icon:Icon,label,active,onClick,disabled,danger}){
  const reduced=useReducedMotion();
  return <motion.button type="button" aria-label={label} title={label} aria-pressed={active} disabled={disabled}
    className={danger?'danger':''} whileTap={reduced?undefined:{scale:.89}} whileHover={reduced?undefined:{y:-3}}
    transition={{type:'spring',stiffness:380,damping:18}}
    onPointerMove={e=>{if(!reduced&&e.pointerType==='mouse'){const r=e.currentTarget.getBoundingClientRect();e.currentTarget.style.translate=((e.clientX-r.left-r.width/2)*.12)+'px '+((e.clientY-r.top-r.height/2)*.12)+'px';}}}
    onPointerLeave={e=>e.currentTarget.style.translate=''} onClick={()=>{navigator.vibrate?.(8);onClick();}}><Icon size={20}/></motion.button>;
}
function CallView({model:m,session,person,user,minimized,toggle,end,report}){
  const [seconds,setSeconds]=useState(0),[voice,setVoice]=useState(false),[quality,setQuality]=useState(''),
    [swapped,swap]=useState(false),[large,resize]=useState(false),[corner,snap]=useState('br'),
    [cinema,setCinema]=useState(false),[idle,setIdle]=useState(false),[blocked,block]=useState(false),[busy,setBusy]=useState(false);
  const audio=useRef(null),stage=useRef(null),drag=useRef(null),tap=useRef(0),hide=useRef(),lock=useRef(false);
  const video=m.kind==='video',reduced=useReducedMotion();
  function wake(){setIdle(false);clearTimeout(hide.current);hide.current=setTimeout(()=>setIdle(true),4500);}
  useEffect(()=>{wake();return ()=>clearTimeout(hide.current);},[minimized,video]);
  useEffect(()=>{const el=audio.current;el.srcObject=m.remote||null;if(m.remote)el.play().then(()=>block(false)).catch(()=>block(true));},[m.remote]);
  useEffect(()=>{
    if(!m.connectedAt)return;
    const tick=()=>setSeconds(Math.floor((Date.now()-m.connectedAt)/1000));tick();const id=setInterval(tick,1000);return ()=>clearInterval(id);
  },[m.connectedAt]);
  useEffect(()=>{
    if(!video||!m.connectedAt)return;
    let alive=true;
    async function tick(){try{const stats=await session.pc.getStats();for(const stat of stats.values()){
      if(stat.type==='candidate-pair'&&stat.state==='succeeded'&&stat.nominated&&Number.isFinite(stat.currentRoundTripTime)&&alive)setQuality(Math.round(stat.currentRoundTripTime*1000)+' ms RTT');
    }}catch{}}
    tick();const t=setInterval(tick,4000);return ()=>{alive=false;clearInterval(t);};
  },[video,m.connectedAt,session]);
  useEffect(()=>{const esc=e=>{if(e.key==='Escape'){setCinema(false);wake();}};window.addEventListener('keydown',esc);return ()=>window.removeEventListener('keydown',esc);},[]);
  async function run(fn){if(lock.current)return;lock.current=true;setBusy(true);try{await fn();}catch(e){report(e.message);}finally{lock.current=false;setBusy(false);}}
  function up(e){
    if(!drag.current)return;
    const {x,y}=drag.current;drag.current=null;e.currentTarget.style.translate='';
    const r=stage.current.getBoundingClientRect();
    if(Math.hypot(e.clientX-x,e.clientY-y)>8){snap((e.clientY-r.top<r.height/2?'t':'b')+(e.clientX-r.left<r.width/2?'l':'r'));tap.current=0;}
    else{if(Date.now()-tap.current<350)swap(v=>!v);tap.current=Date.now();}
  }
  const self=<Feed stream={m.local} person={user} enabled={m.camera}/>,other=<Feed stream={m.remote} person={person} enabled={m.remoteCamera&&!!m.remote?.getVideoTracks().length}/>;
  const status=m.signalError||m.phase;
  return <><audio ref={audio} autoPlay playsInline/>{blocked&&<button className="secondary" onClick={()=>run(async()=>{await audio.current.play();block(false);})}>Aktifkan audio panggilan</button>}
  {minimized?<motion.button layoutId={reduced?undefined:'ppa-call'} className="ppa-capsule" onClick={toggle} aria-label={'Perbesar panggilan dengan '+person.name}>
    <Portrait person={person}/><b>{person.name}</b><time>{m.connectedAt?duration(seconds):status}</time><Wave stream={m.remote} onVoice={setVoice}/>{m.muted?<MicOff size={16}/>:<Mic size={16}/>}</motion.button>:
  <motion.section layoutId={reduced?undefined:'ppa-call'} ref={stage} className={'ppa-stage '+(video?'vision':'voice')+(voice?' speaking':'')+(cinema?' cinema':'')}
    onPointerMove={wake} onPointerDown={wake} onFocus={wake} aria-label={video?'PPA Vision Call':'PPA Voice Call'}>
    {!video&&person.avatar&&<img className="ppa-haze" src={person.avatar} alt="" onLoad={profileColor}/>}
    {video&&<><div className="ppa-main-feed">{swapped?self:other}</div>
      {!cinema&&<div className={'ppa-pip '+corner+(large?' big':'')} onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);drag.current={x:e.clientX,y:e.clientY};}}
        onPointerMove={e=>{if(drag.current)e.currentTarget.style.translate=(e.clientX-drag.current.x)+'px '+(e.clientY-drag.current.y)+'px';}}
        onPointerCancel={e=>{drag.current=null;e.currentTarget.style.translate='';}} onPointerUp={up}
        role="button" tabIndex={0} aria-label="Tukar posisi video" onKeyDown={e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();swap(v=>!v);}}}>{swapped?other:self}</div>}</>}
    {!cinema&&<header className="ppa-call-head"><span>{video?'PPA / VISION':'PPA / VOICE'}</span><span>{quality}</span></header>}
    {!cinema&&<div className="ppa-person">{!video&&<div className={'ppa-orbit '+(!m.connectedAt?'waiting':'')}><Portrait person={person}/></div>}
      <h2>{person.name}</h2><div role="status" key={status}>{status}</div><motion.time key={seconds} initial={reduced?false:{opacity:.75}} animate={{opacity:1}}>{duration(seconds)}</motion.time>
      <Wave stream={m.remote} onVoice={setVoice}/>{video&&voice&&<small>Sedang berbicara</small>}</div>}
    {cinema?<button className={'ppa-exit '+(idle?'quiet':'')} onClick={()=>{setCinema(false);wake();}}>Keluar dari mode sinematik</button>:
    <div className={'ppa-dock '+(video&&idle?'quiet':'')} onFocus={wake}>
      <Tool icon={m.muted?MicOff:Mic} label={m.muted?'Aktifkan mikrofon':'Bisukan mikrofon'} active={m.muted} disabled={!m.ready} onClick={()=>{session.local.getAudioTracks().forEach(t=>t.enabled=m.muted);session.emit({muted:!m.muted});}}/>
      <Tool icon={m.camera?Video:VideoOff} label={video?(m.camera?'Matikan kamera':'Aktifkan kamera'):'Beralih ke video'} active={!!m.camera} disabled={!m.ready||busy||m.sharing} onClick={()=>run(()=>session.replaceCamera())}/>
      {navigator.mediaDevices?.selectAudioOutput&&typeof HTMLMediaElement.prototype.setSinkId==='function'&&<Tool icon={Volume2} label="Pilih output audio" onClick={()=>run(async()=>audio.current.setSinkId((await navigator.mediaDevices.selectAudioOutput()).deviceId))}/>}
      {video&&<><Tool icon={FlipHorizontal2} label="Ganti kamera" disabled={busy||m.sharing||!m.camera} onClick={()=>run(()=>session.replaceCamera(true))}/>
        {navigator.mediaDevices?.getDisplayMedia&&<Tool icon={Monitor} label={m.sharing?'Hentikan berbagi layar':'Bagikan layar'} active={!!m.sharing} disabled={!m.ready||busy} onClick={()=>run(()=>session.share())}/>}
        <Tool icon={Scaling} label="Ubah ukuran pratinjau" active={large} onClick={()=>resize(v=>!v)}/>
        {document.fullscreenEnabled&&<Tool icon={Maximize2} label="Layar penuh" onClick={()=>run(()=>document.fullscreenElement?document.exitFullscreen():stage.current.requestFullscreen())}/>}
        <Tool icon={Clapperboard} label="Mode sinematik" onClick={()=>{setCinema(true);wake();}}/></>}
      <Tool icon={Minimize2} label="Minimalkan panggilan" onClick={toggle}/><Tool icon={PhoneOff} danger label="Akhiri panggilan" onClick={end}/>
    </div>}
  </motion.section>}</>;
}

export function CallsPage({visible,auth,user,users,report}){
  const [rows,setRows]=useState([]),[peer,setPeer]=useState(''),[model,update]=useState(null),
    [mini,minimize]=useState(false),[notice,setNotice]=useState('');
  const active=useRef(null),api=useRef(auth);
  api.current=auth;
  function end(message='Panggilan berakhir',notify=true){
    active.current?.close(notify);active.current=null;update(null);setNotice(message);
  }
  useEffect(()=>{
    const leave=()=>{active.current?.close(true);active.current=null;update(null);};
    window.addEventListener('pagehide',leave);
    return ()=>{window.removeEventListener('pagehide',leave);active.current?.close(true);active.current=null;};
  },[]);
  useEffect(()=>{if(!visible)minimize(true);},[visible]);
  useEffect(()=>{
    if(!visible)return;
    let alive=true,t;
    async function refresh(){
      try{const list=await api.current('/api/calls');if(alive)setRows(list);}
      catch(e){if(alive)setNotice('Riwayat panggilan · '+e.message);}
      if(alive)t=setTimeout(refresh,model?6500:2000);
    }
    refresh();return ()=>{alive=false;clearTimeout(t);};
  },[visible,!!model]);
  async function start(kind,incoming){
    if(active.current)return;
    const request=async(path,options={})=>{
      try{return await api.current(path,options);}
      catch(e){
        if(e.status)throw e;
        throw Error(navigator.onLine===false?'Perangkat sedang offline.':'Signaling tidak dapat dijangkau · '+e.message);
      }
    };
    const session=new CallSession(request,changes=>update(m=>m&&({...m,...changes})),
      (message,notify=false)=>end(message,notify),incoming);
    active.current=session;minimize(false);setNotice('');
    update({kind,peer:incoming?.caller_id||Number(peer),phase:incoming?'Menerima panggilan':'Memanggil',
      camera:kind==='video',remoteCamera:kind==='video',muted:false});
    try{await session.start(kind,peer);}
    catch(e){if(active.current===session){end(e.message);report(e.message);}}
  }
  const person=users.find(u=>u.id===model?.peer)||{name:'Rekan kerja'};
  return <>{model&&<CallView session={active.current} model={model} person={person} user={user} minimized={mini}
    toggle={()=>minimize(v=>!v)} end={()=>end()} report={report}/>}
  {visible&&<section className="ppa-call-directory"><div className="workspace-stack"><div className="section-title"><h1>Panggilan</h1></div>
    {!model&&rows.filter(r=>r.state==='ringing'&&r.callee_id===user.id).map(r=><article key={r.id} className="setting-card call-ring">
      <Portrait person={users.find(u=>u.id===r.caller_id)}/><div><small>Panggilan {r.kind==='video'?'video':'suara'} masuk</small><h3>{r.caller_name}</h3></div>
      <button className="primary" onClick={()=>start(r.kind,r)}>Terima</button><button className="secondary" onClick={async()=>{try{await auth('/api/calls/'+r.id+'/end',post({}));setRows(v=>v.filter(i=>i.id!==r.id));}catch(e){report(e.message);}}}>Tolak</button></article>)}
    {!model&&<article className="setting-card workspace-detail"><h3>Hubungi rekan kerja</h3>
      <select aria-label="Rekan kerja" value={peer} onChange={e=>setPeer(e.target.value)}><option value="">Pilih karyawan</option>{users.filter(u=>u.id!==user.id).map(u=><option key={u.id} value={u.id}>{u.name}</option>)}</select>
      <div className="settings-row"><button className="primary" disabled={!peer} onClick={()=>start('audio')}><Phone size={18}/> Suara</button><button className="secondary" disabled={!peer} onClick={()=>start('video')}><Video size={18}/> Video</button></div>{notice&&<p role="status">{notice}</p>}</article>}
    <article className="setting-card workspace-detail"><h3>Riwayat panggilan</h3>{rows.map(r=><div className="document-row" key={r.id}>{r.kind==='video'?<Video/>:<Phone/>}<div><b>{r.caller_id===user.id?r.callee_name:r.caller_name}</b>
      <small>{r.caller_id===user.id?'Keluar':'Masuk'} · {({missed:'Tidak terjawab',declined:'Ditolak',cancelled:'Dibatalkan',ended:'Selesai',ringing:'Berdering',accepted:'Diterima'})[r.outcome||r.state]} · {new Date(r.created*1000).toLocaleString()}{r.accepted_at&&r.finished_at?' · '+duration(Math.max(0,r.finished_at-r.accepted_at)):''}</small></div></div>)}
      {!rows.length&&<p>Belum ada panggilan.</p>}</article></div></section>}</>;
}
