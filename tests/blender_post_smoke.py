#!/usr/bin/env python3
"""Optional local integration check for Blender and the QA contact-sheet script."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
RENDER=ROOT/'skills/colab-render/scripts/render.py'
POST=ROOT/'skills/video-workbench/scripts/post_tools.py'
def run(*cmd):
    return subprocess.check_output([str(c) for c in cmd],text=True,stderr=subprocess.PIPE)

with tempfile.TemporaryDirectory(prefix='video-blender-test-') as temp:
    p=Path(temp)
    blender=shutil.which('blender')
    if not blender: raise RuntimeError('Install Blender separately and expose its executable on PATH')
    # A new empty scene avoids unrelated startup-library references.
    (p/'scene.py').write_text("""import bpy, sys
bpy.ops.wm.read_factory_settings(use_empty=True)
s=bpy.context.scene
bpy.ops.mesh.primitive_cube_add()
bpy.ops.object.camera_add(location=(4,-4,3))
c=bpy.context.object
c.rotation_euler=(-c.location).to_track_quat('-Z','Y').to_euler()
s.camera=c
bpy.ops.object.light_add(type='AREA',location=(2,-3,5))
bpy.context.object.data.energy=400
s.render.resolution_x=160
s.render.resolution_y=90
s.render.resolution_percentage=100
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
""")
    run(blender,'-b','--factory-startup','--disable-autoexec','--python',p/'scene.py','--',p/'test.blend')
    inspect=json.loads(run(sys.executable,'-B',RENDER,'--blender',blender,'inspect',p/'test.blend'))
    assert inspect['resolution']==[160,90] and not inspect['missing_paths']
    run(sys.executable,'-B',RENDER,'--blender',blender,'local',p/'test.blend',p/'preview','--frames','1','--scale','50','--samples','1')
    assert Image.open(p/'preview/frame-00000001.png').size==(80,45)
    run('ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i','color=c=navy:s=640x360:r=24:d=2','-an','-c:v','libx264','-pix_fmt','yuv420p',p/'test.mp4')
    run(sys.executable,'-B',POST,'qa-sheet',p/'test.mp4','-o',p/'test.jpg','--panels','4','--cols','2','--tile-width','160')
    assert Image.open(p/'test.jpg').width>300
    print('PASS: clean Blender scene inspection; 80x45 local Cycles render; 4-panel QA contact sheet. No cloud run.')
