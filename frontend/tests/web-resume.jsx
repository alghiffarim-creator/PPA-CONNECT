import React from 'react'
import {createRoot} from 'react-dom/client'
import {RadiusShare} from '../src/RadiusShare.jsx'
import {local} from '../src/waraGeometry.js'
import {plan} from '../../mobile/android/app/src/test/resources/grid.json'

const p = plan.projection
const [latitude,longitude] = local([660,345],p).map((v,i)=>p.referenceLatLon[i]+v/p.metresPerDegreeLatLon[i])
const t = window.testRadar = {
  calls:[], watches:[], seconds:600, hidden:false,
  hide(value) {
    t.hidden=value
    document.dispatchEvent(new Event('visibilitychange'))
  },
  fix(age=0, watch=t.watches.at(-1)) {
    watch.success({coords:{latitude,longitude,accuracy:4},timestamp:Date.now()-age})
  }
}
Object.defineProperty(document,'hidden',{get:()=>t.hidden})
Object.defineProperty(navigator,'geolocation',{value:{
  watchPosition(success,error,options){return t.watches.push({success,error,options})-1},
  clearWatch(i){t.watches[i].cleared=true}
}})
window.confirm=()=>true
async function auth(path,opts={}) {
  const action=path.split('/').pop()
  t.calls.push({action,...JSON.parse(opts.body||'{}')})
  if(action==='inside' && t.reject) throw Object.assign(Error(),{status:409})
  if (path.endsWith('/owntracks/start')) {
    t.pilot.active = true
    return {password:'fixture-only'}
  }
  if (path.endsWith('/owntracks/stop')) t.pilot.active = false
  return {shift:1,plan,seconds:t.seconds,key:'a'.repeat(32),owntracks:t.pilot && {...t.pilot}}
}
if (location.search==='?pilot') t.pilot={assigned:true,paired:false,active:false}
createRoot(document.body).render(<RadiusShare home userId="42" auth={auth}/>)
