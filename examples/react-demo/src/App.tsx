import { useEffect, useState } from "react";
import { getCurrentWindow } from "@pywing/api";
import { greet, onGreeted, type GreetedPayload } from "./plugins/greeter";

interface WindowSummary {
  label: string;
  width: number;
  height: number;
}

export default function App() {
  const [name, setName] = useState("world");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [events, setEvents] = useState<GreetedPayload[]>([]);
  const [windowInfo, setWindowInfo] = useState<WindowSummary | null>(null);

  useEffect(() => {
    // pywing.listen returns an unlisten function: return it as effect cleanup.
    const unlisten = onGreeted((payload) => {
      setEvents((previous) => [payload, ...previous].slice(0, 5));
    });
    let cancelled = false;
    getCurrentWindow()
      .getInfo()
      .then((info) => {        if (!cancelled) {
          setWindowInfo({
            label: info.label,
            width: info.bounds.width,
            height: info.bounds.height,
          });
        }
      })
      .catch((err) => {
        if (!cancelled) setError(String(err instanceof Error ? err.message : err));
      });
    return () => {
      cancelled = true;
      unlisten();
    };
  }, []);

  async function sayHello() {
    setError("");
    try {
      setMessage(await greet(name.trim() || "world"));
    } catch (err) {
      setError(String(err instanceof Error ? err.message : err));
    }
  }

  return (
    <main className="shell">
      <header className="hero">
        <div>
          <p className="eyebrow">pywing · React · TypeScript</p>
          <h1>React plugin demo</h1>
          <p className="lede">
            Calls a local pywing plugin through a typed TS wrapper and cleans up
            the backend event listener in a <code>useEffect</code> cleanup.
          </p>
        </div>
        <div className={`badge${error ? " error" : ""}`}>
          <span className="dot" />
          <span>{error || "ready"}</span>
        </div>
      </header>

      <section className="panel">
        <label className="field">
          <span>Name</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void sayHello();
            }}
            autoComplete="off"
          />
        </label>
        <div className="row">
          <button className="btn btn-primary" type="button" onClick={() => void sayHello()}>
            Say hello
          </button>
        </div>
        <p className="result">{message || "Waiting for a greeting…"}</p>
      </section>

      <section className="grid">
        <article className="panel">
          <h2>greeted events</h2>
          <ul className="events">
            {events.map((event, index) => (
              <li key={index}>
                <strong>{event.name}</strong> — {event.message}
              </li>
            ))}
          </ul>
          {events.length === 0 && <p className="hint">No events yet.</p>}
        </article>

        <article className="panel">
          <h2>Window info</h2>
          <pre className="code">
            {windowInfo ? JSON.stringify(windowInfo, null, 2) : "loading…"}
          </pre>
        </article>
      </section>
    </main>
  );
}
