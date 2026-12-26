#!/usr/bin/env python3
"""Check or assemble Flow clips with FFmpeg and FFprobe."""
import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def execute(args, capture=False):
    return subprocess.run([str(arg) for arg in args], check=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE if capture else None, text=capture)


def probe(path):
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    result = execute(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path], True)
    return json.loads(result.stdout)


def stream(info, kind):
    return next((s for s in info["streams"] if s["codec_type"] == kind
                 and not s.get("disposition", {}).get("attached_pic")), None)


def video_duration(info, video):
    length = float(video.get("duration") or info["format"]["duration"])
    if not math.isfinite(length) or length <= 0:
        raise ValueError("Input video needs a finite positive duration")
    return length


def inspect(path, decode):
    info = probe(path)
    video, audio = stream(info, "video"), stream(info, "audio")
    if not video:
        raise ValueError("No video stream")
    if decode:
        execute(["ffmpeg", "-v", "error", "-xerror", "-i", path,
                 "-map", "0:V:0", "-map", "0:a:0?", "-f", "null", "-"])
    with path.open("rb") as handle:
        sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"file": str(path), "seconds": video_duration(info, video),
            "width": video["width"], "height": video["height"], "fps": video["avg_frame_rate"],
            "video_codec": video["codec_name"], "audio_codec": audio["codec_name"] if audio else None,
            "audio_profile": audio.get("profile") if audio else None,
            "bytes": path.stat().st_size, "sha256": sha256, "full_decode_checked": decode}


