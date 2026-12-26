---
name: consulting-motion
description: Convert enterprise process, management decisions, business metrics or a consulting slide into audience-friendly code-driven motion. Use when explaining business logic and comparison rather than making a cinematic scene.
---

# Consulting motion

Identify audience and the single decision they should understand. Use source-confirmed business facts and explicit assumptions; preserve labels and numbers. Do not invent customer outcomes. Start with a static diagram or two timed beats. Compare the baseline and change under the same data and rules. Highlight queues, responsibility, causality, and specific decision points instead of decorating a business slide.

Use code-based animation, graphics or an installed OpenMotion/HyperFrames workflow when precise data and editable labels matter. If no editor is connected, use local rendering and shot manifests. Keep narration natural, pace the visual changes to the spoken explanation, and keep copy/data separate from rendered pixels. Review by asking if the target reader can explain the business decision without already knowing the context. Deliver editable components when available, plus MP4 and the source assumptions. Don't claim an offline illustration is a live integration.

## Run the shortage-planning example

With Python 3.12+, FFmpeg/FFprobe and Pillow 10.1+ installed, run from your project directory:

```sh
python3 /path/to/consulting-motion/scripts/demo.py --lang en --output outputs/consulting-motion.mp4
# Chinese version, using a locally installed CJK font:
python3 /path/to/consulting-motion/scripts/demo.py --lang zh --output outputs/consulting-motion-zh.mp4
```

The 10-second 1280×720 silent synthetic example compares the same fictional 1,000-unit order and 450 ready kits under two decisions. Both deliver 450; one leaves 550 unfinished units in production, the other leaves them unreleased. It is not a scheduling optimizer or a measured customer result. It emits a new MP4 with exact 240-frame/full-decode/hash checks. Outputs are not overwritten. Add your own authorized facts and narration for real work; use `--font` to select an installed font if necessary.
