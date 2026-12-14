(() => {
  if (window.pauri) {
    return;
  }

  const pending = new Map();
  // event name -> Set of subscriber callbacks
  const listeners = new Map();

  function settle(message) {
    const entry = pending.get(message.id);
    if (!entry) {
      return;
    }
    pending.delete(message.id);
    if (message.ok) {
      entry.resolve(message.result);
    } else {
      entry.reject(new Error(message.error || "command failed"));
    }
  }

  function publish(message) {
    const handlers = listeners.get(message.event);
    if (!handlers) {
      return;
    }
    const event = { event: message.event, payload: message.payload };
    for (const handler of Array.from(handlers)) {
      try {
        handler(event);
      } catch (err) {
        // One bad subscriber must not silence the others.
        console.error(`pauri listener for "${message.event}" failed`, err);
      }
    }
  }

  if (window.chrome && window.chrome.webview) {
    window.chrome.webview.addEventListener("message", (event) => {
      let data = event.data;
      if (typeof data === "string") {
        try {
          data = JSON.parse(data);
        } catch (_) {
          return;
        }
      }
      if (!data) {
        return;
      }
      if (data.id !== undefined) {
        settle(data);
      } else if (typeof data.event === "string") {
        publish(data);
      }
    });
  }

  // const unlisten = pauri.listen("progress", ({ payload }) => { ... });
  // Returns an idempotent unsubscribe function (awaiting it also works).
  function listen(event, handler) {
    if (typeof event !== "string" || !event) {
      throw new TypeError("event name must be a non-empty string");
    }
    if (typeof handler !== "function") {
      throw new TypeError("listener must be a function");
    }
    let handlers = listeners.get(event);
    if (!handlers) {
      handlers = new Set();
      listeners.set(event, handlers);
    }
    handlers.add(handler);
    let active = true;
    return () => {
      if (!active) {
        return;
      }
      active = false;
      handlers.delete(handler);
      if (handlers.size === 0) {
        listeners.delete(event);
      }
    };
  }

  function invoke(cmd, args = {}) {
    return new Promise((resolve, reject) => {
      if (!(window.chrome && window.chrome.webview)) {
        reject(new Error("WebView2 bridge is not available"));
        return;
      }
      const id =
        (crypto.randomUUID && crypto.randomUUID()) ||
        `id-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      pending.set(id, { resolve, reject });
      window.chrome.webview.postMessage(
        JSON.stringify({ id, cmd, args: args || {} })
      );
    });
  }

  // await pauri.greet({ name: "world" })
  // await pauri.invoke("greet", { name: "world" })
  window.pauri = new Proxy(
    { invoke, listen },
    {
      get(target, prop, receiver) {
        if (prop in target) {
          return Reflect.get(target, prop, receiver);
        }
        if (typeof prop === "symbol") {
          return undefined;
        }
        return (args) => invoke(String(prop), args ?? {});
      },
    }
  );

  window.dispatchEvent(new Event("pauri-ready"));
})();
