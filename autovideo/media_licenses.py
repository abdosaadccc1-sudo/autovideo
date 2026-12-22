"""سجل مصادر وتراخيص الوسائط لكل فيديو.

كل أصل (خلفية، تلاوة) بيتسجل بمعرّفه ومصدره وحالة ترخيصه. الأصل اللي
ترخيصه مش متأكد بيفضل "review_required" ومش بيتحوّل لـ"verified" لوحده.

list_pending و load_video القديمين اتشالوا: مكانوش مستخدمين في أي مكان
(كانوا في قائمة الكود الميت).
"""
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from autovideo import config

ROOT = os.path.join(config.BASE, "media_licenses")
STATUSES = {"verified", "review_required", "unknown"}


def _pending_dir():
    return os.path.join(ROOT, "pending")


def _records_dir():
    return os.path.join(ROOT, "records")


def _lock_path():
    return os.path.join(ROOT, ".lock")


def new_video_id():
    return uuid.uuid4().hex


def _now():
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value):
    value = str(value or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
        raise ValueError("Invalid video id")
    return value


def _ensure():
    os.makedirs(_pending_dir(), exist_ok=True)
    os.makedirs(_records_dir(), exist_ok=True)


@contextmanager
def _locked():
    _ensure()
    try:
        import fcntl
    except ImportError:  # ويندوز
        from autovideo.compat import fcntl_shim as fcntl
    with open(_lock_path(), "a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _path(video_id, final=False):
    name = _safe_id(video_id) + ".json"
    return os.path.join(_records_dir() if final else _pending_dir(), name)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("assets"), list):
            raise ValueError("Invalid media ledger structure")
        return data
    except FileNotFoundError:
        return None


def _atomic_json(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ledger-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        try:
            dfd = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _asset_key(asset):
    fields = (asset.get("provider"), asset.get("source_id"),
              asset.get("source_url"), asset.get("role"),
              asset.get("scene"), asset.get("reused_from"))
    raw = json.dumps(fields, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record_asset(video_id, asset):
    """يضيف أصل واحد لسجل الفيديو. الحقوق المجهولة بتفضل مجهولة."""
    if not isinstance(asset, dict):
        raise TypeError("asset must be a dictionary")

    item = dict(asset)
    status = item.get("license_status", "unknown")
    if status not in STATUSES:
        raise ValueError("license_status must be verified, review_required or unknown")

    item["license_status"] = status
    item.setdefault("recorded_at", _now())
    item["asset_key"] = _asset_key(item)

    with _locked():
        pending = _path(video_id)
        final = _path(video_id, True)
        path = final if os.path.exists(final) else pending
        data = _read(path) or {
            "video_id": _safe_id(video_id),
            "created_at": _now(),
            "updated_at": _now(),
            "status": "in_progress",
            "metadata": {},
            "assets": [],
        }

        if any(x.get("asset_key") == item["asset_key"] for x in data["assets"]):
            return False

        data["assets"].append(item)
        data["updated_at"] = _now()
        _atomic_json(path, data)
        return True


def finalize_video(video_id, metadata=None):
    """ينقل السجل من المعلّق للسجلات الدائمة من غير ما يضيّع أي أصل."""
    with _locked():
        src = _path(video_id)
        dst = _path(video_id, True)
        data = _read(src) or _read(dst)
        if data is None:
            data = {"video_id": _safe_id(video_id), "created_at": _now(),
                    "metadata": {}, "assets": []}

        if metadata:
            if not isinstance(metadata, dict):
                raise TypeError("metadata must be a dictionary")
            data["metadata"].update(metadata)

        data["status"] = "complete"
        data["updated_at"] = _now()
        data["completed_at"] = _now()
        _atomic_json(dst, data)

        if os.path.exists(src):
            os.remove(src)
        return data
