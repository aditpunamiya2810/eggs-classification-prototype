'use strict';

const $ = id => document.getElementById(id);

const DEFAULT_LIMITS = {
  image_max_bytes: 3 * 1024 ** 2,
  image_max_pixels: 2100000,
  browser_video_max_bytes: 500000000,
  browser_video_max_seconds: 90,
  browser_video_max_samples: 450,
  server_video_max_bytes: 3 * 1024 ** 2,
  server_video_max_seconds: 10,
  server_video_max_frames: 120
};

const state = {
  limits: { ...DEFAULT_LIMITS },
  model: null,
  file: null,
  url: null,
  stream: null,
  running: false,
  busy: false,
  generation: 0,
  controller: null,
  logs: [],
  runId: null
};

function status(message, error = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', error);
}

function clearResult() {
  $('resultTitle').textContent = 'No result yet.';
  $('resultImage').hidden = true;
  $('resultImage').removeAttribute('src');
  $('counts').textContent = '';
  $('resultNotes').textContent = '';
  $('saveResult').hidden = true;
  $('saveResult').removeAttribute('href');
}

function updateButton() {
  const source = $('sourceMode').value;

  $('analyze').textContent = state.running
    ? 'Stop'
    : source === 'camera'
      ? 'Start camera'
      : source === 'video'
        ? 'Analyze video'
        : 'Analyze image';

  $('analyze').classList.toggle('stop', state.running);

  $('analyze').disabled = state.busy || (
    !state.running && (
      !state.model ||
      (source !== 'camera' && !state.file)
    )
  );

  $('clearLog').disabled = state.running || !state.logs.length;
}

function stop() {
  state.generation++;
  state.running = false;
  state.busy = false;

  state.controller?.abort();
  state.controller = null;

  $('sourceVideo').pause();

  if (state.stream) {
    state.stream.getTracks().forEach(track => track.stop());
    state.stream = null;
    $('sourceVideo').srcObject = null;
  }

  updateButton();
}

async function jsonResponse(response, fallback = 'Request failed.') {
  if (response.status === 413) {
    throw new Error(
      'Upload rejected: the request is too large. ' +
      'For large videos choose “Sample selected frames from your device”.'
    );
  }

  let result;

  try {
    result = await response.json();
  } catch {
    throw new Error(
      `The server returned an unreadable response ` +
      `(HTTP ${response.status || 'unknown'}). ` +
      'Check deployment logs or try again.'
    );
  }

  if (!response.ok) {
    throw new Error(
      typeof result.detail === 'string'
        ? result.detail
        : `${fallback} HTTP ${response.status || 'unknown'}.`
    );
  }

  return result;
}

async function api(url, options = {}) {
  return jsonResponse(await fetch(url, options));
}

function videoMethod() {
  return $('videoMethod').value || 'sampled';
}

function updateVideoHint() {
  const sampled = videoMethod() === 'sampled';
  const limits = state.limits;

  $('videoSettings').hidden = $('sourceMode').value !== 'video';
  $('samplingSettings').hidden = !sampled;

  $('videoHint').textContent = sampled
    ? (
      `Up to ${limits.browser_video_max_bytes / 1000000} MB and ` +
      `${limits.browser_video_max_seconds} seconds. ` +
      'Only sampled images are sent to the server. ' +
      'This does not analyze every frame. Keep this tab open; ' +
      'processing can take longer than playback.'
    )
    : (
      'Every decoded frame is analyzed on the server. Upload limit: ' +
      `${(limits.server_video_max_bytes / 1024 ** 2).toFixed(1)} MiB, ` +
      `${limits.server_video_max_seconds} seconds, ` +
      `${limits.server_video_max_frames} frames. ` +
      'Use sampling for larger files.'
    );
}

function validateVideo(file, video, method = videoMethod()) {
  const sampled = method === 'sampled';
  const limits = state.limits;

  const bytes = sampled
    ? limits.browser_video_max_bytes
    : limits.server_video_max_bytes;

  const seconds = sampled
    ? limits.browser_video_max_seconds
    : limits.server_video_max_seconds;

  if (file.size > bytes) {
    throw new Error(
      sampled
        ? `Video exceeds ${bytes / 1000000} MB. Choose a smaller file.`
        : (
          'This video is too large for server upload. ' +
          'Choose “Sample selected frames from your device”.'
        )
    );
  }

  if (!Number.isFinite(video.duration) || video.duration <= 0) {
    throw new Error(
      'Could not read video duration. Export as H.264 MP4 and try again.'
    );
  }

  if (video.duration > seconds + 0.001) {
    throw new Error(
      `Video exceeds ${seconds} seconds. Trim it first` +
      (sampled ? '.' : ' or choose browser sampling.')
    );
  }
}

