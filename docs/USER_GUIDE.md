# From file to paper and back

## Choose a format

Use PDF for printing and PNG for a lossless image of a single sheet. A page
contains 200,218 bytes minus the UTF-8 length of the filename. A file named
`backup.bin` fits up to 200,208 bytes per sheet. Only the basename is stored.
Use a short portable name without path separators or reserved Windows names.

```sh
optar2 encode backup.bin -o backup.pdf --split --title "Family photos 2025"
```

A 409,600-byte file produces `backup-001.pdf`, `backup-002.pdf` and
`backup-003.pdf`. If it fits, you get just `backup.pdf`. Without `--split`,
oversized input reports the required sheet count. Split mode requires PDF.
A Python caller uses `encode(source, output, split=True, title="Family photos 2025")`.

The optional title is printed in the top margin of each PDF or PNG.
Use 1 to 32 printable ASCII characters. Anyone holding the paper can read
the title. It does not change the stored filename, capacity or file hash.

## Print

1. Print at 100% on A4 portrait, preferably on a monochrome 600 dpi printer.
   Disable fit-to-page, smoothing, toner saving and any extra headers.
2. Check the short file hash and sheet number at the top. Keep all sheets
   flat and clean. You need every sheet. Print a second set for redundancy.
3. Before relying on the archive, scan a physical copy and compare the
   recovered file with the source. Keep a separate backup.

## Use the mobile reader

[Open the reader in Chrome](https://ja-pa.github.io/optar2/) and wait for
**Offline ready**. For a network without internet access, see the
[local HTTPS setup](../README.md#hosted-reader).

1. Choose **Camera preview**, check focus, then **Start scan**. Keep the
   title at the top. Move slowly across overlapping areas of one page.
   Keep at least three square markers in view. Avoid glare and shadows.
2. Follow the white frame. Red areas are missing, orange areas are weak.
   Green means sampled. Only the hash check establishes recovery.
3. Choose **Stop and recover** if necessary. If data is missing, resume and
   cover weak areas. Alternatively, use **Load images** for JPEG or PNG
   views of one sheet at a time.
4. Choose **Next sheet** for the same archive. The app lists missing pages.
   Reading a sheet twice does not advance the count. Keep the tab open.
   **Start over** discards every sheet in memory.
5. After verification, choose **Save verified file**. Only open files from
   trusted sources. A hash protects against corruption, not malicious content.

## Use saved images

Start with a 600 dpi grayscale PNG scan of each complete sheet. A single
photo must resolve the tiny data cells across the entire page. If it does
not, supply overlapping close-ups. The CLI reads images, not PDF files.

```sh
optar2 decode scan.png -o recovered.bin
optar2 decode "photos/*.jpg" "scans/*.png" -o recovered.bin
```

Keep each folder limited to one archive. The decoder groups views by sheet,
checks the eight packets and joins the pages by number. If a sheet is missing,
add its scans and rerun with the complete input set. A conflicting archive
or failed integrity check prevents output. Use a new destination if the file
already exists. Legacy sheets default to `ff3-recovered.bin`.

## Limits and troubleshooting

- **No readable pages**. Check orientation, focus and lighting. Include
  markers, increase resolution or move closer. Do not send images through
  services that shrink them.
- **Insufficient reliable data**. Rescan the failing sheet, include the
  margins and try additional angles. Dense 600 dpi output is sensitive to
  printer quality. Physical scanner compatibility needs local testing.
- **Different archive**. Compare printed identifiers. Retry with a sheet
  from the same set. Never mix revisions of the same file.
- **Camera unavailable**. Check HTTPS, browser permission and camera selection.
- Recovery is in memory. Large sets may exceed device memory. Each page
  has error correction but there is no recovery for an entirely lost page.
