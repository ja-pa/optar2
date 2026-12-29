// Dedicated FF3-64X worker. Only math functions are imported.
#include "layout.h"
#ifdef __wasm_simd128__
#include <wasm_simd128.h>
static float padded[W + 6][W + 6];
#endif
static u8 rect[S * S], blurred[S * S];
static float field[F], tmp[F], llr[F], quality[36], offset[2][36];
static u32 sum[433 * 433], sq[433 * 433];
API void *tables(void) { return &fmt; }
API void *input(void) { return rect; }
API void *smooth(void) { return blurred; }
static int reflect(int x, int n) {
  return x < 0 ? -x : x >= n ? 2 * n - x - 2 : x;
}
static float clip(float x) { return min(12, max(-12, x)); }
static u32 box(u32 *a, int i, int d) {
  return a[i] + a[i + d * 434] - a[i + d] - a[i + d * 433];
}
static float score(int i) {
  float s = box(sum, i, 18), var = 324.f * box(sq, i, 18) - s * s;
  if (var < 1)
    return 0;
  return (s - 2 * (box(sum, i, 9) + box(sum, i + 9 * 434, 9))) / sqrtf(var);
}
static float refine(int i, int step, float q) {
  float l = score(i - step), r = score(i + step);
  return .5f * (l - r) / (l + r - 2 * q - 1e-7f);
}
static int crosses(int count) {
  // Integral images give the normalized 18x18 checker correlation in O(1).
  for (int y = 0; y < S; y++) {
    u32 a = 0, b = 0;
    for (int x = 0; x < S; x++) {
      int v = rect[y * S + x], i = (y + 1) * 433 + x + 1;
      a += v;
      b += v * v;
      sum[i] = sum[i - 433] + a;
      sq[i] = sq[i - 433] + b;
    }
  }
  float q[36] = {0}, off[2][36] = {0};
  int hits = 0;
  for (int k = -1; k < count; k++) {
    int j = k < 0 ? 8 : fmt.tiles[k],
        base = (j / 6 * 72 + 27) * 433 + j % 6 * 72 + 27, best = 0;
    float peak = .57f;
    for (int y = -21; y <= 21; y++)
      for (int x = -21; x <= 21; x++) {
        int delta = y * 433 + x;
        float s = score(base + delta);
        if (s > peak) {
          peak = s;
          best = delta;
        }
      }
    int dy = (best + 216 * 433 + 216) / 433 - 216, dx = best - dy * 433;
    if (peak <= .57f || __builtin_abs(dx) >= 21 || __builtin_abs(dy) >= 21)
      continue;
    q[j] = peak;
    hits++;
    off[0][j] = dx + refine(base + best, 1, peak);
    off[1][j] = dy + refine(base + best, 433, peak);
  }
  if (hits < 3)
    return 0;
  for (int j = 0; j < 36; j++) {
    float w = 0, u = 0, v = 0;
    for (int y = -2; y <= 2; y++)
      for (int x = -2; x <= 2; x++) {
        int k = reflect(j / 6 + y, 6) * 6 + reflect(j % 6 + x, 6);
        if (!q[k])
          continue;
        float a = fmt.g[x + 2] * fmt.g[y + 2];
        w += a;
        u += a * off[0][k];
        v += a * off[1][k];
      }
    w = max(.001f, w);
    u /= w;
    v /= w;
    float dx = u - off[0][j], dy = v - off[1][j];
    quality[j] = (dx * dx + dy * dy < 25) ? q[j] : 0;
    offset[0][j] = quality[j] ? off[0][j] : u;
    offset[1][j] = quality[j] ? off[1][j] : v;
  }
  return hits;
}
static float mix(float a, float b, float w) { return a + (b - a) * w; }
static int pix(int x, int y) {
  return (unsigned)x < S && (unsigned)y < S ? blurred[y * S + x] : 0;
}
static void sample(void) {
  for (int y = 0; y < W; y++)
    for (int x = 0; x < W; x++) {
      int i = y * W + x, c = min(4, max(0, (x - 12) / 24)),
          r = min(4, max(0, (y - 12) / 24)), j = r * 6 + c;
      float u = (x - 11.5f) / 24 - c, v = (y - 11.5f) / 24 - r, xy[2];
      for (int k = 0; k < 2; k++) {
        float *a = offset[k] + j;
        xy[k] = mix(mix(a[0], a[1], u), mix(a[6], a[7], u), v) +
                3 * (k ? y : x) + 1;
      }
      int a = __builtin_floorf(xy[0]), b = __builtin_floorf(xy[1]);
      u = __builtin_nearbyintf((xy[0] - a) * 32) / 32;
      v = __builtin_nearbyintf((xy[1] - b) * 32) / 32;
      int t = mix(mix(pix(a, b), pix(a + 1, b), u),
                  mix(pix(a, b + 1), pix(a + 1, b + 1), u), v) +
              .5f;
      field[i] = fmt.gamma[t];
    }
#ifdef __wasm_simd128__
  // Vectorize across adjacent outputs to retain the scalar accumulation order.
  float row[W + 72];
  for (int y = 0; y < W; y++) {
    for (int k = -36; k < W + 36; k++)
      row[k + 36] = field[y * W + reflect(k, W)];
    for (int x = 0; x < W; x += 8) {
      v128_t a = wasm_f32x4_splat(0), b = a;
      for (int k = 0; k < 73; k++) {
        v128_t w = wasm_f32x4_splat(fmt.blur[k]);
        a = wasm_f32x4_add(a, wasm_f32x4_mul(w, wasm_v128_load(row + x + k)));
        b = wasm_f32x4_add(b,
                           wasm_f32x4_mul(w, wasm_v128_load(row + x + k + 4)));
      }
      wasm_v128_store(tmp + y * W + x, a);
      wasm_v128_store(tmp + y * W + x + 4, b);
    }
  }
  for (int y = 0; y < W; y++) {
    int rows[73];
    for (int k = 0; k < 73; k++)
      rows[k] = reflect(y + k - 36, W) * W;
    for (int x = 0; x < W; x += 8) {
      v128_t a = wasm_f32x4_splat(0), b = a;
      for (int k = 0; k < 73; k++) {
        v128_t w = wasm_f32x4_splat(fmt.blur[k]);
        a = wasm_f32x4_add(
            a, wasm_f32x4_mul(w, wasm_v128_load(tmp + rows[k] + x)));
        b = wasm_f32x4_add(
            b, wasm_f32x4_mul(w, wasm_v128_load(tmp + rows[k] + x + 4)));
      }
      float *dst = field + y * W + x;
      v128_t floor = wasm_f32x4_splat(.05f);
      wasm_v128_store(dst,
                      wasm_f32x4_div(wasm_f32x4_sub(wasm_v128_load(dst), a),
                                     wasm_f32x4_pmax(a, floor)));
      wasm_v128_store(dst + 4,
                      wasm_f32x4_div(wasm_f32x4_sub(wasm_v128_load(dst + 4), b),
                                     wasm_f32x4_pmax(b, floor)));
    }
  }
  for (int y = 0; y < W + 6; y++)
    for (int x = 0; x < W + 6; x++)
      padded[y][x] = field[reflect(y - 3, W) * W + reflect(x - 3, W)];
#else
  for (int y = 0; y < W; y++)
    for (int x = 0; x < W; x++) {
      float a = 0;
      for (int k = -36; k <= 36; k++)
        a += field[y * W + reflect(x + k, W)] * fmt.blur[k + 36];
      tmp[y * W + x] = a;
    }
  for (int y = 0; y < W; y++)
    for (int x = 0; x < W; x++) {
      float a = 0;
      int i = y * W + x;
      for (int k = -36; k <= 36; k++)
        a += tmp[reflect(y + k, W) * W + x] * fmt.blur[k + 36];
      field[i] = (field[i] - a) / max(.05f, a);
    }
#endif
}
static void patch(int i, float *a) {
  int x = i % W, y = i / W;
  for (int r = -3; r <= 3; r++)
    for (int c = -3; c <= 3; c++)
      *a++ = field[reflect(y + r, W) * W + reflect(x + c, W)];
}
// Local 7x7 regularized least squares, as in qnext.reader.estimate.
static void estimate(int id, int count, int x, int y) {
  float A[49][49] = {0}, b[49] = {0}, v[49], filter[49];
  int n = 0;
  for (int j = 0; j < count * 32; j++) {
    int i = fmt.pilots[j];
    if (i % W < x - 48 || i / W < y - 48)
      continue;
    patch(i, v);
    n++;
    float t = 1 - 2 * fmt.known[id][j];
    for (int r = 0; r < 49; r++) {
      b[r] += v[r] * t;
      for (int c = 0; c <= r; c++)
        A[r][c] += v[r] * v[c];
    }
  }
  for (int r = 0; r < 49; r++) {
    A[r][r] += .06f;
    for (int c = 0; c <= r; c++) {
      float z = A[r][c];
      for (int k = 0; k < c; k++)
        z -= A[r][k] * A[c][k];
      A[r][c] = r == c ? sqrtf(max(z, 1e-6f)) : z / A[c][c];
    }
    float z = b[r];
    for (int k = 0; k < r; k++)
      z -= A[r][k] * v[k];
    v[r] = z / A[r][r];
  }
  float gain = 0, norm = 0;
  for (int r = 48; r >= 0; r--) {
    float z = v[r];
    for (int k = r + 1; k < 49; k++)
      z -= A[k][r] * filter[k];
    filter[r] = z / A[r][r];
    gain += b[r] * filter[r];
    norm += filter[r] * filter[r];
  }
  gain /= n;
  float scale = 2 * gain / max(.012f, gain - gain * gain - .06f * norm / n);
#ifdef __wasm_simd128__
  // Apply the 7x7 filter to eight cells in parallel, reusing the reflected rim.
  for (int r = y; r < min(y + 96, W); r++)
    for (int c = x; c < min(x + 96, W); c += 8) {
      v128_t a = wasm_f32x4_splat(0), b = a;
      for (int dy = 0; dy < 7; dy++)
        for (int dx = 0; dx < 7; dx++) {
          float *p = &padded[r + dy][c + dx];
          v128_t f = wasm_f32x4_splat(filter[dy * 7 + dx]);
          a = wasm_f32x4_add(a, wasm_f32x4_mul(f, wasm_v128_load(p)));
          b = wasm_f32x4_add(b, wasm_f32x4_mul(f, wasm_v128_load(p + 4)));
        }
      v128_t s = wasm_f32x4_splat(scale), lo = wasm_f32x4_splat(-12),
             hi = wasm_f32x4_splat(12);
      wasm_v128_store(
          llr + r * W + c,
          wasm_f32x4_pmin(hi, wasm_f32x4_pmax(lo, wasm_f32x4_mul(a, s))));
      wasm_v128_store(
          llr + r * W + c + 4,
          wasm_f32x4_pmin(hi, wasm_f32x4_pmax(lo, wasm_f32x4_mul(b, s))));
    }
#else
  for (int r = y; r < min(y + 96, W); r++)
    for (int c = x; c < min(x + 96, W); c++) {
      int i = r * W + c;
      patch(i, v);
      float z = 0;
      for (int k = 0; k < 49; k++)
        z += filter[k] * v[k];
      llr[i] = clip(z * scale);
    }
#endif
}