function hydrate(payload) {
  state.limits = { ...DEFAULT_LIMITS, ...payload.limits };
  updateVideoHint();

  if (!payload.loaded || !payload.model) return;

  state.model = payload.model;
  $('confidence').value = state.model.profile.confidence;

  $('modelStatus').textContent = state.model.pipeline
    ? (
      'Model ready' +
      (
        state.model.classifier_loaded
          ? ' · detector and fertility classifier'
          : ' · detector only'
      ) +
      '.'
    )
    : (
      'Legacy model loaded. Its labels are experimental; ' +
      'use the two-stage deployment ZIP for the new pipeline.'
    );

  $('modelStatus').classList.remove('error');

  status('Choose a source and click Analyze.');
  updateButton();
}

function resetMedia(resetInput = true) {
  stop();

  state.busy = false;
  state.file = null;

  clearResult();
  $('setupConfirmed').checked = false;

  if (state.url) {
    URL.revokeObjectURL(state.url);
    state.url = null;
  }

  $('sourceImage').removeAttribute('src');
  $('sourceImage').hidden = true;

  $('sourceVideo').removeAttribute('src');
  $('sourceVideo').load();
  $('sourceVideo').hidden = true;

  $('sourcePreview').hidden = true;

  if (resetInput) $('mediaFile').value = '';
}

$('sourceMode').onchange = () => {
  resetMedia();

  const mode = $('sourceMode').value;
  updateVideoHint();

  $('mediaFile').hidden = mode === 'camera';
  $('mediaLabel').hidden = mode === 'camera';

  $('mediaFile').accept = mode === 'video' ? 'video/*' : 'image/*';
  $('mediaLabel').textContent = (
    mode === 'video' ? 'Choose a video' : 'Choose an image'
  );

  status(
    mode === 'camera'
      ? 'Click Start camera and allow camera access.'
      : 'Choose a file to inspect.'
  );

  updateButton();
};

$('captureMode').onchange = () => {
  stop();
  clearResult();

  $('setupConfirmed').checked = false;

  const tray = $('captureMode').value === 'tray';

  $('experimentalTray').checked = false;
  $('experimentalLabel').hidden = !tray;
  $('confirmationLabel').hidden = tray;

  $('modeHint').textContent = tray
    ? (
      'Tray mode detects eggs. Optional fertility predictions are ' +
      'experimental and require candling confirmation.'
    )
    : 'Use one fully visible egg at a fixed candling station.';

  status('Capture mode changed. Analyze again.');
};

