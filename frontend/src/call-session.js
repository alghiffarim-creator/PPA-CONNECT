const stop = (track) => track?.stop();
const post = (body) => ({method: 'POST', body: JSON.stringify(body)});
const now = () => Date.now();
const sounds = {missed: 'Tidak terjawab', declined: 'Panggilan ditolak', cancelled: 'Panggilan dibatalkan'};
export const duration = (n) => [Math.floor(n / 60), n % 60].map((x) => String(x).padStart(2, '0')).join(':');

function explain(e) {
  if (e.signalError && navigator.onLine === false) return 'Jaringan · Perangkat offline.';
  if (e.status || e.signalError) return 'Signaling · ' + e.message;
  if (e.name === 'NotAllowedError' || e.name === 'SecurityError')
    return 'Izin mikrofon, kamera, atau berbagi layar ditolak. Periksa izin situs.';
  if (['NotFoundError', 'OverconstrainedError', 'NotReadableError', 'AbortError'].includes(e.name))
    return 'Perangkat media tidak tersedia atau sedang digunakan.';
  return 'Media · ' + e.message;
}

// The owner lives above the keyed workspace routes. Every async continuation
// belongs to exactly one session, including permission prompts that finish late.
export class CallSession {
  constructor(auth, update) {
    this.auth = auth;
    this.update = update;
    this.endpoint = Array.from(crypto.getRandomValues(new Uint8Array(16)), (x) =>
      x.toString(16).padStart(2, '0'),
    ).join('');
    this.tracks = new Set();
    this.revision = 1;
    this.queue = [];
    this.pending = [];
    this.offset = 0;
    this.attempt = 0;
    this.facing = 'user';
  }
  patch(data) {
    if (!this.closed) this.update(data);
  }
  check() {
    if (this.closed) throw Error('Panggilan berakhir');
  }
  async request(path, body, retry = false) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      return await this.auth('/api/calls' + path, {
        ...(body ? post({...body, endpoint: this.endpoint}) : {}),
        signal: controller.signal,
      });
    } catch (e) {
      if (retry && !this.closed && (!e.status || e.status >= 500)) return this.request(path, body);
      if (e.status) throw e;
      throw Object.assign(Error('Server panggilan tidak merespons.'), {signalError: true});
    } finally {
      clearTimeout(timeout);
    }
  }
  async notifyEnd() {
    if (!this.id) return;
    const send = async () => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 3000);
      try {
        await this.auth('/api/calls/' + this.id + '/end', {
          ...post({endpoint: this.endpoint}),
          keepalive: true,
          signal: controller.signal,
        });
      } finally {
        clearTimeout(timer);
      }
    };
    try {
      await send();
    } catch (e) {
      if (!e.status || e.status >= 500) await send().catch(() => {});
    }
  }
  finish(message = 'Panggilan berakhir', notify = true) {
    if (this.closed) return;
    this.closed = true;
    clearTimeout(this.timer);
    clearTimeout(this.watch);
    clearInterval(this.statsTimer);
    this.pc?.close();
    this.tracks.forEach(stop);
    this.remote?.getTracks().forEach(stop);
    this.queue = [];
    this.pending = [];
    this.context?.close().catch(() => {});
    this.update({
      phase: 'ended',
      message,
      local: null,
      remote: null,
      audio: null,
      mini: false,
      warning: '',
      issue: '',
      endedAt: now(),
    });
    return notify ? this.notifyEnd() : undefined;
  }
  async acquire(constraints, display = false) {
    const stream = await (display
      ? navigator.mediaDevices.getDisplayMedia(constraints)
      : navigator.mediaDevices.getUserMedia(constraints));
    if (this.closed) stream.getTracks().forEach(stop);
    this.check();
    stream.getTracks().forEach((t) => this.tracks.add(t));
    return stream;
  }
  async config() {
    const config = await this.request('/ice-config', null, true);
    this.check();
    this.turn = config.turn_configured;
    this.servers = config.iceServers;
    this.configAt = now();
    return {iceServers: this.servers};
  }
  async start(peer, kind, incoming) {
    this.caller = !incoming;
    this.id = incoming?.id;
    this.watch = setTimeout(() => this.finish('Media · Waktu penyiapan perangkat habis.'), 60000);
    this.patch({phase: incoming ? 'connecting' : 'outgoing', kind, peer, muted: false, mini: false});
    try {
      if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection)
        throw Error('Gunakan HTTPS tepercaya dan browser dengan WebRTC.');
      try {
        this.context = new (window.AudioContext || window.webkitAudioContext)();
        this.context.resume().catch(() => {});
      } catch {} // Playback works even if the audio visualizer is unavailable.
      const video = kind === 'video';
      const stream = await this.acquire({audio: true, video: video ? {facingMode: 'user'} : false});
      this.check();
      this.mic = stream.getAudioTracks()[0];
      this.mic.onended = () => this.finish('Media · Mikrofon terputus.');
      this.camera = stream.getVideoTracks()[0];
      this.preview();
      this.patch({audio: this.context});
      const config = await this.config();
      this.check();
      const p = (this.pc = new RTCPeerConnection(config));
      this.remote = new MediaStream();
      p.ontrack = ({track}) => {
        if (this.closed) return stop(track);
        this.remote.addTrack(track);
        this.patch({remote: new MediaStream(this.remote.getTracks())});
        if (track.kind === 'audio') track.onended = () => this.finish('Media · Audio lawan bicara berhenti.');
      };
      p.onicecandidate = ({candidate}) => {
        if (!candidate?.candidate || this.closed) return;
        const ufrag = candidate.usernameFragment;
        if (ufrag && !p.localDescription?.sdp.includes('a=ice-ufrag:' + ufrag)) return;
        this.queue.push(candidate.toJSON());
        this.wake(65);
      };
      p.onconnectionstatechange = p.oniceconnectionstatechange = () => this.connection();
      p.addTrack(this.mic, stream);
      // Reserve a video m-line even for voice. Neither side opens its camera
      // for an upgrade until that participant explicitly enables it.
      if (this.caller)
        this.video = p.addTransceiver(this.camera || 'video', {direction: 'sendrecv', streams: [stream]}).sender;
      if (incoming) {
        const offer = await this.request('/' + this.id, null, true);
        this.check();
        if (offer.state !== 'ringing') return this.finish('Panggilan tidak lagi berdering', false);
        await p.setRemoteDescription({type: 'offer', sdp: offer.offer});
        const offered = p.getTransceivers().find((t) => t.receiver.track.kind === 'video');
        if (offered) {
          offered.direction = 'sendrecv';
          this.video = offered.sender;
          if (this.camera) await this.video.replaceTrack(this.camera);
        }
        await p.setLocalDescription(await p.createAnswer());
        if (!offer.trickle) await this.gather(5000);
        this.check();
        await this.request('/' + this.id + '/accept', {sdp: p.localDescription.sdp}, true);
      } else {
        await p.setLocalDescription(await p.createOffer());
        await this.gather(180);
        this.check();
        const c = await this.request('', {recipient_id: peer.id, kind, sdp: p.localDescription.sdp}, true);
        this.id = c.id;
      }
      if (this.closed) return this.notifyEnd();
      clearTimeout(this.watch);
      this.ready = true;
      this.lastSuccess = now();
      if (this.caller) this.patch({phase: 'ringing'});
      else this.connectingAt = now();
      this.connection();
      this.wake();
      this.statsTimer = setInterval(() => this.stats().catch(() => {}), 3000);
    } catch (e) {
      this.finish(explain(e), e.status !== 409);
    }
  }
  gather(ms) {
    const p = this.pc;
    if (p.iceGatheringState === 'complete') return;
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(timer);
        p.removeEventListener('icegatheringstatechange', check);
        resolve();
      };
      const check = () => {
        if (p.iceGatheringState === 'complete') done();
      };
      const timer = setTimeout(done, ms);
      p.addEventListener('icegatheringstatechange', check);
    });
  }
  connection() {
    if (!this.ready || this.closed) return;
    const p = this.pc;
    const state = p.connectionState || p.iceConnectionState;
    if (['connected', 'completed'].includes(state) && !['disconnected', 'failed'].includes(p.iceConnectionState)) {
      this.since ||= now();
      this.connectingAt = 0;
      this.disconnectedAt = 0;
      this.attempt = 0;
      this.patch({phase: 'connected', since: this.since});
    } else if (
      ['disconnected', 'failed'].includes(state) ||
      ['disconnected', 'failed'].includes(p.iceConnectionState)
    ) {
      this.disconnectedAt ||= now();
      this.patch({phase: 'reconnecting'});
      this.wake();
    }
  }
  // One outstanding request. Hints and ICE batches coalesce while HTTP or
  // setRemoteDescription is pending. Keep unacknowledged candidates for retry.
  wake(delay = 20) {
    if (!this.ready || this.closed) return;
    if (this.running) {
      this.again = true;
      return;
    }
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.sync(), delay);
  }
  async sync() {
    if (this.closed || this.running) return;
    this.running = true;
    this.again = false;
    try {
      const elapsed = now() - (this.disconnectedAt || this.connectingAt || now());
      const lost = elapsed > (this.disconnectedAt ? 4000 : 14000);
      const candidates = this.queue.slice(0, 32);
      const d = await this.request('/' + this.id + '/exchange', {
        candidates,
        offset: this.offset,
        revision: this.revision,
        media: this.media,
        restart: !this.caller && lost,
        relay: !!this.relay,
        sdp: this.sdp || '',
        need_sdp: this.caller && this.pc.signalingState === 'have-local-offer',
      });
      this.check();
      this.lastSuccess = now();
      this.patch({warning: ''});
      if (d.state === 'ended') return this.finish(sounds[d.outcome], false);
      if (d.state === 'ringing' && !this.caller) return this.finish('Signaling · Panggilan belum diterima.');
      this.queue.splice(0, candidates.length);
      this.sdp = '';
      this.patch({remoteMedia: d.media, kind: d.kind === 'video' || this.media !== 'off' ? 'video' : 'audio'});
      if (d.state === 'accepted') {
        if (!this.since && !this.connectingAt) {
          this.connectingAt = now();
          this.patch({phase: 'connecting'});
        }
        if (d.revision > this.revision) await this.answerRestart(d);
        if (this.caller && d.sdp && this.pc.signalingState === 'have-local-offer') {
          await this.pc.setRemoteDescription({type: 'answer', sdp: d.sdp});
        }
        this.pending.push(...d.candidates);
        this.offset += d.candidates.length;
        if (this.pc.remoteDescription && this.pc.signalingState === 'stable') {
          for (const candidate of this.pending.splice(0)) {
            try {
              await this.pc.addIceCandidate(candidate);
            } catch {
              this.badCandidate = true;
            } // One obsolete interface must not discard the rest.
          }
        }
        if (
          this.caller &&
          ((lost && (this.disconnectedAt || this.connectingAt)) || d.restart) &&
          now() - (this.restartAt || 0) > 13000
        ) {
          if (this.attempt >= 2 || this.pc.signalingState !== 'stable') {
            const reason =
              this.pc.signalingState !== 'stable'
                ? 'Signaling · Jawaban SDP belum diterima.'
                : !this.turn
                  ? 'Media · Jalur langsung gagal. TURN belum dikonfigurasi.'
                  : this.badCandidate
                    ? 'Media · Kandidat ICE tidak dapat diterapkan.'
                    : 'Media · Jalur ICE dan relay tidak terhubung.';
            return this.finish(reason);
          }
          await this.offerRestart();
        }
      }
    } catch (e) {
      if (this.closed) return;
      if (!e.signalError && (!e.status || (e.status < 500 && e.status !== 429)))
        return this.finish(explain(e), e.status !== 409);
      const offline = navigator.onLine === false;
      const warning = offline ? 'Jaringan · Perangkat offline' : 'Signaling tertunda · Mencoba lagi';
      if (now() - this.lastSuccess > 60000)
        return this.finish(
          offline ? 'Jaringan · Perangkat offline' : 'Signaling · Server tidak merespons selama satu menit.',
        );
      this.patch({warning});
    } finally {
      this.running = false;
      this.wake(this.again ? 50 : this.disconnectedAt || !this.since || this.sdp ? 950 : 5000);
    }
  }
  async newGeneration(revision, relay) {
    if (now() - this.configAt > 3000000) await this.config();
    this.revision = revision;
    this.relay = relay && this.turn;
    this.pc.setConfiguration({iceServers: this.servers, iceTransportPolicy: this.relay ? 'relay' : 'all'});
    this.queue = [];
    this.pending = [];
    this.offset = 0;
    this.restartAt = now();
    this.badCandidate = false;
    this.patch({phase: 'reconnecting'});
  }
  async offerRestart() {
    this.attempt++;
    await this.newGeneration(this.revision + 1, this.attempt >= 2);
    await this.pc.setLocalDescription(await this.pc.createOffer({iceRestart: true}));
    this.sdp = this.pc.localDescription.sdp;
    this.again = true;
  }
  async answerRestart(d) {
    await this.newGeneration(d.revision, d.relay);
    await this.pc.setRemoteDescription({type: 'offer', sdp: d.sdp});
    await this.pc.setLocalDescription(await this.pc.createAnswer());
    this.sdp = this.pc.localDescription.sdp;
    this.again = true;
  }
  async stats() {
    if (!this.since || this.closed) return;
    const reports = await this.pc.getStats();
    let rtt, loss;
    reports.forEach((r) => {
      if (r.type === 'candidate-pair' && r.nominated && r.state === 'succeeded') rtt = r.currentRoundTripTime;
      if (r.type === 'inbound-rtp' && r.kind === 'audio') {
        if (this.previous) {
          const lost = Math.max(0, r.packetsLost - this.previous.packetsLost);
          loss = lost / Math.max(1, lost + r.packetsReceived - this.previous.packetsReceived);
        }
        this.previous = r;
      }
    });
    if (now() - this.since > 12000 && !this.disconnectedAt) {
      const silent = !this.remote.getAudioTracks().length || !this.previous?.packetsReceived;
      this.patch({mediaWarning: silent ? 'Media · Belum menerima audio lawan bicara.' : ''});
    }
    if (rtt != null || loss != null)
      this.patch({
        quality: rtt > 0.45 || loss > 0.08 ? 'Lemah' : rtt > 0.2 || loss > 0.025 ? 'Sedang' : 'Baik',
        rtt,
      });
  }
  mute() {
    if (!this.mic) return;
    this.mic.enabled = !this.mic.enabled;
    this.patch({muted: !this.mic.enabled});
  }
  preview() {
    const track = this.display || this.camera;
    this.media = this.display ? 'screen' : this.camera ? 'camera' : 'off';
    if (track)
      track.onended = () => {
        if (this.closed) return;
        if (track === this.display) this.change('share');
        else if (track === this.camera) {
          this.camera = null;
          if (!this.display) this.preview();
        }
      };
    this.patch({
      local: track ? new MediaStream([track]) : null,
      media: this.media,
      ...(track ? {kind: 'video'} : {}),
    });
    this.wake();
  }
  async change(action) {
    if (!this.ready || this.closed || this.changing || (this.display && action !== 'share')) return;
    this.changing = true;
    this.patch({busy: true, issue: ''});
    let fresh;
    try {
      if (!this.video) throw Error('Perangkat lawan bicara belum mendukung peningkatan ke video.');
      const share = action === 'share',
        flip = action === 'flip';
      const old = share ? this.display : this.camera;
      const facing = flip ? (this.facing === 'user' ? 'environment' : 'user') : this.facing;
      if (!old || flip) {
        const video = share ? true : {facingMode: flip ? {exact: facing} : facing};
        let stream;
        try {
          stream = await this.acquire({audio: false, video}, share);
        } catch (e) {
          // Some mobile cameras require releasing the front sensor first.
          if (!flip || e.name !== 'NotReadableError' || this.closed) throw e;
          stop(old);
          this.camera = null;
          this.preview();
          stream = await this.acquire({audio: false, video});
        }
        fresh = stream.getVideoTracks()[0];
      }
      this.check();
      await this.video.replaceTrack(fresh || (share ? this.camera : null) || null);
      this.check();
      stop(old);
      this.tracks.delete(old);
      if (share) this.display = fresh;
      else {
        this.camera = fresh;
        this.facing = facing;
      }
      this.preview();
    } catch (e) {
      stop(fresh);
      this.tracks.delete(fresh);
      this.patch({issue: explain(e)});
    } finally {
      this.changing = false;
      this.patch({busy: false});
    }
  }
}
