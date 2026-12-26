#!/usr/bin/env python3
"""Run a safe local integration test; no cloud/network/model calls."""
from pathlib import Path
import ast
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import hashlib

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT/'skills'
FLOW = SKILLS/'google-flow/scripts/video.py'
CV = SKILLS/'colab-video/scripts/generate.py'
RENDER = SKILLS/'colab-render/scripts/render.py'

def run(*args):
    return subprocess.check_output([str(x) for x in args], text=True, stderr=subprocess.PIPE)

def py(script, *args):
    return run(sys.executable, '-B', script, *args)

def check(output_root):
    for executable in ('ffmpeg', 'ffprobe'):
        if not shutil.which(executable):
            raise RuntimeError(f'Missing {executable}; install it separately')
    for path in ROOT.rglob('*.py'):
        ast.parse(path.read_text(), filename=path.name)

    with tempfile.TemporaryDirectory(prefix='video-workflow-test-') as tmp:
        p = Path(tmp)
        target = p/'installed'
        # Install and refuse accidental overwriting.
        py(ROOT/'install_skills.py', '--target', target, '--dry-run')
        py(ROOT/'install_skills.py', '--target', target)
        assert len(list(target.glob('*/SKILL.md'))) == 8
        duplicate = subprocess.run([sys.executable, str(ROOT/'install_skills.py'), '--target', str(target)], capture_output=True)
        assert duplicate.returncode != 0

        # Generate two synthetic silent clips to simulate local shot material.
        for name, color in [('a','navy'), ('b','teal')]:
            run('ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i',f'color=c={color}:s=640x360:r=24:d=1','-an','-c:v','libx264','-pix_fmt','yuv420p',p/f'{name}.mp4')
        (p/'edit.json').write_text(json.dumps(dict(width=640,height=360,fps=24,clips=[dict(file='a.mp4',out=1),dict(file='b.mp4',out=1)])))
        out = p/'demo.mp4'
        assembled = json.loads(py(FLOW,'assemble',p/'edit.json',out))
        verified = json.loads(py(FLOW,'inspect',out,'--decode'))
        assert assembled['verified_frames'] == 48
        assert verified['width'] == 640 and verified['height'] == 360
        assert abs(verified['seconds']-2) < 0.08 and verified['full_decode_checked']
        with out.open('rb') as stream:
            assert verified['sha256'] == hashlib.file_digest(stream,'sha256').hexdigest()
        # A silent AAC track may be present; no recording or music is used.
        run('ffmpeg','-nostdin','-loglevel','error','-i',p/'a.mp4','-frames:v','1',p/'reference.png')
        sample = json.loads(py(CV,'sample','i2v'))
        sample['jobs'][0]['prompt'] = 'A solid geometric shape slowly moves across a plain background.'
        (p/'i2v.json').write_text(json.dumps(sample))
        report = json.loads(py(CV,'preflight',p/'i2v.json',p/'takes'))
        assert report['jobs']==1 and len(report['pending'])==1 and report['nodes']
        run('ffmpeg','-nostdin','-loglevel','error','-f','lavfi','-i','anullsrc=r=16000:cl=mono','-t','4','-c:a','pcm_s16le',p/'dialogue.wav')
        sample = json.loads(py(CV,'sample','s2v'))
        sample['jobs'][0]['image']='reference.png'
        sample['jobs'][0]['audio']='dialogue.wav'
        sample['jobs'][0]['prompt']='The geometric subject remains in frame.'
        (p/'s2v.json').write_text(json.dumps(sample))
        report=json.loads(py(CV,'preflight',p/'s2v.json',p/'takes'))
        assert report['jobs']==1 and report['nodes']
        sample = json.loads(py(CV,'sample','tts'))
        (p/'tts.json').write_text(json.dumps(sample))
        report = json.loads(py(CV,'preflight',p/'tts.json',p/'takes'))
        assert report['jobs']==1 and len(report['pending'])==1
        # Verify command entry point only; never call usage, run or cloud.
        py(RENDER,'--help')
        output_root.mkdir(parents=True,exist_ok=True)
        # Repeat runs retain earlier evidence in distinct directories.
        keep=Path(tempfile.mkdtemp(prefix='run-',dir=output_root))
        for name in ('a.mp4','b.mp4','edit.json','demo.mp4'):
            shutil.copy2(p/name,keep/name)
        (keep/'verification.json').write_text(json.dumps({**verified,'file':'demo.mp4'},indent=2)+'\n')
        print('See retained two-shot MP4 and verification:',keep/'demo.mp4')
        print('PASS: Python syntax; 8 skill installation and collision refusal; 2-second, 48-frame assembly; full decode and SHA-256; I2V, S2V and TTS local preflight; render CLI.')
        print('No network, model download, account access or paid GPU run.')

if __name__ == '__main__':
    try:
        parser=argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--output-root',type=Path,default=ROOT/'outputs/smoke')
        args=parser.parse_args()
        check(args.output_root.expanduser().resolve())
    except subprocess.CalledProcessError as e:
        sys.stderr.write(e.stderr or '')
        raise
