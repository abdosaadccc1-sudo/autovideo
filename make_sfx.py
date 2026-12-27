#!/usr/bin/env python3
"""ينشئ مؤثرات صوتية (sfx/*.wav) بـ ffmpeg فقط."""
import os, subprocess, sys
H = os.path.expanduser("~/autovideo")
SFX = os.path.join(H, "sfx")
FORCE = "--force" in sys.argv
os.makedirs(SFX, exist_ok=True)

def ff(out, *args):
    if os.path.exists(out) and not FORCE:
        print("موجود:", os.path.basename(out)); return
    cmd = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", *args, out]
    try:
        subprocess.run(cmd, check=True, timeout=300)
        print("تم:", os.path.basename(out))
    except Exception as e:
        print("فشل:", os.path.basename(out), repr(e)[:100])

def aeval(expr, d):
    return ["-f", "lavfi", "-i", "aevalsrc=%s:s=44100:d=%s" % (expr.replace(",", "\\,"), d)]

# نبض قلب
ff(os.path.join(SFX, "heartbeat.wav"),
   *aeval("sin(2*PI*52*t)*(exp(-16*mod(t,0.9))+0.6*gt(mod(t,0.9),0.28)*exp(-16*(mod(t,0.9)-0.28)))*0.9", 4))
# ضربة عميقة
ff(os.path.join(SFX, "boom.wav"), *aeval("sin(2*PI*(40+40*exp(-9*t))*t)*exp(-2.6*t)", 2.5))
# صعود توتر
ff(os.path.join(SFX, "riser.wav"), "-f", "lavfi", "-i", "anoisesrc=d=3:c=pink:a=0.6",
   "-af", "bandpass=f=900:width_type=h:w=700,afade=t=in:d=2.6,afade=t=out:st=2.6:d=0.4,volume=4")
# رنين مخيف
ff(os.path.join(SFX, "shimmer.wav"), "-f", "lavfi", "-i", "sine=f=1760:d=4", "-f", "lavfi", "-i", "sine=f=1865:d=4",
   "-filter_complex", "[0][1]amix=inputs=2:normalize=0,vibrato=f=5:d=0.7,afade=t=in:d=1.5,afade=t=out:st=2.2:d=1.8,volume=0.7")
# ريح وهمس
ff(os.path.join(SFX, "wind.wav"), "-f", "lavfi", "-i", "anoisesrc=d=5:c=pink:a=0.7",
   "-af", "bandpass=f=1100:width_type=h:w=900,volume=2.5,tremolo=f=0.6:d=0.9,afade=t=in:d=1.5,afade=t=out:st=3.2:d=1.8")
print("خلاص. ملفات المؤثرات في", H)
