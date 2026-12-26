#!/usr/bin/env python3
"""Render packed Blender projects through the official Google Colab CLI."""
import argparse
import fcntl
from fractions import Fraction
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

WORKER = Path(__file__).with_name("blender_worker.py")
LOCAL_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
VERSION = "5.3.0"
ARCHIVE = f"blender-{VERSION}-linux-x64"
BLENDER_URLS = (
    "https://download.blender.org/release/Blender5.3/",
    "https://mirror.nju.edu.cn/blender/blender-release/Blender5.3/",
)
ARCHIVE_SHA256 = "dacb8264197a3f7fda6001285a5a506fc97ee943881261c2c3bd63c882f22e05"
RELEASE_RESERVE = 75


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n")
    tmp.replace(path)


def run(command, *, script=None, timeout=None):
    result = subprocess.run(
        [str(item) for item in command], input=script, text=True,
        stdin=subprocess.DEVNULL if script is None else None,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
    )
    if "Enter the authorization code" in result.stdout:
        raise RuntimeError("Google login required. Run the official 'colab usage' in your terminal.")
    if result.returncode:
        clean_output = re.sub(
            r"(colab-runtime-proxy-token=)[^&\s]+", r"\1[redacted]", result.stdout,
            flags=re.IGNORECASE,
        )
        raise RuntimeError(f"{Path(command[0]).name} exited {result.returncode}\n{clean_output[-3400:]}")
    return result.stdout


def frame_list(value):
    frames = set()
    for item in value.split(","):
        bounds = re.fullmatch(r"(-?\d+)(?::(-?\d+))?", item.strip())
        if not bounds:
            raise argparse.ArgumentTypeError("Use inclusive ranges such as 1:48 or a list such as 1,20,48")
        start = int(bounds[1])
        end = int(bounds[2] or bounds[1])
        if not -1048574 <= start <= end <= 1048574:
            raise argparse.ArgumentTypeError("Invalid Blender frame range")
        frames.update(range(start, end + 1))
    return sorted(frames)


def result_json(output):
    for line in reversed(output.splitlines()):
        if line.startswith("RENDER_JSON "):
            return json.loads(line.removeprefix("RENDER_JSON "))
    raise RuntimeError(f"Missing Blender result\n{output[-2600:]}")


def blender_command(executable, worker, scene, settings):
    argv = [str(executable), "-b", "--disable-autoexec", str(scene), "--python-exit-code", "7"]
    # Apply explicit, fixed overrides to this process after loading the scene.
    # Keep the worker byte-identical for existing frame manifests.
    overrides = []
    if settings.get("gpu_oidn"):
        overrides.extend([
            "scene.cycles.use_denoising = True",
            "scene.cycles.denoiser = 'OPENIMAGEDENOISE'",
            "scene.cycles.denoising_use_gpu = True",
            "assert scene.cycles.denoiser == 'OPENIMAGEDENOISE' and scene.cycles.denoising_use_gpu",
        ])
    if settings.get("persistent_data"):
        overrides.append("scene.render.use_persistent_data = True")
    if overrides:
        argv += ["--python-expr", "\n".join(["import bpy", "scene = bpy.context.scene", *overrides])]
    return argv + ["--python", str(worker), "--", json.dumps({**settings, "source": str(scene)})]


def wait_for_kernel(command, name, remaining):
    """Only a read-only probe can be replayed when a cold socket loses a reply."""
    for attempt in range(1, 4):
        seconds = min(48, remaining())
        if seconds < 1:
            raise RuntimeError("No time left for a kernel probe")
        try:
            response = run([command, "exec", "-s", name, "--timeout", str(min(42, int(seconds)))],
                           script="print('KERNEL_READY')", timeout=seconds)
            if "KERNEL_READY" in response.splitlines():
                return attempt
        except subprocess.TimeoutExpired:
            if attempt == 3:
                raise
        except RuntimeError as exc:
            if attempt == 3 or not re.search(r"timed out|timeout|kernel not ready|connection reset", str(exc), re.I):
                raise
        if attempt < 3:
            time.sleep(min(2, remaining()))
    raise RuntimeError("Colab kernel did not acknowledge the readiness probe")


