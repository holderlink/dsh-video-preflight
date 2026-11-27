# 投稿前检查

上传 B 站前先本地体检，别等投出去才发现封面比例不对、响度太低、标题超长。

## 检查什么

- 文件存在、大小（8 GiB 上限警告）
- `ffprobe`：时长、分辨率、帧率、视频/音频编码、采样率、声道
- `ffmpeg volumedetect`：平均响度、峰值；均值低于 -20 dB 或高于 -12 dB 警告，峰值高于 -1 dB 判失败
- 封面：尺寸、比例（16:9 或 4:3）、格式、文件大小
- 标题 ≤80 字、简介 ≤2000 字、标签 1–10 个
- AI 声明：`aiDeclare=false` 时提示

## 用法

```text
video_preflight file="C:\path\video.mp4" cover="C:\path\cover.png" title="..." desc="..." tags=["DSH","AI"]
```

只看 JSON：

```text
video_preflight file="..." json=true
```

返回 `PASS` / `WARN` / `FAIL`，每条带修改建议。

## 环境

- Windows / macOS / Linux 均可，需要 `ffmpeg` 和 `ffprobe`
- `pip install pillow`（封面检查）
- 找不到 ffmpeg 时设 `FFMPEG` / `FFPROBE` 指向可执行文件
- Python 不在 PATH 时设 `PREFLIGHT_PYTHON`

## 边界

- 不联网、不调用 B 站 API、不上传。
- 响度检测是 `volumedetect` 的均值/峰值，不是严格 LUFS；用于发现明显问题。
- 标题/简介按字符数检查，不判断内容合规。
- 投稿前检查不替代人工看一遍成片。
