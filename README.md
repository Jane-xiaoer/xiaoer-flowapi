# flowapi：让 AI agent 用你的 Google Flow 会员额度出图、出视频

`flowapi` 是一个命令行工具，外加一份给 agent 用的技能说明（`skills/google-flow/SKILL.md`）。
它借用你在 **ego lite** 浏览器里已经登录的 Google Flow，直接调用 Flow 网页自己用的生成接口。
扣的是 Google AI Pro / Ultra 会员里的 Flow 点数，不是 Gemini API 的按量账单。
agent 不用点网页，也不用你动手。

> 非官方工具。它调用的是 Flow 网页的内部接口，Google 随时可能改版或限制。请只用自己的账号，遵守 Google 的服务条款，风险自负。

## 能做什么

| 功能 | 命令 | Flow 内部接口 |
|---|---|---|
| 文生图（Nano Banana 3 等） | `flowapi image "提示词"` | `ogiZ0b` |
| 图生图 / 参考图出图 | `flowapi image "提示词" --ref 图.jpg` | `ogiZ0b` + 上传 `maseQ` |
| 图片放大 2K / 4K | `flowapi upscale-image <media_id> --to 4k` | `SPrCad` |
| 文生视频（Veo 3.1 Lite / Omni 1.2 Flash） | `flowapi video "提示词"` | `YhhmEf` |
| 首帧生视频 | `flowapi video "运镜" --start 首帧.jpg` | `eb1hJf` |
| 首尾帧视频 | `flowapi video "过渡" --start A.jpg --end B.jpg` | `nprQif` |
| 参考图生视频（最多 3 张） | `flowapi video "提示词" --ref a.jpg --ref b.jpg` | `MZZa6b` |
| 延长视频（Omni，加 3–10 秒） | `flowapi extend <media_id> "接着拍什么"` | `fZytfe` |
| 视频放大 1080p / 720p / 4K | `flowapi upscale-video <media_id> --to 1080p` | `p0UkFb` |
| 余额、实时价格表 | `flowapi credits` / `flowapi models` | `nzlxg` / `HTrJv` |
| 提交后断线，取回成品 | `flowapi fetch <workflow>` | `jwpduf` / `as29s` |

每条命令输出一行 JSON：成功给 `file`（本地文件）和 `media_id`（之后延长、放大、做首尾帧都用它），失败给 `error`、退出码 1。

## 原理

```
agent ──> flowapi (Python) ──> ego-browser nodejs ──> ego 里的后台标签（停在 Flow 项目页）
                                                        │ 1. 读页面会话令牌 WIZ_global_data.SNlM0e
                                                        │ 2. grecaptcha.enterprise.execute() 生成每次请求要的 reCAPTCHA 令牌
                                                        │ 3. 用页面自己的 fetch() POST /batchexecute
                                                        ▼
                                                   Google Flow
```

- 请求体和回复解析，凡是 gflow-cli 有的都直接调用它的函数（固定 0.117.0 版），所以格式和 Flow 网页一致。
- gflow-cli 没有直连格式的三种：首尾帧 `nprQif`、参考图视频 `MZZa6b`、延长 `fZytfe`。这三种是让 Flow 网页自己组好请求，再用 CDP `Fetch.enable` 在发出前拦下来抓到的（拦截时不发出，不扣点）。抓包模板在 `capture/`。
- 浏览器里只做上面三件事：不点按钮、不输入、不导出 Cookie。登录始终留在 ego。
- 多个 agent 同时调用时按文件锁 `~/.cache/flowapi/ego.lock` 排队，共用一个标签。

## 安装

