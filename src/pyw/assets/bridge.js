(() => {
  if (window.pyw) {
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
        console.error(`pyw listener for "${message.event}" failed`, err);
      }
    }
  }

  const webview2 = window.chrome && window.chrome.webview;
  const wkMessageHandler =
    window.webkit &&
    window.webkit.messageHandlers &&
    window.webkit.messageHandlers.pyw;
  const postNative = webview2
    ? (message) => webview2.postMessage(message)
    : wkMessageHandler
      ? (message) => wkMessageHandler.postMessage(message)
      : null;

  function receive(data) {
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
  }

  // Native hosts can deliver replies/events without depending on a browser event.
  window.__pywReceive = receive;
  if (webview2) {
    webview2.addEventListener("message", (event) => receive(event.data));
  }

  // const unlisten = pyw.listen("progress", ({ payload }) => { ... });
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
      if (!postNative) {
        reject(new Error("pyw native bridge is not available"));
        return;
      }
      const id =
        (crypto.randomUUID && crypto.randomUUID()) ||
        `id-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      pending.set(id, { resolve, reject });
      postNative(JSON.stringify({ id, cmd, args: args || {} }));
    });
  }

  // await pyw.greet({ name: "world" })
  // await pyw.invoke("greet", { name: "world" })
  window.pyw = new Proxy(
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

  window.dispatchEvent(new Event("pyw-ready"));
})();
