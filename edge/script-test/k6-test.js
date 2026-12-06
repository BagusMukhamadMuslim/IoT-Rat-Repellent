import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

const BASE_URL = (__ENV.BASE_URL || 'http://127.0.0.1:5000').replace(/\/+$/, '');
const SAMPLE_IMAGE_PATH = __ENV.SAMPLE_IMAGE_PATH || './sample.jpg';
const PROFILE = (__ENV.K6_PROFILE || 'load').toLowerCase();
const UPLOAD_RATE = Number(__ENV.UPLOAD_RATE || '0.4');
const MAX_UPLOAD_VUS = Number(__ENV.MAX_UPLOAD_VUS || '4');

const imgBytes = open(SAMPLE_IMAGE_PATH, 'b');

const healthMs = new Trend('rathush_health_ms', true);
const webMs = new Trend('rathush_web_ms', true);
const uploadHttpMs = new Trend('rathush_upload_http_ms', true);
const edgeInferMs = new Trend('rathush_edge_infer_ms', true);
const edgeTotalMs = new Trend('rathush_edge_total_ms', true);
const uploadFailRate = new Rate('rathush_upload_fail_rate');
const ratDecisions = new Counter('rathush_decision_rat_count');

function buildOptions() {
  if (PROFILE === 'smoke') {
    return {
      vus: 1,
      iterations: 3,
      thresholds: {
        http_req_failed: ['rate==0'],
        rathush_upload_fail_rate: ['rate==0'],
      },
    };
  }

  return {
    scenarios: {
      dashboard_and_health: {
        executor: 'ramping-vus',
        startVUs: 1,
        stages: [
          { duration: '30s', target: 5 },
          { duration: '1m', target: 15 },
          { duration: '30s', target: 0 },
        ],
        exec: 'checkDashboardAndHealth',
      },
      yolo_upload_stream: {
        executor: 'constant-arrival-rate',
        rate: Math.max(1, Math.round(UPLOAD_RATE * 4)),
        timeUnit: '4s',
        duration: '2m',
        preAllocatedVUs: 2,
        maxVUs: MAX_UPLOAD_VUS,
        exec: 'postCameraUpload',
      },
    },
    thresholds: {
      http_req_failed: ['rate<0.05'],
      rathush_upload_fail_rate: ['rate<0.05'],
      rathush_health_ms: ['p(95)<1500'],
      rathush_upload_http_ms: ['p(95)<12000'],
    },
  };
}

export const options = buildOptions();

export function checkDashboardAndHealth() {
  const hRes = http.get(`${BASE_URL}/health`, {
    tags: { route: 'health' },
    timeout: '10s',
  });
  healthMs.add(hRes.timings.duration);
  check(hRes, {
    'GET /health -> 200': (r) => r.status === 200,
    'GET /health -> status ok': (r) => {
      try {
        return r.json('status') === 'ok';
      } catch (_) {
        return false;
      }
    },
  });

  const wRes = http.get(`${BASE_URL}/`, {
    tags: { route: 'web' },
    timeout: '15s',
  });
  webMs.add(wRes.timings.duration);
  check(wRes, {
    'GET / -> 200': (r) => r.status === 200,
    'GET / -> title RatHush': (r) => Boolean(r.body && r.body.includes('RatHush')),
  });

  sleep(1);
}

export function postCameraUpload() {
  const captureId = `k6_vu${__VU}_it${__ITER}_${Date.now()}`;
  const res = http.post(
    `${BASE_URL}/upload?capture_id=${encodeURIComponent(captureId)}`,
    imgBytes,
    {
      headers: {
        'Content-Type': 'image/jpeg',
        'X-Capture-ID': captureId,
      },
      tags: { route: 'upload' },
      timeout: '45s',
    }
  );

  uploadHttpMs.add(res.timings.duration);

  let valid = false;
  if (res.status === 200) {
    try {
      const body = res.json();
      valid = Boolean(body && body.decision && body.metrics);
      if (body && body.decision === 'RAT') {
        ratDecisions.add(1);
      }
      if (body && body.metrics) {
        if (typeof body.metrics.infer_ms === 'number') {
          edgeInferMs.add(body.metrics.infer_ms);
        }
        if (typeof body.metrics.total_edge_ms === 'number') {
          edgeTotalMs.add(body.metrics.total_edge_ms);
        }
      }
    } catch (_) {
      valid = false;
    }
  }

  check(res, {
    'POST /upload -> 200 & payload valid': () => valid,
  });
  uploadFailRate.add(!valid);

  sleep(0.5);
}
export default function () {
  checkDashboardAndHealth();
  postCameraUpload();
}
