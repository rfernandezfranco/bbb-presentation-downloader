const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const resources = path.join(__dirname, '..', 'bbb_presentation_downloader', 'resources');

async function interfaceContext(options = {}) {
  const elements = new Map();
  const timers = new Map();
  const requests = [];
  const requestOptions = [];
  const storage = new Map(Object.entries(options.storage || {}));
  let now = 0, timerId = 0;
  let statusBarrier = null;
  let releaseStatus;
  let libraryBarrier = null;
  let releaseLibrary;
  if (options.deferInitialStatus) statusBarrier = new Promise(resolve => {releaseStatus = resolve;});
  let closeCalls = 0;
  let resolveQuit;
  const tabs = [];
  const confirmations = [];
  function element(id) {
    if (!elements.has(id)) elements.set(id, {textContent: '', hidden: false, disabled: false,
      value: '', handlers: {}, children: [], addEventListener(name, handler) {this.handlers[name] = handler;},
      replaceChildren(...children) {this.children = children;}, append(...children) {this.children.push(...children);},
      setAttribute(name, value) {this[name] = value;}});
    return elements.get(id);
  }
  const controls = ['quit', 'download-button', 'recording-url', 'open-folder', 'import-button', 'import-file'].map(element);
  const windowEvents = {};
  const documentEvents = {};
  const window = {close() {closeCalls++; if (options.blockClose) throw new Error('Browser blocked close');},
    confirm(message) {confirmations.push(message); return options.approveNetwork !== false;},
    location: {hash: options.hash === undefined ? '#access=' + 'S'.repeat(43) : options.hash, pathname: '/', search: ''},
    sessionStorage: {getItem(key) {return storage.get(key) || null;}, setItem(key, value) {storage.set(key, value);},
      removeItem(key) {storage.delete(key);}},
    history: {replaceState() {window.location.hash = '';}},
    open() {const tab = {location: {}}; tabs.push(tab); return tab;},
    addEventListener(name, handler) {windowEvents[name] = handler;}};
  const context = vm.createContext({window, URL, AbortController, navigator: {languages: options.languages || ['en-US'], language: (options.languages || ['en-US'])[0]},
    document: {getElementById: element, createElement: () => element(Symbol()), hidden: false,
      addEventListener(name, handler) {documentEvents[name] = handler;},
      querySelectorAll: selector => selector === 'button,input'
        ? controls.concat(element('recordings').children.flatMap(card => card.children[2].children)) : [], documentElement: {}},
    setTimeout(callback, delay) {const id = ++timerId; timers.set(id, {callback, due: now + delay}); return id;},
    clearTimeout(id) {timers.delete(id);},
    setInterval(callback, delay) {const id = ++timerId; timers.set(id, {callback, due: now + delay, repeat: delay}); return id;},
    clearInterval(id) {timers.delete(id);},
    fetch: async (route, init) => {
      requests.push(route);
      requestOptions.push(init);
      if (route === '/api/download' && options.networkConsent && !JSON.parse(init.body).approved_origin) {
        return {ok: false, json: async () => ({error_key: 'networkConsentRequired', error_params: {
          origin: 'http://bbb.internal:8080', reason: 'networkBoth'}})};
      }
      if (route === '/api/status') {
        if (statusBarrier) {const pending = statusBarrier; statusBarrier = null; await pending;}
        if (options.failStatus) throw Error('Connection lost');
      }
      if (route === '/api/cancel') options.status = {...options.status, cancel_requested: true, message_key: 'cancelling'};
      if (route === '/api/library' && libraryBarrier) {const pending = libraryBarrier; libraryBarrier = null; await pending;}
      if (route === '/api/quit') {
        if (options.rejectQuit) return {ok: false, json: async () => ({error: 'Still downloading', error_key: 'waitBeforeExit'})};
        return new Promise(resolve => {resolveQuit = () => resolve({ok: true, json: async () => ({ok: true})});});
      }
      const data = route === '/api/session' ? {folder: '/downloads'}
        : route === '/api/play' ? {url: 'http://127.0.0.1:54321/#access=' + 'P'.repeat(43)}
        : route === '/api/import' ? (options.status || {state: 'running', job_id: 'a'.repeat(32), message_key: 'importingPackage'})
        : ['/api/download', '/api/export', '/api/cancel'].includes(route) ? (options.status || {job_id: 'a'.repeat(32)})
        : route === '/api/status' ? (options.status || {state: 'idle', message: 'Ready'}) : {recordings: options.recordings || []};
      return {ok: true, json: async () => data};
    },
  });
  vm.runInContext(fs.readFileSync(path.join(resources, 'i18n.js'), 'utf8'), context);
  vm.runInContext(fs.readFileSync(path.join(resources, 'app.js'), 'utf8'), context);
  await new Promise(setImmediate);
  return {element, controls, timers, tabs, requests, requestOptions, storage, window, confirmations,
    closeCalls: () => closeCalls, finishQuit: () => resolveQuit(),
    deferNextStatus() {statusBarrier = new Promise(resolve => {releaseStatus = resolve;});},
    async releaseStatus() {releaseStatus(); await new Promise(setImmediate);},
    deferNextLibrary() {libraryBarrier = new Promise(resolve => {releaseLibrary = resolve;});},
    async releaseLibrary() {releaseLibrary(); await new Promise(setImmediate);},
    setStatus(state) {options.status = typeof state === 'string' ? {state} : state;},
    failStatus(value) {options.failStatus = value;},
    async advance(milliseconds) {
      const end = now + milliseconds;
      while (true) {
        const next = [...timers.entries()].filter(([, timer]) => timer.due <= end).sort((a, b) => a[1].due - b[1].due)[0];
        if (!next) break;
        const [id, timer] = next;
        now = timer.due;
        timers.delete(id);
        if (timer.repeat) timers.set(id, {...timer, due: now + timer.repeat});
        timer.callback();
        await new Promise(setImmediate);
      }
      now = end;
    },
    async focus() {windowEvents.focus?.(); await new Promise(setImmediate);},
    async setHidden(hidden) {context.document.hidden = hidden; documentEvents.visibilitychange?.(); await new Promise(setImmediate);},
    async submit() {await element('download-form').handlers.submit({preventDefault() {}});},
    async submitImport() {await element('import-form').handlers.submit({preventDefault() {}});},
    quit: () => element('quit').handlers.click(), async changeLanguage(languages) {
      context.navigator.languages = languages;
      context.navigator.language = languages[0];
      windowEvents.languagechange();
      await new Promise(setImmediate);
    }};
}

