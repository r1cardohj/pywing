<script setup lang="ts">
import { computed } from "vue";
import { useData } from "vitepress";

const { lang, frontmatter } = useData();
const isZh = computed(() => lang.value.toLowerCase().startsWith("zh"));
const link = computed(() => (isZh.value ? "/zh/beta" : "/beta"));
const text = computed(() =>
  isZh.value
    ? "pywing 目前处于 Beta 阶段，API 随时可能发生不兼容变更。"
    : "pywing is in Beta — APIs may change at any time without notice."
);
const linkLabel = computed(() =>
  isZh.value ? "了解详情" : "Learn more"
);
</script>

<template>
  <div v-if="frontmatter.betaNotice !== false" class="beta-notice" role="note">
    <span class="beta-notice__dot" aria-hidden="true"></span>
    <span class="beta-notice__text">{{ text }}</span>
    <a class="beta-notice__link" :href="link">{{ linkLabel }} →</a>
  </div>
</template>
