import argparse
import math
import os
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "dist"
FRAME_DIR = DEFAULT_OUTPUT_DIR / "frames"
AUDIO_PATH = DEFAULT_OUTPUT_DIR / "platycodon_bloom_audio.wav"
OUTPUT_PATH = DEFAULT_OUTPUT_DIR / "platycodon_bloom.mp4"

WIDTH = 1920
HEIGHT = 1080
FPS = 30
DURATION = 10.67
TOTAL_FRAMES = int(round(FPS * DURATION))


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def lerp(a: float, b: float, t: float) -> float:
    return a * (1.0 - t) + b * t


def mix_color(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(lerp(a[i], b[i], t)) for i in range(3))


def ease_out_cubic(x: float) -> float:
    x = clamp(x)
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_cubic(x: float) -> float:
    x = clamp(x)
    if x < 0.5:
        return 4.0 * x * x * x
    return 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def smoothstep(x: float) -> float:
    x = clamp(x)
    return x * x * (3.0 - 2.0 * x)


def build_static_background() -> Image.Image:
    y = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    radial = np.sqrt(((x - 0.55) ** 2) * 0.85 + ((y - 0.48) ** 2) * 1.18)
    wash = np.clip(y * 0.55 + radial * 0.95, 0.0, 1.0)
    c1 = np.array([7, 10, 25], dtype=np.float32)
    c2 = np.array([20, 29, 47], dtype=np.float32)
    c3 = np.array([31, 43, 55], dtype=np.float32)
    arr = c1 * (1.0 - wash[..., None]) + c2 * wash[..., None]
    halo = np.clip(1.0 - radial * 2.0, 0.0, 1.0) ** 1.8
    arr = arr * (1.0 - halo[..., None] * 0.45) + c3 * (halo[..., None] * 0.45)

    rng = np.random.default_rng(260808)
    grain = rng.normal(0.0, 1.7, (HEIGHT, WIDTH, 1)).astype(np.float32)
    arr = np.clip(arr + grain, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB").convert("RGBA")


STATIC_BG = build_static_background()


PARTICLES = []
_rng = np.random.default_rng(20260808)
for _ in range(180):
    PARTICLES.append(
        (
            float(_rng.uniform(0.06, 0.94) * WIDTH),
            float(_rng.uniform(0.08, 0.96) * HEIGHT),
            float(_rng.uniform(5.0, 22.0)),
            float(_rng.uniform(9.0, 48.0)),
            float(_rng.uniform(0.25, 1.25)),
            float(_rng.uniform(0.7, 2.5)),
            int(_rng.uniform(18, 64)),
        )
    )


def draw_background(frame: int) -> Image.Image:
    t = frame / FPS
    img = STATIC_BG.copy()
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer, "RGBA")

    drift = t * 16.0
    for i in range(-4, 22):
        x0 = i * 130 + drift
        draw.line((x0, HEIGHT + 80, x0 + 620, -80), fill=(126, 147, 171, 15), width=1)
    for i in range(10):
        y = 150 + i * 92 + math.sin(t * 0.23 + i) * 5.0
        draw.line((150, y, WIDTH - 120, y - 46), fill=(116, 137, 162, 9), width=1)

    for k in range(9):
        phase = t * 0.18 + k * 0.7
        pts = []
        for j in range(80):
            s = j / 79.0
            x = WIDTH * (0.14 + s * 0.74)
            y = HEIGHT * (0.31 + k * 0.043) + math.sin(s * 5.2 + phase) * (16 + k * 1.3)
            pts.append((x, y))
        alpha = 16 + (k % 3) * 6
        draw.line(pts, fill=(111, 176, 177, alpha), width=1)

    for i, (base_x, base_y, speed, amp, phase, size, alpha_base) in enumerate(PARTICLES):
        x = base_x + math.sin(t * 0.58 + phase + i * 0.11) * amp
        y = (base_y - t * speed + HEIGHT * 1.08) % (HEIGHT * 1.12) - HEIGHT * 0.05
        twinkle = 0.55 + 0.45 * math.sin(t * 2.2 + phase)
        alpha = int(alpha_base * twinkle)
        color = (176, 190, 239, alpha)
        draw.ellipse((x - size, y - size, x + size, y + size), fill=color)

    return Image.alpha_composite(img, layer)


