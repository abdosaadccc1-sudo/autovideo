"""فحص إدخالات كلاودفلير واحدة واحدة: أي حساب بيروت فعلاً وأي واحد بايظ.

التشخيص بس: بيبعت طلب صغير للموديل لكل إدخال في `cf_pool` وبيطبع النتيجة.
مابيكتبش أي صورة في الريبو، ومابيطبعش توكنات — أول ٨ حروف من رقم الحساب بس.
"""
import json
import os

import requests

from autovideo import config


def _entries(cfg):
    """نفس ترتيب cover_ai: cf_pool الأول، وبعده التوكنات المفردة."""
    from autovideo.stories.cover_ai import _candidates
    return [(t, a) for t, a, _lbl in _candidates(cfg)]


def probe(cfg=None, log=print):
    cfg = config.CFG if cfg is None else cfg
    model = str(cfg.get("cf_model") or "@cf/black-forest-labs/flux-1-schnell")
    rows = []
    entries = _entries(cfg)
    log("CF PROBE: %d entries, model=%s" % (len(entries), model))
    from autovideo.media import cf_image
    for i, (tok, acc) in enumerate(entries, 1):
        try:
            cf_image.reset()
        except Exception:
            pass
        url = "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s" % (acc, model)
        try:
            r = requests.post(url, headers={"Authorization": "Bearer %s" % tok},
                              json={"prompt": "a red apple on a table", "steps": 4},
                              timeout=60)
            body = (r.text or "")[:300]
            ok = r.status_code == 200
            rows.append({"entry": i, "account": str(acc)[:8] + "...",
                         "status": r.status_code, "ok": ok, "body": body})
            log("CF PROBE entry %d (%s...): HTTP %s %s"
                % (i, str(acc)[:8], r.status_code, "" if ok else body))
        except Exception as e:
            rows.append({"entry": i, "account": str(acc)[:8] + "...",
                         "status": 0, "ok": False, "body": repr(e)[:200]})
            log("CF PROBE entry %d (%s...): ERROR %r" % (i, str(acc)[:8], e))
    return rows


def main(argv=None):
    rows = probe()
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    md = ["### فحص إدخالات كلاودفلير", "",
          "| # | الحساب | HTTP | شغال | رسالة |", "| --- | --- | --- | --- | --- |"]
    for r in rows:
        msg = str(r.get("body", "")).replace("|", "/").replace("\n", " ")[:180]
        md.append("| %d | %s | %s | %s | %s |"
                  % (r["entry"], r["account"], r["status"], "✅" if r["ok"] else "❌", msg))
    text = "\n".join(md) + "\n"
    print(text)
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    main()
