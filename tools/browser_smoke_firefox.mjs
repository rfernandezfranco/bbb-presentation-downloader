// Firefox WebDriver smoke for a generated browser fixture.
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
  throw new Error('Usage: node tools/browser_smoke_firefox.mjs --archive DIR --profile NEW_DIR --output REPORT.json [--python python3.11]');
}
const root = path.resolve(options.archive);
const profile = path.resolve(options.profile);
const reportPath = path.resolve(options.output);
for (const target of [profile, reportPath]) {
  if (target === root || target.startsWith(root + path.sep)) throw new Error('Audit artifacts must be outside the archive');
}
await mkdir(profile, { recursive: false });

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

let server, driver, sessionId, endpoint;
let redact = value => String(value);
const report = { checks: [], exceptions: [], externalRequests: 0, passed: false };
try {
  server = spawn(options.python || 'python3.11', ['-B', path.join(root, 'play.py'), '--no-browser'], { cwd: profile });
  const accessLine = await waitForOutput(server, /Local access file: ([^\r\n]+)/);
  const accessHtml = await readFile(accessLine[1].trim(), 'utf8');
  const accessMatch = accessHtml.match(/content="0;url=([^"]+)"/);
  if (!accessMatch) throw new Error('No access URL in playback access file');
  const url = accessMatch[1].replaceAll('&amp;', '&');
  const origin = new URL(url).origin;
  const capability = new URL(url).hash.match(/^#access=([A-Za-z0-9_-]{43})$/)?.[1];
  if (!capability) throw new Error('Playback access URL is missing a capability');
  redact = value => String(value).split(capability).join('[redacted]');

  driver = spawn('geckodriver', ['--port', '0'], { stdio: ['ignore', 'pipe', 'pipe'] });
  const driverLine = await waitForOutput(driver, /Listening on 127\.0\.0\.1:(\d+)/);
  endpoint = 'http://127.0.0.1:' + driverLine[1];
  const webdriver = async (method, route, body) => {
    const response = await fetch(endpoint + route, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.value?.error) throw new Error((data.value?.message || 'WebDriver request failed'));
    return data.value;
  };
  const created = await webdriver('POST', '/session', {
    capabilities: { alwaysMatch: {
      browserName: 'firefox',
      pageLoadStrategy: 'eager',
      'moz:firefoxOptions': { args: ['-headless'], prefs: {
        'app.update.enabled': false, 'browser.safebrowsing.downloads.enabled': false,
        'browser.safebrowsing.malware.enabled': false, 'datareporting.healthreport.uploadEnabled': false,
        'network.captive-portal-service.enabled': false, 'toolkit.telemetry.enabled': false,
      } },
    } },
  });
  sessionId = created.sessionId;
  report.browser = created.capabilities?.browserVersion || 'unknown';
  const execute = async script => webdriver('POST', '/session/' + sessionId + '/execute/sync', { script: 'return (' + script + ');', args: [] });
  const until = async script => {
    const end = Date.now() + 20000;
    while (Date.now() < end) {
      if (await execute(script)) return;
      await delay(200);
    }
    throw new Error('Firefox page did not reach the expected state');
  };
  await webdriver('POST', '/session/' + sessionId + '/window/rect', { width: 1366, height: 900 });
  await webdriver('POST', '/session/' + sessionId + '/url', { url });
  await until("(() => {const v=document.querySelector('#webcams video'); return !!v && !!v.closest('.video-js')})()");
  const mediaReady = await execute("(() => {const v=document.querySelector('#webcams video'); return v ? v.readyState : -1})()");
  report.mediaReady = mediaReady;
  report.checks.push('Firefox loaded the standalone player');

  await until("(() => {const p=[...document.querySelectorAll('#chat .poll-question')]; return p.length>0})()");
  const poll = await execute(`(() => {
    const nodes = [...document.querySelectorAll('#chat .poll-question')];
    const text = nodes.map(node => node.textContent).join(' ');
    const unsafe = nodes.reduce((n, node) => n + node.querySelectorAll('img,script,style,iframe,object,embed,svg,video,audio').length
      + [...node.querySelectorAll('*')].reduce((m, child) => m + [...child.attributes]
        .filter(attribute => attribute.name.startsWith('on')).length, 0), 0);
    return {text, unsafe, injected: window.__sh06_xss};
  })()`);
  if (!poll.text.includes('Synthetic poll <img') || poll.unsafe || poll.injected !== undefined && poll.injected !== null) {
    throw new Error('Poll escaping check failed: ' + JSON.stringify(poll));
  }
  report.checks.push('poll rendered as escaped text');

  await until(`(() => {
    const video = document.querySelector('#webcams video');
    const wrapper = video?.closest('.video-js');
    const player = [video?.player, wrapper?.player].find(p => p && typeof p.textTracks === 'function');
    if (!player) return false;
    const track = Array.from(player.textTracks()).find(t => t.kind === 'captions' && t.language === 'es');
    if (!track) return false;
    track.mode = 'showing';
    if (video.readyState >= 2 && video.currentTime < 1) video.currentTime = 1;
    return track.mode === 'showing' && !!track.activeCues && track.activeCues.length > 0;
  })()`);
  const captions = await execute(`(() => {
    const video = document.querySelector('#webcams video');
    const wrapper = video?.closest('.video-js');
    const player = [video?.player, wrapper?.player].find(p => p && typeof p.textTracks === 'function');
    const track = Array.from(player.textTracks()).find(t => t.kind === 'captions' && t.language === 'es');
    const display = document.querySelector('.vjs-text-track-display');
    const cue = display?.querySelector('.vjs-text-track-cue');
    return {
      active: !!track.activeCues && track.activeCues.length > 0,
      text: Array.from(track?.cues || []).map(item => item.text).join(' '),
      rendered: cue?.textContent || '', display: !!display,
      injected: window.__sh06_xss,
      images: display ? display.querySelectorAll('img,script,iframe,object,embed,svg,video,audio').length : -1,
      handlers: display ? [...display.querySelectorAll('*')].reduce((n, node) => n
        + [...node.attributes].filter(a => a.name.startsWith('on')).length, 0) : -1,
    };
  })()`);
  if (!captions.active || !captions.display || !captions.rendered.includes('Synthetic captions')
      || !captions.text.includes('Synthetic captions') || !captions.text.includes('<img')
      || captions.images !== 0 || captions.handlers !== 0
      || captions.injected !== undefined && captions.injected !== null) {
    throw new Error('Caption safety check failed: ' + JSON.stringify(captions));
  }
  report.checks.push('caption cue rendered inert');

  const resources = await execute(`performance.getEntriesByType('resource').map(e => e.name)`);
  const external = resources.filter(value => {
    try {
      const parsed = new URL(value);
      return !(parsed.protocol === 'data:' || parsed.protocol === 'blob:' || parsed.protocol === 'about:'
        || parsed.origin === origin);
    } catch (_) { return false; }
  });
  report.externalRequests = external.length;
  if (external.length) throw new Error('External requests detected: ' + JSON.stringify(external));
  const presentation = await execute("document.querySelector('#presentation') ? getComputedStyle(document.querySelector('#presentation')).display : 'missing'");
  if (presentation === 'none' || presentation === 'missing') throw new Error('Presentation is not visible');
  report.checks.push('presentation visible');
  report.passed = true;
} catch (error) {
  report.failure = redact(error.message);
} finally {
  if (sessionId) {
    await fetch(endpoint + '/session/' + sessionId, { method: 'DELETE' }).catch(() => {});
  }
  driver?.kill('SIGTERM');
  server?.kill('SIGINT');
  await writeFile(reportPath, JSON.stringify(report, null, 2) + '\n');
}
process.exit(report.passed ? 0 : 1);
