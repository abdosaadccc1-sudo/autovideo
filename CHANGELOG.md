# autovideo cleanup, 14 December 2026

This package contains only the files that changed, plus two new files. The paths
inside the archive match the project, so extracting it inside `~/autovideo`
replaces the old files in place. Nothing else in the project was modified.

## Before you copy anything

Back up the files that will be overwritten:

```
cd ~/autovideo
mkdir -p ~/autovideo_before_cleanup
tar -czf ~/autovideo_before_cleanup/code.tgz auto_video_candidate.py core av
```

Then copy the package in:

```
cd ~/autovideo
tar -xzf ~/storage/downloads/autovideo_cleanup_20261214.tgz
```

## What changed

### 1. `auto_video_candidate.py`, header

The first two lines were two `import` lines sitting above the
`#!/usr/bin/env python3` line and above the file's description. An old patch
script stuck its own lines at the top of the file, so the description stopped
being a description and `#!` stopped being the first line.

Now the file starts with `#!`, then the description, then the imports. One of the
two imports (`run_lock`, `run_uploads` from `upload_pipeline.py`) was never used
in the file, so it went, along with the unused `threading` import.

Why: this is the shape that makes a file confusing to read later. How the script
runs does not change.

### 2. `auto_video_candidate.py`, three small leftovers

- In `main()`, right after `required = _delivery_policy(job)` there was
  `save(st)` followed by `if not job.get("uploaded"): save(st)`. That is the
  same write twice. The second one is gone.
- `import subprocess as _sp` in the middle of `main()` was never used. Removed.
- Seven calls used `os.path.expanduser("~/autovideo/...")` to find `font.ttf`,
  `music.mp3`, `sfx/boom.wav`, `sfx/whoosh.wav` and `intro.mp4`/`outro.mp4`,
  while the rest of the file uses `BASE` (the folder the script sits in). They
  now use `BASE`. On your phone both point at the same folder, so nothing moves.

### 3. `auto_video_candidate.py`, `upload_tiktok()` return value

`upload_tiktok()` returned the exit code of the TikTok subprocess. Exit code `0`
means success, but `0` is also "false" in Python, so any code that wrote
`if upload_tiktok(...)` would read a successful upload as a failure. It now
returns `True` on success and `None` otherwise, like `upload()` and
`upload_facebook()` already do. Nothing in the project checks this return value
today, so nothing changes now. It just stops the trap from catching anyone later.

### 4. `core/upload_orchestrator.py`, no retry after an uncertain upload

This is the file the panel's "retry upload" button uses. It retried every failed
upload three times, with a 30 second and then a 60 second wait.

The problem: the uploaders set a flag (`yt_upload_uncertain`,
`fb_upload_uncertain`, `tiktok_upload_uncertain`, `ig_upload_uncertain`,
`ig_publish_uncertain`) before they contact the platform, and only clear it when
they know for sure what happened. The flag means "this may already be posted".
The retry loop ignored it, so a network error in the middle of an upload could
post the same video twice.

Now, if the uploader comes back with that flag set, the loop stops, writes the
reason to `upload_errors.jsonl`, sends one failure notification, and returns
false. The panel then shows the failure and you check the platform before
pressing retry again. Uploads that fail cleanly (a rejected request, a 4xx) still
retry three times exactly as before.

Why: a duplicate post on a public channel cannot be undone, and it is the kind of
mistake that costs you followers.

### 5. `av/uploaders/youtube.py`, `facebook.py`, `tiktok.py`, `instagram.py`

All four files started with the same 11 line import block, copied from each
other. Most of what it imported was not used in the file (for example
`facebook.py` imported `_yt_headers`, which is a YouTube function). Each file now
imports only what it uses.

Why: it was impossible to tell at a glance whether a file really needed those
imports or was just a copy. No behaviour change.

### 6. New file: `cleanup_old_files.py`

Moves the old one-off scripts out of the project folder into
`_trash/cleanup_<date>/`. It does not delete anything, and it refuses to move a
file that something else still imports.

```
cd ~/autovideo
python cleanup_old_files.py            # shows the list, moves nothing
python cleanup_old_files.py --apply    # moves them
```

It moves 34 files:

- 22 `patch_*.py` scripts. These rewrote other files by find and replace, were
  run once, and their changes are already inside the files. Running one again
  either does nothing or stops with an error.
- 7 `apply_*.py` scripts. Same thing.
- `upload_pipeline.py`. A second, complete retry system (114 lines) that nothing
  calls. `main()` never used it.
- `switches.py`. An interactive menu whose "start" button runs
  `python auto_video.py`, a file that does not exist. It cannot work.
- `rescue_video.py`. A one-time repair script with a hardcoded path and a
  hardcoded assumption of 10 scenes.
