const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const url = 'https://127.0.0.1:3813';
const button = (p, name) => p.getByRole('button', {name, exact: true});
const phase = (p, s) => p.locator('.pc-call[data-phase="' + s + '"]').waitFor();
const snap = async (p, name) => {
  if (process.env.SHOTS) await p.screenshot({path: process.env.SHOTS + '/' + name + '.png'});
};
async function setup(browser, id) {
  const p = await browser.newPage({
    ignoreHTTPSErrors: true,
    serviceWorkers: 'block',
    viewport: id === 1 ? {width: 1180, height: 760} : {width: 390, height: 844},
  });
  p.setDefaultTimeout(12000);
  if (process.env.DEBUG_ICE)
    p.on('console', (m) => {
      if (m.text().startsWith('rtc ')) console.log(id, m.text());
    });
  p.on('pageerror', (e) => {
    console.error(e);
    process.exitCode = 1;
  });
  p.on('response', (r) => {
    if (!r.ok() && r.url().includes('/api/calls')) console.error(r.status(), r.url());
  });
  const login = await p.request.post(url + '/api/auth/login', {
    headers: {'X-PPA-Client': 'web'},
    data: {
      browser: true,
      otp: id === 1 ? require('./fixture-otp.cjs')() : '',
      email: id === 1 ? 'admin@ppa.local' : 'user2@ppa.local',
      password: id === 1 ? 'TestOnlyAdmin123!' : 'TestOnlyStaff123!',
    },
  });
  assert.equal(login.status(), 200);
  await p.addInitScript(() => {
    window.pcs = [];
    window.captures = [];
    const Native = window.RTCPeerConnection;
    window.RTCPeerConnection = class extends Native {
      constructor(config) {
        super(config);
        pcs.push(this);
        this.onicegatheringstatechange = () => console.log('rtc gathering', this.iceGatheringState);
        this.addEventListener('icecandidate', (e) =>
          console.log('rtc candidate', e.candidate?.type, e.candidate?.address?.endsWith('.local')),
        );
        this.addEventListener('iceconnectionstatechange', () => console.log('rtc ice', this.iceConnectionState));
        this.onsignalingstatechange = () => console.log('rtc signaling', this.signalingState);
      }
    };
    const startAudio = HTMLAudioElement.prototype.play;
    HTMLAudioElement.prototype.play = function () {
      if (window.blockPlay && this.srcObject)
        return Promise.reject(new DOMException('Gesture required', 'NotAllowedError'));
      return startAudio.call(this);
    };
    const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async (opts) => {
      if (window.deny) throw new DOMException('Denied', 'NotAllowedError');
      const stream = opts.audio ? await gum({audio: true}) : new MediaStream();
      if (opts.video) {
        // A readable asymmetric target, also for the simulated rear camera.
        const canvas = document.createElement('canvas');
        canvas.width = 640;
        canvas.height = 480;
        const c = canvas.getContext('2d');
        function draw() {
          c.fillStyle = '#ac3344';
          c.fillRect(0, 0, 320, 480);
          c.fillStyle = '#1e639e';
          c.fillRect(320, 0, 320, 480);
          c.fillStyle = 'white';
          c.font = 'bold 30px sans-serif';
          c.textAlign = 'center';
          c.fillText('PPA 123 →', 320, 248);
          c.fillText(String(Date.now() % 10000), 320, 320);
        }
        draw();
        const track = canvas.captureStream(10).getVideoTracks()[0];
        const timer = setInterval(() => (track.readyState === 'ended' ? clearInterval(timer) : draw()), 100);
        stream.addTrack(track);
      }
      captures.push(...stream.getTracks());
      return stream;
    };
    navigator.mediaDevices.getDisplayMedia = () => navigator.mediaDevices.getUserMedia({video: true});
  });
  await p.goto(url + (id === 1 ? '/?open=calls' : '/'));
  await p.locator('.topbar').waitFor();
  return p;
}
async function media(p, kind) {
  await p.waitForFunction(async (kind) => {
    const stats = Array.from((await window.pcs.at(-1).getStats()).values());
    return (
      stats.some(
        (r) =>
          r.type === 'inbound-rtp' &&
          r.kind === kind &&
          (kind === 'audio' ? r.packetsReceived > 3 : r.framesDecoded > 1),
      ) && stats.some((r) => r.type === 'outbound-rtp' && r.kind === kind && r.packetsSent > 3)
    );
  }, kind);
}
async function orientation(p, selector) {
  const feed = p.locator(selector + '.live video');
  await feed.waitFor();
  await p.waitForTimeout(450);
  const image = (await feed.screenshot()).toString('base64');
  const ok = await p.evaluate(async (data) => {
    const img = new Image();
    img.src = 'data:image/png;base64,' + data;
    await img.decode();
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    ctx.drawImage(img, 0, 0, 200, 120);
    const [red, , blue] = ctx.getImageData(68, 38, 1, 1).data;
    const [r, , b] = ctx.getImageData(132, 38, 1, 1).data;
    return red > blue + 40 && b > r + 40;
  }, image);
  assert.ok(ok, 'PPA 123 target reversed or missing in ' + selector);
}
async function test() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM || '/usr/bin/chromium',
    args: ['--no-sandbox', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  });
  let a, b;
  try {
    a = await setup(browser, 1);
    b = await setup(browser, 2);
    await a.getByLabel('Pilih karyawan').selectOption('2');
    await snap(a, 'page');
    await button(a, 'Suara').click();
    await phase(b, 'incoming');
    await b.waitForTimeout(500);
    await snap(b, 'incoming');
    await b.evaluate(() => (window.blockPlay = true));
    // Lose the answer acknowledgement after the server has committed it.
    await b.route(
      '**/api/calls/*/accept',
      async (route) => {
        const accepted = await route.fetch();
        assert.equal(accepted.status(), 200);
        return route.abort();
      },
      {times: 1},
    );
    await button(b, 'Terima').click();
    for (const p of [a, b]) {
      await phase(p, 'connected');
      await media(p, 'audio');
    }
    await b.evaluate(() => (window.blockPlay = false));
    await button(b, 'Ketuk untuk mendengar audio').click();
    await b.waitForFunction(() => document.querySelector('[data-call-audio]')?.paused === false);
    console.log('autoplay recovery, lost accept response');
    console.log('audio RTP both ways');
    await snap(a, 'voice');
    await button(a, 'Bisukan mikrofon').click();
    await button(a, 'Minimalkan').click();
    await a.locator('.sidebar button[title="Pesan"]').click();
    await a.locator('.chat-layout').waitFor();
    await snap(a, 'mini');
    await a.locator('.pc-mini').click();
    await button(a, 'Aktifkan mikrofon').click();
    assert.equal(await a.evaluate(() => pcs.length), 1);
    await button(a, 'Aktifkan video').click();
    await b.locator('.pc-call.vision').waitFor();
    assert.equal(await b.evaluate(() => captures.filter((t) => t.kind === 'video').length), 0);
    await button(b, 'Aktifkan kamera').click();
    for (const p of [a, b]) {
      await media(p, 'video');
      await orientation(p, '.pc-call > .pc-feed');
      await orientation(p, '.pc-pip .pc-feed');
    }
    await snap(a, 'vision');
    await snap(b, 'mobile');
    const pip = a.locator('.pc-pip');
    const rect = await pip.boundingBox();
    await a.mouse.move(rect.x + 40, rect.y + 30);
    await a.mouse.down();
    await a.mouse.move(93, 130, {steps: 5});
    await a.mouse.up();
    await a.locator('.pc-pip.tl').waitFor();
    await button(a, 'Perbesar pratinjau').click();
    await a.locator('.pc-pip.large').waitFor();
    await button(a, 'Perkecil pratinjau').click();
    await button(a, 'Ganti kamera').click();
    await orientation(a, '.pc-pip .pc-feed');
    await button(a, 'Bagikan layar').click();
    await button(a, 'Berhenti berbagi').click();
    await button(a, 'Matikan kamera').click();
    await b.locator('.pc-call > .pc-feed:not(.live)').waitFor();
    await b.waitForTimeout(430);
    await snap(b, 'privacy');
    await button(a, 'Aktifkan kamera').click();
    await a.locator('.pc-pip').dblclick();
    await a.locator('.pc-call > [data-source=local]').waitFor();
    await button(a, 'Layar penuh').click();
    await a.locator('.pc-call:fullscreen').waitFor();
    await orientation(a, '.pc-call > .pc-feed');
    await button(a, 'Mode sinematik').click();
    await a.locator('.pc-call.cinema').waitFor();
    await a.keyboard.press('Escape');
    await a.locator('.pc-call:not(.cinema)').waitFor();
    console.log('video RTP both ways, lettering, privacy, swap, fullscreen, share, upgrade');
    await button(a, 'Akhiri panggilan').click();
    for (const p of [a, b]) {
      await p.locator('.pc-call').waitFor({state: 'detached'});
      assert.ok(
        await p.evaluate(
          () =>
            pcs.every((p) => p.connectionState === 'closed') && captures.every((t) => t.readyState === 'ended'),
        ),
      );
    }
    await a.locator('.sidebar button[title="Panggilan"]').click();
    await a.getByLabel('Pilih karyawan').selectOption('2');
    await button(a, 'Video').click();
    await button(b, 'Terima').click();
    for (const p of [a, b]) {
      await phase(p, 'connected');
      await media(p, 'audio');
      await media(p, 'video');
    }
    await a.locator('.pc-call.quiet').waitFor();
    await a.mouse.move(43, 150);
    await a.locator('.pc-call:not(.quiet)').waitFor();
    await b.mouse.move(150, 222);
    await button(b, 'Akhiri panggilan').click();
    await a.locator('.pc-call').waitFor({state: 'detached'});
    if (process.env.TEST_RESTART) {
      // Remove all signaled routes for two generations. Real ICE must recover
      // through the configured relay on generation three.
      const revisions = new Set();
      for (const p of [a, b]) {
        await p.route('**/api/calls**', async (route) => {
          const r = route.request();
          if (r.method() !== 'POST' || !r.postData()) return route.continue();
          const body = r.postDataJSON();
          if (body.revision) revisions.add(body.revision);
          if (!body.revision || body.revision < 3) {
            if (body.sdp) body.sdp = body.sdp.replace(/^a=(candidate:.*|end-of-candidates)\r?\n/gm, '');
            if (body.candidates) body.candidates = [];
          }
          return route.continue({postData: JSON.stringify(body)});
        });
      }
      await button(a, 'Suara').click();
      await button(b, 'Terima').click();
      for (const p of [a, b]) {
        await p.locator('.pc-call[data-phase="connected"]').waitFor({timeout: 55000});
        await media(p, 'audio');
        assert.equal(await p.evaluate(() => pcs.at(-1).getConfiguration().iceTransportPolicy), 'relay');
      }
      assert.deepEqual([...revisions], [1, 2, 3]);
      await button(a, 'Akhiri panggilan').click();
      await a.locator('.pc-call').waitFor({state: 'detached'});
      console.log('ICE restart and relay-only recovery');
    }
    await button(a, 'Suara').click();
    await button(b, 'Tolak').click();
    await a.getByText('Panggilan ditolak', {exact: true}).waitFor();
    await button(a, 'Tutup').click();
    await a.evaluate(() => (window.deny = true));
    await button(a, 'Suara').click();
    await a.getByText(/Izin mikrofon/).waitFor();
    await button(a, 'Tutup').click();
    await a.evaluate(() => (window.deny = false));
    await a.unrouteAll();
    await b.unrouteAll();
    await button(a, 'Suara').click();
    await button(b, 'Terima').click();
    await phase(a, 'connected');
    await phase(b, 'connected');
    await a.reload();
    await b.locator('.pc-call').waitFor({state: 'detached'});
    assert.ok(await b.evaluate(() => captures.every((t) => t.readyState === 'ended')));
    console.log('cleanup on hangup and reload, direct video, permission error, decline');
  } catch (e) {
    for (const p of [a, b])
      if (p) {
        console.log(
          await p.evaluate(
            async () =>
              pcs.length &&
              Array.from((await pcs.at(-1).getStats()).values())
                .filter((x) => x.type.includes('candidate'))
                .map((x) => [x.type, x.state || x.candidateType, x.requestsSent, x.responsesReceived]),
          ),
        );
        await snap(p, p === a ? 'fail-a' : 'fail-b');
        console.error((await p.locator('body').innerText()).slice(-430));
      }
    throw e;
  } finally {
    await browser.close();
  }
}
test().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
