#!/usr/bin/env python3
"""Check exported paths refuse clobbering, including optional cover variants."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile
import wave
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
POST=ROOT/'skills/video-workbench/scripts/post_tools.py'
def invoke(*args):
    return subprocess.run([sys.executable,'-B',str(POST),*(str(a) for a in args)],capture_output=True,text=True)
def good(result):
    assert result.returncode==0, result.stderr
def refused(result):
    assert result.returncode!=0 and 'existing file protected' in result.stderr.lower(), result.stderr
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory(prefix='post-output-test-') as td:
    p=Path(td)
    for n in ('bed.wav','voice.wav'):
        with wave.open(str(p/n),'wb') as f:
            f.setnchannels(2);f.setsampwidth(2);f.setframerate(48000);f.writeframes(b'\x00'*48000*4)
    out=p/'out.wav'
    cmd=['duck','--bed',p/'bed.wav','--voice',p/'voice.wav','--no-loudnorm','--duration','1','-o',out]
    good(invoke(*cmd)); original=digest(out)
    refused(invoke(*cmd));assert digest(out)==original
    # Input files are protected as well.
    r=invoke('duck','--bed',p/'bed.wav','--voice',p/'voice.wav','-o',p/'bed.wav')
    refused(r)
    # No changes are made if a requested derived variant is occupied.
    cover=p/'cover.jpg'; variant=p/'cover_4x3.jpg';variant.write_bytes(b'KEEP')
    refused(invoke('cover','--title','Demo','-o',cover,'--also-4x3'))
    assert not cover.exists() and variant.read_bytes()==b'KEEP'
    (p/'other.jpg').write_bytes(b'KEEP')
    refused(invoke('cover','--title','Demo','-o',p/'other.jpg'))
    clean=p/'clean.jpg'
    good(invoke('cover','--title','Demo','-o',clean,'--also-4x3'))
    assert Image.open(clean).size==(1080,1440)
    assert Image.open(p/'clean_4x3.jpg').size==(1440,1080)
    old=digest(clean);refused(invoke('cover','--title','New','-o',clean));assert digest(clean)==old
    # Reject a dangling symlink too.
    link=p/'link.jpg';link.symlink_to(p/'absent.jpg')
    refused(invoke('cover','--title','Demo','-o',link))
    assert not (p/'absent.jpg').exists()
    # QA path rejection is immediate and does not need to open a valid video.
    video=p/'fake.mp4';video.write_bytes(b'not media');qa=p/'qa.jpg';qa.write_bytes(b'KEEP')
    refused(invoke('qa-sheet',video,'-o',qa))
    assert qa.read_bytes()==b'KEEP'
    print('PASS: duck and cover creation; matching SHA on retries; protected source, cover variants, QA and dangling symlinks.')