- `test_cf.py`, `test_shots_gen.py`. Manual test scripts sitting in the project
  root. The real tests are in `tests/`.
- Any `*.bak*` and `*.restored.py` files in the project root.

## What to test after copying

1. `python -c "import auto_video_candidate"` inside `~/autovideo`. No output
   means the imports are fine.
2. `python doctor.py` and read the result. It checks syntax, imports, config,
   disk, and cron.
3. Run the tests: `python -m unittest discover -s tests` (or run each file in
   `tests/` on its own). All five passed here before and after the changes.
4. One real video from the panel, uploaded to YouTube. This is the only way to
   test a real upload, and change 4 touches that path. The video should appear
   once, and `upload_errors.jsonl` should have no new `uncertain_no_retry` line.
5. If an upload fails, look at `upload_errors.jsonl`. A line with the reason
   `uncertain_no_retry` means the retry was stopped on purpose because the
   upload may already have gone through. Check the platform, then press the
   panel's retry button.
6. `python cleanup_old_files.py` with no arguments first. Read the list before
   you run it with `--apply`.

## What I did not touch, and why

- **The two copies of the upload code.** `auto_video_candidate.py` has its own
  `upload()`, `upload_facebook()`, `upload_tiktok()` (around lines 1537 to 1714), and
  `av/uploaders/*.py` has a second, newer set with extra error logging. The cron
  job uses the first set. The panel and `quote_lib.py` use the second. They are
  not identical: the `av/` versions also write to `upload_errors.jsonl` and send
  a failure notification, and they raise `PermanentError` on a TikTok exit code
  of 75 instead of returning it. Merging them means changing what the cron run
  does when an upload fails, and the test files `tests/test_upload_safety.py`
  and `tests/test_tiktok_safety.py` read those exact functions out of
  `auto_video_candidate.py`. That is a real refactor, not a cleanup, and it
  should be done with a real upload to test against.
- **`adhkar_auto.py` and `adhkar_manual.py` import two modules that do not
  exist.** They do `from youtube_uploader import upload_video` and
  `from facebook_uploader import upload_facebook`. Those two files are in
  `_trash/archive/old_uploaders/`, not in the project. The imports are inside
  `try/except`, so every adhkar video prints `⚠️ YT Failed: No module named
  'youtube_uploader'` into `adhkar.log` and nothing is posted to YouTube or
  Facebook from that path. I did not change it because pointing them at the
  current uploaders would start publishing videos that are not being published
  now. That is your decision, not a cleanup.
- **`alerts.py` and `core/notify.py` read different config keys for Telegram.**
  `alerts.py` reads `telegram_token` and `telegram_chat_id`; `core/notify.py`
  reads `tg_bot_token` and `tg_chat_id`. One of the two never sends anything.
  I did not touch it because I cannot see `config.json` to know which name is
  the real one, and changing it could start sending messages you do not expect.
  Check which names are in `config.json`; then either `quote_auto.py` alerts
  work (if `telegram_*`) or they have been silently doing nothing (if `tg_*`).
- **`state_guard.py` is never called.** It has a `reconcile()` function that
  compares `state.json` with the files on disk, and an old patch tried to insert
  the call into `main()` but it is not there. It is a good check that is simply
  switched off. Wiring it in changes what happens on a half-finished job, so it
  needs its own test.
- **`yt_reauth.py` and `yt_reauth2.py` are the same tool twice.** `yt_reauth.py`
  reads the OAuth client from `new_secret.json`; `yt_reauth2.py` reads it from
  `config.json`. I do not know which one you actually use, so both stayed.
- **`_make_thumb_new()` (about 200 lines in `auto_video_candidate.py`).** It has
  three unused local variables and two unused local imports. It draws the
  thumbnail pixel by pixel, so a mistake there is invisible until you look at a
  finished thumbnail. Not worth the risk for cosmetics.
- **`state.json` still carries a `used_topics` list that nothing writes to.**
  Topic variety now comes from `history.json` (`_recent_topics_from_history`).
  The old list is still validated by `av/state.py` and preserved by
  `panel.py` when you reset. It is harmless, and removing it touches state
  loading, so it stayed.
- **`config.json` and the keys in it.** No secret, token or key was read, moved
  or changed by this cleanup.

## Files in this package

```
auto_video_candidate.py       changed  (items 1, 2, 3)
core/upload_orchestrator.py   changed  (item 4)
av/uploaders/youtube.py       changed  (item 5)
av/uploaders/facebook.py      changed  (item 5)
av/uploaders/tiktok.py        changed  (item 5)
av/uploaders/instagram.py     changed  (item 5)
cleanup_old_files.py          new      (item 6)
CHANGELOG.md                  new      (this file)
```
