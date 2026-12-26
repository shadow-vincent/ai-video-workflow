# AI 视频制作工作流｜实践版

我是一名企业经营管理与 AI 顾问，而不是专业影视制作人。这个仓库整理了我在企业流程动画、教学视频、工业宣传片、剧情短片中使用的工作方法。它不是一套独立 SaaS，也不是 21 个 Agent 顺序执行的流水线。

核心是让 Codex 或 Antigravity 按镜头决策，使用现有工具、对质量负责，并将成功经验沉淀下来。

**先看成片：** [中文 10 秒业务讲解](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-zh.mp4) · [English MP4](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-en.mp4)。这是用仓库代码生成的虚构案例，非真实客户成果，无需云端和账号。

## 1. 从需求到成片

1. 输入真实简报：受众、目标、时长、视觉路线、已有素材、输出规格、预算。查已有资产（来源、版本、使用权限）。
2. 先写故事因果、分镜和最难镜头。剧情奇观试拍约 12 秒，对白先试约 15 秒。不能只看单个漂亮画面。
3. 先认可样片，再锁定已有正确的动作、声音、时码与相邻镜头。根据镜头选择最小工具链。
4. 记录镜头版本、参考输入、提示词、模型参数、生成费用及使用素材。用可编辑时间线组织剪辑、字幕、声音。
5. 分别复核技术完整性、声画质量与表达。点名哪一镜的哪一处要修，不随意推翻已认可结果。
6. 导出成片，并保留时间线、源文件、依赖、验收记录。把重复判断写入 Skill，能客观检查的事项写入代码。

## 2. 八个公开 Skill

| Skill | 做什么 | 代码 |
|---|---|---|
| [video-workbench](skills/video-workbench/SKILL.md) | 总入口、创意与验收、资产和交付 | 后期审片、封面及混音工具 |
| [blender-scene-studio](skills/blender-scene-studio/SKILL.md) | 精确几何、场景、预演及三维资产复用 | 依靠 Blender Python；云端由 colab-render 承接 |
| [google-flow](skills/google-flow/SKILL.md) | 写实镜头、首尾帧、连续影像 | FFmpeg 本地检查、剪辑 |
| [colab-render](skills/colab-render/SKILL.md) | Blender 本地预演与预算约束下的云渲染 | 实际渲染脚本、云端 worker |
| [colab-video](skills/colab-video/SKILL.md) | Wan I2V/S2V、Qwen3-TTS、预检和回执 | 生成调度与 worker |
| [consulting-motion](skills/consulting-motion/SKILL.md) | 企业流程、指标、观点的动态讲解 | 本地业务动效示例或 OpenMotion；检查业务因果 |
| [commercial-tvc-flow](skills/commercial-tvc-flow/SKILL.md) | 企业产品与广告的镜头分工 | 依靠 Flow/本地剪辑 |
| [project-delivery](skills/project-delivery/SKILL.md) | 长任务交接、受控迭代、收尾 | 交接和验收方法 |

真实工作环境里另有原生媒体工具和 OpenMotion 等专项入口，共 21 个。见 [明细与来源](docs/skill-map.md)。本仓库只公开独立整理的可迁移子集，不直接复制私人技能目录。

## 3. 先在本机运行

在 Mac 或 Linux 上准备 Python 3.12+、FFmpeg/FFprobe。Windows 的 Colab 调度含 POSIX 文件锁，建议使用 WSL；未实测 Windows。

```sh
git clone https://github.com/shadow-vincent/ai-video-workflow.git
cd ai-video-workflow
python3 tests/smoke_test.py
```

[验收记录](docs/validation.md)也列出了 Blender 本地测试和未覆盖的云端验证。

这是无付费服务、无账号、无素材下载的两镜无声合成示例，演示镜头清单、剪辑、完整解码、文件哈希、生成预检。成片与验收报告保存在 `outputs/smoke/run-*/`，每次运行另建目录。

### 真实可运行的业务讲解样例

![两种投产方式对比](docs/consulting-demo-zh.png)

[直接观看中文 10 秒成片](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-zh.mp4) · [English MP4](https://github.com/shadow-vincent/ai-video-workflow/releases/download/v0.2.0/consulting-motion-demo-en.mp4)。

```sh
python3 -m pip install "Pillow>=10.1"
python3 skills/consulting-motion/scripts/demo.py --lang zh
```

输出 `outputs/consulting-motion-demo.mp4`；再次运行请用 `--output` 指定新文件。虚构的 1000 台订单中 450 台齐套、550 台未齐套。两种投产方式在同一时点都交付 450 台，但全量投产会留下 550 台未完工在制、分批方式暂不投产这 550 台。该示例只解释决策逻辑，并非实测客户效果或排程算法。

没有安装脚本会擅自运行云任务。缺少插件时看 [降级路径](docs/fallbacks.md)。

封面、联系表和混音工具可选装依赖 `python3 -m pip install -r requirements-post.txt`（建议虚拟环境）。`python3 skills/video-workbench/scripts/post_tools.py --help` 获取命令。提供自己有权使用的画面、配音、环境声和音乐素材。

### 接入 Codex / Antigravity

最简单方式：直接在仓库目录开新任务，要求 Agent 阅读 `skills/video-workbench/SKILL.md` 并按需读取同级技能。无需更改任何全局设置。

若希望全局调用，确认宿主实际注册的 Skill 目录后，再逐个安装：

```sh
python3 install_skills.py --target "/your/registered/skill-directory" --dry-run
python3 install_skills.py --target "/your/registered/skill-directory"
```

原作者曾在 Codex 的 `~/.codex/skills` 及 Antigravity 的 `~/.gemini/config/skills` 使用这些入口。不同宿主版本可能使用其他目录；以其当前设置为准。重启或刷新技能列表后，先让 Agent 只读入口并输出一份镜头计划。不要自动覆盖已安装的同名 Skill。两端 OpenMotion 项目库可能不同，续改先核实项目 ID 和版本，不要假定已共享时间线。

### 云端与真实生成（可选）

- Blender 预演先本地完成，实测代表帧决定是否用云端。云端渲染程序使用 Blender 5.3.0 / Colab CLI 0.8.1 这一历史验证环境；版本、下载、GPU 和权限需要当次核实。
- Flow 使用自己的 Google Flow 登录和服务当前支持的官方交互方式；不把 Flow 积分当作 API 额度。
- Colab 根据账号可用 GPU、准备/下载/回传/释放时间估算预算。先本地 preflight；仅当获得本次明确算力授权，才运行带 `--budget-cu`、`--rate-ceiling`（视频）和 `--seconds` 的命令。检查回执并确认实例释放。费用估算不等于账单。
- Wan 与 Qwen3-TTS 通过独立服务或工作环境使用；不在本仓库分发模型、插件或密钥。运行时第三方依赖与模型许可应按上游当前版本核对。
- OpenMotion 从 [上游项目](https://github.com/nexu-io/openmotion) 安装，若未连接也可用本地渲染及 FFmpeg 复现示例。

## 4. 案例与可复用模板

[真实实践案例](docs/cases.md) · [任务简报](examples/brief.md) · [镜头清单模板](examples/shot-plan.json) · [验收卡](examples/review.md)。

公开版不是我本机所有资产的镜像，而是把工作方法、最小可运行工具与真实经验分开整理。没有承诺一键自动制作高质量影片，也不要求每个使用者购买同样的服务。
