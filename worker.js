importScripts("vendor/cv.js");
cv.then(c => {
  const params = new c.aruco_DetectorParameters();
  params.minMarkerPerimeterRate = 0.014;
  params.cornerRefinementMethod = c.CORNER_REFINE_SUBPIX;
  const detector = new c.aruco_ArucoDetector(c.getPredefinedDictionary(c.DICT_4X4_250),
    params, new c.aruco_RefineParameters(10, 3, true));
  const canvas = new OffscreenCanvas(1, 1);
  const ctx = canvas.getContext("2d", {
    willReadFrequently: true
  });

  function find(gray, own) {
    const tags = {},
      order = [];
    for (const size of [1100, 1850]) {
      const ratio = Math.min(1, size / Math.max(gray.rows, gray.cols));
      const small = own(new c.Mat()),
        boxes = own(new c.MatVector()),
        ids = own(new c.Mat());
      c.resize(gray, small, new c.Size(0, 0), ratio, ratio, c.INTER_AREA);
      detector.detectMarkers(small, boxes, ids);
      for (let i = 0; i < ids.rows; i++) {
        const id = ids.data32S[i];
        if (id < 0 || id >= 150 || (id % 10 + Math.floor(id / 10)) % 2 || id in tags) continue;
        const u = Array.from(own(boxes.get(i)).data32F, (v, j) =>
          (v + .5) * (j % 2 ? gray.rows / small.rows : gray.cols / small.cols) - .5);
        const edges = [0, 2, 4, 6].map(j => Math.hypot(u[j] - u[(j + 2) % 8], u[j + 1] - u[(j + 3) % 8]));
        if (Math.min(...edges) >= 15 && Math.max(...edges) <= 1.8 * Math.min(...edges)) {
          tags[id] = u;
          order.push(id);
        }
      }
      if (Object.keys(tags).length >= 3 || ratio === 1) break;
    }
    return {
      tags,
      order
    };
  }

  function fit(tags, ids, own) {
    const marker = id => {
      const x = 320 + 432 * (id % 10) + 162,
        y = 268 + 432 * Math.floor(id / 10) + 162;
      return [x, y, x + 108, y, x + 108, y + 108, x, y + 108];
    };

    function solve(method) {
      const points = fn => own(c.matFromArray(ids.length * 4, 1, c.CV_32FC2, ids.flatMap(fn)));
      const mat = own(c.findHomography(points(marker), points(i => tags[i]), method, 9));
      return mat.empty() ? null : Array.from(mat.data64F);
    }
    if (ids.length > 1) {
      const h = solve(c.RANSAC);
      if (!h) return null;
      ids = ids.filter(id => {
        const src = marker(id);
        return [0, 2, 4, 6].every(j => {
          const [x, y] = project(h, src[j], src[j + 1]);
          return Math.hypot(x - tags[id][j], y - tags[id][j + 1]) < 16;
        });
      });
    }
    const H = ids.length && solve(0);
    return H ? {
      H,
      ids
    } : null;
  }

  async function decode(file, own) {
    if (self.ImageDecoder && file.type === "image/jpeg") {
      const decoder = new ImageDecoder({
        type: "image/jpeg",
        data: await file.arrayBuffer()
      });
      let frame;
      try {
        frame = (await decoder.decode()).image;
        if (["I420", "I422", "I444"].includes(frame.format) && frame.colorSpace.fullRange) {
          const bytes = new Uint8Array(frame.allocationSize());
          const [y] = await frame.copyTo(bytes);
          const mat = own(new c.Mat(frame.displayHeight, frame.displayWidth, c.CV_8UC1));
          for (let i = 0; i < mat.rows; i++) {
            const start = y.offset + i * y.stride;
            mat.data.set(bytes.subarray(start, start + mat.cols), i * mat.cols);
          }
          return [mat, "Y"];
        }
      } finally {
        frame?.close();
        decoder.close();
      }
    }
    const bitmap = await createImageBitmap(file);
    const {
      width,
      height
    } = bitmap;
    canvas.width = width;
    canvas.height = height;
    ctx.drawImage(bitmap, 0, 0);
    bitmap.close();
    const rgba = own(c.matFromImageData(ctx.getImageData(0, 0, width, height)));
    const gray = own(new c.Mat());
    c.cvtColor(rgba, gray, c.COLOR_RGBA2GRAY);
    return [gray, "RGBA"];
  }

  let liveGray, scratch;
  async function camera(frame, meta) {
    const w = meta.width || frame.displayWidth || frame.width,
      h = meta.height || frame.displayHeight || frame.height;
    const started = performance.now();
    // This flag belongs to this frame only. OpenCV reads liveGray without modifying it.
    const result = (source, route, copied, sensorReady = false) => [
      liveGray, source, {
        route,
        copyMs: copied - started,
        colorMs: performance.now() - copied
      },
      sensorReady
    ];
    if (!liveGray || liveGray.cols !== w || liveGray.rows !== h) {
      liveGray?.delete();
      liveGray = new c.Mat(h, w, c.CV_8UC1);
      canvas.width = w;
      canvas.height = h;
    }
    const luma = ["I420", "I422", "I444", "NV12"].includes(frame.format);
    const rgb = ["RGBA", "RGBX", "BGRA", "BGRX"].includes(frame.format);
    const angle = frame.rotation || 0,
      swap = angle === 90 || angle === 270;
    const rawW = swap ? h : w,
      rawH = swap ? w : h;
    if ((luma || (reader && rgb)) && !frame.flip &&
      frame.visibleRect.width === rawW && frame.visibleRect.height === rawH) {
      try {
        const n = frame.allocationSize();
        if (!scratch || scratch.length < n) scratch = new Uint8Array(n);
        const [y] = await frame.copyTo(scratch);
        const copied = performance.now();
        const dst = liveGray.data;
        if (luma) {
          if (!angle) {
            if (y.stride === w) dst.set(scratch.subarray(y.offset, y.offset + w * h));
            else
              for (let i = 0; i < h; i++) {
                const a = y.offset + i * y.stride;
                dst.set(scratch.subarray(a, a + w), i * w);
              }
            return result("Y", "plane", copied);
          }
          if (y.stride === rawW && reader?.rotate(scratch.subarray(y.offset, y.offset + w * h), dst, rawW, rawH, angle))
            return result("Y", "rotate", copied, true);
        } else if (y.stride === 4 * rawW && reader.grayscale({
            data: scratch.subarray(y.offset, y.offset + 4 * w * h)
          }, dst, frame.format[0] === "B")) {
          if (!angle || reader.rotate(dst, dst, rawW, rawH, angle))
            return result("RGBA", "packed", copied, true);
        }
      } catch {
        /* Hardware frames may require a canvas readback. */ }
    }
    ctx.drawImage(frame, 0, 0, w, h);
    const pixels = ctx.getImageData(0, 0, w, h);
    const copied = performance.now();
    if (reader?.grayscale(pixels, liveGray.data)) return result("RGBA", "canvas", copied, true);
    const rgba = c.matFromImageData(pixels);
    try {
      c.cvtColor(rgba, liveGray, c.COLOR_RGBA2GRAY);
    } finally {
      rgba.delete();
    }
    return result("RGBA", "canvas", copied);
  }

  let reader;
  onmessage = async ({
    data: file
  }) => {
    const pool = [],
      own = m => {
        pool.push(m);
        return m;
      };
    const begun = performance.now();
    try {
      if (file.code) {
        importScripts("reader.js?v=9");
        reader = await createReader(c, file.code, file.format, file.decoder);
        postMessage({
          initialized: true,
          timing: reader.timing
        });
        return;
      }
      if (file.recover) {
        postMessage(await reader.recover());
        return;
      }
      const [gray, source, details, sensorReady = false] = file.frame ? await camera(file.frame, file) : await decode(file, own);
      file.frame?.close();
      const width = gray.cols,
        height = gray.rows;
      const start = performance.now();
      const {
        tags,
        order
      } = find(gray, own), result = fit(tags, order, own);
      // The live overlay needs stable geometry, not yet readable data cells.
      const accepted = !!result && pose(result.H, width, height, file.frame ? 0.30 : 1.1);
      const metrics = file.frame ? {
        ...details,
        convert: start - begun,
        heap: c.HEAPU8?.byteLength
      } : {};
      if (reader && accepted && result.ids.length >= 3) metrics.read = reader.scan(gray, result, tags, sensorReady);
      if (file.frame && reader) await reader.update(metrics.read);
      postMessage({
        name: file.name,
        width,
        height,
        source,
        tags,
        ...result,
        accepted,
        ms: performance.now() - start,
        ...metrics
      });
    } catch (e) {
      postMessage({
        error: String(e),
        stack: e.stack
      });
    } finally {
      file.frame?.close();
      pool.reverse().forEach(m => m.delete());
    }
  };
  postMessage({
    ready: true,
    version: c.getBuildInformation().split("\n")[1]
  });
});

function project(h, x, y) {
  const z = h[6] * x + h[7] * y + h[8];
  return [(h[0] * x + h[1] * y + h[2]) / z, (h[3] * x + h[4] * y + h[5]) / z];
}

function pose(h, w, t, minPitch) {
  const [a, b, c, d, e, f, g, i, j] = h;
  const inv = [e * j - f * i, c * i - b * j, b * f - c * e, f * g - d * j, a * j - c * g, c * d - a * f, d * i - e * g, b * g - a * i, a * e - b * d];
  if (Math.abs(a * inv[0] + b * inv[3] + c * inv[6]) < 1e-8) return false;
  const [x, y] = project(inv, w / 2, t / 2);
  const axis = (dx, dy) => project(h, x + dx, y + dy).map((v, k) => v - (k ? t : w) / 2);
  const u = axis(3, 0),
    v = axis(0, 3);
  const [lo, hi] = [Math.hypot(...u), Math.hypot(...v)].sort((a, b) => a - b);
  return lo > minPitch && hi < 20 && hi < 2.5 * lo && u[0] * v[1] > u[1] * v[0];
}
