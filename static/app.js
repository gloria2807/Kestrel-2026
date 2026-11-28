// ==== Kestrel Live Monitoring Dashboard ====
// Connects to FastAPI SSE + REST endpoints
// Shows live metrics, stage machine, events, Trap Pack summary

const apiBase = '/';

const elt = (sel) => document.querySelector(sel);

// === Kill Switch ===
const killStatus = elt('#kill-status');
const killBtn = elt('#kill-btn');

async function updateKillButton(engaged) {
  if (engaged) {
    killStatus.className = 'kill-badge error';
    killStatus.textContent = 'KILL ENGAGED';
    killBtn.textContent = 'Kill Engaged';
    killBtn.disabled = true;
  } else {
    killStatus.className = 'kill-badge';
    killStatus.textContent = 'SAFE';
    killBtn.textContent = 'Kill Switch';
    killBtn.disabled = false;
  }
}

async function engageKill() {
  try {
    const r = await fetch(apiBase + 'api/kill', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason: 'dashboard' })
    });
    const data = await r.json();
    updateKillButton(data.engaged || false);
    showEvent('KILL ENGAGED via Dashboard');
  } catch (e) {
    showEvent('Error engaging kill: ' + e.message);
  }
}

async function resetKill() {
  try {
    const r = await fetch(apiBase + 'api/kill/reset', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason: 'dashboard reset' })
    });
    const data = await r.json();
    updateKillButton(data.engaged || false);
    showEvent('KILL RESET via Dashboard');
  } catch (e) {
    showEvent('Error resetting kill: ' + e.message);
  }
}

if (killBtn) {
  killBtn.addEventListener('click', () => {
    if (killStatus.textContent === 'KILL ENGAGED') {
      resetKill();
    } else {
      engageKill();
    }
  });
}

// === Live Metrics (fetch + SSE) ===
async function fetchMetrics() {
  try {
    const r = await fetch(apiBase + 'api/metrics');
    if (!r.ok) return;
    const data = await r.json();
    
    // Update tilt
    const tiltPct = (data.tilt_deg || 0) / 90 * 100;
    elt('#tilt-value').textContent = `${(data.tilt_deg || 0)}°`;
    elt('#tilt-progress .progress-bar').style.width = `${tiltPct}%`;
    elt('#tilt-progress .progress-bar').className = 'progress-bar' + 
      (data.tilt_deg > 70 ? ' warning' : '') + (data.tilt_deg > 85 ? ' error' : '');
    
    // Update distance
    const distPct = (data.distance_m || 0) / 2.0 * 100;
    elt('#distance-value').textContent = `${data.distance_m || 0} m`;
    elt('#distance-progress .progress-bar').style.width = `${distPct}%`;
    
    // Update experiments
    const expUsed = data.experiments_used || 0;
    const expMax = data.max_experiments || 64;
    elt('#experiments-value').textContent = `${expUsed} / ${expMax}`;
    elt('#experiments-progress .progress-bar').style.width = `${expUsed / expMax * 100}%`;
    
    // Update status
    elt('#status-value').textContent = data.status || 'Idle';
    
    // Kill switch from metrics
    if (data.kill_engaged !== undefined) {
      updateKillButton(data.kill_engaged);
    }
  } catch (e) {
    // console.error('Fetch metrics error:', e);
  }
}

// === SSE Event Stream ===
let sseEventSource = null;

function startSSE() {
  const sseContainer = elt('#sse-container');
  
  // Close existing connection
  if (sseEventSource) {
    sseEventSource.close();
  }
  
  // Open new SSE connection
  try {
    sseEventSource = new EventSource(apiBase + 'api/events');
    
    sseContainer.classList.remove('disconnected');
    sseContainer.classList.add('connected');
    speaker.innerText = '● SSE Connected';
    
    sseEventSource.onmessage = (event) => {
      const line = document.createElement('div');
      line.className = 'sse-line';
      line.textContent = `${new Date().toLocaleTimeString()} — ${event.data}`;
      sseContainer.appendChild(line);
      sseContainer.scrollTop = sseContainer.scrollHeight;
    };
    
    sseEventSource.onerror = (e) => {
      sseContainer.classList.remove('connected');
      sseContainer.classList.add('disconnected');
      showEvent('SSE stream disconnected');
      setTimeout(startSSE, 3000); // auto-reconnect
    };
    
    sseEventSource.onopen = () => {
      showEvent('SSE stream opened');
    };
  } catch (e) {
    showEvent('SSE connection error: ' + e.message);
    setTimeout(startSSE, 3000);
  }
}

// === Trap Pack Summary ===
function loadTrapPackSummary() {
  // Already hardcoded in HTML, but could fetch from API
  // Could fetch /api/trap-pack/stats if you add that endpoint
}

// === Utility: Show Event in Console-Like Area ===
function showEvent(msg) {
  const now = new Date().toLocaleTimeString();
  const eventDiv = document.createElement('div');
  eventDiv.className = 'sse-line';
  eventDiv.style.color = '#00d4aa';
  eventDiv.style.marginTop = '8px';
  eventDiv.innerHTML = `${now} — <span style="color: #e4e6eb;">${msg}</span>`;
  elt('#sse-container').appendChild(eventDiv);
  elt('#sse-container').scrollTop = elt('#sse-container').scrollHeight;
}

// === Initialize on Load ===
document.addEventListener('DOMContentLoaded', () => {
  // Initial metrics fetch
  fetchMetrics();
  
  // Periodic metrics refresh (every 3 seconds)
  setInterval(fetchMetrics, 3000);
  
  // Start SSE stream
  startSSE();
  
  // Kill button accessibility
  killBtn.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      killBtn.click();
    }
  });
});