$('mediaFile').onchange = async () => {
  const file = $('mediaFile').files[0];
  if (!file) return;

  resetMedia(false);

  if (
    $('sourceMode').value === 'video' &&
    file.size > state.limits.browser_video_max_bytes
  ) {
    status(
      `Video exceeds ${state.limits.browser_video_max_bytes / 1000000} MB.`,
      true
    );
    updateButton();
    return;
  }

  if (
    $('sourceMode').value === 'image' &&
    file.size > state.limits.image_max_bytes
  ) {
    status(
      `Image exceeds ` +
      `${(state.limits.image_max_bytes / 1024 ** 2).toFixed(1)} MiB. ` +
      'Resize or compress it first.',
      true
    );
    updateButton();
    return;
  }

  state.file = file;
  state.url = URL.createObjectURL(file);

  const generation = state.generation;

  state.busy = true;
  updateButton();

  $('sourcePreview').hidden = false;
  $('sourcePreview').open = true;

  try {
    if ($('sourceMode').value === 'image') {
      $('sourceImage').src = state.url;
      await $('sourceImage').decode();

      if (generation !== state.generation) return;

      $('sourceImage').hidden = false;
    } else {
      const video = $('sourceVideo');

      video.hidden = false;
      video.controls = true;

      const controller = new AbortController();
      state.controller = controller;

      await new Promise((resolve, reject) => {
        let timeout;

        const cleanup = () => {
          clearTimeout(timeout);
          video.onloadedmetadata = null;
          video.onerror = null;
          controller.signal.removeEventListener('abort', cancel);
        };

        const finish = error => {
          cleanup();
          error ? reject(error) : resolve();
        };

        const cancel = () => finish(abortError());

        video.onloadedmetadata = () => finish();

        video.onerror = () => finish(
          new Error(
            'This browser cannot open the video codec. ' +
            'Export as H.264 MP4 and try again.'
          )
        );

        controller.signal.addEventListener(
          'abort', cancel, { once: true }
        );

        timeout = setTimeout(
          () => finish(
            new Error(
              'Video metadata took too long to load. ' +
              'Export as H.264 MP4 and try again.'
            )
          ),
          20000
        );

        video.src = state.url;
        video.load();
      });

      validateVideo(file, video);

      if (generation !== state.generation) return;
    }

    status(
      $('sourceMode').value === 'video'
        ? (
          `Video ready (` +
          `${videoMethod() === 'sampled' ? 'sampled images' : 'every decoded frame'}` +
          '). Confirm the candling setup if applicable, then analyze.'
        )
        : (
          'Source ready. Confirm the candling setup if applicable, ' +
          'then analyze.'
        )
    );
  } catch (error) {
    if (generation === state.generation) {
      state.file = null;
      status(error.message, true);
    }
  } finally {
    if (generation === state.generation) {
      state.busy = false;
      updateButton();
    }
  }
};

async function sampledImage() {
  if ($('sourceMode').value === 'image') {
    return { blob: state.file, captured_at_utc: null };
  }

  const video = $('sourceVideo');
  const w = video.videoWidth;
  const h = video.videoHeight;

  if (!w || !h) {
    throw new Error('No camera/video frame is available yet.');
  }

  const scale = Math.min(
    1,
    1920 / Math.max(w, h),
    Math.sqrt(state.limits.image_max_pixels / (w * h))
  );

  const canvas = $('captureCanvas');

  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);

  const captured_at_utc = new Date().toISOString();

  canvas.getContext('2d').drawImage(
    video, 0, 0, canvas.width, canvas.height
  );

  return new Promise((resolve, reject) => {
    canvas.toBlob(
      blob => blob
        ? resolve({ blob, captured_at_utc })
        : reject(new Error('Could not capture the frame.')),
      'image/jpeg',
      .95
    );
  });
}

function showResult(frame) {
  const url = frame.annotated_jpeg
    ? 'data:image/jpeg;base64,' + frame.annotated_jpeg
    : null;

  if (url) {
    $('resultImage').src = url;
    $('resultImage').hidden = false;
    $('saveResult').href = url;
    $('saveResult').hidden = false;
  }

  $('resultTitle').textContent = frame.total === 0
    ? 'No eggs detected'
    : frame.total === 1
      ? '1 egg detected'
      : `${frame.total} eggs detected`;

  const c = frame.counts || {};

  $('counts').textContent = state.model.pipeline
    ? (
      `Fertile: ${c.Fertile || 0} · ` +
      `Infertile: ${c.Infertile || 0} · ` +
      `Unable to assess: ${c['Unable to assess'] || 0}`
    )
    : Object.entries(c)
      .map(([label, count]) => `${label}: ${count}`)
      .join(' · ');

  const notes = [
    ...new Set(
      frame.detections.flatMap(d => [
        ...(d.assessment_warnings || []),
        ...(d.assessment_issues || [])
      ])
    )
  ];

  if (frame.experimental_tray_classification) {
    notes.unshift(
      'EXPERIMENTAL tray classifications: not validated on trays.'
    );
  } else if (frame.capture_mode === 'tray' && state.model.pipeline) {
    notes.unshift('Tray fertility classification is off.');
  }

  if (!frame.total) {
    notes.unshift('No detection does not mean the tray is empty.');
  }

  if (frame.invalid_boxes_discarded) {
    notes.push(
      `${frame.invalid_boxes_discarded} invalid box(es) excluded.`
    );
  }

  $('resultNotes').textContent = notes.slice(0, 3).join(' ');
  $('sourcePreview').open = false;
}

