"use strict";
const $ = s => document.querySelector(s),
  info = $("#info"),
  blocks = $("#blocks");
let worker = new Worker("worker.js?v=9");
const ctx = $("canvas").getContext("2d"),
  archive = new Archive();
let timing;
const video = $("video"),
  camera = $("#camera"),
  finish = $("#finish"),
  torch = $("#torch");
const time = () => performance.now();
let stream, captureReader, pending = false,
  stopping = false,
  started, recoveryStart, report, light = false;
let captureMs = 0,
  fromTrack = false;
const frames = [];
let scanPhone;
const lens = $("#lens"),
  lensRow = $("#lensRow");
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").then(() => navigator.serviceWorker.ready)
    .then(async () => {
      const cached = await caches.match(new URL("read.js?v=11", location.href));
      $("#offline").textContent = cached ? "Offline ready" : "Refresh to cache";
    }).catch(() => $("#offline").textContent = "Online only");
} else $("#offline").textContent = "Online only";
let files, index = 0,
  bytes, tiles = 0;
let lastMap, attempted = false,
  verified = 0;

function cameraMode(label, active = false) {
  const mode = $("#mode");
  mode.textContent = label;
  mode.dataset.active = String(active);
}

function updateCoverage() {
  const bar = $("#coverage");
  bar.value = tiles;
  $("#tileCount").textContent = tiles.toLocaleString("en-US") + " / 4,950";
  // Never round a partially sampled sheet up to 100%.
  $("#percent").textContent = Math.floor(10000 * bar.position) / 100 + "%";
  $("#elapsed").textContent = started == null ? "" : Math.floor((time() - started) / 1000) + " s";
}

function map(m) {
  lastMap = m;
  ctx.fillStyle = "#09161d";
  ctx.fillRect(0, 0, 660, 990);
  const holes = [];
  for (let i = 0; i < 150; i++) {
    const col = i % 10,
      row = Math.floor(i / 10),
      x = col * 66,
      y = row * 66;
    const marked = (col + row) % 2 === 0;
    let missing = 0,
      weak = 0;
    for (let k = 0; k < 36; k++) {
      if (k === 8 || (marked && [14, 15, 20, 21].includes(k))) continue;
      const v = m?.map[i * 36 + k];
      if (!v) missing++;
      else if (v >= 26) weak++;
    }
    const blank = missing === (marked ? 31 : 35);
    const poor = weak >= 5 || (m?.repair && m.risk[i] >= 30);
    ctx.fillStyle = blank && tiles < 4703 ? "#34424e" : missing ? "#c4374e" : poor ? "#c0751f" : "#148567";
    ctx.fillRect(x + 2, y + 2, 62, 62);
    for (let k = 0; k < 36; k++) {
      const left = x + k % 6 * 10 + 3,
        top = y + Math.floor(k / 6) * 10 + 3;
      if (k === 8 || (marked && [14, 15, 20, 21].includes(k))) {
        ctx.fillStyle = "#14232a";
        ctx.fillRect(left, top, 10, 10);
        continue;
      }
      const v = m?.map[i * 36 + k];
      if (!v) {
        if (!blank || tiles >= 4703) holes.push([left, top]);
      } else if (v >= 26) {
        ctx.fillStyle = "#ffbd4c";
        ctx.fillRect(left, top, 10, 10);
      }
    }
  }
  if (m?.view) {
    ctx.beginPath();
    for (const [x, y] of m.view) ctx.lineTo(x * 66, y * 66);
    ctx.closePath();
    ctx.strokeStyle = "#66dcff";
    ctx.lineWidth = 7;
    ctx.stroke();
  }
  for (const [x, y] of holes) {
    ctx.fillStyle = "#ff2439";
    ctx.fillRect(x - 2, y - 2, 14, 14);
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 2;
    ctx.strokeRect(x - 2, y - 2, 14, 14);
  }
  if (m?.target >= 0) {
    const x = m.target % 10 * 66,
      y = Math.floor(m.target / 10) * 66;
    ctx.strokeStyle = "#0a1519";
    ctx.lineWidth = 17;
    ctx.strokeRect(x + 3, y + 3, 60, 60);
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 10;
    ctx.strokeRect(x + 3, y + 3, 60, 60);
  }
}
$("canvas").onclick = () => $("#sheet").classList.toggle("zoom");
$("canvas").onkeydown = e => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    $("canvas").click();
  }
};