def inspect_scene(blender, scene):
    if not scene.is_file() or scene.suffix.lower() != ".blend":
        raise RuntimeError("Select an existing .blend file")
    return result_json(run(blender_command(blender, WORKER, scene, {}), timeout=120))


def frame_name(frame):
    return f"frame-{frame:08d}.png"


def verified(directory, state, frames):
    for frame in frames:
        path = directory / frame_name(frame)
        expected = state["frames"].get(str(frame), {}).get("sha256")
        if not expected or not path.is_file() or digest(path) != expected:
            yield frame


def publish_frame(source, directory, state, frame, receipt):
    run(["ffmpeg", "-v", "error", "-xerror", "-i", source, "-frames:v", "1", "-f", "null", "-"])
    signature = digest(source)
    source.replace(directory / frame_name(frame))
    state["frames"][str(frame)] = {"sha256": signature, **receipt}
    save_json(directory / "render.json", state)
    print(f"Verified frame {frame}", flush=True)


def usage(command, timeout=35):
    output = run([command, "usage"], timeout=timeout)
    match = re.search(r"Current balance: ([0-9.]+) compute units\s+"
                      r"Usage rate: ([0-9.]+)/hr\s+Active assignments: (\d+)", output)
    if not match:
        raise RuntimeError("Colab did not report a parseable balance and rate")
    account = dict(balance=float(match[1]), rate=float(match[2]), active=int(match[3]))
    if not all(math.isfinite(value) for value in account.values()):
        raise RuntimeError("Non-finite Colab account reading")
    return account


def release(command, name, receipt_path, receipt):
    errors = []
    for _ in range(2):
        try:
            run([command, "stop", "-s", name], timeout=15)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            errors.append(str(error))
        try:
            receipt["after"] = usage(command, timeout=10)
            if receipt["after"]["active"] == 0 and receipt["after"]["rate"] == 0:
                sessions = run([command, "sessions"], timeout=10)
                if "No active sessions found on server." in sessions:
                    receipt["release_verified"] = True
                    break
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            errors.append(str(error))
    receipt["cleanup_errors"] = errors
    save_json(receipt_path, receipt)
    if not receipt["release_verified"]:
        command_text = shlex.join([str(command), "stop", "-s", name])
        raise RuntimeError(f"Release unverified. Check session {name} with {command_text}")


