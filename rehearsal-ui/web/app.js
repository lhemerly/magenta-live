'use strict';
const q = s => document.querySelector(s), form = q('#session'), input = q('#input'), output = q('#device-output');
const start = q('#render'), stop = q('#stop'), mute = q('#mute'), level = q('#level'), status = q('#status');
let ownsSession = false;
let state = null, busy = false, refreshBusy = false, polling = false, timer, notice = '', changingLevel = false;
const active = () => ['starting','running'].includes(state?.state);
function paint() {
  const running = state?.state === 'running', muted = state?.muted !== false;
  start.disabled = busy || !state || active() || !input.value || !output.value;
  input.disabled = output.disabled = busy || active();
  q('#refresh').disabled = busy || refreshBusy || active();
  stop.disabled = busy || !active(); mute.disabled = busy || !running; level.disabled = busy || !running;
  mute.textContent = muted ? 'Unmute return' : 'Mute return';
  mute.setAttribute('aria-pressed', String(muted));
  if (!changingLevel && typeof state?.level === 'number') level.value = state.level;
  q('#level-number').value = Math.round(Number(level.value)*100)+'%';
  const text = notice || state?.message || ({idle:'Ready to connect. Start the stream, then unmute the accompaniment when ready.',starting:'Starting Magenta on Vulkan…',running:muted?'Streaming · return muted.':'Streaming · return audible.',error:'Stream stopped with an error.'}[state?.state] || 'Connecting to Magenta…');
  if (status.textContent !== text) status.textContent = text;
  status.toggleAttribute('data-error', Boolean(notice) || state?.state === 'error');
}
async function api(url, post = false) {
  const response = await fetch(url, post ? {method:'POST',headers:{'Content-Type':'application/octet-stream'},body:new Uint8Array(0)} : {cache:'no-store'});
  if (!response.ok) throw new Error((await response.text()).trim() || 'Request failed (' + response.status + ').');
  return response;
}
async function poll() {
  if (polling || busy) return;
  polling = true;
  try {
    const next = await (await api('/api/live/status')).json();
    if (!busy) {
      if (!state && notice === 'Cannot reach the local audio service.') notice = '';
      state = next;
      if (['idle','error'].includes(state.state)) ownsSession = false;
    }
  } catch { if(!busy) { state = null; notice = 'Cannot reach the local audio service.'; } }
  finally { polling = false; paint(); }
}
async function refresh() {
  refreshBusy = true; paint();
  try {
    const devices = await (await api('/api/devices')).json();
    for (const [select, items, caption] of [[input, devices.inputs, 'input'], [output, devices.outputs, 'output']]) {
      const value = select.value;
      select.replaceChildren(new Option(items.length ? 'Select ' + caption + '…' : 'No ' + caption + ' found', ''));
      for (const item of items) select.append(new Option(item.label, item.id));
      if ([...select.options].some(o => o.value === value)) select.value = value;
    }
    notice = devices.inputs.length && devices.outputs.length ? '' : 'Connect your audio interface, then refresh devices.';
  } catch(error) { notice = error.message; }
  finally { refreshBusy = false; paint(); }
}
async function act(path) {
  if (busy) return;
  busy = true; notice = ''; paint();
  try {
    await api(path, true);
    if (path.startsWith('/api/live/start?')) ownsSession = true;
    if (path === '/api/live/stop') ownsSession = false;
    state = await (await api('/api/live/status')).json();
  }
  catch(error) { notice = error.message; }
  finally { busy = false; paint(); }
}
form.addEventListener('submit', event => {
  event.preventDefault();
  if (busy || active()) return;
  const data = new FormData(form), parts = ['bass','drums','other'];
  if (!parts.some(k => data.has(k)) && !data.getAll('named').length) {
    notice = 'Select at least one accompaniment part.'; paint(); return;
  }
  const query = new URLSearchParams();
  for (const k of ['input','output','style','seed','temperature','top_k','threads','device']) query.set(k, data.get(k));
  for (const k of parts) query.set(k, data.has(k) ? '1' : '0');
  query.set('named', data.getAll('named').join(','));
  act('/api/live/start?' + query);
});
form.addEventListener('invalid', e => { const details = e.target.closest('details'); if (details) details.open = true; }, true);
form.addEventListener('change', paint);
q('#refresh').addEventListener('click', refresh);
stop.addEventListener('click', () => act('/api/live/stop'));
mute.addEventListener('click', () => act('/api/live/mute?muted=' + (state?.muted ? 0 : 1)));
level.addEventListener('input', () => {
  changingLevel = true; q('#level-number').value = Math.round(Number(level.value)*100)+'%';
  clearTimeout(timer);
  timer = setTimeout(async () => { if (active()) await act('/api/live/level?level=' + level.value); changingLevel = false; paint(); }, 200);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && state?.state === 'running' && state?.muted === false) act('/api/live/mute?muted=1');
});
window.addEventListener('pagehide', () => {
  if (!ownsSession) return;
  ownsSession = false;
  try { navigator.sendBeacon('/api/live/stop', new Blob([], {type:'application/octet-stream'})); } catch { /* Best effort on close. */ }
});
paint(); refresh(); poll(); setInterval(poll, 750);