def points_for_petal(
    cx: float,
    cy: float,
    angle_deg: float,
    length: float,
    width: float,
    curl: float,
    pinch: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    angle = math.radians(angle_deg)
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    left = []
    right = []
    mid = []
    for i in range(44):
        s = i / 43.0
        center_bend = curl * math.sin(math.pi * s) * (0.22 + 0.95 * s)
        x = cx + ux * length * s + vx * center_bend
        y = cy + uy * length * s + vy * center_bend * 0.12
        tip_pull = max(0.0, (s - 0.76) / 0.24)
        base_pull = max(0.0, (0.12 - s) / 0.12)
        w = width * (math.sin(math.pi * s) ** 0.58) * (1.0 - 0.72 * tip_pull**1.55)
        w += width * 0.08 * (1.0 - s) * (1.0 - pinch)
        w *= 1.0 - 0.55 * base_pull
        mid.append((x, y))
        left.append((x + vx * w, y + vy * w))
        right.append((x - vx * w, y - vy * w))
    return left + right[::-1], mid


def paste_gradient_shape(
    img: Image.Image,
    points: list[tuple[float, float]],
    cx: float,
    cy: float,
    angle_deg: float,
    base: tuple[int, int, int],
    tip: tuple[int, int, int],
    alpha: int,
    rim: tuple[int, int, int, int],
) -> None:
    margin = 28
    min_x = max(0, int(min(p[0] for p in points) - margin))
    max_x = min(WIDTH, int(max(p[0] for p in points) + margin))
    min_y = max(0, int(min(p[1] for p in points) - margin))
    max_y = min(HEIGHT, int(max(p[1] for p in points) + margin))
    if max_x <= min_x or max_y <= min_y:
        return

    w = max_x - min_x
    h = max_y - min_y
    local_points = [(x - min_x, y - min_y) for x, y in points]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(local_points, fill=alpha)
    mask = mask.filter(ImageFilter.GaussianBlur(0.45))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    gx = xx + min_x - cx
    gy = yy + min_y - cy
    angle = math.radians(angle_deg)
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    proj = gx * ux + gy * uy
    side = np.abs(gx * vx + gy * vy)
    petal_len = max(80.0, max(proj.max(), 1.0))
    p = np.clip(proj / petal_len, 0.0, 1.0)
    side_shadow = np.clip(side / max(w, h) * 1.4, 0.0, 1.0)
    center_light = np.clip(1.0 - side_shadow, 0.0, 1.0) ** 1.2

    base_arr = np.array(base, dtype=np.float32)
    tip_arr = np.array(tip, dtype=np.float32)
    color = base_arr * (1.0 - p[..., None]) + tip_arr * p[..., None]
    color = color * (0.82 + center_light[..., None] * 0.18)
    color += np.array([12, 10, 28], dtype=np.float32) * (1.0 - p[..., None]) * 0.18
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., :3] = np.clip(color, 0, 255).astype(np.uint8)
    arr[..., 3] = np.array(mask, dtype=np.uint8)
    patch = Image.fromarray(arr, "RGBA")

    img.alpha_composite(patch, (min_x, min_y))
    outline = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(outline, "RGBA")
    od.line(local_points + [local_points[0]], fill=rim, width=2)
    img.alpha_composite(outline, (min_x, min_y))


def draw_leaf(draw: ImageDraw.ImageDraw, x: float, y: float, angle: float, length: float, width: float, alpha: int) -> None:
    pts, mid = points_for_petal(x, y, angle, length, width, 18.0 * (1 if angle > -90 else -1), 0.25)
    draw.polygon(pts, fill=(57, 116, 100, alpha), outline=(137, 193, 167, int(alpha * 0.45)))
    if mid:
        draw.line((mid[0][0], mid[0][1], mid[-1][0], mid[-1][1]), fill=(159, 213, 184, int(alpha * 0.5)), width=2)


