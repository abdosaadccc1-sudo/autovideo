#!/usr/bin/env python3
"""يجمع ملفات الكود بس (.py و .sh) في ملف واحد للفحص. مبياخدش أي ملف json (المفاتيح والتوكنات)،
وبيخفي أي مفتاح مكتوب جوه الكود. مبيغيرش حاجة في المشروع."""
import glob, os, re

BASE = os.path.expanduser("~/autovideo")
OUT = os.path.expanduser("~/storage/downloads/code_now.txt")
RULES = [
    (r"AIza[0-9A-Za-z_\-]{20,}|EAA[0-9A-Za-z]{30,}|ya29\.[0-9A-Za-z_\-]+|1//[0-9A-Za-z_\-]{20,}|GOCSPX-[0-9A-Za-z_\-]+", "***"),
    (r"(?i)((?:key|secret|token|password)[\w]*[\"']?\s*[:=]\s*[\"'])[A-Za-z0-9_\-\.!/+*]{12,}([\"'])", r"\1***\2"),
]
files = sorted(glob.glob(BASE + "/*.py") + glob.glob(BASE + "/*.sh"))
parts = []
for f in files:
    if os.path.basename(f) == os.path.basename(__file__):
        continue
    s = open(f, encoding="utf-8", errors="replace").read()
    for rx, new in RULES:
        s = re.sub(rx, new, s)
    parts.append("\n=== ./%s\n%s\n" % (os.path.basename(f), s))
open(OUT, "w", encoding="utf-8").write("".join(parts))
print("✅ اتعمل code_now.txt في التنزيلات، عدد الملفات:", len(parts))
