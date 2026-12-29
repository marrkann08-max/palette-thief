// A worker that first sends an answer under another request's id (as a stopped worker's late answer would look),
// then the real one.
import { parentPort } from "node:worker_threads";
parentPort.on("message", ({ id, args }) => {
  parentPort.postMessage({ id: id + 1000, result: "stale" });
  parentPort.postMessage({ id: id - 1, result: "stale" });
  setTimeout(() => parentPort.postMessage({ id, result: args[0] }), 20);
});