def cloud_render(args, scene, directory, state, missing, settings):
    command = args.colab
    receipt_path = directory / "colab.json"
    if receipt_path.exists():
        prior = json.loads(receipt_path.read_text())
        if not prior["release_verified"]:
            raise RuntimeError(f"An earlier release is unverified. Reconcile {receipt_path} with the release command.")
        save_json(directory / f"{prior['session']}.json", prior)
    before = usage(command)
    if before["active"] or before["rate"]:
        raise RuntimeError("Colab already reports active usage. The budget calculation requires a baseline of zero.")
    if before["balance"] < args.budget_cu + 0.01:
        raise RuntimeError("Insufficient Colab compute-unit balance")

    name = "codex-render-" + uuid.uuid4().hex[:12]
    receipt = {"session": name, "gpu": args.gpu, "requested_cu": args.budget_cu,
               "seconds": args.seconds, "before": before, "release_verified": False}
    save_json(receipt_path, receipt)
    started = time.monotonic()
    deadline = started + args.seconds

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= RELEASE_RESERVE:
            raise RuntimeError("Reached the configured limit and reserved time for release")
        return seconds - RELEASE_RESERVE

    def remote(script):
        seconds = remaining()
        return run([command, "exec", "-s", name, "--timeout", str(max(1, int(seconds)))],
                   script=script, timeout=seconds)

    root = Path("/content") / name
    remote_scene = root / "scene.blend"
    executable = root / ARCHIVE / "blender"
    worker = root / WORKER.name

    def upload(local_path, remote_path):
        run([command, "upload", "-s", name, local_path, remote_path], timeout=remaining())

    def download(remote_path, local_path):
        run([command, "download", "-s", name, remote_path, local_path], timeout=remaining())

    try:
        run([command, "new", "-s", name, "--gpu", args.gpu], timeout=min(remaining(), 90))
        active = usage(command, timeout=min(remaining(), 30))
        receipt["allocated"] = active
        save_json(receipt_path, receipt)
        if active["active"] != 1 or active["rate"] <= 0:
            raise RuntimeError("Could not confirm a single priced Colab allocation")
        deadline = min(deadline, started + args.budget_cu / (active["rate"] + 0.01) * 3600)
        receipt["kernel_ready_attempt"] = wait_for_kernel(command, name, remaining)
        save_json(receipt_path, receipt)
        gpu_output = remote(f"""
import pathlib, subprocess
gpu = subprocess.check_output(['nvidia-smi', '--query-gpu=name,memory.total,driver_version', '--format=csv,noheader'], text=True)
print(gpu)
devices = [line.split(',')[0].split() for line in gpu.splitlines() if line.strip()]
if not devices or any({args.gpu!r} not in device for device in devices):
    raise RuntimeError('Unexpected GPU assignment')
pathlib.Path({str(root)!r}).mkdir()
""")
        receipt["nvidia_smi"] = gpu_output.strip()[-2000:]
        save_json(receipt_path, receipt)
        run([command, "ls", "-s", name, root], timeout=min(remaining(), 20))
        print(f"{gpu_output.strip()}\nInstalling Blender {VERSION} in Colab", flush=True)
        remote(f"""
import hashlib, pathlib, subprocess, tarfile
root = pathlib.Path({str(root)!r})
archive = root / {f'{ARCHIVE}.tar.xz'!r}
for base in {BLENDER_URLS!r}:
    result = subprocess.run(['curl','-fsSL','--connect-timeout','12','--max-time','100',
                             '-o',str(archive),base + archive.name])
    if result.returncode == 0:
        with archive.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() == {ARCHIVE_SHA256!r}:
                break
else:
    raise RuntimeError('Could not download the pinned Blender archive')
with tarfile.open(archive) as package:
    package.extractall(root, filter='data')
""")
        # Colab 0.8.1 uses the Jupyter Contents API, so avoid a single large request.
        print("Uploading and verifying the packed scene", flush=True)
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            scratch = Path(scratch)
            part = scratch / "part.bin"
            with scene.open("rb") as input_file:
                for index, block in enumerate(iter(lambda: input_file.read(8 * 1024 * 1024), b"")):
                    part.write_bytes(block)
                    upload(part, root / f"part-{index:08d}.bin")
            upload(WORKER, worker)
            remote(f"""
import hashlib, pathlib, shutil
root = pathlib.Path({str(root)!r})
scene = root / 'scene.blend'
with scene.open('wb') as output:
    for part in sorted(root.glob('part-*.bin')):
        with part.open('rb') as source:
            shutil.copyfileobj(source, output)
        part.unlink()
with scene.open('rb') as source:
    if hashlib.file_digest(source, 'sha256').hexdigest() != {state["job"]["source_sha256"]!r}:
        raise RuntimeError('Scene transfer checksum mismatch')
with (root / {WORKER.name!r}).open('rb') as source:
    if hashlib.file_digest(source, 'sha256').hexdigest() != {state["job"]["worker_sha256"]!r}:
        raise RuntimeError('Worker transfer checksum mismatch')
""")
            for batch in itertools.batched(missing, args.batch):
                print(f"Rendering frames {batch[0]} to {batch[-1]}", flush=True)
                argv = blender_command(executable, worker, remote_scene, {
                    **settings, "frames": batch, "directory": str(root),
                })
                output = remote(f"""
import hashlib, json, pathlib, subprocess
result = subprocess.run({argv!r}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
if result.returncode:
    raise RuntimeError(result.stdout[-4500:])
print(next(line for line in result.stdout.splitlines() if line.startswith('RENDER_JSON ')))
hashes = {{}}
for filename in {[frame_name(frame) for frame in batch]!r}:
    with (pathlib.Path({str(root)!r}) / filename).open('rb') as stream:
        hashes[filename] = hashlib.file_digest(stream, 'sha256').hexdigest()
print('FRAME_HASHES ' + json.dumps(hashes))
""")
                details = result_json(output)
                if details["version"] != VERSION or details["backend"] != args.backend or not details.get("devices"):
                    raise RuntimeError("Unexpected Blender version or render device")
                hashes = json.loads(next(line for line in output.splitlines()
                                         if line.startswith("FRAME_HASHES ")).split(" ", 1)[1])
                for frame in batch:
                    filename = frame_name(frame)
                    target = scratch / filename
                    download(root / filename, target)
                    if digest(target) != hashes[filename]:
                        raise RuntimeError(f"Downloaded frame {frame} does not match Colab SHA-256")
                    publish_frame(target, directory, state, frame, {
                        "seconds": details["seconds"][str(frame)], "devices": details["devices"],
                        "colab_session": name,
                    })
                current = usage(command, timeout=min(remaining(), 30))
                receipt["latest"] = current
                save_json(receipt_path, receipt)
                if current["active"] != 1 or current["rate"] <= 0:
                    raise RuntimeError("Colab usage changed unexpectedly")
                deadline = min(deadline, started + args.budget_cu / (current["rate"] + 0.01) * 3600)
    finally:
        receipt["elapsed_seconds"] = round(time.monotonic() - started, 2)
        release(command, name, receipt_path, receipt)
    print(f"Verified release of {name}", flush=True)