async function inspect(generation) {
  const sample = await sampledImage();
  const blob = sample.blob;

  if (generation !== state.generation) return;

  if (blob.size > state.limits.image_max_bytes) {
    throw new Error(
      'The image is too large. Resize or compress it first.'
    );
  }

  const form = new FormData();

  form.append('image', blob, state.file?.name || 'frame.jpg');
  form.append('confidence', $('confidence').value);
  form.append('capture_mode', $('captureMode').value);
  form.append(
    'setup_confirmed', String($('setupConfirmed').checked)
  );
  form.append(
    'experimental_tray', String($('experimentalTray').checked)
  );
  form.append('return_image', 'true');

  state.controller = new AbortController();

  const frame = await api('/api/predict', {
    method: 'POST',
    body: form,
    signal: state.controller.signal
  });

  if (generation !== state.generation) return;

  frame.captured_at_utc = sample.captured_at_utc;

  recordFrame(frame);
  showResult(frame);
  status('Analysis complete. Results are model predictions.');
}

$('analyze').onclick = async () => {
  if (state.running) {
    stop();
    status('Stopped. The last analyzed frame is shown.');
    return;
  }

  state.running = true;
  state.runId = (
    new Date().toISOString() + '-' + String(state.generation + 1)
  );

  const generation = ++state.generation;
  updateButton();

  try {
    const mode = $('sourceMode').value;
    const video = $('sourceVideo');

    if (mode === 'video') {
      await analyzeVideo(generation);
      return;
    }

    if (mode === 'camera') {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error(
          'Camera access requires HTTPS, or localhost for local testing.'
        );
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 1920 },
          height: { ideal: 1080 }
        },
        audio: false
      });

      if (generation !== state.generation) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }

      state.stream = stream;

      video.srcObject = stream;
      video.hidden = false;
      video.controls = false;

      $('sourcePreview').hidden = false;
      await video.play();
    }

    do {
      if (generation !== state.generation) break;

      status('Analyzing…');
      await inspect(generation);

      if (mode === 'image') break;

      await new Promise(resolve => setTimeout(resolve, 120));
    } while (
      state.running &&
      generation === state.generation
    );
  } catch (error) {
    if (
      generation === state.generation &&
      error.name !== 'AbortError'
    ) {
      status(error.message, true);
    }
  } finally {
    if (generation === state.generation) stop();
  }
};

window.addEventListener('pagehide', () => {
  stop();
  if (state.url) URL.revokeObjectURL(state.url);
});

api('/api/status')
  .then(payload => {
    state.limits = { ...DEFAULT_LIMITS, ...payload.limits };
    updateVideoHint();

    if (payload.loaded) {
      hydrate(payload);
    } else {
      status('Models are not ready. Check the server startup log.');
    }
  })
  .catch(() => {
    status('Server unavailable. Refresh after startup finishes.', true);
  });

$('experimentalTray').onchange = () => {
  stop();
  clearResult();

  $('setupConfirmed').checked = false;

  $('confirmationLabel').hidden = (
    $('captureMode').value === 'tray' &&
    !$('experimentalTray').checked
  );

  status(
    $('experimentalTray').checked
      ? (
        'Experimental tray predictions enabled. ' +
        'Confirm that the eggs are candled before analysis.'
      )
      : 'Tray fertility classification is off.'
  );
};

function csvValue(value) {
  let text = String(value ?? '');

  if (/^[=+@\-\t\r]/.test(text)) {
    text = "'" + text;
  }

  return '"' + text.replaceAll('"', '""') + '"';
}

function buildCsv(rows) {
  if (!rows.length) return '';

  const keys = Object.keys(rows[0]);

  return '\ufeff' + [
    keys.map(csvValue).join(','),
    ...rows.map(row => (
      keys.map(key => csvValue(row[key])).join(',')
    ))
  ].join('\r\n');
}

