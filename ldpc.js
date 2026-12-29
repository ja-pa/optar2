// Private worker: only a transferable snapshot of fused soft bits and format
// tables. No device, network or camera access is needed for decoding.
let api, mem;
onmessage = ({
  data
}) => {
  try {
    if (data.module) {
      api = new WebAssembly.Instance(data.module).exports;
      mem = new Uint8Array(api.memory.buffer);
      mem.set(new Uint8Array(data.format), api.tables());
      postMessage({
        ready: true
      });
      return;
    }
    const start = performance.now();
    const words = [];
    for (const {
        offset,
        snapshot
      }
      of data.groups) {
      mem.set(snapshot, api.input());
      const done = api.batch(offset, data.mask);
      for (let i = offset; i < offset + 4; i++)
        if (done & (1 << i)) {
          const pos = api.packet() + i * 25110;
          words.push({
            i,
            iterations: mem[api.counts() + i],
            packet: mem.slice(pos, pos + 25110)
          });
        }
    }
    postMessage({
      words,
      ms: performance.now() - start
    });
  } catch (e) {
    postMessage({
      error: String(e)
    });
  }
};
