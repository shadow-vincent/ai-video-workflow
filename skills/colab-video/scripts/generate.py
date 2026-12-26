#!/usr/bin/env python3
"""Colab CLI orchestration for compact, verified video and speech assets."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

from worker import graph_for

WORKER = Path(__file__).with_name("worker.py")
RELEASE_RESERVE = 90
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")
SESSION = re.compile(r"codex-video-[0-9a-f]{12}")
VOICE_PRESETS = ("Vivian", "Serena", "Uncle_Fu", "Dylan", "Eric", "Ryan", "Aiden", "Ono_Anna", "Sohee")
NEGATIVE = "cuts, morphing face, unexplained camera jumps, deformed hands, subtitles, watermarks"


def load_colab_common():
    candidates = [WORKER.resolve().parents[2] / "colab-render" / "scripts" / "render.py"]
    for path in candidates:
        if path.is_file():
            module_spec = importlib.util.spec_from_file_location("colab_render", path)
            module = importlib.util.module_from_spec(module_spec)
            module_spec.loader.exec_module(module)
            return module
    raise RuntimeError("The sibling skill colab-render is required for cloud runs")


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        if path.name.endswith(".take.json"):
            os.link(tmp, path)
        else:
            tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def publish(part, media):
    os.link(part, media)
    part.unlink()


def integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer between {low} and {high}")
    return value


def number(value, label, low, high):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{label} must be between {low} and {high}")
    return value


def media_stream(path, selector, frames=False):
    fields = "codec_name,width,height,nb_read_frames,r_frame_rate,duration,sample_rate"
    args = ["ffprobe", "-v", "error", "-select_streams", selector, "-show_entries", f"stream={fields}"]
    if frames:
        args += ["-count_frames"]
    report = subprocess.check_output([*args, "-of", "json", str(path)], text=True, timeout=120)
    streams = json.loads(report)["streams"]
    if not streams:
        raise ValueError(f"Missing media stream in {path}")
    return streams[0]


def input_media(directory, value, allowed, selector):
    if not isinstance(value, str) or not value:
        raise ValueError("Provide the input file path in the manifest")
    path = (directory / value).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in allowed:
        raise ValueError(f"Expected {allowed} source, received {path}")
    return path, media_stream(path, selector)


def content_id(path, config, files):
    state = {"request": config, "inputs": {slot: sha256(file) for slot, file in sorted(files.items())},
             "worker_sha256": sha256(path)}
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest(), state


def prepare(manifest):
    manifest = manifest.resolve(strict=True)
    content = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(content, dict) or set(content) != {"mode", "jobs"}:
        raise ValueError("Manifest needs 'mode' and 'jobs'")
    mode, rows = content["mode"], content["jobs"]
    if mode not in {"i2v", "s2v", "tts"} or not isinstance(rows, list) or not rows:
        raise ValueError("Use i2v, s2v or tts mode and include at least one job")
    used = set()
    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each job must be a JSON object")
        name = row.get("name")
        if not isinstance(name, str) or not NAME.fullmatch(name) or name.lower() in used:
            raise ValueError("Each job needs a unique ASCII name of at most 64 characters")
        used.add(name.lower())
        config = {"mode": mode, "name": name, "seed": integer(row.get("seed", 0), "seed", 0, 2**63-1)}
        files = {}
        if mode == "tts":
            allowed = {"text", "speaker", "direction", "language", "temperature", "max_new_tokens"}
            content = row.get("text")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("TTS needs dialogue text")
            if row.get("speaker") not in VOICE_PRESETS:
                raise ValueError(f"Choose a Qwen preset speaker from {VOICE_PRESETS}")
            for key, default in (("direction", ""), ("language", "Chinese")):
                if not isinstance(row.get(key, default), str):
                    raise ValueError(f"Expected a string for {key}")
                config[key] = row.get(key, default)
            config.update(text=content, speaker=row["speaker"],
                          temperature=number(row.get("temperature", .74), "temperature", .05, 2),
                          max_new_tokens=integer(row.get("max_new_tokens", 170), "max_new_tokens", 8, 2048))
        else:
            allowed = {"image", "end_image", "audio", "prompt", "negative", "width", "height",
                       "center", "frames", "steps"}
            for key, default in (("prompt", None), ("negative", NEGATIVE)):
                value = row.get(key, default)
                if not isinstance(value, str) or (key == "prompt" and not value.strip()):
                    raise ValueError(f"{key} must be prompt text")
                config[key] = value
            for key, default in (("width", 896), ("height", 544)):
                value = integer(row.get(key, default), key, 16, 2048)
                if value % 16:
                    raise ValueError(f"{key} must be divisible by 16")
                config[key] = value
            frames = integer(row.get("frames", 49), "frames", 5, 257)
            if frames % 4 != 1:
                raise ValueError("Wan frames must satisfy 4n+1")
            config.update(frames=frames, center=number(row.get("center", .5), "center", 0, 1))
            for key in ("image", "end_image"):
                if key == "end_image" and key not in row:
                    continue
                path, _ = input_media(manifest.parent, row.get(key), (".png", ".jpg", ".jpeg", ".webp"), "v:0")
                slot = key + path.suffix.lower()
                files[slot] = path
                config[key] = slot
            if mode == "i2v":
                if "audio" in row or row.get("steps", 4) != 4:
                    raise ValueError("I2V uses four LightX2V steps and no driving audio")
            else:
                if "end_image" in row:
                    raise ValueError("S2V takes one reference image")
                path, stream = input_media(manifest.parent, row.get("audio"), (".wav",), "a:0")
                length = float(stream["duration"])
                seconds = frames / 16
                if not seconds - 1/16 <= length <= seconds + 1:
                    raise ValueError("S2V WAV should match the intended shot duration, with up to 1 second of padding")
                files["audio.wav"] = path
                config.update(audio="audio.wav", steps=integer(row.get("steps", 5), "steps", 1, 24))
        unknown = row.keys() - allowed - {"name", "seed"}
        if unknown:
            raise ValueError(f"Unknown job keys: {sorted(unknown)}")
        fingerprint, inputs = content_id(WORKER, config, files)
        jobs.append((config, files, fingerprint, inputs))
    return mode, jobs


def pending_jobs(output, jobs):
    for config, files, fingerprint, inputs in jobs:
        extension = ".wav" if config["mode"] == "tts" else ".mp4"
        media = output / (config["name"] + extension)
        metadata = output / (config["name"] + ".take.json")
        if any(p.is_symlink() for p in (media, metadata)):
            raise ValueError(f"Symbolic links at owned output paths: {media.name}")
        if metadata.exists():
            saved = json.loads(metadata.read_text(encoding="utf-8"))
            if saved.get("job_fingerprint") != fingerprint:
                raise ValueError(f"Changed inputs for {media.name}. Use a new job name or output directory")
            if media.exists() and sha256(media) == saved["sha256"]:
                continue
            if not media.exists() and saved.get("awaiting_publish"):
                part = output / saved["awaiting_publish"]
                if part.name == saved["awaiting_publish"] and part.parent == output and part.is_file():
                    if part.is_symlink() or sha256(part) != saved["sha256"]:
                        raise ValueError(f"Interrupted publication payload differs: {part.name}")
                    yield config, files, fingerprint, inputs, media, metadata, part
                    continue
            raise ValueError(f"Output does not match its receipt: {media.name}")
        if media.exists():
            raise ValueError(f"Existing output has no verified receipt: {media.name}")
        yield config, files, fingerprint, inputs, media, metadata, None


def verify_media(path, config):
    spoken = config["mode"] == "tts"
    stream = media_stream(path, "a:0" if spoken else "v:0", frames=not spoken)
    if spoken:
        if stream["codec_name"] != "pcm_s16le" or float(stream["duration"]) <= 0:
            raise RuntimeError("Invalid WAV payload")
    elif (stream["width"], stream["height"], int(stream["nb_read_frames"]), stream["r_frame_rate"]) != (
            config["width"], config["height"], config["frames"], "16/1"):
        raise RuntimeError(f"Returned video differs from request: {stream}")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path),
                    "-f", "null", "-"], timeout=120, check=True)
    return stream


@contextmanager
def workspace_lock(directory):
    lock = directory / ".colab-video.lock"
    fd = lock.open("a")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        fd.close()


def reconcile(common, cli, path, receipt):
    name = receipt["session"]
    if not SESSION.fullmatch(name) or path.stem != name:
        raise ValueError("Receipt does not belong to a Colab Video session")
    if receipt.get("release_verified"):
        return
    errors = []
    for _ in range(2):
        try:
            common.run([cli, "stop", "-s", name], timeout=15)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            errors.append(str(error)[-400:])
        try:
            listing = common.run([cli, "sessions"], timeout=12)
            after = common.usage(cli, timeout=12)
            receipt["after"] = after
            no_sessions = "No active sessions found on server." in listing
            if no_sessions and not after["active"] and not after["rate"]:
                receipt["release_verified"] = True
                break
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            errors.append(str(error)[-400:])
    receipt["release_errors"] = errors
    write_json(path, receipt)
    if not receipt["release_verified"]:
        raise RuntimeError(f"Release of {name} unverified. Use release with {path}")


def budget_remaining(ledger, cap):
    spent = 0
    for path in sorted(ledger.glob("codex-video-*.json")):
        receipt = json.loads(path.read_text(encoding="utf-8"))
        if not receipt.get("release_verified"):
            raise RuntimeError(f"Resolve the previous session first with release {path}")
        spent += receipt.get("estimated_cu", receipt["reserved_cu"])
    if not math.isfinite(spent) or spent < 0:
        raise ValueError("Invalid budget receipt")
    return cap - spent


def run_cloud(args, mode, jobs):
    common = load_colab_common()
    cli = args.colab
    out = args.output.resolve()
    ledger = out / "receipts"
    ledger.mkdir(exist_ok=True)
    cap = budget_remaining(ledger, args.budget_cu)
    before = common.usage(cli)
    if before["active"] or before["rate"]:
        raise RuntimeError("Colab reports an active assignment. Wait or use another project slot after it ends")
    cap = min(cap, before["balance"])
    max_duration = min(args.seconds, math.floor(cap * 3600 / args.rate_ceiling))
    if max_duration <= RELEASE_RESERVE + 10:
        raise RuntimeError("Insufficient time within the remaining CU and requested rate ceiling")
    name = "codex-video-" + uuid.uuid4().hex[:12]
    remote = "/content/" + name
    receipt_path = ledger / (name + ".json")
    receipt = dict(session=name, mode=mode, before=before, requested_gpu=args.gpu, reserved_cu=cap,
                   rate_ceiling=args.rate_ceiling, seconds=max_duration, release_verified=False, assets={})
    write_json(receipt_path, receipt)
    started = time.monotonic()
    deadline = started + max_duration

    def remaining():
        seconds = deadline - time.monotonic() - RELEASE_RESERVE
        if seconds < 1:
            raise RuntimeError("Reached the run limit, reserving time to release the Colab instance")
        return seconds

    def remote_python(code):
        seconds = remaining()
        return common.run([cli, "exec", "-s", name, "--timeout", str(round(seconds, 2))], script=code, timeout=seconds)

    def worker(action, folder=None):
        jobs_args = [action, remote, mode] + ([folder] if folder else [])
        code = (
            "import subprocess, sys\n"
            f"result = subprocess.run([sys.executable, '-u', {remote + '/worker.py'!r}] + {jobs_args!r}, "
            "stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)\n"
            "print(result.stdout[-5600:])\n"
            "print('WORKER_EXIT', result.returncode)\n"
        )
        reply = remote_python(code)
        if "WORKER_EXIT 0" not in reply.splitlines():
            raise RuntimeError(reply[-6000:])
        return reply

    def transfer(action, source, target):
        for attempt in range(2):
            try:
                return common.run([cli, action, "-s", name, source, target], timeout=remaining())
            except (RuntimeError, subprocess.TimeoutExpired):
                if attempt:
                    raise

    try:
        print(f"Allocating {name} ({args.gpu}), up to {max_duration} seconds", flush=True)
        common.run([cli, "new", "-s", name, "--gpu", args.gpu], timeout=min(remaining(), 120))
        rate = common.usage(cli, timeout=min(30, remaining()))
        receipt["allocated"] = rate
        write_json(receipt_path, receipt)
        if rate["active"] != 1 or not 0 < rate["rate"] <= args.rate_ceiling:
            raise RuntimeError("Actual allocation or rate fell outside the configured bound")
        common.wait_for_kernel(cli, name, remaining)
        probe = remote_python(
            "from pathlib import Path\nimport subprocess\n"
            "print('GPU_RESULT', subprocess.check_output(['nvidia-smi', '--query-gpu=name,memory.total', "
            "'--format=csv,noheader'], text=True).strip())\n"
            f"Path({remote + '/jobs'!r}).mkdir(parents=True)\n"
        )
        match = re.search(r"^GPU_RESULT (.+)$", probe, re.M)
        if not match or not re.search(rf"\b{args.gpu}\b", match.group(1).split(",")[0]):
            raise RuntimeError(f"Unexpected GPU result: {probe[-500:]}")
        receipt["gpu"] = match.group(1)
        print(receipt["gpu"], flush=True)
        transfer("upload", WORKER, remote + "/worker.py")
        setup = worker("setup")
        if "SETUP_OK" not in setup.splitlines():
            raise RuntimeError("The remote setup did not complete")
        receipt["model_setup"] = [
            line for line in setup.splitlines() if line.startswith(("MODEL ", "COMFY_REVISION "))
        ]
        write_json(receipt_path, receipt)

        with tempfile.TemporaryDirectory(prefix="colab-video-", dir=out) as tmp:
            bundle = Path(tmp) / "job.zip"
            for config, files, fingerprint, inputs, media, metadata, _ in jobs:
                print(f"Generating {config['name']}", flush=True)
                with zipfile.ZipFile(bundle, "w") as z:
                    z.writestr("job.json", json.dumps(config, ensure_ascii=False))
                    for slot, file in files.items():
                        z.write(file, slot)
                with zipfile.ZipFile(bundle) as z:
                    for slot, expected in inputs["inputs"].items():
                        with z.open(slot) as payload:
                            if hashlib.file_digest(payload, "sha256").hexdigest() != expected:
                                raise ValueError(f"Input changed after preflight: {slot}")
                folder = remote + "/jobs/" + config["name"]
                transfer("upload", bundle, folder + ".zip")
                remote_python(f"from zipfile import ZipFile\nZipFile({folder + '.zip'!r}).extractall({folder!r})")
                reply = worker("render", folder)
                match = re.search(r"^RESULT_SHA256 ([0-9a-f]{64})$", reply, re.M)
                if not match:
                    raise RuntimeError(f"No verifiable output for {config['name']}")
                part = out / ("." + media.name + "." + name + media.suffix)
                transfer("download", folder + "/result" + media.suffix, part)
                digest = sha256(part)
                if digest != match.group(1):
                    raise RuntimeError(f"Remote digest did not match local output for {media.name}")
                stream = verify_media(part, config)
                job_record = dict(
                    **inputs, session=name, job_fingerprint=fingerprint, sha256=digest, stream=stream,
                    source_paths={slot: str(source) for slot, source in files.items()},
                    awaiting_publish=part.name,
                )
                write_json(metadata, job_record)
                publish(part, media)
                receipt["assets"][media.name] = digest
                write_json(receipt_path, receipt)
    finally:
        try:
            reconcile(common, cli, receipt_path, receipt)
        finally:
            receipt["elapsed_seconds"] = round(time.monotonic() - started, 3)
            if receipt.get("release_verified"):
                active = receipt.get("allocated", {})
                known_rate = active.get("rate") if active.get("active") == 1 else None
                receipt["estimate_basis"] = "reported_rate" if known_rate else "conservative_rate_ceiling"
                receipt["estimated_cu"] = receipt["elapsed_seconds"] * (known_rate or args.rate_ceiling) / 3600
            write_json(receipt_path, receipt)
            print(json.dumps(receipt, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--colab", default=shutil.which("colab") or str(Path.home() / ".local/bin/colab"))
    commands = parser.add_subparsers(dest="action", required=True)
    preflight = commands.add_parser("preflight", help="Validate a manifest and existing files without Colab")
    run = commands.add_parser("run", help="Allocate one Colab GPU within the approved project budget")
    for command in (preflight, run):
        command.add_argument("manifest", type=Path)
        command.add_argument("output", type=Path)
    run.add_argument("--gpu", choices=["T4", "L4", "A100"], required=True)
    run.add_argument("--budget-cu", type=float, required=True)
    run.add_argument("--rate-ceiling", type=float, required=True)
    run.add_argument("--seconds", type=int, required=True)
    release = commands.add_parser("release", help="Reconcile release of the named owned session only")
    release.add_argument("receipt", type=Path)
    sample = commands.add_parser("sample", help="Print an example JSON manifest")
    sample.add_argument("mode", choices=["i2v", "s2v", "tts"])
    cmd = parser.parse_args()

    if cmd.action == "sample":
        if cmd.mode == "tts":
            job = dict(name="rice_01", text="再盛一点吧。你刚下车，肯定没吃好。", speaker="Serena",
                       direction="语气克制，第一句后留一拍", seed=643)
        else:
            job = dict(name="rice_01", image="reference.png", prompt="The mother glances down and speaks softly.",
                       width=896, height=544, frames=49, seed=74421)
            if cmd.mode == "s2v":
                job["audio"] = "drive.wav"
        print(json.dumps(dict(mode=cmd.mode, jobs=[job]), ensure_ascii=False, indent=2))
        return
    if cmd.action == "release":
        receipt_path = cmd.receipt.resolve(strict=True)
        with workspace_lock(receipt_path.parent.parent):
            reconcile(load_colab_common(), cmd.colab, receipt_path, json.loads(receipt_path.read_text()))
        print(f"Verified release: {receipt_path.name}")
        return

    for command in ("ffmpeg", "ffprobe"):
        if not shutil.which(command):
            raise RuntimeError(f"Missing media tool {command}")
    mode, jobs = prepare(cmd.manifest)
    out = cmd.output.resolve()
    pending = list(pending_jobs(out, jobs))
    if cmd.action == "preflight":
        volume = next(parent for parent in (out, *out.parents) if parent.is_dir())
        free_gib = round(shutil.disk_usage(volume).free / (1024 ** 3), 2)
        advice = ("defer_large_local_renders" if free_gib < 60 else
                  "work_in_batches" if free_gib < 100 else
                  "watch_growth" if free_gib <= 150 else "normal")
        graphs = {cfg["name"]: [node["class_type"] for node in graph_for(cfg).values()]
                  for cfg, *_ in jobs if cfg["mode"] != "tts"}
        print(json.dumps(dict(mode=mode, jobs=len(jobs), pending=[job[0]["name"] for job in pending],
                              input_bytes=sum(path.stat().st_size for _, files, _, _ in jobs for path in files.values()),
                              nodes=graphs, output=str(out), available_gib=free_gib,
                              local_storage_advice=advice), ensure_ascii=False, indent=2))
        return
    number(cmd.budget_cu, "budget CU", .01, 1000000)
    number(cmd.rate_ceiling, "hourly CU rate", .01, 1000000)
    integer(cmd.seconds, "seconds", RELEASE_RESERVE + 11, 86400)
    if not pending:
        print("All requested takes are already present and verified")
        return
    out.mkdir(parents=True, exist_ok=True)
    with workspace_lock(out):
        pending = list(pending_jobs(out, jobs))
        for config, _, _, _, media, _, part in pending:
            if part:
                verify_media(part, config)
                publish(part, media)
        pending = [job for job in pending if job[-1] is None]
        if pending:
            # Serialize the idle check and allocation across all projects using this installation.
            with WORKER.open("rb") as gate:
                try:
                    fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as error:
                    raise RuntimeError("Another Colab Video run is active on this host") from error
                run_cloud(cmd, mode, pending)


def terminate(_signal, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Interrupted")
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        sys.exit(str(error))
