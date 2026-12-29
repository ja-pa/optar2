"use strict";
// Only verified sheets enter this in-memory archive. Nothing is sent to a server.
class Archive {
  constructor() {
    this.parts = new Map();
  }
  async add(data, legacy) {
    if (legacy) {
      if (this.parts.size) throw Error("Different archive");
      this.name = "ff3-recovered.bin";
      return data;
    }
    const view = new DataView(data.buffer, data.byteOffset, data.length);
    if (data.length < 46 || data[0] !== 1) throw Error("Unsupported metadata");
    const i = view.getUint16(1),
      n = view.getUint16(3),
      size = Number(view.getBigUint64(5));
    const hash = data.slice(13, 45),
      length = data[45],
      cap = 200264 - 46 - length;
    const name = new TextDecoder("utf-8", {
      fatal: true,
      ignoreBOM: true
    }).decode(data.slice(46, 46 + length));
    const part = data.slice(46 + length);
    if (data.length < 46 + length || !name || /[\x00-\x1f<>:"/\\|?*\x7f]|[ .]$|^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name))
      throw Error("Invalid filename");
    if (!i || i > n || n !== Math.max(1, Math.ceil(size / cap)) || part.length !== Math.min(cap, size - (i - 1) * cap))
      throw Error("Invalid sheet numbering or size");
    const key = JSON.stringify([name, size, n, ...hash]);
    if (this.key && key !== this.key) throw Error("Different archive. Return to the current set.");
    const old = this.parts.get(i);
    if (old && !old.every((x, j) => part[j] === x)) throw Error("Conflicting copies");
    this.key = key;
    this.name = name;
    this.count = n;
    this.parts.set(i, part);
    this.missing = [];
    for (let j = 1; j <= n; j++)
      if (!this.parts.has(j)) this.missing.push(j);
    if (this.missing.length) return null;
    const bytes = new Uint8Array(size);
    for (const [j, value] of this.parts) bytes.set(value, (j - 1) * cap);
    const actual = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    if (!actual.every((v, k) => v === hash[k])) throw Error("File SHA-256 mismatch");
    return bytes;
  }
}
