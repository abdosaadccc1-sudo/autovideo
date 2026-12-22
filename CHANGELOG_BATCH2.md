# autovideo cleanup, batch 2, 14 December 2026

This is the second package. Apply the first one (`autovideo_cleanup_20261214.tgz`)
before this one. Every file here is the full file, so if you skipped the first
package this one still leaves the project consistent except for
`core/upload_orchestrator.py`, which is included again unchanged.

## How to apply

```
cd ~/autovideo
mkdir -p ~/autovideo_before_batch2
tar -czf ~/autovideo_before_batch2/code.tgz auto_video_candidate.py core av state_guard.py alerts.py adhkar_auto.py adhkar_manual.py tests
tar -xzf ~/storage/downloads/autovideo_batch2_20261214.tgz
```

## What changed

### 1. One upload implementation instead of two

Before: `auto_video_candidate.py` had its own `upload()`, `upload_facebook()`,
`upload_tiktok()` and `_fb_thumb_path()` (about 180 lines), and `av/uploaders/`
had a second, newer set. The cron job used the first set; the panel's retry
button and `quote_lib.py` used the second. Only the second one wrote to
`upload_errors.jsonl`, sent a failure notification and handled a YouTube quota
rejection properly.

Now there is one set, in `av/uploaders/`. The four functions in
`auto_video_candidate.py` are five to eight lines each and call it. Nothing
calls the old copies any more.

One line makes this safe: `sys.modules.setdefault("auto_video_candidate",
sys.modules[__name__])` near the top of `auto_video_candidate.py`. When the cron
runs the file as `__main__`, a plain `import auto_video_candidate` from inside
`av/uploaders/` would have loaded the file a second time, and the second copy
would have had its own `CFG` and its own `JOB_STYLE`, so thumbnails would have
been drawn with the wrong style. With that line, the import finds the running
module. I checked this: `CFG` and `build_desc` are the same objects in both
places.

`tests/test_upload_safety.py` and `tests/test_tiktok_safety.py` were rewritten
to import from the new home. Every assertion they made before is still there.
Two were added: a failed upload must leave a line in `upload_errors.jsonl`, and
the main script must no longer contain the old inline TikTok body.

### 2. The Telegram notification path is gone

You confirmed there is no Telegram in the project, so the branch in
`core/notify.py` that read `tg_bot_token` and called `api.telegram.org` is
removed, and `alerts.py` no longer has its own copy of it. `alerts.py` now just
calls `core/notify.py`, so there is one notification path instead of two.

What replaced it, so a failure cannot vanish:

- one line in the normal log, in the same shape as the rest of the log:
  `2026-12-14 18:02:11 UPLOAD FAILED youtube - <title> - <reason>`. Under cron
  this lands in `log.txt`, which the panel and `doctor.py` both read.
- one line in `upload_errors.jsonl`, the file the panel's "أخطاء الرفع" page
  shows.
- the phone notification through `termux-notification`, as before.

The log lines are written even when the phone notification is skipped as a
repeat, so the record is always there.

### 3. `state_guard.reconcile()` is now called

`state_guard.py` was broken: it imported `valid_clip` and `_good_image` from
`shots.py`, and those two functions do not exist anywhere in the project, so
importing the file raised `ImportError`. That is why the call an old patch tried
to insert into `main()` was never there.

I gave `state_guard.py` its own two helpers, written to be lenient on purpose:
they notice missing, empty and unreadable files, and they do not judge picture
quality. A strict check there would delete good work and pay to generate it
again. If a clip's duration cannot be measured at all, the clip is kept.

`main()` now calls it before the image, audio and clip phases, but only when the
final video does not exist yet:

```
if not (job.get("final") and os.path.isfile(_final_path)):
```

That condition is the answer to the question you asked me to check. Without it,
reconcile can clear a scene's clip flag on a job whose `final.mp4` is finished
and valid, and the strict completeness check in `main()` runs before the concat
step, so the run would stop with `scenes incomplete` instead of uploading the
finished video. With the condition, a finished video goes straight to upload
exactly as before, and reconcile only touches jobs that are going to be built
again. A finished video cannot be lost: reconcile never deletes `final.mp4`, and
it never touches `saved_file` or a platform id.

`tests/test_state_guard.py` is new. It covers a half-finished job (one scene
complete, one with a missing audio file, one with files present but flags
false), a healthy job that must not change at all, a missing final video, and the
`uploaded` flag without a platform id.

### 4. adhkar now actually publishes to YouTube and Facebook

`adhkar_auto.py` and `adhkar_manual.py` imported `youtube_uploader` and
`facebook_uploader`, two modules that are in `_trash/archive/old_uploaders/` and
not in the project. Every adhkar run printed `No module named 'youtube_uploader'`
into `adhkar.log` and nothing was published. The old YouTube module also needed
`googleapiclient` and `google_auth_oauthlib`, which the project does not use
anywhere else.

New file `adhkar_publish.py` publishes through `av/uploaders/`, the same code the
main videos use. It passes `st=None`, so adhkar never reads or writes
`state.json`, and it passes a fixed description so the text you write is the text
that gets posted. Tags stay `أذكار, إسلام, shorts` as before.

Other fixes in `adhkar_auto.py`:

- the file started with two functions above the `#!` line and above the
  description, same leftover as the main script. Moved below the imports.
- `json.load(open("config.json"))` used a path relative to the current folder.
  If cron does not `cd ~/autovideo` first, this fails before anything runs. It now
  uses the project folder.
- `fb_upload()` was an unused 35-line copy of the Facebook upload that called
  `curl`. Removed.
