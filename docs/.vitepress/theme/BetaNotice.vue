<script setup lang="ts">
import { computed } from "vue";
import { useData } from "vitepress";

const { lang, frontmatter } = useData();
const isZh = computed(() => lang.value.toLowerCase().startsWith("zh"));
const link = computed(() => (isZh.value ? "/zh/beta" : "/beta"));
const text = computed(() =>
  isZh.value
    ? "pywing 0.1.0 正式版已发布：Stable API 兼容承诺生效，请留意平台支持层级。"
    : "pywing 0.1.0 is stable: the Stable API compatibility promise is in effect — check platform support tiers."
);
const linkLabel = computed(() => (isZh.value ? "支持层级" : "Support tiers"));
</script>

<template>
  <div v-if="frontmatter.betaNotice !== false" class="beta-notice" role="note">
    <span class="beta-notice__dot" aria-hidden="true"></span>
    <span class="beta-notice__text">{{ text }}</span>
    <a class="beta-notice__link" :href="link">{{ linkLabel }} →</a>
  </div>
</template>
