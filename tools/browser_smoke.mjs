// Browser smoke test for a portable archive. Requires Node 22+ and Chrome.
// All browser/profile/report artifacts must be placed outside the archive.
import { spawn } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

const options = Object.fromEntries(process.argv.slice(2).reduce((pairs, item, index, args) => {
  if (item.startsWith('--')) {
    const next = args[index + 1];
    pairs.push([item.slice(2), next && !next.startsWith('--') ? next : true]);
  }
  return pairs;
}, []));
if (!options.archive || !options.profile || !options.output) {
  throw new Error('Usage: node tools/browser_smoke.mjs --archive DIR --profile NEW_DIR --output REPORT.json [--python python3.11] [--chrome google-chrome] [--probe-trusted-types]');
}
const root = path.resolve(options.archive);
const profile = path.resolve(options.profile);
const reportPath = path.resolve(options.output);
for (const target of [profile, reportPath]) {
  if (target === root || target.startsWith(root + path.sep)) throw new Error('Audit artifacts must be outside the archive');
}
await mkdir(profile, { recursive: false });
const manifest = JSON.parse(await readFile(path.join(root, 'manifest.json'), 'utf8'));
let server, chrome, socket;
let redact = value => String(value);
let trustedTypesInjected = false;
const report = { playerRevision: manifest.player.revision, serverVersion: manifest.server_version,
  checks: [], exceptions: [], externalRequests: 0, failedResources: [], loadingFailures: [],
  securityErrors: 0, securityMessages: [], passed: false };