def render(args):
    scene, directory = args.scene.resolve(), args.directory.resolve()
    info = inspect_scene(args.blender, scene)
    if args.mode == "cloud" and info["unpacked_paths"]:
        raise RuntimeError("Cloud render needs a self-contained scene. Pack or bake these dependencies first:\n"
                           + "\n".join(info["unpacked_paths"][:30]))
    if info["missing_paths"]:
        raise RuntimeError("Missing project dependencies:\n" + "\n".join(info["missing_paths"][:30]))
    if args.mode == "cloud" and tuple(map(int, info["version"].split(".")[:2])) > (5, 3):
        raise RuntimeError(f"Local Blender {info['version']} is newer than the pinned cloud Blender {VERSION}")
    settings = {"backend": args.backend, "scale": args.scale, "samples": args.samples,
                "gpu": args.gpu if args.mode == "cloud" else None}
    if args.mode == "cloud":
        for key in ("gpu_oidn", "persistent_data"):
            if getattr(args, key, False):
                settings[key] = True
    job = {"source_sha256": digest(scene), "worker_sha256": digest(WORKER),
           "blender": VERSION if args.mode == "cloud" else info["version"], **settings}
    state_file = directory / "render.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {
        "job": job, "fps": str(Fraction(info["fps"]) / Fraction(str(info["fps_base"])).limit_denominator(10000)),
        "frames": {},
    }
    if state["job"] != job:
        raise RuntimeError("This directory belongs to a different scene or render settings")
    missing = list(verified(directory, state, args.frames))
    print(f"{len(args.frames) - len(missing)} verified cached frames, {len(missing)} remaining", flush=True)
    if not missing:
        return
    if args.mode == "cloud":
        cloud_render(args, scene, directory, state, missing, settings)
        return
    for batch in itertools.batched(missing, args.batch):
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            details = result_json(run(blender_command(args.blender, WORKER, scene, {
                **settings, "frames": batch, "directory": scratch,
            })))
            for frame in batch:
                publish_frame(Path(scratch) / frame_name(frame), directory, state, frame, {
                    "seconds": details["seconds"][str(frame)], "devices": details.get("devices", ["CPU"]),
                })


