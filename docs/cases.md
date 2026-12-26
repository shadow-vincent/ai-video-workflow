# Three decisions from real projects

These are observations from the author's own AI-assisted film experiments, not a claim that the entire public toolkit is independently verified or that a commissioned customer has adopted it.

## 1. A compelling shot can still fail the story

![AI-generated warehouse pilot](warehouse-pilot.jpg)

A 12-second warehouse pilot for the fictional film 《已完工》 (Finished on Paper) was rejected for weak physical pressure. A revised version using generated motion and near-body camera angles was accepted as a visual experiment. The 96-second expansion was then rejected because the intended causal story was unclear: a system was treating labels as goods already produced. Viewers could read the spectacular shot as goods turning into paper instead.

**Decision:** accept a shot and accept a story separately. Lock an accepted shot, but before scaling try a six-frame, silent storyboard and ask an unfamiliar viewer to retell the cause. This audience test was proposed in the retrospective and has not yet been carried out.

## 2. Sound before lip sync

![AI-generated fictional dialogue pilot](dialogue-pilot.jpg)

In 《最后一袋》, a 15-second fictional father–daughter exchange, the team recorded each role's two lines together using preset synthesized voices, selected timing and pauses, and used reference images plus shot-specific audio for generated performance. Five shots were assembled; some optical-flow frames distorted a hand, so original frames were retained. Voice age and some lip closures were still imperfect.

**Decision:** audition continuous lines before splitting, preserve timing and reference files, separately review speech, body language and mouth movement. This is not proof of indistinguishable realism or simultaneous two-person speech.

## 3. Compare before paying for render

Three frames of the same Blender scene using EEVEE under matched settings were measured:

| Frame | Local Mac | Colab T4 |
|---|---:|---:|
| 72 | 6.46s | 127.56s |
| 936 | 4.91s | 44.17s |
| 1224 | 5.58s | 16.73s |
| Total | 16.95s | 188.46s |

The first-frame startup overhead is substantial. The measurement excludes uploading and downloading; it does not generalize to other scenes, GPUs, render engines or long sequences.

**Decision:** run representative frames, factor in setup, transfer and release, decide locally versus cloud by actual job economics and quality, not by GPU branding.

## How these became Skills

A project-specific performance choice stays in its shot. A recurring judgment (what to compare before changing a shot) becomes instructions. A deterministic check (hash, duration, stream presence, decode) becomes executable verification. The public archive deliberately separates those levels.
