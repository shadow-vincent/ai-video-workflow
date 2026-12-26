# AI Video Workflow

A practical, agent-native video production toolkit distilled from real projects by Vincent Wang, an independent business management and AI consultant. One entry point, modular Skills, shot-level tool selection, explicit acceptance and reusable assets.

[中文说明 / 使用指南](README.zh-CN.md) · [Real examples](docs/cases.md) · [21-skill map and provenance](docs/skill-map.md)

## Try it: a real local consulting animation

![Fictional shortage-planning comparison rendered by the included code](docs/consulting-demo.png)

[Watch the English demo MP4](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-en.mp4) · [Chinese demo MP4](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-zh.mp4)


1. Clone this repository into any folder you own.
2. Open it in your agent and say: **Read `skills/video-workbench/SKILL.md` and the sample brief in `examples/brief.md`. Plan two shots; run the local smoke test before using any paid tools.**
3. Run the basic integration check (Python 3.12+, FFmpeg/FFprobe; no model, GPU or credentials):

   ```sh
   python3 tests/smoke_test.py
   ```

   It prints a retained MP4 and verification report under `outputs/smoke/run-*/`, so you can open the result. For a real 10-second silent business explainer, add Pillow and run:

   ```sh
   python3 -m pip install "Pillow>=10.1"
   python3 skills/consulting-motion/scripts/demo.py
   ```

   Open `outputs/consulting-motion-demo.mp4`. Reruns require a fresh output name. The case is fictional and models no revenue or savings.

4. Optional: install the eight public Skills to a Skill discovery folder selected for your host. The installer will not overwrite any existing skill:

   ```sh
   python3 install_skills.py --target /path/to/your/skills --dry-run
   python3 install_skills.py --target /path/to/your/skills
   ```

Use your host's actual registered Skills directory. The installed skill folders must remain siblings. See [setup, tool routes, and budget controls](README.zh-CN.md). No installer downloads models or allocates cloud resources. See [fallback routes](docs/fallbacks.md) for missing third-party tools.

## Workflow and routing

![Actual workflow map: 21 entries in the personal environment, not 21 bundled copies](docs/workflow.png)

**The workflow is not a fixed chain of 21 agents.** It routes each shot to the simplest suitable tool and retains the source materials and judgment for the next project.

```mermaid
flowchart TD
    A[Brief / existing project] --> B[Search available assets and establish style]
    B --> C[Storyboard and hardest-shot pilot]
    C --> D{Pilot accepted?}
    D -- Revise --> C
    D -- Yes --> E{Route by shot}
    E --> F[Code / OpenMotion]
    E --> G[Blender / local or Colab render]
    E --> H[Flow / Colab video / existing footage]
    F --> I[Editable timeline + audio]
    G --> I
    H --> I
    I --> J[Technical + visual + narrative review]
    J -- Specific defect --> E
    J -- Accepted --> K[Deliver / record assets + decisions]
```

## Public release scope

Eight public Skill folders with seven original local/optional cloud workflow scripts, one new runnable consulting animation example, portable templates and local tests. The map shows 21 distinct capability entries in the author's private environment, including third-party and host-native integrations. We do not redistribute those plugins, assets, accounts, private projects or model weights. The 674 assets in the diagram are deduplicated **candidates**, not an included or publicly licensed library.

Cloud paths require separate login, available models, budget approval and validation against live service versions. See [validation results](docs/validation.md). The public release has local smoke-test coverage; its paid cloud routes and host-specific UI integrations are not certified end-to-end by this test. Original project experience is described separately in the case notes.

Licensed under [MIT](LICENSE) for the code and documentation in this repository, except where a third-party notice applies. See [attribution](docs/attribution.md). External software/models have their own licenses and service terms; example images are illustrative outputs of the author's personal projects, not bundled model training data.