def encode(args):
    directory = args.directory.resolve()
    state = json.loads((directory / "render.json").read_text())
    frames = args.frames
    if frames != list(range(frames[0], frames[-1] + 1)):
        raise RuntimeError("Video encoding requires a contiguous frame range")
    missing = list(verified(directory, state, frames))
    if missing:
        raise RuntimeError(f"Missing or damaged frames: {missing[:20]}")
    output = args.output.resolve()
    if output.suffix.lower() != ".mp4" or output.exists():
        raise RuntimeError("Choose a new .mp4 output")
    temporary = output.with_name(f".{output.stem}-{uuid.uuid4().hex[:8]}.mp4")
    command = ["ffmpeg", "-v", "error", "-xerror", "-n", "-framerate", state["fps"],
               "-start_number", str(frames[0]), "-i", directory / "frame-%08d.png"]
    if args.audio:
        command += ["-i", args.audio, "-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-c:a", "aac"]
    command += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-shortest", "-frames:v", str(len(frames)), "-movflags", "+faststart", temporary]
    try:
        run(command)
        count = run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                     "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", temporary]).strip()
        if count != str(len(frames)):
            raise RuntimeError(f"MP4 frame count is {count}, expected {len(frames)}")
        output.hardlink_to(temporary)
        print(output)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default=shutil.which("blender") or LOCAL_BLENDER)
    parser.add_argument("--colab", default=shutil.which("colab") or str(Path.home() / ".local/bin/colab"))
    commands = parser.add_subparsers(dest="mode", required=True)
    inspect = commands.add_parser("inspect")
    inspect.add_argument("scene", type=Path)
    commands.add_parser("usage")
    for name in ("cloud", "local"):
        action = commands.add_parser(name)
        action.add_argument("scene", type=Path)
        action.add_argument("directory", type=Path)
        action.add_argument("--frames", required=True, type=frame_list)
        action.add_argument("--scale", type=int, choices=range(1, 101), metavar="1..100")
        action.add_argument("--samples", type=int)
        action.add_argument("--batch", type=int, default=4)
        if name == "cloud":
            action.add_argument("--gpu", choices=("T4", "L4"), default="T4")
            action.add_argument("--backend", choices=("OPTIX", "CUDA"), default="OPTIX")
            action.add_argument("--gpu-oidn", action="store_true",
                                help="Enable OpenImageDenoise and request GPU denoising")
            action.add_argument("--persistent-data", action="store_true",
                                help="Cache scene data across frames within a Blender batch")
            action.add_argument("--budget-cu", type=float, required=True)
            action.add_argument("--seconds", type=int, required=True)
        else:
            action.add_argument("--backend", choices=("CPU", "METAL"), default="CPU")
    video = commands.add_parser("encode")
    video.add_argument("directory", type=Path)
    video.add_argument("output", type=Path)
    video.add_argument("--frames", type=frame_list, required=True)
    video.add_argument("--audio", type=Path)
    cleanup = commands.add_parser("release")
    cleanup.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.mode == "inspect":
        print(json.dumps(inspect_scene(args.blender, args.scene.resolve()), indent=2, ensure_ascii=False))
        return
    if args.mode == "usage":
        print(json.dumps(usage(args.colab), indent=2))
        return
    if args.mode in ("local", "cloud"):
        if args.batch < 1 or (args.samples is not None and args.samples < 1):
            parser.error("Batch and samples must be positive")
        if args.mode == "cloud" and (
            args.seconds <= RELEASE_RESERVE or not math.isfinite(args.budget_cu) or args.budget_cu <= 0
        ):
            parser.error("Use positive finite CU and a runtime limit exceeding 75 seconds")
        if not shutil.which("ffmpeg"):
            parser.error("FFmpeg is required to verify returned images")
        args.directory.mkdir(parents=True, exist_ok=True)

    with (args.directory / ".render.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.mode == "encode":
            encode(args)
        elif args.mode == "release":
            path = args.directory / "colab.json"
            receipt = json.loads(path.read_text())
            if not receipt["release_verified"]:
                release(args.colab, receipt["session"], path, receipt)
            print(f"Verified release of {receipt['session']}")
        else:
            render(args)


def terminate(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Interrupted")
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as error:
        sys.exit(str(error))
