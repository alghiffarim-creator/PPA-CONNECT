// PDF coordinates grow down and right. Wara's local plane uses [north, east].
const EPS = 1e-7;
const cross = ([x,y], [a,b], [u,v]) => (a-x)*(v-y) - (b-y)*(u-x);
const distance = (p,q) => Math.hypot(p[0]-q[0],p[1]-q[1]);

function toSegment(p,a,b) {
  const dx=b[0]-a[0], dy=b[1]-a[1];
  const t=((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy || 1);
  const u=Math.max(0,Math.min(1,t));
  return distance(p,[a[0]+u*dx,a[1]+u*dy]);
}

function intersects(a,b,c,d) {
  if (Math.min(toSegment(a,c,d),toSegment(b,c,d),toSegment(c,a,b),toSegment(d,a,b)) < EPS)
    return true;
  return cross(a,b,c)*cross(a,b,d)<0 && cross(c,d,a)*cross(c,d,b)<0;
}

export function centroid(ring) {
  let x=0,y=0,sum=0;
  ring.forEach(([a,b],i) => {
    const [c,d]=ring[(i+1)%ring.length], q=a*d-c*b;
    x+=(a+c)*q;
    y+=(b+d)*q;
    sum+=q;
  });
  return Math.abs(sum)<EPS ? null : [x/(3*sum),y/(3*sum)];
}

export function validFence(ring) {
  const n=ring.length;
  if(n!==20 || !ring.every(([x,y])=>x>=120&&x<=800&&y>=10&&y<=800)) return false;
  for(let i=0;i<n;i++) {
    const a=ring[i], b=ring[(i+1)%n], c=ring[(i+2)%n];
    if(distance(a,b)<1 || toSegment(c,a,b)<EPS || toSegment(a,b,c)<EPS) return false;
    for(let j=i+2;j<n;j++) {
      if(i===0 && j===n-1) continue;
      if(intersects(a,b,ring[j],ring[(j+1)%n])) return false;
    }
  }
  return centroid(ring)!==null;
}

export function local([x,y],projection) {
  const [a,b,c]=projection.matrixXY1_to_NE_m;
  return [0,1].map(i=>x*a[i]+y*b[i]+c[i]);
}

export function fromLocal([n,e],projection) {
  const [[a,b],[c,d],[n0,e0]]=projection.matrixXY1_to_NE_m;
  const det=a*d-b*c;
  if(!Number.isFinite(det)||Math.abs(det)<EPS) throw Error('Matriks tidak valid');
  return [((n-n0)*d-(e-e0)*c)/det, ((e-e0)*a-(n-n0)*b)/det];
}

export function checkDistance(value,xy,projection) {
  const pair=value.trim().match(/^\(?\s*([+-]?\d+(?:\.\d+)?)\s*,\s*([+-]?\d+(?:\.\d+)?)\s*\)?$/);
  if(!pair || Math.abs(+pair[1])>90 || Math.abs(+pair[2])>180) return null;
  const measured=projection.referenceLatLon.map((v,i)=>(+pair[i+1]-v)*projection.metresPerDegreeLatLon[i]);
  return distance(local(xy,projection),measured);
}

function relation(point,ring,r) {
  const [x,y]=point;
  let inside=false;
  for(let i=0;i<ring.length;i++) {
    const a=ring[i],b=ring[(i+1)%ring.length];
    if(toSegment(point,a,b)<=r+EPS) return 'edge';
    if((a[1]>y)!==(b[1]>y) && x<a[0]+(y-a[1])*(b[0]-a[0])/(b[1]-a[1])) inside=!inside;
  }
  return inside?'inside':'outside';
}

export function classify(xy,r,ring,plan) {
  if(!Number.isFinite(r)||r<0||!xy.every(Number.isFinite)||!validFence(ring)) return 'invalid';
  const project=p=>local(p,plan.projection);
  const p=project(xy), status=relation(p,ring.map(project),r);
  if(status!=='inside') return status;
  return plan.privateAreas.some(zone=>relation(p,zone.map(project),r)!=='outside')?'private':'inside';
}

// Invert K1–K5 in the same north/east order as the server.
export function projectFix(north,east,plan) {
  for (const ids of plan.triangles) {
    const [a,b,c]=ids.map(i=>plan.controls[i]);
    const u=b[2]-a[2],v=b[3]-a[3],w=c[2]-a[2],z=c[3]-a[3];
    const dn=north-a[2],de=east-a[3],det=u*z-v*w;
    const s=(dn*z-de*w)/det,t=(de*u-dn*v)/det;
    if (Math.min(s,t,1-s-t)>=-1e-9)
      return {xy:[0,1].map(i=>a[i]+s*(b[i]-a[i])+t*(c[i]-a[i])),model:'local'};
  }
  return {xy:fromLocal([north,east],plan.projection),model:'global'};
}

// Same convex-hull directional bound as the server. Keep the full global
// fence check and the conservative prayer-area checks in both projections.
function seamInside(xy, ne, radius, plan) {
  const fits=plan.fits.filter(f=>relation(ne,f.triangle,radius)!=='outside');
  if(!fits.length || relation(xy,plan.fence,0)!=='inside') return false;
  return plan.fence.every(([a,b],index)=>{
    const [c,d]=plan.fence[(index+1)%plan.fence.length];
    const u=c-a,v=d-b,[x,y]=xy;
    const t=Math.max(0,Math.min(1,((x-a)*u+(y-b)*v)/(u*u+v*v||1)));
    const dx=a+t*u-x,dy=b+t*v-y;
    return fits.every(f=>{
      const [[i,j],[k,l]]=f.matrixXY1_to_NE_m;
      const det=i*l-j*k;
      return det>0 && radius*Math.hypot(l*dx-j*dy,i*dy-k*dx)/det+1e-6 < dx*dx+dy*dy;
    });
  });
}

export function locateWara({latitude,longitude,accuracy},plan, includeMusala=false) {
  if (!plan || plan.scope !== 'compound-v2' || ![latitude,longitude,accuracy].every(Number.isFinite)
      || accuracy <= 0) return {status:'weak'};
  const {projection} = plan;
  const [lat,lon] = projection.referenceLatLon;
  const [m,n] = projection.metresPerDegreeLatLon;
  const north = (latitude-lat)*m, east = (longitude-lon)*n;
  if (plan.policy !== 'wara-k6-musala' || plan.calibration !== 'K6'
      || plan.privateAreas?.length !== 1 || plan.fits?.length !== 6
      || plan.triangles?.length !== 6 || plan.controls?.length !== 6
      || plan.localMargin !== 3 || !plan.anchors?.length
      || !(plan.minScale>0) || !validFence(plan.fence)) return {status:'weak'};
  const zones=includeMusala ? [] : plan.privateAreas;
  const {xy,model}=projectFix(north,east,plan);
  const margin = model === "local" ? plan.localMargin : Math.max(plan.margin,...plan.anchors.map(([x,y,error])=>{
    const [n,e] = local([x,y],projection);
    return Math.ceil(error)-Math.max(0,Math.hypot(north-n,east-e)-16)/10;
  }));
  const radius=Math.hypot(accuracy,margin);
  const project=p=>local(p,projection);
  const fence=relation([north,east],plan.fence.map(project),radius);
  if (fence!=='inside') return {status:fence};
  // Use the triangle's exact transform only when it covers the full disk.
  const fit=plan.fits.find(f=>relation([north,east],f.triangle,radius)==='inside');
  if (model==='local' && fit) {
    const test=ring=>relation([north,east],ring.map(p=>local(p,fit)),radius);
    if(test(plan.fence)!=='inside') return {status:'edge'};
    if(zones.some(r=>test(r)!=='outside')) return {status:'private'};
  } else if (model==='local') {
    const disk=radius/plan.minScale;
    if (relation(xy,plan.fence,disk)!=='inside' &&
        !(plan.seamBounds==='directional-v9' && seamInside(xy,[north,east],radius,plan)))
      return {status:'edge'};
    if (zones.some(r=>relation(xy,r,disk)!=='outside')) return {status:'private'};
  }
  if (zones.some(r=>relation([north,east],r.map(project),radius)!=='outside')) {
    return {status:'private'};
  }
  return {status:'inside',position:{east,north,accuracy}};
}

// Per voluntary session only. Never turn a rejected reading into a coordinate.
export function indoorFilter(plan, includeMusala = false) {
  let previous=null, lastFix=-Infinity;
  return (coords, stamp) => {
    if (coords && stamp<=lastFix) return {status:'duplicate'};
    if (coords) lastFix=stamp;
    const raw=coords ? locateWara(coords,plan,includeMusala) : {status:'weak'};
    if (raw.status!=='inside') {
      previous=null;
      return raw;
    }
    const before=previous;
    previous={...raw.position,stamp};
    if (!before || stamp-before.stamp>12500 || coords.accuracy<=5) return raw;
    const {north,east,accuracy}=raw.position;
    const dn=before.north-north,de=before.east-east;
    const jump=Math.hypot(dn,de);
    if (jump<0.2 || jump>=12) return raw;
    const weight=0.2;
    const [lat,lon]=plan.projection.referenceLatLon;
    const [m,n]=plan.projection.metresPerDegreeLatLon;
    // Expand uncertainty to cover the shift. Never claim improved GPS precision.
    const smooth=locateWara({latitude:lat+(north+weight*dn)/m,
      longitude:lon+(east+weight*de)/n,accuracy:accuracy+weight*jump},plan,includeMusala);
    return smooth.status==='inside'?smooth:raw;
  };
}
