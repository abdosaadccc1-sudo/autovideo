"""فحص ثابت لنداءات الدوال جوه الحزمة مقابل تعريفاتها.

الغرض: التقاط أخطاء النقل (porting) اللي الكومبايل مش بيمسكها، زي نداء دالة
بعدد أرجل أو أسماء كلمات مفتاحية مش مطابقة لتعريفها. الحالة اللي الملف ده
اتولد منها: `notify("نص")` بينما `notify(title, msg, ...)`.

مش بيفحص كل حاجة: النداءات اللي بتروح لمكتبات خارجية أو لدوال بتاخد
*args/**kwargs أو اللي بتتمرر كمتغيرات بتتخطى. اللي بيفحصه بيغطي نداءات
دوال الحزمة نفسها، بما فيها الميثودز اللي بتتنادى على self أو على كائن
اتعمل من كلاس معروف في نفس الموديول.
"""
import ast
import os
from collections import Counter


def modname(pkg_dir, path):
    rel = os.path.relpath(path, pkg_dir)
    parts = rel[:-3].split(os.sep)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return "autovideo." + ".".join(parts)


def collect(pkg_dir):
    """{اسم الموديول: (المسار, المصدر)} لكل ملفات .py في الحزمة."""
    out = {}
    for root, dirs, files in os.walk(pkg_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for f in sorted(files):
            if f.endswith(".py"):
                p = os.path.join(root, f)
                with open(p, encoding="utf-8") as fh:
                    out[modname(pkg_dir, p)] = (p, fh.read())
    return out


def signature(node):
    a = node.args
    return {"pos": [x.arg for x in a.posonlyargs + a.args],
            "ndef": len(a.defaults),
            "kwonly": [x.arg for x in a.kwonlyargs],
            "vararg": a.vararg is not None,
            "kwarg": a.kwarg is not None}


def _defs(trees):
    defs = {}
    for m, tree in trees.items():
        d = {}
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                d[n.name] = signature(n)
            elif isinstance(n, ast.ClassDef):
                for c in n.body:
                    if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        e = signature(c)
                        e["static"] = any(
                            isinstance(dec, ast.Name) and dec.id == "staticmethod"
                            for dec in c.decorator_list)
                        d[n.name + "." + c.name] = e
        defs[m] = d
    return defs


def _locals(m, tree, defs, mods):
    names = {k: (m, k) for k in defs[m] if "." not in k}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("autovideo"):
            for a in n.names:
                target = n.module + "." + a.name
                if target in mods:                       # موديول مستورد كاسم
                    names[a.asname or a.name] = ("MODULE", target)
                elif target in defs:                     # دالة في موديول فرعي
                    names[a.asname or a.name] = (target, a.name)
                elif a.name in defs.get(n.module, {}):   # دالة في نفس الموديول
                    names[a.asname or a.name] = (n.module, a.name)
    return names


def _instances(tree):
    seen = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
            fn = n.value.func
            cls = fn.id if isinstance(fn, ast.Name) else (
                fn.attr if isinstance(fn, ast.Attribute) else None)
            for t in n.targets:
                if isinstance(t, ast.Name) and cls:
                    seen.setdefault(t.id, Counter())[cls] += 1
    return {k: c.most_common(1)[0][0] for k, c in seen.items() if len(c) == 1}


def _selfmap(tree):
    d = {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            for c in n.body:
                if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) and c.args.args:
                    d[(c.name, c.args.args[0].arg)] = n.name
    return d


def scan(sources):
    """(المشاكل, عدد النداءات المفحوصة, عدد اللي اتخطى)."""
    trees = {m: ast.parse(src, path) for m, (path, src) in sources.items()}
    defs = _defs(trees)
    problems, checked, skipped = [], 0, 0
    for m, tree in sorted(trees.items()):
        path = sources[m][0]
        names = _locals(m, tree, defs, sources)
        inst = _instances(tree)
        selfmap = _selfmap(tree)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            target = None
            if isinstance(f, ast.Name) and f.id in names and names[f.id][0] != "MODULE":
                target = names[f.id]
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                base = f.value.id
                ent = names.get(base)
                if ent and ent[0] == "MODULE":
                    if f.attr in defs.get(ent[1], {}):
                        target = (ent[1], f.attr)
                elif base in inst and inst[base] + "." + f.attr in defs.get(m, {}):
                    target = (m, inst[base] + "." + f.attr)
                elif (f.attr, base) in selfmap and \
                        selfmap[(f.attr, base)] + "." + f.attr in defs.get(m, {}):
                    target = (m, selfmap[(f.attr, base)] + "." + f.attr)
            if not target:
                skipped += 1
                continue
            s = defs[target[0]].get(target[1])
            if s and "." in target[1] and not s.get("static") and s["pos"]:
                s = dict(s)
                s["pos"] = s["pos"][1:]          # self متبعت أصلاً
            if not s or s["vararg"] or s["kwarg"]:
                skipped += 1
                continue
            if any(isinstance(a, ast.Starred) for a in n.args) or \
                    any(k.arg is None for k in n.keywords):
                skipped += 1
                continue
            checked += 1
            npos = len(n.args)
            kws = [k.arg for k in n.keywords]
            where = "%s:%d %s.%s" % (path, n.lineno, target[0].split(".")[-1], target[1])
            if npos > len(s["pos"]):
                problems.append("%s: too many positional arguments (%d > %d)"
                                % (where, npos, len(s["pos"])))
                continue
            required = s["pos"][:len(s["pos"]) - s["ndef"]]
            missing = [x for x in required[npos:] if x not in kws]
            if missing:
                problems.append("%s: missing required argument(s) %s (got %d positional, kw=%s)"
                                % (where, missing, npos, kws))
            for k in kws:
                if k in s["pos"][:npos]:
                    problems.append("%s: %r passed both positionally and by keyword"
                                    % (where, k))
                elif k not in s["pos"] and k not in s["kwonly"]:
                    problems.append("%s: unexpected keyword %r (accepts %s)"
                                    % (where, k, s["pos"] + s["kwonly"]))
    return problems, checked, skipped
