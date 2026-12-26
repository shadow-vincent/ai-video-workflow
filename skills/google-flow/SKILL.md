---
name: google-flow
description: Plan and validate Flow-generated image/video shots, then inspect, trim and assemble downloaded clips. Use for natural motion, start/end frames, atmosphere and continuous plates.
---

# Flow production

Use the user's existing authorized Flow workspace; verify its current available modes and prices. Do not ask for secrets in chat or assume Flow credits equal API credits. For each shot, write one clear action, subject, camera direction, scale, lighting and ending state. Lock character/product visual references; use start/end frames where the current service supports them.

Select existing footage first, then make one difficult shot and compare adjacent shots before spending further. For hybrid Blender composites, rough-test plate motion, parallax and mask using local frames before submitting more paid jobs. Verify the total displayed credits/output count against the authorized project budget; stop if the trial doesn't support the chosen route.

Download only selected user-authorized clips. Keep original generation specifications and actual downloaded media, and record prompt, version, referenced input and crop. Review whole clips at normal speed and assess first/last frame, subjects, continuity and audio. Build a separate editable timeline where available. Local assembly is an alternative when editor integration is absent:

```sh
python3 scripts/video.py inspect path/to/clip.mp4 --decode
python3 scripts/video.py assemble path/to/edit.json path/to/new-output.mp4
```

Run from this skill directory or use an absolute script path. Example edit.json: `{"width":640,"height":360,"fps":24,"clips":[{"file":"a.mp4","in":0,"out":1},{"file":"b.mp4","in":0,"out":1}]}`. Paths are relative to the manifest; output must be a new file. Optional existing audio and subtitle files are accepted via --audio and --subtitles. No actual Flow submission is automated by this local helper. Record credit use separately from technical inspection and from Colab CU.
