'use strict';

let token = '';
let busy = false;
let lastStatus = '';
let exiting = false;
let closed = false;
let lastNotice = null;
let poll;
let statusRequest = null;
let statusFailures = 0;
let currentJob = null;
let lastOperation = null;
let uploading = false;
let importing = false;
let uploadController = null;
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
  if (exiting || closed) return;
  notice(error.translationKey || 'requestFailed', error.translationParams);
}

async function request(route, data) {
  const options = data === undefined ? {headers: {'X-BBB-Token': token}} : {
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
  if (exiting || closed) return;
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
    const dataOnly = item.data_only === true;
    caption.textContent = t(item.complete ? (dataOnly ? 'dataOnlyCaption' : 'savedCaption') : 'incompleteCaption');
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
      const job = await request('/api/export', {id: item.id});
      lastOperation = {route: '/api/export', data: {id: item.id}, jobId: job.job_id};
      lastStatus = '';
      await refreshStatus(true);
    });
    zipButton.setAttribute('aria-describedby', 'privacy-export-hint');
    zipButton.disabled = !item.complete || busy || dataOnly;
    if (dataOnly) zipButton.title = t('dataOnlyZipUnavailable');
    buttons.append(playButton, zipButton);
    card.append(icon, info, buttons);
    byId('recordings').append(card);
  }
}

function scheduleStatus() {
  clearTimeout(poll);
  if (exiting || closed || document.hidden) return;
  const retryDelay = statusFailures ? Math.min(30000, 1000 * 2 ** statusFailures) : 0;
  poll = setTimeout(pollStatus, Math.max(busy || uploading ? 1000 : 15000, retryDelay));
}

function pollStatus() {
  return refreshStatus().catch(() => {
    if (!exiting && !closed) notice('connectionLost');
  });
}

function refreshStatus(fresh = false) {
  if (!token || exiting || closed) return Promise.resolve();
  if (statusRequest) {
    // A user action must see the state after its POST, even if an older GET is pending.
    return fresh ? statusRequest.catch(() => {}).then(() => refreshStatus()) : statusRequest;
  }
  clearTimeout(poll);
  statusRequest = updateStatus().then(() => {
    statusFailures = 0;
  }).catch(error => {
    statusFailures = Math.min(statusFailures + 1, 5);
    throw error;
  }).finally(() => {
    statusRequest = null;
    scheduleStatus();
  });
  return statusRequest;
}

async function updateStatus() {
  if (exiting || closed) return;
  const state = await request('/api/status');
  if (exiting || closed) return;
  const previousBusy = busy;
  currentJob = state.job_id || null;
  busy = state.state === 'running';
  byId('download-button').disabled = busy || uploading;
  byId('recording-url').disabled = busy || uploading;
  byId('quit').disabled = busy || uploading;
  byId('import-button').disabled = busy || uploading;
  byId('import-file').disabled = busy || uploading;
  byId('folder-button').disabled = busy || uploading;
  byId('folder-path').disabled = busy || uploading;
  byId('progress-panel').hidden = state.state === 'idle';
  byId('progress-panel').setAttribute('data-state', state.state);
  byId('progress').hidden = !busy;
  byId('progress').setAttribute('aria-label', t(state.operation === 'import' || uploading
    ? 'importingPackage' : 'savingRecording'));
  byId('cancel-job').hidden = !busy || !currentJob;
  byId('cancel-job').disabled = !!state.cancel_requested;
  byId('cancel-job').textContent = t(state.cancel_requested ? 'cancelling' : 'cancelOperation');
  byId('retry-larger').hidden = busy || !state.can_extend || !lastOperation || lastOperation.jobId !== currentJob;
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
  if (importing && state.state !== 'running') {
    importing = false;
    if (state.state === 'done') byId('import-file').value = '';
  }
  if (lastStatus !== state.state || busy !== previousBusy) {
    lastStatus = state.state;
    await refreshLibrary();
  }
}

async function uploadPackage(file) {
  if (!file) {
    notice('invalidUpload');
    return;
  }
  uploading = true;
  importing = true;
  byId('import-button').disabled = true;
  byId('import-file').disabled = true;
  byId('download-button').disabled = true;
  byId('recording-url').disabled = true;
  byId('quit').disabled = true;
  uploadController = new AbortController();
  lastStatus = '';
  refreshStatus(true).catch(() => {});
  try {
    const response = await fetch('/api/import', {
      method: 'POST',
      headers: {'Content-Type': 'application/zip', 'X-BBB-Token': token},
      body: file,
      signal: uploadController.signal,
    });
    let result;
    try { result = await response.json(); } catch (_) { throw translatedError('uploadFailed'); }
    if (!response.ok) throw translatedError(result.error_key || 'uploadFailed', result.error_params);
    lastStatus = '';
    await refreshStatus(true);
  } catch (error) {
    if (error.name === 'AbortError') {
      notice('importCancelled');
    } else {
      showError(error);
      await refreshStatus(true).catch(() => {});
    }
  } finally {
    uploading = false;
    uploadController = null;
    await refreshStatus(true).catch(() => {});
  }
}

