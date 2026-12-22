const radar = window.Capacitor.Plugins.Radar
const el = id => document.getElementById(id)
const wita = new Intl.DateTimeFormat('id-ID',{timeZone:'Asia/Makassar',timeStyle:'medium'})
async function refresh(){
  const state = await radar.status()
  el('build').textContent=state.server==='https://ppa-connect-production.up.railway.app' ? 'V10 · PROD' : 'V10 · UJI'
  el('login').hidden=state.login
  el('session').hidden=!state.login
  el('consent').hidden=state.active
  el('stop').hidden=!state.active
  for(const id of ['server','message','network','gps']) el(id).textContent=state[id]
  el('last').textContent=state.last ? wita.format(state.last)+' WITA' : '—'
  el('question').hidden=!state.prompt
  el('reason').textContent=state.prompt?.reason || ''
}
async function run(method,data){
  el('error').textContent=''
  try { await radar[method](data || {}) }
  catch(e){ el('error').textContent=e.message }
  finally { await refresh() }
}
el('login').onsubmit=event=>{
  event.preventDefault()
  const data={email:el('email').value.trim(),password:el('password').value,otp:el('otp').value}
  el('password').value=el('otp').value=''
  run('login',data)
}
function reset(){
  el('agree').checked=false
  el('start').disabled=true
}
el('agree').onchange=()=>{el('start').disabled=!el('agree').checked}
el('start').onclick=()=>{
  if(el('agree').checked) run('start',{consent:true,stationary:el('stationary').checked})
  reset()
}
el('stop').onclick=()=>run('stop')
el('logout').onclick=()=>{reset();run('logout')}
el('question').onclick=e=>{
  if(e.target.tagName==='BUTTON') run('reply',{answer:e.target.dataset.answer||e.target.textContent})
}
// Read UI state only. GPS and all network work live in the native service.
async function render(){
  if(!document.hidden) await refresh()
  setTimeout(render,1000)
}
render()
