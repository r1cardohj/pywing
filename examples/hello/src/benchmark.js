import { whenBridgeReady } from "@pywing/api";

export async function runBenchmark() {
  await whenBridgeReady();
  const domMs = performance.now();
  try {
    const config = await window.pywing.invoke("_bench_ready", { dom_ms: domMs });
    const roundTrip = async () => {
      const result = await window.pywing.invoke("add", { a: 2, b: 3 });
      if (result !== 5) throw new Error("IPC add command returned an invalid result");
    };

    for (let index = 0; index < config.ipc_warmup; index += 1) {
      await roundTrip();
    }

    const samples = [];
    for (let index = 0; index < config.ipc_rounds; index += 1) {
      const started = performance.now();
      await roundTrip();
      samples.push(performance.now() - started);
    }
    await window.pywing.invoke("_bench_complete", { ipc_ms: samples });
  } catch (error) {
    const message = String(error && error.message ? error.message : error);
    await window.pywing.invoke("_bench_complete", {
      ipc_ms: [],
      error: message,
    }).catch(() => {});
  }
}
