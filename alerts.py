"""alerts.py — إشعار قصير للفشل. كل الإشعارات بتمر من core/notify.py."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def alert(title, msg=""):
    from core.notify import notify
    return notify(title, msg)


if __name__ == "__main__":
    alert("اختبار", "الإشعارات شغالة")
