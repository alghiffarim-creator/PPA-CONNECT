import React, {useEffect, useState} from 'react';

// Labels refer to the schematic only. They never enter the live people collection.
export function FReference({points, labels}) {
  return <g pointerEvents="none" aria-label="Gedung F, titik perkiraan">
    <rect x="536" y="159" width="38" height="125" rx="3" fill="none"
      stroke="#f6b647" strokeWidth="2" strokeDasharray="4 2"/>
    {points.map(({id,x,y}) => {
      const tx = id==='F7' ? x+48 : x+(x<550?-16:x>560?16:0);
      const ty = id==='F7' ? y+18 : y+(y<180?-14:y>260?14:0);
      return <g key={id}>
        {labels && <>
          <path d={`M${x} ${y}L${tx} ${ty}`} stroke="#14354c"/>
          <rect x={tx-9} y={ty-6} width="18" height="12" rx="3" fill="#14354c" stroke="white"/>
          <text x={tx} y={ty+3} fill="white" fontSize="9" fontWeight="bold" textAnchor="middle">{id}</text>
        </>}
        <circle cx={x} cy={y} r="2.2" fill="#ffb639" stroke="#563800" strokeWidth=".8"/>
      </g>;
    })}
  </g>;
}

function Replay({plan, traces}) {
  const [mode, setMode] = useState('0');
  const [anchor, setAnchor] = useState(true);
  const [index, seek] = useState(0);
  const [playing, play] = useState(false);
  const frames = traces[mode];
  const last = frames.length - 1;
  useEffect(() => {
    if (!playing) return;
    if (index >= last) { play(false); return; }
    const timer = setTimeout(() => seek(n => Math.min(n+1,last)), 110);
    return () => clearTimeout(timer);
  }, [playing,index,last]);
  const col = anchor ? 5 : 4;
  const frame = frames[index];
  const pin = frame[col];
  const total = frames.filter(f=>f[col]).length;
  return <div style={{paddingBottom:12}}>
    <p><strong>Simulasi GPS ±30 m · Data buatan</strong><br/>
      Satu lintasan di sekitar F7 setelah diam 90 detik. Posisi karyawan tidak digunakan.</p>
    <div style={{display:'flex',gap:6,flexWrap:'wrap',alignItems:'center'}}>
      <select aria-label="Pergeseran GPS simulasi" value={mode} onChange={e=>setMode(e.target.value)}>
        <option value="0">Berubah 0–30 m</option>
        <option value="3">30 m ke timur</option>
      </select>
      <label><input type="checkbox" checked={anchor} onChange={e=>setAnchor(e.target.checked)}/> Patokan awal simulasi</label>
    </div>
    <p>{anchor ? 'Galat patokan awal diasumsikan 2 m. Belum diukur di lapangan.' : 'Tanpa patokan awal. Pergeseran tetap bisa membuat pin hilang.'}</p>
    <svg viewBox="425 80 265 266" role="img" aria-label="Simulasi terpisah Gedung F"
      style={{display:'block',width:'100%',maxWidth:420,margin:'auto',background:'#edf4f4',borderRadius:10}}>
      <image href={plan.map} x="120" y="10" width="680" height="790" opacity=".7"/>
      <FReference points={plan.fMapGuides} labels/>
      {frames.map(([x,y],i)=><circle key={i} cx={x} cy={y} r=".75" fill="#18558c" opacity=".55"/>)}
      <path d={`M${frame[0]} ${frame[1]}L${frame[2]} ${frame[3]}`} stroke="#872ab8" strokeDasharray="2 2"/>
      <circle cx={frame[2]} cy={frame[3]} r="3" fill="#872ab8" stroke="white"/>
      <circle cx={frame[0]} cy={frame[1]} r="3" fill="#135fea" stroke="white"/>
      {pin && <circle cx={pin[0]} cy={pin[1]} r="5.2" stroke="#007750" strokeWidth="2" fill="none"/>}
    </svg>
    <p>Biru · orang simulasi &nbsp; Ungu · GPS &nbsp; Cincin hijau · pin radar</p>
    <strong>{total}/{frames.length} terlihat</strong> · Titik {index+1} · {pin ? 'Selisih '+pin[2]+' m' : 'Pin tersembunyi'}
    <input style={{width:'100%'}} type="range" aria-label="Titik uji Gedung F" min="0" max={last} value={index}
      onChange={e=>{play(false);seek(Number(e.target.value));}}/>
    <button type="button" onClick={()=>{if(index===last) seek(0);play(!playing);}}>{playing?'Jeda':'Putar'}</button>
    <button type="button" onClick={()=>{play(false);seek(0);}}>Awal</button>
    <button type="button" onClick={()=>{play(false);seek(196);}}>Ke titik 197</button>
  </div>;
}

export function FStudy({plan}) {
  const [open,setOpen] = useState(false);
  const [data,setData] = useState(null);
  useEffect(()=>{
    if (!open || data) return;
    let active=true;
    import('./fReplay.json').then(m=>{if(active)setData(m.default);})
      .catch(()=>{if(active)setData(false);});
    return ()=>{active=false;};
  },[open,data]);
  return <details className="radius-roster" style={{maxHeight:'none'}}
    onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>Gedung F · Denah perkiraan dan uji 317 titik</summary>
    {open && (data ? <Replay plan={plan} traces={data}/> :
      <p>{data===false?'Data simulasi tidak tersedia. Muat ulang halaman.':'Memuat simulasi…'}</p>)}
  </details>;
}
