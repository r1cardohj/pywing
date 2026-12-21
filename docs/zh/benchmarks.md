# 可复现基准测试

[English](/benchmarks) | 中文

本页发布 0.1 的 Windows 性能基线，测量对象是持续维护的
[`examples/hello`](https://github.com/r1cardohj/pywing/tree/master/examples/hello)
应用。所有数字均来自链接的原始报告，不用不同场景的数据推导竞品或性能结论。

## Windows 基线 — 2026-12-21

测量保留 hello 的 Vite 前端、splash、原生菜单、托盘和 IPC 命令。只有设置
`PYWING_BENCH_OUT` 才会启用 benchmark 专用后端命令，只有 URL 带有
`?benchmark=1` 才会加载前端测量入口；普通 hello 启动不会启用这些代码。

原始报告记录准确的 Git 版本以及 tracked 文件是否有未提交修改。对比结果前，
必须先检查这些源码元数据。

[下载已完成并校验的原始 JSON 报告](/benchmarks/windows-2026-12-21.json)。

### 环境

| 项目 | 值 |
| --- | --- |
| OS | Windows 11，build 26100，AMD64 |
| CPU | Intel64 Family 6 Model 94 Stepping 3；4 个物理核心 / 8 个逻辑核心 |
| 内存 | 总计 28,552.8 MiB |
| 构建 Python | 3.14.0 |
| 打包 Python | 3.14.11 |
| WebView2 | 159.0.4402.72 |
| Python 包 | pywing 0.0.6 |
| 源码 | `20c4ac5` 加 #33 的 tracked 工作区修改 |
| 样本 | 每种配置 3 次配对构建、5 次启动和 500 次正式 IPC 调用 |

### 产物与构建结果

| `prune_stdlib` + `prune_pywin32` | 目录产物 | 文件数 | fastbuild-only 中位耗时 |
| --- | ---: | ---: | ---: |
| 关闭 | 50.308 MiB（52,751,375 字节） | 1,334 | 15.57 秒 |
| 开启 | 31.036 MiB（32,543,751 字节） | 579 | 16.87 秒 |
| 减少 | **19.272 MiB（38.307%）** | **减少 755 个** | — |

配对构建耗时的范围分别为：关闭裁剪 14.73–16.83 秒，开启裁剪
16.12–17.22 秒。三次暖缓存样本只作为基线，不能用来证明裁剪会加快或
减慢构建。单独一次完整 `pyw build`（包括全新 npm 安装和 Vite）耗时
**19.97 秒**。

### 开启裁剪时的运行结果

| 指标 | 实测结果 | 样本口径 |
| --- | ---: | --- |
| 冷应用启动 | **1,365 ms** | 第一次启动；652 ms 首次可见 |
| 温启动中位数 | **1,261 ms** | 后续 4 次启动 |
| 空闲进程树 RSS 中位数 | **394.1 MiB** | 5 次运行，每次 3 个样本 |
| 空闲进程树 private 内存中位数 | **162.8 MiB** | 5 次运行，每次 3 个样本 |
| IPC 往返中位数 | **0.90 ms** | 500 次调用 |
| IPC 往返 p95 | **1.70 ms** | 500 次调用 |

IPC 平均值为 1.019 ms，最大值为 2.9 ms。启动与内存只发布默认裁剪配置的
结果；未裁剪运行的数据保留在原始报告中，但不据此宣称哪一方在公平的
冷缓存对比中更快。

## 测量方法

### 构建时间与产物体积

- 首次 `pyw build` 是使用全新 `node_modules` 的完整构建，包含 npm 安装、
  Vite 和 fastbuild，其墙钟耗时单独记录。
- 这次构建同时预热 fastbuild runtime 缓存，并为后续配对构建提供同一份
  `dist-frontend`。
- 每种裁剪配置都在 hello 的全新临时副本中执行
  `pyw build --skip-frontend`。测量脚本从外部记录子进程耗时并直接遍历
  产物目录，不解析面向人类的 CLI 输出。
- 产物体积是未压缩目录包内所有文件的总和，包括 launcher、Python runtime、
  前端和原生库。本基线不包含 ZIP 或安装包体积。
- **关闭裁剪**表示 `prune_stdlib = false` 且 `prune_pywin32 = false`；
  **开启裁剪**则将二者设为 `true`。两种配置都会保留始终启用的 runtime
  清理以及框架、其他平台文件排除，因此这里并不是与完全未处理的 CPython
  runtime 对比。

### 启动

- **冷应用启动**是最终新构建产物的第一次启动，从创建进程前开始计时，直到
  前端的 bridge-ready 命令到达 Python。
- 测量**不会**清除 OS 文件缓存或共享 WebView profile，因此这不是冷启动机器
  或 WebView 首次初始化测量。首次运行启动的是新副本，后续运行则是同一产物
  的新进程。
- **首次可见**来自原生宿主 trace；**温启动**取后续四次启动的中位数。
  数值越低越好，但单次冷启动值不代表稳定分布。

### 空闲内存

启动和 IPC 测量结束后，应用静置 1.5 秒。脚本按一秒间隔采集三次进程树
样本，并取该次运行的中位数；页面再汇总五次运行。

RSS 表示常驻物理内存，private 表示 Windows private bytes，单位均为 MiB，
包括测量脚本可见的 WebView 子进程。WebView2 使用共享 profile，因此测量前
应关闭其他 pywing 应用，也不能把结果理解为整个系统的浏览器总内存。

### IPC 往返延迟

前端在顺序执行 `await pywing.invoke("add", { a: 2, b: 3 })` 时使用
`performance.now()` 计时，并验证每次结果都是 `5`。每次应用运行先执行五次
预热调用（不计入结果），再执行 100 次正式调用。因此样本覆盖前端序列化、
原生传输、Python 命令执行和原生回复。

原始报告保留每个样本。median 为中位数，p95 使用排序样本的最近秩算法。

## 复现测量

前置条件：Windows 桌面会话、Python 3.12+、uv、Node.js/npm 和 Microsoft
Edge WebView2。关闭其他 pywing 应用，测量期间不要运行构建、测试或其他
高负载任务。

在仓库根目录选择要测量的源码版本，并安装锁定的开发依赖：

```bash
uv sync --group dev
```

使用**新的**输出路径运行正式场景：

```bash
uv run python scripts/bench/measure.py --build-runs 3 --runs 5 --ipc-rounds 100 --output docs/public/benchmarks/windows-YYYY-MM-DD.json
```

只做链路检查、不用于发布统计的快速场景：

```bash
uv run python scripts/bench/measure.py --build-runs 1 --runs 1 --ipc-rounds 5 --output scripts/bench/results-smoke.json
```

临时 hello 项目创建在 `examples/hello` 同级目录，使相对的
`file:../../packages/api` 依赖保持有效，结束后自动删除。

输出开始时为 `status: "running"`，结束时为 `completed` 或 `failed`。
写入逻辑不会回退到旧数据。默认拒绝覆盖已有输出；使用 `--force` 时，
会在收集元数据或构建前就把目标替换为本次 running 报告。只有通过
`load_completed_report()` 校验的报告才能发布，本页与原始 JSON 必须一起更新。

基准测试是发布前的人工测量，不是阻塞 CI 的性能门槛，因为共享 CI 主机
噪声较大。后续对比应使用这里保存的环境、原始样本和测量流程作为基线。
