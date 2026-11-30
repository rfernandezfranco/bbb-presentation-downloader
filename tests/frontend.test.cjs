const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const resources = path.join(__dirname, '..', 'bbb_presentation_downloader', 'resources');

async function interfaceContext(options = {}) {
  const elements = new Map();
  const intervals = new Map();
  let closeCalls = 0;
  let resolveQuit;
  const tabs = [];
  function element(id) {
    if (!elements.has(id)) elements.set(id, {textContent: '', hidden: false, disabled: false,
      value: '', handlers: {}, children: [], addEventListener(name, handler) {this.handlers[name] = handler;},
      replaceChildren(...children) {this.children = children;}, append(...children) {this.children.push(...children);},
      setAttribute(name, value) {this[name] = value;}});
    return elements.get(id);
  }
  const controls = ['quit', 'download-button', 'recording-url', 'open-folder'].map(element);
  const windowEvents = {};
  const window = {close() {closeCalls++; if (options.blockClose) throw new Error('Browser blocked close');},
    open() {const tab = {location: {}}; tabs.push(tab); return tab;},
    addEventListener(name, handler) {windowEvents[name] = handler;}};
  const context = vm.createContext({window, URL, navigator: {languages: options.languages || ['en-US'], language: (options.languages || ['en-US'])[0]},
    document: {getElementById: element, createElement: () => element(Symbol()),
      querySelectorAll: selector => selector === 'button,input' ? controls : [], documentElement: {}},
    setInterval(callback) {intervals.set(1, callback); return 1;},
    clearInterval(id) {intervals.delete(id);},
    fetch: async route => {
      if (route === '/api/quit') {
        if (options.rejectQuit) return {ok: false, json: async () => ({error: 'Still downloading', error_key: 'waitBeforeExit'})};
        return new Promise(resolve => {resolveQuit = () => resolve({ok: true, json: async () => ({ok: true})});});
      }
      const data = route === '/api/session' ? {token: 'synthetic', folder: '/downloads'}
        : route === '/api/play' ? {url: 'http://127.0.0.1:54321/'}
        : route === '/api/status' ? (options.status || {state: 'idle', message: 'Ready'}) : {recordings: options.recordings || []};
      return {ok: true, json: async () => data};
    },
  });
  vm.runInContext(fs.readFileSync(path.join(resources, 'i18n.js'), 'utf8'), context);
  vm.runInContext(fs.readFileSync(path.join(resources, 'app.js'), 'utf8'), context);
  await new Promise(setImmediate);
  return {element, controls, intervals, tabs, closeCalls: () => closeCalls, finishQuit: () => resolveQuit(),
    quit: () => element('quit').handlers.click(), async changeLanguage(languages) {
      context.navigator.languages = languages;
      context.navigator.language = languages[0];
      windowEvents.languagechange();
      await new Promise(setImmediate);
    }};
}

test('Exit app waits for shutdown confirmation before closing its tab', async () => {
  const app = await interfaceContext();
  const queuedPoll = app.intervals.get(1);
  const pending = app.quit();
  await new Promise(setImmediate);
  assert.equal(app.closeCalls(), 0);
  app.finishQuit();
  await pending;
  assert.equal(app.closeCalls(), 1);
  assert.equal(app.intervals.size, 0);
  assert.ok(app.controls.every(control => control.disabled));
  await queuedPoll();
  assert.ok(app.controls.every(control => control.disabled));
});

test('a rejected exit leaves the tab open and keeps polling', async () => {
  const app = await interfaceContext({rejectQuit: true});
  await app.quit();
  assert.equal(app.closeCalls(), 0);
  assert.equal(app.intervals.size, 1);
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
  assert.equal(app.intervals.size, 0);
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
    assert.equal(new URL(app.tabs[0].location.href).searchParams.get('locale'), expected);
    assert.equal(app.tabs[0].opener, null);
  }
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