def scale_filter(width, height, crop_fill):
    if crop_fill:
        return f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    return (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")


def join_xfade_chunk(seg_paths, seg_durs, xfade_durs, fps, include_audio, out_mp4):
    if len(seg_paths) == 1:
        shutil.copyfile(seg_paths[0], out_mp4)
        return seg_durs[0]
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y"]
    for p in seg_paths:
        cmd += ["-i", p]
    fc = []
    cur_v = "[0:v]"
    cur_a = "[0:a]"
    cur_len = seg_durs[0]
    for i in range(1, len(seg_paths)):
        xd = xfade_durs[i - 1]
        nxt_v = f"[v{i}]"
        nxt_a = f"[a{i}]"
        if xd <= 0.02:
            fc.append(f"{cur_v}[{i}:v]concat=n=2:v=1:a=0{nxt_v}")
            if include_audio:
                fc.append(f"{cur_a}[{i}:a]concat=n=2:v=0:a=1{nxt_a}")
            cur_len += seg_durs[i]
        else:
            max_xd = max(0.03, min(cur_len, seg_durs[i]) - 0.04)
            eff_xd = min(xd, max_xd)
            off = max(0.0, cur_len - eff_xd)
            fc.append(f"{cur_v}[{i}:v]xfade=transition=fade:duration={eff_xd:.4f}:offset={off:.4f}{nxt_v}")
            if include_audio:
                fc.append(f"{cur_a}[{i}:a]acrossfade=d={eff_xd:.4f}:c1=tri:c2=tri{nxt_a}")
            cur_len = off + seg_durs[i]
        cur_v, cur_a = nxt_v, nxt_a

    cmd += ["-filter_complex", ";".join(fc), "-map", cur_v]
    if include_audio:
        cmd += ["-map", cur_a, "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
    else:
        cmd += ["-an"]
    cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(fps), out_mp4]
    execute(cmd)
    return cur_len


def assemble_hierarchical_xfade(clips, manifest_dir, width, height, fps, crop_fill, xfade_durs, args, output):
    include_clip_audio = not args.audio
    sf = scale_filter(width, height, crop_fill)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        tmp = Path(directory)
        seg_paths, seg_durs = [], []
        for idx, clip in enumerate(clips):
            path = (manifest_dir / clip["file"]).resolve()
            info = probe(path)
            video = stream(info, "video")
            if video is None:
                raise ValueError(f"No video stream in {path}")
            source_seconds = video_duration(info, video)
            start, stop = float(clip.get("in", 0)), float(clip.get("out", source_seconds))
            if not 0 <= start < stop <= source_seconds + 0.0005:
                raise ValueError(f"Invalid cut for {path}. Source duration is {source_seconds:.3f} seconds")
            frames = round((stop - start) * fps)
            if frames < 1:
                raise ValueError(f"Cut for {path} is shorter than an output frame")
            seconds = float(Fraction(frames, 1) / fps)
            seg_out = tmp / f"seg_{idx:03d}.mkv"
            vf = (f"[0:V:0]fps={fps},{sf},setsar=1,format=yuv420p,"
                  f"tpad=stop=2:stop_mode=clone,trim=end_frame={frames},setpts=PTS-STARTPTS[v]")
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-ss", f"{start:.9f}", "-i", path]
            if include_clip_audio:
                if stream(info, "audio"):
                    af = f"[0:a:0]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={seconds:.9f},asetpts=PTS-STARTPTS[a]"
                else:
                    af = f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.9f},asetpts=PTS-STARTPTS[a]"
                cmd += ["-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
                        "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
            else:
                cmd += ["-filter_complex", vf, "-map", "[v]", "-an"]
            cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", seg_out]
            execute(cmd)
            seg_paths.append(seg_out)
            seg_durs.append(seconds)

        cur_paths, cur_durs, cur_xf = seg_paths, seg_durs, list(xfade_durs)
        lvl = 0
        while len(cur_paths) > 5:
            nxt_paths, nxt_durs, nxt_xf = [], [], []
            for grp, i in enumerate(range(0, len(cur_paths), 5)):
                j = min(len(cur_paths), i + 5)
                chunk_out = tmp / f"xf_l{lvl}_g{grp}.mkv"
                d = join_xfade_chunk(cur_paths[i:j], cur_durs[i:j], cur_xf[i:j - 1], fps, include_clip_audio, chunk_out)
                nxt_paths.append(chunk_out)
                nxt_durs.append(d)
                if j < len(cur_paths):
                    nxt_xf.append(cur_xf[j - 1])
            cur_paths, cur_durs, cur_xf = nxt_paths, nxt_durs, nxt_xf
            lvl += 1

        joined = tmp / "joined.mkv"
        total_dur = join_xfade_chunk(cur_paths, cur_durs, cur_xf, fps, include_clip_audio, joined)

        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-i", joined]
        audio_input_idx = 0
        next_idx = 1
        if args.audio:
            if not stream(probe(args.audio), "audio"):
                raise ValueError("The mix file needs an audio stream")
            cmd += ["-i", args.audio]
            audio_input_idx = next_idx
            next_idx += 1
        sub_input_idx = None
        if args.subtitles:
            if not args.subtitles.is_file():
                raise ValueError("Subtitle file does not exist")
            cmd += ["-i", args.subtitles]
            sub_input_idx = next_idx

        af_chain = [f"[{audio_input_idx}:a:0]aresample=48000,aformat=channel_layouts=stereo",
                    f"apad,atrim=duration={total_dur:.9f},asetpts=PTS-STARTPTS"]
        if args.lufs is not None:
            af_chain.append(f"loudnorm=I={args.lufs:.1f}:TP=-1.0:LRA=8.0:linear=false")
        fc_audio = ",".join(af_chain) + "[aout]"

        temp = tmp / "cut.mp4"
        cmd += ["-filter_complex", fc_audio, "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1",
                "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(fps),
                "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-t", f"{total_dur:.9f}", "-movflags", "+faststart"]
        if sub_input_idx is not None:
            cmd += ["-map", f"{sub_input_idx}:s:0", "-c:s", "mov_text"]
        execute([*cmd, temp])
        result = inspect(temp, True)
        if (result["width"], result["height"]) != (width, height):
            raise ValueError(f"Output resolution check failed: got {result['width']}x{result['height']}")
        if args.subtitles and not stream(probe(temp), "subtitle"):
            raise ValueError("The exported MP4 has no subtitle track")
        output.hardlink_to(temp)
    result.update(file=str(output), xfade_enabled=True)
    return result


def assemble(args):
    manifest = args.manifest.resolve()
    spec = json.loads(manifest.read_text())
    clips = spec["clips"]
    if not clips:
        raise ValueError("The cut list is empty")
    width, height = spec["width"], spec["height"]
    if not all(type(x) is int and x >= 2 and x % 2 == 0 for x in (width, height)):
        raise ValueError("Canvas dimensions must be positive even integers")
    fps = Fraction(str(spec["fps"]))
    if not 0 < fps <= 120:
        raise ValueError("Output frame rate must be greater than 0 and at most 120")
    output = args.output.resolve()
    if output.suffix.lower() != ".mp4" or output.exists():
        raise ValueError("Choose a new .mp4 output")

    crop_fill = args.crop_fill or spec.get("fit") == "crop"
    default_xf = float(spec.get("xfade", 0.0))
    xfade_durs = [float(clip.get("xfade_after", default_xf)) for clip in clips[:-1]]
    if any(x > 0.02 for x in xfade_durs):
        return assemble_hierarchical_xfade(clips, manifest.parent, width, height, fps, crop_fill, xfade_durs, args, output)

    sf = scale_filter(width, height, crop_fill)
    command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
    filters, order = [], []
    expected_frames = 0
    for index, clip in enumerate(clips):
        path = (manifest.parent / clip["file"]).resolve()
        info = probe(path)
        video = stream(info, "video")
        if video is None:
            raise ValueError(f"No video stream in {path}")
        source_seconds = video_duration(info, video)
        start, stop = float(clip.get("in", 0)), float(clip.get("out", source_seconds))
        if not 0 <= start < stop <= source_seconds + 0.0005:
            raise ValueError(f"Invalid cut for {path}. Source duration is {source_seconds:.3f} seconds")
        frames = round((stop - start) * fps)
        if frames < 1:
            raise ValueError(f"Cut for {path} is shorter than an output frame")
        expected_frames += frames
        seconds = float(Fraction(frames, 1) / fps)
        command += ["-ss", f"{start:.9f}", "-i", path]
        filters.append(
            f"[{index}:V:0]fps={fps},{sf},setsar=1,format=yuv420p,"
            f"tpad=stop=2:stop_mode=clone,trim=end_frame={frames},setpts=PTS-STARTPTS[v{index}]"
        )
        order.append(f"[v{index}]")
        if not args.audio:
            if stream(info, "audio"):
                audio = f"[{index}:a:0]aresample=48000,aformat=channel_layouts=stereo,apad"
            else:
                audio = "anullsrc=r=48000:cl=stereo"
            filters.append(f"{audio},atrim=duration={seconds:.9f},asetpts=PTS-STARTPTS[a{index}]")
            order.append(f"[a{index}]")

    audio_output = "[clips_audio]" if not args.audio else ""
    filters.append(f"{''.join(order)}concat=n={len(clips)}:v=1:a={int(not args.audio)}[video]{audio_output}")
    duration = float(Fraction(expected_frames, 1) / fps)
    input_count = len(clips)
    if args.audio:
        if not stream(probe(args.audio), "audio"):
            raise ValueError("The mix file needs an audio stream")
        command += ["-i", args.audio]
        filters.append(f"[{input_count}:a:0]aresample=48000,aformat=channel_layouts=stereo,"
                       f"apad,atrim=duration={duration:.9f},asetpts=PTS-STARTPTS[mix]")
        audio_output = "[mix]"
        input_count += 1
    if args.lufs is not None:
        filters.append(f"{audio_output}loudnorm=I={args.lufs:.1f}:TP=-1.0:LRA=8.0:linear=false[a_norm]")
        audio_output = "[a_norm]"
    if args.subtitles:
        if not args.subtitles.is_file():
            raise ValueError("Subtitle file does not exist")
        command += ["-i", args.subtitles]
    command += ["-filter_complex", ";".join(filters), "-map", "[video]", "-map", audio_output,
                "-c:v", "libx264", "-profile:v", "high", "-level:v", "4.1",
                "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-t", f"{duration:.9f}", "-movflags", "+faststart"]
    if args.subtitles:
        command += ["-map", f"{input_count}:s:0", "-c:s", "mov_text"]

    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        temp = Path(directory) / "cut.mp4"
        execute([*command, temp])
        result = inspect(temp, True)
        actual = int(execute(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "V:0",
                              "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", temp], True).stdout.strip())
        if actual != expected_frames or (result["width"], result["height"]) != (width, height):
            raise ValueError(f"Output check failed. Decoded {actual} of {expected_frames} intended frames")
        if args.subtitles and not stream(probe(temp), "subtitle"):
            raise ValueError("The exported MP4 has no subtitle track")
        output.hardlink_to(temp)
    result.update(file=str(output), verified_frames=actual)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="task", required=True)
    check = commands.add_parser("inspect")
    check.add_argument("path", type=Path)
    check.add_argument("--decode", action="store_true")
    edit = commands.add_parser("assemble")
    edit.add_argument("manifest", type=Path)
    edit.add_argument("output", type=Path)
    edit.add_argument("--audio", type=Path)
    edit.add_argument("--subtitles", type=Path)
    edit.add_argument("--crop-fill", action="store_true", help="Center-fill crop (e.g. 16:9 -> 4:3) instead of letterbox fit")
    edit.add_argument("--lufs", type=float, default=None, help="Optional EBU R128 integrated loudness target (e.g. -13.2)")
    args = parser.parse_args()
    result = inspect(args.path.resolve(), args.decode) if args.task == "inspect" else assemble(args)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
