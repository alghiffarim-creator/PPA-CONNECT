import React, {useId, useRef, useState} from 'react';
import {centroid, checkDistance, classify, fromLocal, local, validFence} from './waraGeometry';
import './wara.css';

const samples = [
  ['Jalan internal',501,366], ['Parkir',560,687], ['Lapangan',406,538],
  ['Staf 1',444,402], ['Gerbang',406,694], ['Trotoar',280,685],
  ['Jl. A. Yani',270,705], ['Lekukan kanan',742,460],
];
const labels = {
  inside: ['Di dalam pagar', 'Titik contoh lolos uji geometri. Zona kerja belum disahkan.'],
  outside: ['Di luar pagar', 'Hapus avatar dan akhiri sesi simulasi.'],
  edge: ['Batas belum pasti', 'Lingkaran menyentuh pagar. Sembunyikan avatar.'],
  private: ['Di dalam · Detail tertutup', 'Zona tertutup tersentuh. Penghitung berhenti.'],
  invalid: ['Draf tidak sah', 'Perbaiki bentuk pagar sebelum pengujian.'],
};
const pointName = i => 'P'+String(i+1).padStart(2,'0');
const coords = p => p.map(v=>v.toFixed(2)).join('  /  ');
const clamp = (n,min,max) => Math.min(max,Math.max(min,n));

function Verification({plan}) {
  const [values,set] = useState({});
  if (!plan.projection.referenceLatLon) return <p>Uji silang belum dikonfigurasi.</p>;
  return <details className="wara-check">
    <summary>Uji silang U1 dan U2</summary>
    <p>Masukkan hasil ukur terpisah dalam format lintang, bujur. Gunakan titik desimal. Data hanya ada di tab ini.</p>
    {Object.entries(plan.checks).map(([name,p])=>{
      const value=values[name] || '';
      const diff=checkDistance(value,p,plan.projection);
      return <label key={name}>{name} · {name==='U1'?'Sudut kiri bawah Staf 2':'Sisi kiri portal masuk'}
        <input autoComplete="off" placeholder="lintang, bujur" value={value}
          onChange={e=>set({...values,[name]:e.target.value})}/>
        <small role="status">{!value.trim()?'Belum diukur':diff===null?'Periksa format koordinat':'Selisih model '+diff.toFixed(1)+' m'}</small>
      </label>;
    })}
    <button onClick={()=>set({})}>Hapus isian</button>
  </details>;
}

