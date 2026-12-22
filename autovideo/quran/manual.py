#!/usr/bin/env python3
"""أداة محلية لضبط التلاوة يدويًا (سيرفر على 127.0.0.1:8769 وصفحته جوّاه).

مش جزء من اللوحة: الأداة دي بتفتح صفحتها بنفسها، والصفحة مكتوبة هنا زي ما
كانت في النسخة القديمة بالحرف.
"""
import json, re, urllib.request, urllib.parse, mimetypes, subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from autovideo import config

BASE=Path(config.BASE)
CONFIG=BASE/"config.json"
WORK=BASE/"work"/"quran_manual"
AUDIO_DIR=WORK/"audio"
BG_DIR=WORK/"backgrounds"
OUT_DIR=WORK/"edited"
SETTINGS=BASE/"quran_manual_settings.json"
HOST,PORT="127.0.0.1",8769
SURAHS=[(1,"Al Fatihah"),(100,"Al Adiyat"),(101,"Al Qari'ah"),(102,"At Takathur"),(103,"Al Asr"),(104,"Al Humazah"),(105,"Al Fil"),(106,"Quraysh"),(107,"Al Ma'un"),(108,"Al Kawthar"),(109,"Al Kafirun"),(110,"An Nasr"),(111,"Al Masad"),(112,"Al Ikhlas"),(113,"Al Falaq"),(114,"An Nas")]
SITE="https://copyright-free-sadaqah.github.io/Surah/"

def readj(p,d):
    try:return json.loads(p.read_text(encoding="utf-8"))
    except Exception:return d
def writej(p,v):
    p.parent.mkdir(parents=True,exist_ok=True); t=p.with_suffix(p.suffix+".tmp")
    t.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8"); t.replace(p)
def fname(n,title):return f"{n}_{re.sub(r'[^A-Za-z0-9]+','_',title).strip('_')}.mp3"
def get_audio(n, source="sadaqah"):
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    if source == "luhaidan":
        if not 1 <= n <= 114:
            raise ValueError("رقم السورة غير صحيح")
        p = AUDIO_DIR / f"luhaidan_{n:03}.mp3"
        if p.exists():
            if p.stat().st_size > 10000:
                return p
            raise ValueError("ملف موجود صغير؛ لم يتم استبداله حفاظًا عليه")
        url = f"https://cdn.mp3quran.net/audio/muhammad-luhaidan/r1/{n:03}.mp3"
    elif source == "sadaqah":
        if n not in dict(SURAHS):
            raise ValueError("السورة غير متاحة في المصدر القديم")
        title = dict(SURAHS)[n]
        p = AUDIO_DIR / fname(n, title)
        if p.exists() and p.stat().st_size > 10000:
            return p
        url = SITE + urllib.parse.quote(f"{n}. {title}.mp3")
    else:
        raise ValueError("مصدر التسجيل غير معروف")
    req = urllib.request.Request(url, headers={"User-Agent":"AutoVideo-QuranManual/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
    if len(data) < 10000:
        raise ValueError("ملف الصوت المستلم صغير أو غير صالح")
    p.write_bytes(data)
    return p

def get_backgrounds():
    cfg=readj(CONFIG,{})
    key=cfg.get("pixabay_key")
    if not key:raise ValueError("مفتاح Pixabay غير موجود في config.json")
    params=urllib.parse.urlencode({"key":key,"q":"mountains landscape nature","image_type":"photo","orientation":"horizontal","min_width":1280,"safesearch":"true","category":"nature","per_page":25})
    req=urllib.request.Request("https://pixabay.com/api/?"+params,headers={"User-Agent":"AutoVideo-QuranManual/1.0"})
    with urllib.request.urlopen(req,timeout=45) as r:hits=json.loads(r.read().decode()).get("hits",[])
    banned=set("people person man men woman women girl boy child children face portrait couple family dog cat animal statue temple church cross building city street car".split())
    BG_DIR.mkdir(parents=True,exist_ok=True); saved=[]
    for h in hits:
        tags=set(re.findall(r"[a-z]+",str(h.get("tags","")).lower()))
        if tags&banned:continue
        url=h.get("largeImageURL") or h.get("webformatURL")
        if not url:continue
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"AutoVideo-QuranManual/1.0"})
            with urllib.request.urlopen(req,timeout=60) as r:data=r.read()
            if len(data)<10000:continue
            p=BG_DIR/f"pixabay_{h.get('id','image')}.jpg"; p.write_bytes(data)
            saved.append(p.name)
            if len(saved)>=8:break
        except Exception:continue
    if not saved:raise ValueError("لم يتم تنزيل صور؛ تحقق من الإنترنت ومفتاح Pixabay")
    return saved

