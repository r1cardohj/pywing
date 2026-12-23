import { defineConfig } from "vitepress";

const REPO = "https://github.com/r1cardohj/pywing";
// Set VITEPRESS_BASE=/pywing/ when deploying to a GitHub Pages project site.
const base = process.env.VITEPRESS_BASE || "/";

export default defineConfig({
  base,
  title: "pywing",
  description: "Lightweight desktop apps with a Python backend and web frontend.",
  cleanUrls: true,
  lastUpdated: true,
  head: [
    ["meta", { name: "robots", content: "noindex, nofollow" }],
    [
      "link",
      { rel: "icon", type: "image/svg+xml", href: `${base}logo.svg` },
    ],
  ],
  locales: {
    root: {
      label: "English",
      lang: "en",
      themeConfig: {
        nav: [
          { text: "Quickstart", link: "/" },
          { text: "API", link: "/api" },
          { text: "GitHub", link: REPO },
        ],
        sidebar: [
          { text: "Quickstart", link: "/" },
          { text: "API", link: "/api" },
        ],
        outline: { label: "On this page" },
        docFooter: { prev: "Previous page", next: "Next page" },
        langMenuLabel: "Change language",
        returnToTopLabel: "Return to top",
        sidebarMenuLabel: "Menu",
        darkModeSwitchLabel: "Appearance",
        footer: {
          copyright: "Released under the MIT License",
        },
      },
    },
    zh: {
      label: "简体中文",
      lang: "zh-CN",
      link: "/zh/",
      themeConfig: {
        nav: [
          { text: "快速开始", link: "/zh/" },
          { text: "API", link: "/zh/api" },
          { text: "GitHub", link: REPO },
        ],
        sidebar: [
          { text: "快速开始", link: "/zh/" },
          { text: "API", link: "/zh/api" },
        ],
        outline: { label: "本页目录" },
        docFooter: { prev: "上一页", next: "下一页" },
        langMenuLabel: "切换语言",
        returnToTopLabel: "回到顶部",
        sidebarMenuLabel: "菜单",
        darkModeSwitchLabel: "外观",
        footer: {
          copyright: "基于 MIT 许可证发布",
        },
      },
    },
  },
  themeConfig: {
    logo: "/logo.svg",
    search: {
      provider: "local",
    },
    socialLinks: [{ icon: "github", link: REPO }],
  },
});