前提：macOS（只在 macOS 上实测过），装了 [uv](https://docs.astral.sh/uv/) 和 [ego lite](https://lite.ego.app)（命令 `ego-browser`），Google 账号开通了 Flow（AI Pro / Ultra）。

```sh
git clone https://github.com/Jane-xiaoer/xiaoer-flowapi
cd xiaoer-flowapi
./install.sh                         # 装 gflow-cli==0.117.0，把 flowapi 链到 ~/.local/bin
```

1. 在 ego lite 里打开 https://flow.google.com 并登录。
2. 建一个专用项目并设为默认：`flowapi new-project "agent"`（需要先有任意一个项目 id：在 Flow 网页建一个项目，把网址里 `/project/<id>` 的 id 填进 `~/.config/flowapi/config.json` 的 `project`）。
3. `flowapi credits` 能返回余额就通了。第一次运行会在 ego 里建一个名为 `Flow API bridge` 的任务空间标签，别关它。

配置文件 `~/.config/flowapi/config.json`（也可以用环境变量 `FLOWAPI_CONFIG` 指定）：

| 键 | 含义 | 默认 |
|---|---|---|
| `project` | Flow 项目 id | 无，必填 |
| `out` | 成品保存目录 | `~/Pictures/flowapi` |
| `tab_name` | ego 里桥接标签的任务空间名 | `Flow API bridge` |
| `ego_bin` | ego lite 命令 | `ego-browser` |

gflow-cli 不在默认位置时，用 `FLOWAPI_PYTHON=/path/to/python` 指定装了它的 Python。

## 用法

```sh
flowapi --agent claude image "雨夜的霓虹街道" --model nano3 --aspect 9:16 -n 2
flowapi --agent claude image "改成夜景" --ref ./photo.jpg --aspect 16:9
flowapi --agent claude video "镜头缓慢推进" --model veo-lite --start ./first.jpg --aspect 16:9
flowapi --agent claude video "白天变黑夜" --model veo-lite --start day.jpg --end night.jpg
flowapi --agent claude video "纸鹤在展厅飞" --model omni --duration 6 --ref crane.jpg --ref hall.jpg
flowapi --agent claude extend <media_id> "纸鹤飞起来" --duration 4
flowapi --agent claude upscale-video <media_id> --to 1080p
flowapi --agent claude upscale-image <media_id> --to 4k
flowapi video "x" --model omni --duration 15 --quote     # 只报价，不发送
```

`--start`、`--end`、`--ref` 可以填本地图片（JPEG/PNG/WebP），也可以填之前结果里的 `media_id`。
`--agent` 写调用者名字，记进帐本 `~/.cache/flowapi/ledger.jsonl`。

## 护栏

- **花钱上限**：视频、延长、视频放大先按 Flow 实时目录报价，超过 `--max-credits`（默认 30）直接拒绝、不发送。`--quote` 只报价。
- **不重复扣点**：写请求不自动重试。视频提交成功后若轮询或下载出错，报错里会给出 `flowapi fetch <workflow>`，用它取回，别重新生成。视频放大重跑同一命令会先查结果是否已存在。
- **风控**：被拒 `PUBLIC_ERROR_UNUSUAL_ACTIVITY` 时不扣点，停 30–60 分钟再试，不要连发。
- **登录**：只在 ego 里。失效就在 ego 重新登录 Flow。工具不读、不导出 Cookie。

## 价格参考（Ultra，2026-12 Flow 模型目录）

| 模型 | 规格 | 每条点数 |
|---|---|---|
| Veo 3.1 Lite `veo-lite` | 文生 / 首帧 / 首尾帧 4、6、8 秒 720p；参考图 8 秒 | 5 |
| Omni 1.2 Flash `omni` | 720p，3–15 秒（首尾帧 3–10 秒） | 约 3 点 × 秒 |
| Omni 1.2 Flash `omni` | 360p | 约 1 点 × 秒 |
| 延长 `extend` | Omni，加 3–10 秒 | 同 Omni |
| 视频放大 | 1080p、360p→720p | 0 |
| 视频放大 | 4K | 50 |
| 出图 / 图生图 / 图片放大 | Nano Banana 系列 | 0（不扣视频点数，有每日张数上限） |

以 `flowapi models` 的实时结果为准，价格按账号档位取对应列。

## 实测（2026-12-11，Ultra 账号）

nano3 竖图 1530×2720 约 30 秒；Veo 3.1 Lite 文生 / 首帧 / 首尾帧 / 参考图 8 秒各 5 点；Omni 720p 4 秒 12 点、360p 4 秒 4 点；延长 4 秒 + 3 秒得 7 秒整条，9 点；视频放大 1080p 得 1920×1080；图片放大 2K 2688×1536、4K 5440×3060。30 点上限拦住了 60 点的 15 秒规格。4K 视频放大只报过价，没实跑。

## Flow 改版后怎么修

1. 先跑 `python tests/test_offline.py`（用装了 gflow-cli 的 Python）确认本地没坏。
2. `flowapi models` 和一张 `flowapi image` 验证会话、令牌和 gflow-cli 的格式还对。gflow-cli 升级后也这样验证。
3. 首尾帧 / 参考图 / 延长报格式错时，按 `capture/README.md` 重新抓 Flow 网页发出的请求，对照改 `flowapi.py` 里 `video()` / `extend()` 的数组结构。

## 用到和参考的项目（致谢）

| 项目 | 作者 / 许可 | 在这里的作用 |
|---|---|---|
| [gflow-cli](https://github.com/ffroliva/gflow-cli)（PyPI `gflow-cli` 0.117.0） | Flavio Oliva（ffroliva），MIT | **运行依赖**。请求体构造（文生图、文生 / 首帧视频、上传、放大）、回复解析、模型名映射都直接调它的函数。原版用它自己管理的浏览器登录，并在设置了代理时改走网页自动化；flowapi 只借它的格式，把发送换成 ego 里的页面 fetch。 |
| [flow-mcp](https://github.com/Hexagon0000/flow-mcp) | Ahmed Efe Petek，MIT | **参考**。它通过 CDP 连接已打开 Flow 的浏览器、在网页里操作生成；我们评估过它的思路和提示词指南，最终没有引入它的代码。 |
| [ego lite](https://github.com/citrolabs/ego-lite)（`ego-browser`） | citrolabs | **运行依赖**。持有 Flow 登录，提供后台任务空间标签、`page.evaluate`、CDP（抓包用）。 |

本仓库自己的代码（`flowapi/`、`capture/`、`tests/`）用 MIT 许可发布。

## 目录

```
bin/flowapi              启动器（找装了 gflow-cli 的 Python）
flowapi/flowapi.py       命令行主体
flowapi/ego_rpc.mjs      在 ego 标签里取令牌、发请求的脚本
capture/                 抓 Flow 网页请求格式的模板（不扣点）
skills/google-flow/      给 Claude Code / Codex 等 agent 的技能说明
tests/test_offline.py    离线测试（不联网、不调 ego）
```

把 `skills/google-flow/` 复制到 agent 的技能目录（例如 `~/.claude/skills/`、`~/.agents/skills/`），agent 听到“用 Flow 出图 / 出视频”就会按它调用 flowapi。
