"""Renders the episode. Uses audio/SS_LL.mp3 when present, else estimated timing and no sound."""
import os, re, json, pathlib, subprocess, time
FPS=int(os.environ.get('FPS',24))

def scenes():
    t=pathlib.Path('script.md').read_text(encoding='utf-8')
    return [[l.strip() for l in b.strip().splitlines() if l.strip()] for b in re.split(r'^## .*$',t,flags=re.M)[1:]]

def length(p):
    return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',p]))

def ff(*a): subprocess.run(['ffmpeg','-y','-loglevel','error',*a],check=True)

def main():
    from playwright.sync_api import sync_playwright
    pathlib.Path('parts').mkdir(exist_ok=True)
    start=time.time(); S=scenes(); has=pathlib.Path('audio/01_01.mp3').exists()
    with sync_playwright() as p:
        b=p.chromium.launch(); pg=b.new_page(viewport={'width':1080,'height':1920})
        pg.goto(pathlib.Path('scene.html').resolve().as_uri()); pg.evaluate('document.fonts.ready')
        for s,lines in enumerate(S,1):
            out=pathlib.Path(f'parts/{s:02}.mp4')
            if out.exists(): continue
            if time.time()-start>float(os.environ.get('BUDGET',1e9)): print('stopped, run again'); return
            names=[f'audio/{s:02}_{l:02}.mp3' for l in range(1,len(lines)+1)]
            frames=[round(((length(n)+0.35) if has else len(line.split())/1.9+0.6)*FPS) for n,line in zip(names,lines)]
            total=sum(frames)
            enc=subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','image2pipe','-framerate',str(FPS),'-i','-','-c:v','libx264','-crf','22','-pix_fmt','yuv420p','parts/v.mp4'],stdin=subprocess.PIPE)
            done=0
            for line,n in zip(lines,frames):
                for i in range(n):
                    pg.evaluate(f'draw({s},{json.dumps(line)},{(done+i)/total},{i/FPS},{(done+i)/FPS})')
                    enc.stdin.write(pg.screenshot(type='jpeg',quality=88))
                done+=n
            enc.stdin.close(); assert enc.wait()==0
            if has:
                args=[]; flt=''
                for k,(name,n) in enumerate(zip(names,frames)):
                    args+=['-i',name]; flt+=f'[{k+1}:a]apad,atrim=0:{n/FPS},asetpts=N/SR/TB[a{k}];'
                flt+=''.join(f'[a{k}]' for k in range(len(frames)))+f'concat=n={len(frames)}:v=0:a=1[a]'
                ff('-i','parts/v.mp4',*args,'-filter_complex',flt,'-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-ar','48000',str(out))
                os.remove('parts/v.mp4')
            else: os.rename('parts/v.mp4',out)
            print('scene',s,round(total/FPS,1),'s',flush=True)
        b.close()
    pathlib.Path('parts/list.txt').write_text(''.join(f"file '{s:02}.mp4'\n" for s in range(1,len(S)+1)))
    ff('-f','concat','-safe','0','-i','parts/list.txt','-c','copy','-movflags','+faststart','episode01.mp4')
    print('DONE',round(length('episode01.mp4'),1),'s')

if __name__=='__main__': main()