async function startDownload(url, extended = false) {
    const data = {url, extended_limits: extended};
    let job;
    try {
      job = await request('/api/download', data);
    } catch (error) {
      if (error.translationKey !== 'networkConsentRequired') throw error;
      const {origin, reason} = error.translationParams;
      if (typeof origin !== 'string' || !['networkPrivate', 'networkHttp', 'networkBoth'].includes(reason)) throw error;
      if (!window.confirm(t('confirmNetworkOrigin', {origin, reason: t(reason)}))) {
        notice('networkCancelled');
        return null;
      }
      job = await request('/api/download', {...data, approved_origin: origin, approved_reason: reason});
    }
    lastOperation = {route: '/api/download', data: {url}, jobId: job.job_id};
    return job;
}

byId('download-form').addEventListener('submit', async event => {
  event.preventDefault();
  notice('');
  try {
    if (!await startDownload(byId('recording-url').value.trim())) return;
    lastStatus = '';
    await refreshStatus(true);
  } catch (error) { showError(error); }
});
byId('import-form').addEventListener('submit', async event => {
  event.preventDefault();
  notice('');
  const file = byId('import-file').files?.[0];
  await uploadPackage(file);
});
byId('folder-form').addEventListener('submit', async event => {
  event.preventDefault();
  notice('');
  const path = byId('folder-path').value.trim();
  if (!path) {
    notice('invalidFolderPath');
    return;
  }
  importing = true;
  try {
    await request('/api/import-folder', {path});
    lastStatus = '';
    await refreshStatus(true);
  } catch (error) {
    showError(error);
  } finally {
    importing = false;
    await refreshStatus(true).catch(() => {});
  }
});
byId('cancel-job').addEventListener('click', async () => {
  if (uploading) {
    byId('cancel-job').disabled = true;
    try {
      if (!currentJob) await refreshStatus(true).catch(() => {});
      if (currentJob) await request('/api/cancel', {job_id: currentJob});
    } catch (error) {
      showError(error);
    }
    uploadController?.abort();
    return;
  }
  if (!busy || !currentJob) return;
  byId('cancel-job').disabled = true;
  try {
    await request('/api/cancel', {job_id: currentJob});
    await refreshStatus(true);
  } catch (error) { showError(error); await refreshStatus(true).catch(showError); }
});
byId('retry-larger').addEventListener('click', async () => {
  if (busy || !lastOperation || lastOperation.jobId !== currentJob || byId('retry-larger').hidden) return;
  if (!window.confirm(t('confirmLargerLimits'))) return;
  byId('retry-larger').disabled = true;
  try {
    const operation = lastOperation;
    if (operation.route === '/api/download') {
      if (!await startDownload(operation.data.url, true)) return;
    } else {
      const job = await request(operation.route, {...operation.data, extended_limits: true});
      lastOperation = {...operation, jobId: job.job_id};
    }
    lastStatus = '';
    await refreshStatus(true);
  } catch (error) { showError(error); }
  finally { byId('retry-larger').disabled = false; }
});
byId('open-folder').addEventListener('click', () => request('/api/folder', {}).catch(showError));
byId('quit').addEventListener('click', async () => {
  if (exiting || closed) return;
  exiting = true;
  clearTimeout(poll);
  byId('quit').disabled = true;
  try {
    await request('/api/quit', {});
    closed = true;
    token = '';
    try { window.sessionStorage.removeItem('bbb-access'); } catch (_) { /* Server has already stopped. */ }
    clearTimeout(poll);
    document.querySelectorAll('button,input').forEach(control => { control.disabled = true; });
    notice('closed');
    // Browsers can reject closing tabs that were opened manually.
    try { window.close(); } catch (_) { /* Keep the closed-state message visible. */ }
  } catch (error) {
    exiting = false;
    byId('quit').disabled = busy;
    showError(error);
    scheduleStatus();
  }
});

(async () => {
  try {
    const match = /^#access=([A-Za-z0-9_-]{43})$/.exec(window.location.hash);
    if (window.location.hash.startsWith('#access=')) {
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
      if (!match) throw translatedError('reopenApp');
      token = match[1];
      window.sessionStorage.setItem('bbb-access', token);
    } else {
      token = window.sessionStorage.getItem('bbb-access') || '';
    }
    if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw translatedError('reopenApp');
    const session = await request('/api/session');
    byId('storage-folder').textContent = session.folder;
    await refreshStatus();
  } catch (error) { showError(error); }
})();

document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(poll);
  else pollStatus();
});
window.addEventListener('focus', () => {
  if (!document.hidden) pollStatus();
});

window.addEventListener('languagechange', () => {
  i18n.refresh();
  i18n.apply(document);
  if (lastNotice) notice(lastNotice.key, lastNotice.params);
  if (closed) return;
  lastStatus = '';
  refreshStatus().catch(showError);
});
