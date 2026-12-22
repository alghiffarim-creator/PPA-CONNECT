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
  const live={...plan,scope:'compound-v2',margin:11,localMargin:3,policy:'wara-k6-musala',
    calibration:'K6',
    fits:[
      {"triangle":[[135.7512491,49.9881858],[-31.8486192,123.6397638],[9.41830095,77.95376002]],"matrixXY1_to_NE_m":[[-0.4292807317620548,0.19702400244661336],[0.266144608641525,-0.48554744098432095],[172.24152805741699,87.75002951215095]]},
      {"triangle":[[-31.8486192,123.6397638],[-154.9969818,-49.5154186],[9.41830095,77.95376002]],"matrixXY1_to_NE_m":[[-0.8089949044858101,0.3327370940750572],[0.005607030889491702,-0.39242908327730436],[431.6229380634258,-4.955103957991447]]},
      {"triangle":[[-154.9969818,-49.5154186],[20.9403081,1.6101897],[9.41830095,77.95376002]],"matrixXY1_to_NE_m":[[-0.3301029285189926,0.23070527544429814],[-0.19233524121165457,-0.350255877168326],[226.96436113552346,38.649065354262575]]},
      {"triangle":[[20.9403081,1.6101897],[135.7512491,49.9881858],[9.41830095,77.95376002]],"matrixXY1_to_NE_m":[[-0.3213982684923254,0.17561576782354657],[-0.18510709910292455,-0.3960008905936483],[220.7262057570726,78.12871271645595]]},
      {"triangle":[[-154.9969818,-49.5154186],[51.0943519,-124.112531],[20.9403081,1.6101897]],"matrixXY1_to_NE_m":[[-0.33104479699252026,0.1642459163137801],[-0.191486411029348,-0.29036141046486624],[227.03019259692098,43.29421152707596]]},
      {"triangle":[[51.0943519,-124.112531],[135.7512491,49.9881858],[20.9403081,1.6101897]],"matrixXY1_to_NE_m":[[-0.322575531934486,0.11522131524413812],[-0.1839034986710064,-0.3342553316925528],[220.75521858498945,79.61709144042632]]}
    ],
    minScale:0.225,triangles:[[0, 1, 5], [1, 3, 5], [3, 4, 5], [4, 0, 5], [3, 2, 4], [2, 0, 4]],
    controls:[[178, 150, 135.7512491, 49.9881858], [574, 159, -31.8486192, 123.6397638], [149.16, 660.92, 51.0943519, -124.112531], [730.2, 732.68, -154.9969818, -49.5154186], [406.5, 373.5, 20.9403081, 1.6101897], [523.5, 232.6, 9.41830095, 77.95376002]],
    privateAreas:[[[296,146],[360,146],[360,215],[296,215]]],
    anchors:[[178,150,12.09],[574,159,11.22],[149.16,660.92,8.48],[730.2,732.68,7.61],[345,425,15.81],[393.12,681.44,2.87]],
    projection:{...projection,referenceLatLon:[0,0]}};
  const [m,n]=live.projection.metresPerDegreeLatLon;
  const k6={latitude:9.41830095/m,longitude:77.95376002/n,accuracy:16};
  assert.equal(locateWara(k6,live).status,'inside');
  assert.equal(locateWara(k6,{...live,privateAreas:[]}).status,'weak');
  assert.equal(locateWara(k6,{...live,policy:'wara-v12-area'}).status,'weak');
  for (const [x,y,accuracy,status] of [[660,691,5,'inside'],[660,691,12,'edge'],[660,345,28,'inside'],[622,200,5,'inside'],[600,175,5,'inside'],[660,345,40,'edge'],[357,643,16,'inside'],[357,643,20,'edge'],[294,616,8,'inside'],[660,370,20,'inside'],
    [420,645,10,'inside'],[660,345,80,'edge'],[660,345,0,'weak'],[406,694,3,'edge'],
    [328,185,3,'private'],[328,218,3,'private'],[328,247,5,'inside'],[223,528,16,'inside'],[444,402,3,'inside'],[406,538,3,'inside'],[200,780,3,'outside']]){
    const [latitude,longitude]=local([x,y],projection).map((a,i)=>a/projection.metresPerDegreeLatLon[i]);
    const result=locateWara({latitude,longitude,accuracy},live);
    assert.equal(result.status,status,JSON.stringify([x,y,accuracy]));
    assert.equal(!!result.position,status==='inside');
  }

  const {indoorFilter}=await import('../src/waraGeometry.js');
  const config={...live,seamBounds:'directional-v9'};
  const at=(north,east,accuracy)=>({latitude:north/m,longitude:east/n,accuracy});
  const f=at(-16.088,90.044,25), hall=at(51.7198,-71.175,20);
  for(const fix of [f,hall]) {
    assert.equal(locateWara(fix,live).status,'edge');
    assert.equal(locateWara(fix,config).status,'inside');
    assert.equal(locateWara({...fix,accuracy:40},config).status,'edge');
  }
  const filter=indoorFilter(config), out=at(220,210,4);
  assert.equal(filter(f,0).status,'inside');
  const smoothed=filter(at(-14,90,12),12000).position;
  assert.ok(smoothed.north < -14 && smoothed.accuracy>12);
  assert.ok(Math.abs(smoothed.north-(-14*.8-16.088*.2))<1e-6);
  assert.equal(filter(out,24000).status,'outside');
  assert.equal(filter(out,24000).status,'duplicate');
  assert.equal(filter(null,30000).status,'weak');
  assert.equal(filter(hall,36000).status,'inside');
  const fixAt=(xy,accuracy)=>at(...local(xy,projection),accuracy);
  assert.equal(filter(fixAt([328,185],10),40000).status,'private');
  assert.equal(filter(fixAt([660,691],12),44000).status,'inside');
  assert.equal(filter(fixAt([660,691],13),48000).status,'edge');
  assert.equal(filter(fixAt([406,694],10),52000).position,undefined);
  assert.deepEqual(filter(f,56000),locateWara(f,config));
});
