# autovideo cleanup, batch 4, 14 December 2026

Fourth package. Apply it on top of batches 1, 2 and 3. Two files changed, one
test file added.

## How to apply

```
cd ~/autovideo
mkdir -p ~/autovideo_before_batch4
tar -czf ~/autovideo_before_batch4/code.tgz instagram_drive_uploader.py auto_video_candidate.py av tests
tar -xzf ~/storage/downloads/autovideo_batch4_20261214_v2.tgz
```

## Part 1: Instagram now finds the page token

`config.json` holds the page token as `fb_page_token`, but four places asked for
`page_token`, found nothing, and gave up before sending any request:

- `instagram_drive_uploader.py` line 166, in `upload_instagram`
- `instagram_drive_uploader.py` line 320, in `publish_instagram_story`
- `instagram_drive_uploader.py` line 375, in `upload_instagram_reel`
- `av/uploaders/instagram.py` line 15, in `upload_instagram_photo`

Each now reads `cfg.get("fb_page_token") or cfg.get("page_token")`. New name
first, old name second, so a config that only has `page_token` behaves exactly as
before. `stats_lib.py` and `quote_lib.py` already read both names, so this makes
the rest of the project agree with them.

Before this, nothing on Instagram was publishing from any of those four paths:
the main videos failed three times and then dropped Instagram, adhkar printed
`❌ Instagram Reel FAILED.` on every run, and quote photos printed
"تخطي صورة إنستجرام: بيانات الحساب غير موجودة".

## Part 2: videos over 60 seconds are skipped, not failed

The Instagram account will not publish video longer than 60 seconds. Only one of
the four paths could send a longer video: `upload_instagram`, the one the main
pipeline uses. The other two video paths already cut to 58 seconds before
sending, and the fourth sends a photo.

`upload_instagram` now measures the video with `ffprobe` before it builds the
caption or sends anything. Over the limit, it raises `InstagramSkipped` and
nothing is uploaded and nothing is trimmed.

The limit is one constant at the top of `instagram_drive_uploader.py`:

```python
IG_MAX_SECONDS = 60
```

A video exactly 60 seconds long is allowed. If the length cannot be measured at
all, the upload goes ahead as before, so a broken `ffprobe` can never silently
switch Instagram off.

### What a skip does, and what it does not do

The step that calls Instagram in `auto_video_candidate.py` was moved into a small
function, `_ig_deliver()`, so this could be tested. On a skip it:

- writes exactly one line to the log, for example:
  `2026-12-14 20:15:01 Instagram skipped: final.mp4 is 74.2s, over the 60s limit`
- does **not** increment `ig_attempts`
- does **not** send "فشل رفع إنستجرام"
- does **not** set `ig_last_error`
- records `job["ig_skipped"] = "duration"` in `state.json`
- sets `required_uploads["ig"] = False` for this job, so the job finishes
  normally instead of staying incomplete forever. Without this the job would
  never complete, and `new_job()` refuses to start a new video while the
  previous job is unfinished, so the whole pipeline would stall. The next job
  reads the Instagram setting again from `custom_settings.json`.

A real failure (Meta rejects the video, network dies) still behaves exactly as
before: it counts an attempt, sends the failure notification, and after three
attempts drops Instagram for that job.

The panel's own retry button also stays clean: `InstagramSkipped` is a
`PermanentError`, which `core/upload_orchestrator.upload_one` already treats as
"do not retry", so pressing retry on a too-long video logs one line and stops
instead of trying three times.

### One line for the user

> إنستجرام: أي فيديو أطول من ٦٠ ثانية بيتخطى بسطر واحد في اللوج من غير إشعار فشل، والمهمة بتخلص عادي؛ واللي في حدود الدقيقة بيترفع زي ما هو.

## Part 3: one misleading log line removed

`_ig_trim()` used to raise an internal "IG_SKIP: Video is less than 58s" for
short videos, catch it in the same function, and print `IGDBG trim failed
IG_SKIP: Video is less than 58s`. Short videos were always handled correctly,
but the line reads like an error. The two branches did the same thing, so the
raise is gone and the function returns the file unchanged. Same behaviour, one
confusing line fewer.

## What to test after copying

1. `python -m unittest discover -s tests`. Expect `Ran 46 tests` and `OK`.
2. A video under 60 seconds through the Instagram path, to confirm the token fix
   still publishes.
3. A video over 60 seconds with Instagram on, and check `log.txt` has one
   `Instagram skipped:` line, that no "فشل رفع إنستجرام" notification arrives,
   and that the job reaches `RESULT: SUCCESS` instead of staying incomplete.

## Files in this package

```
instagram_drive_uploader.py     changed  (token fix, duration guard, trim log cleanup)
auto_video_candidate.py         changed  (InstagramSkipped import, _ig_deliver step)
av/uploaders/instagram.py       changed  (token fix)
tests/test_instagram_keys.py    new      (which key wins, old name still works)
tests/test_instagram_skip.py    new      (skip before any request, no attempt counted)
CHANGELOG_BATCH4.md             new      (this file)
```
