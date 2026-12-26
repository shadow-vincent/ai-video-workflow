---
name: colab-render
description: Use local Blender preview and budgeted Colab GPU rendering of packed Blender scenes with frame checks and release receipts. Use only with available authorized Google Colab CLI.
---

# Colab rendering

This script targets the author's historical Blender 5.3.0 Linux + Colab CLI 0.8.1 route; Python 3.12+, Blender and FFmpeg/FFprobe are required. Verify current versions and download availability. Cloud runtime, drivers, features and rates can change. The script supports local preview on CPU/METAL and cloud T4/L4. No paid run is automatically authorized.

- Inspect a packed working copy. Confirm active scene/camera, missing textures, libraries, frame range, requested renderer and dimensions. The worker disables automatic embedded Python; projects depending on embedded scripts or compositor exports need an adapted copy and actual verification.
- Benchmark local representative frames; include remote startup, transfer, render and release. Confirm available account and budget through the official CLI. No new allocation if previous release is unconfirmed. Do not read or paste login tokens.
- Use explicit cumulative CU and seconds limits. Keep worker, source digest and settings stable for resume in the same directory. If changing them, choose a new output folder. Inspect the returned frame hashes, contiguous range and frame count.
- Stop only the named job created by this project, verify release; separate estimated CU, balance change, and billed amounts.

Run from this skill directory. Supply real paths and choose frame range and limits from the brief:

```sh
python3 scripts/render.py inspect film.blend
python3 scripts/render.py local film.blend preview --frames 1,24 --scale 35 --samples 2
python3 scripts/render.py usage
# only after explicit authorization; replace placeholders with approved values:
python3 scripts/render.py cloud packed.blend final --frames 1:48 --gpu T4 --backend OPTIX --scale 100 --samples 64 --budget-cu APPROVED_CU --seconds APPROVED_SECONDS
python3 scripts/render.py encode final new-output.mp4 --frames 1:48
```

Use `--blender` or `--colab` before the command when installed elsewhere. Local inspection and encode require no cloud budget. For interruptions use `release` with the actual run directory, and consult prior receipt; do not start another job to "check". Read `--help` before using the script. The public release does not promise a new Colab job will succeed on future provider versions.

## Renderer and appended assets

The bundled `blender_worker.py` explicitly sets **Cycles** for both the local and cloud render commands. The historical three-frame EEVEE comparison in the case notes was a separate timing experiment, not the exact bundled Cycles worker. Do not compare those numbers as Cycles performance.

When local appended meshes, curves or collections retain obsolete provenance paths, and only after confirming that there are no linked libraries or genuine missing external dependencies, create a separate packed upload copy:

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 source.blend -P scripts/prepare_appended.py -- new-upload.blend
python3 scripts/render.py inspect new-upload.blend
```

Run from this Skill directory. Existing files are protected. This helper does not repair genuinely missing textures, linked libraries, simulations or overrides; it rejects those conditions. Reopen the copy and compare camera, scene membership, animation and representative local pixels before cloud dispatch. It is a narrow helper, not an unconditional cleanup step.

If Blender is not on PATH, pass `--blender /path/to/blender`. The automatic fallback is the standard macOS install path, not a universal Linux/Windows installation. The current budget/release contract requires zero active usage at baseline and zero active usage after release. A separately started Colab task can prevent confirmation even when the named session stopped; do not stop unrelated sessions. Record unresolved release and inspect accounts/session lists manually.
