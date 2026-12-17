import DefaultTheme from "vitepress/theme";
import type { Theme } from "vitepress";
import { h } from "vue";
import BetaBadge from "./BetaBadge.vue";
import BetaNotice from "./BetaNotice.vue";
import "./custom.css";

export default {
  extends: DefaultTheme,
  Layout() {
    return h(DefaultTheme.Layout, null, {
      "nav-bar-title-after": () => h(BetaBadge),
      "doc-before": () => h(BetaNotice),
    });
  },
} satisfies Theme;
