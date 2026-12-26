"""Run inside background Blender. The source .blend is opened read-only."""
import json
from pathlib import Path
import sys
import time

import bpy


def main():
    settings = json.loads(sys.argv[sys.argv.index("--") + 1])
    if Path(bpy.data.filepath).resolve() != Path(settings["source"]).resolve():
        raise RuntimeError("Blender did not load the requested file")
    scene = bpy.context.scene
    if scene.camera is None:
        raise RuntimeError("The active scene needs a camera")
    references = sorted({str(path) for path in bpy.utils.blend_paths(
        absolute=True, packed=False, local=False
    ) if path})
    details = {
        "version": bpy.app.version_string, "scene": scene.name,
        "camera": scene.camera.name, "frame_start": scene.frame_start,
        "frame_end": scene.frame_end, "frame_current": scene.frame_current,
        "fps": scene.render.fps, "fps_base": scene.render.fps_base,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "unpacked_paths": references,
        "missing_paths": [path for path in references if not Path(path).exists()],
    }
    if not settings.get("frames"):
        print("RENDER_JSON " + json.dumps(details), flush=True)
        return

    backend = settings["backend"]
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    if backend != "CPU":
        preferences = bpy.context.preferences.addons["cycles"].preferences
        preferences.compute_device_type = backend
        preferences.refresh_devices()
        selected = []
        for device in preferences.devices:
            device.use = device.type == backend and (
                backend == "METAL" or settings["gpu"] in device.name.split()
            )
            if device.use:
                selected.append(device.name)
        if not selected:
            raise RuntimeError(f"No matching Cycles {backend} device")
        scene.cycles.device = "GPU"
        details["devices"] = selected

    if settings["scale"] is not None:
        scene.render.resolution_percentage = settings["scale"]
    if settings["samples"] is not None:
        scene.cycles.samples = settings["samples"]
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_depth = "8"
    scene.render.use_file_extension = True
    scene.render.use_sequencer = False
    trees = [tree for tree in bpy.data.node_groups if tree.bl_idname == "CompositorNodeTree"]
    compositor = getattr(scene, "compositing_node_group", None) or getattr(scene, "node_tree", None)
    if compositor:
        trees.append(compositor)
    for tree in trees:
        for node in tree.nodes:
            if node.bl_idname == "CompositorNodeOutputFile":
                node.mute = True

    details.update(backend=backend, samples=scene.cycles.samples,
                   scale=scene.render.resolution_percentage, seconds={})
    for frame in settings["frames"]:
        start = time.monotonic()
        scene.frame_set(frame)
        scene.render.filepath = str(Path(settings["directory"]) / f"frame-{frame:08d}.png")
        result = bpy.ops.render.render(write_still=True)
        if "FINISHED" not in result or not Path(scene.render.filepath).is_file():
            raise RuntimeError(f"Blender did not save frame {frame}")
        details["seconds"][str(frame)] = round(time.monotonic() - start, 3)
    print("RENDER_JSON " + json.dumps(details), flush=True)


if __name__ == "__main__":
    main()
