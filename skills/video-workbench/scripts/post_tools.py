#!/usr/bin/env python3
"""Shared video post-production utilities for video-workbench, consulting-motion, and google-flow.

Subcommands:
  duck      O(N) numpy sidechain ducking (BGM + voice + optional ambience) + EBU R128 loudness master
  qa-sheet  Timestamped multi-panel QA contact sheet (default 25 panels, 5x5) + codec/LUFS audit
  cover     Unified 3:4 series cover generator (with optional --also-4x3 / --also-16x9)
            supporting `editorial` (consulting/typography) and `cinema` (hero still) styles.

Dependencies: Python 3.10+, numpy, Pillow, ffmpeg, ffprobe (no scipy / opencv required).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SR = 48000


def run_cmd(cmd: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [str(c) for c in cmd],
        stdin=subprocess.DEVNULL,
        capture_output=capture,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(map(str, cmd))}\n{proc.stderr}")
    return proc


def probe_media(path: Path) -> dict[str, Any]:
    out = run_cmd([
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)
    ]).stdout
    return json.loads(out)


def measure_ebur128(path: Path) -> dict[str, float]:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    res: dict[str, float] = {}
    m_i = re.search(r"Summary:.*?I:\s*(-?[0-9.]+)\s*LUFS", proc.stderr, re.S)
    if not m_i:
        m_i = re.search(r"I:\s*(-?[0-9.]+)\s*LUFS", proc.stderr)
    m_lra = re.search(r"LRA:\s*(-?[0-9.]+)\s*LU", proc.stderr)
    if m_i:
        res["I"] = float(m_i.group(1))
    if m_lra:
        res["LRA"] = float(m_lra.group(1))
    return res


def decode_stereo_float(src: Path, tmp_dir: Path, stem: str) -> np.ndarray:
    wav_path = tmp_dir / f"{stem}.wav"
    run_cmd([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src), "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", str(wav_path),
    ])
    with wave.open(str(wav_path), "rb") as wf:
        raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    return raw.reshape(-1, 2).astype(np.float64) / 32768.0


def write_stereo_wav(path: Path, data: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(data * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def box_smooth_1d(x: np.ndarray, size: int) -> np.ndarray:
    """Exact O(N) moving average via cumulative sum (no scipy needed)."""
    if size <= 1 or len(x) == 0:
        return x.copy()
    left = size // 2
    right = size - 1 - left
    padded = np.pad(x, (left, right), mode="edge")
    cs = np.empty(len(padded) + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(padded, out=cs[1:])
    return (cs[size:] - cs[:-size]) / float(size)


def fast_sidechain_duck(
    bed: np.ndarray,
    voice_mono: np.ndarray,
    duck: float = 0.28,
    idle: float = 0.86,
    attack_ms: float = 50.0,
    release_ms: float = 240.0,
) -> np.ndarray:
    n = min(len(bed), len(voice_mono))
    out = bed[:n].copy()
    env = box_smooth_1d(np.abs(voice_mono[:n]), max(1, int(SR * attack_ms / 1000.0)))
    act = np.clip((env - 0.008) / 0.036, 0.0, 1.0)
    act = box_smooth_1d(act, max(1, int(SR * release_ms / 1000.0)))
    gain = idle * (1.0 - act) + duck * act
    return out * gain[:, None]


def fit_bed_length(bed: np.ndarray, target_len: int, loop: bool = True) -> np.ndarray:
    if len(bed) >= target_len:
        return bed[:target_len].copy()
    if not loop or len(bed) < SR:
        return np.pad(bed, ((0, target_len - len(bed)), (0, 0)))
    xf = min(int(SR * 1.0), len(bed) // 4)
    out = bed.copy()
    while len(out) < target_len:
        if xf > 0:
            ramp = np.linspace(0.0, 1.0, xf)[:, None]
            overlap = out[-xf:] * (1.0 - ramp) + bed[:xf] * ramp
            out = np.concatenate([out[:-xf], overlap, bed[xf:]], axis=0)
        else:
            out = np.concatenate([out, bed], axis=0)
    return out[:target_len].copy()


def new_output(path: Path) -> Path:
    """Never overwrite a source, existing output, or dangling symlink."""
    path = path.expanduser().absolute()
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Choose a new output; existing file protected: {path}")
    return path


def publish_new(stage: Path, destination: Path) -> None:
    """Atomic fail-if-exists on the same filesystem; never truncate an existing file."""
    os.link(stage, destination)


def cmd_duck(args: argparse.Namespace) -> dict[str, Any]:
    out_path = new_output(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="post_duck_", dir=out_path.parent) as td:
        tmp = Path(td)
        bed = decode_stereo_float(args.bed.resolve(), tmp, "bed")
        voice = decode_stereo_float(args.voice.resolve(), tmp, "voice")
        amb = decode_stereo_float(args.ambience.resolve(), tmp, "amb") if args.ambience else None

        offset_samples = max(0, int(round(args.voice_offset * SR)))
        voice_end = offset_samples + len(voice)
        if args.duration is not None:
            target_len = max(1, int(round(args.duration * SR)))
        else:
            target_len = max(len(bed), voice_end + int(round(args.tail_pad * SR)))

        voice_bus = np.zeros((target_len, 2), dtype=np.float64)
        v_copy = min(len(voice), max(0, target_len - offset_samples))
        if v_copy > 0:
            voice_bus[offset_samples : offset_samples + v_copy] = voice[:v_copy] * args.voice_gain

        bed_fit = fit_bed_length(bed, target_len, loop=not args.no_loop)
        bed_ducked = fast_sidechain_duck(bed_fit, voice_bus.mean(axis=1), duck=args.duck, idle=args.idle)

        mix = voice_bus + bed_ducked * args.bed_gain
        if amb is not None:
            amb_fit = fit_bed_length(amb, target_len, loop=not args.no_loop)
            mix += amb_fit * args.ambience_gain

        fade_out = min(int(SR * args.fade_out), target_len // 4)
        if fade_out > 1:
            mix[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)[:, None]

        peak = float(np.max(np.abs(mix)))
        if peak > 0.90:
            mix = np.tanh(mix * 1.12) / np.tanh(peak * 1.12) * 0.90

        raw_wav = tmp / "mix_raw.wav"
        write_stereo_wav(raw_wav, mix)

        staged = tmp / "master.wav"
        if args.no_loudnorm:
            staged = raw_wav
        else:
            run_cmd([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(raw_wav),
                "-af", f"loudnorm=I={args.lufs:.1f}:TP=-1.0:LRA=8.0:linear=false",
                "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(staged),
            ])
        publish_new(staged, out_path)

    loud = measure_ebur128(out_path)
    return {
        "out": str(out_path),
        "duration_sec": round(target_len / float(SR), 3),
        "loudness_lufs": loud.get("I"),
        "lra_lu": loud.get("LRA"),
        "duck": args.duck,
        "idle": args.idle,
    }


def pick_font(prefer: str = "sans", weight: str = "bold") -> tuple[str, int]:
    """Select an installed macOS/Linux/Windows CJK font path and TTC face index."""
    if prefer == "serif":
        candidates = [
            ("/System/Library/Fonts/Supplemental/Songti.ttc", ["bold", "black", "medium", "regular"]),
            ("/System/Library/Fonts/Songti.ttc", ["bold", "regular"]),
            ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", ["bold", "regular"]),
            (r"C:\Windows\Fonts\NotoSerifSC-VF.ttf", ["bold", "regular"]),
        ]
    else:
        candidates = [
            ("/System/Library/Fonts/Hiragino Sans GB.ttc", ["w6", "bold", "w3", "regular"] if weight == "bold" else ["w3", "regular", "w6"]),
            ("/System/Library/Fonts/STHeiti Medium.ttc", ["medium", "bold", "regular"]),
            ("/System/Library/Fonts/PingFang.ttc", ["semibold", "medium", "regular"]),
            ("~/Library/Fonts/NotoSansCJKSC-Regular.otf", ["regular"]),
            ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", ["bold", "regular"]),
            (r"C:\Windows\Fonts\msyhbd.ttc", ["bold", "regular"]),
        ]

    for path_str, wanted in candidates:
        p = Path(path_str).expanduser()
        if not p.exists():
            continue
        if p.suffix.lower() != ".ttc":
            return str(p), 0
        # Inspect TTC faces to pick the best matching weight
        faces: list[tuple[int, str]] = []
        for idx in range(12):
            try:
                f = ImageFont.truetype(str(p), size=24, index=idx)
                name = " ".join(f.getname()).lower()
                faces.append((idx, name))
            except Exception:
                break
        for token in wanted:
            for idx, name in faces:
                if token in name and ("sc" in name or "gb" in name or "hei" in name or "song" in name or len(faces) <= 4):
                    return str(p), idx
            for idx, name in faces:
                if token in name:
                    return str(p), idx
        if faces:
            return str(p), faces[0][0]
    return "", 0


def load_font(prefer: str, size: int, weight: str = "bold") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path, idx = pick_font(prefer=prefer, weight=weight)
    if path:
        return ImageFont.truetype(path, size=size, index=idx)
    return ImageFont.load_default()


def cmd_qa_sheet(args: argparse.Namespace) -> dict[str, Any]:
    video = args.video.resolve()
    if not video.is_file():
        raise FileNotFoundError(f"Video not found: {video}")
    out_jpg = new_output(args.output)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)

    meta = probe_media(video)
    vstream = next((s for s in meta["streams"] if s["codec_type"] == "video"), None)
    astream = next((s for s in meta["streams"] if s["codec_type"] == "audio"), None)
    if not vstream:
        raise ValueError(f"No video stream in {video}")

    dur = float(vstream.get("duration") or meta["format"]["duration"])
    w, h = int(vstream["width"]), int(vstream["height"])
    fps_str = vstream.get("avg_frame_rate", "?")
    vcodec = vstream.get("codec_name", "?")
    acodec = astream.get("codec_name", "none") if astream else "none"
    aprofile = astream.get("profile", "") if astream else ""
    asr = astream.get("sample_rate", "") if astream else ""

    loud = measure_ebur128(video) if astream else {}
    panels = max(1, args.panels)
    cols = max(1, min(args.cols, panels))
    rows = math.ceil(panels / cols)
    tw = args.tile_width
    th = max(2, int(round(tw * h / float(w))))
    if th % 2:
        th += 1

    timestamps = np.linspace(0.05, max(0.1, dur - 0.15), panels)
    header_h = 54
    pad = 8
    canvas_w = cols * tw + (cols + 1) * pad
    canvas_h = header_h + rows * th + (rows + 1) * pad
    grid = Image.new("RGB", (canvas_w, canvas_h), (12, 16, 22))
    draw = ImageDraw.Draw(grid)

    f_head = load_font("sans", 20, "bold")
    f_ts = load_font("sans", 18, "bold")

    loud_str = f"I={loud['I']:.1f} LUFS (LRA {loud.get('LRA', 0.0):.1f})" if "I" in loud else "NO AUDIO"
    head_txt = (
        f"{video.name}  |  {w}x{h} @ {fps_str}fps  |  {dur:.2f}s  |  "
        f"{vcodec} / {acodec}({aprofile}) {asr}Hz  |  {loud_str}"
    )
    draw.text((14, 15), head_txt, font=f_head, fill=(238, 242, 246))

    with tempfile.TemporaryDirectory(prefix="post_qa_") as td:
        tmp = Path(td)
        for idx, ts in enumerate(timestamps):
            fp = tmp / f"f_{idx:03d}.jpg"
            run_cmd([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", str(video), "-frames:v", "1",
                "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2",
                "-q:v", "3", str(fp),
            ])
            im = Image.open(fp).convert("RGB")
            r, c = divmod(idx, cols)
            x = pad + c * (tw + pad)
            y = header_h + pad + r * (th + pad)
            grid.paste(im, (x, y))
            sec = int(round(ts))
            label = f"{sec // 60:02d}:{sec % 60:02d}"
            draw.rectangle([(x + 4, y + 4), (x + 76, y + 30)], fill=(0, 0, 0))
            draw.text((x + 10, y + 6), label, font=f_ts, fill=(255, 224, 96))

    with tempfile.TemporaryDirectory(prefix="post_qa_export_", dir=out_jpg.parent) as td:
        stage = Path(td) / out_jpg.name
        grid.save(str(stage), quality=91)
        publish_new(stage, out_jpg)

    warnings: list[str] = []
    if astream:
        if acodec != "aac" or (aprofile and aprofile.upper() != "LC"):
            warnings.append(f"Audio is {acodec}/{aprofile}; prefer AAC-LC for full platform compatibility.")
        if "I" in loud and not (-14.5 <= loud["I"] <= -12.0):
            warnings.append(f"Integrated loudness {loud['I']:.1f} LUFS is outside recommended [-14.5, -12.0] LUFS.")

    return {
        "video": str(video),
        "qa_sheet": str(out_jpg),
        "panels": panels,
        "resolution": f"{w}x{h}",
        "duration_sec": round(dur, 2),
        "video_codec": vcodec,
        "audio_codec": acodec,
        "audio_profile": aprofile,
        "loudness_lufs": loud.get("I"),
        "lra_lu": loud.get("LRA"),
        "warnings": warnings,
    }


def draw_shadow_text(
    base: Image.Image,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int, int],
    anchor: str = "mm",
    shadow_offset: tuple[int, int] = (0, 5),
    shadow_alpha: int = 190,
    stroke_width: int = 0,
    stroke_fill: tuple[int, int, int, int] = (18, 16, 14, 220),
) -> None:
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text(pos, text, font=font, fill=fill, anchor=anchor, stroke_width=stroke_width, stroke_fill=stroke_fill)
    if shadow_alpha > 0:
        sh = Image.new("RGBA", base.size, (10, 12, 16, shadow_alpha))
        sh.putalpha(layer.split()[3])
        sh = sh.filter(ImageFilter.GaussianBlur(6))
        base.alpha_composite(sh, dest=shadow_offset)
    base.alpha_composite(layer)


def fit_single_line_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    prefer: str,
    max_width: int,
    max_size: int,
    min_size: int = 24,
    weight: str = "bold",
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max_size
    while size >= min_size:
        f = load_font(prefer, size, weight)
        bbox = draw.textbbox((0, 0), text, font=f)
        if (bbox[2] - bbox[0]) <= max_width:
            return f
        size -= 3
    return load_font(prefer, min_size, weight)


def wrap_cjk_lines(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> list[str]:
    if "\n" in text:
        return [ln.strip() for ln in text.splitlines() if ln.strip()]
    lines: list[str] = []
    cur = ""
    for ch in text:
        cand = cur + ch
        bbox = draw.textbbox((0, 0), cand, font=font)
        if (bbox[2] - bbox[0]) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    # Prevent single-character orphan on last line when possible
    if len(lines) >= 2 and len(lines[-1]) == 1 and len(lines[-2]) > 3:
        lines[-1] = lines[-2][-1] + lines[-1]
        lines[-2] = lines[-2][:-1]
    return lines


def center_crop_image(path: Path, width: int, height: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    w0, h0 = im.size
    sc = max(width / w0, height / h0)
    nw, nh = int(round(w0 * sc)), int(round(h0 * sc))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0, y0 = (nw - width) // 2, (nh - height) // 2
    return resized.crop((x0, y0, x0 + width, y0 + height))


def render_cover_cinema(
    hero_path: Path,
    out_path: Path,
    masthead: str,
    title: str,
    subtitle: str,
    footer: str,
    width: int,
    height: int,
) -> None:
    canvas = center_crop_image(hero_path, width, height).convert("RGBA")
    grad = np.zeros((height, width, 4), dtype=np.uint8)
    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)
    top_a = np.clip((0.28 - yy) / 0.28, 0.0, 1.0) ** 1.35 * 195.0
    bot_a = np.clip((yy - 0.54) / 0.46, 0.0, 1.0) ** 1.25 * 230.0
    grad[:, :, 0], grad[:, :, 1], grad[:, :, 2] = 14, 18, 22
    grad[:, :, 3] = np.clip(np.maximum(top_a, bot_a), 0, 238).astype(np.uint8)[:, None]
    canvas.alpha_composite(Image.fromarray(grad, mode="RGBA"))

    d = ImageDraw.Draw(canvas)
    ref = min(width, height)
    safe_w = int(width * 0.84)

    if masthead:
        f_mast = fit_single_line_font(d, masthead, "serif", safe_w, int(ref * 0.125), 34, "bold")
        draw_shadow_text(canvas, (width // 2, int(height * 0.105)), masthead, f_mast, (248, 240, 218, 255), stroke_width=2)
        rule_y = int(height * 0.176)
        d.line([(int(width * 0.18), rule_y), (int(width * 0.82), rule_y)], fill=(232, 198, 122, 190), width=3)

    f_title = fit_single_line_font(d, title, "serif", safe_w, int(ref * 0.118), 40, "bold")
    draw_shadow_text(canvas, (width // 2, int(height * 0.745)), title, f_title, (255, 255, 255, 255), stroke_width=2)

    if subtitle:
        f_sub = fit_single_line_font(d, subtitle, "sans", safe_w, int(ref * 0.044), 24, "bold")
        draw_shadow_text(canvas, (width // 2, int(height * 0.826)), subtitle, f_sub, (246, 216, 134, 255))

    if footer:
        bar_h = int(height * 0.066)
        bar_y0 = height - bar_h - int(height * 0.045)
        d.rounded_rectangle(
            [(int(width * 0.07), bar_y0), (int(width * 0.93), bar_y0 + bar_h)],
            radius=16, fill=(18, 24, 22, 200), outline=(232, 198, 122, 170), width=2,
        )
        f_foot = fit_single_line_font(d, footer, "sans", int(width * 0.80), int(ref * 0.032), 20, "bold")
        draw_shadow_text(canvas, (width // 2, bar_y0 + bar_h // 2), footer, f_foot, (245, 240, 228, 255), shadow_alpha=120)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), quality=94)


def render_cover_editorial(
    hero_path: Path | None,
    out_path: Path,
    masthead: str,
    title: str,
    subtitle: str,
    footer: str,
    theme: str,
    width: int,
    height: int,
) -> None:
    """Restrained consulting/editorial series cover matching consulting-motion palette."""
    dark = theme == "ink"
    bg = (20, 35, 51) if dark else (245, 242, 235)
    fg = (248, 246, 240) if dark else (20, 35, 51)
    muted = (165, 186, 202) if dark else (75, 90, 105)
    accent = (84, 209, 166) if dark else (21, 122, 92)
    accent_soft = (28, 54, 68) if dark else (227, 240, 234)
    terra = (224, 114, 72) if dark else (200, 84, 40)
    rule_col = (245, 242, 235, 42) if dark else (20, 35, 51, 38)

    canvas = Image.new("RGBA", (width, height), bg + (255,))
    d = ImageDraw.Draw(canvas)
    ref = min(width, height)
    mx = int(width * 0.09)
    safe_w = width - 2 * mx

    # Top accent bar
    d.rectangle([(0, 0), (width, int(height * 0.012))], fill=accent + (255,))

    # Masthead / Eyebrow pill
    y_cur = int(height * 0.075)
    if masthead:
        f_eyebrow = fit_single_line_font(d, masthead, "sans", safe_w, int(ref * 0.036), 22, "bold")
        tb = d.textbbox((0, 0), masthead, font=f_eyebrow)
        pw, ph = (tb[2] - tb[0]) + 40, (tb[3] - tb[1]) + 22
        d.rounded_rectangle([(mx, y_cur), (mx + pw, y_cur + ph)], radius=8, fill=accent_soft + (255,))
        d.text((mx + 20, y_cur + ph // 2), masthead, font=f_eyebrow, fill=accent + (255,), anchor="lm")
        y_cur += ph + int(height * 0.045)

    # Optional hero card inset
    if hero_path and hero_path.exists():
        hero_h = int(height * (0.38 if height >= width else 0.42))
        hero_im = center_crop_image(hero_path, safe_w, hero_h).convert("RGBA")
        mask = Image.new("L", (safe_w, hero_h), 0)
        ImageDraw.Draw(mask).rounded_rectangle([(0, 0), (safe_w, hero_h)], radius=18, fill=255)
        canvas.paste(hero_im, (mx, y_cur), mask)
        y_cur += hero_h + int(height * 0.048)
    else:
        # Subtle editorial vertical accent line on the left for pure typographic cover
        y_cur += int(height * 0.06)

    # Main Title (multi-line CJK wrapped cleanly, auto-shrunk so no characters ever overflow or drop)
    max_title_lines = 3 if height >= width else 2
    title_size = int(ref * (0.092 if not hero_path else 0.078))
    f_title = load_font("sans", title_size, "bold")
    title_lines = wrap_cjk_lines(d, title, f_title, safe_w)
    while (
        len(title_lines) > max_title_lines
        or any((d.textbbox((0, 0), ln, font=f_title)[2] - d.textbbox((0, 0), ln, font=f_title)[0]) > safe_w for ln in title_lines)
    ) and title_size > 40:
        title_size -= 4
        f_title = load_font("sans", title_size, "bold")
        title_lines = wrap_cjk_lines(d, title, f_title, safe_w)

    line_step = int(title_size * 1.32)
    for ln in title_lines:
        d.text((mx, y_cur), ln, font=f_title, fill=fg + (255,), anchor="la")
        y_cur += line_step

    # Short terra divider rule
    y_cur += int(height * 0.022)
    d.rectangle([(mx, y_cur), (mx + int(safe_w * 0.16), y_cur + 6)], fill=terra + (255,))
    y_cur += int(height * 0.036)

    # Subtitle
    if subtitle:
        sub_size = int(ref * 0.040)
        f_sub = load_font("sans", sub_size, "regular")
        sub_lines = wrap_cjk_lines(d, subtitle, f_sub, safe_w)
        while len(sub_lines) > 3 and sub_size > 24:
            sub_size -= 2
            f_sub = load_font("sans", sub_size, "regular")
            sub_lines = wrap_cjk_lines(d, subtitle, f_sub, safe_w)
        for ln in sub_lines:
            d.text((mx, y_cur), ln, font=f_sub, fill=muted + (255,), anchor="la")
            y_cur += int(sub_size * 1.42)

    # Footer bar
    foot_y = int(height * 0.90)
    d.line([(mx, foot_y - int(height * 0.025)), (width - mx, foot_y - int(height * 0.025))], fill=rule_col, width=2)
    if footer:
        f_foot = fit_single_line_font(d, footer, "sans", safe_w, int(ref * 0.030), 20, "regular")
        d.text((mx, foot_y), footer, font=f_foot, fill=muted + (255,), anchor="la")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_path), quality=94)


def cmd_cover(args: argparse.Namespace) -> dict[str, Any]:
    out_main = new_output(args.output)
    hero = args.hero.resolve() if args.hero else None
    if args.style == "cinema" and not hero:
        raise ValueError("`--style cinema` requires `--hero <image>`")

    written: list[str] = []
    targets = [(out_main, 1080, 1440)]
    if args.also_4x3:
        targets.append((out_main.with_name(out_main.stem + "_4x3" + out_main.suffix), 1440, 1080))
    if args.also_16x9:
        targets.append((out_main.with_name(out_main.stem + "_16x9" + out_main.suffix), 1920, 1080))

    # Reject the whole request if *any* target is already in use.
    targets = [(new_output(out_p), w, h) for out_p, w, h in targets]
    out_main.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="post_cover_", dir=out_main.parent) as td:
        staged = []
        for out_p, w, h in targets:
            stage = Path(td) / out_p.name
            if args.style == "cinema":
                assert hero is not None
                render_cover_cinema(hero, stage, args.masthead, args.title, args.subtitle, args.footer, w, h)
            else:
                render_cover_editorial(hero, stage, args.masthead, args.title, args.subtitle, args.footer, args.theme, w, h)
            staged.append((stage, out_p))
        # Never replace any destination; if a concurrent run takes a path, leave
        # earlier successfully written variants intact and report the failure.
        for stage, out_p in staged:
            publish_new(stage, out_p)
            written.append(str(out_p))
    return {"style": args.style, "theme": args.theme, "outputs": written}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_duck = sub.add_parser("duck", help="Fast O(N) sidechain ducking + EBU R128 loudness master")
    p_duck.add_argument("--bed", type=Path, required=True, help="Continuous BGM / score audio file")
    p_duck.add_argument("--voice", type=Path, required=True, help="Narration or dialogue bus audio file")
    p_duck.add_argument("--ambience", type=Path, default=None, help="Optional subtle ambient foley audio file")
    p_duck.add_argument("-o", "--out", type=Path, required=True, help="Output mastered WAV path")
    p_duck.add_argument("--voice-offset", type=float, default=0.0, help="Seconds before voice starts")
    p_duck.add_argument("--duration", type=float, default=None, help="Target total duration in seconds")
    p_duck.add_argument("--tail-pad", type=float, default=1.2, help="Tail pad after voice when duration omitted")
    p_duck.add_argument("--duck", type=float, default=0.28, help="BGM gain under speech (default: 0.28)")
    p_duck.add_argument("--idle", type=float, default=0.86, help="BGM gain during pauses (default: 0.86)")
    p_duck.add_argument("--bed-gain", type=float, default=0.90)
    p_duck.add_argument("--voice-gain", type=float, default=1.0)
    p_duck.add_argument("--ambience-gain", type=float, default=0.65)
    p_duck.add_argument("--fade-out", type=float, default=1.5)
    p_duck.add_argument("--lufs", type=float, default=-13.2, help="Target EBU R128 LUFS (default: -13.2)")
    p_duck.add_argument("--no-loop", action="store_true", help="Pad bed with silence instead of looping")
    p_duck.add_argument("--no-loudnorm", action="store_true", help="Skip ffmpeg EBU R128 loudnorm pass")

    p_qa = sub.add_parser("qa-sheet", help="Generate timestamped multi-panel QA contact sheet + loudness audit")
    p_qa.add_argument("video", type=Path, help="Input MP4 video")
    p_qa.add_argument("-o", "--output", type=Path, required=True, help="Output JPG path")
    p_qa.add_argument("--panels", type=int, default=25, help="Total frames to sample (default: 25)")
    p_qa.add_argument("--cols", type=int, default=5, help="Columns in grid (default: 5)")
    p_qa.add_argument("--tile-width", type=int, default=360, help="Width per tile in px (default: 360)")

    p_cov = sub.add_parser("cover", help="Generate unified 3:4 series cover (+ optional 4:3 / 16:9)")
    p_cov.add_argument("-o", "--output", type=Path, required=True, help="Primary 3:4 cover output path")
    p_cov.add_argument("--style", choices=["editorial", "cinema"], default="editorial")
    p_cov.add_argument("--theme", choices=["paper", "ink"], default="paper", help="Editorial palette theme")
    p_cov.add_argument("--hero", type=Path, default=None, help="Hero still image (required for cinema, optional for editorial)")
    p_cov.add_argument("--masthead", default="", help="Top series/column masthead or eyebrow tag")
    p_cov.add_argument("--title", required=True, help="Main episode title")
    p_cov.add_argument("--subtitle", default="", help="Author, angle, or key subtitle")
    p_cov.add_argument("--footer", default="", help="Bottom strip / attribution text")
    p_cov.add_argument("--also-4x3", action="store_true", help="Also write 1440x1080 4:3 cover")
    p_cov.add_argument("--also-16x9", action="store_true", help="Also write 1920x1080 16:9 cover")

    args = parser.parse_args()
    if args.cmd == "duck":
        res = cmd_duck(args)
    elif args.cmd == "qa-sheet":
        res = cmd_qa_sheet(args)
    else:
        res = cmd_cover(args)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        sys.exit(f"Error: {exc}")
