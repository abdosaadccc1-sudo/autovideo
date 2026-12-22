# Patch: notify() calls, and a check for this whole class of porting bug

Arabic one-line summary for him:

> كل نداءات الإشعارات بقت بتمرر عنوان ونص صح (كانت بتفشل بـ TypeError بعد أربع دقايق شغل)، وصلّحنا كمان نداء تاني كان هيفشل عند مرحلة الصوت، وضفنا فحص تلقائي بيمسك النوع ده من الأخطاء قبل ما توصلك.

Files in this archive (extract at the project root, `~/autovideo`):

- `autovideo/pipeline/build.py` (modified; this file also carries the
  entry-point `cli()` from the earlier patch, so it replaces the version he
  hand-edited and then sed'ed)
- `autovideo/media/audio.py` (modified)
- `tests/callcheck.py` (new)
- `tests/test_call_signatures.py` (new)
- `tests/test_media_audio.py` (new)

Tests: 478 (463 before, 15 new). Full suite green on a clean extraction of
`autovideo_20261218_full.tgz` plus the Gemini patch plus this one.

## 1. The failure he hit

`panel.log` ended with `== STAGE DONE: new_job (267s)`, `Topic: قصة صفية بنت
حيي`, then `BUILD FAILED: TypeError: notify() missing 1 required positional
argument: 'msg'`. Four minutes of work, then a crash on the first
notification, which is the very next thing after the script is written.

`autovideo/notify.py` defines `notify(title, msg, level="info", dedupe_key=None,
cooldown=600)`. `pipeline/build.py` called it with one argument at four places,
because the old project's `notify` took one.

The four calls now, with the words that actually go to the phone:

| line | title | message |
| --- | --- | --- |
| start of work | `بدأ العمل` | `الموضوع: <topic>` |
| incomplete | `المهمة غير مكتملة` | `⏸ لم يتم تكرار أي منصة ناجحة. راجع حالات الرفع غير المؤكدة قبل إعادة المحاولة.` |
| published | `تم النشر` | `✅ اكتملت المنصات المطلوبة` + title + the youtu.be link |
| done, no video | `تمت المهمة` | `✅ اكتملت المهمة المطلوبة` + title |

`level` is left at its default, so the sound and vibration behaviour of a
notification is exactly what it was; only the title/message split is new.

## 2. The second bug the sweep found

`pipeline/build.py:140` calls
`make_audio_edge(i, scene, work, cfg=cfg)`, but
`media/audio.py:86` was `def make_audio_edge(i, scene, work=None, voice=None,
rate=None)`: no `cfg` parameter. That is a `TypeError` on the first audio
scene, so his next run would have died at the audio stage right after the
images finished.

Fixed by giving the function the `cfg=None` parameter it was always meant to
have, and reading `voice` and `tts_rate` from it (`config.CFG` when nothing is
passed), which is what every other module in `media/` already does. Explicit
`voice=`/`rate=` arguments still win.

## 3. The check for the whole class

`tests/callcheck.py` parses the package and compares each call with the
signature it resolves to: functions defined in the same module, functions
imported from another package module, module-attribute calls
(`config.load(...)`), instance methods (`hooks.set_thumbnail(...)`) and
`self.method(...)` inside a class. It reports a missing required argument, a
missing positional that is not covered by a keyword, too many positional
arguments, an unexpected keyword, and a value passed both positionally and by
keyword.

Numbers on the current package: 75 modules, 544 functions and methods, 1,001
calls checked, 5,071 skipped. Skipped means it cannot know the target: library
and builtin calls, callables passed in as parameters (`gemini_fn(...)`),
functions taking `*args`/`**kwargs`, and calls with `*`/`**` in the call.

`tests/test_call_signatures.py` runs that over the real package and fails on
any finding, plus an explicit check that every `notify(...)` call supplies a
title and a message, plus seven self-tests that feed the checker deliberately
broken code so a silent regression in the checker itself cannot make the
package test pass on nothing.

With the old `build.py` and `audio.py`, this test reports exactly the five
call sites fixed above.

## What the sweep did NOT find

No other argument-count or keyword mismatches anywhere in the package. The
`upload_log`, `history`, `state`, `errors`, `logs` and `media/*` modules the
merge touched all line up.

What the checker does not cover, and nobody should assume it does: the number
of values a function returns (a function that used to return a tuple and now
returns one value would pass), methods on objects whose class the checker
cannot infer, keyword names of library calls, and anything reached through a
variable holding a function.

## How to apply

```
cd ~/autovideo && tar xzf autovideo_patch_notify_20261218.tgz
```

No restart needed for the build path.
