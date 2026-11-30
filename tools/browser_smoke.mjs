// Browser smoke test for a portable archive. Requires Node 22+ and Chrome.
// All browser/profile/report artifacts must be placed outside the archive.
import { spawn } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const options = Object.fromEntries(process.argv.slice(2).reduce((pairs, item, index, args) => {
  if (item.startsWith('--')) pairs.push([item.slice(2), args[index + 1]]);
  return pairs;
}, []));
if (!options.archive || !options.profile || !options.output) {
  throw new Error('Usage: node tools/browser_smoke.mjs --archive DIR --profile NEW_DIR --output REPORT.json [--chrome google-chrome]');
}
const root = path.resolve(options.archive);
const profile = path.resolve(options.profile);
const reportPath = path.resolve(options.output);
for (const target of [profile, reportPath]) {
  if (target === root || target.startsWith(root + path.sep)) throw new Error('Audit artifacts must be outside the archive');
}
await mkdir(profile, { recursive: false });
const manifest = JSON.parse(await readFile(path.join(root, 'manifest.json'), 'utf8'));
const expectedAbsent = new Set(manifest.absent.map(name => '/' + name));
let server, chrome, socket;
const report = { playerRevision: manifest.player.revision, serverVersion: manifest.server_version,
  checks: [], exceptions: [], externalRequests: 0, failedResources: [], loadingFailures: [], securityErrors: 0, passed: false };

function waitForOutput(child, pattern, timeout = 20000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Process startup timeout')), timeout);
    const onData = data => {
      const match = data.toString().match(pattern);
      if (match) { clearTimeout(timer); resolve(match[0]); }
    };
    child.stdout?.on('data', onData);
    child.stderr?.on('data', onData);
    child.once('error', error => { clearTimeout(timer); reject(error); });
    child.once('exit', code => { clearTimeout(timer); reject(new Error('Process exited during startup: ' + code)); });
  });
}