def draw_stem_and_leaves(layer: Image.Image, cx: float, cy: float, t: float, open_amt: float) -> None:
    draw = ImageDraw.Draw(layer, "RGBA")
    sway = math.sin(t * 0.55) * 14.0
    stem = []
    for i in range(95):
        s = i / 94.0
        x = cx - 14 + math.sin(s * 3.2 + 0.2) * 22.0 * (1.0 - s) - 92.0 * s + sway * s
        y = cy + 42 + s * 480.0
        stem.append((x, y))
    draw.line(stem, fill=(52, 111, 100, 226), width=12)
    draw.line(stem, fill=(171, 210, 184, 82), width=4)

    leaf_reveal = smoothstep((t - 0.8) / 2.2)
    for idx, (side, at, length, width) in enumerate([(-1, 0.26, 220, 40), (1, 0.42, 195, 35), (-1, 0.62, 170, 32)]):
        bx, by = stem[int(at * (len(stem) - 1))]
        angle = 152 if side < 0 else 28
        angle += math.sin(t * 0.7 + idx) * 5.0
        draw_leaf(draw, bx, by, angle, length * leaf_reveal, width * leaf_reveal, int(145 * leaf_reveal))

    bud_t = smoothstep((t - 1.9) / 2.4)
    bx, by = stem[30]
    branch = []
    for i in range(35):
        s = i / 34.0
        branch.append((bx + s * 220.0, by - s * 150.0 + math.sin(s * math.pi) * 18.0))
    draw.line(branch, fill=(58, 113, 101, int(160 * bud_t)), width=5)
    draw.line(branch, fill=(166, 211, 183, int(60 * bud_t)), width=2)
    tip_x, tip_y = branch[-1]
    draw_closed_bud(layer, tip_x, tip_y, -28 + math.sin(t) * 2.5, 0.62 + 0.08 * math.sin(t * 0.8), bud_t)


def draw_closed_bud(layer: Image.Image, x: float, y: float, angle_deg: float, scale: float, reveal: float) -> None:
    if reveal <= 0.0:
        return
    d = ImageDraw.Draw(layer, "RGBA")
    angle = math.radians(angle_deg)
    ux, uy = math.cos(angle), math.sin(angle)
    vx, vy = -uy, ux
    length = 138.0 * scale * reveal
    width = 42.0 * scale * reveal
    pts = []
    for i in range(28):
        s = i / 27.0
        w = width * math.sin(math.pi * s) ** 0.72
        px = x + ux * length * (s - 0.1)
        py = y + uy * length * (s - 0.1)
        pts.append((px + vx * w, py + vy * w))
    for i in range(27, -1, -1):
        s = i / 27.0
        w = width * math.sin(math.pi * s) ** 0.72
        px = x + ux * length * (s - 0.1)
        py = y + uy * length * (s - 0.1)
        pts.append((px - vx * w, py - vy * w))
    d.polygon(pts, fill=(93, 81, 169, int(170 * reveal)), outline=(183, 179, 232, int(82 * reveal)))
    for offset in [-0.45, -0.18, 0.12, 0.38]:
        d.line(
            (
                x + vx * width * offset,
                y + vy * width * offset,
                x + ux * length * 0.78 + vx * width * offset * 0.18,
                y + uy * length * 0.78 + vy * width * offset * 0.18,
            ),
            fill=(205, 204, 246, int(42 * reveal)),
            width=1,
        )


