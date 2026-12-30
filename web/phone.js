'use strict';
const $ = id => document.getElementById(id);
let current = 'off', expiry = 0, inFlight = null, lastError = '', expired = false;
function text(id, value) {
  if ($(id).textContent !== value) $(id).textContent = value;
}
function message(value) {
  text('error', value);
  $('error').hidden = !value;
}
function clearPairing() {
  $('qr').hidden = true;
  $('qr').removeAttribute('src');
  $('device').removeAttribute('hidden');
  $('manual').hidden = true;
  text('pin', '');
  text('url', '');
}
function countdown() {
  if (!expiry) return;
  const seconds = Math.ceil(expiry - Date.now() / 1000);
  if (seconds <= 0) {
    expired = true;
    render({state: 'off'});
    return;
  }
  const pad = value => String(value).padStart(2, '0');
  const minutes = Math.floor(seconds / 60);
  const time = (minutes >= 60 ? pad(Math.floor(minutes / 60)) + ':' : '') +
    pad(minutes % 60) + ':' + pad(seconds % 60);
  text('clock', (current === 'paired' ? 'Access expires in ' : 'Code expires in ') + time);
  $('clock').classList.toggle('soon', seconds <= 60);
}
function render(data, action = 'status') {
  const priorExpiry = expiry;
  current = data.state;
  expiry = Number(data.expires_at) || 0;
  if (current !== 'off' && expiry <= Date.now() / 1000) {
    current = 'off';
    expired = true;
  }
  if (current === 'off') {
    if (priorExpiry && action !== 'stop' && priorExpiry <= Date.now()/1000) expired = true;
    expiry = 0;
  } else expired = false;
  const pairing = current === 'pairing', paired = current === 'paired';
  $('connection').className = 'sync' + (paired ? ' ok' : pairing ? ' pending' : '');
  text('connection', paired ? 'Paired' : pairing ? 'Ready to scan' : expired ? 'Expired' : 'Off');
  $('device').parentElement.classList.toggle('ready', paired);
  $('stop').hidden = current === 'off';
  $('clock').hidden = !expiry;
  if (!pairing) clearPairing();
  if (pairing) {
    const hasImage = typeof data.qr === 'string' && data.qr.startsWith('data:image/png;base64,');
    if (hasImage) {
      if ($('qr').getAttribute('src') !== data.qr) $('qr').src = data.qr;
      $('qr').hidden = false;
      $('device').setAttribute('hidden', '');
    } else clearPairing();
    text('guide', hasImage ? 'Scan with your phone' : 'Pair in a phone browser');
    text('intro', hasImage ? 'Open the link from your camera. Both codes expire in ten minutes.' :
      'Open the address below and enter the eight-digit code. It expires in ten minutes.');
    $('manual').hidden = false;
    $('manualLabel').hidden = !hasImage;
    $('entry').hidden = false;
    text('manualLabel', 'Or visit this address on your phone');
    text('url', data.url || '');
    text('pin', String(data.pin || ''));
    text('start', 'New code');
  } else if (paired) {
    text('guide', 'Phone paired');
    text('intro', 'One phone can view the dashboard for up to 12 hours. Pairing again ends this session.');
    if (data.url) {
      $('manual').hidden = false;
      $('manualLabel').hidden = false;
      $('entry').hidden = true;
      text('manualLabel', 'Reopen in the paired browser');
      text('url', data.url);
    }
    text('start', 'Pair again');
  } else {
    text('guide', expired ? 'Pair again to continue' : 'Follow a task from your phone');
    text('intro', 'Connect both devices to the same trusted Wi-Fi network. Enable pairing and scan the code to grant one phone up to 12 hours of read-only access.');
    text('start', 'Enable pairing');
  }
  message(data.error || lastError);
  countdown();
}
async function request(action) {
  if (action === 'status' && (document.hidden || inFlight)) return;
  if (inFlight) inFlight.abort();
  const controller = new AbortController();
  inFlight = controller;
  const timeout = setTimeout(() => controller.abort(), 8500);
  if (action !== 'status') {
    lastError = '';
    expired = false;
    message('');
    clearPairing();
    $('start').disabled = $('stop').disabled = true;
    text('connection', action === 'start' ? 'Starting' : 'Stopping');
  }
  try {
    const response = await fetch('/api/phone', {
      method: 'POST', headers: {'X-DualBody-Phone': action},
      cache: 'no-store', redirect: 'error', referrerPolicy: 'same-origin', signal: controller.signal
    });
    const data = await response.json();
    if (inFlight !== controller) return;
    if (typeof data?.error === 'string' && action !== 'status') lastError = data.error;
    if (!['paired', 'pairing', 'off'].includes(data?.state) || (!response.ok && !data.error)) {
      throw new Error();
    }
    render(data, action);
  } catch {
    if (inFlight !== controller) return;
    clearPairing();
    expiry = 0;
    $('clock').hidden = true;
    $('connection').className = 'sync bad';
    text('connection', 'Unknown');
    text('guide', 'Phone status unavailable');
    text('intro', 'Check that the host dashboard is running. This page will retry automatically.');
    text('start', 'Check status');
    $('stop').hidden = false;
    message(lastError || 'The host did not respond. To revoke access, check that pairing is off after reconnecting.');
  } finally {
    clearTimeout(timeout);
    if (inFlight === controller) {
      inFlight = null;
      $('start').disabled = $('stop').disabled = false;
    }
  }
}
$('start').onclick = () => request($('connection').classList.contains('bad') ? 'status' : 'start');
$('stop').onclick = () => request('stop');
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) {
    countdown();
    request('status');
  }
});
window.addEventListener('pagehide', clearPairing);
window.addEventListener('pageshow', event => { if (event.persisted) request('status'); });
setInterval(countdown, 1000);
setInterval(() => request('status'), 4000);
request('status');
