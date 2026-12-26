---
name: blender-scene-studio
description: Plan and produce editable Blender scenes, reusable geometry and animation; validate actual renders and resource budgets. Use for precise products, industrial or architectural scenes, spatial explainers, animatics and hybrid film shots.
---

# Blender scene production

Use available Blender Python or an existing editor integration. Inspect hardware and project dependencies first. Keep camera, animation, models, materials and lighting separately editable. Prefer instances/shared meshes for repeated objects rather than duplicate heavy data. Reuse an existing asset only if its source, rights and actual dependencies are known.

1. Translate the shot into spatial relationships, camera and temporal actions; build a lightweight blocking scene.
2. Render representative views and consecutive frames, inspect silhouettes, scale, lighting, textures, occlusion and motion. Establish the target aesthetic before detailed modeling.
3. Record accepted camera, frame range, action, model versions and materials. Use a new copy for changes; keep the original.
4. Render local preview first. Compare representative frames and setup overhead before handing final rendering to [colab-render](../colab-render/SKILL.md). Use a packed working copy, include necessary fonts/textures/cache, and verify camera, counts and selected render frames after packing.
5. For a generated plate, first test the match of camera direction, occlusion, color and scale in a composite. Use Blender for controlled geometry or masks, not necessarily as visible footage.
6. Deliver the .blend and required dependencies plus validated export. A library-ready asset should state included collections, origin, scale, movement range, dependencies, usage rights and exclusions; test by opening/appending in a fresh scene. Do not claim a rendered still is an editable asset.

No cloud service or paid render is implicit. Blender and its native Python environment must be installed separately.