function guide(m) {
  const box = $("#guide"),
    target = $("#target"),
    advice = $("#advice");
  box.hidden = false;
  if (!m || m.pitch < 1.1 || m.change < 0 || !(m.target >= 0)) {
    target.textContent = !m ? "Move back to include 3 markers" : m.change < 0 ? "Return to the original sheet" : m.pitch < 1.1 ? "Move closer" : "Hold steady";
    advice.textContent = !m ? "Include adjacent fields." : m.change < 0 ? "Skipped frame." : "Looking for a readable header.";
    if (lastMap?.view) map({
      ...lastMap,
      view: null
    });
    return;
  }
  const id = m.target,
    col = id % 10,
    row = Math.floor(id / 10);
  const cell = String.fromCharCode(65 + col) + (row + 1);
  const region = ["Top", "Middle", "Bottom"][Math.floor(row / 5)] + (col < 3 ? " left" : col > 6 ? " right" : "");
  const arrow = ["→", "↘", "↓", "↙", "←", "↖", "↑", "↗"][(Math.round(m.direction * 4 / Math.PI) + 8) % 8];
  const action = m.pitch > (m.repair ? 4.6 : 3.6) ? "Move back" : m.distance > (m.repair ? .36 : .46) ? arrow + " Move phone" : m.repair && m.stale >= 2 && m.pitch < 2.9 ? "Move closer" : "Hold steady";
  target.textContent = action + " · " + cell;
  const count = (col + row) % 2 ? 35 : 31;
  const gaps = count - m.map.subarray(id * 36, id * 36 + 36).filter(v => v > 0).length;
  advice.textContent = region + " - " + (gaps ? gaps + " missing out of " + count : "Improve focus");
}
map();