test('cancel targets the displayed job and stays disabled until worker acknowledges it', async () => {
  const app = await interfaceContext({status: {state: 'running', job_id: 'a'.repeat(32)}});
  app.element('recording-url').value = 'https://bbb.test/presentation/example';
  assert.equal(app.element('cancel-job').hidden, false);
  await app.element('cancel-job').handlers.click();
  assert.equal(app.element('cancel-job').disabled, true);
  const index = app.requests.indexOf('/api/cancel');
  assert.deepEqual(JSON.parse(app.requestOptions[index].body), {job_id: 'a'.repeat(32)});
  assert.equal(app.element('recording-url').value, 'https://bbb.test/presentation/example');
  app.setStatus({state: 'cancelled', job_id: 'a'.repeat(32), message_key: 'operationCancelled'});
  await app.focus();
  assert.equal(app.element('cancel-job').hidden, true);
  assert.equal(app.element('download-button').disabled, false);
  assert.match(app.element('job-message').textContent, /preserved/i);
});

test('larger limits require confirmation for one owned job and never persist', async () => {
  for (const language of ['en', 'es', 'pt']) {
    const app = await interfaceContext({languages: [language], status: {state: 'idle', job_id: 'a'.repeat(32)}});
    app.element('recording-url').value = 'https://bbb.test/presentation/example';
    await app.submit();
    app.setStatus({state: 'error', job_id: 'a'.repeat(32), can_extend: true, message_key: 'limitBytes'});
    await app.focus();
    assert.equal(app.element('retry-larger').hidden, false);
    await app.element('retry-larger').handlers.click();
    assert.equal(app.confirmations.length, 1);
    assert.match(app.confirmations[0], /128 GiB/);
    let posts = app.requestOptions.filter(init => init.method === 'POST').map(init => JSON.parse(init.body));
    assert.equal(posts.at(-1).extended_limits, true);
    await app.submit();
    posts = app.requestOptions.filter(init => init.method === 'POST').map(init => JSON.parse(init.body));
    assert.ok(!posts.at(-1).extended_limits);
    app.setStatus({state: 'error', job_id: 'b'.repeat(32), can_extend: true, message_key: 'limitBytes'});
    await app.focus();
    assert.equal(app.element('retry-larger').hidden, true);
  }
});

