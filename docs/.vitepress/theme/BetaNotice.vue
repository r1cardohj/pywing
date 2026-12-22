<script setup lang="ts">
import { computed } from "vue";
import { useData } from "vitepress";

const { lang, frontmatter } = useData();
const isZh = computed(() => lang.value.toLowerCase().startsWith("zh"));
const link = computed(() => (isZh.value ? "/zh/beta" : "/beta"));
const text = computed(() =>
  isZh.value
    ? "pywing 0.1.0rc1 是候选发布版本，请锁定相互匹配的精确包版本。"
    : "pywing 0.1.0rc1 is a release candidate — pin exact, matching package versions."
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
