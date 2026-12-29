import {useOtpTimer, retrySeconds} from './otpTimer.js'
import {EmployeeCreate} from './EmployeeCreate.jsx';
import {ScreenLock,useBackgroundLock,SessionAlert} from './ScreenLock.jsx';
import {FirstFactorSetup,ProtectionPanel} from './ProtectionPanel.jsx';
import {PasskeyLogin} from './Passkeys.jsx';
import {ChatSecurity} from './SealedChat';
import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {MessageCircle,Phone,Users,FolderOpen,Contact,Settings,LogOut,Sun,Moon,Globe,Send,Plus,Search,Paperclip,Menu,X,ArrowLeft,Download,FileText,Hash,Shield,ChevronRight,Wifi,WifiOff,RefreshCw,MessageSquare,ExternalLink,Eye,EyeOff,LockKeyhole,MoreHorizontal,Mail,Bell,Mic,Square} from 'lucide-react';
import './style.css';
import {RadiusShare} from './RadiusShare.jsx';
import {RadarPage, useRadarAccess} from './radar.jsx';
import {Radar} from 'lucide-react';
import {VoiceRecorder,AudioPreview,VoicePlayer} from './voice.jsx';
import {CallsPage,CallSurface,useCalls} from "./calls.jsx";
import {GroupsPage,CompanyPage} from './workspace.jsx';
import {Receipt,MessageActions,Quote,presence,ProfileEditor,AdminCenter,InstallCard} from './premium.jsx';
import {Pin,Home,Radio,Megaphone,Camera,BarChart3} from 'lucide-react';
import {HomePage,NewsPage,MomentsPage,PollsPage,PollCard,PollComposer,EmojiPicker} from './social.jsx';
import {PushSettings,disableBrowserPush} from './notifications.jsx';
import {SecuritySettings} from './security.jsx';
import {AccountProtection,EmployeeProfile} from './enterprise.jsx';
import {CalendarDays,ClipboardList,LayoutGrid} from 'lucide-react';
import {CalendarPage,TasksPage,AppsPage} from './productivity.jsx';
import {motion} from 'motion/react';
import {cardMotion,EmployeeCount,LoginButton,MotionSettings,PointerSpotlight,useIncomingMessageReveal,useMotionPreference,usePageReveal,useSidebarProximity,WorkspacePage} from './animation.jsx';
import './animation.css';
const API=''; // cookie sessions require the same HTTPS origin via Vite proxy
const MAX=10*1024*1024;
const blank={name:'',email:'',password:'',department:'Umum',role:'staff'};
const nav=[['home',Home,'Beranda','Home'],['chat',MessageCircle,'Pesan','Messages'],['calls',Phone,'Panggilan','Calls'],['groups',Users,'Grup','Groups'],['data',FolderOpen,'Data perusahaan','Company data'],['news',Megaphone,'Pengumuman','Announcements'],['moments',Camera,'Moments','Moments'],['polls',BarChart3,'Polling','Polls'],['calendar',CalendarDays,'Kalender','Calendar'],['tasks',ClipboardList,'Tugas','Tasks'],['apps',LayoutGrid,'Pusat aplikasi','Application center'],['directory',Contact,'Direktori','Directory'],['profile',Users,'Profil saya','My profile'],['settings',Settings,'Pengaturan','Settings'],['radar',Radar,'Live Radar','Live Radar'],['admin',Shield,'Admin Center','Admin Center']];
function stored(key,fallback){try{return JSON.parse(localStorage.getItem(key))??fallback}catch{return fallback}}
function merge(a,b){return [...new Map([...a,...b].map(m=>[m.id,m])).values()].sort((x,y)=>x.id-y.id)}
function size(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'}
function Avatar({name='',large=false,photo='',online=false}){const tone=[...name].reduce((n,c)=>n+c.charCodeAt(0),0)%5;return <span className={'avatar tone-'+tone+' '+(large?'large':'')}>{photo?<span className="avatar-photo"><img src={photo} alt=""/></span>:name.trim().split(/\s+/).slice(0,2).map(x=>x[0]).join('').toUpperCase()||'P'}{online&&<i className="online-dot"/>}</span>}
function TextLinks({text}){return <>{text.split(/(https?:\/\/[^\s<>]+)/gi).map((p,i)=>/^https?:\/\//i.test(p)?<a key={i} href={p} target="_blank" rel="noopener noreferrer">{p}</a>:p)}</>}
function Badge({n}){return n>0?<span className="unread-badge" aria-label={n+' unread'}>{n>99?'99+':n}</span>:null}
function Attachment({file,token,report}){const [url,setUrl]=useState(''),[loadError,setLoadError]=useState('');const get=async()=>{const r=await fetch(API+'/api/attachments/'+file.id,{credentials:'same-origin',headers:{'X-PPA-User':token}});if(!r.ok)throw Error('Lampiran tidak dapat dibuka');const b=await r.blob();if(!b.size)throw Error('Lampiran kosong');return URL.createObjectURL(new Blob([b],{type:file.media_type||b.type}))};useEffect(()=>{let active=true,obj; if(/^(image|audio)\//.test(file.media_type))get().then(u=>{obj=u;if(active)setUrl(u);else URL.revokeObjectURL(u)}).catch(e=>{if(active)setLoadError(e.message)});return()=>{active=false;if(obj)URL.revokeObjectURL(obj)}},[file.id,token]);async function download(){try{const u=await get();const a=document.createElement('a');a.href=u;a.download=file.filename;a.click();setTimeout(()=>URL.revokeObjectURL(u),30000)}catch(e){report(e.message)}}return <div className="attachment">{loadError&&<small className="vn-error">{loadError}</small>}{url&&(file.media_type.startsWith('audio/')?<div className="voice-play"><Mic size={20}/><VoicePlayer url={url}/></div>:<img src={url} alt={file.filename} loading="lazy"/>)}<button onClick={download} className="file-row"><FileText size={21}/><span><b>{file.filename}</b><small>{size(file.size)}</small></span><Download size={19}/></button></div>}
function DirectoryPage({groups, filter, setFilter, user, setVisit, select, tr, motionEnabled}) {
  const [query, setQuery] = useState('');
  const group = groups.find(item => item.id === filter);
  const term = query.trim().toLowerCase();
  const members = !term ? group.members : group.members.filter(member =>
    [member.name, member.email, member.department].join(' ').toLowerCase().includes(term)
  );
  const searchLabel = tr('Cari karyawan...', 'Search employees...');
  return <>
    <div className="directory-toolbar">
      <div className="directory-filters" role="group" aria-label={tr('Status karyawan', 'Employee status')}>
        {groups.map(({id, label, members, Icon}) =>
          <button key={id} type="button" aria-pressed={filter === id} onClick={() => setFilter(id)}>
            {filter === id && <motion.span aria-hidden="true" className="directory-selection"
              layoutId={motionEnabled ? 'directory-selection' : undefined}
              transition={{type: 'spring', stiffness: 380, damping: 31}}/>}
            <Icon size={17} aria-hidden="true"/><span>{label}</span>
            <EmployeeCount id={id} count={members.length} enabled={motionEnabled && filter === id} className="directory-count"/>
          </button>
        )}
      </div>
      <label className="search directory-search">
        <Search size={18}/>
        <input aria-label={searchLabel} placeholder={searchLabel} value={query} onChange={event => setQuery(event.target.value)}/>
      </label>
    </div>
    {!members.length && <p className="directory-empty" role="status">
      {term ? tr('Tidak ada hasil pencarian.', 'No matching employees.') :
        filter === 'online' ? tr('Belum ada karyawan yang online.', 'Nobody is online right now.') :
          tr('Belum ada karyawan aktif.', 'No active employees.')}
    </p>}
    <div className="people-grid">
      {members.map(u => <article className="person" key={u.id}>
        <span className="person-role">{u.role}</span>
        <button className="profile-click" title={tr('Lihat profil', 'View profile')}
          aria-label={tr('Lihat profil ', 'View profile of ') + u.name} onClick={() => setVisit(u.id)}>
          <Avatar name={u.name} photo={u.avatar} online={u.online} large/>
        </button>
        <button className="profile-name" onClick={() => setVisit(u.id)}><b>{u.name}</b></button>
        <span>{u.department} · {u.role}</span>
        <small>{u.email}</small>
        <small>{u.status || presence(u)}</small>
        <div className="directory-profile-actions">
          <button className="secondary" onClick={() => setVisit(u.id)}><Contact size={16}/> {tr('Profil', 'Profile')}</button>
          {u.id !== user.id && <button className="secondary" onClick={() => select(u.id)}>
            <MessageCircle size={16}/> Chat
          </button>}
        </div>
      </article>)}
    </div>
  </>;
}

function App(){
 const [enrollment,setEnrollment]=useState(null)
 const motionPrefs=useMotionPreference();
 const [directoryFilter, setDirectoryFilter] = useState('active');
 const [showPassword,setShowPassword]=useState(false);
 const [pollOpen,setPollOpen]=useState(false),[historySearch,setHistorySearch]=useState(''),[showHistorySearch,setShowHistorySearch]=useState(false);
 const [reply,setReply]=useState(null),[pinned,setPinned]=useState(null),[wall,setWall]=useState(localStorage.getItem('ppa_wallpaper')||'dots');
 const [sound,setSound]=useState(()=>localStorage.getItem('ppa_sound')!=='off');const soundCtx=useRef(null),soundEnabled=useRef(sound),pushActive=useRef(false);
 async function unlockSound(){const AC=window.AudioContext||window.webkitAudioContext;if(!AC)throw Error('Audio tidak didukung');soundCtx.current??=new AC();if(soundCtx.current.state!=='running')await soundCtx.current.resume();}
 function chime(ring=false){if(!soundEnabled.current||soundCtx.current?.state!=='running')return;try{const c=soundCtx.current;const notes=ring?[440,660,440,660]:[660,880,1047];notes.forEach((hz,i)=>{const t=c.currentTime+i*(ring ? .19 : .115),o=c.createOscillator(),g=c.createGain();o.type='sine';o.frequency.value=hz;g.gain.setValueAtTime(.001,t);g.gain.linearRampToValueAtTime(.13,t+.025);g.gain.exponentialRampToValueAtTime(.001,t+.19);o.connect(g);g.connect(c.destination);o.start(t);o.stop(t+.21)})}catch{}}
 async function toggleSound(){if(sound){soundEnabled.current=false;setSound(false);localStorage.setItem('ppa_sound','off');return}try{await unlockSound();soundEnabled.current=true;setSound(true);localStorage.setItem('ppa_sound','on');chime()}catch{setError('Suara notifikasi tidak dapat diaktifkan')}}
 async function testSound(){try{await unlockSound();soundEnabled.current=true;setSound(true);localStorage.setItem('ppa_sound','on');chime();setNotice('Nada notifikasi sedang diuji')}catch{setError('Periksa izin audio dan volume perangkat')}}
 useEffect(()=>{if(!sound)return;const unlock=()=>{if(soundEnabled.current)unlockSound().catch(()=>{})};document.addEventListener('pointerdown',unlock,{passive:true});document.addEventListener('keydown',unlock);return()=>{document.removeEventListener('pointerdown',unlock);document.removeEventListener('keydown',unlock)}},[sound]);
 // token state holds ONLY the public account ID, never a credential.
 const [emailReady,setEmailReady]=useState(null),[mailChallenge,setMailChallenge]=useState('')
 const [token,setToken]=useState('');const [user,setUser]=useState(null),[checking,setChecking]=useState(true),[needOTP,setNeedOTP]=useState(false),[visit,setVisit]=useState(null);const sessionEpoch=useRef(0);
 const [locked,setLocked]=useBackgroundLock(token,auth)
 const [sharing,setSharing]=useState(false)
 const [temporary,setTemporary]=useState(false)
 const [theme,setTheme]=useState(()=>['light','dark','ppa'].includes(localStorage.getItem('ppa_theme'))?localStorage.getItem('ppa_theme'):'dark'),[lang,setLang]=useState(localStorage.getItem('ppa_lang')||'id');
 const [page,setPage]=useState(()=>{const p=new URLSearchParams(location.search).get('open');return ['chat','calls','groups','tasks'].includes(p)?p:'home'}),[users,setUsers]=useState([]),[messages,setMessages]=useState([]),[selected,setSelected]=useState(null),[mobileChat,setMobileChat]=useState(false),[menu,setMenu]=useState(false),[search,setSearch]=useState('');
 const [text,setText]=useState(''),[file,setFile]=useState(null),[status,setStatus]=useState('connecting'),[error,setError]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(false),[sending,setSending]=useState(false),[showCreate,setShowCreate]=useState(false),[form,setForm]=useState(blank),[login,setLogin]=useState({email:'',password:'',otp:''}),[password,setPassword]=useState({current_password:'',new_password:'',otp:''}),[notice,setNotice]=useState('');
 const [resendTime,startResend]=useOtpTimer('login:'+login.email.trim().toLowerCase())

 const [unread,setUnread]=useState({}),[typers,setTypers]=useState({}),[alerts,setAlerts]=useState(false),[incoming,setIncoming]=useState(null),[focused,setFocused]=useState(!document.hidden&&document.hasFocus());
 const wsRef=useRef(null),unreadSeq=useRef(0),unreadJob=useRef(null),activeView=useRef({}),typingTimer=useRef(null),typingLast=useRef(0),typingPeer=useRef(undefined),seen=useRef(new Set()),readSent=useRef({});
 const totalUnread=Object.values(unread).reduce((a,b)=>a+b,0);const keyOf=id=>String(id??0);
 activeView.current={page,mobileChat,focused,selected};
 const input=useRef(null),bottom=useRef(null),choice=useRef(null),generation=useRef(0);const tr=(id,en)=>lang==='id'?id:en;
 useEffect(()=>{const q=new URL(location.href);if(q.searchParams.has('open')){q.searchParams.delete('open');history.replaceState(null,'',q.href)}const handler=e=>{if(e.data?.type==='PPA_OPEN'&&['chat','calls','groups','tasks'].includes(e.data.page)){setPage(e.data.page);setMenu(false);setMobileChat(false);setAlerts(false)}};navigator.serviceWorker?.addEventListener('message',handler);return()=>navigator.serviceWorker?.removeEventListener('message',handler)},[]);
 useEffect(()=>{if(!token||!user)return;try{const r=totalUnread?navigator.setAppBadge?.(totalUnread):navigator.clearAppBadge?.();r?.catch(()=>{})}catch{}},[totalUnread,token,user?.id]);
 const radarAccess = useRadarAccess(user, token, auth);
 const radarAllowed = radarAccess.length > 0;
 const label=nav.find(n=>n[0]===page)?.[lang==='id'?2:3];
 useEffect(()=>{let alive=true;localStorage.removeItem('ppa_token');localStorage.removeItem('ppa_user');fetch('/api/auth/me',{credentials:'same-origin',cache:'no-store'}).then(async r=>{if(r.ok){const d=await r.json();if(alive){if(d.locked)setLocked(true);else setUser(d);setToken(String(d.id))}}}).catch(()=>{if(alive)setError('Server tidak dapat dijangkau.')}).finally(()=>{if(alive)setChecking(false)});return()=>{alive=false}},[]);
 useEffect(()=>{
   if(token)return
   let active=true
   auth('/api/health',{},'').then(d=>{if(active)setEmailReady(d.email_otp===true)}).catch(()=>{if(active)setEmailReady(null)})
   return ()=>{active=false}
 },[token])
 function cancelMail(){setMailChallenge('');setLogin(prev=>({...prev,otp:''}));setError('')}
 function clearSession(){setShowCreate(false);setForm(blank);setMailChallenge('');setLocked(false);setSharing(false);setTemporary(false);sessionEpoch.current++;setVisit(null);setNeedOTP(false);setPollOpen(false);setHistorySearch('');setShowHistorySearch(false);pushActive.current=false;disableBrowserPush();setReply(null);setPinned(null);stopTyping();unreadSeq.current++;setUnread({});setTypers({});setIncoming(null);setAlerts(false);seen.current.clear();readSent.current={};localStorage.removeItem('ppa_token');localStorage.removeItem('ppa_user');generation.current++;setToken('');setUser(null);setUsers([]);setMessages([]);setSelected(null);choice.current=null;setPage('home');setText('');setFile(null);setError('');setNotice('');setMenu(false);setMobileChat(false);setLogin({email:'',password:'',otp:''});setPassword({current_password:'',new_password:'',otp:''});setShowPassword(false)}
 async function logout(){try{await calls.session?.finish();const r=await fetch('/api/auth/logout',{method:'POST',credentials:'same-origin',headers:{'X-PPA-Client':'web','X-PPA-User':token}});if(!r.ok&&r.status!==401)throw Error('Logout belum berhasil. Coba lagi.');clearSession()}catch(e){setError(e.message||'Logout gagal. Periksa koneksi.')}}
 async function auth(path,opts={},session=token){const epoch=sessionEpoch.current;
   if(!opts.method && typeof AbortSignal.timeout==='function'){
     const timeout=AbortSignal.timeout(20000);
     if(!opts.signal)opts={...opts,signal:timeout};
     else if(typeof AbortSignal.any==='function')opts={...opts,signal:AbortSignal.any([opts.signal,timeout])};
   }
   const r=await fetch(API+path,{...opts,credentials:'same-origin',cache:'no-store',headers:{...(opts.body instanceof FormData?{}:{'Content-Type':'application/json'}),'X-PPA-Client':'web',...(session?{'X-PPA-User':session}:{}),...opts.headers}});const d=await r.json().catch(()=>({}));if(!r.ok){if(r.status===423&&session&&epoch===sessionEpoch.current)setLocked(true);if(r.status===401&&session&&epoch===sessionEpoch.current&&path!='/api/auth/login'){clearSession();setError(tr('Sesi berakhir. Silakan masuk kembali.','Session expired. Sign in again.'))}const e=Error(typeof d.detail==='string'?d.detail:'Permintaan gagal ('+r.status+')');e.status=r.status;e.retryAfter=retrySeconds(r);throw e}if(epoch!==sessionEpoch.current)throw Error('Sesi berubah.');return d}
 useEffect(()=>{if(!token||!user)return;let alive=true;async function check(){try{const r=await navigator.serviceWorker?.getRegistration('/');const sub=await r?.pushManager?.getSubscription();const d=sub?await auth('/api/push/status',{method:'POST',body:JSON.stringify({endpoint:sub.endpoint})}):null;if(alive)pushActive.current=!!d?.registered&&window.Notification?.permission==='granted'}catch{if(alive)pushActive.current=false}}check();window.addEventListener('focus',check);return()=>{alive=false;window.removeEventListener('focus',check)}},[token,user?.id]);
 useEffect(()=>{document.documentElement.dataset.theme=theme;localStorage.setItem('ppa_theme',theme);document.querySelector('meta[name="theme-color"]')?.setAttribute('content',theme==='ppa'?'#bd1729':theme==='light'?'#edf2f8':'#101d2e')},[theme]);useEffect(()=>{document.documentElement.lang=lang;localStorage.setItem('ppa_lang',lang)},[lang]);
 const calls=useCalls(user?.id,auth,()=>{if(!document.hidden||!pushActive.current)chime(true)});
 const historyPath=(id)=>'/api/messages'+(id==null?'':'?recipient_id='+id);
 function belongs(m,id,uid){return id==null?m.recipient_id==null:((m.sender_id===uid&&m.recipient_id===id)||(m.sender_id===id&&m.recipient_id===uid))}
 function isViewing(id){const v=activeView.current;return v.page==='chat'&&v.selected===id&&v.focused&&(!matchMedia('(max-width: 800px)').matches||v.mobileChat)}
 async function refreshUnread(){
   const current=unreadJob.current;
   if(current && current.seq===unreadSeq.current){current.again=true;return current.promise}
   const job={seq:++unreadSeq.current,again:false};
   unreadJob.current=job;
   job.promise=auth('/api/messages/unread').then(d=>{
     if(job.seq===unreadSeq.current)setUnread(d.counts||{});
   }).catch(()=>{job.again=false}).finally(()=>{
     if(unreadJob.current===job)unreadJob.current=null;
     if(job.again && job.seq===unreadSeq.current)refreshUnread();
   });
   return job.promise;
 }
 function emitTyping(id,active){const ws=wsRef.current;if(ws?.readyState===1)ws.send(JSON.stringify({type:'typing',recipient_id:id,active}))}
 function stopTyping(){clearTimeout(typingTimer.current);if(typingPeer.current!==undefined)emitTyping(typingPeer.current,false);typingPeer.current=undefined;typingLast.current=0}
 function typeText(value){setText(value);if(!value.trim()){stopTyping();return}if(typingPeer.current!==selected){stopTyping();typingPeer.current=selected}const now=Date.now();if(now-typingLast.current>=1000){emitTyping(selected,true);typingLast.current=now}clearTimeout(typingTimer.current);typingTimer.current=setTimeout(stopTyping,2600)}
 useEffect(()=>{const update=()=>setFocused(!document.hidden&&document.hasFocus());window.addEventListener('focus',update);window.addEventListener('blur',update);document.addEventListener('visibilitychange',update);return()=>{window.removeEventListener('focus',update);window.removeEventListener('blur',update);document.removeEventListener('visibilitychange',update)}},[]);
 useEffect(()=>{if(page!=='chat'||!focused||(matchMedia('(max-width: 800px)').matches&&!mobileChat))stopTyping()},[page,focused,mobileChat]);
 useEffect(()=>{const timer=setInterval(()=>setTypers(old=>{const now=Date.now();const next=Object.fromEntries(Object.entries(old).filter(([,v])=>v.until>now));return Object.keys(next).length===Object.keys(old).length?old:next}),1000);return()=>clearInterval(timer)},[]);
 useEffect(()=>{if(!incoming)return;const t=setTimeout(()=>setIncoming(null),6500);return()=>clearTimeout(t)},[incoming]);
 useEffect(()=>{if(!token||!user)return;let stopped=false,ws,retry,ping;const uid=user.id;let online=false,attempt=0,poll,busy=false,loadingUsers=false,failures=0;
 const loadUsers=async()=>{
   if(loadingUsers||document.hidden||stopped)return;
   loadingUsers=true;
   try{
     const d=await auth('/api/users');
     if(!stopped){setUsers(d);const self=d.find(u=>u.id===uid);if(self)setUser(self)}
   }catch(e){if(!stopped)setError(e.message)}
   finally{loadingUsers=false}
 };
 function scheduleSync(){
   clearTimeout(poll);
   if(!stopped&&!document.hidden)
     poll=setTimeout(sync,Math.min(60000,(online?30000:5000)*2**failures)+Math.random()*900);
 }
 async function sync(){
   if(stopped||busy||document.hidden)return;
   busy=true;
   const id=choice.current,gen=generation.current;
   try{
     const jobs=[refreshUnread()];
     if(!online||activeView.current.page==='chat'){
       jobs.push(auth('/api/chat/pin'+(id==null?'':'?recipient_id='+id)).then(d=>{
         if(!stopped&&gen===generation.current)setPinned(d.message);
       }),auth(historyPath(id)).then(d=>{
         if(!stopped&&gen===generation.current)setMessages(old=>merge(old,d));
       }));
     }
     const results=await Promise.allSettled(jobs);
     failures=results.some(r=>r.status==='rejected')?Math.min(4,failures+1):0;
   }finally{busy=false;scheduleSync()}
 }
 function resume(){
   if(document.hidden){clearTimeout(poll);return}
   loadUsers();sync();
 }
 document.addEventListener('visibilitychange',resume);
 loadUsers();refreshUnread();scheduleSync();
 const usersTimer=setInterval(loadUsers,30000);
 function connect(){if(stopped)return;setStatus('connecting');const base=API||location.origin;ws=new WebSocket(base.replace(/^http/,'ws')+'/ws');wsRef.current=ws;ws.onopen=()=>{if(stopped)return;ws.send(JSON.stringify({cookie:true,user_id:uid}));ping=setInterval(()=>{if(ws.readyState===1)ws.send(JSON.stringify({type:'ping'}))},25000)};ws.onmessage=e=>{if(stopped)return;try{const m=JSON.parse(e.data);if(m.type==='system'){setStatus('online');online=true;if(attempt)sync();else scheduleSync();attempt=0;calls.refresh()}else if(m.type==='call_changed'){calls.refresh()}else if(m.type==='read_sync'){refreshUnread()}else if(m.type==='typing'&&m.sender_id!==uid){const k=keyOf(m.recipient_id===null?null:m.sender_id)+':'+m.sender_id;setTypers(old=>{const next={...old};if(m.active)next[k]={name:m.sender_name,peer:m.recipient_id===null?null:m.sender_id,until:Date.now()+4500};else delete next[k];return next})}else if(m.type==='message_update'){if(belongs(m,choice.current,uid))setMessages(old=>merge(old,[m]));if(m.deleted)setPinned(old=>old?.id===m.id?null:old);refreshUnread()}else if(m.type==='chat'){if(m.recipient_id===uid&&ws.readyState===1)ws.send(JSON.stringify({type:'delivered',id:m.id}));if(belongs(m,choice.current,uid))setMessages(old=>merge(old,[m]));if(m.sender_id!==uid&&!seen.current.has(m.id)){seen.current.add(m.id);if(seen.current.size>1000)seen.current.delete(seen.current.values().next().value);const peer=m.recipient_id===null?null:m.sender_id;if(!isViewing(peer)){if(!document.hidden||!pushActive.current)chime();setIncoming({peer,name:m.sender_name,body:m.body||m.attachment?.filename||'Pesan baru'})}}refreshUnread()}}catch{}};ws.onclose=()=>{clearInterval(ping);if(!stopped){online=false;setStatus('fallback');if(!attempt)scheduleSync();retry=setTimeout(connect,Math.min(30000,2000*2**Math.min(attempt++,4))+Math.random()*1000)}};ws.onerror=()=>{if(!stopped)setStatus('fallback')}}connect();return()=>{stopped=true;clearTimeout(retry);clearInterval(ping);clearTimeout(poll);document.removeEventListener('visibilitychange',resume);clearInterval(usersTimer);stopTyping();ws?.close();wsRef.current=null;unreadSeq.current++}},[token,user?.id]);
 useEffect(()=>{if(!token||!user||!isViewing(selected))return;const last=messages.filter(m=>m.sender_id!==user.id&&belongs(m,selected,user.id)).at(-1)?.id;const key=keyOf(selected);if(!last||last<=(readSent.current[key]||0))return;const gen=generation.current;readSent.current[key]=last;auth('/api/messages/read',{method:'POST',body:JSON.stringify({recipient_id:selected,through_id:last})}).then(()=>refreshUnread()).catch(()=>{if(gen===generation.current&&readSent.current[key]===last)delete readSent.current[key]})},[token,user?.id,selected,page,mobileChat,focused,messages]);
 useEffect(()=>{if(!token||!user||page!=='chat')return;let active=true;setLoading(true);auth('/api/chat/pin'+(selected==null?'':'?recipient_id='+selected)).then(d=>{if(active)setPinned(d.message)}).catch(()=>{});auth(historyPath(selected)).then(d=>{if(active)setMessages(old=>merge(old,d))}).catch(e=>{if(active)setError(e.message)}).finally(()=>{if(active)setLoading(false)});return()=>{active=false}},[token,selected,user?.id,page==='chat']);
 useEffect(()=>{bottom.current?.scrollIntoView({block:'end',behavior:'instant'})},[messages.length,selected,mobileChat,Object.keys(typers).length]);
 useEffect(()=>{if(!notice)return;const timer=setTimeout(()=>setNotice(''),3000);return()=>clearTimeout(timer)},[notice]);
 function select(id){setPollOpen(false);setHistorySearch('');setShowHistorySearch(false);stopTyping();setAlerts(false);setIncoming(null);if(choice.current!==id){choice.current=id;generation.current++;setSelected(id);setMessages([]);setReply(null);setPinned(null);setText('');setFile(null)}setMobileChat(true);setPage('chat');setMenu(false)}
 function completeLogin(d){setMailChallenge('');setTemporary(false);setLocked(false);try{localStorage.removeItem('ppa.hidden.'+d.user.id)}catch{};sessionEpoch.current++;setUser(d.user);setToken(String(d.user.id));setLogin({email:'',password:'',otp:''});setNeedOTP(false);setShowPassword(false)}
 async function doLogin(e){
   e.preventDefault()
   if(busy)return
   const send=e.nativeEvent?.submitter?.value==='send-email'
   if(send && resendTime)return
   setBusy(true);setError('')
   try{
     if(location.protocol!=='https:')throw Error('Buka alamat HTTPS PPA CONNECT untuk masuk.')
     const payload={...login,browser:true}
     if(send||mailChallenge){
       payload.email_login=true
       payload.email_challenge=send?'':mailChallenge
       if(send)payload.otp=''
     }
     const d=await auth('/api/auth/login',{method:'POST',body:JSON.stringify(payload)},'')
     if(d.email_challenge){
       setMailChallenge(d.email_challenge);startResend()
       setLogin(prev=>({...prev,otp:''}));setShowPassword(false);return
     }
     if(d.enrollment_required){
       setEnrollment(d);setLogin({email:login.email,password:'',otp:''})
       setTemporary(false);setNeedOTP(false);setShowPassword(false);return
     }
     completeLogin(d)
   }catch(e){
     if(e.retryAfter && (send || mailChallenge)){
       startResend(e.retryAfter)
       setError(send ? '' : tr('Batas percobaan login tercapai. Tunggu hingga hitung mundur selesai.','Login attempt limit reached. Wait for the countdown.'))
       return
     }
     if(e.status===409){setMailChallenge('');setTemporary(true)}
     if(e.status===428 || (send && e.status===400 && e.message.includes('Authenticator aktif')))setNeedOTP(true)
     setError(e.message)
   }finally{setBusy(false)}
 }
 function pick(f){if(!f)return;if(f.size>MAX||!f.size){setError('File kosong atau melebihi 10 MB');return}setFile(f)}
 async function send(e){e.preventDefault();if(sending||(!text.trim()&&!file))return;const id=selected,gen=generation.current;stopTyping();setSending(true);setError('');try{let m;if(file){const body=new FormData();body.append('file',file);body.append('body',text);if(reply)body.append('reply_id',reply.id);if(id!=null)body.append('recipient_id',id);m=await auth('/api/messages/attachment',{method:'POST',body})}else m=await auth('/api/messages',{method:'POST',body:JSON.stringify({body:text,recipient_id:id,reply_id:reply?.id??null})});if(gen===generation.current){setMessages(old=>merge(old,[m]));setText('');setReply(null);setFile(null)}}catch(e){setError(e.message)}finally{setSending(false)}}
 function employeeSaved(result){
   setShowCreate(false);setForm(blank);setError('')
   if(result?.pending){
     setNotice('OTP dikirim ke '+form.email+'. Akun akan muncul setelah karyawan membuka tautan dan memasukkan kode. Muat ulang daftar setelah aktivasi.')
     return
   }
   setNotice(tr('Akun berhasil dibuat','Account created'))
   auth('/api/users').then(setUsers).catch(()=>setError('Akun tersimpan. Muat ulang daftar karyawan.'))
 }

 async function changePassword(e){e.preventDefault();setBusy(true);try{await auth('/api/auth/change-password',{method:'POST',body:JSON.stringify(password)});setPassword({current_password:'',new_password:'',otp:''});setNotice(tr('Password berhasil diubah','Password changed'))}catch(e){setError(e.message)}finally{setBusy(false)}}
 async function pinMessage(m){const gen=generation.current;const d=await auth('/api/chat/pin',{method:'PUT',body:JSON.stringify({recipient_id:selected,message_id:m?.id??null})});if(gen===generation.current)setPinned(d.message);return d}
 function goToMessage(id){document.getElementById('msg-'+id)?.scrollIntoView({block:'center',behavior:motionPrefs.enabled?'smooth':'instant'})}
 function updateProfile(d){const {cover,...publicProfile}=d;setUser(publicProfile);setUsers(old=>old.map(u=>u.id===d.id?publicProfile:u));setNotice('Profil berhasil disimpan')}
 useEffect(()=>{localStorage.setItem('ppa_wallpaper',wall)},[wall]);
 const sidebar=useRef(null), messageList=useRef(null);
 useSidebarProximity(sidebar,!checking&&Boolean(user&&token)&&(!calls.view||calls.view.mini));
 useIncomingMessageReveal(messageList,messages,selected,page==='chat'&&!loading&&Boolean(user&&token),motionPrefs.enabled,user?.id);
 const captureCard = usePageReveal(checking?'checking':token&&user?'workspace':'login',page,motionPrefs.enabled);
 const employeeGroups = React.useMemo(() => {
   const active = users.filter(u => u.active);
   return [
     {id: 'active', label: lang === 'id' ? 'Karyawan aktif' : 'Active employees', Icon: Users, members: active},
     {id: 'online', label: lang === 'id' ? 'Sedang online' : 'Online now', Icon: Radio, members: active.filter(u => u.online)},
   ];
 }, [users, lang]);
 const tools=<><button className="icon-btn" aria-label="Toggle theme" title={tr('Ganti tema: terang / gelap / PPA','Cycle light / dark / PPA')} onClick={()=>setTheme(({dark:'light',light:'ppa',ppa:'dark'})[theme]||'dark')}>{theme==='dark'?<Sun size={20}/>:theme==='light'?<img className="theme-mini-logo" src="/ppa-logo.png" alt="PPA"/>:<Moon size={20}/>}</button><button className="language" aria-label="Change language" onClick={()=>setLang(lang==='id'?'en':'id')}><Globe size={18}/>{lang.toUpperCase()}</button></>;
 if(checking)return <main className="login-wrap"><section className="login-card"><div className="brand-mark"><img src="/ppa-logo.png" alt="Logo PPA"/></div><h2>PPA CONNECT</h2><p role="status">Memeriksa sesi aman…</p></section></main>;
 const lockScreen=locked&&token?<ScreenLock accountId={token} auth={auth} sharing={sharing} logout={logout} unlock={()=>{if(!user)location.reload();else setLocked(false)}}/>:null
 if(!user&&lockScreen)return lockScreen
 if(enrollment)return <FirstFactorSetup emailReady={emailReady} data={enrollment} auth={auth} close={msg=>{setEnrollment(null);setError(msg)}}/>
 if(!token||!user)return <main className="login-wrap ppa-login"><PointerSpotlight enabled={motionPrefs.enabled}/><div className="login-story"><div className="story-brand"><div className="brand-mark small"><img src="/ppa-logo.png" alt="Logo PPA"/></div><span><b>PPA CONNECT</b><small>INTERNAL WORKSPACE</small></span></div><div className="eyebrow"><span className="live-dot"/> DIGITAL WORKSPACE</div><h1>{tr('Terhubung.','Connected.')}<br/>{tr('Bergerak bersama.','Moving together.')}</h1><p>{tr('Ruang kerja digital untuk kolaborasi, percakapan dan berbagi dokumen.','Your digital workspace for conversations and collaboration.')}</p><div className="story-features"><span><MessageCircle size={17}/>{tr('Percakapan','Messaging')}</span><span><FolderOpen size={17}/>{tr('Berbagi file','File sharing')}</span><span><Users size={17}/>{tr('Direktori','Directory')}</span></div><div className="story-card"><Shield size={23}/><span>INTERNAL PLATFORM<br/><small>PT Putra Perkasa Abadi</small></span></div></div><section className="login-card"><div className="brand-mark"><img src="/ppa-logo.png" alt="Logo PPA"/></div><div className="eyebrow">PPA CONNECT / WORKSPACE</div><h2>{tr('Selamat datang','Welcome back')}</h2><p>{tr('Masuk untuk melanjutkan ke ruang kerja.','Sign in to your workspace.')}</p><form onSubmit={doLogin}><label>{tr('Email perusahaan','Company email')}<div className="login-field"><Mail size={18}/><input type="email" autoComplete="username" placeholder="nama@perusahaan" required disabled={busy} value={login.email} onChange={e=>{setMailChallenge('');setLogin({...login,email:e.target.value,otp:'',new_password:''});setTemporary(false);setNeedOTP(false)}}/></div></label><label>Password<div className="login-field"><LockKeyhole size={18}/><input type={showPassword?'text':'password'} autoComplete="current-password" required disabled={busy} value={login.password} onChange={e=>{setMailChallenge('');setLogin({...login,password:e.target.value,otp:''})}}/><button type="button" className="icon-btn password-toggle" aria-label={showPassword?tr('Sembunyikan password','Hide password'):tr('Tampilkan password','Show password')} onClick={()=>setShowPassword(v=>!v)}>{showPassword?<EyeOff size={19}/>:<Eye size={19}/>}</button></div></label>{temporary&&<label>Password baru (minimal 14 karakter)<div className="login-field"><LockKeyhole size={18}/><input type="password" autoComplete="new-password" required minLength={14} maxLength={256} value={login.new_password||''} onChange={e=>setLogin({...login,new_password:e.target.value})}/></div></label>}{needOTP&&<label>Kode Authenticator atau recovery code<div className="login-field"><Shield size={18}/><input autoComplete="one-time-code" required maxLength={24} value={login.otp} onChange={e=>setLogin({...login,otp:e.target.value})}/></div><small className="login-mfa-hint">Gunakan kode baru jika kode sebelumnya sudah dipakai.</small></label>} {mailChallenge&&<label>{tr('Kode dari email','Email code')}
 <div className="login-field"><Shield size={18}/><input autoFocus inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={login.otp} disabled={busy} onChange={e=>setLogin({...login,otp:e.target.value.replace(/[^0-9]/g,'')})}/></div>
 <small className="login-mfa-hint" role="status">{tr('Masukkan 6 digit dalam 5 menit. Periksa juga folder spam.','Enter 6 digits within 5 minutes. Check spam too.')}</small></label>}
 {emailReady && !temporary && !needOTP && !mailChallenge ?
   <button type="submit" className="primary login-submit" value="send-email" disabled={busy||!!resendTime}>
     <Mail size={18}/>{busy?tr('Memproses…','Processing…'):resendTime?tr('Kirim ulang dalam ','Resend in ')+resendTime:tr('Kirim OTP ke email','Send email OTP')}
   </button> :
   <LoginButton busy={busy} enabled={motionPrefs.enabled} tr={tr} actionLabel={mailChallenge?tr('Verifikasi dan masuk','Verify and sign in'):null}/>}
 {!temporary&&!needOTP&&<div className="pk-choice">
 {emailReady===false?<small>{tr('OTP email belum tersedia.','Email OTP unavailable.')}</small>:
 mailChallenge||emailReady===null?<button type="submit" value="send-email" formNoValidate={!!mailChallenge} disabled={busy||!!resendTime}><Mail size={18}/>{resendTime?tr('Kirim ulang dalam ','Resend in ')+resendTime:mailChallenge?tr('Kirim ulang kode','Resend code'):tr('Kirim OTP ke email','Send email OTP')}</button>:
 <button className="pk-other" type="submit" disabled={busy}>{tr('Masuk dengan Authenticator atau kode pemulihan','Use Authenticator or recovery code')}</button>}
 {mailChallenge&&<button type="button" className="pk-other" disabled={busy} onClick={cancelMail}>{tr('Kembali','Back')}</button>}
 </div>}</form>{!temporary&&!mailChallenge&&<details style={{textAlign:'center',marginTop:12,fontSize:13}}>
 <summary style={{cursor:'pointer'}}>{tr('Pilihan masuk lainnya','Other sign-in options')}</summary><PasskeyLogin auth={auth} busy={busy} setBusy={setBusy} setError={setError} complete={completeLogin} tr={tr}/></details>}{error&&<p className="error" role="alert">{error}</p>}<div className="login-tools">{tools}</div><small className="login-security"><Shield size={13}/>{tr('Akses terbatas untuk karyawan PPA','Restricted to PPA employees')}</small>
 <nav className="login-policies" aria-label={tr('Informasi layanan','Service information')}>
   <a href="/about.html" target="_blank" rel="noopener">{tr('Tentang','About')}</a>
   <a href="/privacy.html" target="_blank" rel="noopener">{tr('Kebijakan Privasi','Privacy Policy')}</a>
   <a href="/terms.html" target="_blank" rel="noopener">{tr('Ketentuan Layanan','Terms of Service')}</a>
 </nav></section></main>;
 function openPage(id, card, filter = 'active') {
   if (card) captureCard(card);
   if (id === 'directory') setDirectoryFilter(filter);
   if (id === 'chat') setMobileChat(false);
   setPage(id);
   setMenu(false);
 }
 const visibleMessages=historySearch.trim()?messages.filter(m=>!m.deleted&&[m.body,m.sender_name,m.attachment?.filename].join(' ').toLowerCase().includes(historySearch.trim().toLowerCase())):messages;
 const typingHere=Object.values(typers).filter(v=>v.peer===selected);const people=users.filter(u=>u.id!==user.id&&[u.name,u.email,u.department].join(' ').toLowerCase().includes(search.toLowerCase()));const person=users.find(u=>u.id===selected);const canSend=selected===null||Boolean(person);
 return <div className="app-shell">{lockScreen}
 {!locked&&<SessionAlert admin={user?.role==='admin'} auth={auth} token={token} openSettings={()=>{setPage('settings');setMenu(false)}}/>}
 <PointerSpotlight enabled={motionPrefs.enabled}/>{menu&&<button className="scrim" aria-label="Close navigation" onClick={()=>setMenu(false)}/>}<aside ref={sidebar} className={'sidebar '+(menu?'open':'')}><div className="brand"><div className="brand-mark small"><img src="/ppa-logo.png" alt="Logo PPA"/></div><div className="nav-label"><b>PPA CONNECT</b><small>DIGITAL WORKSPACE</small></div><button className="mobile-close icon-btn" aria-label="Close menu" onClick={()=>setMenu(false)}><X/></button></div><span className="nav-caption nav-label">WORKSPACE</span><nav>{nav.filter(n=>(n[0]!=='admin'||user.role==='admin') && (n[0]!=='radar'||radarAllowed)).map(([id,Icon,a,b])=><motion.button key={id} {...cardMotion(motionPrefs.enabled)} aria-current={page===id?'page':undefined} title={lang==='id'?a:b} className={page===id?'active':''} onClick={()=>openPage(id)}><Icon size={21}/><span className="nav-label">{lang==='id'?a:b}</span>{id==='chat'&&<Badge n={totalUnread}/>}{id==='calls'&&<Badge n={calls.view?.phase==='incoming'?1:0}/>}</motion.button>)}</nav><div className="sidebar-bottom"><div className="user-mini"><Avatar name={user.name} photo={user.avatar}/><div className="nav-label"><b>{user.name}</b><small>{user.department} · {user.role}</small></div></div><button title="Log out" onClick={logout}><LogOut size={20}/><span className="nav-label">{tr('Keluar','Log out')}</span></button></div></aside><main className="main"><header className="topbar"><button className="mobile-menu icon-btn" aria-label="Open menu" onClick={()=>setMenu(true)}><Menu/></button><div className="top-title"><small>WORKSPACE / PPA</small><b>{label}</b></div><div className="connection" title={tr('Pesan tetap diperbarui berkala jika WebSocket terputus','Messages still refresh if WebSocket disconnects')}>{status==='online'?<Wifi size={15}/>:<WifiOff size={15}/>}<span>{status==='online'?tr('Real-time aktif','Live'):status==='connecting'?tr('Menghubungkan','Connecting'):tr('Mode sinkronisasi','Sync mode')}</span></div><div className="top-actions"><div className="notification-wrap"><button className="icon-btn bell-btn" aria-label={tr('Notifikasi pesan','Message notifications')} aria-expanded={alerts} onClick={()=>{setAlerts(!alerts);refreshUnread()}}><Bell size={21}/><Badge n={totalUnread}/></button>{alerts&&<div className="notification-menu"><div className="notification-title"><b>{tr('Pesan belum dibaca','Unread messages')}</b><button className="icon-btn" onClick={()=>setAlerts(false)} aria-label="Close"><X size={16}/></button></div>{totalUnread===0?<p>{tr('Tidak ada pesan baru','No new messages')}</p>:Object.entries(unread).filter(([,n])=>n>0).map(([k,n])=><button key={k} onClick={()=>select(k==='0'?null:Number(k))}><span>{k==='0'?tr('Ruang umum','General room'):users.find(u=>u.id===Number(k))?.name||tr('Pengguna','User')}</span><Badge n={n}/></button>)}</div>}</div>{tools}<button className="top-profile" title={tr('Profil saya','My profile')} aria-label={tr('Profil saya','My profile')} onClick={()=>{setPage('profile');setMenu(false)}}><Avatar name={user.name} photo={user.avatar}/></button></div></header>
 <RadiusShare onSharing={setSharing} key={token} userId={token} auth={auth} home={page==='home'}/>
 <CallSurface calls={calls} user={user} users={users} enabled={motionPrefs.enabled}/>
 <div className="ppa-page-curtain" aria-hidden="true"/>
 {page==='chat'?<section className={'chat-layout '+(mobileChat?'show-chat':'')}><aside className="contact-panel"><div className="panel-heading"><div><span className="eyebrow">MESSENGER</span><h2>{tr('Percakapan','Conversations')}</h2><p className="panel-sub">{tr('Ruang kerja tim Anda','Your team workspace')}</p></div>{user.role==='admin'&&<button className="icon-btn add" title={tr('Tambah karyawan','Add employee')} onClick={()=>setShowCreate(true)}><Plus/></button>}</div><label className="search"><Search size={19}/><input aria-label="Search" placeholder={tr('Cari karyawan...','Search employees...')} value={search} onChange={e=>setSearch(e.target.value)}/></label><div className="contact-list"><span className="list-label">{tr('RUANG BERSAMA','SHARED ROOM')}</span><button className={'contact '+(selected===null?'chosen':'')} onClick={()=>select(null)}><span className="avatar group-avatar"><Hash/></span><span><b>{tr('Ruang umum','General room')}</b><small>{Object.values(typers).some(v=>v.peer===null)?tr('Sedang mengetik…','Typing…'):tr('Semua karyawan','All employees')}</small></span><Badge n={unread['0']}/><ChevronRight size={16}/></button><span className="list-label count-label">{tr('PESAN PRIBADI','DIRECT MESSAGES')}<span>{people.length}</span></span>{people.map(u=><button key={u.id} className={'contact '+(selected===u.id?'chosen':'')} onClick={()=>select(u.id)}><Avatar name={u.name} photo={u.avatar} online={u.online}/><span><b>{u.name}</b><small>{Object.values(typers).some(v=>v.peer===u.id)?tr('Sedang mengetik…','Typing…'):u.online?'Online':u.status||u.department}</small></span><Badge n={unread[String(u.id)]}/><ChevronRight size={16}/></button>)}{people.length===0&&<div className="list-empty">{search?tr('Tidak ada hasil.','No results.'):tr('Belum ada rekan kerja. Tambahkan akun uji melalui direktori.','No coworkers yet. Add a test account in Directory.')}</div>}</div><div className="panel-foot"><Shield size={15}/>{tr('Pesan pribadi hanya untuk peserta.','Direct messages are limited to participants.')}</div></aside><article className="conversation"><header className="conversation-head"><button className="mobile-back icon-btn" aria-label="Back to conversations" onClick={()=>setMobileChat(false)}><ArrowLeft/></button>{selected===null?<span className="avatar group-avatar"><Hash/></span>:<button className="profile-click" disabled={!person} title="Lihat profil karyawan" onClick={()=>setVisit(person.id)}><Avatar name={person?.name||'P'} photo={person?.avatar} online={person?.online}/></button>}<div className="conversation-title">{selected===null?<b>{tr('Ruang umum','General room')}</b>:<button className="profile-name" disabled={!person} onClick={()=>setVisit(person.id)}><b>{person?.name||tr('Pengguna tidak aktif','Inactive user')}</b></button>}<small>{selected===null?tr('Ruang bersama · semua akun aktif','Shared room · all active accounts'):typingHere.length?tr('Sedang mengetik…','Typing…'):presence(person)||tr('Percakapan pribadi','Private conversation')}</small></div><ChatSecurity auth={auth} user={user} users={users} peer={selected}/><span className="head-tag"><Shield size={14}/>{selected===null?'PUBLIC':'PRIVATE'}</span></header>{pinned&&<div className="pinned-banner"><Pin size={17}/><button onClick={()=>goToMessage(pinned.id)}><b>Pesan disematkan</b><small>{pinned.body||pinned.attachment?.filename||"Lampiran"}</small></button><button className="icon-btn" title="Lepas sematan" onClick={()=>pinMessage(null).catch(e=>setError(e.message))}><X size={17}/></button></div>}<div ref={messageList} className={"messages wallpaper-"+wall} aria-live="polite">{loading&&messages.length===0?<div className="empty-chat">{tr('Memuat pesan…','Loading messages…')}</div>:messages.length===0?<div className="empty-chat"><div className="empty-icon"><MessageSquare size={34}/></div><h3>{tr('Mulai percakapan','Start a conversation')}</h3><p>{tr('Kirim pesan, foto, dokumen, atau tautan pertama.','Send your first message, photo, document, or link.')}</p></div>:visibleMessages.map((m,i)=><React.Fragment key={m.id}>{(i===0||new Date(visibleMessages[i-1].created_at).toDateString()!==new Date(m.created_at).toDateString())&&<div className="date-divider"><span>{new Date(m.created_at).toLocaleDateString(lang==='id'?'id-ID':'en-GB',{day:'numeric',month:'short',year:'numeric'})}</span></div>}<div id={'msg-'+m.id} data-message-id={m.id} className={'message-row '+(m.sender_id===user.id?'mine':'')}>{m.sender_id!==user.id&&<button className="profile-click" title="Lihat profil pengirim" onClick={()=>setVisit(m.sender_id)}><Avatar name={m.sender_name||'P'} photo={users.find(u=>u.id===m.sender_id)?.avatar}/></button>}<div className="bubble"><small>{m.sender_id===user.id?tr('Anda','You'):m.sender_name}</small>{m.deleted?<div className="deleted-message">Pesan ini telah dihapus</div>:<>{m.forwarded&&<span className="forwarded-label">↪ Diteruskan</span>}{m.reply&&<Quote name={m.reply.name} body={m.reply.body} onClick={()=>goToMessage(m.reply.id)}/>} {m.poll_id?<PollCard id={m.poll_id} auth={auth} user={user} report={setError}/>:m.body&&<div className="message-body"><TextLinks text={m.body}/></div>}{m.attachment&&<Attachment key={m.attachment.id} file={m.attachment} token={token} report={setError}/>}</>}<div className="message-meta">{m.edited&&<small>diedit</small>}<time>{new Date(m.created_at).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</time>{m.sender_id===user.id&&!m.deleted&&<Receipt message={m}/>}</div><MessageActions message={m} user={user} users={users} auth={auth} report={setError} onReply={setReply} onUpdate={d=>{if(belongs(d,choice.current,user.id))setMessages(old=>merge(old,[d]))}} onPin={pinMessage}/></div></div></React.Fragment>)}{typingHere.length>0&&<div className="message-row typing-row"><div className="bubble typing-bubble" role="status" aria-label={typingHere.map(v=>v.name).join(', ')+' '+tr('sedang mengetik','typing')}>{selected===null&&<small>{typingHere.map(v=>v.name).join(', ')}</small>}<div className="typing-dots"><i/><i/><i/></div></div></div>}<div ref={bottom}/></div><form className="composer" onSubmit={send}><div className="composer-extra"><EmojiPicker disabled={!canSend||sending} onPick={emoji=>{if((text+emoji).length<=4000)typeText(text+emoji)}}/><button className="social-link" type="button" disabled={!canSend||sending} onClick={()=>setPollOpen(true)}><BarChart3 size={17}/> Polling</button><button className="social-link" type="button" onClick={()=>{setShowHistorySearch(v=>!v);setHistorySearch('')}}><Search size={16}/> {tr('Cari pesan','Find message')}</button></div>{showHistorySearch&&<div className="history-filter"><input placeholder="Cari 100 pesan terakhir..." onKeyDown={e=>{if(e.key==='Enter')e.preventDefault()}} value={historySearch} onChange={e=>setHistorySearch(e.target.value)}/><small>{visibleMessages.length} hasil</small></div>}{reply&&<div className="reply-draft"><Quote name={reply.sender_name} body={reply.body||reply.attachment?.filename||"Pesan"} onClick={()=>goToMessage(reply.id)}/><button type="button" className="icon-btn" onClick={()=>setReply(null)} aria-label="Batal balas"><X size={18}/></button></div>}<input ref={input} type="file" hidden accept=".png,.jpg,.jpeg,.gif,.webp,.pdf,.docx,.xlsx,.pptx,.txt,.csv,.mp4,.mp3,.webm,.ogg,.m4a,.wav,.aac,.3gp" onChange={e=>{pick(e.target.files[0]);e.target.value=''}}/>{file&&<div className="file-picked">{/^(audio\/)|\.(webm|ogg|m4a|wav|mp3|aac|3gp)$/i.test(file.type+' '+file.name)?<Mic size={20}/>:<FileText size={20}/>}<span>{file.name} <small>· {size(file.size)}</small></span><button type="button" className="icon-btn" aria-label="Remove file" onClick={()=>setFile(null)} disabled={sending}><X size={18}/></button>{/^(audio\/)|\.(webm|ogg|m4a|wav|mp3|aac|3gp)$/i.test(file.type+' '+file.name)&&<AudioPreview file={file}/>}</div>}<div className="composer-line"><button type="button" className="icon-btn attach-btn" title="Lampiran / Attachment (10 MB)" disabled={!canSend||sending} onClick={()=>input.current.click()}><Paperclip size={23}/></button><textarea aria-label={tr('Tulis pesan','Write a message')} rows={1} maxLength={4000} value={text} disabled={!canSend||sending} placeholder={tr('Tulis pesan...','Write a message...')} onChange={e=>typeText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&matchMedia('(pointer:fine)').matches){e.preventDefault();send(e)}}}/><VoiceRecorder key={keyOf(selected)} onFile={pick} report={setError} disabled={!canSend||sending||!!file} tr={tr}/><motion.button className="send" {...cardMotion(motionPrefs.enabled&&canSend&&!sending&&Boolean(text.trim()||file))} type="submit" aria-label="Send message" disabled={!canSend||sending||(!text.trim()&&!file)}><Send size={20}/><span>{sending?'...':tr('Kirim','Send')}</span></motion.button></div><div className="composer-help">{tr('Lampiran maks. 10 MB · Tautan http/https dapat diklik','Attachments max 10 MB · HTTP/HTTPS links are clickable')}</div></form></article></section>:<WorkspacePage key={page} page={page} enabled={motionPrefs.enabled}><div className="section-title"><div><span className="eyebrow">PPA WORKSPACE</span><h1>{label}</h1></div>{page==='directory'&&user.role==='admin'&&<button className="primary" onClick={()=>setShowCreate(true)}><Plus size={19}/>{tr('Tambah karyawan','Add employee')}</button>}</div>{page==='home'?<><HomePage motionEnabled={motionPrefs.enabled} auth={auth} user={user} employeeGroups={employeeGroups} totalUnread={totalUnread} open={openPage}/></>:page==='news'?<NewsPage auth={auth} user={user} token={token} api={API} report={setError}/>:page==='moments'?<MomentsPage auth={auth} user={user} token={token} api={API} report={setError}/>:page==='polls'?<PollsPage auth={auth} user={user} users={users} report={setError}/>:page==='calendar'?<CalendarPage auth={auth} user={user} report={setError}/>:page==='tasks'?<TasksPage auth={auth} user={user} report={setError}/>:page==='apps'?<AppsPage auth={auth} user={user} report={setError}/>:page==='directory'?<DirectoryPage groups={employeeGroups} filter={directoryFilter} setFilter={setDirectoryFilter}
   user={user} setVisit={setVisit} select={select} tr={tr} motionEnabled={motionPrefs.enabled}/>:page==='profile'?<article className="setting-card"><ProfileEditor auth={auth} user={user} onChange={updateProfile} report={setError}/><hr/><h3>{tr('Ubah password','Change password')}</h3><form className="stack" onSubmit={changePassword}><label>{tr('Password saat ini','Current password')}<input type="password" autoComplete="current-password" required value={password.current_password} onChange={e=>setPassword({...password,current_password:e.target.value})}/></label><label>{tr('Password baru (minimal 14 karakter)','New password (minimum 14 characters)')}<input type="password" autoComplete="new-password" required minLength={14} maxLength={256} value={password.new_password} onChange={e=>setPassword({...password,new_password:e.target.value})}/></label><label>Kode 2FA / recovery code (jika aktif)<input autoComplete="one-time-code" maxLength={24} value={password.otp} onChange={e=>setPassword({...password,otp:e.target.value})}/></label><button className="primary" disabled={busy}>{tr('Simpan','Save')}</button></form></article>:page==='settings'?<article className="setting-card"><h3>{tr('Tema tampilan','Appearance')}</h3><div className="theme-options" role="group" aria-label={tr('Pilih tema','Choose theme')}>{[['light',tr('Terang','Light'),tr('Bersih & profesional','Clean & professional')],['dark',tr('Gelap','Dark'),tr('Navy & nyaman','Comfortable navy')],['ppa','PPA',tr('Merah putih perusahaan','Corporate red & white')]].map(([v,name,desc])=><button key={v} type="button" aria-pressed={theme===v} className={'theme-choice '+(theme===v?'chosen':'')} onClick={()=>setTheme(v)}><span className={'theme-sample sample-'+v}><i/><span><b/><em/><em/></span></span><span className="theme-name">{name}{theme===v&&<span className="theme-check">✓</span>}</span><small>{desc}</small></button>)}</div><MotionSettings {...motionPrefs} tr={tr}/><PushSettings auth={auth} user={user} sound={sound} toggleSound={toggleSound} testSound={testSound} onActive={v=>{pushActive.current=v}}/><h3>Wallpaper percakapan</h3><div className="wallpaper-options">{[['dots','Klasik'],['ocean','Ocean'],['plain','Polos']].map(([v,l])=><button key={v} className={'wall-choice wallpaper-'+v+(wall===v?' selected':'')} onClick={()=>setWall(v)}>{l}</button>)}</div><InstallCard/><ProtectionPanel auth={auth} user={user}/><SecuritySettings auth={auth} user={user}/><AccountProtection auth={auth} user={user}/><h3>{tr('Bahasa','Language')}</h3><div className="settings-row"><button className="secondary" onClick={()=>setLang('id')}>Indonesia {lang==='id'?'✓':''}</button><button className="secondary" onClick={()=>setLang('en')}>English {lang==='en'?'✓':''}</button></div></article>:page==='radar'?(radarAllowed?<RadarPage access={radarAccess} key={token} users={users} auth={auth}/>:<p>Akses Live Radar diperlukan.</p>):page==='admin'&&user.role==='admin'?<AdminCenter auth={auth} api={API} token={token} user={user} report={setError} onCreate={()=>setShowCreate(true)} onAccounts={()=>auth('/api/users').then(setUsers).catch(()=>{})}/>:page==='calls'?<CallsPage calls={calls} auth={auth} user={user} users={users} report={setError}/>:page==='groups'?<GroupsPage motionEnabled={motionPrefs.enabled} auth={auth} user={user} users={users} report={setError}/>:<CompanyPage auth={auth} user={user} token={token} api={API} report={setError}/>}</WorkspacePage>}
 {!(page==='chat'&&mobileChat)&&<nav className="mobile-dock" aria-label={tr('Navigasi cepat','Quick navigation')}>{[['home',Home,tr('Beranda','Home')],['chat',MessageCircle,tr('Pesan','Chat')],['moments',Camera,'Moments']].map(([id,Icon,label])=><button key={id} className={page===id?'active':''} onClick={()=>openPage(id)}><Icon size={21}/>{id==='chat'&&<Badge n={totalUnread}/>}<span>{label}</span></button>)}<button className={menu?'active':''} onClick={()=>setMenu(true)}><MoreHorizontal size={22}/><span>{tr('Lainnya','More')}</span></button></nav>}
 </main>{visit!==null&&<EmployeeProfile key={visit} id={visit} self={user} auth={auth} onClose={()=>setVisit(null)} onChat={id=>{setVisit(null);if(id===user.id){setPage('profile');setMenu(false)}else select(id)}}/>}{page==='chat'&&pollOpen&&<div className="social-modal-backdrop" onClick={()=>setPollOpen(false)}><div className="social-modal" role="dialog" aria-modal="true" aria-label="Buat polling" onClick={e=>e.stopPropagation()}><PollComposer key={keyOf(selected)} auth={auth} user={user} kind={selected==null?'general':'direct'} targetId={selected} report={setError} onClose={()=>setPollOpen(false)}/></div></div>}{incoming&&<div className="incoming-toast" role="status"><button onClick={()=>select(incoming.peer)}><MessageCircle size={22}/><span><b>{incoming.name}</b><small>{incoming.body}</small></span></button><button className="icon-btn" aria-label="Dismiss" onClick={()=>setIncoming(null)}><X size={18}/></button></div>}{showCreate&&!locked&&<EmployeeCreate auth={auth} user={user} form={form} tr={tr}
   close={()=>{setShowCreate(false);setForm(blank)}} saved={employeeSaved}>
   {[['name',tr('Nama lengkap','Full name'),'text'],['email','Email','email'],['password',tr('Password awal (min. 14 karakter)','Initial password (min. 14 characters)'),'password'],['department',tr('Departemen','Department'),'text']].map(([k,l,type])=><label key={k}>{k==='password'?'Password sementara · berlaku 24 jam':l}<input required type={type} autoComplete={k==='password'?'new-password':'off'} minLength={k==='password'?14:undefined} maxLength={k==='password'?256:undefined} value={form[k]} onChange={e=>setForm({...form,[k]:e.target.value})}/></label>)}<label>{tr('Peran','Role')}<select value={form.role} onChange={e=>setForm({...form,role:e.target.value})}><option value="staff">Staff</option><option value="department_admin">Admin departemen</option><option value="admin">Admin</option></select></label>
 </EmployeeCreate>}{(error||notice)&&<div className={'toast '+(error?'bad':'')} role="status"><span>{error||notice}</span><button className="icon-btn" aria-label="Dismiss" onClick={()=>{setError('');setNotice('')}}><X size={18}/></button></div>}</div>
}
import {EmployeeActivation} from './EmployeeActivation.jsx'
const invite = /^#(aktivasi|ganti-email)\/([a-f0-9]{48})$/.exec(location.hash)
createRoot(document.getElementById('root')).render(invite ? <EmployeeActivation invitation={invite[2]} change={invite[1]==='ganti-email'}/> : <App/>);
if('serviceWorker' in navigator && window.isSecureContext )navigator.serviceWorker.register('/sw.js',{updateViaCache:'none'}).then(r=>r.update()).catch(()=>{});
