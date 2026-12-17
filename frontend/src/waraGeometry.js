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

export function locateWara({latitude,longitude,accuracy},plan) {
  if (!plan || plan.scope !== 'compound-v2' || ![latitude,longitude,accuracy].every(Number.isFinite)
      || accuracy <= 0 || accuracy > plan.maxAccuracy) return {status:'weak'};
  const {projection} = plan;
  const [lat,lon] = projection.referenceLatLon;
  const [m,n] = projection.metresPerDegreeLatLon;
  const north = (latitude-lat)*m, east = (longitude-lon)*n;
  const xy = fromLocal([north,east],projection);
  if (plan.policy !== 'local-rss-v1' || !plan.anchors?.length) return {status:'weak'};
  const margin = Math.max(plan.margin,...plan.anchors.map(([x,y,error])=>{
    const [n,e] = local([x,y],projection);
    return Math.ceil(error)-Math.max(0,Math.hypot(north-n,east-e)-16)/10;
  }));
  const status = classify(xy,Math.hypot(accuracy,margin),plan.fence,plan);
  return status === 'inside' ? {status,position:{east,north,accuracy}} : {status};
}