- the TikTok branch printed `✅ TikTok Draft uploaded!` without uploading
  anything, because `tiktok_upload.py` has no `upload_tiktok` function. It now
  says plainly that adhkar does not post to TikTok.
- a failed Instagram step printed to the screen only. It now also writes to
  `adhkar.log`.

**What will start publishing:** from the first run after you copy this in, every
adhkar slot that has `upload_youtube` or `upload_facebook` turned on in
`config.json` will actually post. Before, nothing did. Videos go up **public**
(`PRIVACY` at the top of `adhkar_publish.py`, one line to change if you want
private), even if `config.json` has `privacy` set to private for the main videos,
because the old adhkar code was written for public shorts.

**What to watch on the first run:** open `adhkar.log` and check you see
`✅ يوتيوب: <video id>` and `✅ فيسبوك: <id>`. If you see `❌` instead, the reason
is on the same line. The first YouTube upload can fail with a quota error if the
main videos already used the day's quota; that is not a bug, it is the same
shared YouTube quota. Also check that the description on the first published
short is the one you expect.

One thing I did not change: `upload_facebook_story()` in `adhkar_auto.py` reads
`page_id` and `page_token` from `config.json`, but your config uses
`fb_page_id` and `fb_page_token`, so it returns immediately and posts no story.
Turning it on is a separate permission question, so it stays as it is.

## What the cron run does differently when an upload fails

Nothing changes when an upload succeeds. On failure:

| Where | Before | Now |
|---|---|---|
| YouTube 4xx/5xx | one line on screen | same line, plus one line in `upload_errors.jsonl` with the API reason and body, plus one phone notification, plus one `UPLOAD FAILED` line in `log.txt` |
| YouTube quota | `RESULT: STOPPED (quota)` and one notification | same, plus an `upload_errors.jsonl` line and an `UPLOAD FAILED` line, plus one extra notification naming YouTube |
| Facebook 4xx / 5xx / no id | one line on screen | same line, plus `upload_errors.jsonl`, plus a phone notification, plus `UPLOAD FAILED` in the log |
| TikTok rejected | one line on screen | same line, plus `upload_errors.jsonl`, plus a phone notification, plus `UPLOAD FAILED` in the log |
| TikTok exit 75 (uncertain) | one line on screen, run ends `INCOMPLETE` | same, plus the same three records. `main()` still ends `INCOMPLETE` with the same exit code, because the wrapper turns the uploader's `PermanentError` back into a plain failure |
| State of the job | unchanged | unchanged. Same `state.json` keys, same flags, same retry rules |

The visible difference is more phone notifications on a failed upload (one per
platform, at most one every 30 minutes per video title) and a record you can read
later on the panel's "أخطاء الرفع" page.

## What to test after copying

1. `python -c "import auto_video_candidate, uploaders, state_guard, adhkar_publish"`
   in `~/autovideo`. No output means the imports are fine.
2. `python -m unittest discover -s tests`. Expect `Ran 23 tests` and `OK`, plus
   `ALL TESTS PASSED: 25` printed by the TikTok file. All of them passed here.
3. `python doctor.py` and read the result.
4. One real video through the panel, to YouTube. This is the only way to test the
   upload path you just unified.
5. One adhkar slot by hand: `python adhkar_auto.py --test 1`. It generates a
   video and publishes it, then check `adhkar.log`.
6. If a video fails to upload, check that `upload_errors.jsonl` got a line and
   that the panel's error page shows it.

## What I did not touch

- **`adhkar_auto.py` titles.** Every adhkar video is titled
  `أذكار النوم - الذكر N` no matter which category it came from, because the
  title is hardcoded. `adhkar_manual.py` uses the real category name from
  `adhkar_raw_1.json`. Changing this changes what gets published, so it is your
  call.
- **The `fb` and `save` arguments of `run()` in `adhkar_auto.py`.** They are
  accepted and ignored; the platforms come from `config.json`. Left alone so the
  callers do not change.
- **The Instagram branch of the adhkar flow.** `upload_instagram_reel()` and
  `publish_instagram_story()` do exist in `instagram_drive_uploader.py`, so that
  path works as it did. I only changed how its failures are reported.
- **`main()`'s own notification helper** (`notify()` / `local_notify()` in
  `auto_video_candidate.py`). It is a separate termux-only path that hides
  secrets from the message text. It was never Telegram, so it stays.
- **The 200-line `_make_thumb_new()`** in `auto_video_candidate.py`, still with
  three unused locals.
- **`used_topics`** in `state.json`, still written by nothing.
- **`yt_reauth.py` and `yt_reauth2.py`**, still the same tool twice.
- **`config.json` and every key in it.** No secret was read, moved or changed.

## Files in this package

```
auto_video_candidate.py       changed  (uploaders delegate, module alias, reconcile call)
av/uploaders/youtube.py       changed  (privacy= parameter, default unchanged)
av/uploaders/facebook.py      changed  (attach_thumb= parameter, default unchanged)
core/notify.py                changed  (Telegram removed, log + upload_errors lines)
core/upload_orchestrator.py   same as batch 1, included so this package stands alone
alerts.py                     changed  (delegates to core/notify.py)
state_guard.py                changed  (own helpers, no more broken import)
adhkar_publish.py             new      (adhkar publishing through av/uploaders)
adhkar_auto.py                changed  (repointed, header, config path, dead code)
adhkar_manual.py              changed  (repointed)
tests/test_upload_safety.py   changed  (imports av/uploaders, same assertions + 2)
tests/test_tiktok_safety.py   changed  (imports av/uploaders, same assertions + 3)
tests/test_state_guard.py     new      (half-finished job)
CHANGELOG_BATCH2.md           new      (this file)
```