// All interactions are ephemeral. No subscription to location, roster or shifts.
export default function WaraPreview({plan}) {
  const clip=useId().replace(/[^a-zA-Z0-9_-]/g,'');
  const drag=useRef(null);
  const [history,setHistory]=useState([]);
  const [candidate,setCandidate]=useState(null);
  const [edit,setEdit]=useState(false);
  const [selected,select]=useState(0);
  const [message,tell]=useState('');
  const [test,setTest]=useState(samples[0]);
  const [radius,setRadius]=useState(2);
  const [zoom,setZoom]=useState(1);
  const [focus,setFocus]=useState([460,405]);
  const fence=history.at(-1) || plan.fence;
  const ring=candidate || fence;
  const valid=validFence(ring);
  const center=centroid(valid?ring:fence);
  const dirty=ring.some((p,i)=>p.some((v,j)=>v!==plan.fence[i][j]));
  const [name,x,y]=test;
  const state=valid?classify([x,y],radius,ring,plan):'invalid';
  const [n,e]=local([x,y],plan.projection);
  const ellipse=Array.from({length:64},(_,i)=>{
    const angle=i*Math.PI/32;
    return fromLocal([n+radius*Math.cos(angle),e+radius*Math.sin(angle)],plan.projection);
  });
  const width=680/zoom,height=790/zoom;
  const left=clamp(focus[0]-width/2,120,800-width);
  const top=clamp(focus[1]-height/2,10,800-height);
  function commit(next) {
    if(!validFence(next)) {
      tell('Perubahan ditolak. Sisi berpotongan, keluar gambar atau titik terlalu dekat.');
      return;
    }
    if(next.some((p,i)=>p[0]!==fence[i][0]||p[1]!==fence[i][1])) {
      setHistory(h=>[...h.slice(-49),next]);
      tell('Draf berubah. Validasi sebelumnya tidak berlaku.');
    }
  }
  function shift(dx,dy) {
    const [a,b]=fence[selected];
    commit(fence.map((p,i)=>i===selected?[a+dx,b+dy]:p));
  }
  function position(ev) {
    return new DOMPoint(ev.clientX,ev.clientY).matrixTransform(ev.currentTarget.getScreenCTM().inverse());
  }
  function start(ev) {
    if(!ev.isPrimary || ev.button!==0) return;
    const pos=position(ev);
    const i=edit && ev.target.dataset.pin!=null ? Number(ev.target.dataset.pin) : -1;
    if(i>=0) select(i);
    ev.currentTarget.setPointerCapture(ev.pointerId);
    drag.current={i,id:ev.pointerId,pos,origin:[left+width/2,top+height/2],
      scale:ev.currentTarget.getScreenCTM().a,px:ev.clientX,py:ev.clientY};
  }
  function move(ev,end=false) {
    const d=drag.current;
    if(!d||d.id!==ev.pointerId)return;
    const dx=ev.clientX-d.px,dy=ev.clientY-d.py;
    const moved=Math.hypot(dx,dy)>3;
    if(end){drag.current=null;setCandidate(null);}
    if(d.i>=0) {
      if(!moved) return;
      const next=fence.map(([a,b],i)=>i===d.i?[a+dx/d.scale,b+dy/d.scale]:[a,b]);
      if(end) commit(next); else setCandidate(next);
    } else if(moved && zoom>1) {
      setFocus([d.origin[0]-dx/d.scale,d.origin[1]-dy/d.scale]);
    } else if(end&&!moved&&!edit) {
      setTest(['Titik pilihan',d.pos.x,d.pos.y]);
    }
  }
  function cancel(){drag.current=null;setCandidate(null);}
  function resetView(){setFocus(center);setZoom(1);}
  return <section className="wara">
    <div className="wara-heading">
      <div><strong>Mess Adaro Wara</strong><small>Pratinjau · GPS nonaktif · Tanpa data karyawan</small></div>
      <b>DEMO</b>
    </div>
    <div className="wara-layout">
      <div className="wara-pane">
        <div className="wara-tools">
          <button aria-pressed={edit} onClick={()=>{cancel();setEdit(!edit);tell('');}}>{edit?'Selesai edit':'Edit pagar'}</button>
          <button aria-label="Perkecil denah" disabled={zoom<=1} onClick={()=>setZoom(zoom-.5)}>−</button>
          <span>{zoom*100}%</span>
          <button aria-label="Perbesar denah" disabled={zoom>=4} onClick={()=>setZoom(zoom+.5)}>+</button>
          <button onClick={resetView}>Kembali ke pusat</button>
        </div>
        <svg className="wara-map" viewBox={[left,top,width,height].join(' ')}
          aria-label="Denah simulasi Mess Wara" style={{touchAction:edit || zoom>1 ? 'none':'pan-y'}} onPointerDown={start} onPointerMove={ev=>move(ev)}
          onPointerUp={ev=>move(ev,true)} onLostPointerCapture={cancel} onPointerCancel={cancel}>
          <image href={plan.map} x="120" y="10" width="680" height="790"/>
          <defs><clipPath id={clip}><polygon points={ring.join(' ')}/></clipPath></defs>
          <polygon points={ring.join(' ')} fill="none" stroke={valid?'#007666':'#cf3520'} strokeWidth="3" vectorEffect="non-scaling-stroke"/>
          {valid && <g clipPath={'url(#'+clip+')'}>
            <circle className="wara-wave" cx={center[0]} cy={center[1]} r="0" fill="none" stroke="#008474" strokeWidth="2"/>
          </g>}
          <g transform={'translate('+center.join(' ')+')'}>
            <circle r="11" fill="white" stroke="#de5118" strokeWidth="3"/><circle r="5" fill="#de5118"/>
          </g>
          {!edit && <g>
            <polygon points={ellipse.join(' ')} fill="#245cd438" stroke="#1d4fc0" strokeWidth="1.5"/>
            <circle cx={x} cy={y} r="6" fill="#245cd4" stroke="white" strokeWidth="2"/>
          </g>}
          {edit && ring.map(([a,b],i)=><circle key={i} data-pin={i} cx={a} cy={b}
            r={(i===selected?13:9)/Math.sqrt(zoom)} fill={i===selected?'#bc3a12':'#123747'} stroke="white" strokeWidth="2">
            <title>{pointName(i)}</title>
          </circle>)}
        </svg>
        <div className="wara-key"><span>🟠 Pusat</span><span>🟢 Pagar</span><span>{edit?'Simpul aktif · '+pointName(selected):'🔵 Titik uji'}</span><span>Ungu putus-putus · Rencana</span></div>
      </div>
      <div className="wara-side">
        <div className="wara-card">
          <small>{dirty?'Draf berubah · Validasi ulang':'Batas usulan · Belum terverifikasi'}</small>
          <strong>Pusat X / Y · {valid?coords(center):'—'}</strong>
          <p>RMSE empat patokan {plan.projection.fitRMSEm.toFixed(1)} m. Posisi pagar masih perkiraan.</p>
        </div>
        {edit ? <div className="wara-card">
          <strong>Editor pagar · 20 simpul</strong>
          <p>Tarik titik atau pilih nomor lalu geser dengan panah. Draf hilang saat keluar dari pratinjau.</p>
          <label>Simpul aktif<select value={selected} onChange={ev=>{const i=Number(ev.target.value);select(i);setFocus(fence[i]);}}>
            {ring.map((p,i)=><option value={i} key={i}>{pointName(i)} · {coords(p)}</option>)}
          </select></label>
          <div className="wara-tools">
            {[[0,-1,'Atas','↑'],[-1,0,'Kiri','←'],[1,0,'Kanan','→'],[0,1,'Bawah','↓']].map(([dx,dy,title,icon])=>
              <button key={title} aria-label={'Geser '+title} onClick={()=>shift(dx,dy)}>{icon}</button>)}
          </div>
          <div className="wara-tools">
            <button disabled={!history.length} onClick={()=>{setHistory(h=>h.slice(0,-1));tell('Perubahan diurungkan.');}}>Urungkan</button>
            <button disabled={!dirty} onClick={()=>{commit(plan.fence);tell('Batas awal dipulihkan.');}}>Pulihkan pagar</button>
          </div>
          <p role="status">{valid?message:'Bentuk tidak sah. Lepas untuk membatalkan.'}</p>
        </div> : <div className="wara-card">
          <small>{name} · Simulasi geometri</small>
          <strong role="status">{labels[state][0]}</strong><p>{labels[state][1]}</p>
          <div className="wara-samples">{samples.map(row=>
            <button key={row[0]} aria-pressed={row[0]===name} onClick={()=>{setTest(row);setFocus(row.slice(1));}}>{row[0]}</button>)}</div>
          <label>Ketidakpastian total · {radius} m
            <input type="range" min="0" max="30" value={radius} onChange={ev=>setRadius(+ev.target.value)}/>
          </label>
          <p>Ketuk denah untuk mencoba posisi lain. Perbesar lalu seret untuk menggeser peta.</p>
        </div>}
        <Verification plan={plan}/>
      </div>
    </div>
  </section>;
}