test('declining larger limits sends no retry', async () => {
  const app = await interfaceContext({approveNetwork: false, status: {state: 'idle', job_id: 'a'.repeat(32)}});
  await app.submit();
  app.setStatus({state: 'error', job_id: 'a'.repeat(32), can_extend: true, message_key: 'limitResources'});
  await app.focus();
  const before = app.requests.filter(route => route === '/api/download').length;
  await app.element('retry-larger').handlers.click();
  assert.equal(app.requests.filter(route => route === '/api/download').length, before);
});

test('internal or HTTP origins need localized approval for this download only', async () => {
  for (const languages of [['en'], ['es'], ['pt']]) {
    const app = await interfaceContext({networkConsent: true, languages});
    app.element('recording-url').value = 'http://bbb.internal:8080/presentation/example';
    await app.submit();
    assert.equal(app.confirmations.length, 1);
    assert.match(app.confirmations[0], /http:\/\/bbb.internal:8080/);
    const posts = app.requestOptions.filter(init => init.method === 'POST').map(init => JSON.parse(init.body));
    assert.equal(posts.length, 2);
    assert.equal(posts[1].approved_origin, 'http://bbb.internal:8080');
    assert.equal(posts[1].approved_reason, 'networkBoth');
    await app.submit();
    assert.equal(app.confirmations.length, 2);
  }
});

test('declining origin approval never starts a second request', async () => {
  const app = await interfaceContext({networkConsent: true, approveNetwork: false});
  await app.submit();
  assert.equal(app.confirmations.length, 1);
  assert.equal(app.requests.filter(route => route === '/api/download').length, 1);
  assert.match(app.element('notice').textContent, /cancel/i);
});

test('launch capability is removed from history and authenticates every API read and write', async () => {
  const app = await interfaceContext();
  assert.equal(app.window.location.hash, '');
  assert.equal(app.storage.get('bbb-access'), 'S'.repeat(43));
  await app.submit();
  assert.ok(app.requestOptions.every(init => init.headers['X-BBB-Token'] === 'S'.repeat(43)));
  assert.ok(app.requests.includes('/api/download'));
  const pending = app.quit();
  app.finishQuit();
  await pending;
  assert.equal(app.storage.has('bbb-access'), false);
});

test('refresh restores the tab credential and a missing or malformed capability sends no API calls', async () => {
  const refreshed = await interfaceContext({hash: '', storage: {'bbb-access': 'S'.repeat(43)}});
  assert.ok(refreshed.requests.includes('/api/library'));
  for (const hash of ['', '#access=bad', '#access=' + 'S'.repeat(43) + '&extra=1']) {
    const app = await interfaceContext({hash});
    assert.deepEqual(app.requests, []);
    assert.match(app.element('notice').textContent, /reopen/i);
  }
});

test('Exit app waits for shutdown confirmation before closing its tab', async () => {
  const app = await interfaceContext();
  const queuedPoll = app.timers.values().next().value.callback;
  const pending = app.quit();
  await new Promise(setImmediate);
  assert.equal(app.closeCalls(), 0);
  app.finishQuit();
  await pending;
  assert.equal(app.closeCalls(), 1);
  assert.equal(app.timers.size, 0);
  assert.ok(app.controls.every(control => control.disabled));
  await queuedPoll();
  assert.ok(app.controls.every(control => control.disabled));
});

test('a rejected exit leaves the tab open and keeps polling', async () => {
  const app = await interfaceContext({rejectQuit: true});
  await app.quit();
  assert.equal(app.closeCalls(), 0);
  assert.equal(app.timers.size, 1);
  assert.equal(app.element('quit').disabled, false);
  assert.equal(app.element('notice').textContent, 'Please wait for the current operation to finish before exiting.');
});

test('blocked tab closure leaves a readable message and disabled controls', async () => {
  const app = await interfaceContext({blockClose: true});
  const pending = app.quit();
  await new Promise(setImmediate);
  app.finishQuit();
  await pending;
  assert.equal(app.closeCalls(), 1);
  assert.equal(app.timers.size, 0);
  assert.match(app.element('notice').textContent, /close this (window|tab)/);
  assert.ok(app.controls.every(control => control.disabled));
});

