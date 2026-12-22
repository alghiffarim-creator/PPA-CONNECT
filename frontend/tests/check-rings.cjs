const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const fs=require('fs')
const path=require('node:path')
;(async()=>{
 const {build}=await import('vite')
 const dist=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'radar-rings-'))
 await build({configFile:false,build:{outDir:dist,rollupOptions:{input:path.join(__dirname,'radar-rings.jsx')}}})
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox']})
 try{
 const page=await browser.newPage({viewport:{width:390,height:844}})
 page.on('pageerror',console.error)
 const dir=path.join(dist,'assets')+path.sep
 for(const name of fs.readdirSync(dir)) {
   if(name.endsWith('.css')) await page.addStyleTag({path:dir+name})
   else if(name.endsWith('.js')) await page.addScriptTag({path:dir+name,type:'module'})
 }
 await page.waitForSelector('.wara-presence',{timeout:6000})
 const shadows=async selector=>page.locator(selector+' .radar-portrait').evaluateAll(nodes=>nodes.map(n=>getComputedStyle(n).boxShadow))
 const expected=['0, 136, 103','245, 197, 24','244, 123, 21','220, 53, 69','23, 27, 35']
 for(const [selector,count] of [['.wara-presence',5],['.map-person',2]]){
   const result=await shadows(selector)
   assert.equal(result.length,count)
   result.forEach((shadow,i)=>assert.ok(shadow.includes(expected[i]),shadow))
 }
 assert.doesNotMatch(await page.locator('body').innerText(),/[🟢🟡🔴🟠⚫]/u)
 console.log('PASS: 5 team portrait rings and 2 map pin colors, no status emoji')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
