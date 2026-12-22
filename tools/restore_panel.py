import glob, os, shutil, ast, time
home = os.path.expanduser("~")
cands = []
for d in sorted(glob.glob(home + "/autovideo_archive_*")):
    cands += sorted(glob.glob(d + "/panel*"))
cands = [c for c in cands if os.path.isfile(c)]
if not cands:
    print("مفيش نسخ في الأرشيف. جرّب: git log --oneline -- panel.py")
    raise SystemExit
for i, c in enumerate(cands):
    print(i, c.replace(home, "~"), time.strftime("%H:%M", time.localtime(os.path.getmtime(c))))
n = int(input("رقم النسخة: "))
src = cands[n]
ast.parse(open(src).read())
shutil.copy("panel.py", "panel.py.before_restore")
shutil.copy(src, "panel.py")
print("تم. الحالية اتحفظت في panel.py.before_restore")
