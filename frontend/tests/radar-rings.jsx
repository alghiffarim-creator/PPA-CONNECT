// Disposable local fixture for checking actual map pins and team portraits.
import React from 'react'
import {createRoot} from 'react-dom/client'
import {RadarPage} from '../src/radar.jsx'
const people = [
  {position:{x:300,y:250,age:0,accuracy:4},share_state:'visible',radius_seconds:42},
  {position:{x:440,y:500,age:0,accuracy:18},share_state:'visible',radius_seconds:42},
  {radius_seconds:0,signal:'late'}, {radius_seconds:0,signal:'offline'}, {radius_seconds:0}
].map((item,i)=>({id:i+1,user_id:i+1,name:'Uji '+i,status:'Dalam shift',start:'08:00',end:'16:00',...item}))
async function auth(path){
  return path.endsWith('/plan') ? {fence:[],calibration:'K6'} :
    {day:'2026-01-01',today:'2026-01-01',position_enabled:true,people}
}
createRoot(document.body).render(<RadarPage users={[]} auth={auth} access={['mess-wara']}/>)
