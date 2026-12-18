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

test('full compound, uncertainty, privacy and no outgoing coordinates on rejection',async()=>{
  const {locateWara}=await import('../src/waraGeometry.js');
  const live={...plan,scope:'compound-v2',maxAccuracy:30,margin:11,localMargin:3,policy:'wara-v8.1',
    minScale:0.326,triangles:[[0,1,4],[1,3,4],[3,2,4],[2,0,4]],
    controls:[[178,150,135.7512491,49.9881858],[574,159,-31.8486192,123.6397638],
      [149.16,660.92,51.0943519,-124.112531],[730.2,732.68,-154.9969818,-49.5154186],
      [406.5,373.5,20.9403081,1.6101897]],
    privateAreas:[...plan.privateAreas,[[646,230],[711,222],[718,296],[652,303]]],
    anchors:[[178,150,12.09],[574,159,11.22],[149.16,660.92,8.48],[730.2,732.68,7.61],[345,425,15.81],[393.12,681.44,2.87]],
    projection:{...projection,referenceLatLon:[0,0]}};
  for (const [x,y,accuracy,status] of [[660,691,5,'inside'],[660,691,12,'edge'],[660,345,28,'private'],[622,200,5,'inside'],[600,175,5,'private'],[660,345,40,'weak'],[660,370,20,'inside'],
    [420,645,10,'inside'],[660,345,80,'weak'],[660,345,0,'weak'],[406,694,3,'edge'],
    [444,402,3,'private'],[406,538,3,'private'],[200,780,3,'outside']]){
    const [latitude,longitude]=local([x,y],projection).map((a,i)=>a/projection.metresPerDegreeLatLon[i]);
    const result=locateWara({latitude,longitude,accuracy},live);
    assert.equal(result.status,status,JSON.stringify([x,y,accuracy]));
    assert.equal(!!result.position,status==='inside');
  }
});
