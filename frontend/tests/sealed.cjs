const {chromium}=require('playwright'), assert=require('node:assert/strict')
;(async()=>{
 const b=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox']});
 try{
 let pp=[]
 for(let id=1;id<=4;id++){
 const p=await b.newPage({serviceWorkers:'block'});pp[id]=p
 p.on('pageerror',err=>console.error(err.name))
 const token=await fetch('http://127.0.0.1:3812/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({otp:id===1?require('./fixture-otp.cjs')():'',email:id===1?'admin@ppa.local':'user'+id+'@ppa.local',password:id===1?'TestOnlyAdmin123!':'TestOnlyStaff123!'})}).then(r=>r.json())
 await p.route('**/test-token-*',r=>r.fulfill({json:token}))
 await p.goto('http://127.0.0.1:3812/test/tests/probe.html')
 await p.evaluate(async id=>{
 window.me=id
 const password=id===1?'TestOnlyAdmin123!':'TestOnlyStaff123!'
 const t=(await (await fetch('/test-token-'+id)).json()).access_token
 window.api=async(path,opts={})=>{
 if(opts.body && /SENSITIVE|secret-file/.test(opts.body))throw Error('leak')
 const r=await fetch(path,{...opts,headers:{Authorization:'Bearer '+t,'Content-Type':'application/json'}})
 const d=await r.json()
 if(!r.ok)throw Error(path+' '+r.status+' '+d.detail)
 return d
 }
 window.start=async(room='g1',members=[1,2,3])=>window.channel=await window.openChannel({auth:api,id,room,members,password,otp:'',passphrase:'local only test passphrase'})
 window.verify=async()=>{for(const d of channel.roster())if(!d.trusted)await channel.verify(d.id)}
 },id)
 if(id<=3){await p.evaluate(async()=>{await start()});console.log('enrolled',id)}
 }
 for(let i=1;i<=3;i++)await pp[i].evaluate(async()=>{channel.close();await start()})
 await assert.rejects(pp[1].evaluate(()=>channel.send('SENSITIVE')))
 for(let i=1;i<=3;i++)await pp[i].evaluate(()=>verify())
 await pp[1].evaluate(()=>channel.send('SENSITIVE',new File(['SENSITIVE'],'secret-file.txt')))
 await pp[1].evaluate(()=>channel.send('SENSITIVE2'))
 for(let i of [1,2,3]){
 const res=await pp[i].evaluate(async()=>{const rows=await channel.read();window.received=rows;return [rows.map(r=>r.failed||r.body),rows[0]?.file && new TextDecoder().decode(await channel.download(rows[0]))]})
 assert.deepEqual(res,[['SENSITIVE','SENSITIVE2'],'SENSITIVE']);console.log('group verified',i)
 }
 await assert.rejects(pp[4].evaluate(()=>api('/api/sealed/history?room=g1')))
 await assert.rejects(pp[4].evaluate(()=>api('/api/sealed/file/1')))
 for(let i of [1,2])await pp[i].evaluate(async()=>{channel.close();await start('d1_2',[1,2]);await verify()})
 await pp[2].evaluate(()=>channel.send('SENSITIVE3'))
 assert.equal(await pp[1].evaluate(async()=>(await channel.read())[0].body),'SENSITIVE3')
 await assert.rejects(pp[3].evaluate(()=>api('/api/sealed/history?room=d1_2')))
 const rows=await pp[1].evaluate(async()=>(await api('/api/sealed/history?room=g1')).events)
 assert.notEqual(rows[0].encrypted.session_id,rows[1].encrypted.session_id)
 const stolen=await pp[2].evaluate(async()=>(await api('/api/sealed/history?room=g1')).events[0])
 const foreign=await pp[4].evaluate(async row=>{
   await C.initAsync()
   const outsider=await C.OlmMachine.initialize(new C.UserId('@4:ppa.local'),new C.DeviceId('OTHER'))
   const event={type:'m.room.encrypted',sender:'@1:ppa.local'}
   await outsider.receiveSyncChanges(JSON.stringify([{...event,content:row.packet}]),new C.DeviceLists(),new Map())
   try {
     await outsider.decryptRoomEvent(JSON.stringify({...event,content:row.encrypted,event_id:'$'+row.nonce,origin_server_ts:0}),
       new C.RoomId('!g1:ppa.local'),new C.DecryptionSettings(C.TrustRequirement.Untrusted))
     return false
   } catch(e){return e instanceof C.MegolmDecryptionError} finally {outsider.close()}
 },stolen)
 assert.equal(foreign,true)
 const protectedFile=await pp[2].evaluate(async()=>{
   const a=received[0], {blob}=await api('/api/sealed/file/'+a.id)
   const altered=(blob[0]==='A'?'B':'A')+blob.slice(1)
   const wrong={...a.file,key:btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(32))))}
   const attempts=await Promise.allSettled([openFile(altered,a.file,a.nonce),openFile(blob,wrong,a.nonce),openFile(blob,a.file,'wrong')])
   return attempts.every(x=>x.status==='rejected' && x.reason.name==='OperationError')
 })
 assert.ok(protectedFile)
 const restored=await pp[3].evaluate(async()=>{channel.close();await start();return (await channel.read()).map(r=>r.body)})
 assert.deepEqual(restored,['SENSITIVE','SENSITIVE2'])
 await pp[1].evaluate(()=>api('/api/groups/1/members',{method:'PUT',body:JSON.stringify({name:'Test',member_ids:[2]})}))
 await assert.rejects(pp[3].evaluate(()=>api('/api/sealed/history?room=g1')))
 await assert.rejects(pp[3].evaluate(()=>channel.send('SENSITIVE')))
 const replacement = await b.newPage({serviceWorkers:'block'})
 await replacement.goto('http://127.0.0.1:3812/test/tests/probe.html')
 const session=await pp[2].evaluate(async()=>(await (await fetch('/test-token-2')).json()).access_token)
 await replacement.evaluate(token=>{
   const password='TestOnlyStaff123!'
   async function auth(path,opts={}) {
     const r=await fetch(path,{...opts,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'}})
     if(!r.ok) throw Error('HTTP '+r.status)
     return r.json()
   }
   window.enroll=(replace,credential=password)=>openChannel({auth,id:2,room:'d1_2',members:[1,2],
     password:credential,otp:'',passphrase:'replacement test passphrase',replace})
 },session)
 await assert.rejects(replacement.evaluate(()=>enroll(false)),/Perangkat lain terdaftar/)
 await assert.rejects(replacement.evaluate(()=>enroll(true,'invalid-password')),/HTTP 40[013]/)
 await replacement.evaluate(async()=>{window.channel=await enroll(true);await channel.verify(1)})
 assert.ok(await replacement.evaluate(async()=>(await channel.read()).every(row=>!row.body)))
 await assert.rejects(pp[2].evaluate(()=>channel.send('SENSITIVE')),/Perangkat tidak lagi terdaftar/)
 await assert.rejects(pp[1].evaluate(()=>channel.send('SENSITIVE')),/Daftar perangkat berubah/)
 await pp[1].evaluate(async()=>{channel.close();await start('d1_2',[1,2])})
 await assert.rejects(pp[1].evaluate(()=>channel.send('SENSITIVE')),/Verifikasi semua perangkat/)
 await pp[1].evaluate(async()=>{await verify();await channel.send('SENSITIVE4')})
 assert.ok(await replacement.evaluate(async()=>(await channel.read()).some(row=>row.body==='SENSITIVE4')))
 console.log('PASS device replacement, old device rejection and renewed trust')
 console.log('PASS rotation, ciphertext isolation, altered file, reopen, removal')
 console.log('PASS DM, group, attachment, isolation')
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