HTML = r'''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ضبط التلاوة</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#071f19;color:#f6e7b0;font-family:Arial,Tahoma,sans-serif;padding:14px}main{max-width:760px;margin:auto}
.panel{background:linear-gradient(145deg,#0b3327,#10271f);border:1px solid #b99b43;border-radius:16px;padding:15px;margin:12px 0}
h2{text-align:center;color:#e2c66f;margin:8px 0 16px}label{display:block;margin:12px 0 6px}
select,button{width:100%;padding:12px;border-radius:10px;border:1px solid #9d884a;background:#142b23;color:#fff;font-size:16px}button{background:#94782e;color:#fff5d1;font-weight:bold;margin-top:10px}
input[type=range]{display:block;width:100%;height:38px;margin:12px 0; padding:0;background:transparent;accent-color:#e3c45e;cursor:pointer;appearance:none;-webkit-appearance:none}
input[type=range]::-webkit-slider-runnable-track{height:10px;background:#d2bd78;border:1px solid #fff0bd;border-radius:12px}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:28px;height:28px;margin-top:-10px;border:3px solid #fff2bd;border-radius:50%;background:#b58b25}
input[type=range]::-moz-range-track{height:10px;background:#d2bd78;border:1px solid #fff0bd;border-radius:12px}
input[type=range]::-moz-range-thumb{width:24px;height:24px;border:3px solid #fff2bd;border-radius:50%;background:#b58b25}audio{width:100%;margin:12px 0}.small{font-size:12px;color:#c8c09a;line-height:1.7}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.bg{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:10px;border:2px solid transparent}.bg.selected{border-color:#f1d36f}
#status{white-space:pre-wrap;color:#b9e6a5;margin-top:10px}
</style></head><body><main>
<div class="panel"><h2>۞ ضبط التلاوة يدويًا ۞</h2>

<select id="source" hidden><option value="sadaqah">Copyright Free Sadaqah — المصدر القديم</option><option value="luhaidan">محمد اللحيدان — حفص عن عاصم، مرتل (114 سورة)</option></select>
<label>اختر السورة</label><select id="surah"></select><button id="load">تحميل / فتح التسجيل</button><audio id="audio" controls preload="metadata"></audio>
</div>
<div class="panel"><h2>مؤشرا البداية والنهاية العامّان</h2>
<label>بداية المقطع: <b id="startLabel">0%</b></label><input id="start" type="range" min="0" max="98" step=".1" value="0">
<label>نهاية المقطع: <b id="endLabel">100%</b></label><input id="end" type="range" min="2" max="100" step=".1" value="100">
<div class="small">المؤشران يحددان نسبة البداية والنهاية من مدة أي تسجيل. نفس النسبتين تطبّقان على كل السور.</div>
<div class="grid"><button id="preview">معاينة الجزء المحدد</button><button id="stop">إيقاف المعاينة</button></div><button id="save">حفظ المؤشرين العامّين</button><div id="status"></div></div>

</main><script>
const $=x=>document.getElementById(x);let duration=0,stopAt=0,timer=null;
const sadaqahSurahs=[[1,"الفاتحة"],[100,"العاديات"],[101,"القارعة"],[102,"التكاثر"],[103,"العصر"],[104,"الهمزة"],[105,"الفيل"],[106,"قريش"],[107,"الماعون"],[108,"الكوثر"],[109,"الكافرون"],[110,"النصر"],[111,"المسد"],[112,"الإخلاص"],[113,"الفلق"],[114,"الناس"]];
const luhaidanNames=['الفاتحة','البقرة','آل عمران','النساء','المائدة','الأنعام','الأعراف','الأنفال','التوبة','يونس','هود','يوسف','الرعد','إبراهيم','الحجر','النحل','الإسراء','الكهف','مريم','طه','الأنبياء','الحج','المؤمنون','النور','الفرقان','الشعراء','النمل','القصص','العنكبوت','الروم','لقمان','السجدة','الأحزاب','سبأ','فاطر','يس','الصافات','ص','الزمر','غافر','فصلت','الشورى','الزخرف','الدخان','الجاثية','الأحقاف','محمد','الفتح','الحجرات','ق','الذاريات','الطور','النجم','القمر','الرحمن','الواقعة','الحديد','المجادلة','الحشر','الممتحنة','الصف','الجمعة','المنافقون','التغابن','الطلاق','التحريم','الملك','القلم','الحاقة','المعارج','نوح','الجن','المزمل','المدثر','القيامة','الإنسان','المرسلات','النبأ','النازعات','عبس','التكوير','الانفطار','المطففين','الانشقاق','البروج','الطارق','الأعلى','الغاشية','الفجر','البلد','الشمس','الليل','الضحى','الشرح','التين','العلق','القدر','البينة','الزلزلة','العاديات','القارعة','التكاثر','العصر','الهمزة','الفيل','قريش','الماعون','الكوثر','الكافرون','النصر','المسد','الإخلاص','الفلق','الناس'];
const luhaidanSurahs=luhaidanNames.map((name,i)=>[i+1,name]);

function fillSurahs(){
 const isL=$("source").value==="luhaidan";
 $("surah").replaceChildren();
 (isL?luhaidanSurahs:sadaqahSurahs).forEach(x=>{
  let o=document.createElement("option");
  o.value=x[0];o.textContent=x[1];$("surah").append(o);
 });
}
try {
 const saved=localStorage.getItem("quran_manual_source");
 if(saved==="sadaqah" || saved==="luhaidan") $("source").value=saved;
} catch(e) {}
$("source").onchange=()=>{
 try {localStorage.setItem("quran_manual_source",$("source").value)} catch(e) {}
 fillSurahs();
};
fillSurahs();
function msg(s){$("status").textContent=s}
function bounds(){let a=+$("start").value,b=+$("end").value;if(a>=b){if(document.activeElement===$("start"))$("start").value=Math.max(0,b-1);else $("end").value=Math.min(100,a+1)}$("startLabel").textContent=(+$("start").value).toFixed(1)+"%";$("endLabel").textContent=(+$("end").value).toFixed(1)+"%"}
$("start").oninput=bounds;$("end").oninput=bounds;
async function api(path,body){let r=await fetch(path,{method:body?"POST":"GET",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});let j=await r.json();if(!r.ok)throw Error(j.error||"حدث خطأ");return j}
$("load").onclick=async()=>{try{msg("جاري تحميل التسجيل...");let j=await api("/api/audio",{surah:+$("surah").value,source:$("source").value});$("audio").src=j.url;$("audio").load();$("audio").onloadedmetadata=()=>{duration=$("audio").duration;msg("تم فتح التسجيل — المدة: "+duration.toFixed(2)+" ثانية")}}catch(e){msg(e.message)}};
$("preview").onclick=()=>{if(!duration||!$("audio").src){msg("حمّل التسجيل أولًا");return}let a=duration*(+$("start").value)/100;stopAt=duration*(+$("end").value)/100;$("audio").currentTime=a;$("audio").play();if(timer)clearInterval(timer);timer=setInterval(()=>{if($("audio").currentTime>=stopAt){$("audio").pause();clearInterval(timer)}},80)};
$("stop").onclick=()=>{$("audio").pause();if(timer)clearInterval(timer)};
$("save").onclick=async()=>{try{await api("/api/settings",{start:+$("start").value,end:+$("end").value});msg("تم حفظ المؤشرين العامّين")}catch(e){msg(e.message)}};
(async()=>{try{let j=await api("/api/settings");$("start").value=j.start;$("end").value=j.end;bounds()}catch(e){msg(e.message)}})();
</script></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def sendj(self,obj,code=200):
        b=json.dumps(obj,ensure_ascii=False).encode();self.send_response(code);self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def body(self):
        n=min(int(self.headers.get("Content-Length","0")),10000);return json.loads(self.rfile.read(n) or b"{}")
    def do_GET(self):
        if self.path=="/":
            b=HTML.encode();self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
        if self.path=="/api/settings":
            v=readj(SETTINGS,{"start":0,"end":100});self.sendj({"start":max(0,min(98,float(v.get("start",0)))),"end":max(2,min(100,float(v.get("end",100))))});return
        if self.path=="/api/backgrounds":
            self.sendj({"images":[{"name":p.name,"url":"/media/"+urllib.parse.quote(p.name)} for p in sorted(BG_DIR.glob("*.jpg"))]});return
        if self.path.startswith("/edited/"):
            name=Path(urllib.parse.unquote(self.path[8:])).name
            f=OUT_DIR/name
            if not name.endswith(".m4a") or not f.is_file():self.send_error(404);return
            b=f.read_bytes();self.send_response(200);self.send_header("Content-Type","audio/mp4");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
        if self.path.startswith("/media/"):
            name=Path(urllib.parse.unquote(self.path[7:])).name
            f=AUDIO_DIR/name if name.endswith(".mp3") else BG_DIR/name
            if not f.is_file():self.send_error(404);return
            b=f.read_bytes();self.send_response(200);self.send_header("Content-Type",mimetypes.guess_type(str(f))[0] or "application/octet-stream");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
        self.send_error(404)
    def do_POST(self):
        try:
            d=self.body()
            if self.path=="/api/audio":
                n=int(d["surah"]);source=str(d.get("source","sadaqah"))
                if source=="luhaidan" and not 1<=n<=114:raise ValueError("رقم السورة غير صحيح")
                if source=="sadaqah" and n not in dict(SURAHS):raise ValueError("السورة غير متاحة في المصدر القديم")
                if source not in ("sadaqah","luhaidan"):raise ValueError("مصدر التسجيل غير معروف")
                p=get_audio(n,source);self.sendj({"url":"/media/"+urllib.parse.quote(p.name)});return
            if self.path=="/api/settings":
                a=float(d["start"]);b=float(d["end"])
                if not 0<=a<b<=100:raise ValueError("البداية يجب أن تكون أقل من النهاية")
                writej(SETTINGS,{"start":a,"end":b});self.sendj({"ok":True});return
            if self.path=="/api/cut":
                n=int(d["surah"]);source=str(d.get("source","sadaqah"));a=float(d["start"]);b=float(d["end"])
                if source=="luhaidan":
                    if not 1<=n<=114:raise ValueError("رقم السورة غير صحيح")
                    src=AUDIO_DIR/f"luhaidan_{n:03}.mp3"
                elif source=="sadaqah":
                    if n not in dict(SURAHS):raise ValueError("السورة غير متاحة في المصدر القديم")
                    src=AUDIO_DIR/fname(n,dict(SURAHS)[n])
                else:raise ValueError("مصدر التسجيل غير معروف")
                if not 0<=a<b<=100:raise ValueError("تحقق من مؤشري البداية والنهاية")
                if not src.is_file():raise ValueError("حمّل تسجيل السورة أولًا من زر تحميل / فتح التسجيل")
                probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(src)],check=True,capture_output=True,text=True)
                duration=float(probe.stdout.strip());start=duration*a/100;end=duration*b/100
                OUT_DIR.mkdir(parents=True,exist_ok=True)
                stem=f"{src.stem}_cut_{a:g}-{b:g}"
                dest=OUT_DIR/(stem+".m4a");i=2
                while dest.exists():
                    dest=OUT_DIR/(stem+f"_{i}"+".m4a");i+=1
                subprocess.run(["ffmpeg","-nostdin","-hide_banner","-n","-ss",f"{start:.6f}","-i",str(src),"-t",f"{end-start:.6f}","-vn","-c:a","aac","-b:a","128k",str(dest)],check=True,capture_output=True,text=True)
                writej(SETTINGS,{"start":a,"end":b})
                self.sendj({"ok":True,"name":dest.name,"url":"/edited/"+urllib.parse.quote(dest.name),"duration":end-start});return
            if self.path=="/api/backgrounds":
                names=get_backgrounds();self.sendj({"images":[{"name":n,"url":"/media/"+urllib.parse.quote(n)} for n in names]});return
            self.sendj({"error":"مسار غير معروف"},404)
        except Exception as e:self.sendj({"error":str(e)[:220]},400)

if __name__=="__main__":
    WORK.mkdir(parents=True,exist_ok=True)
    print("Quran manual helper: http://127.0.0.1:%d/"%PORT,flush=True)
    print("No video creation, upload, cron, or production guards are changed.",flush=True)
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
