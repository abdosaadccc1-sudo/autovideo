import sys, os, glob, json, subprocess, urllib.request, time, shutil
from PIL import ImageFont
import quran_bg
import media_licenses

UA = "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36"
W, H = 1280, 720
WORK = os.path.expanduser("~/autovideo/work/quran")
os.makedirs(WORK, exist_ok=True)

def get(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(r, timeout=90).read()

def find_font():
    c = [os.path.expanduser("~/autovideo/font.ttf")]
    c += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    for f in c:
        if os.path.exists(f):
            return f
    raise SystemExit("no arabic font found")

FONT = find_font()
FAMILY = ImageFont.truetype(FONT, 20).getname()[0]
FONTDIR = os.path.join(WORK, "fonts")

NOTE = [
    "بَعِيدًا عَنِ المُحْتَوَى العِلْمِيِّ لِلصَّفْحَةِ",
    "نَنْشُرُ يَوْمِيًّا صَبَاحًا وَمَسَاءً القُرْآنَ الكَرِيمَ",
    "صَدَقَةً جَارِيَةً عَلَى أَرْوَاحِنَا وَأَرْوَاحِ المُسْلِمِينَ",
    "وَنَنْشُرُ رِيلز يَوْمِيًّا لِتَذْكِيرِكُمْ بِالأَذْكَارِ",
    "حَفِظَكُمُ اللهُ وَرَعَاكُمْ",
    "لِيَكُونَ المُحْتَوَى عِلْمًا نَافِعًا إِنْ شَاءَ اللهُ",
]

def _note_ass(path, dur):
    import re
    end = "%d:%02d:%05.2f" % (dur // 3600, dur % 3600 // 60, dur % 60)
    lines = [re.sub(r"[^\u0600-\u06FF\s]", "", l).strip() for l in NOTE]
    rows = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H, "WrapStyle: 0", "",
            "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
            "Style: note,%s,40,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,2,5,80,80,40,1" % FAMILY, "",
            "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
            "Dialogue: 0,0:00:00.00,%s,note,,0,0,0,,%s" % (end, "\\N\\N".join(lines))]
    open(path, "w", encoding="utf-8").write("\n".join(rows) + "\n")

def make_ass(text, title, num, path, dur):
    if "--note" in sys.argv or os.environ.get("AV_NOTE"):
        return _note_ass(path, dur)
    """نص الآية بالتشكيل فوق الخلفية (libass بيشكّل العربي صح)."""
    n = len(text)
    size = 66 if n < 90 else 56 if n < 180 else 46 if n < 350 else 36 if n < 650 else 28
    end = "%d:%02d:%05.2f" % (dur // 3600, dur % 3600 // 60, dur % 60)
    style = "Style: %s,%s,%d,%s,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,2,%d,90,90,%d,1"
    rows = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H, "WrapStyle: 0", "",
            "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
            style % ("ayah", FAMILY, size, "&H00FFFFFF", 5, 40),
            style % ("title", FAMILY, 38, "&H0037AFD4", 8, 35),
            style % ("num", FAMILY, 32, "&H0037AFD4", 2, 35), "",
            "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]
    for st, t in (("title", title), ("ayah", text), ("num", "آية %d" % num)):
        t = t.replace("\ufeff", "").replace("{", "(").replace("}", ")").strip()
        rows.append("Dialogue: 0,0:00:00.00,%s,%s,,0,0,0,,{\\fad(300,300)}%s" % (end, st, t))
    open(path, "w", encoding="utf-8").write("\n".join(rows) + "\n")

def duration(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", path]).decode().strip())

def make_segment(bg, kind, mp3, ass, seg, dur):
    shade = "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.35:t=fill"
    tail = "%s,ass=%s:fontsdir=%s,format=yuv420p" % (shade, ass, FONTDIR)
    if kind == "video":
        src = ["-stream_loop", "-1", "-i", bg]
        vf = "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=25,%s" % (W, H, W, H, tail)
    else:
        src = ["-i", bg]
        frames = int(dur * 25) + 2
        vf = ("scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
              "zoompan=z='1+0.15*on/%d':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:s=%dx%d:fps=25,%s"
              % (frames, frames, W, H, tail))
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error"] + src + ["-i", mp3,
                    "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", "apad", "-t", "%.2f" % dur,
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "25",
                    "-c:a", "aac", "-ar", "44100", "-ac", "2", seg], check=True)

REC_NAMES = {"Abdul_Basit_Murattal_192kbps": "الشيخ عبدالباسط عبدالصمد (مرتل)",
    "Abdul_Basit_Mujawwad_128kbps": "الشيخ عبدالباسط عبدالصمد (مجوّد)",
    "Husary_128kbps": "الشيخ محمود خليل الحصري",
    "Minshawy_Murattal_128kbps": "الشيخ محمد صديق المنشاوي",
    "Maher_AlMuaiqly_64kbps": "الشيخ ماهر المعيقلي",
    "Alafasy_128kbps": "الشيخ مشاري العفاسي"}

def cfg():
    return json.load(open(os.path.expanduser("~/autovideo/config.json"), encoding="utf-8"))

def fb_upload(path, title, desc):
    try:
        import uploaders
        job = {'title': title, 'description': desc, 'fb_upload_uncertain': False}
        vid = uploaders.upload_facebook(job, path, st=None)
        return bool(vid)
    except Exception:
        return False
def yt_upload(path, title, desc):
    try:
        import uploaders
        c = cfg()
        job = {'title': title, 'description': desc, 'tags': [], 'yt_upload_uncertain': False}
        vid = uploaders.upload_youtube(job, path, st=None)
        return bool(vid)
    except Exception as e:
        print('YT UPLOAD ERROR:', repr(e)[:300], flush=True)
        return False
def ig_upload(path, title, caption=None):
    try:
        import uploaders
        c = cfg()
        uploaders.CFG.update(c)
        job = {'title': title, 'description': caption or title, 'hashtags': []}
        vid = uploaders.upload_instagram(job, path, st=None)
        return bool(vid)
    except Exception as e:
        print("IG ERROR:", type(e).__name__, str(e)[:400], flush=True)
        return False
def qnotify(msg):
    try:
        subprocess.run(["termux-notification", "--title", "AutoVideo", "--content", msg[:300],
                        "--priority", "high", "--sound", "--vibrate", "400,200,400"], timeout=15)
    except Exception:
        pass

def tt_upload(path, desc):
    try:
        df = os.path.expanduser("~/autovideo/tiktok_quran_desc.txt")
        open(df, "w", encoding="utf-8").write(desc[:150])
        r = subprocess.run([sys.executable, "-u", os.path.expanduser("~/autovideo/tiktok_upload.py"), path, df],
                           capture_output=True, text=True, timeout=3600)
        print("TT:", r.returncode, (r.stdout + r.stderr).strip()[-150:].replace("\n", " | "), flush=True)
        return r.returncode == 0
    except Exception as e:
        print("TT failed:", repr(e)[:120], flush=True)
        return False

def main():
    import fcntl
    import mp3quran
    global _LOCK
    _LOCK = open(os.path.expanduser("~/autovideo/.quran_video_lock"), "w")
    try:
        fcntl.flock(_LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("فيه فيديو قرآن تاني شغال دلوقتي", flush=True)
        sys.exit(3)
    flags = [x for x in sys.argv[1:] if x.startswith("--")]
    if "--note" in flags: os.environ["AV_NOTE"] = "1"
    sys.argv = [x for x in sys.argv if not x.startswith("--")]
    s, a1, a2, rec = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    out = sys.argv[5] if len(sys.argv) > 5 else ""
    if a2 < a1 or a2 - a1 + 1 > 15:
        raise SystemExit("max 15 ayat and to>=from")
    rec_item, rec_timing = mp3quran.validate_range(rec, s, a1, a2)
    who = rec_item["reciter"] + " (" + rec_item["rewaya"] + ")"
    data = json.loads(get("https://api.alquran.cloud/v1/surah/%d/quran-uthmani" % s))["data"]
    title = data["name"]
    ayat = {x["numberInSurah"]: x["text"] for x in data["ayahs"]}
    if a1 < 1 or a2 not in ayat:
        raise SystemExit("ayah out of range, surah has %d" % len(ayat))
    os.makedirs(FONTDIR, exist_ok=True)
    shutil.copyfile(FONT, os.path.join(FONTDIR, os.path.basename(FONT)))
    media_ledger_id = media_licenses.new_video_id()
    def record_quran_background(asset):
        asset.update({
            "topic": title,
            "surah": s,
            "ayah_from": a1,
            "ayah_to": a2,
            "media_ledger_id": media_ledger_id
        })
        media_licenses.record_asset(media_ledger_id, asset)

    backgrounds = quran_bg.pick(
        cfg(), a2 - a1 + 1, WORK,
        asset_callback=record_quran_background
    )
    segs = []
    for i, n in enumerate(range(a1, a2 + 1)):
        txt = ayat[n].replace("\ufeff", "")
        if n == 1 and s not in (1, 9):
            txt = " ".join(txt.split()[4:])
        mp3 = mp3quran.clip_ayah(rec_item, s, n, rec_timing)
        ass = "%s/%03d%03d.ass" % (WORK, s, n)
        seg = "%s/%03d%03d.mp4" % (WORK, s, n)
        audio_url = rec_item["server"] + "%03d.mp3" % s

        media_licenses.record_asset(media_ledger_id, {
            "asset_type": "audio",
            "role": "quran_recitation",
            "provider": "mp3quran",
            "source_id": "mp3q:%d:%03d:%03d" % (rec_item["id"], s, n),
            "source_url": audio_url,
            "download_url": audio_url,
            "reciter_id": rec_item["reciter_id"],
            "recording_id": rec_item["id"],
            "reciter_name": who,
            "riwaya": rec_item["rewaya"],
            "local_file": mp3,
            "surah": s,
            "ayah": n,
            "license_status": "review_required",
            "rights_note": "مصدر التسجيل MP3Quran؛ لم يتم التحقق من ترخيص إعادة النشر. ذكر المصدر ليس إثباتًا للإذن."
        })

        dur = duration(mp3) + 0.4
        make_ass(txt, title, n, ass, dur)
        bg, kind = backgrounds[i % len(backgrounds)]
        make_segment(bg, kind, mp3, ass, seg, dur)
        segs.append(seg)
        print("ayah", n, "done", flush=True)
    lst = WORK + "/list.txt"
    open(lst, "w").write("".join("file '%s'\n" % x for x in segs))
    if not out:
        d = WORK if "--nosave" in flags else os.path.expanduser("~/storage/movies")
        os.makedirs(d, exist_ok=True)
        out = "%s/quran_%d_%d-%d_%s.mp4" % (d, s, a1, a2, time.strftime("%H%M"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out], check=True)
    print("OUT:", out, flush=True)
    ptitle = "%s | الآيات %d-%d | %s" % (title, a1, a2, who)
    import quran_text
    pdesc = quran_text.build_description(title, a1, a2, who, "MP3Quran")
    tdesc = quran_text.short_description(title, a1, a2, who)
    igcap = quran_text.ig_caption(title, a1, a2, who)
    try:
        if "--ig" in flags and duration(out) > 58:
            flags.remove("--ig")
            print("IG SKIPPED: الفيديو أطول من 90 ثانية", flush=True)
    except Exception as e:
        print("IG length check failed:", repr(e)[:100], flush=True)
    results = []
    if "--fb" in flags:
        results.append(fb_upload(out, ptitle, pdesc))
    if "--yt" in flags:
        results.append(yt_upload(out, ptitle, pdesc))
    if "--tt" in flags:
        results.append(tt_upload(out, tdesc))
    if "--ig" in flags:
        results.append(ig_upload(out, ptitle, igcap))
    for f in segs + [b for b, _ in backgrounds]:
        try:
            os.remove(f)
        except OSError:
            pass

    if "--nosave" in flags and all(results):
        try:
            os.remove(out)
        except OSError:
            pass
    names = [n for k, n in (("fb", "فيسبوك"), ("yt", "يوتيوب"), ("tt", "تيك توك"), ("ig", "إنستجرام")) if "--" + k in flags]
    failed = [n for n, ok in zip(names, results) if not ok]
    if failed and "--nosave" in flags and os.path.exists(out):
        d = os.path.expanduser("~/storage/movies")
        os.makedirs(d, exist_ok=True)
        out = shutil.move(out, os.path.join(d, os.path.basename(out)))
    if results and not any(results):
        qnotify("❌ فشل رفع فيديو القرآن على: " + "، ".join(failed) + " - الفيديو محفوظ في Movies")
        print("FAILED: كل الرفع فشل، الفيديو موجود في", out, flush=True)
        sys.exit(2)
    try:
        hp = os.path.expanduser("~/autovideo/history.json")
        try:
            h = json.load(open(hp, encoding="utf-8"))
        except Exception:
            h = []
        order = [p for p in ("fb", "yt", "tt", "ig") if "--" + p in flags]
        res = dict(zip(order, results))
        h.append({"id": int(time.time()), "date": time.strftime("%Y-%m-%d %H:%M"),
                  "title": ptitle, "topic": ptitle, "scenes": a2 - a1 + 1,
                  "yt": "ok" if res.get("yt") else None, "fb": "ok" if res.get("fb") else None,
                  "tt": bool(res.get("tt")), "ig": bool(res.get("ig")),
                  "want": {"yt": "yt" in order, "fb": "fb" in order, "tt": "tt" in order, "ig": "ig" in order},
                  "platform_copy": {
                      "youtube": {"title": ptitle, "description": pdesc, "tags": []},
                      "facebook": {"title": ptitle, "description": pdesc},
                      "instagram": {"caption": igcap},
                      "tiktok": {"text": tdesc}},
                  "saved": out if os.path.exists(out) else None, "quran": True,
                  "q": {"surah": s, "from": a1, "to": a2, "reciter": rec}})
        json.dump(h[-300:], open(hp, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception as e:
        print("history failed:", repr(e)[:100], flush=True)
    if any(results):
        try:
            import quran_pick
            quran_pick.add_hist(s, a1, a2, rec)
        except Exception as e:
            print("history failed:", repr(e)[:100], flush=True)

    try:
        upload_order = [x for x in ("fb", "yt", "tt", "ig") if "--" + x in flags]
        media_licenses.finalize_video(media_ledger_id, {
            "content_type": "quran_video",
            "title": ptitle,
            "surah_number": s,
            "surah_name": title,
            "ayah_from": a1,
            "ayah_to": a2,
            "reciter_id": rec,
            "reciter_name": who,
            "output_path": out if os.path.exists(out) else None,
            "requested_platforms": upload_order,
            "upload_results": dict(zip(upload_order, results))
        })
        print("Media rights ledger finalized", flush=True)
    except Exception as e:
        print("Media ledger finalize failed; pending recovery:", repr(e)[:120], flush=True)
    if failed:
        print("UPLOAD FAILED:", "، ".join(failed), "| الفيديو:", out, flush=True)
        qnotify("⚠️ فيديو القرآن: فشل الرفع على " + "، ".join(failed) + " - ارفعه يدوي من Movies")
    else:
        qnotify("✅ فيديو القرآن جاهز: %s (آية %d-%d)" % (title, a1, a2))
    print("DONE", flush=True)


try:
    main()
except BaseException as e:
    if not (isinstance(e, SystemExit) and e.code in (2, 3)):
        qnotify("❌ فشل فيديو القرآن: " + repr(e)[:150])
    raise
