const radar = window.Capacitor.Plugins.Radar
const el = id => document.getElementById(id)
const wita = new Intl.DateTimeFormat('id-ID',{timeZone:'Asia/Makassar',hour:'2-digit',minute:'2-digit',second:'2-digit'})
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
    el('powerWarning').hidden=!state.restricted && !state.saving
    el('powerWarning').textContent=state.restricted?'Android membatasi aktivitas latar belakang. Periksa pengaturan baterai.':'Hemat daya aktif. Pembaruan GPS dapat tertunda.'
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
  el('reason').textContent=(state.prompt && state.prompt.reason) || ''
}
async function run(method,data){
  el('error').textContent=''
  try { await radar[method](data || {}) }
  catch(e){ el('error').textContent=e.message }
  finally { await refresh() }
}
el('reload').onclick=schedule
el('batterySetup').onclick=()=>run('settings',{gps:false})
el('permissions').onclick=()=>run('settings',{gps:false})
el('gpsSettings').onclick=()=>run('settings',{gps:true})
document.addEventListener('visibilitychange',()=>{if(!document.hidden){due=0; refresh().catch(()=>{})}})
let signingIn=false
function challenge(required){
  el('factor').hidden=!required
  el('otp').disabled=!required
  el('otp').required=required
  el('otp').value=''
  el('submitLogin').textContent=required?'Verifikasi dan masuk':'Masuk'
}
for(const name of ['email','password']){
  el(name).oninput=()=>{challenge(false);el('error').textContent=''}
}
el('login').onsubmit=async event=>{
  event.preventDefault()
  if(signingIn) return
  const data={email:el('email').value.trim(),password:el('password').value}
  if(!el('factor').hidden){
    data.otp=el('otp').value.trim()
    if(!data.otp){el('error').textContent='Masukkan kode verifikasi.';return}
  }
  signingIn=true
  el('error').textContent=''
  el('submitLogin').disabled=true
  el('submitLogin').textContent='Memeriksa…'
  for(const id of ['email','password','otp']) el(id).readOnly=true
  try {
    await radar.login(data)
    el('stationary').checked=false
    el('musala').checked=el('resume').checked=true
    showScope()
    challenge(false)
    el('password').value=''
  } catch(e){
    const retry=e.code==='MFA_REQUIRED' || (data.otp && e.code==='HTTP_401')
    challenge(!!retry)
    if(!retry) el('password').value=''
    el('error').textContent=e.message
  } finally {
    signingIn=false
    for(const id of ['email','password','otp']) el(id).readOnly=false
    el('submitLogin').disabled=false
    if(!el('factor').hidden) el('otp').focus()
  }
  await refresh()
}
function showScope(){
  const area=el('musala').checked ? 'Termasuk area musala' : 'Tanpa area musala'
  const resume=el('resume').checked ? 'Lanjut otomatis pukul 13.00 WITA jika shift masih aktif dan HP mengizinkan.' : 'Tidak lanjut otomatis setelah jeda.'
  el('scopeSummary').textContent=area+'. '+resume
}
el('musala').onchange=el('resume').onchange=showScope
showScope()
el('start').onclick=async()=>{
  el('start').disabled=true
  await run('start',{consent:true,includeMusala:el('musala').checked,stationary:el('stationary').checked,autoResume:el('resume').checked})
  el('start').disabled=false
}
el('stop').onclick=()=>run('stop')
el('logout').onclick=()=>{el('schedule').textContent='Memeriksa jadwal…';run('logout')}
el('question').onclick=e=>{
  if(e.target.tagName==='BUTTON') run('reply',{answer:e.target.dataset.answer||e.target.textContent})
}
// Read UI state only. GPS and all network work live in the native service.
async function render(){
  if(!document.hidden) try {await refresh()} catch(e){el('error').textContent=e.message}
  setTimeout(render,1000)
}
render()
