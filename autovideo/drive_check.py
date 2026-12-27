"""فحص توكن درايف من جوّه Actions: بيرفع ملف صغير، بيشاركه، وبيطبع اللينك.

بيستخدم نفس كود الرفع اللي الفيديوهات بتستخدمه (`publish.drive.upload_final`)،
فنجاحه معناه إن السرّ DRIVE_REFRESH_TOKEN شغال فعلًا. مابيلمسش أي فيديو.

  python -m autovideo.drive_check
"""
import datetime
import os
import sys

from autovideo import config
from autovideo.publish.drive import upload_final


def main(argv=None):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = "drive-check-%s.txt" % stamp
    path = "drive-check.txt"
    with open(path, "w", encoding="utf-8") as f:
        f.write("autovideo drive check " + name + "\n")
    cfg = dict(config.CFG)
    cfg["drive_name"] = name
    link = upload_final(path, cfg)
    print("DRIVE CHECK LINK: " + link, flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        try:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("### Drive check\n\n%s\n" % link)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