def draw_platycodon(img: Image.Image, t: float) -> None:
    bloom = ease_out_cubic((t - 0.45) / 3.65)
    settle = ease_in_out_cubic((t - 4.0) / 4.8)
    cx = WIDTH * 0.53 + math.sin(t * 0.35) * 26.0
    cy = HEIGHT * 0.50 + math.cos(t * 0.42) * 14.0
    base_scale = 0.92 + 0.10 * settle + 0.018 * math.sin(t * 0.9)
    rotation = -9.0 + math.sin(t * 0.28) * 4.0

    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw_stem_and_leaves(layer, cx, cy, t, bloom)

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow, "RGBA")

    petal_specs = [
        (198.0, 360.0, 126.0, -34.0, 0.76),
        (126.0, 380.0, 132.0, 24.0, 0.82),
        (-90.0, 405.0, 142.0, 6.0, 0.96),
        (-18.0, 385.0, 134.0, -24.0, 0.90),
        (54.0, 365.0, 128.0, 34.0, 0.80),
    ]

    for i, (final_angle, length, width, curl, shade) in enumerate(petal_specs):
        closed_angle = -91.0 + (i - 2) * 5.0
        angle = lerp(closed_angle, final_angle + rotation, bloom)
        wobble = math.sin(t * 0.92 + i * 1.37) * (2.0 + 1.0 * (1.0 - shade))
        length_now = length * base_scale * lerp(0.34, 1.0, bloom)
        width_now = width * base_scale * lerp(0.12, 1.0, bloom)
        curl_now = curl * lerp(0.35, 1.0, bloom)
        pts, mid = points_for_petal(cx, cy, angle + wobble, length_now, width_now, curl_now, 0.18)
        gd.polygon(pts, fill=(113, 94, 196, int(55 * bloom * shade)))
        base = mix_color((60, 54, 128), (92, 73, 168), shade)
        tip = mix_color((126, 138, 225), (194, 199, 255), shade)
        alpha = int((174 + 52 * shade) * bloom)
        paste_gradient_shape(layer, pts, cx, cy, angle + wobble, base, tip, alpha, (220, 219, 255, int(72 * bloom)))

        line_layer = ImageDraw.Draw(layer, "RGBA")
        if bloom > 0.08 and mid:
            line_alpha = int(88 * bloom * shade)
            line_layer.line(mid, fill=(232, 229, 255, line_alpha), width=2)
            for idx in [12, 18, 24, 30, 36]:
                if idx + 4 < len(mid):
                    bx, by = mid[max(2, idx - 8)]
                    px, py = mid[idx]
                    side = -1 if idx % 2 else 1
                    fan_angle = math.radians(angle + wobble + side * (22 + idx * 0.2))
                    ex = px + math.cos(fan_angle) * width_now * 0.18
                    ey = py + math.sin(fan_angle) * width_now * 0.18
                    line_layer.line((bx, by, ex, ey), fill=(236, 234, 255, int(28 * bloom * shade)), width=1)

    glow = glow.filter(ImageFilter.GaussianBlur(34))
    img.alpha_composite(glow)
    img.alpha_composite(layer)

    center_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    cd = ImageDraw.Draw(center_layer, "RGBA")
    center_alpha = int(255 * smoothstep((bloom - 0.22) / 0.78))
    if center_alpha > 0:
        for i in range(5):
            a = math.radians(rotation - 90 + i * 72 + math.sin(t + i) * 2.0)
            length = (94.0 + 18.0 * math.sin(i * 1.2)) * bloom * base_scale
            sx = cx + math.cos(a) * 18.0 * bloom
            sy = cy + math.sin(a) * 14.0 * bloom
            ex = sx + math.cos(a) * length
            ey = sy + math.sin(a) * length
            cd.line((sx, sy, ex, ey), fill=(240, 221, 142, int(center_alpha * 0.58)), width=3)
            cd.ellipse((ex - 6, ey - 4, ex + 6, ey + 4), fill=(244, 194, 91, int(center_alpha * 0.72)))
        cd.ellipse((cx - 24, cy - 22, cx + 25, cy + 22), fill=(58, 60, 123, int(center_alpha * 0.78)))
        cd.ellipse((cx - 14, cy - 12, cx + 15, cy + 12), fill=(235, 218, 134, int(center_alpha * 0.92)))
        for i in range(5):
            a = math.radians(rotation - 54 + i * 72)
            cd.line(
                (cx, cy, cx + math.cos(a) * 34.0, cy + math.sin(a) * 31.0),
                fill=(98, 83, 162, int(center_alpha * 0.64)),
                width=2,
            )
    img.alpha_composite(center_layer)


def draw_vignette(img: Image.Image) -> Image.Image:
    vignette = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(vignette, "RGBA")
    for i in range(120):
        alpha = int((i / 120.0) ** 2 * 4.6)
        draw.rectangle((i, i, WIDTH - i, HEIGHT - i), outline=(0, 0, 0, alpha), width=2)
    return Image.alpha_composite(img, vignette)


def draw_frame(frame: int) -> Image.Image:
    t = frame / FPS
    img = draw_background(frame)
    draw_platycodon(img, t)
    img = draw_vignette(img)
    return img.convert("RGB")


