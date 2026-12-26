#!/usr/bin/env python3
"""Render a silent, fictional shortage-planning explainer, with no model or cloud."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import shutil
import hashlib
from PIL import Image, ImageDraw, ImageFont

W,H,FPS,SECONDS=1280,720,24,10
DEMAND,READY=1000,450
BLOCKED=DEMAND-READY
BG='#f4f7f9'; INK='#18364f'; MUTED='#52677a'; GREEN='#138b77'; AMBER='#c48135'; LIGHT='#dce5eb'

def font_path(lang, supplied):
    if supplied:
        return str(Path(supplied).expanduser())
    candidates=(
        ['/System/Library/Fonts/STHeiti Medium.ttc',
         '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
         'C:/Windows/Fonts/msyh.ttc'] if lang=='zh' else
        ['/System/Library/Fonts/Supplemental/Arial.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
         'C:/Windows/Fonts/arial.ttf'])
    for p in candidates:
        if Path(p).is_file():
            return p
    if lang=='zh':
        raise ValueError('Chinese font not found; pass --font /path/to/CJK-font or use --lang en.')
    return None

def make_frame(frame, lang, fonts):
    zh=lang=='zh'
    def tr(en, cn):return cn if zh else en
    im=Image.new('RGB',(W,H),BG);d=ImageDraw.Draw(im)
    def txt(x,y,s,size=24,fill=INK):
        d.text((x,y),s,font=fonts[size],fill=fill)
    def card(x,y,w,h,fill='#ffffff',radius=17):
        d.rounded_rectangle((x,y,x+w,y+h),radius=radius,fill=fill)
    t=frame/FPS
    # Same conditions for both strategies. This is an illustrative milestone, not an optimization simulation.
    txt(44,30,tr('OPERATIONS  /  PRODUCTION PLANNING','经营管理  /  生产计划'),20,GREEN)
    txt(44,66,tr('Same order. Different work in process.','同一张订单，两种投产方式'),42)
    txt(45,126,tr('Fictional case | Same demand, kit availability and milestone','虚构案例 | 订单、齐套情况和交付时点完全相同'),22,MUTED)
    for x, label, value, color in [(44,tr('ORDER QTY','订单数量'),DEMAND,INK),(450,tr('READY TO BUILD','已齐套数量'),READY,GREEN),(856,tr('MISSING KIT','未齐套数量'),BLOCKED,AMBER)]:
        card(x,172,380,89)
        txt(x+20,183,label,19,MUTED);txt(x+20,211,f'{value:,}',32,color)

    # 20 cells × 50 units, and we preserve the same nine ready cells in both strategies.
    for x, all_in in [(44,True),(652,False)]:
        card(x,282,584,335)
        txt(x+22,302,tr('A  Launch all units','A  全量投产') if all_in else tr('B  Launch ready units only','B  按齐套分批投产'),30)
        txt(x+22,347,tr('1 block = 50 units','每格 = 50 台'),18,MUTED)
        progress=max(0,min(1,(t-2)/3))
        # At a common milestone, both strategies deliver the same 450 units.
        # The difference is whether the unfinished 550 units were released to WIP.
        entered=round((20 if all_in else 9)*progress)
        finished=round(9*max(0,min(1,(t-4)/2.0)))
        for j in range(20):
            xx=x+23+(j%10)*53; yy=386+(j//10)*52
            c=GREEN if j<finished else AMBER if all_in and j<entered else '#83b5ac' if j<entered else LIGHT
            d.rounded_rectangle((xx,yy,xx+44,yy+42),radius=5,fill=c)
        if t>=6:
            txt(x+22,499,tr('450 delivered','450 台已交付'),28,GREEN)
            txt(x+22,547,tr('550 unfinished in WIP','550 台未完工在制') if all_in else tr('550 not released to production','550 台尚未投产'),25,AMBER if all_in else MUTED)
        elif t>=2:
            txt(x+22,499,tr('Releasing orders...','正在下达生产...'),25,MUTED)
            txt(x+22,547,tr('Issue all 1,000 units','一次下达 1,000 台') if all_in else tr('Release only the 450 ready units','只下达已齐套的 450 台'),22,INK)
        else:
            txt(x+22,499,tr('Same 1,000-unit order','同一笔 1,000 台订单'),25,MUTED)
            txt(x+22,547,tr('450 kits available. 550 incomplete.','450 台已齐套，550 台未齐套。'),22,INK)
    card(44,635,1192,56,INK,11)
    if t>=6:
        txt(65,650,tr('Equal delivery; different WIP. No extra sales or savings assumed.','交付量相同，在制品占用不同。不直接推导收入增长或成本节约。'),24,'#ffffff')
    else:
        txt(65,650,tr('Compare decisions under identical assumptions.','保持同一组条件，只比较投产决策。'),24,'#ffffff')
    return im

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=Path.cwd()/'outputs/consulting-motion-demo.mp4')
    p.add_argument('--lang',choices=['en','zh'],default='en')
    p.add_argument('--font')
    a=p.parse_args()
    out=a.output.expanduser().absolute()
    if out.suffix.lower()!='.mp4' or out.exists() or out.is_symlink():
        p.error('Choose a new .mp4 output; existing files are protected.')
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        p.error('Install FFmpeg and FFprobe first.')
    fp=font_path(a.lang,a.font)
    sizes=[18,19,20,22,24,25,28,30,32,42]
    fonts={n: ImageFont.truetype(fp,n) if fp else ImageFont.load_default(size=n) for n in sizes}
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'demo.mp4'
        cmd=['ffmpeg','-nostdin','-v','error','-n','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{W}x{H}',
             '-framerate',str(FPS),'-i','pipe:0','-an','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-threads','2','-movflags','+faststart',str(stage)]
        with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            try:
                for i in range(FPS*SECONDS):
                    proc.stdin.write(make_frame(i,a.lang,fonts).tobytes())
            finally:
                proc.stdin.close()
            residual=proc.stderr.read()
            if proc.wait():
                raise RuntimeError(residual.decode(errors='replace'))
        subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(stage),'-f','null','-'],check=True)
        count=subprocess.check_output(['ffprobe','-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames','-of','csv=p=0',str(stage)],text=True)
        if int(count.strip())!=FPS*SECONDS:
            raise RuntimeError('Unexpected output frame count.')
        # Publish without clobbering even if another process claimed the path after preflight.
        os.link(stage,out)
    with out.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    print(json.dumps({'output':str(out),'frames':FPS*SECONDS,'duration_s':SECONDS,'width':W,'height':H,'sha256':sha,
                      'fictional_case':{'order':DEMAND,'ready':READY,'missing_kit':BLOCKED,
                      'both_deliver':READY,'all_launch_unfinished_wip':BLOCKED,'ready_only_unfinished_wip':0}},
                     ensure_ascii=False,indent=2))
if __name__=='__main__':main()