function recordFrame(frame) {
  const c = frame.counts || {};

  state.logs.push({
    run_id: state.runId,
    frame_number: state.logs.length + 1,
    source: $('sourceMode').value,
    source_name: frame.source_name || state.file?.name || 'camera',
    source_frame_number: frame.source_frame_number ?? '',
    processed_at_utc: (
      frame.processed_at_utc || new Date().toISOString()
    ),
    captured_at_utc: frame.captured_at_utc || '',
    video_time_seconds: frame.video_time_seconds ?? '',
    video_timestamp_basis: frame.video_timestamp_basis || '',
    processing_mode: (
      frame.processing_mode ||
      (
        $('sourceMode').value === 'video'
          ? 'server_every_frame'
          : $('sourceMode').value
      )
    ),
    sample_number: frame.sample_number ?? '',
    requested_video_time_seconds: (
      frame.requested_video_time_seconds ?? ''
    ),
    sampling_rate_fps: frame.sampling_rate_fps ?? '',
    capture_mode: frame.capture_mode || $('captureMode').value,
    eggs: frame.total,
    fertile: c.Fertile || 0,
    infertile: c.Infertile || 0,
    unable_to_assess: c['Unable to assess'] || 0,
    experimental_tray: Boolean(
      frame.experimental_tray_classification
    ),
    model: state.model?.name || '',
    egg_results: JSON.stringify(
      frame.detections.map((d, index) => ({
        egg_in_frame: d.egg_index ?? index + 1,
        label: d.label,
        detector_score: d.confidence,
        fertility_score: d.fertility_confidence ?? null,
        fertility_status: d.fertility_status || 'unassessed',
        experimental: Boolean(d.experimental),
        box: d.box,
        reasons: d.assessment_issues || []
      }))
    )
  });

  $('logRows').replaceChildren();

  for (const row of state.logs.slice(-8)) {
    const tr = document.createElement('tr');

    const values = [
      row.frame_number,
      row.processed_at_utc.slice(11, 23),
      row.video_time_seconds === ''
        ? '—'
        : Number(row.video_time_seconds).toFixed(3) + ' s',
      row.eggs,
      row.fertile,
      row.infertile,
      row.unable_to_assess
    ];

    for (const value of values) {
      const td = document.createElement('td');
      td.textContent = String(value);
      tr.append(td);
    }

    $('logRows').append(tr);
  }

  $('logInfo').textContent = (
    `${state.logs.length} analyzed frame(s) logged, ` +
    'including zero-egg frames. Latest processing time: ' +
    `${state.logs.at(-1).processed_at_utc}. ` +
    'Egg numbers reset within each frame; they are not tracked identities.'
  );

  $('downloadLog').disabled = false;
  $('clearLog').disabled = state.running;
}

