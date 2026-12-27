"""نموذج مستند الحلقة: عنوان، ميتاداتا، وأقسام كل قسم فيه سطور.

الشكل هو نفس شكل samples/ep01/script.md:
    # عنوان الحلقة
    سطور الميتاداتا (المصدر، ملاحظات)
    ## 1. المقدمة
    جملة واحدة في السطر
    جملة تانية في السطر اللي بعده

الموديول ده مابيعتمدش على أي حاجة في المشروع، عشان الاختبارات تشتغل لوحدها.
"""
import re

SECTION_RX = re.compile(r"^##\s+(.*\S)\s*$")
TITLE_RX = re.compile(r"^#\s+(.*\S)\s*$")


class StoryBlocked(Exception):
    """الحارس الشرعي رفض النص، أو المستند مش على الشكل المطلوب."""


class Doc(object):
    def __init__(self, title, meta=None, sections=None):
        self.title = (title or "").strip()
        self.meta = [m.strip() for m in (meta or []) if m and m.strip()]
        self.sections = [(h.strip(), [l.strip() for l in lines if l.strip()])
                         for h, lines in (sections or [])]

    @property
    def lines(self):
        out = []
        for _, lines in self.sections:
            out.extend(lines)
        return out

    def count_lines(self):
        return sum(len(l) for _, l in self.sections)

    def to_markdown(self, note=""):
        out = ["# " + self.title if self.title else "# حلقة"]
        out.extend(self.meta)
        if note:
            out.append(note)
        for head, lines in self.sections:
            out.append("")
            out.append("## " + head)
            out.extend(lines)
        return "\n".join(out) + "\n"

    def __repr__(self):
        return "<Doc %r sections=%d lines=%d>" % (self.title[:40], len(self.sections), self.count_lines())


def parse(text):
    """نص script.md -> Doc. بيرفع StoryBlocked لو مفيش أقسام."""
    title, meta, sections = "", [], []
    cur = None
    for raw in str(text or "").splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = SECTION_RX.match(line)
        if m:
            cur = (m.group(1), [])
            sections.append(cur)
            continue
        if cur is None:
            t = TITLE_RX.match(line)
            if t and not title:
                title = t.group(1)
            else:
                meta.append(line)
            continue
        cur[1].append(line)
    if not sections:
        raise StoryBlocked("المستند مفيهوش أي قسم ## ")
    doc = Doc(title, meta, sections)
    if not doc.lines:
        raise StoryBlocked("المستند مفيهوش أي سطر نص")
    return doc


def from_json(data):
    """رد Gemini: {"title","meta":[...],"sections":[{"heading","lines":[...]}]} -> Doc."""
    if not isinstance(data, dict):
        raise StoryBlocked("رد الموديل مش JSON object")
    sections = []
    for s in data.get("sections") or []:
        if not isinstance(s, dict):
            raise StoryBlocked("قسم مش object")
        head = str(s.get("heading") or "").strip()
        lines = [str(x).strip() for x in (s.get("lines") or []) if str(x).strip()]
        if not head or not lines:
            raise StoryBlocked("قسم من غير عنوان أو من غير سطور")
        sections.append((head, lines))
    if not sections:
        raise StoryBlocked("مفيش أقسام في رد الموديل")
    return Doc(str(data.get("title") or "").strip(), data.get("meta") or [], sections)


def frames_for(seconds, fps, gap):
    """عدد الفريمات لسطر: مدة صوته + فاصل صغير، بحد أدنى فريم واحد."""
    try:
        sec = float(seconds)
    except (TypeError, ValueError):
        sec = 0.0
    return max(1, int(round((sec + float(gap)) * float(fps))))
