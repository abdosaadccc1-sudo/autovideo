"""Manual, non-production smoke test for Z.AI GLM-4.7-Flash Arabic output.

Requires ZAI_API_KEY in the environment. Does not change AutoVideo's active provider.
Run: python -m autovideo.script.glm_smoke
"""
import os
import sys

import requests

API_URL = "https://api.z.ai/api/paas/v4/chat/completions"
MODEL = "glm-4.7-flash"
TIMEOUT = 35


def request_payload(api_key, http=requests):
    if not api_key:
        raise ValueError("ZAI_API_KEY is not configured")
    response = http.post(
        API_URL,
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        json={
            "model": MODEL,
            "messages": [
                {"role": "system", "content": "اكتب بالعربية الفصحى الواضحة، ولا تضف حقائق غير مطلوبة."},
                {"role": "user", "content": "اكتب جملة عربية سليمة من 12 إلى 20 كلمة عن أهمية تنظيم الوقت، دون اقتباس أو ادعاء ديني."},
            ],
            "temperature": 0.2,
            "max_tokens": 120,
        },
        timeout=TIMEOUT,
    )
    if response.status_code >= 400:
        raise RuntimeError("Z.AI API returned HTTP %s" % response.status_code)
    data = response.json()
    choices = (data or {}).get("choices") or []
    message = (choices[0] or {}).get("message") if choices else None
    text = str((message or {}).get("content") or "").strip()
    if not text:
        raise RuntimeError("GLM returned an empty response")
    arabic_chars = sum(1 for ch in text if "\u0600" <= ch <= "\u06ff")
    if arabic_chars < 8:
        raise RuntimeError("GLM response contains too little Arabic text")
    return text


def main():
    key = os.environ.get("ZAI_API_KEY", "").strip()
    try:
        answer = request_payload(key)
    except Exception as exc:
        print("GLM smoke test failed: %s" % type(exc).__name__, file=sys.stderr)
        if isinstance(exc, ValueError):
            print(str(exc), file=sys.stderr)
        return 1
    print("MODEL=%s" % MODEL)
    print("ARABIC_OUTPUT_OK")
    print(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())