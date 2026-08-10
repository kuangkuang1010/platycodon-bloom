# 桔梗开花动画

一个用 Python 程序生成的原创桔梗开花短片。画面里的花、背景粒子、线条和音频都是代码生成的，不依赖外部花卉图片、模板、平台水印或第三方音乐。

![预览](docs/preview.png)

## 效果

- 1920x1080 横屏视频
- 30 FPS
- 默认时长约 10.67 秒
- 紫蓝色桔梗五瓣开花动效
- 暗色抽象背景、微光粒子、柔和线条
- 原创合成音频
- 无标题字卡、无平台标识

## 环境要求

- Python 3.10 或更高版本
- ffmpeg
- Python 依赖见 `requirements.txt`

ffmpeg 可以从官网安装并加入 `PATH`。如果你本机已经有某个软件自带的 `ffmpeg.exe`，也可以在运行时用 `--ffmpeg` 指定路径。

## 安装

```powershell
git clone <你的仓库地址>
cd platycodon-bloom

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

macOS 或 Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 运行

如果 `ffmpeg` 已经在 `PATH` 里：

```bash
python src/platycodon_bloom.py
```

如果需要手动指定 ffmpeg：

```powershell
python src/platycodon_bloom.py --ffmpeg "E:\path\to\ffmpeg.exe"
```

默认输出：

```text
dist/platycodon_bloom.mp4
```

## 常用参数

```bash
python src/platycodon_bloom.py -o dist/demo.mp4
python src/platycodon_bloom.py --keep-frames
python src/platycodon_bloom.py --frames-dir dist/frames
```

参数说明：

| 参数 | 说明 |
| --- | --- |
| `-o, --output` | 指定输出 MP4 路径 |
| `--audio` | 指定生成的临时 WAV 音频路径 |
| `--frames-dir` | 指定 PNG 帧序列目录 |
| `--ffmpeg` | 指定 ffmpeg 可执行文件路径 |
| `--keep-frames` | 编码完成后保留 PNG 帧序列 |

## 项目结构

```text
platycodon-bloom/
├─ src/
│  └─ platycodon_bloom.py
├─ docs/
│  └─ preview.png
├─ README.md
├─ requirements.txt
├─ LICENSE
└─ .gitignore
```

## 版权说明

本项目的画面和音频由代码生成，未使用第三方图片、视频模板、平台水印或商业音乐。你可以在 MIT 许可证范围内使用、修改和发布代码。

如果你把生成的视频用于商业用途，建议重新生成一版自己的配色、构图或节奏，避免和别人发布的示例视频过于接近。

## 许可证

MIT License。详见 [LICENSE](LICENSE)。
