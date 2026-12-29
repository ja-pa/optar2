// Loaded by worker.js only when the user explicitly starts a data scan.
async function createReader(cv, code, format, decoder) {
  const {
    instance
  } = await WebAssembly.instantiate(code, {
    math: Math
  });
  const packets = [];
  let decoded = 0;
  const api = instance.exports,
    mem = new Uint8Array(api.memory.buffer);
  if (format.byteLength !== 4688043) throw Error("Incorrect table size");
  mem.set(new Uint8Array(format), api.tables());
  let helper = null,
    job = null,
    generation = 0,
    attempted = -1,
    ready = false;
  const timing = {
    simd: !!decoder,
    parallel: false,
    jobs: 0,
    decodeMs: 0,
    mergeMs: 0,
    workers: 0
  };
  const helpers = [];
  if (decoder) {
    const module = new WebAssembly.Module(decoder);
    const limit = navigator.hardwareConcurrency >= 4 && (navigator.deviceMemory ?? 4) >= 4 ? 2 : 1;
    for (let i = 0; i < limit; i++) {
      let candidate;
      try {
        candidate = new Worker("ldpc.js?v=7");
        await new Promise((resolve, reject) => {
          candidate.onerror = e => {
            e.preventDefault();
            reject(Error(e.message));
          };
          candidate.onmessage = ({
            data
          }) => data.ready ? resolve() : reject(Error(data.error));
          candidate.postMessage({
            module,
            format
          });
        });
        helpers.push(candidate);
      } catch (e) {
        candidate?.terminate();
        console.warn("LDPC worker unavailable", String(e));
        break;
      }
    }
    helper = helpers[0];
    timing.workers = helpers.length;
    timing.parallel = !!helper;
  }
  const rect = new cv.Mat(),
    smooth = new cv.Mat(),
    matrix = new cv.Mat(3, 3, cv.CV_64F);
  const size = new cv.Size(432, 432),
    kernel = new cv.Size(3, 3);
  const corners = [
    [162, 162],
    [270, 162],
    [270, 270],
    [162, 270]
  ];

  function grayscale(image, dst, blueFirst = false) {
    if (!api.grayscale || dst.length > 8388608) return false;
    const stripe = 262144;
    for (let i = 0; i < dst.length; i += stripe) {
      const count = Math.min(stripe, dst.length - i);
      mem.set(image.data.subarray(4 * i, 4 * (i + count)), api.rgba_input());
      api.grayscale(i, count, blueFirst);
    }
    dst.set(mem.subarray(api.camera_pixels(), api.camera_pixels() + dst.length));
    return true;
  }

  function rotate(src, dst, w, h, angle) {
    if (!api.orient || w * h > 8388608 || ![90, 180, 270].includes(angle)) return false;
    mem.set(src, api.rgba_input());
    api.orient(w, h, angle);
    dst.set(mem.subarray(api.camera_pixels(), api.camera_pixels() + w * h));
    return true;
  }

  function fieldOrigin(i) {
    return [320 + i % 10 * 432, 268 + Math.floor(i / 10) * 432];
  }

  function scan(gray, {
    H: h,
    ids
  }, tags, sensorReady = false) {
    const stamp = performance.now();
    const w = gray.cols,
      l = gray.rows;
    const refs = ids.map(id => {
      const [x, y] = fieldOrigin(id);
      let dx = 0,
        dy = 0;
      corners.forEach(([u, v], k) => {
        const [p, q] = project(h, x + u, y + v);
        dx += (tags[id][2 * k] - p) / 4;
        dy += (tags[id][2 * k + 1] - q) / 4;
      });
      return {
        x,
        y,
        dx,
        dy
      };
    });
    const [a, b, c, d, e, f, g, i, j] = h;
    const inv = [e * j - f * i, c * i - b * j, b * f - c * e, f * g - d * j, a * j - c * g, c * d - a * f, d * i - e * g, b * g - a * i, a * e - b * d];
    const [cx, cy] = project(inv, w / 2, l / 2);
    const [u, v] = project(h, cx + 3, cy), [p, q] = project(h, cx, cy + 3);
    const pitch = Math.min(Math.hypot(u - w / 2, v - l / 2), Math.hypot(p - w / 2, q - l / 2));
    if (pitch < 1.1) return {
      pitch,
      tiles: api.total(),
      good: 0
    };
    const direct = api.warp && w * l <= 8388608 && gray.isContinuous();
    // Grayscale conversion and rotation already populated sensor for this frame.
    // JPEG, native unrotated Y and OpenCV conversion still require a fresh copy.
    const reusedGray = !!direct && sensorReady;
    if (direct && !reusedGray) mem.set(gray.data, api.camera_pixels());
    api.begin((cx - 320) / 1080, (cy - 268) / 1080, Math.log(pitch), Math.atan2(v - l / 2, u - w / 2));
    const depth = [j + 320 * g + 268 * i, j + 4640 * g + 268 * i, j + 4640 * g + 6748 * i, j + 320 * g + 6748 * i];
    const reliable = depth.every(d => d / depth[0] > .4 && d / depth[0] < 2);
    let good = 0,
      base = 0;
    for (let id = 0; id < 150; id++) {
      const [x, y] = fieldOrigin(id);
      const first = base;
      base += (id % 10 + Math.floor(id / 10)) % 2 ? 35 : 31;
      const pts = [
        [x, y],
        [x + 432, y],
        [x, y + 432],
        [x + 432, y + 432]
      ].map(([X, Y]) => project(h, X, Y));
      mem[api.framing() + id] = reliable ? Number(pts.every(([a, b]) => a > .15 * w && a < .85 * w && b > .15 * l && b < .85 * l)) : 2;
      if (pts.every(t => t[0] <= 0) || pts.every(t => t[1] <= 0) || pts.every(t => t[0] >= w) || pts.every(t => t[1] >= l)) continue;
      let dx = 0,
        dy = 0,
        total = 0;
      for (const r of refs) {
        const dist2 = ((x - r.x) ** 2 + (y - r.y) ** 2) / (350 * 350);
        const weight = 1 / (1 + dist2 * dist2);
        total += weight;
        dx += r.dx * weight;
        dy += r.dy * weight;
      }
      const m = matrix.data64F;
      for (let k = 0; k < 9; k++) m[k] = h[k] + (k < 3 ? dx / total : k < 6 ? dy / total : 0) * h[6 + k % 3];
      const inside = [];
      for (let r = 0; r <= 6; r++)
        for (let s = 0; s <= 6; s++) {
          const [U, V] = project(m, x + 72 * s, y + 72 * r);
          inside.push(U > 1 && U < w - 2 && V > 1 && V < l - 2);
        }
      let low = 0,
        high = 0,
        count = 0;
      for (let k = 0; k < 36; k++) {
        const z = k + Math.floor(k / 6);
        if (inside[z] && inside[z + 1] && inside[z + 7] && inside[z + 8]) {
          if (k < 32) low |= 1 << k;
          else high |= 1 << (k - 32);
          count++;
        }
      }
      if (count < 3) continue;
      for (let k = 0; k < 9; k += 3) m[k + 2] += m[k] * (x + .5) + m[k + 1] * (y + .5);
      if (direct) {
        new Float64Array(mem.buffer, api.transform(), 9).set(m);
        api.warp(w, l);
      } else {
        cv.warpPerspective(gray, rect, matrix, size, cv.INTER_LINEAR | cv.WARP_INVERSE_MAP, cv.BORDER_CONSTANT, new cv.Scalar(255));
        mem.set(rect.data, api.input());
        if (!api.warp) {
          cv.GaussianBlur(rect, smooth, kernel, .55, .55, cv.BORDER_DEFAULT);
          mem.set(smooth.data, api.smooth());
        }
      }
      good += api.read_field(id, first, low, high);
    }
    const change = api.commit();
    if (change > 0) generation++;
    const target = api.navigate(stamp, pitch, decoded);
    const view = [
      [0, 0],
      [w, 0],
      [w, l],
      [0, l]
    ].map(([x, y]) => {
      const [u, v] = project(inv, x, y);
      return [(u - 320) / 432, (v - 268) / 432];
    });
    const [tx, ty] = fieldOrigin(target);
    const [px, py] = project(h, tx + 216, ty + 216);
    return {
      pitch,
      good,
      change,
      reusedGray,
      tiles: api.total(),
      identified: !!api.key(),
      target,
      view,
      stale: api.stalled(),
      repair: !!api.repairing(),
      checks: api.failed_checks(),
      ready: !!api.eligible(),
      confidence: api.confidence_score(),
      direction: Math.atan2(py - l / 2, px - w / 2),
      distance: Math.hypot(tx + 216 - cx, ty + 216 - cy) / 1080,
      need: Array.from(new Int32Array(mem.buffer, api.needs(), 150)),
      risk: mem.slice(api.risks(), api.risks() + 150),
      map: mem.slice(api.map(), api.map() + 5400)
    };
  }
  const hash = async b => new Uint8Array(await crypto.subtle.digest("SHA-256", b));
  const equal = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
  async function accept(i, packet) {
    const label = mem.slice(api.key(), api.key() + 32);
    const size = new DataView(label.buffer).getUint32(24);
    const digest = packet.slice(13, 45),
      first = packets.find(Boolean);
    if (!equal(await hash(packet.slice(0, -32)), packet.slice(-32)) ||
      !["OF03F64X", "OF03F64M"].includes(new TextDecoder().decode(packet.slice(0, 8))) || (first && first[7] !== packet[7]) ||
      packet[8] !== i || new DataView(packet.buffer).getUint32(9) !== size ||
      !equal(label.slice(8, 20), digest.slice(0, 12)) ||
      (first && !equal(first.slice(13, 45), digest)))
      throw Error("Block header or hash mismatch");
    packets[i] = packet;
    decoded |= 1 << i;
  }
  async function batch() {
    const before = performance.now();
    const mask = 255 ^ decoded,
      ptr = api.merge(mask),
      size = 314325 * 16;
    const assignments = helpers.map(() => []);
    for (const offset of [0, 4])
      if (mask & (15 << offset)) {
        const start = ptr + (offset / 4) * size;
        assignments[(offset / 4) % helpers.length].push({
          offset,
          snapshot: mem.slice(start, start + size)
        });
      }
    timing.mergeMs += performance.now() - before;
    attempted = generation;
    timing.jobs++;
    let responses;
    try {
      responses = await Promise.all(assignments.map((groups, i) => {
        if (!groups.length) return {
          words: [],
          ms: 0
        };
        return new Promise((resolve, reject) => {
          const worker = helpers[i];
          worker.onmessage = ({
            data
          }) => data.error ? reject(Error(data.error)) : resolve(data);
          worker.onerror = e => {
            e.preventDefault();
            reject(Error(e.message));
          };
          worker.postMessage({
            groups,
            mask
          }, groups.map(g => g.snapshot.buffer));
        });
      }));
    } catch (e) {
      helpers.forEach(w => w.terminate());
      helper = null;
      timing.parallel = false;
      timing.workers = 0;
      console.warn("LDPC: scalar fallback", String(e));
      return;
    }
    timing.decodeMs += Math.max(...responses.map(r => r.ms));
    for (const response of responses)
      for (const word of response.words) await accept(word.i, word.packet);
    postMessage({
      batch: true,
      verified: packets.filter(Boolean).length,
      timing
    });
  }
  // Only one snapshot in flight. If observations changed in the meantime,
  // skip all intermediate snapshots and try the newest one.
  function offer() {
    if (!helper || job || !ready || attempted === generation || decoded === 255) return;
    job = batch().then(() => {
      job = null;
      offer();
    }, e => {
      job = null;
      ready = false;
      postMessage({
        error: String(e)
      });
    });
  }
  async function update(observation) {
    if (!observation || observation.change <= 0) return;
    ready = observation.ready;
    if (!ready) return;
    if (helper) offer();
    else observation.verified = await recover(true);
  }
  async function recover(single = false) {
    if (!api.key()) throw Error("No verified sheet header.");
    if (!single) {
      ready = false;
      if (job) await job;
      if (helper && decoded !== 255 && generation !== attempted) await batch();
    }
    const label = mem.slice(api.key(), api.key() + 32);
    const size = new DataView(label.buffer).getUint32(24);
    const result = new Uint8Array(size);
    let sha = null,
      verified = 0;
    for (let i = 0; i < 8; i++) {
      if (single && packets[i]) continue;
      const startTime = performance.now();
      const iterations = packets[i] || helper ? 0 : api.decode(i);
      if (!helper && !packets[i]) {
        timing.jobs++;
        timing.decodeMs += performance.now() - startTime;
      }
      if (iterations > 0) await accept(i, mem.slice(api.packet(), api.packet() + 25110));
      if (packets[i]) {
        const packet = packets[i];
        sha = packet.slice(13, 45);
        const start = i * 25033;
        if (start < size) result.set(packet.slice(45, 45 + Math.min(25033, size - start)), start);
        verified++;
      }
      if (single) break;
      postMessage({
        block: i + 1,
        iterations,
        verified
      });
    }
    if (single) return packets.filter(Boolean).length;
    if (verified !== 8) return {
      done: true,
      verified,
      timing
    };
    if (!equal(await hash(result), sha)) throw Error("Sheet SHA-256 mismatch.");
    return {
      done: true,
      verified,
      legacy: packets[0][7] === 88,
      bytes: result,
      timing
    };
  }
  return {
    scan,
    recover,
    update,
    timing,
    grayscale,
    rotate
  };
}
