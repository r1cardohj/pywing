import { defineConfig } from "vitepress";

const REPO = "https://github.com/r1cardohj/pywing";
// Set VITEPRESS_BASE=/pywing/ when deploying to a GitHub Pages project site.
const base = process.env.VITEPRESS_BASE || "/";

export default defineConfig({
  base,
  title: "pywing",
  description:
    "Lightweight cross-platform desktop app framework in Python (Beta).",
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
          { text: "Beta status", link: "/beta" },
          { text: "CLI", link: "/cli" },
          { text: "API", link: "/ipc" },
          { text: "Plugins", link: "/plugins" },
          { text: "GitHub", link: REPO },
        ],
        sidebar: [
          {
            text: "Guide",
            items: [
              { text: "Beta status & stability", link: "/beta" },
              { text: "Benchmarks", link: "/benchmarks" },
              { text: "Packaging & troubleshooting", link: "/packaging" },
              { text: "Linux Preview matrix", link: "/linux-preview" },
              { text: "0.1 API stability", link: "/api-stability" },
              { text: "CLI", link: "/cli" },
              { text: "Windows release checklist", link: "/windows-release" },
              { text: "Writing plugins", link: "/plugins" },
              { text: "Frontend mocks", link: "/frontend-mocks" },
            ],
          },
          {
            text: "API reference",
            items: [
              { text: "Window API", link: "/window" },
              { text: "Commands, events, errors", link: "/ipc" },
              { text: "Security", link: "/security" },
              { text: "Plugin API", link: "/plugin-api" },
            ],
          },
        ],
        outline: { label: "On this page" },
        docFooter: { prev: "Previous page", next: "Next page" },
        langMenuLabel: "Change language",
        returnToTopLabel: "Return to top",
        sidebarMenuLabel: "Menu",
        darkModeSwitchLabel: "Appearance",
        footer: {
          message:
            "Beta software — APIs may change at any time without notice.",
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
          { text: "Beta 状态", link: "/zh/beta" },
          { text: "CLI", link: "/zh/cli" },
          { text: "API", link: "/zh/ipc" },
          { text: "插件", link: "/zh/plugins" },
          { text: "GitHub", link: REPO },
        ],
        sidebar: [
          {
            text: "指南",
            items: [
              { text: "Beta 状态与稳定性", link: "/zh/beta" },
              { text: "基准测试", link: "/zh/benchmarks" },
              { text: "打包与故障排查", link: "/zh/packaging" },
              { text: "Linux Preview 矩阵", link: "/zh/linux-preview" },
              { text: "0.1 API 稳定性", link: "/zh/api-stability" },
              { text: "CLI", link: "/zh/cli" },
              { text: "Windows 发布清单", link: "/zh/windows-release" },
              { text: "编写插件", link: "/zh/plugins" },
              { text: "前端 Mock", link: "/zh/frontend-mocks" },
            ],
          },
          {
            text: "API 参考",
            items: [
              { text: "窗口 API", link: "/zh/window" },
              { text: "命令、事件与错误", link: "/zh/ipc" },
              { text: "安全", link: "/zh/security" },
              { text: "插件 API", link: "/zh/plugin-api" },
            ],
          },
        ],
        outline: { label: "本页目录" },
        docFooter: { prev: "上一页", next: "下一页" },
        langMenuLabel: "切换语言",
        returnToTopLabel: "回到顶部",
        sidebarMenuLabel: "菜单",
        darkModeSwitchLabel: "外观",
        footer: {
          message: "Beta 版本 — API 随时可能发生不兼容变更。",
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
