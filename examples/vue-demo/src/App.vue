<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { getCurrentWindow } from "@pywing/api";
import { greet, onGreeted, type GreetedPayload } from "./plugins/greeter";

const name = ref("world");
const message = ref("");
const error = ref("");
const events = ref<GreetedPayload[]>([]);
const windowInfo = ref<{ label: string; width: number; height: number } | null>(null);
let unlisten: (() => void) | undefined;

onMounted(async () => {
  // pywing.listen returns an unlisten function: clean it up in onUnmounted.
  unlisten = onGreeted((payload) => {
    events.value = [payload, ...events.value].slice(0, 5);
  });
  try {
    const info = await getCurrentWindow().getInfo();
    windowInfo.value = {
      label: info.label,
      width: info.bounds.width,
      height: info.bounds.height,
    };
  } catch (err) {
    error.value = String(err instanceof Error ? err.message : err);
  }
});

onUnmounted(() => {
  unlisten?.();
});

async function sayHello() {
  error.value = "";
  try {
    message.value = await greet(name.value.trim() || "world");
  } catch (err) {
    error.value = String(err instanceof Error ? err.message : err);
  }
}
</script>

<template>
  <main class="shell">
    <header class="hero">
      <div>
        <p class="eyebrow">pywing · Vue 3 · TypeScript</p>
        <h1>Vue plugin demo</h1>
        <p class="lede">
          Calls a local pywing plugin through a typed TS wrapper and listens to
          backend events with automatic cleanup.
        </p>
      </div>
      <div class="badge" :class="{ error }">
        <span class="dot"></span>
        <span>{{ error || "ready" }}</span>
      </div>
    </header>

    <section class="panel">
      <label class="field">
        <span>Name</span>
        <input v-model="name" type="text" autocomplete="off" @keyup.enter="sayHello" />
      </label>
      <div class="row">
        <button class="btn btn-primary" type="button" @click="sayHello">Say hello</button>
      </div>
      <p class="result">{{ message || "Waiting for a greeting…" }}</p>
    </section>

    <section class="grid">
      <article class="panel">
        <h2>greeted events</h2>
        <ul class="events">
          <li v-for="(event, index) in events" :key="index">
            <strong>{{ event.name }}</strong> — {{ event.message }}
          </li>
        </ul>
        <p v-if="events.length === 0" class="hint">No events yet.</p>
      </article>

      <article class="panel">
        <h2>Window info</h2>
        <pre class="code">{{ windowInfo ? JSON.stringify(windowInfo, null, 2) : "loading…" }}</pre>
      </article>
    </section>
  </main>
</template>
