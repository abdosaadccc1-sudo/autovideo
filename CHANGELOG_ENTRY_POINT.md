# Patch: the build entry point (panel Start button)

Arabic one-line summary for him:

> زر البدء في اللوحة بقى يشتغل فعلاً: الأمر اللي كان بيشغّله كان بيخرج من غير ما ينفّذ أي حاجة، ودلوقتي بينفّذ المهمة، وأي خطأ بيظهر في اللوج بسطر واضح بدل الخروج الصامت.

Files in this archive (extract at the project root, `~/autovideo`):

- `autovideo/pipeline/build.py` (modified)
- `tests/test_entry_points.py` (new)

Tests: 448 (440 before, 8 new). Full suite green on a clean extraction of the
base tarball with this patch applied.

## The bug

`autovideo/pipeline/build.py` had no `if __name__ == "__main__"` block. Every
launch of it as a module, `python -m autovideo.pipeline.build`, imported the
module and exited with code 0 without executing `main()`. That is the exact
command `panel/jobs.py:141` (`start_job`) runs for the panel's Start button,
and the command the README documents.

So pressing Start spawned a process that ended immediately: no log lines, no
state change, no notification, no video, and the lock released at once so the
page looked idle again. The 440 tests passed because they call `build.main()`
directly; nothing exercised the command line. Reproduced before the fix:
`python3 -m autovideo.pipeline.build` in the clean tree exits 0 and prints
nothing.

## What changed

1. `build.py`: new `cli()` that calls `main()` and returns an exit code.
   - `0` when the task finished (SUCCESS) or stopped at a known state
     (INCOMPLETE, which `main()` reports itself).
   - `0` for `hold_before_upload`, because that is the user's own setting
     asking for a stop before upload, not a failure; `main()` already prints
     the HOLD line.
   - `1` for anything else, with one line on stdout:
     `BUILD FAILED: <ErrorType>: <message>` so the panel log and any cron log
     show it instead of a silent exit.
   - `SystemExit` passes through untouched.
2. `build.py`: the `if __name__ == "__main__": sys.exit(cli())` block.
3. `tests/test_entry_points.py`, 8 tests:
   - every module the package launches with `-m` (found by scanning the
     source for `"-m", "autovideo.…"` launch sites, so a new launch site is
     covered automatically) must exist and must have a `__main__` block whose
     body actually calls something. Today that set is `pipeline.build`,
     `adhkar.auto`, `adhkar.manual`, `adhkar.reel_video`, `quotes.auto`,
     `quran.video`.
   - `cli()` returns 0 when `main()` finishes, returns 1 and prints
     `BUILD FAILED` with the error type and message when `main()` raises,
     treats `hold_before_upload` as a clean stop, and reports other
     `PermanentError`s.
   - one real subprocess run of `python -m autovideo.pipeline.build` in a temp
     project root where `work` is a file, so `main()` fails immediately at
     work-directory setup: asserts a non-zero exit and the failure line. No
     network, no ffmpeg, no publishing.

   Checked that the test catches the original bug: deleting the guard from a
   copy of the patched tree makes 2 of the 8 fail.

`main()` itself is untouched. Behaviour is otherwise identical.

## Scope notes

- The other five launched modules are checked from their source, not run,
  because running them publishes videos. `pipeline.build` is the only one that
  can be run harmlessly.
- `run_video.sh` and the cron/schedule writer are not touched in this patch.
- An exception escaping `main()` still produces only a log line, no phone
  notification. That gap is unchanged here.
- This archive contains no `__pycache__` files.

## How to apply

```
cd ~/autovideo && tar xzf autovideo_patch_entrypoint_20261218.tgz
```

Then restart the panel (`cd ~/autovideo && python -m autovideo.panel.server`).
