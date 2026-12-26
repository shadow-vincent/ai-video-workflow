# Public starter release verification

Checked on Mac using Python 3.14, FFmpeg/FFprobe and Blender installed locally on 2026-12-26.

- All Python files parsed; eight Skill folders copied to a temporary discovery directory and collision refusal verified.
- A two-second synthetic edit passed exact 48-frame H.264 export, full decoding, dimensions and file-hash verification. No generated music or external assets were used.
- Sample I2V, S2V and TTS manifests passed local preflight. Media inputs were synthetic and audio silent; no model was invoked.
- Render CLI help, clean Blender scene inspection, and an 80×45 one-sample local Cycles frame passed. A separate four-panel QA contact sheet was created. A default Blender startup scene had an unresolved bundled brush-library reference; the test created a clean scene rather than bypassing dependency checks.
- No new paid generation, Colab boot, Flow credits, plugin-specific UI workflow, cross-platform Windows test, fresh Antigravity/Codex load, or audience blind test was conducted against this release.

Reproduce checks:

```sh
python3 tests/smoke_test.py
# Optional if Blender is on PATH and NumPy/Pillow are installed:
python3 tests/blender_post_smoke.py
```

The sample validates mechanics and portable local execution, not cinematic quality, future cloud compatibility or a customer outcome. The real practice examples are historical project observations documented separately.

## v0.2.0 — first-run experience and no-clobber checks

Re-tested the retained-output smoke test; it now saves the two-shot media and report to a fresh `outputs/smoke/run-*/` folder. The consulting animation is separate from that technical smoke test. Both English and Chinese versions were rendered locally, decoded, verified at 1280×720 / 24 fps / 240 frames, and the start/end states visually reviewed. Both use the same fictional inputs and no audio. The two MP4s are release assets, not model output.

The optional `python3 tests/post_output_smoke.py` check creates a new silent WAV and cover, confirms repeat runs do not alter hashes, rejects existing source files, pre-existing derived cover variants, QA output collisions and dangling symlinks. The Blender and contact-sheet smoke test was rerun.

Clarified that the packaged Blender worker forces Cycles; its historical EEVEE timing comparison was separate. Documented the appended-provenance helper (documentation only; no new append-helper test) and the zero-active-session budget/release restriction. Added fallback routes. ComfyUI pinning and general Mandarin S2V performance remain future cloud-validation work; no cloud run was performed in this revision.
