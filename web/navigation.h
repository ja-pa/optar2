// Hybrid V4. Keep in sync with mobile/navigation.py and mobile/route.py.
#define MATH(name) __attribute__((import_module("math"), import_name(#name)))
MATH(exp) double exp(double);
MATH(log1p) double log1p(double);
MATH(pow) double pow(double, double);

static int serial, last_probe = -6, stale, repair, checks = -1;
static int target = -1, previous = -1, visits;
static float pilot[T], conflict[150], pressure[N];
// flow.fast_decode.quality and eligible, for the fixed 64X code rate.
static double confidence;
API double confidence_score(void) { return confidence; }
API int eligible(void) {
  double rate = (double)K / N;
  return confidence >= rate + .035 + .18 * max(0, .82 - rate) +
                           .24 * max(0, (double)covered / T - confidence);
}
static double lastX, lastY, lastTime, headingX, headingY, since, recent[150];
static u8 risk[150], framed[150];
static int need[150];
API void *risks(void) { return risk; }
API void *needs(void) { return need; }
API void *framing(void) { return framed; }
API int repairing(void) { return repair; }
API int failed_checks(void) { return checks; }
API int stalled(void) { return stale; }

static void probe(int word) {
  solve(word, 3);
  for (int i = 0; i < N; i++)
    pressure[i] = 0;
  checks = 0;
  for (int r = 0; r < M; r++) {
    int failed = (belief[K + r] < 0) ^ (r && belief[K + r - 1] < 0);
    for (int j = fmt.starts[r]; j < fmt.starts[r + 1]; j++)
      failed ^= belief[fmt.edges[j]] < 0;
    if (!failed)
      continue;
    checks++;
    // Every information bit has degree three in FF3-64X.
    for (int j = fmt.starts[r]; j < fmt.starts[r + 1]; j++)
      pressure[fmt.edges[j]] += 1.f / 3;
    pressure[K + r] += r == M - 1 ? 1 : .5f;
    if (r)
      pressure[K + r - 1] += .5f;
  }
  int start = 0, tiles = 0;
  for (int id = 0; id < 150; id++) {
    tiles += fmt.counts[id];
    int end = (tiles * B + 7 - word) / 8;
    double sum = 0;
    for (int i = start; i < end; i++) {
      int j = fmt.perm[i];
      int changed = channel[j] != 0 && (channel[j] < 0) != (belief[j] < 0);
      sum += (pressure[j] + changed + 1 / (1 + absf(belief[j]))) / 3;
    }
    conflict[id] = .35 * conflict[id] + .65 * sum / (end - start);
    start = end;
  }
}
static double sqr(double x) { return x * x; }
static double norm(double x, double y) { return __builtin_sqrt(x * x + y * y); }
static double X(int i) { return .4 * (i % 10) + .2; }
static double Y(int i) { return .4 * (i / 10) + .2; }

