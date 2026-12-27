"""خلفيات فوتوغرافية لكاروسيل الشرح: صور موثقة الترخيص، مش توليد.

كل صورة هنا مسجلة بترخيصها في `assets/pending_images/CREDITS.md` (Pixabay
Content License: مجاني للاستخدام التجاري، ومش بيطلب إسناد، والإسناد مكتوب
للأمانة). الصور نفسها مش متخزنة في الريبو: بتتنزّل من الرابط الموثق وقت
البناء زي ما بيحصل مع صور الاحتياطي.

القاعدة: مفيش صورة تدخل الكاروسيل إلا لو ترخيصها مسجل هنا، ومفيش صورة فيها
ناس أو لافتات أو نص إنجليزي (الاختيار ده اتعمل بصريًا مرة واحدة واتسجل).
"""
import os
import urllib.request

USER_AGENT = "autovideo-carousel/1.0 (+https://github.com/abdosaadccc1-sudo/autovideo)"
LICENSE = "Pixabay Content License"

# الملف: (الرابط الموثق، وصف قصير للاختيار البصري)
PHOTOS = {
    "001.jpg": ("https://cdn.pixabay.com/photo/2017/08/24/03/41/starry-sky-2675322_1280.jpg",
                "سماء ليل بنجوم - مفيش ناس ولا نص"),
    "003.jpg": ("https://cdn.pixabay.com/photo/2016/11/18/22/58/stars-1837306_1280.jpg",
                "درب التبانة - مفيش ناس ولا نص"),
    "004.jpg": ("https://cdn.pixabay.com/photo/2021/06/26/06/52/moon-6365467_1280.jpg",
                "قمر كامل - مفيش ناس ولا نص"),
    "007.jpg": ("https://cdn.pixabay.com/photo/2022/10/31/14/44/namib-desert-7559993_1280.jpg",
                "كثبان صحرا - مفيش ناس ولا نص"),
    "009.jpg": ("https://cdn.pixabay.com/photo/2016/09/08/13/58/desert-1654439_1280.jpg",
                "صحرا وقت الغروب - مفيش ناس ولا نص"),
    "012.jpg": ("https://cdn.pixabay.com/photo/2021/01/30/12/31/sultan-qaboos-grand-mosque-5963726_1280.jpg",
                "جامع السلطان قابوس - مفيش لافتات، والناس مش ظاهرة في القص المربع"),
}


def ensure(dest, names=None, opener=None):
    """ينزّل الصور الناقصة ويرجع المسارات الموجودة."""
    os.makedirs(dest, exist_ok=True)
    open_ = opener or urllib.request.urlopen
    paths = []
    for name in (names or PHOTOS):
        if name not in PHOTOS:
            continue
        path = os.path.join(dest, name)
        if not os.path.isfile(path) or os.path.getsize(path) < 1024:
            req = urllib.request.Request(PHOTOS[name][0], headers={"User-Agent": USER_AGENT})
            with open_(req, timeout=45) as resp, open(path, "wb") as fh:
                fh.write(resp.read())
        paths.append(path)
    return paths