function fail(msg) {
  closeCamera();
  info.textContent = msg;
  info.dataset.error = "yes";
  $("#next").hidden = false;
  $("#next").textContent = "Retry sheet";
}
worker.onerror = e => fail(e.message);
worker.onmessage = async ({
  data: r
}) => {
  if (r.error) return fail(r.error);
  if (r.ready) {
    try {
      async function asset(path) {
        const res = await fetch("vendor/" + path);
        if (!res.ok) throw Error(path);
        return res.arrayBuffer();
      }
      const [candidate, format] = await Promise.all([asset("decoder.wasm?v=7"), asset("format.bin")]);
      const decoder = WebAssembly.validate(candidate) ? candidate : null;
      const code = await asset(decoder ? "reader-simd.wasm?v=7" : "reader.wasm?v=7");
      worker.postMessage({
        code,
        format,
        decoder
      }, decoder ? [code, format, decoder] : [code, format]);
    } catch (e) {
      fail(String(e));
    }
    return;
  }
  if (r.timing) timing = r.timing;
  if (r.initialized) {
    $("#engine").textContent = timing.parallel ? "SIMD x 4 - " + timing.workers + "x" : timing.simd ? "SIMD image" : "Scalar";
    info.textContent = "Ready for FF3-64X.";
    $("#open").disabled = false;
    camera.disabled = false;
    return;
  }
  if (r.batch) {
    verified = r.verified;
    blocks.textContent = "Verified " + verified + "/8 - batch " + timing.jobs;
    if (verified === 8 && stream && !stopping) finish.click();
    return;
  }
  if (r.block) {
    blocks.textContent = "Verified " + r.verified + " / 8 - attempt " + r.block + " / 8";
    return;
  }
  if (r.done) {
    verified = r.verified;
    bytes = r.bytes;
    if (!files && !bytes) complete(r.verified);
    blocks.textContent = "Verified " + r.verified + " / 8";
    if (!bytes) {
      if (files) return fail("Incomplete sheet. Try more views.");
      info.textContent = "Follow the white frame to improve coverage.";
      camera.textContent = "Resume";
      camera.hidden = camera.disabled = false;
      return;
    }
    try {
      bytes = await archive.add(bytes, r.legacy);
      if (!files) complete(r.verified);
      $("#archive").hidden = false;
      $("#name").textContent = archive.name;
      $("#pages").textContent = bytes ? "All sheets verified" : archive.parts.size + " of " + archive.count + " sheets recovered. Missing: " + archive.missing.join(", ");
      $("#guide").hidden = true;
      if (!bytes) {
        info.textContent = "Sheet verified. Continue with a missing sheet.";
        $("#next").hidden = false;
        return;
      }
      info.textContent = "SHA-256 verified - " + bytes.length + " bytes";
    } catch (e) {
      bytes = null;
      return fail(e.message);
    }
    $("#guide").hidden = true;
    $("#download").hidden = false;
    return;
  }
  if (r.read?.map) {
    tiles = r.read.tiles;
    map(r.read);
    if (files) updateCoverage();
    blocks.textContent = r.read.change < 0 ? "Other sheet skipped" : r.read.identified ? "Header verified" : "Looking for header";
  }
  if (!files) {
    pending = false;
    const m = r.read;
    verified = m?.verified ?? verified;
    frames.push({
      elapsed: time() - started,
      compute: r.ms,
      convert: r.convert,
      tiles,
      good: m?.good || 0,
      route: r.route,
      reusedGray: !!m?.reusedGray,
      track: fromTrack,
      captureMs,
      copyMs: r.copyMs,
      colorMs: r.colorMs,
      confidence: lastMap?.confidence || 0,
      eligible: !!lastMap?.ready,
      verified,
      failedChecks: Math.max(0, lastMap?.checks || 0),
      probed: (lastMap?.checks ?? -1) >= 0,
      change: Math.max(0, m?.change || 0),
      foreign: m?.change < 0,
      markers: r.ids?.length || 0,
      width: r.width,
      height: r.height,
      source: r.source,
      pitch: m?.pitch || 0
    });
    guide(m);
    info.textContent = r.source + " - markers " + (r.ids?.length || 0) + " - improved " + Math.max(0, m?.change || 0) + " - " + Math.round(r.ms) + " ms";
    updateCoverage();
    const ready = lastMap?.ready;
    finish.textContent = ready ? "Try recovery" : "Stop and recover";
    if (tiles) {
      let tip = "Follow the map.";
      if (ready) tip = timing.parallel ? "Repair in progress. Follow the map." :
        verified || !attempted ? "Try recovery before 100%." : "Rescan weak fields.";
      blocks.textContent = "Verified " + verified + "/8 - " + tip;
    }
    if (verified === 8 && !stopping) {
      finish.click();
      return;
    }
    if (stopping) recover();
    else if (stream) nextFrame();
    return;
  }
  index++;
  info.textContent = index + " / " + files.length + " frames";
  if (index < files.length) worker.postMessage(files[index]);
  else {
    info.textContent = "Correcting errors...";
    worker.postMessage({
      recover: true
    });
  }
};
$("#open").onclick = () => $("#series").click();
$("#series").onchange = e => {
  files = Array.from(e.target.files).sort((a, b) => a.name.localeCompare(b.name));
  if (!files.length) return;
  $("#open").hidden = true;
  camera.hidden = lensRow.hidden = true;
  worker.postMessage(files[0]);
};
$("#reset").onclick = () => location.reload();
$("#next").onclick = () => {
  closeCamera();
  const previous = worker;
  previous.terminate();
  worker = new Worker("worker.js?v=9");
  worker.onerror = previous.onerror;
  worker.onmessage = previous.onmessage;
  files = started = scanPhone = timing = bytes = undefined;
  index = tiles = verified = frames.length = 0;
  attempted = pending = stopping = false;
  $("#series").value = "";
  $("#next").hidden = $("#log").hidden = $("#guide").hidden = true;
  $("#next").textContent = "Next sheet";
  camera.hidden = $("#open").hidden = false;
  camera.disabled = $("#open").disabled = true;
  camera.textContent = "Camera preview";
  updateCoverage();
  $("#receipt").textContent = "";
  blocks.textContent = "Looking for a header";
  info.textContent = "Preparing reader...";
  delete info.dataset.error;
  map();
};
$("#download").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([bytes]));
  a.download = archive.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
};

function closeCamera() {
  captureReader?.cancel().catch(() => {});
  captureReader = null;
  stream?.getTracks().forEach(t => t.stop());
  video.srcObject = null;
  stream = null;
  cameraMode("Camera off");
  lensRow.hidden = true;
  video.hidden = finish.hidden = torch.hidden = $("#torchStatus").hidden = true;
  $("#sheet").classList.remove("running", "zoom");
}

