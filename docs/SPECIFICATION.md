# FF3-64X paper format

This document specifies the original **F64X** and the **F64M** extension,
version 1. All byte offsets and grid indices are zero-based. Integer fields
are unsigned big-endian. Pack bits most significant first. SHA-256 values
occupy 32 raw bytes. Concatenation is denoted by `||`.

## File and sheet

F64X stores the original bytes directly as a single sheet payload P.
F64M stores the following structure in P. Its fixed part occupies 46 bytes.

| Offset | Bytes | Meaning |
|---:|---:|---|
| 0 | 1 | Version 1 |
| 1 | 2 | One-based sheet number i |
| 3 | 2 | Sheet count n, from 1 to 65535 |
| 5 | 8 | Original byte length S |
| 13 | 32 | SHA-256 of the entire original file |
| 45 | 1 | UTF-8 filename length L, from 1 to 255 bytes |
| 46 | L | Original basename including extension, no terminator |
| 46 + L | variable | File slice starting at (i - 1) C |

Set C = 200264 - 46 - L and n = max(1, ceil(S/C)). For 1 <= i <= n
take min(C, S - (i - 1) C) bytes. The last slice has no padding here.
An empty file still has one sheet. Preserve the UTF-8 sequence. Reject
invalid UTF-8, paths, ASCII control characters, DEL, Windows forbidden
characters, trailing dots or spaces and device names. Never interpret
metadata as a path or overwrite a file.

Group verified sheets by filename, S, n and file hash. Reject inconsistent
headers, mixed sets and conflicting duplicates. Skip identical copies.
Require every index, concatenate in ascending order, then check S and file
hash before releasing data. The printed ten hex digits are a convenience
prefix of the file hash. Use the full hash to verify data.

## Eight packets per sheet

Let Z = length(P) <= 200264 and H = SHA-256(P). A field label contains
the sheet hash prefix, not the file hash prefix. For k = 0 through 7:

1. Form the eight ASCII bytes `OF03F64M` (legacy `OF03F64X`).
2. Append k as one byte, Z as four bytes, then H.
3. Append 25033 bytes starting at offset 25033 k of P, padding with
   zeros on the right. Append SHA-256 of the 25078 bytes so far.

The result is 25110 bytes or K = 200880 bits. Verify every packet hash,
profile, index, Z and H. Concatenate the eight slices, trim to Z, check H
and compare the label. Interpret metadata only for F64M. Do not infer the
version from an arbitrary legacy payload.

## Deterministic tables

All permutations and bits use one uninterrupted stream, initialized once
per layout. Integer arithmetic in this pseudocode is exact. ROTR64 rotates
a 64-bit word right. Each call to next32 takes the next emitted word.

```text
s = 193172431055984691962064057083264812410
repeat:
    s = (47026247687942121848144207491837523525 * s
        +43951955004567835629117707843183002217) mod 2^128
    v = (s XOR (s >> 64)) mod 2^64
    w = ROTR64(v, s >> 122)
    emit low 32 bits of w, then high 32 bits
```

To shuffle an array, for j from length minus one down to 1, set mask to
2^bit_length(j) - 1. Draw next32 AND mask until the value r is at most j.
Swap entries j and r. To draw b binary values, take bits 7, 15, 23, 31
in that order from each new next32. Discard excess bits on the last draw.

Start with cells 0 through 575 in row-major order in a 24 x 24 tile,
excluding the central 6 x 6 square (both coordinates 9 through 14).
Generate these arrays in exactly this order:

1. Shuffle a fresh copy of the 540 cells. Keep the first 512 as label slots.
2. Independently shuffle the original cells 35 times to make V[0..34].
3. Draw 150 x 35 x 32 pilot bits in field, tile ordinal, pilot order.
4. Shuffle 0 through K - 1 three times independently. Concatenate as E.
5. Shuffle 0 through N - 1 once as Q, with N = 314325.
6. Draw N whitening bits W.

## Error correction and interleaving

For each packet unpack K bits U. Form three banks of B = 37815 checks.
For row r = b B + j, b in 0..2, j in 0..B-1, the edge interval starts
at b K + floor(j K / B) and stops before b K + floor((j+1) K / B).
XOR the U bits indexed by E in this interval with the previous parity bit
(initially zero). Append this new parity bit to U. Carry across bank
boundaries. Transmit bit t as U[Q[t]] XOR W[t].

