"""أدوات مشتركة للاختبارات: استيراد الحزمة، وردود HTTP وهمية."""
import os
import sys
import tempfile
from pathlib import Path

# قفل السلوت اليومي بيتقري من history.json الحقيقي. الاختبارات بتشغّل المسارات
# بمخرجات وهمية، فبتقفل القفل ده عشان سجل الإنتاج مايوقفش تشغيل وهمي.
os.environ.setdefault("AV_NO_SLOT_GUARD", "1")

# اقتراحات بحث الناس بتحتاج شبكة. الاختبارات بتقفلها عشان تفضل معزولة وسريعة.
os.environ.setdefault("AV_NO_TOPIC_SEARCH", "1")

# ملفات الإنتاج (سجل الأخطاء، السجل، الحالة) بتتحوّل لمجلد مؤقت قبل أي
# استيراد للموديولات: الاختبارات كانت بتكتب فشل وهمي ونشر وهمي في ملفات
# الريبو الحقيقية، وأي لوحة أو تقرير بيقراها كان بيقول كلام غلط.
# المتغيّرات بتتقرا وقت استيراد الموديول، فالسطر ده لازم يسبق الاستيرادات.
_TMP = Path(tempfile.mkdtemp(prefix="av-tests-"))
for _var, _name in (("AV_UPLOAD_LOG", "upload_errors.jsonl"),
                    ("AV_HISTORY_FILE", "history.json"),
                    ("AV_STATE_FILE", "state.json")):
    os.environ.setdefault(_var, str(_TMP / _name))

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import requests  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text="", ok=None):
        self.status_code = status_code
        self.payload = payload or {}
        self.headers = headers or {}
        self.text = text
        self._ok = (200 <= status_code < 400) if ok is None else ok

    @property
    def ok(self):
        return self._ok

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("HTTP %s" % self.status_code, response=self)


class FakeRequests:
    """بديل لموديول requests: بيسجل النداءات وبيرد بالردود اللي تتحدد."""

    RequestException = requests.RequestException
    HTTPError = requests.HTTPError
    ConnectionError = requests.ConnectionError

    def __init__(self):
        self.calls = []
        self.post_fn = lambda url, **k: FakeResponse(200, {})
        self.put_fn = lambda url, **k: FakeResponse(200, {})
        self.get_fn = lambda url, **k: FakeResponse(200, {})
        self.delete_fn = lambda url, **k: FakeResponse(204, {})

    def post(self, url, *a, **k):
        self.calls.append(("post", url))
        return self.post_fn(url, **k)

    def put(self, url, *a, **k):
        self.calls.append(("put", url))
        return self.put_fn(url, **k)

    def get(self, url, *a, **k):
        self.calls.append(("get", url))
        return self.get_fn(url, **k)

    def delete(self, url, *a, **k):
        self.calls.append(("delete", url))
        return self.delete_fn(url, **k)


def temp_video(dirname, name="final.mp4", size=5000):
    p = Path(dirname) / name
    p.write_bytes(b"x" * size)
    return str(p)


def tempdir():
    return tempfile.TemporaryDirectory()