def make_audio() -> None:
    sr = 44_100
    n = int(DURATION * sr)
    t = np.linspace(0.0, DURATION, n, endpoint=False)
    envelope = np.minimum(1.0, t / 1.6) * np.minimum(1.0, (DURATION - t) / 1.7)

    base = (
        0.12 * np.sin(2 * np.pi * 196.0 * t)
        + 0.10 * np.sin(2 * np.pi * 246.94 * t + 0.4)
        + 0.08 * np.sin(2 * np.pi * 293.66 * t + 1.1)
        + 0.04 * np.sin(2 * np.pi * 392.0 * t + 0.2)
    )
    shimmer = 0.018 * np.sin(2 * np.pi * (740.0 + 26.0 * np.sin(t * 1.4)) * t)
    chimes = np.zeros_like(t)
    for beat, note in [(0.7, 587.33), (1.9, 659.25), (3.1, 783.99), (4.5, 659.25), (6.0, 587.33), (7.4, 880.0), (9.2, 783.99)]:
        env = np.exp(-((t - beat) / 0.18) ** 2)
        chimes += 0.055 * env * np.sin(2 * np.pi * note * t)
    noise = 0.006 * np.random.default_rng(18).normal(0, 1, n)
    signal = (base + shimmer + chimes + noise) * envelope
    signal = np.clip(signal, -0.92, 0.92)
    stereo = np.stack([signal, signal * 0.93 + 0.016 * np.sin(2 * np.pi * 0.36 * t)], axis=1)
    data = (stereo * 32767).astype(np.int16)

    with wave.open(str(AUDIO_PATH), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(sr)
        wav.writeframes(data.tobytes())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate an original procedural platycodon bloom video.")
    parser.add_argument("-o", "--output", type=Path, default=OUTPUT_PATH, help="Output MP4 path.")
    parser.add_argument("--audio", type=Path, default=AUDIO_PATH, help="Temporary/generated WAV path.")
    parser.add_argument("--frames-dir", type=Path, default=FRAME_DIR, help="Directory for rendered PNG frames.")
    parser.add_argument("--ffmpeg", type=Path, default=None, help="Path to ffmpeg executable.")
    parser.add_argument("--keep-frames", action="store_true", help="Keep rendered PNG frames after encoding.")
    return parser.parse_args()


def find_ffmpeg(ffmpeg_path: Path | None = None) -> Path:
    if ffmpeg_path:
        candidate = ffmpeg_path.expanduser().resolve()
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"ffmpeg not found: {candidate}")

    env_path = os.environ.get("FFMPEG_PATH") or os.environ.get("FFMPEG_BINARY")
    if env_path:
        candidate = Path(env_path).expanduser().resolve()
        if candidate.exists():
            return candidate
        raise FileNotFoundError(f"ffmpeg not found from environment: {candidate}")

    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    raise FileNotFoundError("ffmpeg not found. Install ffmpeg, add it to PATH, or pass --ffmpeg.")


def encode_video(ffmpeg_path: Path | None = None) -> None:
    ffmpeg = find_ffmpeg(ffmpeg_path)
    base_cmd = [
        str(ffmpeg),
        "-y",
        "-hide_banner",
        "-framerate",
        str(FPS),
        "-i",
        str(FRAME_DIR / "frame_%04d.png"),
        "-i",
        str(AUDIO_PATH),
        "-shortest",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
    ]
    encoders = [
        ["-c:v", "h264_mf", "-b:v", "10M"],
        ["-c:v", "h264_nvenc", "-b:v", "10M"],
        ["-c:v", "h264_qsv", "-b:v", "10M"],
    ]
    errors = []
    for encoder in encoders:
        cmd = base_cmd + encoder + [str(OUTPUT_PATH)]
        proc = subprocess.run(cmd, text=True, capture_output=True)
        if proc.returncode == 0 and OUTPUT_PATH.exists() and OUTPUT_PATH.stat().st_size > 500_000:
            return
        errors.append(proc.stderr[-1400:])
    raise RuntimeError("\n--- encoder failures ---\n" + "\n---\n".join(errors))


def main() -> None:
    global FRAME_DIR, AUDIO_PATH, OUTPUT_PATH

    args = parse_args()
    FRAME_DIR = args.frames_dir.resolve()
    AUDIO_PATH = args.audio.resolve()
    OUTPUT_PATH = args.output.resolve()

    FRAME_DIR.mkdir(parents=True, exist_ok=True)
    AUDIO_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    for old in FRAME_DIR.glob("frame_*.png"):
        old.unlink()
    if OUTPUT_PATH.exists():
        OUTPUT_PATH.unlink()
    make_audio()
    for frame in range(TOTAL_FRAMES):
        img = draw_frame(frame)
        img.save(FRAME_DIR / f"frame_{frame:04d}.png", optimize=False)
        if frame % 30 == 0:
            print(f"rendered {frame}/{TOTAL_FRAMES}", flush=True)
    encode_video(args.ffmpeg)

    if not args.keep_frames:
        for old in FRAME_DIR.glob("frame_*.png"):
            old.unlink()

    print(f"output={OUTPUT_PATH}")
    print(f"frames={TOTAL_FRAMES}")
    print(f"audio={AUDIO_PATH}")


if __name__ == "__main__":
    main()
