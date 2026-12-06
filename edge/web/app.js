// ==================== KONFIGURASI ====================
function resolveBrokerUrl() {
  const params = new URLSearchParams(window.location.search);
  const customMqtt = params.get('mqtt');
  if (customMqtt) {
    const cleanHost = customMqtt.trim().replace(/^wss?:\/\//i, '').replace(/\/+$/, '');
    return `wss://${cleanHost}`;
  }
  if (window.location.protocol === 'https:') {
    return `wss://${window.location.hostname}`;
  }
  return `ws://${window.location.hostname}:9002`;
}

const brokerUrl = resolveBrokerUrl();
const client = mqtt.connect(brokerUrl, {
  username: 'iotuser',
  password: 'GANTI_DENGAN_PASSWORD_MQTT',
  reconnectPeriod: 3000
});

const TOPIC_TELEMETRY = 'iot/tikus/sensor/telemetry';
const TOPIC_EVENT = 'iot/tikus/event';
const TOPIC_ACTUATOR = 'iot/tikus/actuator/status';
const TOPIC_CAMERA_STATUS = 'iot/tikus/camera/status';
const TOPIC_INFERENCE = 'iot/tikus/inference/result';
const TOPIC_CONTROL = 'iot/tikus/control';
const TOPIC_BROWSER_METRICS = 'iot/tikus/metrics/browser';

// ==================== DOM ====================
const tabDashboardBtn = document.getElementById('tab-dashboard-btn');
const tabGalleryBtn = document.getElementById('tab-gallery-btn');
const tabAnalyticsBtn = document.getElementById('tab-analytics-btn');
const pageDashboard = document.getElementById('page-dashboard');
const pageGallery = document.getElementById('page-gallery');
const pageAnalytics = document.getElementById('page-analytics');

const statusDot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const distanceVal = document.getElementById('distance-val');
const ldrVal = document.getElementById('ldr-val');
const ldrDarkBadge = document.getElementById('ldr-dark-badge');
const historyTable = document.getElementById('history-table-body');
const btnMode = document.getElementById('btn-mode');
const cardPir = document.getElementById('card-pir');
const pirStatusBadge = document.getElementById('pir-status-badge');

const actuatorBuzzerStatus = document.getElementById('actuator-buzzer-status');
const actuatorIrStatus = document.getElementById('actuator-ir-status');

const inputDistanceThreshold = document.getElementById('input-distance-threshold');
const selectDistanceUnit = document.getElementById('select-distance-unit');
const inputLuxThreshold = document.getElementById('input-lux-threshold');
const btnSaveThreshold = document.getElementById('btn-save-threshold');
const activeDistanceThreshold = document.getElementById('active-distance-threshold');
const activeLuxThreshold = document.getElementById('active-lux-threshold');

const statUptime = document.getElementById('stat-uptime');
const statRssi = document.getElementById('stat-rssi');
const statTodayCount = document.getElementById('stat-today-count');
const statActiveMode = document.getElementById('stat-active-mode');

const btnSoundToggle = document.getElementById('btn-sound-toggle');
const soundIcon = document.getElementById('sound-icon');
const soundStatusText = document.getElementById('sound-status-text');

const searchHistory = document.getElementById('search-history');
const photoGallery = document.getElementById('photo-gallery');
const tabPhotoCount = document.getElementById('tab-photo-count');
const btnClearHistory = document.getElementById('btn-clear-history');
const btnClearGallery = document.getElementById('btn-clear-gallery');
const btnClearChart = document.getElementById('btn-clear-chart');

const photoModal = document.getElementById('photo-modal');
const modalImg = document.getElementById('modal-img');
const modalImgContainer = document.getElementById('modal-img-container');
const modalTitle = document.getElementById('modal-title');
const modalTime = document.getElementById('modal-time');
const modalDownloadBtn = document.getElementById('modal-download-btn');
const modalCloseBtn = document.getElementById('modal-close-btn');
const btnZoomIn = document.getElementById('btn-zoom-in');
const btnZoomOut = document.getElementById('btn-zoom-out');
const btnZoomReset = document.getElementById('btn-zoom-reset');
const zoomLevelText = document.getElementById('zoom-level');

const cameraStream = document.getElementById('camera-stream');
const cameraPlaceholder = document.getElementById('camera-placeholder');
const yoloBadge = document.getElementById('yolo-badge');
const devkitDot = document.getElementById('devkit-dot');
const camDot = document.getElementById('cam-dot');

// ==================== STATE ====================
let isAudioEnabled = true;
let audioCtx = null;

let isAutoMode = true;
let irLedMode = 'AUTO';
let totalPhotos = 0;
const photoCaptureIds = new Set();
let lastDisplayedCaptureId = null;
let todayDetections = 0;
const startTime = Date.now();

let currentScale = 1;
let currentImgUrl = '';
let isDragging = false;
let startX = 0;
let startY = 0;
let translateX = 0;
let translateY = 0;

let currentDistanceUnit = 'cm';

const DEVICE_TIMEOUT_MS = 15000;
const MAX_CHART_POINTS = 40;
const MAX_LOG_ROWS = 100;
const MAX_GALLERY_ITEMS = 50;

let lastTelemetry = 0;
let lastCameraStatus = 0;

// Buffer telemetri agar Chart.js bisa di-lazy-load saat tab Telemetri dibuka
const telemetryBuffer = {
  labels: [],
  distances: [],
  lux: []
};
let chart = null;
let chartScriptPromise = null;

// ==================== AUDIO (SINGLETON CONTEXT) ====================
function playAlertSound() {
  if (!isAudioEnabled) return;
  try {
    if (!audioCtx) {
      const AudioCtxClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtxClass) return;
      audioCtx = new AudioCtxClass();
    }
    if (audioCtx.state === 'suspended') {
      audioCtx.resume();
    }
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(880, audioCtx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(440, audioCtx.currentTime + 0.3);
    gain.gain.setValueAtTime(0.15, audioCtx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.01, audioCtx.currentTime + 0.3);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start();
    osc.stop(audioCtx.currentTime + 0.3);
  } catch (e) {
    console.log('Audio:', e);
  }
}

btnSoundToggle.addEventListener('click', () => {
  isAudioEnabled = !isAudioEnabled;
  soundIcon.innerText = isAudioEnabled ? '🔊' : '🔇';
  soundStatusText.innerText = `Audio: ${isAudioEnabled ? 'ON' : 'OFF'}`;
  btnSoundToggle.className = isAudioEnabled
    ? 'bg-slate-900 hover:bg-slate-800 text-slate-300 px-3 py-1.5 rounded-xl border border-slate-800 text-xs font-semibold flex items-center gap-1.5 transition active:scale-95'
    : 'bg-rose-950/40 text-rose-400 border-rose-800/60 px-3 py-1.5 rounded-xl border text-xs font-semibold flex items-center gap-1.5 transition active:scale-95';
});

// ==================== UPTIME ====================
setInterval(() => {
  const elapsed = Math.floor((Date.now() - startTime) / 1000);
  const h = String(Math.floor(elapsed / 3600)).padStart(2, '0');
  const m = String(Math.floor((elapsed % 3600) / 60)).padStart(2, '0');
  const s = String(elapsed % 60).padStart(2, '0');
  statUptime.innerText = `${h}h ${m}m ${s}s`;
}, 1000);

// ==================== DEVICE OFFLINE DETECTOR ====================
setInterval(() => {
  const now = Date.now();

  if (lastTelemetry > 0 && (now - lastTelemetry) > DEVICE_TIMEOUT_MS) {
    statRssi.innerText = 'OFFLINE';
    statRssi.style.color = '#ef4444';
    distanceVal.innerText = '-- cm';
    ldrVal.innerText = '-- lux';
    ldrDarkBadge.innerText = 'OFFLINE';
    ldrDarkBadge.className = 'text-[10px] bg-rose-950/40 text-rose-400 px-2 py-0.5 rounded-full font-bold animate-pulse';
    pirStatusBadge.innerText = 'OFFLINE';
    pirStatusBadge.className = 'px-3 py-1 rounded-full text-xs font-bold bg-rose-950/40 text-rose-400 border border-rose-800/60 animate-pulse';
    cardPir.classList.remove('pir-glow');
  } else if (lastTelemetry > 0) {
    statRssi.style.color = '';
  }

  if (lastCameraStatus > 0 && (now - lastCameraStatus) > DEVICE_TIMEOUT_MS) {
    yoloBadge.innerText = '⚠ CAM OFFLINE';
    yoloBadge.className = 'text-[10px] bg-rose-950/40 text-rose-400 border border-rose-800/60 px-2 py-0.5 rounded-full font-bold animate-pulse';
  }

  devkitDot.className = (lastTelemetry > 0 && (now - lastTelemetry) < DEVICE_TIMEOUT_MS)
    ? 'w-2 h-2 rounded-full bg-emerald-500'
    : 'w-2 h-2 rounded-full bg-rose-500 animate-pulse';
  camDot.className = (lastCameraStatus > 0 && (now - lastCameraStatus) < DEVICE_TIMEOUT_MS)
    ? 'w-2 h-2 rounded-full bg-emerald-500'
    : 'w-2 h-2 rounded-full bg-rose-500 animate-pulse';
}, 5000);

// ==================== LAZY-LOAD CHART.JS ====================
function loadChartLibrary() {
  if (typeof window.Chart !== 'undefined') return Promise.resolve();
  if (!chartScriptPromise) {
    chartScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'chart.umd.min.js';
      script.async = true;
      script.onload = resolve;
      script.onerror = reject;
      document.head.appendChild(script);
    });
  }
  return chartScriptPromise;
}