$('downloadLog').onclick = () => {
  const blob = new Blob(
    [buildCsv(state.logs)],
    { type: 'text/csv;charset=utf-8' }
  );

  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');

  link.href = url;
  link.download = 'eggscope_frame_log.csv';

  document.body.append(link);
  link.click();
  link.remove();

  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

$('clearLog').onclick = () => {
  if (state.running) return;

  state.logs = [];
  $('logRows').replaceChildren();
  $('downloadLog').disabled = true;
  $('clearLog').disabled = true;

  $('logInfo').textContent = (
    'Log cleared. Download your CSV before closing or refreshing this page.'
  );
};

async function analyzeServerVideo(generation) {
  const form = new FormData();

  form.append('video', state.file, state.file.name);
  form.append('confidence', $('confidence').value);
  form.append('capture_mode', $('captureMode').value);
  form.append(
    'setup_confirmed', String($('setupConfirmed').checked)
  );
  form.append(
    'experimental_tray', String($('experimentalTray').checked)
  );

  state.controller = new AbortController();

  status(
    'Uploading video. Every decoded frame will be analyzed in order…'
  );

  const response = await fetch('/api/video/predict', {
    method: 'POST',
    body: form,
    signal: state.controller.signal
  });

  if (!response.ok) {
    await jsonResponse(response, 'Video analysis failed.');
  }

  if (!response.body) {
    throw new Error('The video response has no data. Try again.');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();

  let buffer = '';
  let total = null;
  let complete = false;

  function packet(line) {
    if (!line.trim() || generation !== state.generation) return;

    const event = JSON.parse(line);

    if (event.type === 'error') {
      throw new Error(
        event.detail || event.message || 'Video processing stopped.'
      );
    }

    if (event.type === 'start') {
      total = event.reported_total_frames;
    }

    if (event.type === 'frame') {
      recordFrame(event.frame);
      showResult(event.frame);

      status(
        `Analyzed video frame ${event.frame.source_frame_number}` +
        `${total ? ' / ' + total : ''}. ` +
        'Processing every decoded frame.'
      );
    }

    if (event.type === 'complete') {
      complete = true;

      status(
        event.reported_count_matches === false
          ? (
            `Processed ${event.frames_processed} frames; ` +
            `decoder reported ${total}. The video may be incomplete. ` +
            'Download the log and check the file.'
          )
          : (
            `Finished: ${event.frames_processed} video frames analyzed. ` +
            'Download the CSV log.'
          ),
        event.reported_count_matches === false
      );
    }
  }

  try {
    while (generation === state.generation) {
      const { value, done } = await reader.read();

      if (done) {
        buffer += decoder.decode();

        if (buffer.trim()) packet(buffer);
        break;
      }

      buffer += decoder.decode(value, { stream: true });

      let newline;

      while ((newline = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, newline);
        buffer = buffer.slice(newline + 1);
        packet(line);
      }
    }

    if (generation === state.generation && !complete) {
      throw new Error(
        'Video stream ended early. The CSV contains only ' +
        'the frames analyzed so far.'
      );
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

$('videoMethod').onchange = () => {
  stop();
  clearResult();
  updateVideoHint();

  status(
    'Video analysis mode changed. Click Analyze video to start a new run.'
  );
};

$('sampleRate').onchange = () => {
  stop();
  clearResult();

  status(
    'Sampling rate changed. Click Analyze video to start a new run.'
  );
};

function abortError() {
  return Object.assign(
    new Error('Analysis stopped.'),
    { name: 'AbortError' }
  );
}

function checkActive(generation, signal) {
  if (generation !== state.generation || signal.aborted) {
    throw abortError();
  }
}

function sampleTimes(duration, rate, maxSamples) {
  if (
    !Number.isFinite(duration) ||
    duration <= 0 ||
    ![1, 2, 5].includes(rate)
  ) {
    throw new Error('Invalid video duration or sampling rate.');
  }

  const count = Math.ceil(duration * rate);

  if (count > maxSamples) {
    throw new Error(
      'Too many samples. Choose a lower sampling rate.'
    );
  }

  return Array.from(
    { length: count },
    (_, index) => index / rate
  );
}

function waitForSeek(video, target, signal) {
  return new Promise((resolve, reject) => {
    let timeout;

    const cleanup = () => {
      clearTimeout(timeout);
      video.removeEventListener('seeked', ready);
      video.removeEventListener('loadeddata', ready);
      video.removeEventListener('error', failed);
      signal.removeEventListener('abort', aborted);
    };

    const finish = error => {
      cleanup();
      error ? reject(error) : resolve();
    };

    const ready = () => {
      if (
        !video.seeking &&
        video.readyState >= 2 &&
        Math.abs(video.currentTime - target) < 0.1
      ) {
        finish();
      }
    };

    const failed = () => finish(
      new Error(
        'Could not decode this video frame. ' +
        'Export as H.264 MP4 and retry.'
      )
    );

    const aborted = () => finish(abortError());

    if (signal.aborted) {
      reject(abortError());
      return;
    }

    video.addEventListener('seeked', ready);
    video.addEventListener('loadeddata', ready);
    video.addEventListener('error', failed);
    signal.addEventListener('abort', aborted, { once: true });

    timeout = setTimeout(
      () => finish(
        new Error(
          'Video seeking timed out. Export as H.264 MP4 and retry.'
        )
      ),
      20000
    );

    try {
      video.currentTime = target;
      ready();
    } catch (error) {
      finish(error);
    }
  });
}

function delay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(abortError());
      return;
    }

    const onAbort = () => {
      clearTimeout(timer);
      reject(abortError());
    };

    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);

    signal.addEventListener('abort', onAbort, { once: true });
  });
}

async function videoFrameBlob(video) {
  const w = video.videoWidth;
  const h = video.videoHeight;

  if (!w || !h) {
    throw new Error(
      'No decoded video frame is available. ' +
      'Export as H.264 MP4 and retry.'
    );
  }

  const scale = Math.min(
    1,
    1920 / Math.max(w, h),
    Math.sqrt(state.limits.image_max_pixels / (w * h))
  );

  const canvas = $('captureCanvas');

  canvas.width = Math.max(1, Math.floor(w * scale));
  canvas.height = Math.max(1, Math.floor(h * scale));

  const context = canvas.getContext('2d');

  if (!context) {
    throw new Error('This browser cannot capture video frames.');
  }

  context.drawImage(
    video, 0, 0, canvas.width, canvas.height
  );

  for (const quality of [0.88, 0.75, 0.6]) {
    const blob = await new Promise(resolve => {
      canvas.toBlob(resolve, 'image/jpeg', quality);
    });

    if (blob && blob.size <= state.limits.image_max_bytes) {
      return blob;
    }
  }

  throw new Error(
    'A sampled image is too large. ' +
    'Reduce the source resolution and retry.'
  );
}

