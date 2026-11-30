'use strict';

let token = '';
let busy = false;
let lastStatus = '';
let exiting = false;
let closed = false;
const byId = id => document.getElementById(id);

function notice(message) {
  byId('notice').textContent = message;
  byId('notice').hidden = !message;
}

async function request(route, data) {
  const options = data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-BBB-Token': token}, body: JSON.stringify(data),
  };
  const response = await fetch(route, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Please try again.');
  return result;
}

function action(label, callback, primary = false) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = primary ? 'play-button' : 'quiet';
  button.textContent = label;
  button.addEventListener('click', () => callback().catch(error => notice(error.message)));
  return button;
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
    icon.textContent = '▤';
    icon.setAttribute('aria-hidden', 'true');
    const info = document.createElement('div');
    info.className = 'recording-info';
    const title = document.createElement('h3');
    title.textContent = item.title;
    const caption = document.createElement('p');
    caption.textContent = item.complete ? 'Saved on your computer · Ready to watch offline' : 'Download incomplete · Paste the same link to try again';
    if (!item.complete) caption.className = 'incomplete';
    info.append(title, caption);
    const buttons = document.createElement('div');
    buttons.className = 'card-actions';
    const playButton = action('▶  Watch', async () => {
      notice('');
      const tab = window.open('about:blank', '_blank');
      try {
        const result = await request('/api/play', {id: item.id});
        if (tab) { tab.opener = null; tab.location.href = result.url; }
        else window.location.assign(result.url);
      } catch (error) { if (tab) tab.close(); throw error; }
    }, true);
    playButton.disabled = !item.complete;
    const zipButton = action('Create ZIP', async () => {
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
  byId('progress').hidden = !busy;
  byId('job-message').textContent = state.message;
  byId('job-detail').textContent = busy ? 'Keep this window open. Your copy is being saved on this computer.' : (state.path || '');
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
  } catch (error) { notice(error.message); }
});
byId('open-folder').addEventListener('click', () => request('/api/folder', {}).catch(error => notice(error.message)));
byId('quit').addEventListener('click', async () => {
  if (exiting || closed) return;
  exiting = true;
  byId('quit').disabled = true;
  try {
    await request('/api/quit', {});
    closed = true;
    clearInterval(poll);
    document.querySelectorAll('button,input').forEach(control => { control.disabled = true; });
    notice('The application is closed. You can close this window.');
    // Browsers can reject closing tabs that were opened manually.
    try { window.close(); } catch (_) { /* Keep the closed-state message visible. */ }
  } catch (error) {
    exiting = false;
    byId('quit').disabled = busy;
    notice(error.message);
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
      if (!exiting && !closed) notice('The application has stopped. Open it again to continue.');
    }), 1000);
  } catch (error) { notice(error.message); }
})();
