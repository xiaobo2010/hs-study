# 学习语音功能

## 接口与使用范围

语音能力使用登录会话鉴权，独立于聊天上游配置，不扣 AF。范读接入英语单词、例句与写作材料；语音输入接入英语写作与 Coach 草稿。转写只填入可编辑输入框，由用户确认提交，不提供发音评分。

| 接口 | 请求 | 成功响应 |
|---|---|---|
| `POST /api/v1/voice/tts` | JSON：`text`，可选 `voice`、`rate` | `audio/mpeg` |
| `POST /api/v1/voice/stt` | multipart：`file` | `{text, model, requestId}` |

TTS 文本上限 1000 字符；音色白名单为 `zh-CN-XiaoxiaoNeural`、`en-US-AriaNeural`、`en-US-GuyNeural`。缺省按文本选择中英文音色；语速支持 `-20%`、`+0%`、`+20%`。

STT 固定模型 `FunAudioLLM/SenseVoiceSmall`，首版仅接受 WAV。浏览器按设备实际采样率采集，编码为 16kHz、16bit、单声道 PCM WAV，最长 60 秒；上传上限 10 MiB。取消录音不上传，音频和转写正文不进入素材库、Job 参数或日志。

## 配置与依赖

STT 读取环境变量 `SILICONFLOW_API_KEY`；部署时从凭证管理注入，不将密钥写入仓库。其余参数见 `backend/app/ai/voice_config.py`，使用 `VOICE_` 前缀。

应用默认保护值为每用户 TTS 12 次/分钟、STT 6 次/分钟，单进程外呼并发 2；这些值不是供应商配额。TTS 默认超时 20 秒，STT 默认超时 30 秒。

TTS 依赖 `edge-tts`，已审计版本 7.3.1；输出为 24kHz、48kbps、单声道 MP3。该库使用 Edge 在线朗读通道，无服务可用性承诺；连接失败时前端提供由用户点击启用的浏览器朗读兜底。部署需要微软语音端点的 HTTPS/WSS 出网能力及正确系统时间。项目动态使用 LGPLv3 依赖，分发时应保留许可信息。

## 已取得的验证证据

真实上游冒烟使用固定公开短句 `The sun rises in the east.`：Edge 输出 15552 字节 MP3，耗时 0.53 秒；转换为单声道 16kHz PCM WAV 后，SenseVoiceSmall 返回 HTTP 200，准确转写同一句，耗时 16.82 秒。脚本 `/tmp/opencode/voice_smoke.py`，音频在 `/tmp/opencode/voice-smoke/`，均为临时验收产物。

后端定向验证：`HS_TEST_DB=/tmp/opencode/hs_voice.db .venv/bin/python -m pytest tests/test_voice.py tests/test_voice_stt.py -q`，51 项通过，退出码 0。覆盖鉴权、限流、上游失败、并发上限、配置边界，以及 PCM16 单声道 WAV 的完整性、真实帧时长与伪造头字段拒绝。加固后的校验器也已接受上述真实音频转换出的 83022 字节 WAV，退出码 0。

浏览器验收：`node /tmp/opencode/voice-browser-smoke.mjs`，27 项通过，退出码 0。真实模式 Chromium 配合网络 fixture，覆盖播放/停止、请求未完成时跨按钮抢占及 AbortSignal、权限拒绝、取消无上传、转写只追加 Coach 草稿、不自动发送和路由卸载后麦克风轨道终止。采集产物实测为 16kHz 单声道 WAV，1.19 秒、38272 字节。播放 fixture 为 WAV，不作为 Edge MP3 解码实测；headless 启用了自动播放策略，不能据此保证 Safari/iOS 或默认浏览器自动播放策略行为。

浏览器脚本与截图在 `/tmp/opencode/voice-browser-smoke.mjs`、`/tmp/opencode/voice-smoke/`。后续统一 CI 检查最终代码回归。当前未据此重启现有开发实例或部署生产。
