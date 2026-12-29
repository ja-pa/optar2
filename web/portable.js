// Executed inside the portable build's async bootstrap, before the reader.
const hasCamera = typeof navigator.mediaDevices?.getUserMedia === "function";
document.querySelector("#deviceCheck").textContent = [
  "Source " + location.protocol,
  "Secure context " + (isSecureContext ? "yes" : "no"),
  "Camera API " + (hasCamera ? "available" : "unavailable"),
  "SHA-256 " + (self.crypto?.subtle ? "Web Crypto" : "local JS"),
  navigator.userAgent
].join(" / ");

const embedded = document.getElementById("assets");
const resources = JSON.parse(embedded.textContent);
embedded.remove();

async function asset(path) {
  const encoded = resources[path.split("?")[0]];
  if (!encoded) throw Error("Missing embedded asset " + path);
  const bytes = Uint8Array.fromBase64
    ? Uint8Array.fromBase64(encoded)
    : Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  return new Response(stream).arrayBuffer();
}

const workerURL = URL.createObjectURL(new Blob([await asset("worker")], {type: "text/javascript"}));
delete resources.worker;
