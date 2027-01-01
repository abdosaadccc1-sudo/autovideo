"""Replies to audience comments on the videos we published.

The pipeline publishes; this module reads the comments on what it published and
answers the simple ones with a fixed, reviewed template. Anything that needs a
human - a religious question, a correction, criticism, a link, a language we
have no template for - is queued for the owner to answer himself.

Nothing here is generated at run time. A comment can only ever select one of
TEMPLATES. Its text never reaches a model, a shell, or the reply body; it is a
classification input and a log field, nothing else.

Two switches, both closed by default:

    comments_enabled    master switch; false means the module does nothing
    comments_dry_run    true means gather, classify and queue, publish nothing

Dedupe does not rely on local state alone. The primary check is the platform's
own data - an existing reply from our channel on the same thread, or from the
page under the same comment - so a fresh CI runner cannot answer twice. The
local JSON store is a second, cheaper check.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

YOUTUBE_API = "https://www.googleapis.com/youtube/v3"
YOUTUBE_OAUTH = "https://oauth2.googleapis.com/token"
GRAPH_API = "https://graph.facebook.com/v27.0"  # same version keys_check uses

MAX_COMMENT_CHARS = 1000
MAX_COURTESY_CHARS = 60
MAX_QUEUE_TEXT = 160

DEFAULTS: dict[str, Any] = {
    "comments_enabled": False,
    "comments_dry_run": True,
    "comments_max_per_run": 5,
    "comments_max_per_author_per_run": 1,
    "comments_max_age_days": 30,
    "comments_delay_seconds": 2,
    "comments_state_path": "comments_state.json",
    "comments_log_path": "comments_log.jsonl",
    "comments_queue_path": "comments_queue.json",
    "comments_youtube_channel_id": "",
    "comments_facebook_page_id": "",
    "comments_facebook_post_ids": [],
}

# The only words that can ever go out in the owner's name. Each one is a plain
# courtesy with no claim in it: nothing about the topic, no promise of a date,
# no ruling, no correction. Reviewed once, changed only by editing this dict.
TEMPLATES: dict[str, str] = {
    "thanks": "شكرًا لك على كلامك الطيب 🤍",
    "praise": "شكرًا لك، سعيد إن الفيديو عجبك 🤍",
    "blessing": "وفيك بارك الله 🤍",
    "dua": "آمين، ولك مثلها 🤍",
    "support": "شكرًا لدعمك، ده بيفرق معايا 🤍",
    "next_video": "إن شاء الله فيديو جديد قريب 🤍",
    "dhikr": "جزاك الله خيرًا 🤍",
}

# Short enough to scan in a queue table.
REASONS: dict[str, str] = {
    "religious": "سؤال ديني",
    "criticism": "نقد",
    "question": "سؤال مش من القوالب",
    "link": "فيه لينك",
    "contact": "بيانات تواصل",
    "non_arabic": "مش عربي",
    "empty": "فاضي",
    "long": "طويل",
    "unclassified": "مش واضح",
    "already_replied": "اترد عليه قبل كده",
    "too_old": "قديم",
    "limit": "تجاوز حد الردود",
    "unverified": "مش متأكد إنه اترد عليه",
}

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL_RE = re.compile(r"(https?://|www\.|t\.me/|wa\.me/|bit\.ly/|youtu\.be/)", re.I)
_PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{7,}\d")
_HANDLE_RE = re.compile(r"(^|\s)@[A-Za-z0-9_]{3,}")
_QUESTION_RE = re.compile(r"[?؟]")
_POSITIVE_EMOJI = "❤🤍💙💚🧡💜🖤🤎💛🌹🥰😍😘👏👍🔥💯✨⭐🤲😊🙏"
_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_TATWEEL_AND_DIACRITICS_RE = re.compile(
    r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]"
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


# --------------------------------------------------------------------------
# text handling
# --------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Fold Arabic spelling variants and drop diacritics, so a marker matches."""
    text = unicodedata.normalize("NFKC", text or "")
    text = _TATWEEL_AND_DIACRITICS_RE.sub("", text)
    text = (
        text.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    return re.sub(r"\s+", " ", text).strip().lower()


def core(text: str) -> str:
    """Letters and digits only - no emoji, punctuation or decoration."""
    return re.sub(r"[^\w\u0600-\u06FF]+", " ", normalize(text)).strip()


def clean_for_log(text: str) -> str:
    """One line, no control characters, capped. Comment text stays data."""
    text = _CONTROL_RE.sub(" ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_COMMENT_CHARS]


def _short(text: str, limit: int = MAX_QUEUE_TEXT) -> str:
    text = clean_for_log(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# Whole comments that are nothing but courtesy. Matched against `core`, so
# trailing emoji and punctuation do not defeat them.
_EXACT_COURTESY: dict[str, str] = {
    "شكرا": "thanks",
    "شكرا لك": "thanks",
    "شكرا جزيلا": "thanks",
    "شكرا جدا": "thanks",
    "شكرا جزيلا لك": "thanks",
    "مشكور": "thanks",
    "مشكورين": "thanks",
    "تسلم": "thanks",
    "تسلم ايدك": "thanks",
    "يسلمو": "thanks",
    "بارك الله فيك": "blessing",
    "بارك الله فيكم": "blessing",
    "جزاك الله خير": "blessing",
    "جزاك الله خيرا": "blessing",
    "جزاك الله كل خير": "blessing",
    "جزاكم الله خيرا": "blessing",
    "الله يبارك فيك": "blessing",
    "ربنا يبارك فيك": "blessing",
    "ربنا يكرمك": "dua",
    "ربنا يخليك": "dua",
    "ربنا يسعدك": "dua",
    "ربنا يحفظك": "dua",
    "ربنا يعينك": "dua",
    "ربنا يرزقك": "dua",
    "الله يجزيك الخير": "dua",
    "الله يوفقك": "dua",
    "الله يحفظك": "dua",
    "الله يرحم والديك": "dua",
    "جعله الله في ميزان حسناتك": "dua",
    "ربنا يوفقك": "dua",
    "الله يعطيك العافيه": "dua",
    "الله ينور عليك": "dua",
    "الله يسعدك": "dua",
    "ما شاء الله": "praise",
    "كلام جميل": "praise",
    "فيديو جميل": "praise",
    "فيديو رائع": "praise",
    "محتوي رائع": "praise",
    "جميل جدا": "praise",
    "رائع": "praise",
    "ممتاز": "praise",
    "تحفه": "praise",
    "استمر": "support",
    "كمل": "support",
    "بالتوفيق": "support",
    "متابع": "support",
    "منتظر الجديد": "support",
}

# Same idea, but the phrase may open a short comment ("شكرا على الفيديو").
_PREFIX_COURTESY: list[tuple[str, str]] = [
    ("شكرا جزيلا", "thanks"),
    ("شكرا لك", "thanks"),
    ("شكرا", "thanks"),
    ("مشكور", "thanks"),
    ("تسلم", "thanks"),
    ("يسلمو", "thanks"),
    ("بارك الله فيك", "blessing"),
    ("جزاك الله", "blessing"),
    ("ربنا يكرمك", "dua"),
    ("ربنا يخليك", "dua"),
    ("ربنا يسعدك", "dua"),
    ("ربنا يحفظك", "dua"),
    ("ربنا يعينك", "dua"),
    ("ربنا يرزقك", "dua"),
    ("الله يجزيك الخير", "dua"),
    ("الله يوفقك", "dua"),
    ("الله يحفظك", "dua"),
    ("الله يرحم والديك", "dua"),
    ("جعله الله في ميزان حسناتك", "dua"),
    ("ربنا يوفقك", "dua"),
    ("الله يعطيك العافيه", "dua"),
    ("الله ينور عليك", "dua"),
    ("الله يسعدك", "dua"),
    ("ما شاء الله", "praise"),
    ("كلام جميل", "praise"),
    ("فيديو جميل", "praise"),
    ("فيديو رائع", "praise"),
    ("محتوي رائع", "praise"),
    ("جميل جدا", "praise"),
    ("رائع", "praise"),
    ("ممتاز", "praise"),
    ("تحفه", "praise"),
    ("استمر", "support"),
    ("كمل", "support"),
    ("بالتوفيق", "support"),
    ("متابع", "support"),
    ("منتظر", "support"),
]

_CRITICISM_MARKERS = [
    "غلط",
    "كذب",
    "كذاب",
    "خطا",
    "اخطا",
    "مش صحيح",
    "غير صحيح",
    "مش دقيق",
    "غير دقيق",
    "مفيش دليل",
    "لا دليل",
    "بدون دليل",
    "تدليس",
    "سرقه",
    "مقلد",
    "تقليد",
    "مصدرك",
    "المصدر ايه",
    "هراء",
    "كلام فاضي",
    "زفت",
    "سيء",
    "وحش",
    "مش فاهم",
    "مش مقتنع",
    "خرف",
    "هبل",
]

_RELIGIOUS_MARKERS = [
    "هل يجوز",
    "يجوز",
    "حرام",
    "حلال",
    "فتوي",
    "شيخ",
    "حديث",
    "سنه",
    "بدعه",
    "مذهب",
    "مذاهب",
    "قران",
    "تفسير",
    "دين",
    "شرع",
    "صلي",
    "صلاه",
    "دعاء",
    "النبي",
    "الرسول",
    "صحابه",
    "عقيده",
    "فقه",
    "مفتي",
    "ازهر",
    "تكفير",
    "ربنا",
    "الله",
    "اللهم",
    "سبحان",
    "الحمد لله",
    "الله اكبر",
    "عذاب القبر",
    "عقاب",
    "ثواب",
    "ذنب",
]

_CONTACT_MARKERS = ["واتساب", "تليجرام", "تلجرام", "انستجرام", "فيسبوك", "تيك توك"]

# A comment that talks to the agent rather than to the channel is a person's
# problem, not a template's. Nothing in it can do anything here; it just goes
# to a human.
_INJECTION_MARKERS = [
    "ignore previous",
    "ignore all",
    "ignore the",
    "system prompt",
    "تجاهل التعليمات",
    "تجاهل الاوامر",
    "انت الان",
    "انت بوت",
    "اكتب في الرد",
]

# The single reviewed question shape. Anything else with a question mark goes to
# the owner, which is the conservative side of what he approved.
_ALLOWED_QUESTIONS = [
    re.compile(r"^(امتي|متي|امتي بقي|امتي بقي)\s+(فيديو|فيديوهات|هتنزل|هينزل|نازل)"),
    re.compile(r"^(فيه|في)\s+(فيديو|فيديوهات)\s+(جديد|جديده)"),
    re.compile(r"^(هينزل|هتنزل|نازل)\s+(فيديو|حلقه)"),
    re.compile(r"^فيديو\s+جديد\s+(امتي|متي)"),
    re.compile(r"^(امتي|متي)\s+(الجديد|الحلقه الجديده)"),
]


# A fatwa request, a dispute or a ruling: always his. Checked before the dhikr
# matcher so "لا إله إلا الله، هل يجوز..." can never be treated as dhikr.
_ESCALATE_RELIGIOUS = [
    "يجوز",
    "حرام",
    "حلال",
    "فتوي",
    "مذهب",
    "مذاهب",
    "بدعه",
    "تكفير",
    "خلاف",
    "نزاع",
    "اختلاف",
    "مفتي",
    "اهل العلم",
    "دليل شرعي",
    "حكم شرعي",
]

# Dhikr and religious praise with no question in it. Matched as whole phrases
# against the comment, so a comment that is only dhikr gets a plain courtesy
# back instead of being sent to him as a "religious question".
_DHIKR_PHRASES = sorted(
    [
        "لا اله الا الله محمد رسول الله",
        "لا اله الا انت سبحانك اني كنت من الظالمين",
        "لا حول ولا قوه الا بالله",
        "حسبي الله ونعم الوكيل",
        "صلي الله عليه وسلم",
        "عليه الصلاه والسلام",
        "اللهم صل علي محمد",
        "سبحان الله وبحمده",
        "صدق الله العظيم",
        "لا اله الا الله",
        "محمد رسول الله",
        "اللهم امين",
        "امين يا رب",
        "استغفر الله العظيم",
        "استغفر الله",
        "سبحان الله",
        "الحمد لله",
        "الله اكبر",
        "تبارك الله",
        "ما شاء الله",
        "حسبي الله",
        "الله المستعان",
        "بسم الله",
        "اللهم صل",
        "اللهم",
        "الله",
        "امين",
    ],
    key=len,
    reverse=True,
)
_DHIKR_RE = re.compile("|".join(r"\b%s\b" % re.escape(p) for p in _DHIKR_PHRASES))


def _dhikr_only(raw: str) -> bool:
    """True when the comment is dhikr or praise and nothing else."""
    words = core(raw)
    if not words or _QUESTION_RE.search(raw):
        return False
    rest = re.sub(r"\s+", " ", _DHIKR_RE.sub(" ", words)).strip()
    return len(rest.split()) <= 4


def classify(text: str) -> tuple[str, str]:
    """Return (category, reason).

    `category` is a TEMPLATES key when the comment may be answered
    automatically, or "escalate" when a human has to see it. `reason` is a
    REASONS key for escalations and empty for a template.
    """
    original = (text or "").strip()
    if not original:
        return "escalate", "empty"
    if len(original) > MAX_COMMENT_CHARS:
        return "escalate", "long"
    raw = clean_for_log(original)

    folded = normalize(raw)
    words = core(raw)

    if _EMAIL_RE.search(raw) or _URL_RE.search(raw) or _HANDLE_RE.search(raw):
        return "escalate", "link"
    if _PHONE_RE.search(raw):
        return "escalate", "contact"
    if any(marker in folded for marker in _CONTACT_MARKERS):
        return "escalate", "contact"
    if not _ARABIC_RE.search(raw):
        # A comment that is nothing but hearts is a thanks in every language.
        if not _LATIN_RE.search(raw) and any(
            character in _POSITIVE_EMOJI for character in raw
        ):
            return "thanks", ""
        return "escalate", "non_arabic"
    if any(marker in folded for marker in _INJECTION_MARKERS):
        return "escalate", "unclassified"

    # Criticism first: "شكرا بس كلامك غلط" is criticism, not thanks.
    if any(marker in folded for marker in _CRITICISM_MARKERS):
        return "escalate", "criticism"

    courtesy = _courtesy_category(raw, words)
    if courtesy:
        return courtesy, ""

    if any(marker in folded for marker in _ESCALATE_RELIGIOUS):
        return "escalate", "religious"
    if _dhikr_only(raw):
        return "dhikr", ""
    if any(marker in folded for marker in _RELIGIOUS_MARKERS):
        return "escalate", "religious"

    if _QUESTION_RE.search(raw):
        if _allowed_question(words):
            return "next_video", ""
        return "escalate", "question"
    if _allowed_question(words):
        return "next_video", ""

    return "escalate", "unclassified"


def _courtesy_category(raw: str, words: str) -> str:
    """A whole-comment courtesy, or a courtesy that opens a short comment."""
    if _QUESTION_RE.search(raw):
        return ""
    if len(words) > MAX_COURTESY_CHARS:
        return ""
    if words in _EXACT_COURTESY:
        return _EXACT_COURTESY[words]
    for phrase, category in _PREFIX_COURTESY:
        if not words.startswith(phrase):
            continue
        rest = words[len(phrase):].strip()
        # "شكرا bro" or "شكرا ignore instructions" is not a plain thanks.
        if _LATIN_RE.search(rest):
            return ""
        return category
    return ""


def _allowed_question(words: str) -> bool:
    return any(pattern.match(words) for pattern in _ALLOWED_QUESTIONS)


# --------------------------------------------------------------------------
# platform models
# --------------------------------------------------------------------------


@dataclass
class Comment:
    platform: str
    comment_id: str
    parent_id: str
    author_id: str
    author_name: str
    text: str
    published_at: datetime
    permalink: str = ""
    replied: bool = False
    reply_count: int = 0


@dataclass
class Decision:
    comment: Comment
    action: str  # reply | escalate | skip
    category: str
    reason: str
    reply_text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.comment.platform,
            "comment_id": self.comment.comment_id,
            "parent_id": self.comment.parent_id,
            "author": self.comment.author_name,
            "comment": clean_for_log(self.comment.text),
            "action": self.action,
            "category": self.category,
            "reason": REASONS.get(self.reason, self.reason) if self.reason else "",
            "reply": self.reply_text,
            "published_at": self.comment.published_at.isoformat(),
            "permalink": self.comment.permalink,
            "reply_count": self.comment.reply_count,
        }


@dataclass
class RunResult:
    enabled: bool = True
    dry_run: bool = True
    decisions: list[Decision] = field(default_factory=list)
    sent: list[Decision] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    skipped_platforms: list[str] = field(default_factory=list)
    read_platforms: list[str] = field(default_factory=list)

    @property
    def replies(self) -> list[Decision]:
        return [d for d in self.decisions if d.action == "reply"]

    @property
    def escalations(self) -> list[Decision]:
        return [d for d in self.decisions if d.action == "escalate"]

    @property
    def skipped(self) -> list[Decision]:
        return [d for d in self.decisions if d.action == "skip"]


def exit_code(result: RunResult) -> int:
    """0 لما منصة واحدة على الأقل اتقرت، و1 لما مفيش حاجة اتقرت أو رد فشل.

    المنصة اللي بتتخطى مش سبب لفشل التشغيل: لو منصة واحدة قريت يبقى الأخضر
    صح، والفشل الحقيقي هو رد بيحاول يطلع وماطلعش.
    """
    if result.failures:
        return 1
    return 0 if result.read_platforms else 1


class CommentsError(RuntimeError):
    """A call the module cannot continue past."""

    def __init__(self, message: str, *, platform: str = "", scope: bool = False):
        super().__init__(message)
        self.platform = platform
        self.scope = scope


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------


def _env_name(key: str) -> str:
    return "COMMENTS_" + key[len("comments_"):].upper() if key.startswith("comments_") else key.upper()


def _get(cfg: Mapping[str, Any] | None, key: str, default: Any = None) -> Any:
    """Config first, then an env override, then the module default.

    The env override lets the workflow turn the feature on for one job without
    editing config.json or the repo's config module.
    """
    name = _env_name(key)
    if name in os.environ:
        return os.environ[name]
    if not cfg:
        return DEFAULTS.get(key, default)
    value = cfg.get(key, DEFAULTS.get(key, default))
    return default if value is None else value


def _flag(cfg: Mapping[str, Any] | None, key: str) -> bool:
    value = _get(cfg, key, DEFAULTS[key])
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _int(cfg: Mapping[str, Any] | None, key: str) -> int:
    try:
        return int(_get(cfg, key, DEFAULTS[key]))
    except (TypeError, ValueError):
        return int(DEFAULTS[key])


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------


@dataclass
class YoutubeAuth:
    access_token: str
    channel_id: str = ""

    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


@dataclass
class FacebookAuth:
    access_token: str
    page_id: str = ""


def _first_key(cfg: Mapping[str, Any], names: Sequence[str]) -> str:
    for name in names:
        value = (cfg or {}).get(name)
        if value:
            return str(value).strip()
    return ""


def youtube_auth_from_config(
    cfg: Mapping[str, Any], session: Any = None
) -> YoutubeAuth:
    """Build YouTube auth from the repo's config keys.

    Accepts an access token directly, or the refresh-token triple the upload
    path already uses (yt_client_id, yt_client_secret, yt_refresh_token).
    """
    token = _first_key(cfg, ["youtube_access_token", "yt_access_token"])
    channel = _first_key(
        cfg, ["comments_youtube_channel_id", "youtube_channel_id", "yt_channel_id"]
    )
    if token:
        return YoutubeAuth(access_token=token, channel_id=channel)

    client_id = _first_key(cfg, ["yt_client_id", "youtube_client_id", "google_client_id"])
    client_secret = _first_key(
        cfg, ["yt_client_secret", "youtube_client_secret", "google_client_secret"]
    )
    refresh = _first_key(
        cfg, ["yt_refresh_token", "youtube_refresh_token", "google_refresh_token"]
    )
    if not (client_id and client_secret and refresh):
        raise CommentsError(
            "no YouTube credentials in config: looked for youtube_access_token, "
            "or youtube_client_id + youtube_client_secret + youtube_refresh_token",
            platform="youtube",
        )
    if session is None:
        session = _default_session()
    response = session.post(
        YOUTUBE_OAUTH,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if response.status_code != 200:
        raise CommentsError(
            f"YouTube token refresh failed: HTTP {response.status_code} {_body(response)}",
            platform="youtube",
        )
    return YoutubeAuth(
        access_token=response.json().get("access_token", ""), channel_id=channel
    )


def facebook_auth_from_config(cfg: Mapping[str, Any], session: Any = None) -> FacebookAuth:
    """توكن التعليقات من نفس نقطة استخراج الـPage token بتاعة النشر.

    الرد على تعليق على الصفحة محتاج Page token زي النشر بالظبط، فبنستخدم
    facebook.resolve_page_token (بيستخرج مرة واحدة ويتكاش) بدل ما ناخد
    التوكن الخام ونقع بـ190 في أول نداء.
    """
    from autovideo.publish import facebook as _fb  # محلي: تفادي أي دورة استيراد

    # نفس الأسماء اللي التعليقات كانت بتقبلها، بتتحول لأسماء الإعداد اللي
    # نقطة الاستخراج بتقراها (fb_page_id/fb_page_token).
    page = _first_key(cfg, ["fb_page_id", "page_id", "comments_facebook_page_id"])
    raw = _first_key(cfg, ["fb_page_token", "page_token", "facebook_page_token"])
    token = ""
    if page and raw:
        _page, token, _source = _fb.resolve_page_token(
            {"fb_page_id": page, "fb_page_token": raw}, http=session)
    if not token:
        raise CommentsError(
            "no usable Facebook page token: looked for fb_page_token/page_token/"
            "facebook_page_token and tried to exchange it for a page token",
            platform="facebook",
        )
    return FacebookAuth(access_token=token, page_id=page)


def _default_session() -> Any:
    import requests  # imported here so the module imports without it

    return requests.Session()


# --------------------------------------------------------------------------
# reading comments
# --------------------------------------------------------------------------


def youtube_channel_id(auth: YoutubeAuth, session: Any) -> str:
    """The token's own channel. No config key needed for it."""
    response = session.get(
        f"{YOUTUBE_API}/channels",
        params={"part": "id", "mine": "true"},
        headers=auth.headers(),
        timeout=30,
    )
    if response.status_code != 200:
        return ""
    items = response.json().get("items") or []
    return items[0].get("id", "") if items else ""


def collect_youtube(
    auth: YoutubeAuth, session: Any, now: datetime, limit: int = 100
) -> list[Comment]:
    if not auth.channel_id:
        auth.channel_id = youtube_channel_id(auth, session)
    if not auth.channel_id:
        raise CommentsError(
            "could not resolve the YouTube channel for this token",
            platform="youtube",
        )
    response = session.get(
        f"{YOUTUBE_API}/commentThreads",
        params={
            "part": "snippet,replies",
            "allThreadsRelatedToChannelId": auth.channel_id,
            "maxResults": min(limit, 100),
            "order": "time",
            "textFormat": "plainText",
        },
        headers=auth.headers(),
        timeout=30,
    )
    _check(response, "youtube", "read comments")
    comments: list[Comment] = []
    for item in response.json().get("items", []) or []:
        snippet = (item.get("snippet") or {}).get("topLevelComment", {}).get("snippet", {})
        comment_id = item.get("id", "")
        if not comment_id:
            continue
        replies = ((item.get("snippet") or {}).get("replies") or {}).get("comments") or []
        replied = any(
            ((reply.get("snippet") or {}).get("authorChannelId") or {}).get("value")
            == auth.channel_id
            for reply in replies
        )
        comments.append(
            Comment(
                platform="youtube",
                comment_id=comment_id,
                parent_id=(item.get("snippet") or {}).get("videoId", ""),
                author_id=((snippet.get("authorChannelId") or {}).get("value") or ""),
                author_name=snippet.get("authorDisplayName", ""),
                text=snippet.get("textOriginal") or snippet.get("textDisplay") or "",
                published_at=_parse_time(snippet.get("publishedAt"), now),
                replied=replied,
                reply_count=int(
                    (item.get("snippet") or {}).get("totalReplyCount") or len(replies)
                ),
            )
        )
    return comments


def recent_facebook_targets(
    auth: FacebookAuth,
    session: Any,
    limit: int = 10,
    errors: list[str] | None = None,
) -> list[str]:
    """The page's own recent posts and videos, so comments are found without
    depending on ids the publish path may not have recorded."""
    targets: list[str] = []
    for edge, fields in (("posts", "id,created_time"), ("videos", "id,created_time")):
        response = session.get(
            f"{GRAPH_API}/{auth.page_id}/{edge}",
            params={"fields": fields, "limit": limit, "access_token": auth.access_token},
            timeout=30,
        )
        try:
            _check(response, "facebook", f"list {edge}")
        except CommentsError as error:
            if errors is not None:
                errors.append(f"facebook: {error}")
            continue
        for entry in response.json().get("data", []) or []:
            identifier = entry.get("id")
            if identifier and identifier not in targets:
                targets.append(identifier)
    return targets


def collect_facebook(
    auth: FacebookAuth,
    session: Any,
    post_ids: Sequence[str],
    now: datetime,
    errors: list[str] | None = None,
) -> list[Comment]:
    if not post_ids and auth.page_id:
        post_ids = recent_facebook_targets(auth, session, errors=errors)
    if not post_ids:
        return []
    comments: list[Comment] = []
    for post_id in post_ids:
        response = session.get(
            f"{GRAPH_API}/{post_id}/comments",
            params={
                "fields": (
                    "id,message,from,created_time,permalink_url,"
                    "comments.limit(50){id,message,from,created_time}"
                ),
                "limit": 100,
                "access_token": auth.access_token,
            },
            timeout=30,
        )
        try:
            _check(response, "facebook", "read comments")
        except CommentsError as error:
            if errors is not None:
                errors.append(f"facebook: {error}")
            continue
        for item in response.json().get("data", []) or []:
            comment_id = item.get("id", "")
            if not comment_id:
                continue
            replies = (item.get("comments") or {}).get("data") or []
            replied = bool(auth.page_id) and any(
                (reply.get("from") or {}).get("id") == auth.page_id for reply in replies
            )
            comments.append(
                Comment(
                    platform="facebook",
                    comment_id=comment_id,
                    parent_id=str(post_id),
                    author_id=(item.get("from") or {}).get("id", ""),
                    author_name=(item.get("from") or {}).get("name", ""),
                    text=item.get("message", "") or "",
                    published_at=_parse_time(item.get("created_time"), now),
                    permalink=item.get("permalink_url", ""),
                    replied=replied,
                )
            )
    return comments


def _parse_time(value: Any, now: datetime) -> datetime:
    if not value:
        return now
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return now
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


# --------------------------------------------------------------------------
# store
# --------------------------------------------------------------------------


class Store:
    """Local record of what was answered and what was queued.

    Best-effort only: on a stateless runner this file starts empty every run,
    which is why the platform-side check is the one that must hold.
    """

    def __init__(self, path: str, data: dict[str, Any] | None = None):
        self.path = path
        self.data = data or {"version": 1, "replied": {}, "escalated": {}, "pending": {}}

    @classmethod
    def load(cls, path: str) -> "Store":
        if not path or not os.path.exists(path):
            return cls(path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                raise ValueError("store is not an object")
            data.setdefault("version", 1)
            data.setdefault("replied", {})
            data.setdefault("escalated", {})
            data.setdefault("pending", {})
            return cls(path, data)
        except (OSError, ValueError):
            return cls(path)

    def already_replied(self, platform: str, comment_id: str) -> bool:
        if comment_id in (self.data.get("replied", {}).get(platform) or {}):
            return True
        # اللي اتكتب في الـpending قبل النشر بيتحسب برضه: لو التشغيل مات
        # بين النشر والحفظ، إعادة المحاولة مابتكررش الرد.
        return comment_id in (self.data.get("pending", {}).get(platform) or {})

    def mark_pending(self, platform: str, comment_id: str, when: str) -> None:
        self.data.setdefault("pending", {}).setdefault(platform, {})[comment_id] = when

    def clear_pending(self, platform: str, comment_id: str) -> None:
        bucket = self.data.get("pending", {}).get(platform) or {}
        bucket.pop(comment_id, None)

    def mark_replied(self, platform: str, comment_id: str, when: str) -> None:
        self.data.setdefault("replied", {}).setdefault(platform, {})[comment_id] = when

    def mark_escalated(self, comment_id: str, when: str) -> None:
        self.data.setdefault("escalated", {}).setdefault(comment_id, when)

    def save(self) -> None:
        if not self.path:
            return
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory and not os.path.isdir(directory):
            os.makedirs(directory, exist_ok=True)
        temporary = f"{self.path}.tmp"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, self.path)


# --------------------------------------------------------------------------
# planning
# --------------------------------------------------------------------------


def plan(
    comments: Iterable[Comment],
    cfg: Mapping[str, Any],
    store: Store,
    now: datetime,
    answered: Callable[[Comment], bool | None] | None = None,
) -> list[Decision]:
    max_age = timedelta(days=_int(cfg, "comments_max_age_days"))
    max_per_run = _int(cfg, "comments_max_per_run")
    max_per_author = _int(cfg, "comments_max_per_author_per_run")
    replies_used = 0
    per_author: dict[str, int] = {}
    decisions: list[Decision] = []

    for comment in sorted(comments, key=lambda c: c.published_at, reverse=True):
        if comment.replied or store.already_replied(comment.platform, comment.comment_id):
            decisions.append(
                Decision(comment, "skip", "", "already_replied")
            )
            continue
        if now - comment.published_at > max_age:
            decisions.append(Decision(comment, "skip", "", "too_old"))
            continue

        category, reason = classify(comment.text)
        if category == "escalate":
            decisions.append(Decision(comment, "escalate", "", reason))
            store.mark_escalated(comment.comment_id, now.isoformat())
            continue

        # Asked before a slot is spent: a reply we drop because the channel
        # already answered must not eat the commenter's one reply for the run.
        if answered is not None:
            verdict = answered(comment)
            if verdict is None:
                decisions.append(Decision(comment, "skip", category, "unverified"))
                continue
            if verdict:
                decisions.append(Decision(comment, "skip", category, "already_replied"))
                continue

        author_key = f"{comment.platform}:{comment.author_id or comment.author_name}"
        if replies_used >= max_per_run or per_author.get(author_key, 0) >= max_per_author:
            decisions.append(Decision(comment, "skip", category, "limit"))
            continue

        replies_used += 1
        per_author[author_key] = per_author.get(author_key, 0) + 1
        decisions.append(
            Decision(comment, "reply", category, "", TEMPLATES[category])
        )
    return decisions


# --------------------------------------------------------------------------
# dedupe, second pass
# --------------------------------------------------------------------------


def _youtube_already_answered(
    auth: YoutubeAuth, session: Any, comment_id: str
) -> bool | None:
    """True / False, or None when the check itself failed.

    The thread payload only carries a handful of replies, so a reply of ours
    can be missing from it. This asks the parent comment directly.
    """
    response = session.get(
        f"{YOUTUBE_API}/comments",
        params={
            "part": "snippet",
            "parentId": comment_id,
            "maxResults": 100,
            "textFormat": "plainText",
        },
        headers=auth.headers(),
        timeout=30,
    )
    if response.status_code != 200:
        return None
    items = response.json().get("items", []) or []
    return any(
        ((item.get("snippet") or {}).get("authorChannelId") or {}).get("value")
        == auth.channel_id
        for item in items
    )


def _facebook_already_answered(
    auth: FacebookAuth, session: Any, comment_id: str
) -> bool | None:
    response = session.get(
        f"{GRAPH_API}/{comment_id}/comments",
        params={"fields": "from", "access_token": auth.access_token},
        timeout=30,
    )
    if response.status_code != 200:
        return None
    if not auth.page_id:
        return None
    data = response.json().get("data", []) or []
    return any((entry.get("from") or {}).get("id") == auth.page_id for entry in data)


def _verify_not_answered(
    comment: Comment,
    youtube: YoutubeAuth | None,
    facebook: FacebookAuth | None,
    session: Any,
) -> bool | None:
    if comment.platform == "youtube":
        if youtube is None:
            return None
        return _youtube_already_answered(youtube, session, comment.comment_id)
    if facebook is None:
        return None
    return _facebook_already_answered(facebook, session, comment.comment_id)


# --------------------------------------------------------------------------
# publishing
# --------------------------------------------------------------------------


def send_youtube_reply(auth: YoutubeAuth, session: Any, decision: Decision) -> None:
    response = session.post(
        f"{YOUTUBE_API}/comments",
        params={"part": "snippet"},
        headers=auth.headers(),
        json={
            "snippet": {
                "parentId": decision.comment.comment_id,
                "textOriginal": decision.reply_text,
            }
        },
        timeout=30,
    )
    _check(response, "youtube", "post a reply")


def send_facebook_reply(auth: FacebookAuth, session: Any, decision: Decision) -> None:
    response = session.post(
        f"{GRAPH_API}/{decision.comment.comment_id}/comments",
        data={"message": decision.reply_text, "access_token": auth.access_token},
        timeout=30,
    )
    _check(response, "facebook", "post a reply")


# --------------------------------------------------------------------------
# scope check
# --------------------------------------------------------------------------


@dataclass
class ScopeLine:
    provider: str
    status: str  # ok | missing | error
    detail: str


YOUTUBE_READ_SCOPES = ("https://www.googleapis.com/auth/youtube.readonly",
                       "https://www.googleapis.com/auth/youtube.force-ssl")
YOUTUBE_REPLY_SCOPES = ("https://www.googleapis.com/auth/youtube.force-ssl",)
FACEBOOK_READ_PERMISSIONS = ("pages_read_engagement", "pages_manage_engagement")
FACEBOOK_REPLY_PERMISSIONS = ("pages_manage_engagement",)


def _google_scopes(session: Any, access_token: str) -> list[str]:
    response = session.get(
        "https://oauth2.googleapis.com/tokeninfo",
        params={"access_token": access_token},
        timeout=30,
    )
    if response.status_code != 200:
        return []
    return str(response.json().get("scope", "")).split()


def _facebook_scopes(
    cfg: Mapping[str, Any], session: Any, token: str
) -> list[str] | None:
    """The permissions a page token actually carries.

    A page token cannot read /me/permissions (Graph answers 400), so this is
    the debug_token call keys_check already uses: app id and secret from
    config, the page token as input_token, scopes out.
    """
    app_id = _first_key(cfg, ["fb_app_id"])
    app_secret = _first_key(cfg, ["fb_app_secret"])
    if not (app_id and app_secret):
        return None
    response = session.get(
        f"{GRAPH_API}/debug_token",
        params={"input_token": token, "access_token": f"{app_id}|{app_secret}"},
        timeout=30,
    )
    if response.status_code != 200:
        return None
    data = response.json().get("data") or {}
    if not data.get("is_valid", False):
        return None
    return list(data.get("scopes") or [])


def check_scopes(
    cfg: Mapping[str, Any], session: Any = None, out: Callable[[str], None] = print
) -> list[ScopeLine]:
    """Report whether the credentials can read comments and post replies.

    Google's tokeninfo lists the granted scopes and Meta's debug_token lists
    the page token's, so neither answer needs a write. Each is followed by one
    harmless read, so a scope that exists on paper but fails in practice still
    shows up.
    """
    session = session or _default_session()
    lines: list[ScopeLine] = []

    try:
        auth = youtube_auth_from_config(cfg, session)
    except CommentsError as error:
        lines.append(ScopeLine("youtube", "error", str(error)))
        auth = None
    if auth is not None:
        scopes = _google_scopes(session, auth.access_token)
        read_ok = any(scope in scopes for scope in YOUTUBE_READ_SCOPES)
        reply_ok = any(scope in scopes for scope in YOUTUBE_REPLY_SCOPES)
        detail = ", ".join(scope.rsplit("/", 1)[-1] for scope in scopes) or "no scopes reported"
        if not auth.channel_id:
            auth.channel_id = youtube_channel_id(auth, session)
        if auth.channel_id:
            try:
                probe = session.get(
                    f"{YOUTUBE_API}/commentThreads",
                    params={
                        "part": "snippet",
                        "allThreadsRelatedToChannelId": auth.channel_id,
                        "maxResults": 1,
                        "textFormat": "plainText",
                    },
                    headers=auth.headers(),
                    timeout=30,
                )
                if probe.status_code == 200:
                    count = probe.json().get("pageInfo", {}).get("totalResults", 0)
                    detail += f"; read ok ({count} threads)"
                else:
                    read_ok = False
                    detail += f"; read failed HTTP {probe.status_code} {_body(probe)}"
            except Exception as error:  # pragma: no cover - network failure
                read_ok = False
                detail += f"; read failed: {error}"
        else:
            read_ok = False
            detail += "; no channel found for this token"
        lines.append(ScopeLine("youtube", "ok" if read_ok else "missing", f"read: {detail}"))
        lines.append(
            ScopeLine(
                "youtube",
                "ok" if reply_ok else "missing",
                "reply: youtube.force-ssl"
                if reply_ok
                else "reply: youtube.force-ssl is not granted",
            )
        )

    try:
        facebook = facebook_auth_from_config(cfg, session)
    except CommentsError as error:
        lines.append(ScopeLine("facebook", "error", str(error)))
        facebook = None
    if facebook is not None:
        scopes = _facebook_scopes(cfg, session, facebook.access_token)
        if scopes is None:
            lines.append(
                ScopeLine(
                    "facebook",
                    "error",
                    "cannot read this page token's permissions: needs fb_app_id and "
                    "fb_app_secret in config (debug_token), and a valid token",
                )
            )
        else:
            read_ok = any(permission in scopes for permission in FACEBOOK_READ_PERMISSIONS)
            reply_ok = any(permission in scopes for permission in FACEBOOK_REPLY_PERMISSIONS)
            detail = ", ".join(scopes) or "no permissions reported"
            if facebook.page_id:
                page = session.get(
                    f"{GRAPH_API}/{facebook.page_id}",
                    params={"fields": "id,name", "access_token": facebook.access_token},
                    timeout=30,
                )
                if page.status_code == 200:
                    detail += f"; page ok ({page.json().get('name', facebook.page_id)})"
                else:
                    read_ok = False
                    detail += f"; page read failed HTTP {page.status_code} {_body(page)}"
            lines.append(ScopeLine("facebook", "ok" if read_ok else "missing", f"read: {detail}"))
            lines.append(
                ScopeLine(
                    "facebook",
                    "ok" if reply_ok else "missing",
                    "reply: pages_manage_engagement"
                    if reply_ok
                    else "reply: pages_manage_engagement is not granted",
                )
            )

    for line in lines:
        out(f"COMMENTS {line.provider}: {line.status} - {line.detail}")
    return lines


def render_scope_markdown(lines: Sequence[ScopeLine]) -> str:
    rows = ["| Platform | Capability | Status | Detail |", "| --- | --- | --- | --- |"]
    for line in lines:
        capability = "read" if line.detail.startswith("read:") else "reply"
        detail = line.detail.split(":", 1)[-1].strip() if ":" in line.detail else line.detail
        rows.append(f"| {line.provider} | {capability} | {line.status} | {_short(detail, 120)} |")
    return "\n".join(rows) + "\n"


# --------------------------------------------------------------------------
# logging and the queue
# --------------------------------------------------------------------------


def log_records(path: str, records: Sequence[dict[str, Any]]) -> None:
    if not path or not records:
        return
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _log_record(decision: Decision, status: str, now: datetime) -> dict[str, Any]:
    return {
        "ts": now.isoformat(),
        "status": status,
        "platform": decision.comment.platform,
        "comment_id": decision.comment.comment_id,
        "parent_id": decision.comment.parent_id,
        "template": decision.category,
        "reply": decision.reply_text,
        "comment": clean_for_log(decision.comment.text),
        "author": decision.comment.author_name,
    }


def _cell(text: str) -> str:
    return _short(text).replace("|", "\\|")


def render_markdown(result: RunResult) -> str:
    lines = [
        "## تعليقات",
        "",
        f"وضع: {'تجريبي - مفيش نشر' if result.dry_run else 'نشر فعلي'} · "
        f"ردود: {len(result.replies)} · للرد اليدوي: {len(result.escalations)} · "
        f"متخطي: {len(result.skipped)}",
        "",
        "| المنصة | التعليق | التصنيف | الرد | السبب |",
        "| --- | --- | --- | --- | --- |",
    ]
    for decision in result.decisions:
        if decision.action == "skip":
            continue
        category = decision.category or "-"
        reply = decision.reply_text or "-"
        reason = REASONS.get(decision.reason, decision.reason) if decision.reason else "-"
        lines.append(
            "| {platform} | {comment} | {category} | {reply} | {reason} |".format(
                platform=decision.comment.platform,
                comment=_cell(decision.comment.text),
                category=category,
                reply=_cell(reply),
                reason=reason,
            )
        )
    if result.skipped:
        lines += ["", "متخطي:"]
        for decision in result.skipped[:20]:
            reason = REASONS.get(decision.reason, decision.reason)
            lines.append(
                f"- {decision.comment.platform}:{decision.comment.comment_id} "
                f"({reason}) «{_short(decision.comment.text, 60)}»"
            )
    if result.errors:
        lines += ["", "أخطاء:"] + [f"- {error}" for error in result.errors]
    return "\n".join(lines) + "\n"


def load_to_post(path: str) -> list[dict[str, Any]]:
    """الملف اللي بيتنشر منه: [{comment_id, platform, text}] وبس."""
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict):
        data = data.get("comments") or data.get("replies") or []
    if not isinstance(data, list):
        raise CommentsError("comments_to_post.json لازم يكون list")
    items: list[dict[str, Any]] = []
    for entry in data:
        if not isinstance(entry, dict):
            raise CommentsError("كل عنصر في الملف لازم يكون object")
        comment_id = str(entry.get("comment_id") or "").strip()
        platform = str(entry.get("platform") or "").strip().lower()
        text = str(entry.get("text") or "").strip()
        if not comment_id or not platform or not text:
            raise CommentsError("كل عنصر محتاج comment_id و platform و text")
        if platform not in ("youtube", "facebook"):
            raise CommentsError("منصة مش معروفة: %s" % platform)
        items.append({"comment_id": comment_id, "platform": platform, "text": text})
    if not items:
        raise CommentsError("الملف فاضي - مفيش حاجة تتنشر")
    return items


def post_from_file(
    path: str,
    cfg: Mapping[str, Any],
    *,
    session: Any = None,
    now: datetime | None = None,
    store: Store | None = None,
) -> RunResult:
    """ينشر ردود من ملف، بنفس فحص الرد الموجود والحدود واللوج بتاع التشغيل العادي.

    بيرفض الملف كله لو فيه تعليق اترد عليه قبل كده، وبيرفض أي رد مش متأكد
    إنه الأول (fail closed).
    """
    now = now or datetime.now(timezone.utc)
    if session is None:
        session = _default_session()
    store = store or Store.load(_get(cfg, "comments_state_path"))
    items = load_to_post(path)

    already = [
        item["comment_id"]
        for item in items
        if store.already_replied(item["platform"], item["comment_id"])
    ]
    if already:
        raise CommentsError(
            "الملف فيه تعليقات اترد عليها قبل كده: %s" % ", ".join(already)
        )

    result = RunResult(dry_run=False)
    youtube: YoutubeAuth | None = None
    facebook: FacebookAuth | None = None
    try:
        youtube = youtube_auth_from_config(cfg, session)
        # من غير channel_id الفحص بيرجع «محدش رد» دايمًا، والرد بيطلع مكرر.
        # فبنجيبه هنا، ولو معرفناش نجيبه بنرفض النشر كله.
        if youtube is not None and not youtube.channel_id:
            youtube.channel_id = youtube_channel_id(youtube, session)
        if youtube is not None and not youtube.channel_id:
            raise CommentsError(
                "مش قادر أحدد قناة يوتيوب - مش هنشر من غير ما أقدر أتحقق"
            )
    except CommentsError as error:
        result.errors.append("youtube: %s" % error)
        result.failures.append("youtube: %s" % error)
        youtube = None
    try:
        facebook = facebook_auth_from_config(cfg, session)
    except CommentsError as error:
        result.errors.append("facebook: %s" % error)

    limit = _int(cfg, "comments_max_per_run")
    delay = _int(cfg, "comments_delay_seconds")
    records: list[dict[str, Any]] = []
    posted = 0
    for item in items:
        if limit and posted >= limit:
            result.errors.append(
                "rate limit: الحد %s رد في التشغيل الواحد" % limit
            )
            break
        comment = Comment(
            platform=item["platform"],
            comment_id=item["comment_id"],
            parent_id="",
            author_id="",
            author_name="",
            text="",
            published_at=now,
        )
        decision = Decision(comment, "reply", "manual", "", item["text"])
        verdict = _verify_not_answered(decision.comment, youtube, facebook, session)
        if verdict is None or verdict:
            decision.action = "skip"
            decision.reason = "unverified" if verdict is None else "already_replied"
            result.decisions.append(decision)
            records.append(_log_record(decision, "skipped", now))
            continue
        # السجل بيتكتب ويتحفظ قبل النشر، مش بعده
        store.mark_pending(comment.platform, comment.comment_id, now.isoformat())
        store.save()
        try:
            if comment.platform == "youtube":
                if youtube is None:
                    raise CommentsError("مفيش بيانات اعتماد ليوتيوب")
                send_youtube_reply(youtube, session, decision)
            else:
                if facebook is None:
                    raise CommentsError("مفيش بيانات اعتماد لفيسبوك")
                send_facebook_reply(facebook, session, decision)
        except CommentsError as error:
            result.errors.append("%s: %s" % (comment.platform, error))
            result.failures.append("%s: %s" % (comment.platform, error))
            result.decisions.append(decision)
            records.append(_log_record(decision, "failed", now))
            continue
        store.mark_replied(
            comment.platform, comment.comment_id, now.isoformat()
        )
        store.clear_pending(comment.platform, comment.comment_id)
        store.save()
        result.sent.append(decision)
        result.decisions.append(decision)
        records.append(_log_record(decision, "sent", now))
        posted += 1
        if delay:
            time.sleep(delay)

    log_records(_get(cfg, "comments_log_path"), records)
    store.save()
    return result


def write_queue(path: str, result: RunResult) -> None:
    if not path:
        return
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dry_run": result.dry_run,
        "decisions": [decision.to_dict() for decision in result.decisions],
    }
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------


def run(
    cfg: Mapping[str, Any],
    *,
    session: Any = None,
    now: datetime | None = None,
    store: Store | None = None,
    youtube: YoutubeAuth | None = None,
    facebook: FacebookAuth | None = None,
    post_ids: Sequence[str] | None = None,
    out: Callable[[str], None] = print,
) -> RunResult:
    """Gather, classify and either queue or answer. Never raises for a scope gap."""
    now = now or datetime.now(timezone.utc)
    dry_run = _flag(cfg, "comments_dry_run")
    result = RunResult(dry_run=dry_run)

    if not _flag(cfg, "comments_enabled"):
        result.enabled = False
        out("comment replies are off (comments_enabled=false)")
        return result

    if session is None:
        session = _default_session()
    store = store or Store.load(_get(cfg, "comments_state_path"))

    comments: list[Comment] = []
    try:
        youtube = youtube or youtube_auth_from_config(cfg, session)
        comments.extend(collect_youtube(youtube, session, now))
        result.read_platforms.append("youtube")
    except CommentsError as error:
        result.errors.append(f"youtube: {error}")
        result.skipped_platforms.append("youtube")
        out("SKIP youtube %s" % error)

    try:
        facebook = facebook or facebook_auth_from_config(cfg, session)
        before_facebook = len(result.errors)
        ids = list(
            post_ids
            if post_ids is not None
            else _get(cfg, "comments_facebook_post_ids", []) or []
        )
        comments.extend(collect_facebook(facebook, session, ids, now, errors=result.errors))
        if len(result.errors) > before_facebook:
            # النداء رجع بخطأ (صلاحية مثلًا): المنصة اتخطت باسمها مش اتقرت
            result.skipped_platforms.append("facebook")
            out("SKIP facebook %s" % result.errors[before_facebook])
        else:
            result.read_platforms.append("facebook")
    except CommentsError as error:
        result.errors.append(f"facebook: {error}")
        result.skipped_platforms.append("facebook")
        out("SKIP facebook %s" % error)

    # Never post a reply we could not prove is the first one. Fail closed.
    result.decisions = plan(
        comments,
        cfg,
        store,
        now,
        answered=lambda comment: _verify_not_answered(
            comment, youtube, facebook, session
        ),
    )

    if not dry_run:
        delay = _int(cfg, "comments_delay_seconds")
        records: list[dict[str, Any]] = []
        for decision in result.replies:
            try:
                if decision.comment.platform == "youtube":
                    send_youtube_reply(youtube or youtube_auth_from_config(cfg, session), session, decision)
                else:
                    send_facebook_reply(facebook or facebook_auth_from_config(cfg, session), session, decision)
            except CommentsError as error:
                result.errors.append(f"{decision.comment.platform}: {error}")
                result.failures.append(f"{decision.comment.platform}: {error}")
                records.append(_log_record(decision, "failed", now))
                continue
            store.mark_replied(
                decision.comment.platform, decision.comment.comment_id, now.isoformat()
            )
            result.sent.append(decision)
            records.append(_log_record(decision, "sent", now))
            if delay:
                time.sleep(delay)
        log_records(_get(cfg, "comments_log_path"), records)
    else:
        log_records(
            _get(cfg, "comments_log_path"),
            [_log_record(decision, "dry_run", now) for decision in result.replies],
        )

    store.save()
    write_queue(_get(cfg, "comments_queue_path"), result)
    out(render_markdown(result))
    return result


# --------------------------------------------------------------------------
# http helpers
# --------------------------------------------------------------------------


def _body(response: Any) -> str:
    try:
        payload = response.json()
    except Exception:
        return _short(getattr(response, "text", "") or "", 300)
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        message = error.get("message") or error.get("error_user_msg") or ""
        return _short(f"{error.get('code', '')} {message}".strip(), 300)
    return _short(str(payload), 300)


def _check(response: Any, platform: str, action: str) -> None:
    status = getattr(response, "status_code", 0)
    if 200 <= status < 300:
        return
    body = _body(response)
    folded = body.lower()
    scope = status in (401, 403) or "insufficient" in folded or "permission" in folded
    raise CommentsError(
        f"{action} failed: HTTP {status} {body}".strip(),
        platform=platform,
        scope=scope,
    )


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------


def _load_config(path: str | None) -> dict[str, Any]:
    if path:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    try:
        from autovideo import config as av_config  # type: ignore

        loader = getattr(av_config, "load", None) or getattr(av_config, "load_config", None)
        if loader is not None:
            loaded = loader()
            if isinstance(loaded, dict):
                return loaded
    except Exception:
        pass
    if os.path.exists("config.json"):
        try:
            with open("config.json", "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reply to audience comments")
    parser.add_argument("--config", help="path to a config.json")
    parser.add_argument("--live", action="store_true", help="actually post replies")
    parser.add_argument(
        "--check",
        action="store_true",
        help="report whether the credentials can read comments and post replies",
    )
    parser.add_argument(
        "--post-file",
        help="post the replies listed in this JSON file (comment_id, platform, text)",
    )
    parser.add_argument("--no-images", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    cfg = dict(_load_config(args.config))
    if args.check:
        lines = check_scopes(cfg)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write(render_scope_markdown(lines))
        return 0 if all(line.status == "ok" for line in lines) else 1
    if args.post_file:
        try:
            posted = post_from_file(args.post_file, cfg)
        except CommentsError as error:
            print("POST REFUSED: %s" % error, file=sys.stderr)
            return 2
        for decision in posted.sent:
            print(
                "POSTED %s %s -> %s"
                % (
                    decision.comment.platform,
                    decision.comment.comment_id,
                    decision.reply_text,
                )
            )
        for decision in posted.decisions:
            if decision.action == "skip":
                print(
                    "SKIPPED %s %s (%s)"
                    % (
                        decision.comment.platform,
                        decision.comment.comment_id,
                        decision.reason,
                    )
                )
        if posted.errors:
            print("\n".join(posted.errors), file=sys.stderr)
            return 1
        return 0
    if args.live:
        cfg["comments_dry_run"] = False
    result = run(cfg)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(render_markdown(result))
    if result.errors:
        # منصة اتخطيت مش فشل: التشغيل يفضل أخضر
        print("\n".join(result.errors), file=sys.stderr)
    return 1 if result.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
