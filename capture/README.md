# 抓 Flow 网页请求格式（不扣点）

Flow 改版、或想支持新功能时，用这里的模板让 Flow 网页自己组好请求，在发出前拦下来看格式。

原理：`head.mjs` 在 ego 的桥接任务空间里开一个**新**临时标签，打开 Flow 项目，
对 `batchexecute` 开 CDP `Fetch.enable`。凡是带生成接口 id 或带长令牌（reCAPTCHA）的请求一律 `Fetch.failRequest` 拦掉，
只放行读请求和上传（`maseQ`）。拦下的请求体存进 JSON。拦截发生在发出之前，所以不生成、不扣点。

## 用法

1. 编辑 `head.mjs`：把 `__TAB__` 换成你的任务空间名（默认 `Flow API bridge`），`__PROJECT__` 换成一个 Flow 项目 id。
   页面元素名（`开始生成`、`您希望创作什么？`）按 Flow 的中文界面写，其他语言界面要改成对应文字。
2. 写中间步骤：用 `head.mjs` 里给的 `typePrompt()`、`pickOption()`、`submit()` 和 ego 的 `page.click()` 在网页上选好模式、素材，最后 `submit()`。
3. 在文件开头定义输出路径，拼成一个脚本交给 ego：
   ```sh
   { echo 'const OUTFILE = "/tmp/flow-cap.json";'; cat head.mjs my-steps.mjs tail.mjs; } | ego-browser nodejs
   python3 decode.py /tmp/flow-cap.json      # 打印被拦请求的内层数组，长令牌缩写成 <LONGn>
   ```
4. 对照 `flowapi/flowapi.py` 里的 `video()` / `extend()` / `_video_body()` 改数组结构。

注意：不要在桥接用的那个标签上抓（`head.mjs` 会自己开新标签，结束时关掉）。抓到的 JSON 里有令牌，看完就删，不要提交。