test('the interface translates API status keys and reacts to browser language changes', async () => {
  const app = await interfaceContext({languages: ['es-UY']});
  assert.equal(app.element('job-message').textContent, 'Todo listo para guardar una grabación.');
  await app.changeLanguage(['pt-PT']);
  assert.equal(app.element('job-message').textContent, 'Tudo pronto para salvar uma gravação.');
  await app.changeLanguage(['fr-FR']);
  assert.equal(app.element('job-message').textContent, 'Ready to save a recording.');
});

test('download states expose progress semantics and keep busy controls unavailable', async () => {
  for (const state of ['running', 'done', 'incomplete', 'error']) {
    const app = await interfaceContext({status: {state}});
    assert.equal(app.element('progress-panel')['data-state'], state);
    assert.equal(app.element('progress-panel').hidden, false);
    assert.equal(app.element('progress').hidden, state !== 'running');
    assert.equal(app.element('quit').disabled, state === 'running');
    assert.equal(app.element('download-button').disabled, state === 'running');
  }
});

test('API errors use the detected language and original diagnostics remain readable', async () => {
  const app = await interfaceContext({languages: ['pt-BR'], rejectQuit: true});
  await app.quit();
  assert.equal(app.element('notice').textContent, 'Aguarde a conclusão da operação atual antes de sair.');
  await app.changeLanguage(['es-UY']);
  assert.equal(app.element('notice').textContent, 'Esperá a que termine la operación actual antes de salir.');
  const incomplete = await interfaceContext({languages: ['es'], status: {state: 'incomplete',
    message_key: 'downloadIncomplete', message: 'Legacy English message', issues: ['Original diagnostic']}});
  assert.equal(incomplete.element('job-message').textContent, 'No se pudieron guardar algunos recursos. Pegá el mismo enlace para reintentar.');
  assert.equal(incomplete.element('issues').children[0].textContent, 'Original diagnostic');
});

test('Watch passes the selected language to the official player without translating recording titles', async () => {
  for (const [languages, expected] of [[['pt-BR'], 'pt'], [['es-UY'], 'es'], [['fr'], 'en']]) {
    const app = await interfaceContext({languages, recordings: [{id: 'fixture', title: 'Original lesson title', complete: true}]});
    const card = app.element('recordings').children[0];
    assert.equal(card.children[1].children[0].textContent, 'Original lesson title');
    await card.children[2].children[0].handlers.click();
    const playback = new URL(app.tabs[0].location.href);
    assert.equal(playback.searchParams.get('locale'), expected);
    assert.equal(playback.hash, '#access=' + 'P'.repeat(43));
    assert.equal(app.tabs[0].opener, null);
  }
});

test('data-only recordings are labeled and cannot be exported from the library', async () => {
  const app = await interfaceContext({recordings: [{id: 'fixture', title: 'Data recording', complete: true, data_only: true}]});
  const card = app.element('recordings').children[0];
  assert.equal(card.children[1].children[2].textContent, 'Data-only recording · This application is required to watch');
  const zipButton = card.children[2].children[1];
  assert.equal(zipButton.disabled, true);
  assert.equal(zipButton.title, 'Data-only recordings cannot be exported from this screen yet.');
});

test('library shows localized conference date, time, and playback duration without replacing titles', async () => {
  for (const [language, startLabel, durationLabel] of [['en', 'Started', 'Duration'], ['es', 'Inicio', 'Duración'], ['pt', 'Início', 'Duração']]) {
    const app = await interfaceContext({languages: [language], recordings: [{id: 'fixture', title: 'Same room', complete: true,
      started_at: '2022-11-15T11:30:41.427+00:00', duration_ms: 6797617, created_at: '2026-11-30T00:00:00Z'}]});
    const info = app.element('recordings').children[0].children[1];
    assert.equal(info.children[0].textContent, 'Same room');
    const timing = info.children.find(child => child.className === 'recording-timing');
    assert.ok(timing, 'timing is visible below the original title');
    assert.ok(timing.children[0].textContent.startsWith(startLabel + ': '));
    assert.match(timing.children[0].textContent, /2022/);
    assert.doesNotMatch(timing.children[0].textContent, /2026/);
    assert.equal(timing.children[1].textContent, durationLabel + ': 1:53:17');
    await app.changeLanguage(['es']);
    assert.equal(app.element('recordings').children[0].children[1].children.find(child => child.className === 'recording-timing').children[1].textContent, 'Duración: 1:53:17');
  }
});