function waitForOutput(child, pattern, timeout = 20000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Process startup timeout')), timeout);
    const onData = data => {
      const match = data.toString().match(pattern);
      if (match) { clearTimeout(timer); resolve(match); }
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
  const accessLine = await waitForOutput(server, /Local access file: ([^\r\n]+)/);
  const accessHtml = await readFile(accessLine[1].trim(), 'utf8');
  const accessMatch = accessHtml.match(/content="0;url=([^"]+)"/);
  if (!accessMatch) throw new Error('No access URL in playback access file');
  const url = accessMatch[1].replaceAll('&amp;', '&');
  const origin = new URL(url).origin;
  const capability = new URL(url).hash.match(/^#access=([A-Za-z0-9_-]{43})$/)?.[1];
  if (!capability) throw new Error('Playback access URL is missing a capability');
  const dataPrefix = '/' + capability + '/';
  const expectedAbsent = new Set(manifest.absent.map(name => dataPrefix + name));
  redact = value => String(value).split(capability).join('[redacted]');
  chrome = spawn(options.chrome || 'google-chrome', [
    '--headless=new', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage', '--no-first-run', '--no-default-browser-check',
    '--disable-background-networking', '--disable-component-update',
    '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank',
  ]);
  const browserSocket = await waitForOutput(chrome, /ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[^\s]+/);
  const debugOrigin = new URL(browserSocket[0]).origin.replace('ws:', 'http:');
  const pages = await (await fetch(debugOrigin + '/json/list')).json();
  const page = pages.find(item => item.type === 'page');
  if (!page) throw new Error('Chrome did not create a page');
  socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let sequence = 0;
  let loadEvents = 0;
  const loadWaiters = [];
  const pending = new Map();
  const call = (method, params = {}, timeout = 20000) => new Promise((resolve, reject) => {
    const id = ++sequence;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error('CDP timeout: ' + method)); }, timeout);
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
    } else if (message.method === 'Runtime.exceptionThrown') {
      report.exceptions.push(redact(message.params.exceptionDetails.text));
    } else if (message.method === 'Network.requestWillBeSent') {
      const request = message.params.request;
      if (!request.url.startsWith(origin + '/') && !/^(data:|blob:|about:)/.test(request.url)) {
        report.externalRequests++;
      }
    } else if (message.method === 'Network.responseReceived') {
      const response = message.params.response;
      const resource = new URL(response.url);
      if (response.status >= 400 && !expectedAbsent.has(resource.pathname)) {
        report.failedResources.push({ path: redact(resource.pathname), status: response.status });
      }
    } else if (message.method === 'Network.loadingFailed') {
      const event = message.params;
      if (!event.canceled && event.errorText !== 'net::ERR_ABORTED') {
        report.loadingFailures.push({ type: event.type, reason: redact(event.blockedReason || event.errorText) });
      }
    } else if (message.method === 'Fetch.requestPaused') {
      const paused = message.params;
      void (async () => {
        try {
          const headers = paused.responseHeaders || [];
          const filtered = headers.filter(header => !['content-length', 'content-encoding']
            .includes(header.name.toLowerCase()));
          filtered.push({ name: 'Content-Security-Policy', value: "require-trusted-types-for 'script'" });
          const responseBody = await call('Fetch.getResponseBody', { requestId: paused.requestId });
          await call('Fetch.fulfillRequest', { requestId: paused.requestId,
            responseCode: paused.responseStatusCode, responseHeaders: filtered,
            body: responseBody.base64Encoded ? responseBody.body : Buffer.from(responseBody.body).toString('base64') });
          trustedTypesInjected = true;
        } catch (_) {
          await call('Fetch.continueRequest', { requestId: paused.requestId }).catch(() => {});
        }
      })();
    } else if (message.method === 'Page.loadEventFired') {
      loadEvents++;
      for (const resolve of loadWaiters.splice(0)) resolve();
    } else if (message.method === 'Log.entryAdded') {
      const entry = message.params.entry;
      if (entry.source === 'security' && entry.level === 'error') {
        report.securityErrors++;
        report.securityMessages.push(redact(entry.text));
      }
    }
  });
  const evaluate = async expression => {
    const response = await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true, userGesture: true });
    if (response.exceptionDetails) throw new Error('Page evaluation failed: ' + (response.exceptionDetails.exception?.description || response.exceptionDetails.text));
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
  if (options['probe-trusted-types']) {
    await call('Page.addScriptToEvaluateOnNewDocument', { source: `(() => {
      globalThis.__ttViolations = [];
      document.addEventListener('securitypolicyviolation', event => {
        globalThis.__ttViolations.push({directive: event.effectiveDirective,
          disposition: event.disposition, blocked: event.blockedURI,
          source: event.sourceFile, line: event.lineNumber});
      });
    })()` });
  }
  await call('Runtime.enable');
  await call('Page.enable');
  await call('Network.enable');
  await call('Log.enable');
  if (options['probe-trusted-types']) {
    await call('Fetch.enable', { patterns: [{ urlPattern: '*', resourceType: 'Document', requestStage: 'Response' }] });
  }
  await call('Emulation.setDeviceMetricsOverride', { width: 1366, height: 900, deviceScaleFactor: 1, mobile: false });
  for (let attempt = 0; ; attempt++) {
    try {
      await call('Page.navigate', { url }, 60000);
      break;
    } catch (error) {
      if (attempt > 0) throw error;
      await delay(250);
    }
  }
  await until("!!document.querySelector('#webcams video') && document.querySelector('#webcams video').readyState >= 2");
  const bootstrap = await evaluate(`({
    hash: location.hash,
    base: document.baseURI,
    stored: sessionStorage.getItem('bbb-playback-access'),
  })`);
  if (bootstrap.hash || bootstrap.base !== origin + dataPrefix || bootstrap.stored !== capability) {
    throw new Error('Playback bootstrap did not establish the capability base');
  }
  report.checks.push('playback capability captured, fragment cleared, and data base established');
  const reloaded = new Promise(resolve => loadWaiters.push(resolve));
  await call('Page.reload', { ignoreCache: true }, 60000);
  await reloaded;
  await until("!!document.querySelector('#webcams video') && document.querySelector('#webcams video').readyState >= 2");
  const refreshed = await evaluate(`({
    hash: location.hash,
    base: document.baseURI,
    stored: sessionStorage.getItem('bbb-playback-access'),
  })`);
  if (refreshed.hash || refreshed.base !== origin + dataPrefix || refreshed.stored !== capability) {
    throw new Error('Playback refresh did not restore the capability base: ' + JSON.stringify(refreshed));
  }
  report.checks.push('refresh restored the capability from sessionStorage');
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
  if (options['expect-content-policy']) {
    const policy = await evaluate(`(() => {
      const unsafe = [];
      for (const node of document.querySelectorAll('#presentation [href], #presentation [src], #presentation iframe, .tl-hyperlink-button a[href]')) {
        const value = node.getAttribute('href') || node.getAttribute('src') || '';
        const lower = value.toLowerCase();
        if (lower.startsWith('blob:')) continue;
        if (lower.startsWith('http:') || lower.startsWith('https:')
            || lower.startsWith('//') || lower.startsWith('/')
            || lower.startsWith('data:') || lower.startsWith('javascript:')
            || value.includes(String.fromCharCode(92)) || value.includes('..')) {
          unsafe.push(value);
        }
      }
      const styles = [...document.querySelectorAll('#presentation [style]')]
        .map(node => node.getAttribute('style') || '')
        .filter(value => {
          if (value.includes('position:fixed') || value.includes('position: fixed')
              || value.includes('display:none') || value.includes('display: none')) return true;
          let index = value.toLowerCase().indexOf('url(');
          while (index !== -1) {
            const end = value.indexOf(')', index);
            if (end === -1) return true;
            const target = value.slice(index + 4, end).replace(/["']/g, '').trim().toLowerCase();
            if (!target.startsWith('presentation/') && !target.startsWith('thumbnails/')) return true;
            index = value.toLowerCase().indexOf('url(', end + 1);
          }
          return false;
        });
      return {
        unsafe,
        styles,
        iframes: document.querySelectorAll('#presentation iframe').length,
        panel: !!document.querySelector('#presentation'),
      };
    })()`);
    if (!policy.panel || policy.unsafe.length || policy.styles.length || policy.iframes) {
      throw new Error('Content policy check failed: ' + JSON.stringify(policy));
    }
    report.checks.push('SVG/TLdraw URLs and styles constrained');
  }
  if (options['expect-sanitized']) {
    const clickApplication = async index => {
      await evaluate(`(() => {
        const icons = document.querySelectorAll('.application-icon');
        if (!icons[${index}]) return false;
        icons[${index}].click();
        return true;
      })()`);
      await delay(400);
    };
    const inspect = (selector, contentSelector) => {
      const selectorJSON = JSON.stringify(selector);
      const contentJSON = JSON.stringify(contentSelector || '');
      return evaluate(`(() => {
      const root = document.querySelector(${selectorJSON});
      const content = ${contentSelector ? `root?.querySelector(${contentJSON})` : 'root'};
      if (!content) return null;
      const unsafeTags = ['style', 'script', 'iframe', 'object', 'embed', 'img', 'form', 'input',
        'button', 'select', 'textarea', 'link', 'meta', 'base'];
      const unsafe = [...content.querySelectorAll(unsafeTags.join(','))].length;
      const attributes = [...content.querySelectorAll('*')].reduce((count, node) => (
        count + [...node.attributes].filter(attribute => (
          attribute.name === 'style' || attribute.name.startsWith('on')
        )).length
      ), 0);
      const javascriptLinks = [...content.querySelectorAll('a')]
        .filter(link => /^\s*javascript:/i.test(link.getAttribute('href') || '')).length;
      const safeLinks = [...content.querySelectorAll('a')]
        .filter(link => link.getAttribute('href') === 'https://example.invalid/evil');
      const safeExternal = safeLinks.length === 1
        && safeLinks[0].getAttribute('target') === '_blank'
        && safeLinks[0].getAttribute('rel') === 'noopener noreferrer';
      const semantic = !!content.querySelector('p') && !!content.querySelector('strong');
      return {text: content.textContent, unsafe, attributes, javascriptLinks, safeExternal,
        semantic, injected: window.__sh06_xss};
    })()`);
    };
    await clickApplication(1);
    const notes = await inspect('#notes', '.notes > div');
    if (!notes || !notes.text.includes('Synthetic safe note') || !notes.text.includes('bold')
        || notes.unsafe || notes.attributes || notes.javascriptLinks
        || notes.safeExternal !== true || notes.semantic !== true
        || notes.injected !== undefined) {
      throw new Error('Notes sanitizer check failed: ' + JSON.stringify(notes));
    }
    await clickApplication(0);
    const chat = await inspect('#chat', '.text-vanilla');
    if (!chat || !chat.text.includes('Safe chat') || chat.unsafe || chat.attributes
        || chat.javascriptLinks || chat.injected !== undefined) {
      throw new Error('Chat sanitizer check failed: ' + JSON.stringify(chat));
    }
    const poll = await evaluate(`(() => {
      const questions = [...document.querySelectorAll('#chat .poll-question')];
      const text = questions.map(node => node.textContent).join(' ');
      const unsafe = questions.reduce((n, node) => n + node.querySelectorAll('img,script,style,iframe,object,embed').length
        + [...node.querySelectorAll('*')].reduce((m, child) => m + [...child.attributes]
          .filter(attribute => attribute.name.startsWith('on')).length, 0), 0);
      return {text, count: questions.length, unsafe, injected: window.__sh06_xss};
    })()`);
    if (poll.count === 0 || !poll.text.includes('Synthetic poll <img')
        || poll.unsafe || poll.injected !== undefined) {
      throw new Error('Poll escaping check failed: ' + JSON.stringify(poll));
    }
    await until(`(() => {
      const video = document.querySelector('#webcams video');
      const wrapper = video?.closest('.video-js') || document.querySelector('.video-js');
      const player = [video?.player, wrapper?.player, wrapper?.player_]
        .find(candidate => candidate && typeof candidate.textTracks === 'function');
      if (!player) return false;
      const track = Array.from(player.textTracks()).find(item => item.kind === 'captions' && item.language === 'es');
      if (!track) return false;
      track.mode = 'showing';
      if (video.readyState >= 2 && video.currentTime < 1) video.currentTime = 1;
      return track.mode === 'showing' && !!(track.cues && track.cues.length)
        && !!(track.activeCues && track.activeCues.length);
    })()`);
    const captions = await evaluate(`(() => {
      const video = document.querySelector('#webcams video');
      const wrapper = video?.closest('.video-js') || document.querySelector('.video-js');
      const player = [video?.player, wrapper?.player, wrapper?.player_]
        .find(candidate => candidate && typeof candidate.textTracks === 'function');
      const track = player ? Array.from(player.textTracks()).find(item => item.kind === 'captions' && item.language === 'es') : null;
      const display = document.querySelector('.vjs-text-track-display');
      const cueNode = display?.querySelector('.vjs-text-track-cue');
      return {
        text: Array.from(track?.cues || []).map(cue => cue.text).join(' '),
        rendered: cueNode?.textContent || '',
        active: !!(track?.activeCues && track.activeCues.length),
        display: !!display,
        injected: window.__sh06_xss,
        images: display ? display.querySelectorAll('img,script,iframe,object,embed,svg,video,audio').length : -1,
        handlers: display ? [...display.querySelectorAll('*')].reduce((count, node) => count
          + [...node.attributes].filter(attribute => attribute.name.startsWith('on')).length, 0) : -1,
      };
    })()`);
    if (captions.injected !== undefined || captions.images !== 0 || captions.handlers !== 0
        || !captions.display || !captions.active || !captions.rendered.includes('Synthetic captions')
        || !captions.text.includes('Synthetic captions') || !captions.text.includes('<img')) {
      throw new Error('Caption safety check failed: ' + JSON.stringify(captions));
    }
    const presentation = await evaluate("document.querySelector('#presentation') ? getComputedStyle(document.querySelector('#presentation')).display : 'missing'");
    if (presentation === 'none') throw new Error('Recording style escaped the sanitizer');
    report.checks.push('malicious notes/chat sanitized, poll text escaped, caption cue inert, UI remains visible');
  }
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
  if (options['probe-trusted-types']) {
    report.trustedTypes = await evaluate(`(() => {
      const violations = (globalThis.__ttViolations || []).map(item => ({...item,
        source: item.source ? String(item.source).split('access=')[0] : item.source}));
      return {supported: !!window.trustedTypes, injected: ${trustedTypesInjected},
        enforced: violations.some(item => /Trusted/i.test(item.directive)), violations};
    })()`);
  }
  report.passed = report.exceptions.length === 0 && report.externalRequests === 0 && report.failedResources.length === 0
    && report.loadingFailures.length === 0 && report.securityErrors === 0;
} catch (error) {
  if (options['probe-trusted-types']) {
    const violations = report.securityMessages.filter(message => message.includes('Trusted')).map(redact);
    report.trustedTypes = {
      supported: null,
      injected: trustedTypesInjected,
      enforced: violations.length > 0,
      violations,
    };
  }
  report.failure = redact(error.message);
} finally {
  socket?.close();
  chrome?.kill('SIGTERM');
  server?.kill('SIGINT');
  await writeFile(reportPath, JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify(report, null, 2));
  process.exitCode = report.passed ? 0 : 1;
}
