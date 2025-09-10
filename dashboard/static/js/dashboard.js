let authToken = localStorage.getItem('authToken');

async function api(path, opts={}) {
  opts.headers = Object.assign({ 'Authorization': `Bearer ${authToken}` }, opts.headers||{});
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error((await res.text())||res.statusText);
  return res.json();
}

export async function loadBranches(projectId) {
  try {
    const groups = await api(`/api/projects/${projectId}/branches`);
    function render(listId, items){
      const ul = document.getElementById(listId);
      if (!ul) return;
      ul.innerHTML = (items||[]).map(b => `
        <li class="branch-item${b.active?' active':''}">
          <div class="branch-status ${b.healthy?'ok':'fail'}"></div>
          <span>${b.name}</span>
          <span style="margin-left:auto;font-size:12px;color:#bdc3c7;">${b.odoo_version||''}</span>
        </li>`).join('');
    }
    render('branches-production', groups.production);
    render('branches-staging', groups.staging);
    render('branches-development', groups.development);
  } catch(e) {
    console.error('loadBranches', e);
  }
}

export async function loadHistory(projectId) {
  try {
    const builds = await api(`/api/projects/${projectId}/builds`);
    const el = document.getElementById('history-builds');
    if (!el) return;
    let rows = (builds||[]).map(b => `
      <div class="build-row">
        <div class="left">
          <span class="badge">${b.branch||''}</span>
          <span class="sha">${(b.commit_hash||'').slice(0,7)}</span>
          <span class="msg">${(b.commit_message||'').split('\n')[0]}</span>
        </div>
        <div class="right">
          <span class="status ${b.status}">${b.status}</span>
          <span class="time">${b.started_at ? new Date(b.started_at).toLocaleString() : ''}</span>
          <button class="btn small" onclick="openLogsModal(${b.id})">Logs</button>
        </div>
      </div>`).join('');
    el.innerHTML = rows || '<p class="text-muted">No builds yet</p>';
  } catch(e) {
    console.error('loadHistory', e);
  }
}

window.openLogsModal = function(buildId){
  const modalEl = document.getElementById('logsModal');
  const bodyEl = document.getElementById('logsModalBody');
  const titleEl = document.getElementById('logsModalTitle');
  if (!modalEl || !bodyEl || !titleEl) return;
  titleEl.textContent = `Build #${buildId} Logs`;
  bodyEl.textContent = 'Connecting...';
  // Bootstrap modal (assumes bootstrap bundle is loaded)
  let modal;
  try { modal = new bootstrap.Modal(modalEl); } catch(_) {}
  if (modal) modal.show();
  try {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const ws = new WebSocket(`${proto}://${location.host}/ws/builds/${buildId}/logs`);
    ws.onmessage = (ev) => { bodyEl.textContent = ev.data || ''; bodyEl.scrollTop = bodyEl.scrollHeight; };
    ws.onerror = () => { bodyEl.textContent = 'Failed to stream logs.'; };
    modalEl.addEventListener('hidden.bs.modal', () => { try { ws.close(); } catch(e){} });
  } catch(e) { bodyEl.textContent = 'WebSocket error'; }
}

