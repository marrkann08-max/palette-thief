// A worker that dies: on "exit" it ends its thread, on anything else it throws outside any handler.
import { parentPort } from "node:worker_threads";
parentPort.on("message", ({ id, fn }) => {
  parentPort.postMessage({ id, progress: { stage: "running" } });
  if (fn === "exit") process.exit(3);
  setTimeout(() => { throw new Error("boom"); });
});