test('missing or malformed timing stays readable and zero duration remains valid', async () => {
  for (const item of [{}, {started_at: 'invalid', duration_ms: -1}, {started_at: null, duration_ms: '10'}]) {
    const app = await interfaceContext({recordings: [{id: 'fixture', title: 'Room', complete: true, ...item}]});
    const timing = app.element('recordings').children[0].children[1].children.find(child => child.className === 'recording-timing');
    assert.equal(timing.children[0].textContent, 'Date unavailable');
    assert.equal(timing.children[1].textContent, 'Duration unavailable');
  }
  const app = await interfaceContext({recordings: [{id: 'fixture', title: 'Room', complete: true, duration_ms: 0}]});
  const timing = app.element('recordings').children[0].children[1].children.find(child => child.className === 'recording-timing');
  assert.equal(timing.children[1].textContent, 'Duration: 0:00');
});

const statusCount = app => app.requests.filter(route => route === '/api/status').length;

test('idle status checks are spaced 15 seconds apart and user operations refresh immediately', async () => {
  const app = await interfaceContext();
  assert.equal(statusCount(app), 1);
  await app.advance(14999);
  assert.equal(statusCount(app), 1);
  await app.advance(1);
  assert.equal(statusCount(app), 2);
  app.setStatus('running');
  await app.submit();
  assert.equal(statusCount(app), 3);
  assert.equal(app.element('download-button').disabled, true);
  await app.advance(1000);
  assert.equal(statusCount(app), 4);
  app.setStatus('done');
  await app.advance(1000);
  assert.equal(app.element('download-button').disabled, false);
  const afterDone = statusCount(app);
  await app.advance(14999);
  assert.equal(statusCount(app), afterDone);
});

test('slow status requests do not overlap and a submitted job gets a fresh response', async () => {
  const app = await interfaceContext({status: {state: 'running'}});
  app.deferNextStatus();
  await app.advance(1000);
  assert.equal(statusCount(app), 2);
  await app.advance(5000);
  await app.focus();
  assert.equal(statusCount(app), 2);
  const submission = app.submit();
  await new Promise(setImmediate);
  assert.equal(statusCount(app), 2);
  await app.releaseStatus();
  await submission;
  assert.equal(statusCount(app), 3);
  assert.equal(app.timers.size, 1);
});

test('hidden tabs stop polling and resume immediately when shown, without duplicate focus requests', async () => {
  const app = await interfaceContext({status: {state: 'running'}});
  await app.setHidden(true);
  await app.advance(60000);
  assert.equal(statusCount(app), 1);
  assert.equal(app.timers.size, 0);
  await app.setHidden(false);
  assert.equal(statusCount(app), 2);
  await app.advance(1000);
  assert.equal(statusCount(app), 3);
  app.deferNextStatus();
  await app.focus();
  await app.focus();
  assert.equal(statusCount(app), 4);
  await app.releaseStatus();
  assert.equal(app.timers.size, 1);
});

test('failed status requests back off and return to normal cadence after recovery', async () => {
  const app = await interfaceContext({status: {state: 'running'}});
  app.failStatus(true);
  await app.advance(1000);
  assert.equal(statusCount(app), 2);
  await app.advance(1999);
  assert.equal(statusCount(app), 2);
  await app.advance(1);
  assert.equal(statusCount(app), 3);
  await app.advance(3999);
  assert.equal(statusCount(app), 3);
  app.failStatus(false);
  await app.advance(1);
  assert.equal(statusCount(app), 4);
  await app.advance(1000);
  assert.equal(statusCount(app), 5);
});

test('a late library response cannot restore enabled actions after shutdown', async () => {
  const app = await interfaceContext({recordings: [{id: 'fixture', title: 'Room', complete: true}]});
  const card = app.element('recordings').children[0];
  app.deferNextLibrary();
  app.setStatus('done');
  await app.advance(15000);
  const pending = app.quit();
  await new Promise(setImmediate);
  app.finishQuit();
  await pending;
  await app.releaseLibrary();
  assert.equal(app.element('recordings').children[0], card);
  assert.ok(card.children[2].children.every(button => button.disabled));
  assert.equal(app.timers.size, 0);
  await app.focus();
  await app.setHidden(false);
  assert.equal(app.timers.size, 0);
});

