// One instance owns every capture, timer and signaling cursor for one call.
export const post = body => ({method:'POST', body:JSON.stringify(body)});
export const duration = seconds => [Math.floor(seconds/60),seconds%60].map(v=>String(v).padStart(2,'0')).join(':');

export class CallSession {
  constructor(auth, update, finish, incoming) {
    Object.assign(this,{auth,update,finish,incoming,caller:!incoming,queue:[],pending:[],
      cursor:0,attempts:0,tracks:new Set(),remote:new MediaStream(),restartAt:0});
  }
  emit(data) { if (!this.closed) this.update(data); }
  send(type,value) { this.queue.push({nonce:crypto.randomUUID(),type,value}); }
  async capture(constraints, display=false) {
    let stream;
    try {
      stream=await navigator.mediaDevices[display?'getDisplayMedia':'getUserMedia'](constraints);
    } catch(e) {
      throw Error((['NotAllowedError','SecurityError'].includes(e.name)?'Izin perangkat ditolak':'Media perangkat tidak tersedia')+' · '+e.message);
    }
    if(this.closed) { stream.getTracks().forEach(t=>t.stop()); throw Error('Panggilan berakhir'); }
    stream.getTracks().forEach(t=>this.tracks.add(t));
    return stream;
  }
  async start(kind,peer) {
    if(!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection)
      throw Error('Panggilan memerlukan HTTPS dan browser dengan dukungan WebRTC.');
    this.local=await this.capture({audio:true,video:kind==='video'});
    this.cam=this.local.getVideoTracks()[0];
    const config=await this.auth('/api/calls/ice-config');
    if(this.closed)return;
    const pc=this.pc=new RTCPeerConnection({iceServers:config.iceServers});
    this.relay=config.turn_configured;
    pc.addTrack(this.local.getAudioTracks()[0],this.local);
    if(this.caller){
      this.video=pc.addTransceiver(this.cam||'video',{direction:'sendrecv',streams:[this.local]}).sender;
    }
    pc.ontrack=({track})=>{
      this.remote.addTrack(track);
      this.emit({remote:new MediaStream(this.remote.getTracks())});
    };
    pc.onicecandidate=({candidate})=>{if(candidate)this.send('ice',candidate.toJSON());};
    pc.onconnectionstatechange=()=>{
      if(pc.connectionState==='connected'){
        this.connectedAt ||= Date.now();
        this.restartAt=0; this.attempts=0;
        this.emit({phase:'Terhubung',connectedAt:this.connectedAt});
      }else if(['failed','disconnected'].includes(pc.connectionState)){
        this.restartAt ||= Date.now()+2500;
        this.emit({phase:'Menyambungkan ulang'});
      }
    };
    let row;
    if(this.incoming){
      const path='/api/calls/'+this.incoming.id;
      const offer=await this.auth(path);
      if(offer.state!=='ringing')throw Error('Panggilan sudah berakhir');
      await pc.setRemoteDescription({type:'offer',sdp:offer.offer});
      // Answer on the transceiver associated with the caller's video m-line.
      // A separately created transceiver may remain unnegotiated.
      const video=pc.getTransceivers().find(t=>t.receiver.track.kind==='video');
      if(video){
        video.direction='sendrecv';
        this.video=video.sender;
        await this.video.replaceTrack(this.cam||null);
      }
      await pc.setLocalDescription(await pc.createAnswer());
      row=await this.auth(path+'/accept',post({heartbeat:true,sdp:pc.localDescription.sdp}));
    }else{
      await pc.setLocalDescription(await pc.createOffer());
      row=await this.auth('/api/calls',post({heartbeat:true,recipient_id:Number(peer),kind,sdp:pc.localDescription.sdp}));
    }
    this.id=row.id;
    if(this.closed){await this.notifyEnd();return;}
    this.emit({local:this.local,phase:this.caller?'Berdering':'Menghubungkan media',ready:true});
    this.send('camera',Boolean(this.cam));
    this.sync();
  }
  async description(type,sdp) {
    await this.pc.setRemoteDescription({type,sdp});
    const pending=this.pending.splice(0);
    for(const candidate of pending)await this.candidate(candidate);
  }
  async candidate(candidate) {
    const sdp=this.pc.remoteDescription?.sdp;
    if(!sdp || (candidate.usernameFragment && !sdp.includes('a=ice-ufrag:'+candidate.usernameFragment))){
      if(this.pending.length<128)this.pending.push(candidate);
      return;
    }
    await this.pc.addIceCandidate(candidate);
  }
  async restart(){
    if(this.pc.signalingState!=='stable')return;
    if(this.caller){
      if(this.attempts>=1 && this.relay)
        this.pc.setConfiguration({...this.pc.getConfiguration(),iceTransportPolicy:'relay'});
      const offer=await this.pc.createOffer({iceRestart:true});
      await this.pc.setLocalDescription(offer);
      this.send('offer',offer.sdp);
    }else this.send('restart',true);
    this.attempts++;
  }
  async receive({type,value}){
    if(type==='ice')await this.candidate(value);
    if(type==='offer'){
      await this.description('offer',value);
      const answer=await this.pc.createAnswer();
      await this.pc.setLocalDescription(answer);
      this.send('answer',answer.sdp);
    }
    if(type==='answer')await this.description('answer',value);
    if(type==='restart' && this.caller)this.restartAt ||= Date.now();
    if(type==='camera')this.emit({remoteCamera:value, ...(value?{kind:'video'}:{})});
  }
  async sync(){
    const events=this.queue.slice(0,32);
    let delay=800;
    try{
      const result=await this.auth('/api/calls/'+this.id+'/sync',post({
        events,cursor:this.cursor,need_answer:this.caller&&!this.pc.remoteDescription
      }));
      if(this.closed)return;
      if(result.state==='ended'){this.finish();return;}
      this.queue.splice(0,events.length);
      this.emit({signalError:''});
      if(result.answer&&!this.pc.remoteDescription){
        await this.description('answer',result.answer);
        this.emit({phase:'Menghubungkan media'});
      }
      for(const {id,event} of result.events){
        await this.receive(event);
        this.cursor=id;
      }
      if(result.state==='accepted' && !this.connectedAt)this.restartAt ||= Date.now()+14000;
      if(this.restartAt && Date.now()>=this.restartAt){
        if(this.attempts>=3 || this.recoveryStarted && Date.now()-this.recoveryStarted>75000){
          this.finish('Media gagal terhubung setelah percobaan ICE ulang.',true);return;
        }
        this.recoveryStarted ||= Date.now();
        await this.restart();
        this.restartAt=Date.now()+15000;
      }
      if(this.pc.connectionState==='connected'){
        this.recoveryStarted=0;
        delay=this.queue.length?200:1500;
      }
    }catch(e){
      if(this.closed)return;
      if(e.status===404){this.finish();return;}
      this.emit({signalError:navigator.onLine===false?'Perangkat sedang offline.':
        e.name==='OperationError'?'Negosiasi media gagal · '+e.message:'Gangguan signaling · '+e.message});
      delay=2000;
    }
    if(!this.closed)this.timer=setTimeout(()=>this.sync(),delay);
  }
  async replaceCamera(flip=false){
    if(this.display)return;
    if(!this.video)throw Error('Perangkat lawan bicara memerlukan panggilan video baru.');
    if(this.cam&&!flip){
      this.cam.enabled=!this.cam.enabled;
    }else{
      const facing=flip && this.cam?.getSettings().facingMode!=='environment'?'environment':'user';
      const fresh=await this.capture({video:{facingMode:flip?{exact:facing}:facing}});
      const track=fresh.getVideoTracks()[0];
      try{await this.video.replaceTrack(track);}catch(e){track.stop();throw e;}
      if(this.closed)return;
      if(this.cam){this.local.removeTrack(this.cam);this.cam.stop();this.tracks.delete(this.cam);}
      this.local.addTrack(track);this.cam=track;
    }
    this.send('camera',this.cam.enabled);
    this.emit({kind:'video',local:new MediaStream(this.local.getTracks()),camera:this.cam.enabled});
  }
  async share(){
    if(this.display){
      const old=this.display;
      await this.video.replaceTrack(this.cam||null);
      old.onended=null;old.stop();this.tracks.delete(old);this.display=null;
    }else{
      const stream=await this.capture({video:true,audio:false},true);
      const track=stream.getVideoTracks()[0];
      try{await this.video.replaceTrack(track);}catch(e){track.stop();throw e;}
      if(this.closed)return;
      this.display=track;
      track.onended=()=>this.share().catch(e=>this.emit({signalError:e.message}));
    }
    this.send('camera',Boolean(this.display||this.cam?.enabled));
    this.emit({sharing:!!this.display,camera:Boolean(this.display||this.cam?.enabled),
      local:this.display?new MediaStream([this.display]):new MediaStream(this.local.getTracks())});
  }
  notifyEnd(){return this.auth('/api/calls/'+this.id+'/end',{...post({}),keepalive:true});}
  close(notify=false){
    if(this.closed)return;
    this.closed=true;clearTimeout(this.timer);
    this.pc?.close();
    for(const track of this.tracks){track.onended=null;track.stop();}
    this.remote.getTracks().forEach(t=>t.stop());
    if(notify&&this.id)this.notifyEnd().catch(()=>{});
  }
}
