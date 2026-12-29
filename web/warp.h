// Warp only the current field. Pixel centres and 1/32 quantization match
// INTER_LINEAR | WARP_INVERSE_MAP; outside the camera image the page is white.
static u8 sensor[8388608];
// The temporary tile buffer is free before detection. Convert the camera's
// RGBA data in stripes without allocating a second full OpenCV RGBA Mat.
API void *rgba_input(void) { return current; }
API void grayscale(unsigned offset, unsigned pixels, int blueFirst) {
  if (pixels > sizeof(current) / 4 || offset > sizeof(sensor) - pixels)
    return;
  const u8 *src = (const u8 *)current;
  unsigned red = blueFirst ? 3735 : 9798, blue = blueFirst ? 9798 : 3735;
  for (unsigned i = 0; i < pixels; i++) {
    const u8 *p = src + 4 * i;
    sensor[offset + i] =
        (red * p[0] + 19235 * p[1] + blue * p[2] + 16384) >> 15;
  }
}
// Rotate a single plane in cache-sized tiles. A sensor in landscape
// orientation can supply portrait video without constructing RGBA pixels.
API void orient(unsigned w, unsigned h, int angle) {
  if (!w || !h || w > sizeof(sensor) / h)
    return;
  u8 *src = (u8 *)&current;
  if (angle == 180) {
    for (unsigned i = 0; i < w * h; i++)
      sensor[w * h - 1 - i] = src[i];
    return;
  }
  for (unsigned y = 0; y < h; y += 32)
    for (unsigned x = 0; x < w; x += 32)
      for (unsigned j = y; j < min(y + 32, h); j++)
        for (unsigned i = x; i < min(x + 32, w); i++) {
          unsigned idx = angle == 90 ? i * h + h - 1 - j : (w - 1 - i) * h + j;
          sensor[idx] = src[j * w + i];
        }
}
static double matrix[9];
static unsigned short horizontal[S * S];
API void *camera_pixels(void) { return sensor; }
API void *transform(void) { return matrix; }
static int pixel(int x, int y, int w, int h) {
  return (unsigned)x < w && (unsigned)y < h ? sensor[y * w + x] : 255;
}
API void warp(int w, int h) {
  if (w < 1 || h < 1 || w > sizeof sensor / h)
    return;
  for (int r = 0; r < S; r++) {
    double u = matrix[1] * r + matrix[2], v = matrix[4] * r + matrix[5],
           d = matrix[7] * r + matrix[8];
    for (int col = 0; col < S; col++) {
      double scale = 32.0 / (d + matrix[6] * col);
      int a = __builtin_nearbyint((u + matrix[0] * col) * scale);
      int b = __builtin_nearbyint((v + matrix[3] * col) * scale);
      int x = a >> 5, y = b >> 5, fx = a & 31, fy = b & 31;
      int p, q;
      if ((unsigned)x < w - 1 && (unsigned)y < h - 1) {
        const u8 *t = sensor + y * w + x;
        p = t[0] * (32 - fx) + t[1] * fx;
        q = t[w] * (32 - fx) + t[w + 1] * fx;
      } else {
        p = pixel(x, y, w, h) * (32 - fx) + pixel(x + 1, y, w, h) * fx;
        q = pixel(x, y + 1, w, h) * (32 - fx) + pixel(x + 1, y + 1, w, h) * fx;
      }
      rect[r * S + col] = (p * (32 - fy) + q * fy + 512) >> 10;
    }
  }
}
// Exact 8-bit GaussianBlur(3x3, .55), reflect-101. The contiguous inner
// loops use the Wasm vectorizer, including widened integer multiply/add.
static void smooth_field(void) {
  for (int y = 0; y < S; y++) {
    u8 *a = rect + y * S;
    unsigned short *b = horizontal + y * S;
    b[0] = 186 * a[0] + 70 * a[1];
    for (int x = 1; x < S - 1; x++)
      b[x] = 186 * a[x] + 35 * (a[x - 1] + a[x + 1]);
    b[S - 1] = 186 * a[S - 1] + 70 * a[S - 2];
  }
  for (int y = 0; y < S; y++) {
    const unsigned short *a = horizontal + reflect(y - 1, S) * S,
                         *b = horizontal + y * S,
                         *c = horizontal + reflect(y + 1, S) * S;
    for (int x = 0; x < S; x++)
      blurred[y * S + x] = (186 * b[x] + 35 * (a[x] + c[x]) + 32768) >> 16;
  }
}