function nextFrame() {
  if (!stream) return;
  const capture = async () => {
    if (!stream || pending) return;
    pending = true;
    let frame;
    const t = time();
    fromTrack = false;
    try {
      if (captureReader) {
        const reader = captureReader;
        // A stalled camera track must not prevent fallback to the video preview.
        const timeout = setTimeout(() => reader.cancel().catch(() => {}), 3000);
        try {
          const sample = await reader.read();
          if (!sample.done) {
            frame = sample.value;
            fromTrack = true;
          } else captureReader = null;
        } catch {
          captureReader = null;
        } finally {
          clearTimeout(timeout);
        }
        if (!stream) {
          frame?.close();
          pending = false;
          if (stopping) recover();
          return;
        }
      }
      if (!frame && window.VideoFrame) {
        try {
          frame = new VideoFrame(video);
        } catch {
          /* fallback to bitmap */ }
      }
      const width = video.videoWidth,
        height = video.videoHeight;
      const swap = frame?.rotation === 90 || frame?.rotation === 270;
      if (frame && (frame.flip || frame.visibleRect.width !== (swap ? height : width) || frame.visibleRect.height !== (swap ? width : height))) {
        frame.close();
        frame = null;
        fromTrack = false;
      }
      frame ??= await createImageBitmap(video);
      captureMs = time() - t;
      worker.postMessage({
        frame,
        width,
        height
      }, [frame]);
    } catch (e) {
      frame?.close();
      pending = false;
      fail(String(e));
    }
  };
  if (captureReader) capture();
  else if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(capture);
  else requestAnimationFrame(capture);
}
async function preview() {
  const chosen = lens.value;
  closeCamera();
  cameraMode("Opening camera");
  $("#next").hidden = true;
  camera.disabled = lens.disabled = $("#open").disabled = true;
  delete info.dataset.error;
  info.textContent = "Opening camera...";
  try {
    const source = chosen ? {
      deviceId: {
        exact: chosen
      }
    } : {
      facingMode: {
        ideal: "environment"
      }
    };
    stream = await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        ...source,
        width: {
          ideal: 3072
        },
        height: {
          ideal: 2304
        },
        aspectRatio: {
          ideal: 4 / 3
        }
      }
    });
    const track = stream.getVideoTracks()[0];
    const config = track.getSettings();
    if (config.width === config.height) {
      await track.applyConstraints({
        width: {
          ideal: 2304
        },
        height: {
          ideal: 3072
        },
        aspectRatio: {
          ideal: 3 / 4
        },
        resizeMode: {
          ideal: "none"
        }
      }).catch(() => {});
    }
    video.hidden = false;
    video.srcObject = stream;
    await video.play();
    const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    lens.replaceChildren(new Option("Automatic (rear preferred)", ""));
    const inputs = devices.filter(d => d.kind === "videoinput" && d.deviceId);
    inputs.forEach((d, i) => lens.add(new Option((i + 1) + " - " + (d.label || "Camera"), d.deviceId)));
    const current = track.getSettings().deviceId;
    if (inputs.some(d => d.deviceId === current)) lens.value = current;
    lensRow.hidden = false;
    cameraMode("Camera on · Preview", true);
    torch.hidden = false;
    torch.disabled = track.getCapabilities?.().torch === false;
    light = false;
    showLight(track.getSettings().torch, "", torch.disabled);
    $("#sheet").classList.add("running");
    camera.textContent = started == null ? "Start scan" : "Resume scan";
    info.textContent = "Preview " + video.videoWidth + " x " + video.videoHeight + " - " +
      (inputs.length > 1 ? "Check focus or select another camera." : "No other camera available.");
    track.onended = () => {
      closeCamera();
      camera.textContent = "Camera preview";
      if (!scanPhone) $("#open").disabled = false;
    };
  } catch (e) {
    fail("Camera unavailable. " + e.message);
    camera.textContent = "Camera preview";
    if (!scanPhone) $("#open").disabled = false;
  } finally {
    camera.disabled = lens.disabled = false;
  }
}
lens.onchange = preview;
camera.onclick = async () => {
  if (!stream) return preview();
  const track = stream.getVideoTracks()[0];
  lensRow.hidden = true;
  camera.disabled = true;
  try {
    // Keep only the newest camera buffer. The video element remains the preview.
    if (window.MediaStreamTrackProcessor && window.VideoFrame) {
      try {
        captureReader = new MediaStreamTrackProcessor({
          track,
          maxBufferSize: 1
        }).readable.getReader();
      } catch {
        captureReader = null;
      }
    }
    track.onended = () => finish.click();
    camera.hidden = $("#open").hidden = true;
    $("#sheet").classList.add("running");
    finish.hidden = false;
    cameraMode("Camera on · Scanning", true);
    $("#receipt").textContent = "";
    scanPhone ??= "camera";
    started ??= time();
    stopping = false;
    info.textContent = "Reading " + video.videoWidth + " x " + video.videoHeight + "...";
    nextFrame();
  } catch (e) {
    if (!scanPhone) $("#open").disabled = false;
    fail("Camera unavailable. " + e.message);
    camera.disabled = false;
  }
};

