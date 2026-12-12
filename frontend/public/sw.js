// Network-only service worker: no chat, documents, auth, or other private content is cached.
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()));
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));
self.addEventListener('fetch',event=>{
  const r=event.request;
  if(r.method!=='GET'||r.mode!=='navigate'||new URL(r.url).origin!==self.location.origin)return;
  event.respondWith(fetch(r).catch(()=>new Response('<!doctype html><html lang="id"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>PPA CONNECT - Offline</title><style>body{background:#101d2e;color:#eef5ff;font:16px system-ui;padding:32px;line-height:1.6}a{color:#82bdff}</style><h1>PPA CONNECT</h1><p>Server tidak dapat dijangkau. Periksa koneksi internet atau status server.</p><p><a href="/">Coba lagi</a></p></html>',{status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}})));
});

// V2.5: OS Web Push. Never cache sensitive content, never embed message text.
self.addEventListener('push',event=>event.waitUntil((async()=>{
 let data={};try{data=event.data?.json()||{}}catch{}
 const kind=['chat','group','call','test','task'].includes(data.kind)?data.kind:'chat';
 const bodies={chat:'Anda memiliki pesan baru.',group:'Ada pesan baru di grup Anda.',call:'Ada panggilan masuk. Buka PPA CONNECT untuk menjawab.',task:'Ada tugas baru untuk Anda.',test:'Notifikasi perangkat berhasil diterima.'};
 const wins=await self.clients.matchAll({type:'window',includeUncontrolled:true});
 const foreground=wins.some(c=>c.visibilityState==='visible'&&c.focused);
 const page=kind==='call'?'calls':kind==='group'?'groups':kind==='task'?'tasks':'chat';
 // Test always asks OS to play the normal notification sound. While the app
 // is foregrounded, chat/call audio is handled by the page to avoid double tones.
 const silent=foreground&&(kind==='chat'||kind==='call');
 await self.registration.showNotification('PPA CONNECT',{body:bodies[kind],icon:'/icon-192.png',badge:'/icon-192.png',tag:'ppa-'+kind,silent,renotify:!silent,data:{page}});
})()));
self.addEventListener('notificationclick',event=>{event.notification.close();event.waitUntil((async()=>{
 const p=event.notification.data?.page;const page=['chat','calls','groups','tasks'].includes(p)?p:'chat';
 const wins=await self.clients.matchAll({type:'window',includeUncontrolled:true});
 for(const c of wins){if(new URL(c.url).origin===self.location.origin){await c.focus();c.postMessage({type:'PPA_OPEN',page});return}}
 await self.clients.openWindow('/?open='+encodeURIComponent(page));
})())});
