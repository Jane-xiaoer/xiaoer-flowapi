---
name: google-flow
description: 用 Google Flow 会员额度出图、出视频（Nano Banana 3 / Veo 3.1 Lite / Omni 1.2 Flash：文生图、图生图、文生视频、首帧视频、首尾帧、参考图视频、延长视频、视频 1080p/4K 放大、图片 2K/4K 放大），命令 flowapi，不点网页、不走付费 API。触发：用 Flow 出图、用 Flow 出视频、Veo 3.1、Nano Banana 3、Omni、图生视频、首尾帧、参考图视频、延长视频、视频放大、图片放大、Flow 点数、flowapi。
---

# Google Flow 会员额度出图 / 出视频（flowapi）

`flowapi` 在 ego lite 的后台标签里借用户已登录的 Flow，直接调用 Flow 自己的生成接口，扣会员的 Flow 点数。安装和原理见仓库 README。

## 规则

1. 用 Flow 出图、出视频一律用 `flowapi`。不要让用户点 Flow 网页，不要自己去网页上点按钮，不要改走 Gemini API 付费线。
2. 每次调用加 `--agent <你是谁>`，帐本在 `~/.cache/flowapi/ledger.jsonl`。
3. 出视频先 `--quote`。默认单条上限 30 点；更贵的规格（含 4K 视频放大 50 点）先把价格告诉用户，同意后再加 `--max-credits N`。
4. 视频提交后报错（断网、超时、下载失败）**不要重新生成**，按报错里的 `flowapi fetch <workflow>` 取回，重发会再扣一次。
5. 遇到 `PUBLIC_ERROR_UNUSUAL_ACTIVITY`：停 30–60 分钟再试，不要连发。
6. 登录只在 ego。报未登录时请用户在 ego 里重新登录 Flow。不要导出 Cookie，不要关掉 ego 里的桥接标签（默认任务空间名 `Flow API bridge`）。
7. 交付前把成品打开给用户看（默认目录 `~/Pictures/flowapi/`）。

## 命令

```sh
flowapi credits                      # 视频点数余额（tier 3 = Ultra）
flowapi models                       # 当前可用的视频规格和每条价格

flowapi --agent X image "提示词" --model nano3 --aspect 9:16 -n 1
#   --model nano3|nano-pro|nano2|nano2-lite  --aspect 9:16|16:9|1:1|4:3|3:4  -n 1-4  0 点
flowapi --agent X image "改成夜景" --ref /abs/原图.jpg --aspect 16:9          # 图生图

flowapi --agent X video "提示词" --model veo-lite --duration 8 --aspect 16:9  # 文生视频
flowapi --agent X video "提示词" --model omni --duration 8 --resolution 720p
flowapi --agent X video "运镜" --model veo-lite --start 首帧.jpg              # 首帧
flowapi --agent X video "过渡" --model veo-lite --start A.jpg --end B.jpg     # 首尾帧
#   Veo Lite 4/6/8 秒；Omni 3–10 秒
flowapi --agent X video "提示词" --model veo-lite --ref a.jpg --ref b.jpg     # 参考图（≤3）
#   Veo Lite 只有 8 秒；Omni 3–15 秒
flowapi --agent X extend <media_id> "接着拍" --duration 4                     # 延长，Omni 3–10 秒
flowapi --agent X upscale-video <media_id> --to 1080p                         # 1080p/720p 0 点，4k 50 点
flowapi --agent X upscale-image <media_id> --to 4k                            # 2k/4k 0 点
flowapi fetch <workflow>                                                      # 取回，不再扣点
flowapi new-project "名字"                                                    # 新建并设为默认
flowapi --project <id> ...                                                    # 单次换项目
```

输出一行 JSON：成功给 `file`（出图给 `images` 列表）和 `media_id`；视频还给 `workflow`、`quoted`、`credits_before`、`credits_after`；失败给 `error`，退出码 1。
`--start` / `--end` / `--ref` 可以填本地图片，也可以填之前结果里的 `media_id`。

## 价格（Ultra 参考，以 `flowapi models` 为准）

Veo 3.1 Lite 每条 5 点；Omni 720p 约 3 点/秒、360p 约 1 点/秒；延长同 Omni；视频放大 1080p 0 点、4K 50 点；出图、图生图、图片放大 0 点。

## 排障

- 报格式错（code 3 / INVALID_ARGUMENT）：Flow 可能改版，按仓库 `capture/README.md` 重抓请求格式。
- 报 ego bridge failed：确认 `ego-browser` 可用、ego 里 Flow 已登录。
- 多个 agent 同时调用会自动排队，不用处理。
