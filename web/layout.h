typedef unsigned char u8;
typedef unsigned int u32;
#define API __attribute__((visibility("default")))
#define N 314325
#define K 200880
#define M (N - K)
#define B 508
#define T 4950
#define W 144
#define S 432
#define F (W * W)
#define absf __builtin_fabsf
#define sqrtf __builtin_sqrtf
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max(a, b) ((a) > (b) ? (a) : (b))
static struct {
  int starts[M + 1], edges[3 * K], perm[N], pilots[1120], slots[35 * B],
      copies[512], tiles[35];
  float gamma[256], blur[73], g[5];
  u8 known[150][1120], whiten[N], counts[150], labels[150][32];
} fmt;