async function ensureChartInitialized() {
  if (chart) {
    chart.resize();
    chart.update('none');
    return;
  }
  try {
    await loadChartLibrary();
    const ctx = document.getElementById('telemetryChart').getContext('2d');
    chart = new Chart(ctx, {
      type: 'line',
      data: {
        labels: telemetryBuffer.labels,
        datasets: [
          {
            label: 'Jarak (cm)',
            data: telemetryBuffer.distances,
            yAxisID: 'yDistance',
            borderColor: '#10b981',
            backgroundColor: 'rgba(16,185,129,0.12)',
            borderWidth: 2.5,
            pointRadius: 3.5,
            tension: 0.35,
            fill: true
          },
          {
            label: 'Cahaya (lux)',
            data: telemetryBuffer.lux,
            yAxisID: 'yLux',
            borderColor: '#f59e0b',
            backgroundColor: 'rgba(245,158,11,0.12)',
            borderWidth: 2.5,
            pointRadius: 3.5,
            tension: 0.35,
            fill: true
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { ticks: { color: '#94a3b8', maxTicksLimit: 10 }, grid: { color: '#1e293b' } },
          yDistance: { type: 'linear', position: 'left', ticks: { color: '#10b981' }, grid: { color: '#1e293b' } },
          yLux: { type: 'linear', position: 'right', ticks: { color: '#f59e0b' }, grid: { drawOnChartArea: false } }
        },
        plugins: { legend: { labels: { color: '#cbd5e1' } } }
      }
    });
  } catch (err) {
    console.error('Gagal memuat Chart.js:', err);
  }
}

btnClearChart.addEventListener('click', () => {
  telemetryBuffer.labels.length = 0;
  telemetryBuffer.distances.length = 0;
  telemetryBuffer.lux.length = 0;
  if (chart) chart.update();
});

// ==================== TABS ====================
function setActiveTab(btn, page) {
  [pageDashboard, pageGallery, pageAnalytics].forEach(p => p.classList.add('hidden'));
  [tabDashboardBtn, tabGalleryBtn, tabAnalyticsBtn].forEach(b => {
    b.className = 'px-3.5 py-1.5 rounded-lg text-xs font-semibold text-slate-300 hover:text-white transition';
  });
  page.classList.remove('hidden');
  btn.className = 'px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-700 text-white transition shadow-md';

  if (page === pageAnalytics) {
    ensureChartInitialized();
  }
}
tabDashboardBtn.addEventListener('click', () => setActiveTab(tabDashboardBtn, pageDashboard));
tabGalleryBtn.addEventListener('click', () => setActiveTab(tabGalleryBtn, pageGallery));
tabAnalyticsBtn.addEventListener('click', () => setActiveTab(tabAnalyticsBtn, pageAnalytics));

// ==================== THRESHOLD CONTROLS ====================
function parseDecimalInput(rawValue) {
  return parseFloat(String(rawValue).trim().replace(',', '.'));
}

function formatDistanceThresholdLabel(distanceCm) {
  if (currentDistanceUnit === 'm') return `${(distanceCm / 100).toFixed(2)} m`;
  return `${Math.round(distanceCm)} cm`;
}

selectDistanceUnit.addEventListener('change', () => {
  const newUnit = selectDistanceUnit.value;
  const val = parseDecimalInput(inputDistanceThreshold.value);
  if (newUnit === 'm' && currentDistanceUnit === 'cm') {
    if (!isNaN(val)) inputDistanceThreshold.value = (val / 100).toFixed(2);
  } else if (newUnit === 'cm' && currentDistanceUnit === 'm') {
    if (!isNaN(val)) inputDistanceThreshold.value = Math.round(val * 100);
  }
  currentDistanceUnit = newUnit;
});

btnSaveThreshold.addEventListener('click', () => {
  const rawDist = parseDecimalInput(inputDistanceThreshold.value);
  const lux = parseDecimalInput(inputLuxThreshold.value);
  if (isNaN(rawDist) || isNaN(lux)) return;

  const distanceCm = currentDistanceUnit === 'm' ? rawDist * 100 : rawDist;
  client.publish(TOPIC_CONTROL, JSON.stringify({
    command: 'SET_THRESHOLD',
    distance_cm: Number(distanceCm.toFixed(1)),
    lux: Number(lux.toFixed(1))
  }));

  activeDistanceThreshold.innerText = formatDistanceThresholdLabel(distanceCm);
  activeLuxThreshold.innerText = `${lux} lux`;
  addLog('🎛️ Set Threshold', `Jarak: ${formatDistanceThresholdLabel(distanceCm)}, Cahaya: ${lux} lux`, 'text-emerald-400');
});

function isOnlyRatDetected(data) {
  if (data.decision !== 'RAT') return false;
  const detectedList = Array.isArray(data.detections)
    ? data.detections
    : (Array.isArray(data.classes) ? data.classes : null);
  if (detectedList && detectedList.length > 0) {
    return detectedList.every(item => {
      const label = typeof item === 'string' ? item : (item.class || item.label || item.name || '');
      const normalized = label.toLowerCase();
      return normalized === 'rat' || normalized === 'tikus' || normalized === 'mouse';
    });
  }
  return true;
}

// ==================== DISPLAY SNAPSHOT (DEDUPLIKASI) ====================
function showLatestSnapshot(url, captureId) {
  if (!url) return;
  // Hindari request gambar ganda saat TOPIC_CAMERA_STATUS & TOPIC_INFERENCE mengirim capture_id sama
  if (captureId && captureId === lastDisplayedCaptureId) return;
  lastDisplayedCaptureId = captureId || url;

  cameraStream.src = url;
  cameraStream.classList.remove('hidden');
  cameraPlaceholder.style.display = 'none';
}

// ==================== MQTT ====================
client.on('connect', () => {
  statusDot.className = 'w-2.5 h-2.5 rounded-full bg-emerald-500 shadow-[0_0_10px_#10b981]';
  statusText.innerText = 'Connected';
  client.subscribe([
    TOPIC_TELEMETRY,
    TOPIC_EVENT,
    TOPIC_ACTUATOR,
    TOPIC_CAMERA_STATUS,
    TOPIC_INFERENCE
  ]);
  client.publish(TOPIC_CONTROL, JSON.stringify({ command: 'GET_STATUS' }));
});

client.on('offline', () => {
  statusDot.className = 'w-2.5 h-2.5 rounded-full bg-red-500 animate-pulse';
  statusText.innerText = 'Disconnected';
});

client.on('message', (topic, message) => {
  let data;
  try {
    data = JSON.parse(message.toString());
  } catch {
    return;
  }

  if (topic === TOPIC_TELEMETRY) {
    lastTelemetry = Date.now();
    const isDistanceValid = typeof data.distance === 'number' && data.distance >= 0;
    distanceVal.innerText = isDistanceValid ? `${Math.round(data.distance)} cm` : '-- cm';
    ldrVal.innerText = typeof data.lux === 'number' ? `${Math.round(data.lux)} lux` : `${data.ldr_raw}`;

    if (data.dark) {
      ldrDarkBadge.innerText = 'GELAP';
      ldrDarkBadge.className = 'text-[10px] bg-amber-500/20 text-amber-400 px-2 py-0.5 rounded-full font-bold';
    } else {
      ldrDarkBadge.innerText = 'TERANG';
      ldrDarkBadge.className = 'text-[10px] bg-slate-800 text-slate-300 px-2 py-0.5 rounded-full';
    }

    if (data.rssi) statRssi.innerText = `${data.rssi} dBm`;

    const t = new Date().toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    if (telemetryBuffer.labels.length >= MAX_CHART_POINTS) {
      telemetryBuffer.labels.shift();
      telemetryBuffer.distances.shift();
      telemetryBuffer.lux.shift();
    }
    telemetryBuffer.labels.push(t);
    telemetryBuffer.distances.push(isDistanceValid ? Number(data.distance.toFixed(1)) : null);
    telemetryBuffer.lux.push(typeof data.lux === 'number' ? Number(data.lux.toFixed(1)) : data.ldr_raw);

    // Render grafik hanya ketika tab Telemetri sedang terbuka
    if (chart && !pageAnalytics.classList.contains('hidden')) {
      chart.update('none');
    }

    if (data.pir) {
      pirStatusBadge.innerText = 'MOTION';
      pirStatusBadge.className = 'px-3 py-1 rounded-full text-xs font-bold bg-rose-500/20 text-rose-400 border border-rose-500/40 animate-pulse';
      cardPir.classList.add('pir-glow');
    } else {
      pirStatusBadge.innerText = 'STANDBY';
      pirStatusBadge.className = 'px-3 py-1 rounded-full text-xs font-bold bg-slate-800 text-slate-300 border border-slate-700';
      cardPir.classList.remove('pir-glow');
    }
  }

  if (topic === TOPIC_EVENT) {
    if (data.event === 'DETECTION') playAlertSound();
    addLog(`📌 ${data.event}`, data.detail || '', 'text-slate-300');
  }

  if (topic === TOPIC_ACTUATOR) {
    if (data.buzzer) {
      actuatorBuzzerStatus.innerText = data.buzzer;
      actuatorBuzzerStatus.className = data.buzzer === 'ON' ? 'font-bold text-rose-400 animate-pulse' : 'font-bold text-slate-300';
    }
    if (data.ir_led) {
      actuatorIrStatus.innerText = data.ir_led;
      actuatorIrStatus.className = data.ir_led === 'ON' ? 'font-bold text-amber-400' : 'font-bold text-slate-300';
    }
    if (data.mode) {
      isAutoMode = data.mode === 'AUTO';
      statActiveMode.innerText = data.mode;
      btnMode.innerText = `⚙️ ${data.mode}`;
    }
    if (data.ir_mode) {
      irLedMode = data.ir_mode === 'AUTO' ? 'AUTO' : (data.ir_led === 'ON' ? 'ON' : 'OFF');
      updateIrBtn();
    }
  }

  if (topic === TOPIC_CAMERA_STATUS) {
    lastCameraStatus = Date.now();
    if (data.status === 'uploaded' && data.img_url) {
      showLatestSnapshot(data.img_url, data.capture_id);
      const label = data.decision ? `YOLO: ${data.decision}` : 'Auto Detection';
      addPhoto(data.img_url, label, data.capture_id);
    }
  }

  if (topic === TOPIC_INFERENCE) {
    lastCameraStatus = Date.now();
    const d = data.decision;
    const c = data.confidence || 0;
    if (d === 'RAT') {
      if (isOnlyRatDetected(data)) {
        todayDetections++;
        statTodayCount.innerText = `${todayDetections}`;
      }
      yoloBadge.innerText = `🐀 RAT (${Math.round(c * 100)}%)`;
      yoloBadge.className = 'text-[10px] bg-rose-500/20 text-rose-400 border border-rose-500/30 px-2 py-0.5 rounded-full font-bold animate-pulse';
      playAlertSound();
    } else {
      yoloBadge.innerText = `🧠 ${d} (${Math.round(c * 100)}%)`;
      yoloBadge.className = 'text-[10px] bg-slate-800 text-slate-300 px-2 py-0.5 rounded-full font-bold';
    }
    if (data.image_url) {
      showLatestSnapshot(data.image_url, data.capture_id);
      addPhoto(data.image_url, `YOLO: ${d}`, data.capture_id);
    }
  }
});

// ==================== EVENT LOG ====================
function addLog(event, detail, colorClass) {
  const now = new Date().toLocaleTimeString('id-ID');
  const empty = document.getElementById('no-history-msg');
  if (empty) empty.remove();

  const row = document.createElement('tr');
  row.className = 'hover:bg-slate-800/40 transition';

  const tdTime = document.createElement('td');
  tdTime.className = 'py-3 px-4 font-mono text-xs text-slate-400';
  tdTime.textContent = now;

  const tdEvent = document.createElement('td');
  tdEvent.className = `py-3 px-4 font-semibold ${colorClass}`;
  tdEvent.textContent = event;

  const tdDetail = document.createElement('td');
  tdDetail.className = 'py-3 px-4 text-slate-300 text-xs';
  tdDetail.textContent = detail;

  const tdType = document.createElement('td');
  tdType.className = 'py-3 px-4';
  tdType.innerHTML = '<span class="bg-slate-800 text-slate-300 px-2 py-0.5 rounded-full text-[10px]">LOG</span>';

  row.append(tdTime, tdEvent, tdDetail, tdType);
  historyTable.prepend(row);

  while (historyTable.children.length > MAX_LOG_ROWS) {
    historyTable.lastElementChild.remove();
  }
  applyHistoryFilter();
}

function applyHistoryFilter() {
  const query = searchHistory.value.trim().toLowerCase();
  Array.from(historyTable.children).forEach(row => {
    if (row.id === 'no-history-msg') return;
    const text = row.textContent.toLowerCase();
    row.style.display = !query || text.includes(query) ? '' : 'none';
  });
}

searchHistory.addEventListener('input', applyHistoryFilter);

// ==================== MODAL & GALLERY ====================
function updateModalTransform() {
  modalImg.style.transform = `translate(${translateX}px, ${translateY}px) scale(${currentScale})`;
  zoomLevelText.innerText = `${Math.round(currentScale * 100)}%`;
}

function resetModalZoom() {
  currentScale = 1;
  translateX = 0;
  translateY = 0;
  updateModalTransform();
}

function openModal(url, title, time) {
  currentImgUrl = url;
  modalImg.src = url;
  modalTitle.innerText = title;
  modalTime.innerText = time;
  resetModalZoom();
  photoModal.classList.remove('hidden');
  photoModal.classList.add('flex');
}

modalCloseBtn.addEventListener('click', () => {
  photoModal.classList.add('hidden');
  photoModal.classList.remove('flex');
});

btnZoomIn.addEventListener('click', () => {
  currentScale = Math.min(4, currentScale + 0.25);
  updateModalTransform();
});

btnZoomOut.addEventListener('click', () => {
  currentScale = Math.max(1, currentScale - 0.25);
  if (currentScale === 1) {
    translateX = 0;
    translateY = 0;
  }
  updateModalTransform();
});

btnZoomReset.addEventListener('click', resetModalZoom);

modalImgContainer.addEventListener('mousedown', (e) => {
  if (currentScale <= 1) return;
  isDragging = true;
  startX = e.clientX - translateX;
  startY = e.clientY - translateY;
});

window.addEventListener('mousemove', (e) => {
  if (!isDragging) return;
  translateX = e.clientX - startX;
  translateY = e.clientY - startY;
  updateModalTransform();
});

window.addEventListener('mouseup', () => {
  isDragging = false;
});

modalDownloadBtn.addEventListener('click', () => {
  if (!currentImgUrl) return;
  const link = document.createElement('a');
  link.href = currentImgUrl;
  link.download = currentImgUrl.split('/').pop() || 'snapshot.jpg';
  document.body.appendChild(link);
  link.click();
  link.remove();
});

function addPhoto(url, label, captureId) {
  if (!url) return;
  if (captureId && photoCaptureIds.has(captureId)) return;
  if (captureId) photoCaptureIds.add(captureId);

  const now = new Date().toLocaleTimeString('id-ID');
  const empty = document.getElementById('no-photo-msg');
  if (empty) empty.remove();

  totalPhotos++;
  tabPhotoCount.textContent = String(totalPhotos);

  const card = document.createElement('div');
  card.className =
    'group relative bg-slate-900 rounded-xl overflow-hidden ' +
    'border border-slate-800 cursor-pointer transition hover:-translate-y-1';

  const image = document.createElement('img');
  image.src = url;
  image.alt = label || 'Snapshot RatHush';
  image.width = 320;
  image.height = 180;
  image.loading = 'lazy';
  image.decoding = 'async';
  image.className = 'w-full h-36 object-cover';

  const caption = document.createElement('div');
  caption.className = 'p-2 bg-slate-950/90 text-xs';

  const title = document.createElement('span');
  title.className =
    'font-semibold text-emerald-400 text-[11px] block truncate';
  title.textContent = label || 'Snapshot';

  const timestamp = document.createElement('span');
  timestamp.className = 'text-[9px] text-slate-400 font-mono';
  timestamp.textContent = now;

  caption.append(title, timestamp);
  card.append(image, caption);
  card.addEventListener('click', () => openModal(url, label, now));
  photoGallery.prepend(card);

  while (photoGallery.children.length > MAX_GALLERY_ITEMS) {
    photoGallery.lastElementChild.remove();
  }
}
// ==================== CONTROLS ====================
document.getElementById('btn-capture').addEventListener('click', () =>
  client.publish(TOPIC_CONTROL, JSON.stringify({ command: 'CAPTURE' }))
);
document.getElementById('btn-buzzer').addEventListener('click', () =>
  client.publish(TOPIC_CONTROL, JSON.stringify({ command: 'BUZZER_ON' }))
);

const btnIrLed = document.getElementById('btn-ir-led');
function updateIrBtn() {
  btnIrLed.innerText = `💡 IR: ${irLedMode}`;
}
btnIrLed.addEventListener('click', () => {
  irLedMode = irLedMode === 'AUTO' ? 'ON' : (irLedMode === 'ON' ? 'OFF' : 'AUTO');
  const cmd = irLedMode === 'AUTO' ? 'IR_AUTO' : (irLedMode === 'ON' ? 'IR_ON' : 'IR_OFF');
  client.publish(TOPIC_CONTROL, JSON.stringify({ command: cmd }));
  updateIrBtn();
});

btnMode.addEventListener('click', () => {
  isAutoMode = !isAutoMode;
  client.publish(TOPIC_CONTROL, JSON.stringify({ command: isAutoMode ? 'MODE_AUTO' : 'MODE_MANUAL' }));
  btnMode.innerText = `⚙️ ${isAutoMode ? 'AUTO' : 'MANUAL'}`;
  statActiveMode.innerText = isAutoMode ? 'AUTO' : 'MANUAL';
});

btnClearHistory.addEventListener('click', () => {
  historyTable.innerHTML = '<tr id="no-history-msg"><td colspan="4" class="py-6 text-center text-slate-400 text-xs italic">Belum ada event.</td></tr>';
});

btnClearGallery.addEventListener('click', () => {
  totalPhotos = 0;
  photoCaptureIds.clear();
  tabPhotoCount.innerText = '0';
  photoGallery.innerHTML = '<div id="no-photo-msg" class="col-span-full py-16 text-center text-slate-400 text-xs italic border border-dashed border-slate-800 rounded-xl">Belum ada foto.</div>';
});

// ==================== BROWSER METRICS HEARTBEAT ====================
setInterval(() => {
  if (!client || !client.connected || document.hidden) return;
  const activeTab = !pageGallery.classList.contains('hidden')
    ? 'Gallery'
    : (!pageAnalytics.classList.contains('hidden') ? 'Telemetry' : 'Dashboard');

  client.publish(TOPIC_BROWSER_METRICS, JSON.stringify({
    host: window.location.host,
    protocol: window.location.protocol.replace(':', '').toUpperCase(),
    tab: activeTab,
    ts: Date.now()
  }));
}, 10000);