async function sendVideoSample(blob, options, signal) {
  for (let attempt = 0; attempt < 4; attempt++) {
    const form = new FormData();

    form.append('image', blob, 'video-sample.jpg');

    for (const [key, value] of Object.entries(options)) {
      form.append(key, String(value));
    }

    const response = await fetch('/api/predict', {
      method: 'POST',
      body: form,
      signal
    });

    if (response.status === 429 && attempt < 3) {
      await response.body?.cancel().catch(() => {});

      const advertised = Number(
        response.headers?.get('Retry-After')
      );

      const wait = (
        Number.isFinite(advertised) && advertised > 0
          ? Math.min(advertised, 60) * 1000
          : 1000 * 2 ** attempt
      );

      await delay(wait, signal);
      continue;
    }

    return jsonResponse(
      response,
      'Sample analysis failed. Completed samples remain in the CSV.'
    );
  }
}

async function analyzeVideo(generation) {
  const file = state.file;
  const video = $('sourceVideo');
  const method = videoMethod();

  if (!file) throw new Error('Choose a video first.');

  validateVideo(file, video, method);

  if (method === 'server') {
    await analyzeServerVideo(generation);
    return;
  }

  const rate = Number($('sampleRate').value || 2);

  const times = sampleTimes(
    video.duration,
    rate,
    state.limits.browser_video_max_samples
  );

  const controller = new AbortController();
  state.controller = controller;

  const signal = controller.signal;

  const options = {
    confidence: $('confidence').value,
    capture_mode: $('captureMode').value,
    setup_confirmed: $('setupConfirmed').checked,
    experimental_tray: $('experimentalTray').checked,
    return_image: true
  };

  let completed = 0;

  video.pause();
  video.controls = false;

  status(
    `Preparing ${times.length} sampled images at ${rate}/second. ` +
    'The full video stays on your device.'
  );

  try {
    for (let index = 0; index < times.length; index++) {
      checkActive(generation, signal);

      const started = Date.now();
      const target = times[index];

      status(
        `Analyzing sample ${index + 1}/${times.length} ` +
        `at ${target.toFixed(2)} s. Keep this tab open.`
      );

      await waitForSeek(video, target, signal);
      checkActive(generation, signal);

      const actual = video.currentTime;
      const blob = await videoFrameBlob(video);

      checkActive(generation, signal);

      const frame = await sendVideoSample(
        blob, options, signal
      );

      checkActive(generation, signal);

      Object.assign(frame, {
        sample_number: index + 1,
        source_frame_number: null,
        video_time_seconds: actual,
        requested_video_time_seconds: target,
        video_timestamp_basis: 'browser_seek_position',
        sampling_rate_fps: rate,
        processing_mode: 'browser_sampled',
        source_name: file.name
      });

      recordFrame(frame);
      showResult(frame);
      completed++;

      $('logInfo').textContent = (
        `${completed}/${times.length} samples from this run logged ` +
        `at ${rate}/second. These are selected images, ` +
        'not every decoded frame. ' +
        `Total log rows: ${state.logs.length}. ` +
        'Download the CSV before closing this tab.'
      );

      // Pace requests to stay below 100 requests per minute.
      if (index + 1 < times.length) {
        await delay(
          Math.max(0, 650 - (Date.now() - started)),
          signal
        );
      }
    }

    status(
      `Finished: ${completed} sampled images analyzed ` +
      `at ${rate}/second. Frames between samples were not analyzed. ` +
      'Download the CSV log.'
    );
  } catch (error) {
    if (error.name !== 'AbortError') {
      throw new Error(
        `${error.message} ${completed} completed sample(s) ` +
        'remain available in the CSV.'
      );
    }

    throw error;
  } finally {
    if (state.file === file) {
      video.controls = true;
    }
  }
}

updateVideoHint();
