const radar = window.Capacitor.Plugins.Radar
const el = id => document.getElementById(id)
const wita = new Intl.DateTimeFormat('id-ID',{timeZone:'Asia/Makassar',timeStyle:'medium'})
let due=0, pending=false, loggedIn=false
async function schedule(){
  if(!loggedIn || pending) return
  pending=true
  try {
    const data=await radar.schedule()
    el('schedule').textContent=data.status+(data.end?' · selesai '+data.end+' WITA':'')
    el('schedule').classList.toggle('available',data.available)
  } catch(e){
    el('schedule').textContent=e.message
    el('schedule').classList.remove('available')
  } finally {pending=false; due=Date.now()+60000}
}
async function refresh(){
  const state = await radar.status()
  el('build').textContent=state.server==='https://ppa-connect-production.up.railway.app' ? 'V10 · PROD' : 'V10 · UJI'
  if(state.version){
    el('build').textContent='V'+state.version
    el('android').hidden=!state.login
    el('permissions').hidden=state.ready
    el('gpsSettings').hidden=state.deviceGps
    el('activity').hidden=!state.login
    const stale=state.last && Date.now()-state.last>=45000
    const live=state.active && !stale && state.message==='Posisi dibagikan'
    el('activity').textContent=live?'Pin tampil':state.active?'Sesi aktif · pin belum terkonfirmasi':'Berbagi nonaktif'
    el('activity').className=live?'live':state.active?'waiting':''
    if(!loggedIn && state.login) due=0
    loggedIn=state.login
    if(loggedIn && Date.now()>=due) schedule()
  }
  el('login').hidden=state.login
  el('session').hidden=!state.login
  el('consent').hidden=state.active
  el('stop').hidden=!state.active
  for(const id of ['server','message','network','gps']) el(id).textContent=state[id]
  el('last').textContent=state.last ? wita.format(state.last)+' WITA' : '—'
  if(state.version && state.active && state.last && Date.now()-state.last>=45000 && state.message==='Posisi dibagikan')
    el('message').textContent='Pembaruan terlambat · menunggu posisi baru'
  el('question').hidden=!state.prompt
  el('reason').textContent=state.prompt?.reason || ''
}
async function run(method,data){
  el('error').textContent=''
  try { await radar[method](data || {}) }
  catch(e){ el('error').textContent=e.message }
  finally { await refresh() }
}
el('reload').onclick=schedule
el('permissions').onclick=()=>run('settings',{gps:false})
el('gpsSettings').onclick=()=>run('settings',{gps:true})
document.addEventListener('visibilitychange',()=>{if(!document.hidden){due=0; refresh().catch(()=>{})}})
el('login').onsubmit=event=>{
  event.preventDefault()
  const data={email:el('email').value.trim(),password:el('password').value,otp:el('otp').value}
  el('password').value=el('otp').value=''
  run('login',data)
}
el('start').onclick=async()=>{
  el('start').disabled=true
  await run('start',{consent:true,stationary:el('stationary').checked,autoResume:el('resume').checked})
  el('resume').checked=false
  el('start').disabled=false
}
el('stop').onclick=()=>run('stop')
el('logout').onclick=()=>{el('stationary').checked=el('resume').checked=false;el('schedule').textContent='Memeriksa jadwal…';run('logout')}
el('question').onclick=e=>{
  if(e.target.tagName==='BUTTON') run('reply',{answer:e.target.dataset.answer||e.target.textContent})
}
// Read UI state only. GPS and all network work live in the native service.
async function render(){
  if(!document.hidden) try {await refresh()} catch(e){el('error').textContent=e.message}
  setTimeout(render,1000)
}
render()
