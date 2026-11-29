import init from "./scrupulous-studio-web-pdf-worker.js";

try {
  await init(new URL("./scrupulous-studio-web-pdf-worker_bg.wasm", import.meta.url));
} catch (error) {
  postMessage({ kind: "error", message: `Could not start the PDF import worker: ${error}` });
}