try {
  // Use the distributed launcher from a different cwd, rather than repository imports.
  server = spawn(options.python || 'python3', ['-B', path.join(root, 'play.py'), '--no-browser'], { cwd: profile });
  const url = await waitForOutput(server, /http:\/\/127\.0\.0\.1:\d+\//);
  const origin = new URL(url).origin;
  chrome = spawn(options.chrome || 'google-chrome', [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-component-update',
    '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank',
  ]);
  const browserSocket = await waitForOutput(chrome, /ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[^\s]+/);
  const debugOrigin = new URL(browserSocket).origin.replace('ws:', 'http:');
  const pages = await (await fetch(debugOrigin + '/json/list')).json();
  const page = pages.find(item => item.type === 'page');
  if (!page) throw new Error('Chrome did not create a page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let sequence = 0;
  const pending = new Map();
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('CDP timeout: ' + method)); }, 20000);
    pending.set(id, { resolve, reject, timer });
    socket.send(JSON.stringify({ id, method, params }));
  });
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const request = pending.get(message.id);
      if (!request) return;
      clearTimeout(request.timer);
      pending.delete(message.id);
      if (message.error) request.reject(new Error(message.error.message));
      else request.resolve(message.result);
    } else if (message.method === 'Fetch.requestPaused') {
      const { requestId, request } = message.params;
      const allowed = request.url.startsWith(origin + '/') || /^(data:|blob:|about:)/.test(request.url);
      if (!allowed) report.externalRequests++;
      call(allowed ? 'Fetch.continueRequest' : 'Fetch.failRequest', allowed ? { requestId } : { requestId, errorReason: 'BlockedByClient' }).catch(() => {});
    } else if (message.method === 'Runtime.exceptionThrown') {
      report.exceptions.push(message.params.exceptionDetails.text);
    } else if (message.method === 'Network.responseReceived') {
      const response = message.params.response;
      const resource = new URL(response.url);
      if (response.status >= 400 && !expectedAbsent.has(resource.pathname)) {
        report.failedResources.push({ path: resource.pathname, status: response.status });
      }
    } else if (message.method === 'Network.loadingFailed') {
      const event = message.params;
      if (!event.canceled && event.errorText !== 'net::ERR_ABORTED') {
        report.loadingFailures.push({ type: event.type, reason: event.blockedReason || event.errorText });
      }
    } else if (message.method === 'Log.entryAdded') {
      const entry = message.params.entry;
      if (entry.source === 'security' && entry.level === 'error') report.securityErrors++;
    }
  });
  const evaluate = async expression => {
    const response = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
    if (response.exceptionDetails) throw new Error('Page evaluation failed');
    return response.result.value;
  };
  const until = async (expression, timeout = 20000) => {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (await evaluate(expression)) return;
      await delay(200);
    }
    throw new Error('Page did not reach the expected playback state');
  };
  await call('Runtime.enable');
  await call('Page.enable');
  await call('Network.enable');
  await call('Log.enable');
  await call('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await call('Emulation.setDeviceMetricsOverride', { width: 1366, height: 900, deviceScaleFactor: 1, mobile: false });
  await call('Page.navigate', { url });
  await until("!!document.querySelector('#webcams video') && document.querySelector('#webcams video').readyState >= 2");
  report.checks.push('standalone launcher and main media loaded');
  const progress = await evaluate(`(async () => {
    const video = document.querySelector('#webcams video');
    video.playbackRate = 1.5; const start = video.currentTime;
    await video.play(); await new Promise(resolve => setTimeout(resolve, 1700));
    video.pause(); return {advanced: video.currentTime > start + 0.5, rate: video.playbackRate, error: !!video.error};
  })()`);
  if (!progress.advanced || progress.rate !== 1.5 || progress.error) throw new Error('Media playback did not advance at the requested speed');
  report.checks.push('play/pause and speed change');

  const points = [2];
  const shapeText = await readFile(path.join(root, 'recording/shapes.svg'), 'utf8');
  const slideTimes = [...shapeText.matchAll(/\bin="([0-9. ]+)"/g)].flatMap(match => match[1].split(' ').map(Number));
  if (slideTimes.length > 1) points.push(slideTimes.at(-1) + 1);
  if (manifest.files.some(entry => entry.path === 'recording/deskshare.xml')) {
    const xml = await readFile(path.join(root, 'recording/deskshare.xml'), 'utf8');
    const event = xml.match(/start_timestamp="([0-9.]+)"[^>]*stop_timestamp="([0-9.]+)"/);
    if (event) points.push((Number(event[1]) + Number(event[2])) / 2);
  }
  points.push(2); // Seek backwards after the later events.
  for (const time of points) {
    await evaluate(`(async () => {
      const video = document.querySelector('#webcams video');
      const target = Math.min(${JSON.stringify(time)}, video.duration - 0.5);
      if (Math.abs(video.currentTime - target) < 0.1) return;
      await new Promise(resolve => { video.addEventListener('seeked', resolve, {once:true}); video.currentTime = target; });
    })()`);
    await delay(1000);
    await until("[...document.querySelectorAll('video')].every(video => !video.error)");
    const screenshare = await evaluate(`(() => {
      const wrapper = document.querySelector('#screenshare');
      const screen = wrapper?.querySelector('video');
      const main = document.querySelector('#webcams video');
      return {active: !!wrapper && !wrapper.classList.contains('inactive'),
        loaded: !!screen && screen.readyState >= 2,
        synchronized: !!screen && Math.abs(screen.currentTime-main.currentTime)<0.5};
    })()`);
    if (screenshare.active && (!screenshare.loaded || !screenshare.synchronized)) {
      // The secondary stream is asynchronous after a paused seek.
      await until("(() => {const v=document.querySelector('#screenshare video');const m=document.querySelector('#webcams video');return !!v && v.readyState>=2 && Math.abs(v.currentTime-m.currentTime)<0.5})()");
      report.checks.push('active screenshare decoded and synchronized');
    } else if (screenshare.active) {
      report.checks.push('active screenshare decoded and synchronized');
    }
  }
  report.checks.push('forward/backward seeks including screenshare when present');
  const state = await evaluate(`({
    images: [...document.images].filter(image => {const r=image.getBoundingClientRect();return r.width>0&&r.height>0&&r.left<innerWidth&&r.top<innerHeight&&r.right>0&&r.bottom>0}).every(image=>image.complete&&image.naturalWidth>0),
    presentation: !!document.querySelector('#presentation'),
    chat: !!document.querySelector('#chat'),
    mediaErrors: [...document.querySelectorAll('video')].filter(video=>video.error).length
  })`);
  if (!state.presentation || !state.images || state.mediaErrors) throw new Error('Presentation or visible resources failed to render');
  report.checks.push('presentation and visible images rendered');
  report.chatPresent = state.chat;
  if (options['expected-text']) {
    const text = JSON.stringify(options['expected-text']);
    await until(`document.querySelector('#presentation').textContent.includes(${text})`);
    report.checks.push('expected synthetic annotation rendered after backward seek');
  }
  if (options['expected-selector']) {
    await until(`!!document.querySelector(${JSON.stringify(options['expected-selector'])})`);
    report.checks.push('expected synthetic SVG annotation rendered after backward seek');
  }
  await evaluate('document.fonts.ready.then(()=>true)');
  const failedFonts = await evaluate("[...document.fonts].filter(font => font.status === 'error').length");
  if (failedFonts) throw new Error('One or more fonts failed to load');
  const screenshot = await call('Page.captureScreenshot', { format: 'png' });
  await writeFile(reportPath.replace(/\.json$/, '') + '.png', Buffer.from(screenshot.data, 'base64'));
  report.passed = report.exceptions.length === 0 && report.externalRequests === 0 && report.failedResources.length === 0
    && report.loadingFailures.length === 0 && report.securityErrors === 0;
} catch (error) {
  report.failure = error.message;
} finally {
  socket?.close();
  chrome?.kill('SIGTERM');
  server?.kill('SIGINT');
  await writeFile(reportPath, JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
  process.exitCode = report.passed ? 0 : 1;
}
