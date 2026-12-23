# TOMOAI Video Studio · 自动化剪辑工作台

A local Windows workspace for short videos, with a timeline editor and a JSON CLI for agents. Personal learning and use only. No commercial use.

把一篇文稿做成竖屏短视频。导入配音，按规则拆字幕，在时间轴上安排画面，导出 MP4。可以单独换掉一句配音、一个标题或一张图。基础剪辑无需模型或 API Key。

**[下载源码 ZIP](https://github.com/NEKOINEKOI/tomoai-video-studio/archive/refs/heads/main.zip)** · 解压后在 Windows 安装 Python 并勾选加入 PATH，双击 start.bat。

### 交给本地 Agent

> 帮我在 Windows 上部署 https://github.com/NEKOINEKOI/tomoai-video-studio 。先阅读 README 和 AGENTS.md，确认 Python 环境，启动工作台，用 studio_cli.py tools 检查连接。检查 FFmpeg 和 FFprobe，缺少时告诉我。不下载模型，不读取私人配置，不调用付费服务，不发布。

已经启动后，可在「设置 → 连接 Agent」复制操作提示词。基础版不附带声音、音乐、视频模板或模型。请使用自己的素材。


作者 · 智井（TOMOAI） · [GitHub](https://github.com/NEKOINEKOI) · 微信公众号「智井AI」

仅供个人学习与自用，禁止商用。详见 [使用许可](LICENSE.txt)。

Windows 本地版。使用 [Python 3.11 或 3.12](https://www.python.org/downloads/windows/) 在解压后的目录运行：

    python server.py --open

浏览器默认打开 http://127.0.0.1:18790 。保留终端，按 Ctrl+C 停止。仅供本机使用，请勿转发端口或部署到公网。

## 第一次使用

1. 新建草稿，填写文稿。可以先用规则拆分字幕，直接导入自己的配音和视频。
2. 打开「设置 → 网页与跳转」，按需填写文稿、封面、视频号的目标网址。留空不跳转。请只填写可信网址。
3. 视频转码、波形和导出需要 [FFmpeg 与 FFprobe](https://ffmpeg.org/download.html)。将 bin 目录加入 PATH，重新启动终端，运行 ffmpeg -version 与 ffprobe -version 检查。剪辑页可选择导出目录，自行导入有权使用的背景、字幕框和音乐。

## 可选功能

- [Voicebox](https://github.com/jamiepine/voicebox/releases) 请自行安装，在应用内准备 Qwen 中文模型和已获授权的音色。填写本地 HTTP 服务地址（如 http://127.0.0.1:17493 或 http://127.0.0.1:8000），检测后选择音色，填写模型规格并保存。直连需要 /profiles、/generate 和 /audio/{id} WAV 接口，不兼容时可手动导入音频。取消等待不会停止服务端任务。
- [Bonsai](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF) 用于分段。自行启动兼容 OpenAI 的本地推理服务，模型 ID 需含 bonsai，填写不含 /v1 的地址（如 http://127.0.0.1:18080）并检测。也可指定包含 engine/llama-cli.exe 和 Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf 的目录。需要自行准备兼容引擎。未连接可手动标记。
- 在线 AI 按需配置，调用会向所选服务发送文稿，可能产生费用。密钥明文保存在本机 config.json。切换服务时请重新填写密钥。
- 旧版剪映注入、自动对齐、MG 渲染及下载器需要另外准备兼容工具。视频号自动化另需 Playwright 和浏览器。MCP 入口使用 Python 标准库。基础工作台无需这些组件。

## 时间轴与 API

「导入素材」支持视频、图片和多段音频。音频从播放头开始顺序拼接，重叠时独立混音。使用「导入配音」替换整条旁白。局部补录时，在原配音两侧按 B 分割，选中并静音该段，再从相同位置导入音频。

单击片段按点击位置定位。按 M 标记当前帧，再按一次移除。拖动标记可移动，选中后按 Delete 或 Backspace 删除，Ctrl+Z 撤销。点击时间尺或空白轨道取消选择，此时 M 标记全局时间。片段标记随片段移动，不会烧录进成片。

在「内容分段 → API 设置」或工作台「设置 → 在线 AI → 按功能配置 API」中添加 OpenAI 兼容的 Chat Completions 服务。填写服务名、Base URL（通常以 /v1 结尾）、模型 ID 和密钥。本机 HTTP 可不填密钥。每个功能可选不同服务，也能共用同一服务。默认保留本地分段。在线分段发送字幕文字，不上传视频。服务密钥明文保存在本机 data/model-settings.json，分享时不要包含该文件。

## 本地数据与分享

读取顺序为 config.example.json、可选的 config.local.json、个人 config.json，后者覆盖前者。设置保存到 config.json，草稿、媒体和导出偏好在 data 下。只填写可信的程序与工具目录。

运行 python share.py 在 dist 生成纯源码 ZIP。不要分享整个工作目录。包内没有模型、第三方程序、私人配置或媒体。源码包随附使用许可和公众号和视频号二维码。外部工具及模型遵循各自许可。

## Agent 本地填稿

先启动同目录的工作台。CLI 自动定位当前版本，支持用 STUDIO_BASE 指定本机地址。以下命令只访问工作台，不需要模型密钥。先保存网页改动，避免同时编辑。Agent 写入后重新打开该草稿。

```powershell
python studio_cli.py drafts
python studio_cli.py apply --file episode.json
python studio_cli.py apply --id 草稿ID --file changes.json
python studio_cli.py cover-prompt 草稿ID
python studio_cli.py cover 草稿ID cover.png
python studio_cli.py get 草稿ID
```

episode.json 示例（UTF-8，`--file -` 可读标准输入）

```json
{"title":"窗边摄影","script":"试试把杯子挪到窗边。","tts_text":"试试把杯子挪到窗边。","subtitle_lines":["试试把杯子挪到窗边"],"big_title":"窗边摄影","small_title":"用自然光拍杯子","long_title":"怎样用自然光拍出杯子的质感？","short_title":"窗边拍摄","topics":["手机摄影","自然光"]}
```

不传 ID 新建一期。传 ID 只改提供的内容字段，例如 changes.json 可以只包含 `{"topics":["OpenAI","ChatGPT"]}`。换文稿时请一并核对配音稿、字幕、旧音频和成片。`apply` 支持 `--cover 文件路径`。`cover-prompt` 只拼接模板和文稿，图片由 Agent 使用已有工具生成后导入。返回 JSON，失败退出码为 1。不会自动发布。

## 本地连接

- 下载器单独安装，X视频下载器-绿色版 文件夹放在工作台目录里或与其并列，也可在设置中指定应用和 CLI 路径。
- 启动本地 Voicebox，添加自己的音色。在配音页点音色设置，填写服务地址，检测并读取音色后选中并保存。其他配音工具可以直接上传音频。
- 文稿页的归档设置选择 Obsidian 库根目录和相对子目录，启用写入后可直接保存 .md。选段改稿仅在确认后把所选文字与文稿交给配置的模型。
- 标题页的 API 设置可分别指定画面两行、长标题、短标题和话题。未单独指定时沿用整套标题配置。网页外援和封面地址在设置的「网页与跳转」中修改。

## 版本更新

发布者在 `about.js` 中填写 `repository`（GitHub 的 owner/repo），并将 `version` 改为本次版本号。先更新版本号并重新打包，再发布对应的 GitHub 正式 Release，例如 `v2.0.1`。仅推送代码不会触发提醒。当前未启用更新服务。仓库留空时隐藏「检查更新」，不会联网检查。

接入后，工作台每天检查一次最新正式版，也可在「关于」中手动检查。发现新版时入口显示紫点。点击下载链接前往 GitHub，手动更新。检查不提交草稿、密钥或素材。
