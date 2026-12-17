import {readFileSync} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {validFence, centroid, classify, local, fromLocal, checkDistance} from '../src/waraGeometry.js';
const plan=JSON.parse(readFileSync(new URL('../../backend/app/assets/wara-demo.json',import.meta.url)));
const {fence,projection,checks}=plan;
test('simple fence, area centroid and edits',()=>{
  assert.ok(validFence(fence));
  const c=centroid(fence);
  assert.ok(Math.abs(c[0]-443.57805)<1e-4 && Math.abs(c[1]-401.64211)<1e-4);
  assert.notDeepEqual(centroid(fence.with(0,[161,80])),c);
  assert.ok(!validFence(fence.with(0,fence[1])));
  assert.ok(!validFence([[160,50],[300,120],[160,120],[300,50],...fence.slice(4)]));
  assert.ok(!validFence(fence.with(0,[100,10])));
  assert.ok(!validFence(fence.with(0,[NaN,120])));
});
test('work examples, privacy masks, external sidewalk, road, notch and gate',()=>{
  for(const [x,y,result] of [[501,366,'inside'],[560,687,'inside'],[406,538,'private'],
    [444,402,'private'],[406,694,'edge'],[280,685,'outside'],[270,705,'outside'],[742,460,'outside']])
    assert.equal(classify([x,y],2,fence,plan),result);
  assert.equal(classify([280,685],10,fence,plan),'edge');
  for(const xy of fence)assert.equal(classify(xy,0,fence,plan),'edge');
  assert.equal(classify([501,366],-1,fence,plan),'invalid');
});
test('north/east inverse and independent checks',()=>{
  for(const p of [...fence,...Object.values(checks)]) {
    const q=fromLocal(local(p,projection),projection);
    assert.ok(Math.hypot(p[0]-q[0],p[1]-q[1])<1e-6);
  }
  projection.referenceLatLon=[0,0];
  for(const xy of Object.values(checks)){
    const input=local(xy,projection).map((v,i)=>v/projection.metresPerDegreeLatLon[i]).join(', ');
    assert.ok(checkDistance(input,xy,projection)<.01);
  }
  assert.equal(checkDistance('115, -2',checks.U1,projection),null);
  assert.equal(checkDistance('',checks.U2,projection),null);
});

test('parking requires clearance beyond accuracy and survey error',async()=>{
  const {inParking}=await import('../src/waraGeometry.js');
  const live={...plan,margin:projection.fitRMSEm,parking:[[520,655],[727,655],[727,731],[694,729],[646,725],[592,719],[520,709]]};
  assert.equal(inParking([660,691],2,live),true);
  assert.equal(inParking([660,691],7,live),false);
  for(const xy of [[406,694],[444,402],[270,705],[501,366],[406,538],[520,690]])
    assert.equal(inParking(xy,1,live),false);
});
