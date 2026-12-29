// Four independent codewords, one float per SIMD lane. Same graph as reader.c.
#include "layout.h"
#include <wasm_simd128.h>
static float snapshot[N][4];
static v128_t beliefs[N], messages[3 * K + 2 * M];
static u8 packets[8][K / 8], iterations[8];
API void *tables(void) { return &fmt; }
API void *input(void) { return snapshot; }
API void *packet(void) { return packets; }
API void *counts(void) { return iterations; }

// All FF3-64X parity rows contain five or six information bits.
// Constant bounds let LLVM keep the whole row in registers.
static inline __attribute__((always_inline)) void row_update(int r, int degree,
                                                             int count) {
  const v128_t zero = wasm_i32x4_splat(0), cap = wasm_f32x4_splat(22),
               factor = wasm_f32x4_splat(.8f);

  int ids[8];
#pragma clang loop unroll(full)
  for (int k = 0; k < degree; k++)
    ids[k] = fmt.edges[fmt.starts[r] + k];
  ids[degree] = K + r;
  if (count > degree + 1)
    ids[degree + 1] = K + r - 1;
  v128_t *row = messages + fmt.starts[r] + 2 * r, extr[8];
  v128_t a = wasm_f32x4_splat(1e8f), b = a, parity = zero;
#pragma clang loop unroll(full)
  for (int i = 0; i < count; i++) {
    v128_t v = wasm_f32x4_sub(beliefs[ids[i]], row[i]);
    extr[i] = v;
    parity = wasm_v128_xor(parity, wasm_f32x4_lt(v, zero));
    v128_t t = wasm_f32x4_abs(v);
    b = wasm_f32x4_pmin(b, wasm_f32x4_pmax(a, t));
    a = wasm_f32x4_pmin(a, t);
  }
  // Equal minima imply a == b. Excluding either equal entry is safe.
  v128_t small = wasm_f32x4_pmin(cap, wasm_f32x4_mul(a, factor));
  v128_t large = wasm_f32x4_pmin(cap, wasm_f32x4_mul(b, factor));
#pragma clang loop unroll(full)
  for (int i = 0; i < count; i++) {
    v128_t v = extr[i];
    v128_t mag =
        wasm_v128_bitselect(large, small, wasm_f32x4_eq(wasm_f32x4_abs(v), a));
    v128_t neg = wasm_v128_xor(parity, wasm_f32x4_lt(v, zero));
    row[i] = wasm_v128_bitselect(wasm_f32x4_neg(mag), mag, neg);
    beliefs[ids[i]] = wasm_f32x4_add(row[i], v);
  }
}

API int batch(int offset, int mask) {
  if (offset != 0 && offset != 4)
    return 0;
  int active = (mask >> offset) & 15, done = 0;
  for (int j = 0; j < 4; j++)
    iterations[offset + j] = 0;
  if (!active)
    return 0;
  const v128_t zero = wasm_i32x4_splat(0);
  for (int i = 0; i < N; i++) {
    v128_t v = wasm_v128_load(snapshot[i]);
    beliefs[fmt.perm[i]] = fmt.whiten[i] ? wasm_f32x4_neg(v) : v;
  }
  for (int i = 0; i < 3 * K + 2 * M; i++)
    messages[i] = zero;
  for (int iter = 1; iter <= 35; iter++) {
    for (int r = 0; r < M; r++) {
      int degree = fmt.starts[r + 1] - fmt.starts[r];
      if (r == 0) {
        if (degree == 5)
          row_update(r, 5, 6);
        else if (degree == 6)
          row_update(r, 6, 7);
        else
          return 0;
      } else if (degree == 5)
        row_update(r, 5, 7);
      else if (degree == 6)
        row_update(r, 6, 8);
      else
        return 0;
    }
    v128_t errors = zero, prev = zero;
    for (int r = 0; r < M; r++) {
      v128_t s = wasm_f32x4_lt(beliefs[K + r], zero);
      v128_t parity = wasm_v128_xor(s, prev);
      prev = s;
      for (int i = fmt.starts[r]; i < fmt.starts[r + 1]; i++)
        parity =
            wasm_v128_xor(parity, wasm_f32x4_lt(beliefs[fmt.edges[i]], zero));
      errors = wasm_i32x4_sub(errors, parity);
      // Only iteration six needs exact failure counts. On every other
      // iteration a failed check in each active lane rules out convergence.
      if (iter != 6 && (r & 31) == 31 &&
          !(active & wasm_i32x4_bitmask(wasm_i32x4_eq(errors, zero))))
        break;
    }
    int counts[4];
    wasm_v128_store(counts, errors);
    for (int j = 0; j < 4; j++) {
      if (!(active & (1 << j)))
        continue;
      if (!counts[j]) {
        int word = offset + j;
        for (int i = 0; i < K / 8; i++) {
          int b = 0;
          for (int k = 0; k < 8; k++)
            b = b * 2 +
                ((wasm_i32x4_bitmask(wasm_f32x4_lt(beliefs[i * 8 + k], zero)) >>
                  j) &
                 1);
          packets[word][i] = b;
        }
        iterations[word] = iter;
        active &= ~(1 << j);
        done |= 1 << word;
      } else if (iter == 6 && counts[j] > M / 5)
        active &= ~(1 << j);
    }
    if (!active)
      break;
  }
  return done;
}