function showLight(on, message = "", unavailable = false) {
  const known = typeof on === "boolean";
  torch.disabled = unavailable;
  if (known) light = on;
  $("#lightState").textContent = unavailable ? "Unavailable" : known ? (on ? "On" : "Off") : "Unknown";
  torch.setAttribute("aria-pressed", known ? String(on) : "mixed");
  const status = $("#torchStatus");
  status.textContent = message;
  status.hidden = !message;
}
torch.onclick = async () => {
  const track = stream?.getVideoTracks()[0];
  if (!track || torch.disabled) return;
  const active = () => stream?.getVideoTracks()[0] === track;
  const wanted = !light;
  torch.disabled = true;
  $("#lightState").textContent = "Switching…";
  try {
    // Keep the selected lens and resolution when changing the light.
    const constraints = track.getConstraints();
    const advanced = (constraints.advanced || []).map(({
        torch,
        ...rest
      }) => rest)
      .filter(item => Object.keys(item).length);
    try {
      await track.applyConstraints({
        ...constraints,
        advanced: [...advanced, {
          torch: wanted
        }]
      });
      if (active() && track.getSettings().torch === !wanted && track.getCapabilities?.().torch)
        await track.applyConstraints({
          advanced: [{
            torch: wanted
          }]
        });
    } catch {
      // Some camera drivers only accept light controls on their own.
      if (!active()) return;
      await track.applyConstraints({
        advanced: [{
          torch: wanted
        }]
      });
    }
    if (!active()) return;
    const actual = track.getSettings().torch;
    if (typeof actual === "boolean") {
      showLight(actual, actual === wanted ? "" : "Try a different rear camera.");
    } else if (track.getCapabilities?.().torch) {
      light = wanted;
      showLight(undefined, "Chrome could not confirm the light. Check the phone.");
    } else {
      showLight(undefined, "Light unavailable on this camera.", true);
    }
  } catch {
    if (active()) showLight(track.getSettings().torch, "Cannot change the light.");
  }
};

function recover() {
  stopping = false;
  attempted = true;
  $("#guide").hidden = true;
  recoveryStart = time();
  if (!tiles) {
    blocks.textContent = "No header yet.";
    info.textContent = "Move closer and hold steady.";
    camera.hidden = camera.disabled = false;
    complete(0);
    return;
  }
  info.textContent = "Correcting errors...";
  worker.postMessage({
    recover: true
  });
}
finish.onclick = () => {
  if (!stream) return;
  closeCamera();
  stopping = true;
  info.textContent = "Processing last frame...";
  if (!pending) recover();
};
window.addEventListener("pagehide", closeCamera);

function complete(verified) {
  const stamp = time();
  report = {
    scan: {
      phone: scanPhone,
      elapsed: stamp - started,
      recovery: stamp - recoveryStart,
      tiles,
      blocks: verified,
      sheetVerified: verified === 8,
      fileVerified: !!bytes,
      ...timing
    },
    frames: frames.slice()
  };
  $("#log").hidden = false;
  const summary = "Total " + ((stamp - started) / 1000).toFixed(1) + " s / LDPC " + (timing.decodeMs / 1000).toFixed(1) + " s";
  $("#receipt").textContent = summary;
}
$("#log").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(report)], {
    type: "application/json"
  }));
  a.download = "ff3-scan-" + scanPhone + "-" + Date.now() + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
};