Interleave the eight words one bit at a time in packet order, starting
with bit zero of packet zero. Use all 2514600 bits. To decode, invert
the mapping and whitening. For soft decoding use positive evidence for
zero, negative for one and zero for erasures. Each parity equation includes
the current parity bit and, except in row zero, the previous one. The
Python implementation uses layered normalized min-sum (factor 0.8, message
magnitude capped at 22). Decoding schedules may differ. Integrity checks
remain mandatory even when every parity equation holds.

## Printed layout

Render a 4961 x 7016 white raster at 600 dpi on portrait A4. The grid
starts at pixel (320,268) and has 1440 x 2160 cells of 3 x 3 pixels each.
One is black. Text above the grid is informational. There are ten columns
and fifteen rows of 144 x 144 cell fields. Field f = 10 row + column
contains 36 tiles in row-major order, six per row. Within every tile,
blacken the upper-left and lower-right 3 x 3 quadrants of its reserved
central square and leave the other quadrants white.

Tile 8 holds a 32-byte label, repeated twice in the 512 label slots.
Build its first 28 bytes as follows:

```text
ASCII "OF03" || 01 0B || u8(f) || 00 || H[0:12] || 00 01 00 01 || u32(Z)
```

Append the four-byte CRC-32 (IEEE, as in zlib.crc32) of those 28 bytes.
The two constant 16-bit values stay at one, even for F64M. Actual numbering
is carried inside P. A valid label identifies a sheet before packet recovery.

Visit fields in ascending order. Visit tiles in ascending order excluding
8, 14, 15, 20, 21. When row + column is odd, append tiles 14, 15, 20, 21
in that order. For tile ordinal j place the 32 pilots in the first 32
positions of V[j] and the next 508 interleaved bits in its remaining slots.
Skip unused pilots. A total of 4950 tiles carry data.

For even row + column replace the entire central 48 x 48 cell region
(coordinates 48 through 95) with white. Place a 6 x 6 module marker at
(54,54), six cells per module. The outer ring is black. Inside, read the
following 16-bit hex word for index floor(f/2) MSB first, row-major,
with set bits **white**. These correspond to OpenCV DICT_4X4_250 ID f.

```text
B532 332D 549E 9E2E FEDA
11A7 2A0F 263E 6600 76AF
868B CCD5 FE47 ACE4 2123
57B2 F0CB 0929 04FF 1C5A
1718 328C 24E8 2D3F 502E
5568 5F97 6867 61E9 6FE5
67DF 80A0 8BA2 846C 859C
BB7C B65B B7AB C962 D3D5
CC98 C537 F925 EE2A 3575
0ACF 2DC1 43F4 4FD3 70C7
7A6E ED4F FEA6 0043 0A86
0097 0A31 0B01 0B58 182D
1078 1274 1AF9 0C0E 0433
0EFD 0FA4 05B5 07DB 1439
1D80 1F8B 1DB1 28E9 2853
```

## Decoder guidance

Fit a projective transform to detected marker corners. Rectify each field
and refine registration at tile centers by correlating the checkerboards.
Estimate local brightness, use known pilots to train a local linear filter
and turn responses into signed confidence. Reject weak or clipped tiles.
Combine compatible views of the same sheet only. Unknown regions remain
erasures. Validate the label CRC before assigning a sheet identity.
Decode each word, verify packets and reassemble as described above.

## Interoperability vectors

For three bytes 61 62 63, without line ending, hash the packed row-major
grid (388800 bytes, no margins or PBM header).

| Mode | SHA-256 of packed grid |
|---|---|
| F64X (no filename) | `75c5388becb2401b9b18998ff0334ca5d0d563a43d3102a7c20156584fa40975` |
| F64M (abc.txt) | `d7c84e36996908c858eab2ad7fc9540a5b724a5de276a5299295984d818e7119` |

For the second vector Z = 56 and H is
`bf6f868fb239d522afbf09733875eb75efbbd8c89be253803fc6660b2706237f`.

Both the [English paper](OPTAR2-FF3-64X-EN.pdf) and the
[Czech paper](OPTAR2-FF3-64X.pdf) include the F64X grid (`abc.pbm`) and
reference codec (`ff3_reference.py`) as PDF attachments. Pages 35–36 give
intermediate values for the first vector. Page 40 describes F64M.
Page 41 prints the first vector at actual size on A4.
