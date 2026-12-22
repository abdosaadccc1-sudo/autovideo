"""حفظ نسخة من الفيديو في مجلد التنزيلات على الموبايل.

النسخة بتتكتب في ملف مؤقت الأول، وبتتقارن بالحجم، وبعدها بتتنقل باسمها
النهائي، عشان ما يبقى فيه ملف نصه مكتوب لو الجهاز اتقفل في النص.
"""
import os
import shutil
import time

from autovideo import config


def downloads_dir():
    return config.CFG.get("downloads_dir") or os.path.expanduser("~/storage/downloads")


def save_local(src, prefix, dst_dir=None):
    """ينسخ الفيديو باسم فريد من غير ما يستبدل أي ملف قديم. بيرجع المسار أو None."""
    try:
        dst_dir = dst_dir or downloads_dir()
        os.makedirs(dst_dir, exist_ok=True)
        stem = "%s_%s" % (prefix, time.strftime("%Y%m%d_%H%M%S"))
        out = os.path.join(dst_dir, stem + ".mp4")
        n = 1
        while os.path.exists(out):
            out = os.path.join(dst_dir, "%s_%02d.mp4" % (stem, n))
            n += 1
        tmp = out + ".tmp"
        shutil.copyfile(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            os.remove(tmp)
            raise OSError("حجم النسخة لا يطابق الملف الأصلي")
        os.replace(tmp, out)
        print("Saved copy to Downloads:", out)
        return out
    except Exception as e:
        print("Local save failed:", repr(e)[:100])
        return None
