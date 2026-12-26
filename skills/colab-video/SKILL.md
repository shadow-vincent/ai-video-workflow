---
name: colab-video
description: Prepare validated Wan image-to-video and speech-to-video shot manifests and Qwen3-TTS auditions, then run an explicitly budgeted Colab job if available. Use for reference-image motion, first/last-frame control and Mandarin performance tests.
---

# Colab video generation

Requires the sibling [colab-render](../colab-render/SKILL.md) for shared CLI connection code, Python 3.12+, FFmpeg, FFprobe and the official Colab CLI for cloud execution. Historical tested motion modes use Wan 2.2 through ComfyUI; preset voice auditions use Qwen3-TTS. Current cloud dependencies and weights must be independently confirmed. The included worker fetches packages and model weights only in an explicitly allocated VM; check licenses and supported versions first. Do not run arbitrary scripts from model output.

## Select route and prepare inputs

- i2v: one reference `image`, prompt, seed, width, height, frames; optional `end_image`. Native output 16 fps in the historical workflow, dimensions multiples of 16 and frames 4n+1. Begin with a small test.
- s2v: image and per-shot authorized `audio`, plus action prompt and dimensions. Natural dialogue needs audition and timing first. Preserve start/end pauses and listening reactions; do not claim multi-person simultaneous speech is proven.
- tts: text, language and public preset voice/direction; select the sound then split into utterances. Do not clone someone else's voice without consent.

Run from this skill directory:

```sh
python3 -B scripts/generate.py sample i2v
python3 -B scripts/generate.py sample s2v
python3 -B scripts/generate.py sample tts
python3 -B scripts/generate.py preflight path/to/manifest.json path/to/takes
```

Sample commands emit manifests; supply actual authorized assets. Preflight is local/read-only, reports jobs, inputs and graphs. Use one mode per manifest and a stable output directory for shared receipts. Different inputs or settings need new IDs; same verified result can be reused. Check actual model and graph compatibility before dispatch.

## Cloud action only when authorized

```sh
python3 -B scripts/generate.py run path/to/manifest.json path/to/takes --gpu T4 --budget-cu APPROVED_CU --rate-ceiling APPROVED_RATE --seconds APPROVED_SECONDS
```

Replace the placeholders with explicit authorized values; include setup, model fetch, generation, retrieval, cleanup and retries. The script checks idle baseline and previous receipt and attempts to limit spend, but the provider's actual final charge is authoritative. It records hashes and specs, and handles named instances. Validate downloaded media and keep original reference and drive audio. If release is uncertain, use `release path/to/receipt.json`, confirm actual instance state, and do not allocate a new one. Logs may include private model/provider data; do not publish them.

Technical validity is distinct from appearance/acting and narrative acceptance; review actual video and listening behavior at normal speed. Publish only media you own or have rights to use.

Known portability gaps: the historical worker shallow-clones ComfyUI without a pinned commit, and model dependencies may change. Validate the live dependency set before cloud generation; this is not reproducible from just the public repository today. The actual Mandarin near-shot trial used a preset Qwen voice and a Wan S2V graph with an English wav2vec2 encoder. That historical sample is not a general Mandarin lip-sync benchmark; test the requested language/audio and reject mismatched mouth motion before extending a scene.
