"""Blender-only. Make an upload copy when append provenance is the only path issue."""
from pathlib import Path
import sys

import bpy


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 1 or not bpy.data.filepath:
        raise ValueError("Open the source .blend and pass -- path/to/new.blend")
    src = Path(bpy.data.filepath).resolve(strict=True)
    dest = Path(args[0]).expanduser()
    if dest.suffix.lower() != ".blend" or dest.is_symlink() or dest.exists() or dest.resolve() == src:
        raise ValueError("Choose a new .blend path. Existing files are protected.")
    db = bpy.data
    if db.libraries:
        raise ValueError("Resolve linked libraries on a separate working copy before staging.")
    ids = [item for item in db.user_map() if item.library_weak_reference]
    allowed = (bpy.types.Mesh, bpy.types.Curve, bpy.types.Collection)
    if not ids or any(not isinstance(item, allowed) or item.override_library for item in ids):
        raise ValueError("Only local appended meshes, curves and collections are supported.")
    # Remap in this isolated background session only. Never alter project settings or purge unrelated data.
    before = {s.name: sorted(o.name for o in s.objects) for s in db.scenes}
    for item in ids:
        name = item.name
        clone = item.copy()
        item.user_remap(clone)
        item.name = "old_" + name
        clone.name = name
    db.batch_remove(ids=ids)
    if before != {s.name: sorted(o.name for o in s.objects) for s in db.scenes}:
        raise RuntimeError("Scene membership changed, no output written")
    remaining = sorted({p for p in bpy.utils.blend_paths(absolute=True, packed=False, local=False) if p})
    if remaining or db.libraries:
        raise RuntimeError(f"External paths remain. Resolve them first. {remaining[:8]}")
    bpy.context.preferences.filepaths.save_version = 0
    result = bpy.ops.wm.save_as_mainfile(filepath=str(dest.resolve()), copy=True, compress=True)
    if result != {"FINISHED"} or not dest.is_file():
        raise RuntimeError("Copy failed")
    print(f"Copied {len(ids)} local IDs. Reopen, inspect and compare camera motion and samples before upload.")


if __name__ == "__main__":
    main()
