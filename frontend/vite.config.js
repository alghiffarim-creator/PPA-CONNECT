import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
const cert=new URL('../.ppa-certs/ppa-cert.pem',import.meta.url),key=new URL('../.ppa-certs/ppa-key.pem',import.meta.url);
const https=fs.existsSync(cert)&&fs.existsSync(key)?{cert:fs.readFileSync(cert),key:fs.readFileSync(key)}:undefined;
const headers={'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Permissions-Policy':'camera=(self), microphone=(self), geolocation=(self)'};
const csp="default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob: data:; connect-src 'self' wss: ws:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'";
function setup(p){for(const ev of ['proxyReq','proxyReqWs'])p.on(ev,(out,req)=>{for(const h of ['forwarded','x-forwarded-for','x-forwarded-host','x-forwarded-proto','x-forwarded-port'])out.removeHeader(h);if(req.socket.remoteAddress)out.setHeader('X-Forwarded-For',req.socket.remoteAddress);out.setHeader('X-Forwarded-Proto',https?'https':'http')})}
const proxy={'/api':{target:'http://127.0.0.1:8000',changeOrigin:false,configure:setup},'/ws':{target:'ws://127.0.0.1:8000',ws:true,changeOrigin:false,configure:setup}};
export default defineConfig(({command})=>{if(command==='serve'&&!https)throw new Error('V3.0 memerlukan sertifikat HTTPS. Pertahankan .ppa-certs dari versi sebelumnya atau jalankan setup-https.ps1.');return {plugins:[react()],server:{host:'0.0.0.0',https,proxy,headers,fs:{strict:true,allow:[fileURLToPath(new URL('.',import.meta.url))],deny:['.env','.env.*','*.{crt,pem,cer,key,db,sqlite,sqlite3}','**/*.db-*','**/*.ppabackup','**/.session-key','**/.push-vapid.pem','**/.git/**','**/.ppa-certs/**','**/backend/**','**/uploads/**']}},preview:{host:'0.0.0.0',https,proxy,headers:{...headers,'Content-Security-Policy':csp}}};});
