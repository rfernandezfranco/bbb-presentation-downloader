'use strict';

let token = '';
let busy = false;
let lastStatus = '';
let exiting = false;
let closed = false;
let lastNotice = null;
const byId = id => document.getElementById(id);
const i18n = window.BBBI18n;
const t = (key, params) => i18n.t(key, params);
i18n.apply(document);
byId('storage-folder').textContent = t('downloadsFolder');

function notice(key = '', params = {}) {
  lastNotice = key ? {key, params} : null;
  byId('notice').textContent = key ? t(key, params) : '';
  byId('notice').hidden = !key;
}

function translatedError(key, params = {}) {
  const error = new Error(t(key, params));
  error.translationKey = key;
  error.translationParams = params;
  return error;
}

function showError(error) {
  notice(error.translationKey || 'requestFailed', error.translationParams);
}

async function request(route, data) {
  const options = data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-BBB-Token': token}, body: JSON.stringify(data),
  };
  let response, result;
  try {
    response = await fetch(route, options);
    result = await response.json();
  } catch (_) { throw translatedError('connectionLost'); }
  if (!response.ok) throw translatedError(result.error_key || 'requestFailed', result.error_params);
  return result;
}

function action(label, callback, primary = false) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = primary ? 'play-button' : 'quiet';
  button.textContent = label;
  button.addEventListener('click', () => callback().catch(showError));
  return button;
}

function recordingTiming(item) {
  const timing = document.createElement('div');
  timing.className = 'recording-timing';
  const started = document.createElement('span');
  const date = typeof item.started_at === 'string' ? new Date(item.started_at) : null;
  started.textContent = date && Number.isFinite(date.getTime())
    ? t('startedAt', {value: new Intl.DateTimeFormat(i18n.language, {
      year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
      second: '2-digit', timeZoneName: 'short',
    }).format(date)}) : t('dateUnavailable');
  const duration = document.createElement('span');
  duration.textContent = t('durationUnavailable');
  if (Number.isSafeInteger(item.duration_ms) && item.duration_ms >= 0) {
    const total = Math.floor(item.duration_ms / 1000);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor(total % 3600 / 60);
    const seconds = String(total % 60).padStart(2, '0');
    const value = hours ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}` : `${minutes}:${seconds}`;
    duration.textContent = t('duration', {value});
  }
  timing.append(started, duration);
  return timing;
}

async function refreshLibrary() {
  const {recordings} = await request('/api/library');
  byId('recordings').replaceChildren();
  byId('empty-state').hidden = recordings.length > 0;
  byId('recording-count').textContent = recordings.length;
  for (const item of recordings) {
    const card = document.createElement('article');
    card.className = 'recording-card';
    const icon = document.createElement('div');
    icon.className = 'recording-icon';
    icon.setAttribute('aria-hidden', 'true');
    const info = document.createElement('div');
    info.className = 'recording-info';
    const title = document.createElement('h3');
    title.textContent = item.title_is_default ? t('savedRecording') : item.title;
    const caption = document.createElement('p');
    caption.textContent = t(item.complete ? 'savedCaption' : 'incompleteCaption');
    if (!item.complete) caption.className = 'incomplete';
    info.append(title, recordingTiming(item), caption);
    const buttons = document.createElement('div');
    buttons.className = 'card-actions';
    const playButton = action(t('watch'), async () => {
      notice('');
      const tab = window.open('about:blank', '_blank');
      try {
        const result = await request('/api/play', {id: item.id});
        const url = new URL(result.url);
        url.searchParams.set('locale', i18n.language);
        if (tab) { tab.opener = null; tab.location.href = url.href; }
        else window.location.assign(url.href);
      } catch (error) { if (tab) tab.close(); throw error; }
    }, true);
    playButton.disabled = !item.complete;
    const zipButton = action(t('createZip'), async () => {
      await request('/api/export', {id: item.id});
      lastStatus = '';
      await refreshStatus();
    });
    zipButton.disabled = !item.complete || busy;
    buttons.append(playButton, zipButton);
    card.append(icon, info, buttons);
    byId('recordings').append(card);
  }
}

async function refreshStatus() {
  if (exiting || closed) return;
  const state = await request('/api/status');
  if (exiting || closed) return;
  const previousBusy = busy;
  busy = state.state === 'running';
  byId('download-button').disabled = busy;
  byId('recording-url').disabled = busy;
  byId('quit').disabled = busy;
  byId('progress-panel').hidden = state.state === 'idle';
  byId('progress-panel').setAttribute('data-state', state.state);
  byId('progress').hidden = !busy;
  const defaults = {idle: 'ready', running: 'preparing', done: 'downloadComplete', incomplete: 'downloadIncomplete', error: 'operationFailed'};
  byId('job-message').textContent = t(state.message_key || defaults[state.state] || 'operationFailed');
  byId('job-detail').textContent = busy ? t('keepOpen') : (state.path || '');
  byId('issues-panel').hidden = !state.issues?.length;
  byId('issues').replaceChildren();
  for (const issue of state.issues || []) {
    const li = document.createElement('li');
    li.textContent = issue;
    byId('issues').append(li);
  }
  if (lastStatus !== state.state || busy !== previousBusy) {
    lastStatus = state.state;
    await refreshLibrary();
  }
}

byId('download-form').addEventListener('submit', async event => {
  event.preventDefault();
  notice('');
  try {
    await request('/api/download', {url: byId('recording-url').value.trim()});
    lastStatus = '';
    await refreshStatus();
  } catch (error) { showError(error); }
});
byId('open-folder').addEventListener('click', () => request('/api/folder', {}).catch(showError));
byId('quit').addEventListener('click', async () => {
  if (exiting || closed) return;
  exiting = true;
  byId('quit').disabled = true;
  try {
    await request('/api/quit', {});
    closed = true;
    clearInterval(poll);
    document.querySelectorAll('button,input').forEach(control => { control.disabled = true; });
    notice('closed');
    // Browsers can reject closing tabs that were opened manually.
    try { window.close(); } catch (_) { /* Keep the closed-state message visible. */ }
  } catch (error) {
    exiting = false;
    byId('quit').disabled = busy;
    showError(error);
  }
});

let poll;
(async () => {
  try {
    const session = await request('/api/session');
    token = session.token;
    byId('storage-folder').textContent = session.folder;
    await refreshStatus();
    if (!closed) poll = setInterval(() => refreshStatus().catch(() => {
      if (!exiting && !closed) notice('connectionLost');
    }), 1000);
  } catch (error) { showError(error); }
})();

window.addEventListener('languagechange', () => {
  i18n.refresh();
  i18n.apply(document);
  if (lastNotice) notice(lastNotice.key, lastNotice.params);
  if (closed) return;
  lastStatus = '';
  refreshStatus().catch(showError);
});
