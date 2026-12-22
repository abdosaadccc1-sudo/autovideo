import re, glob, os
SKIP = ("archive", "work", ".repair_test", ".ig_patch", ".pytest", "__pycache__", "tests", "tools", "media_licenses", "adhkar_out", "quote_out")
files = [f for f in glob.glob("**/*", recursive=True)
         if os.path.isfile(f) and f.endswith((".py", ".html", ".js")) and not f.startswith(SKIP)
         and not re.search(r"(^|/)(fix\d*|apply_|add_|rebuild_|final_|full_|force_|inject_|upgrade_|reorganize|safe_ui|build_perfect|enhance_|extract_and|_fix)", f)]
txt = {f: open(f, encoding="utf-8", errors="ignore").read() for f in files}
allt = "\n".join(txt.values())
ui = "\n".join(t for f, t in txt.items() if f.endswith((".html", ".js")) or f in ("panel.py", "ui2_server.py"))
calls = set(re.findall(r'on(?:click|change|input|submit)\s*=\s*\\?["\']\s*(?:return\s+)?([A-Za-z_$][\w$]*)\s*\(', ui))
defs = set(re.findall(r'function\s+([A-Za-z_$][\w$]*)\s*\(', allt))
defs |= set(re.findall(r'(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function|\(|[A-Za-z_$][\w$]*\s*=>)', allt))
defs |= set(re.findall(r'window\.([A-Za-z_$][\w$]*)\s*=', allt))
builtin = {"if", "confirm", "alert", "event", "this", "return", "fetch", "location", "navigator", "document", "window", "setTimeout"}
print("== أزرار بدالة JS مش معرّفة ==")
bad = sorted(c for c in calls if c not in defs and c not in builtin)
print("\n".join(bad) or "لا يوجد")
print("\n== مسارات /api بيناديها الواجهة ومش لاقيلها راوت في السيرفر ==")
client = set(re.findall(r'["\'`](/api/[A-Za-z0-9_/\-]+)', ui))
server_src = "\n".join(t for f, t in txt.items() if f.endswith(".py"))
srv = set(re.findall(r'(?:==\s*|startswith\(\s*|\bin\b[^\n]{0,80}?)["\'](/api/[A-Za-z0-9_/\-]+)', server_src))
for p in sorted(client):
    if not any(p == s or p.startswith(s) or s.startswith(p) for s in srv):
        print(p)
print("\n== دوال متعرّفة مرتين (آخر واحدة هي اللي بتشتغل) ==")
cnt = {}
for n in re.findall(r'function\s+([A-Za-z_$][\w$]*)\s*\(', ui):
    cnt[n] = cnt.get(n, 0) + 1
print("\n".join("%s x%d" % (k, v) for k, v in sorted(cnt.items()) if v > 1) or "لا يوجد")