static float current[T][B], q[T], votes[150][256], pooled[256], pose[4];
static float views[T][3][B], weights[T][3], poses[T][3][4], best_q[T];
static u8 identity[32], candidate[32], coverage[150][36];
static int locked, foreign, identified, covered;
API void *key(void) { return locked ? identity : 0; }
API void *map(void) { return coverage; }
API int total(void) { return covered; }
API void begin(float x, float y, float zoom, float angle) {
  pose[0] = x;
  pose[1] = y;
  pose[2] = zoom;
  pose[3] = angle;
  for (int i = 0; i < T; i++)
    q[i] = 0;
  for (int i = 0; i < 256; i++)
    pooled[i] = 0;
  foreign = identified = 0;
}
static int crc_ok(u8 *p) {
  u32 crc = ~0u;
  for (int i = 0; i < 28; i++) {
    crc ^= p[i];
    for (int j = 0; j < 8; j++)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320u : 0);
  }
  for (int j = 0; j < 4; j++)
    if (p[31 - j] != (u8)(~crc >> (8 * j)))
      return 0;
  return p[24] == 0 && (p[25] * 65536 + p[26] * 256 + p[27]) <= 200264;
}
static void flip(u8 *a, int i) { a[i / 8] ^= 128 >> (i % 8); }
static void label(float *a) {
  u8 raw[32] = {0};
  int weak[20], n = 0, errors = 0;
  for (int i = 0; i < 256; i++) {
    int fixed = i < 64 || (i >= 160 && i < 205);
    int bit = a[i] < 0, known = (fmt.labels[0][i / 8] >> (7 - i % 8)) & 1;
    if (fixed) {
      errors += bit != known;
      bit = known;
    } else {
      int j = n;
      while (j > 0 && absf(a[weak[j - 1]]) > absf(a[i])) {
        if (j < 20)
          weak[j] = weak[j - 1];
        j--;
      }
      if (j < 20)
        weak[j] = i;
      if (n < 20)
        n++;
    }
    if (bit)
      flip(raw, i);
  }
  if (errors > 16)
    return;
  if (!crc_ok(raw)) {
    for (int i = 0; i < 20; i++) {
      flip(raw, weak[i]);
      if (crc_ok(raw))
        goto found;
      for (int j = i + 1; j < 20; j++) {
        flip(raw, weak[j]);
        if (crc_ok(raw))
          goto found;
        for (int k = j + 1; k < 13; k++) {
          flip(raw, weak[k]);
          if (crc_ok(raw))
            goto found;
          flip(raw, weak[k]);
        }
        flip(raw, weak[j]);
      }
      flip(raw, weak[i]);
    }
    return;
  }
found:
  for (int i = 0; i < 32; i++) {
    if ((locked && identity[i] != raw[i]) ||
        (identified && candidate[i] != raw[i]))
      foreign = 1;
    candidate[i] = raw[i];
  }
  identified = 1;
}
#ifdef __wasm_simd128__
#include "warp.h"
#endif
API int read_field(int id, int base, u32 low, u32 high) {
  if ((unsigned)id >= 150 || base < 0 || base + fmt.counts[id] > T)
    return 0;
  int count = fmt.counts[id];
  if (!crosses(count))
    return 0;
#ifdef __wasm_simd128__
  smooth_field();
#endif
  sample();
  for (int y = 0; y < W; y += 96)
    for (int x = 0; x < W; x += 96)
      estimate(id, count, x, y);
  int good = 0;
  for (int j = 0; j < count; j++) {
    int tile = fmt.tiles[j];
    if (!quality[tile] || !(((tile < 32 ? low : high) >> (tile % 32)) & 1))
      continue;
    float value = 0;
    int correct = 0;
    for (int l = 32 * j; l < 32 * j + 32; l++) {
      float z = llr[fmt.pilots[l]] * (1 - 2 * fmt.known[id][l]);
      value += z;
      correct += z > 0;
    }
    float w = quality[tile] * min(1, value / 384);
    if (correct < 23 || w <= .07f)
      continue;
    q[base + j] = w;
    good++;
    for (int l = 0; l < B; l++)
      current[base + j][l] = llr[fmt.slots[j * B + l]];
  }
  if (good < 3) {
    for (int j = 0; j < count; j++)
      q[base + j] = 0;
    return 0;
  }
  if (quality[8]) {
    for (int i = 0; i < 256; i++) {
      float z = llr[fmt.copies[i]] + llr[fmt.copies[256 + i]];
      if (((fmt.labels[id][i / 8] ^ fmt.labels[0][i / 8]) >> (7 - i % 8)) & 1)
        z = -z;
      pooled[i] += z;
      votes[id][i] = z;
    }
    label(votes[id]);
  }
  return good;
}
API int commit(void) {
  if (!identified)
    label(pooled);
  if (foreign)
    return -1;
  if (identified) {
    for (int i = 0; i < 32; i++)
      identity[i] = candidate[i];
    locked = 1;
  } else {
    if (!locked)
      return 0;
    int hits = 0;
    for (int i = 0; i < T; i++)
      if (q[i]) {
        int best = 0;
        for (int k = 1; k < 3; k++)
          if (weights[i][k] > weights[i][best])
            best = k;
        if (!weights[i][best])
          continue;
        int same = 0;
        for (int j = 0; j < B; j++)
          same += (views[i][best][j] < 0) == (current[i][j] < 0);
        if (same < .60f * B && q[i] > .32f && weights[i][best] > .32f)
          return -1;
        hits += same > .73f * B;
      }
    if (hits < 4)
      return 0;
  }
  int changed = 0, i = 0;
  for (int id = 0; id < 150; id++)
    for (int j = 0; j < fmt.counts[id]; j++, i++) {
      if (!q[i])
        continue;
      if (q[i] > best_q[i] + .005f)
        best_q[i] = q[i];
      int slot = 0;
      for (int k = 0; k < 3; k++) {
        int close = 1;
        for (int d = 0; d < 4; d++)
          if (absf(poses[i][k][d] - pose[d]) >= .075f)
            close = 0;
        if (close && weights[i][k]) {
          slot = k;
          break;
        }
        if (weights[i][k] < weights[i][slot])
          slot = k;
      }
      if (q[i] <= weights[i][slot])
        continue;
      if (!slot && !weights[i][0]) {
        covered++;
      }
      weights[i][slot] = q[i];
      changed++;
      for (int d = 0; d < 4; d++)
        poses[i][slot][d] = pose[d];
      for (int j = 0; j < B; j++)
        views[i][slot][j] = current[i][j];
    }
  return changed;
}
// Pack the two groups directly into disjoint halves of the free observation
// buffer. A 508-bit tile starts on alternate sides of an eight-word row.
#ifdef __wasm_simd128__
API void *merge(int mask) {
  const v128_t lo = wasm_f32x4_splat(-12), hi = wasm_f32x4_splat(12);
  for (int i = 0; i < T; i++) {
    float *w = weights[i], m = max(.01f, max(w[0], max(w[1], w[2])));
    v128_t a = wasm_f32x4_splat(w[0] / m), b = wasm_f32x4_splat(w[1] / m),
           c = wasm_f32x4_splat(w[2] / m);
    for (int g = 0; g < 2; g++) {
      if (!(mask & (15 << (g * 4))))
        continue;
      for (int j = 4 * (g ^ (i & 1)); j < B; j += 8) {
        v128_t z = wasm_f32x4_mul(wasm_v128_load(views[i][0] + j), a);
        z = wasm_f32x4_add(z,
                           wasm_f32x4_mul(wasm_v128_load(views[i][1] + j), b));
        z = wasm_f32x4_add(z,
                           wasm_f32x4_mul(wasm_v128_load(views[i][2] + j), c));
        wasm_v128_store((u8 *)&current + 16 * (g * N + (i * B + j) / 8),
                        wasm_f32x4_pmin(hi, wasm_f32x4_pmax(lo, z)));
      }
    }
  }
  return current;
}
#endif
static float belief[N], msg[3 * K + 2 * M];
static u8 raw[K / 8];
API void *packet(void) { return raw; }
// Layered normalized min-sum, equivalent to qnext/minsum.cpp.
static float channel[N];
static int solve(int word, int limit) {
  if ((unsigned)word >= 8 || !locked)
    return 0;
  int ix = 0;
  for (int i = 0; i < T; i++) {
    float *w = weights[i], m = max(.01f, max(w[0], max(w[1], w[2])));
    for (int j = (word - i * B % 8 + 8) % 8; j < B; j += 8) {
      float z = 0;
      for (int k = 0; k < 3; k++)
        z += views[i][k][j] * (w[k] / m);
      belief[fmt.perm[ix]] = clip(z) * (1 - 2 * fmt.whiten[ix]);
      if (limit == 3)
        channel[fmt.perm[ix]] = belief[fmt.perm[ix]];
      ix++;
    }
  }
  for (int i = 0; i < 3 * K + 2 * M; i++)
    msg[i] = 0;
  for (int iter = 1; iter <= limit; iter++) {
    for (int r = 0; r < M; r++) {
      int ids[32], count = 0;
      for (int i = fmt.starts[r]; i < fmt.starts[r + 1]; i++)
        ids[count++] = fmt.edges[i];
      ids[count++] = K + r;
      if (r)
        ids[count++] = K + r - 1;
      float extr[32], a = 1e8f, b = 1e8f, *row = msg + fmt.starts[r] + 2 * r;
      int parity = 0, pos = 0;
      for (int i = 0; i < count; i++) {
        float v = belief[ids[i]] - row[i], t = absf(v);
        extr[i] = v;
        parity ^= v < 0;
        if (t < a) {
          b = a;
          a = t;
          pos = i;
        } else
          b = min(b, t);
      }
      for (int i = 0; i < count; i++) {
        float out = min(22.f, .8f * (i == pos ? b : a));
        if (parity ^ (extr[i] < 0))
          out = -out;
        row[i] = out;
        belief[ids[i]] = out + extr[i];
      }
    }
    int errors = 0;
    for (int r = 0; r < M; r++) {
      int parity = (belief[K + r] < 0) ^ (r && belief[K + r - 1] < 0);
      for (int i = fmt.starts[r]; i < fmt.starts[r + 1]; i++)
        parity ^= belief[fmt.edges[i]] < 0;
      errors += parity;
    }
    if (!errors) {
      for (int i = 0; i < K / 8; i++) {
        int b = 0;
        for (int j = 0; j < 8; j++)
          b = b * 2 + (belief[i * 8 + j] < 0);
        raw[i] = b;
      }
      return iter;
    }
    if (iter == 6 && errors > M / 5)
      return 0;
  }
  return 0;
}
API int decode(int word) { return solve(word, 35); }
#include "navigation.h"