static int choose(double stamp, double pitch) {
  double x = pose[0], y = pose[1], dt = stamp - lastTime;
  double mx = x - lastX, my = y - lastY, len = norm(mx, my);
  if (lastTime > 0 && dt > 0 && dt < 2000 && len < 2.6) {
    headingX *= exp(-dt / 1400);
    headingY *= exp(-dt / 1400);
    if (len > .08) {
      headingX += mx / len * min(len, .65);
      headingY += my / len * min(len, .65);
    }
  } else
    headingX = headingY = 0;
  lastTime = stamp;
  lastX = x;
  lastY = y;
  double scale = max(.38, norm(headingX, headingY));
  double size = min(1.3, max(.6, 2.8 / pitch)) * (repair ? .72 : 1);
  double scores[150], peak = 0;
  for (int i = 0; i < 150; i++) {
    peak = max(peak, need[i]);
    double d = norm(X(i) - x, Y(i) - y);
    int border = i < 10 || i >= 140 || i % 10 == 0 || i % 10 == 9;
    int seen = border && framed[i] != 2 ? framed[i] : d < .46;
    recent[i] = recent[i] * .78 + exp(-sqr(d / .65)) + .4 * seen;
    if (target == i && seen)
      visits++;
  }
  int best = 0;
  for (int i = 0; i < 150; i++) {
    double dx = X(i) - x, dy = Y(i) - y, d = norm(dx, dy);
    double forward = (dx * headingX + dy * headingY) / (scale * max(.3, d));
    double mass = 0, value = 0, path = 0, area = 0;
    for (int j = 0; j < 150; j++) {
      double a = exp(
          -.5 * (sqr((X(i) - X(j)) / (.7 * size)) + sqr((Y(i) - Y(j)) / size)));
      double b = exp(-(sqr(x + .5 * dx - X(j)) + sqr(y + .5 * dy - Y(j))) /
                     sqr(.8 * size));
      mass += a;
      value += a * need[j];
      area += b;
      path += b * need[j];
    }
    double benefit = value / pow(mass, .72) + 2 * need[i];
    double score = (benefit + .75 * path / max(1, area)) * (1 + .31 * forward) /
                   (1 + .34 * d) / (1 + .35 * recent[i]);
    if (target >= 0) {
      double u = X(i) - X(target), v = Y(i) - Y(target), travel = norm(u, v);
      score /= 1 + .18 * travel;
      if (previous >= 0 && target != previous) {
        double lx = X(target) - X(previous), ly = Y(target) - Y(previous);
        score *= 1 + .22 * (u * lx + v * ly) / (max(.4, travel) * norm(lx, ly));
      }
      if (visits >= 2 && travel < .58)
        score *= .25;
    }
    score *= .45 + .55 * need[i] / max(1, peak);
    if (need[i] < .6 * peak)
      score *= .15;
    scores[i] = score;
    if (score > scores[best])
      best = i;
  }
  double age = stamp - since;
  if (target < 0 || (target != best &&
                     ((need[target] < .59 * peak && age >= 950) ||
                      (age >= 2000 &&
                       (visits >= 2 ||
                        (age >= 3400 && scores[best] > 1.45 * scores[target]) ||
                        (age >= 6500 && scores[best] > scores[target])))))) {
    previous = target;
    target = best;
    since = stamp;
    visits = 0;
  }
  return target;
}
API int navigate(double stamp, double pitch, int decoded) {
  serial++;
  if (!locked)
    return -1;
  double gain = 0;
  for (int i = 0; i < T; i++) {
    float best = best_q[i];
    gain += max(0, best - pilot[i]);
    pilot[i] = best;
  }
  stale = gain < 2 ? stale + 1 : 0;
  repair = covered >= .95 * T || (covered > .82 * T && stale >= 3);
  if (repair && serial - last_probe >= 5) {
    int words[8], n = 0;
    for (int i = 0; i < 8; i++)
      if (!(decoded & (1 << i)))
        words[n++] = i;
    if (n) {
      last_probe = serial;
      probe(words[serial % n]);
    }
  }
  int i = 0;
  confidence = 0;
  for (int id = 0; id < 150; id++) {
    double total = 0, uncertain = 0;
    int count = fmt.counts[id];
    for (int j = 0; j < count; j++, i++) {
      float *w = weights[i], q = pilot[i];
      double entropy = 0;
      if (!q)
        entropy = 1;
      else {
        for (int b = 0; b < B; b += 16) {
          float z = 0;
          float top = max(w[0], max(w[1], w[2]));
          for (int k = 0; k < 3; k++)
            z += views[i][k][b] * (w[k] / top);
          double t = absf(clip(z)) * .5;
          entropy += log1p(exp(-t)) + t / (1 + exp(t));
          t = absf(clip(z)) * .8;
          confidence +=
              1 - (log1p(exp(-t)) + t / (1 + exp(t))) / .6931471805599453;
        }
        entropy /= 32 * .6931471805599453;
      }
      double weak = max(0, 1 - q / .48),
             slots = max(0, 1 - min(w[0], min(w[1], w[2])) / .36);
      double local = .52 * weak * weak + .32 * entropy + .16 * slots * weak;
      total += local + (q == 0 ? (repair ? .45 : 2.4) : 0);
      uncertain += entropy;
      coverage[id][fmt.tiles[j]] =
          q ? 1 + (int)__builtin_nearbyint(100 * local) : 0;
    }
    double parity = min(1, 3 * conflict[id]);
    need[id] = __builtin_nearbyint(100 * (total / count + .28 * parity));
    risk[id] =
        __builtin_nearbyint(100 * (.6 * uncertain / count + .4 * parity));
  }
  confidence /= T * 32;
  return choose(stamp, pitch);
}
