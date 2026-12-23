// Browser simulation of the local Capacitor UI. No device or real login.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const path=require('node:path')
;(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium',args:['--no-sandbox']})
 try {
  const p=await browser.newPage({viewport:{width:360,height:780}})
  p.setDefaultTimeout(4000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  await p.addInitScript(()=>{
    const state={login:false,active:false,version:'10.5.1',deviceGps:false,ready:false,server:'https://example.invalid',message:'',network:'',gps:''}
    window.calls=[]
    window.Capacitor={Plugins:{Radar:{
      status:async()=>state,
      schedule:async()=>({status:'Dalam shift',end:'16:50',available:true}),
      login:async input=>{
        window.hasOtp=Object.hasOwn(input,'otp')
        const reject=code=>{throw Object.assign(new Error(code),{code})}
        if(input.password!=='fixture') reject('HTTP_401')
        if(input.email==='secure@example.invalid'){
          if(!input.otp) reject('MFA_REQUIRED')
          if(input.otp!=='ABC-123') reject('HTTP_401')
        }
        state.login=true
      },
      settings:async options=>{calls.push(options);state.deviceGps=true},
      start:async options=>{calls.push(options);Object.assign(state,{active:true,ready:true,message:'Posisi dibagikan',last:Date.now()})},
      stop:async()=>{state.active=false;state.message='Berbagi dihentikan.'},
      logout:async()=>{state.login=false}
    }}}
  })
  await p.route('https://radar.test/**',route=>{
    const name=new URL(route.request().url()).pathname.slice(1)
    return ['index.html','app.css','app.js','logo.png'].includes(name)
      ? route.fulfill({path:path.resolve(__dirname,'../www',name)}) : route.abort()
  })
  await p.goto('https://radar.test/index.html')
  assert.equal(await p.isVisible('#otp'),false)
  await p.fill('#email','staff@example.invalid')
  await p.fill('#password','fixture')
  await p.click('#login button')
  await p.getByText(/Dalam shift/).waitFor()
  assert.equal(await p.textContent('#build'),'V10.5.1')
  assert.equal(await p.evaluate(()=>window.hasOtp),false)
  await p.click('#gpsSettings')
  assert.equal(await p.isChecked('#resume'),false)
  await p.check('#resume')
  await p.click('#start')
  await p.getByText('Pin tampil').waitFor()
  assert.deepEqual(await p.evaluate(()=>window.calls),[{gps:true},{consent:true,autoResume:true,stationary:false}])
  assert.ok(await p.evaluate(()=>document.body.scrollWidth<=innerWidth))
  await p.click('#stop')
  await p.waitForSelector('#start')
  assert.equal(await p.isChecked('#resume'),false)
  await p.click('#logout')
  await p.waitForSelector('#login')
  await p.fill('#email','secure@example.invalid')
  await p.fill('#password','invalid')
  await p.click('#submitLogin')
  await p.getByText('HTTP_401').waitFor()
  assert.equal(await p.isVisible('#otp'),false)
  await p.fill('#password','fixture')
  await p.click('#submitLogin')
  await p.waitForSelector('#otp')
  assert.equal(await p.inputValue('#password'),'fixture')
  await p.fill('#otp','123456')
  await p.click('#submitLogin')
  await p.getByText('HTTP_401').waitFor()
  assert.equal(await p.inputValue('#otp'),'')
  await p.fill('#email','staff@example.invalid')
  assert.equal(await p.isVisible('#otp'),false)
  await p.fill('#email','secure@example.invalid')
  await p.click('#submitLogin')
  await p.fill('#otp','ABC-123')
  await p.click('#submitLogin')
  await p.waitForSelector('#session')
  assert.equal(await p.inputValue('#password'),'')
  await p.click('#logout')
  await p.waitForSelector('#login')
  assert.equal(await p.isVisible('#otp'),false)
  assert.deepEqual(errors,[])
  console.log('PASS 360px Android UI simulation: login, shift, GPS settings, consent, share, stop, logout')
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