test('privacy guidance is disclosed and ZIP actions reference the metadata warning', async () => {
  const html = fs.readFileSync(path.join(resources, 'app.html'), 'utf8');
  assert.match(html, /<details id="privacy-panel"/);
  assert.match(html, /<summary data-i18n="privacyHeading"/);
  assert.match(html, /id="privacy-export-hint"/);
  assert.match(html, /data-i18n="privacyExportHint"/);
  assert.ok(html.indexOf('id="privacy-export-hint"') < html.indexOf('<details id="privacy-panel"'));
  const hintTag = html.match(/<p id="privacy-export-hint"[^>]*>/)[0];
  assert.ok(!hintTag.includes('hidden'));
  const app = await interfaceContext({recordings: [
    {id: 'a'.repeat(32), title: 'Privacy room', title_is_default: false, complete: true,
      started_at: '2026-01-01T12:00:00Z', duration_ms: 1000},
    {id: 'b'.repeat(32), title: 'Second room', title_is_default: false, complete: true,
      started_at: '2026-01-02T12:00:00Z', duration_ms: 2000},
  ]});
  const cards = app.element('recordings').children;
  assert.equal(cards.length, 2);
  for (const card of cards) {
    const zipButton = card.children[2].children[1];
    assert.equal(zipButton.textContent, 'Create ZIP');
    assert.equal(zipButton['aria-describedby'], 'privacy-export-hint');
  }
});

test('late bootstrap or language refresh failures preserve the shutdown message', async () => {
  for (const source of ['bootstrap', 'languagechange']) {
    const app = await interfaceContext({deferInitialStatus: source === 'bootstrap'});
    if (source === 'languagechange') {
      app.deferNextStatus();
      await app.changeLanguage(['es']);
    }
    const pending = app.quit();
    await new Promise(setImmediate);
    app.finishQuit();
    await pending;
    const closedMessage = app.element('notice').textContent;
    app.failStatus(true);
    await app.releaseStatus();
    assert.equal(app.element('notice').textContent, closedMessage);
    assert.equal(app.timers.size, 0);
  }
});

test('GUI import validates a selected ZIP and uses the raw authenticated endpoint', async () => {
  const app = await interfaceContext();
  await app.submitImport();
  assert.equal(app.requests.includes('/api/import'), false);
  assert.match(app.element('notice').textContent, /Choose a recording ZIP/);
  const file = {name: 'recording.zip', size: 20000, type: 'application/zip'};
  app.element('import-file').files = [file];
  await app.submitImport();
  const index = app.requests.indexOf('/api/import');
  assert.ok(index >= 0);
  assert.equal(app.requestOptions[index].method, 'POST');
  assert.equal(app.requestOptions[index].headers['X-BBB-Token'], 'S'.repeat(43));
  assert.equal(app.requestOptions[index].headers['Content-Type'], 'application/zip');
  assert.equal(app.requestOptions[index].body, file);
});

test('GUI import status is localized, refreshes the library, and clears the file on success', async () => {
  const app = await interfaceContext({status: {state: 'running', job_id: 'a'.repeat(32), message_key: 'importingPackage'}});
  const file = {name: 'recording.zip', size: 20000, type: 'application/zip'};
  app.element('import-file').files = [file];
  app.element('import-file').value = 'C:\\fakepath\\recording.zip';
  await app.submitImport();
  assert.equal(app.element('job-message').textContent, 'Validating the recording package...');
  app.setStatus({state: 'done', job_id: 'a'.repeat(32), message_key: 'importComplete'});
  await app.focus();
  assert.equal(app.element('job-message').textContent, 'The recording package is ready in your library.');
  assert.equal(app.element('import-file').value, '');
});

test('GUI import exposes an explicit authenticity warning and accessible file control', () => {
  const html = fs.readFileSync(path.join(resources, 'app.html'), 'utf8');
  assert.match(html, /<form id="import-form"/);
  assert.match(html, /<label for="import-file"/);
  assert.match(html, /id="import-file"[^>]*aria-describedby="import-hint"/);
  assert.match(html, /id="import-hint"[^>]*data-i18n="importHint"/);
  assert.match(html, /not verified/);
});
