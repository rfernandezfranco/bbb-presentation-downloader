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
  function element(id) {
    if (!elements.has(id)) elements.set(id, {textContent: '', hidden: false, disabled: false,
      value: '', handlers: {}, children: [], addEventListener(name, handler) {this.handlers[name] = handler;},
      replaceChildren(...children) {this.children = children;}, append(...children) {this.children.push(...children);},
      setAttribute(name, value) {this[name] = value;}});
    return elements.get(id);
  }
  const controls = ['quit', 'download-button', 'recording-url', 'open-folder'].map(element);
  const window = {close() {closeCalls++; if (options.blockClose) throw new Error('Browser blocked close');},
    addEventListener() {}};
  const context = vm.createContext({window, navigator: {languages: ['en-US'], language: 'en-US'},
    document: {getElementById: element, createElement: () => element(Symbol()),
      querySelectorAll: selector => selector === 'button,input' ? controls : [], documentElement: {}},
    setInterval(callback) {intervals.set(1, callback); return 1;},
    clearInterval(id) {intervals.delete(id);},
    fetch: async route => {
      if (route === '/api/quit') {
        if (options.rejectQuit) return {ok: false, json: async () => ({error: 'Still downloading'})};
        return new Promise(resolve => {resolveQuit = () => resolve({ok: true, json: async () => ({ok: true})});});
      }
      const data = route === '/api/session' ? {token: 'synthetic', folder: '/downloads'}
        : route === '/api/status' ? {state: 'idle', message: 'Ready'} : {recordings: []};
      return {ok: true, json: async () => data};
    },
  });
  vm.runInContext(fs.readFileSync(path.join(resources, 'app.js'), 'utf8'), context);
  await new Promise(setImmediate);
  return {element, controls, intervals, closeCalls: () => closeCalls, finishQuit: () => resolveQuit(),
    quit: () => element('quit').handlers.click()};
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
  assert.equal(app.element('notice').textContent, 'Still downloading');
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
