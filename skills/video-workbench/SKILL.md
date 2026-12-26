---
name: video-workbench
description: Route an AI video brief or revision to existing footage, code, Blender, Flow, Colab or OpenMotion, with pilot-first direction, shot-level review, and editable delivery. Use for original films, explanatory videos, ads and targeted revisions.
---

# Video workbench

## Start with the result

Read the user's brief, prior accepted version and project files. Establish audience, what should be understood or felt, delivery length/aspect, one dominant visual style, and budget. Use the current project or a new project directory, not a fixed machine path. Ask only about unknowns that change the outcome, budget, rights or creative direction.

Inventory existing models, images, clips, and audio before generating. Record source/usage rights, desired reuse, limitations and missing shots. Do not scan unrelated private directories. For revisions, preserve accepted clips and timing and identify exactly what may change.

## Direct before producing

- Write a shot list with each shot's purpose, action, camera, reference, expected time, sound and acceptance condition.
- Start with the hardest shot: a short physical-action sample or short dialogue scene. If it fails, adjust the concept or route before scaling. Lock accepted actions, camera and timing; do not regenerate them for unrelated revisions.
- Story validation is separate from technical quality. An unbriefed viewer's retelling of a six-frame storyboard is a useful optional test, not proof of acceptance.
- Select a consistent style. Avoid intercutting obvious 3D and photoreal footage merely to showcase tools. For voice-led scenes, audition continuous lines and timing before building shots.

## Route each shot

| Need | Use |
|---|---|
| Approved material already exists | Reuse from selected project/assets; verify actual version and rights |
| Exact rules, typography, charts, business processes | Code / [consulting-motion](../consulting-motion/SKILL.md) / existing OpenMotion |
| Repeatable geometry, camera, lighting, models | [blender-scene-studio](../blender-scene-studio/SKILL.md), optionally [colab-render](../colab-render/SKILL.md) |
| Natural motion/atmosphere through signed-in Flow | [google-flow](../google-flow/SKILL.md) |
| I2V, controlled endpoints, audio-driven acting or TTS | [colab-video](../colab-video/SKILL.md) |
| Brand/product promo | [commercial-tvc-flow](../commercial-tvc-flow/SKILL.md) |

Use OpenMotion if actually installed for timeline/graphics. Otherwise keep shot manifests, source files and edit instructions; FFmpeg can assemble a basic timeline. Don't simulate unavailable model access. Before paid generation, check live entitlement, rate/credit cost, and obtain authorization. Respect local resource limitations.

## Review and deliver

Technical: verify complete decode, dimensions, duration, edit frame count, audio/subtitles and output hash. Visual/audio: frame continuity, hand/face, voice, lips, camera, color, transitions and motion. Expression: watch through at normal speed and check intended meaning. Keep those outcomes separately. A good sample does not prove a good full film.

Use `scripts/post_tools.py qa-sheet` for timestamped stills and media inspection (Python with NumPy/Pillow and FFmpeg). This helps locate defects; it does not certify story quality. `duck` mixes supplied licensed/user-owned audio; `cover` builds typed covers from available fonts and optional authorized stills. Use `--help`; never overwrite source media when editing.

Provide the final file, editable timeline or precisely label a shot-map-only handoff, source assets, review findings, and known gaps. Follow [project-delivery](../project-delivery/SKILL.md) for recoverable long jobs. Preserve originals and dependencies; request authorization before archive/delete. Record approved footage separately from candidates. Reuse a method only when demonstrated, keep project-specific tastes in the project, and write deterministic checks as code.

All `post_tools.py` export commands (`duck`, `qa-sheet`, `cover`, including optional cover variants) refuse an existing destination, including dangling symlinks. Specify a new versioned output filename. The cover batch checks all requested targets before rendering. Writes stage on the same filesystem and publish without replacing existing files; if a different process races a target, the later write fails rather than clobbering it.
