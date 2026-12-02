const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function load(languages, language) {
  const context = vm.createContext({window: {}, navigator: {languages, language}});
  vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'bbb_presentation_downloader/resources/i18n.js'), 'utf8'), context);
  return context.window.BBBI18n;
}

test('detects supported browser preferences and regional variants in order', () => {
  for (const [languages, language, expected] of [
    [['es-UY', 'en-US'], 'es-UY', 'es'], [['es-ES'], 'es-ES', 'es'],
    [['pt-BR'], 'pt-BR', 'pt'], [['pt-PT'], 'pt-PT', 'pt'],
    [['en-GB', 'es'], 'en-GB', 'en'], [['fr', 'es-AR'], 'fr', 'es'],
    [undefined, 'pt-BR', 'pt'], [[], 'es', 'es'],
    [['de-DE', 'fr'], 'de-DE', 'en'], [undefined, undefined, 'en'],
  ]) assert.equal(load(languages, language).language, expected);
});

test('all three languages cover the same messages and placeholders', () => {
  const i18n = load(['en'], 'en');
  const englishKeys = Object.keys(i18n.messages.en).sort();
  for (const language of ['es', 'pt']) {
    assert.deepEqual(Object.keys(i18n.messages[language]).sort(), englishKeys);
    for (const key of englishKeys) {
      assert.equal(typeof i18n.messages[language][key], 'string');
      assert.ok(i18n.messages[language][key].trim(), language + ': ' + key);
      const placeholders = text => [...text.matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort();
      assert.deepEqual(placeholders(i18n.messages[language][key]), placeholders(i18n.messages.en[key]));
    }
  }
});

test('privacy guidance is localized and referenced by the interface', () => {
  const keys = ['privacyHeading', 'privacyIntro', 'privacySensitive', 'privacyFolder',
    'privacyZipName', 'privacyIntegrity', 'privacySignature', 'privacyAuthenticity',
    'privacySender', 'privacyCleanup', 'privacyExportHint'];
  const i18n = load(['en'], 'en');
  for (const language of ['en', 'es', 'pt']) {
    for (const key of keys) {
      assert.equal(typeof i18n.messages[language][key], 'string', language + ': ' + key);
      assert.ok(i18n.messages[language][key].trim(), language + ': ' + key);
    }
  }
  const translated = ['privacyHeading', 'privacyIntro', 'privacySensitive', 'privacyFolder',
    'privacyZipName', 'privacyCleanup', 'privacyExportHint'];
  for (const language of ['es', 'pt']) {
    for (const key of translated) {
      assert.notEqual(i18n.messages[language][key], i18n.messages.en[key], language + ': ' + key);
    }
  }
  const html = fs.readFileSync(path.join(__dirname, '..', 'bbb_presentation_downloader', 'resources', 'app.html'), 'utf8');
  for (const key of keys) assert.ok(html.includes('data-i18n="' + key + '"'), key);
});

test('playback busy errors are localized', () => {
  const i18n = load(['en'], 'en');
  for (const language of ['en', 'es', 'pt']) {
    assert.equal(typeof i18n.messages[language].playbackBusy, 'string');
    assert.ok(i18n.messages[language].playbackBusy.trim(), language);
    assert.equal(typeof i18n.messages[language].playbackLimit, 'string');
    assert.ok(i18n.messages[language].playbackLimit.trim(), language);
    assert.equal(typeof i18n.messages[language].unsupportedContract, 'string');
    assert.ok(i18n.messages[language].unsupportedContract.trim(), language);
    assert.equal(typeof i18n.messages[language].dataOnlyCaption, 'string');
    assert.ok(i18n.messages[language].dataOnlyCaption.trim(), language);
    assert.equal(typeof i18n.messages[language].dataOnlyZipUnavailable, 'string');
    assert.ok(i18n.messages[language].dataOnlyZipUnavailable.trim(), language);
    assert.equal(typeof i18n.messages[language].dataOnlyExport, 'string');
    assert.ok(i18n.messages[language].dataOnlyExport.trim(), language);
  }
});

test('translates dynamic messages and keeps inserted filenames as plain strings', () => {
  assert.equal(load(['es-UY'], 'es-UY').t('downloadComplete'), 'Tu grabación está lista para reproducirse.');
  assert.equal(load(['pt-BR'], 'pt-BR').t('saveRecording'), 'Salvar gravação');
  assert.equal(load(['fr'], 'fr').t('saveRecording'), 'Save recording');
  const value = '<img src=x onerror=alert(1)>';
  assert.ok(load(['es'], 'es').t('openFolderManually', {path: value}).includes(value));
});

test('translates text, placeholders, accessibility labels, and the document language', () => {
  const i18n = load(['es'], 'es');
  const nodes = [
    {dataset: {i18n: 'exitApp'}},
    {dataset: {i18nPlaceholder: 'pasteLink'}},
    {dataset: {i18nAriaLabel: 'savingRecording'}},
  ];
  nodes.forEach(node => {node.setAttribute = (name, value) => {node[name] = value;};});
  const root = {documentElement: {}, querySelectorAll(selector) {
    const property = {'[data-i18n]': 'i18n', '[data-i18n-placeholder]': 'i18nPlaceholder',
      '[data-i18n-aria-label]': 'i18nAriaLabel'}[selector];
    return nodes.filter(node => property in node.dataset);
  }};
  i18n.apply(root);
  assert.equal(root.documentElement.lang, 'es');
  assert.equal(nodes[0].textContent, 'Salir de la aplicación');
  assert.equal(nodes[1].placeholder, 'Pegá aquí el enlace de la grabación');
  assert.equal(nodes[2]['aria-label'], 'Guardando grabación');
});

test('every translation key referenced by HTML exists in the catalog', () => {
  const i18n = load(['en'], 'en');
  const html = fs.readFileSync(path.join(__dirname, '..', 'bbb_presentation_downloader/resources/app.html'), 'utf8');
  for (const match of html.matchAll(/data-i18n(?:-placeholder|-aria-label)?="([^"]+)"/g)) {
    assert.ok(match[1] in i18n.messages.en, match[1]);
  }
});
