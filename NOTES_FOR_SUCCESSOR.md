# Notes for whoever picks this up

This tree is the full package **with the Islamic-topics patch already applied**.
It is the successor of `autovideo_new_steps12_20261217.tgz` (the version that
was installed on the phone). Everything below is what differs from that first
full tarball, in order.

## 1. Islamic topics for the main pipeline

- `autovideo/script/topics.py` defaults to fifteen Islamic areas in this order:
  قصص الأنبياء، قصص الصحابة، قصص القرآن وأخبار الأمم السابقة، معجزات النبي ﷺ، السيرة
  النبوية، التاريخ الإسلامي والفتوحات، علماء وأئمة، أشراط الساعة والغيبيات، العقيدة
  وأركان الإيمان، فقه العبادات مبسط، أخلاق النبي ﷺ وسلوكه، إعجاز القرآن واللغة
  العربية، أذكار وأدعية وأثرها، قصص التابعين والصالحين، أحكام ومعاملات يومية.
- Optional override: `topics.json` at the project root, a JSON list of strings.
  Missing, empty, invalid JSON, not a list, or no usable strings: falls back to
  the built-in list, never raises. A mixed list keeps the strings.
- `TOPIC_AREAS` is still exported (it is the default list) so older callers work.
- `pick_area(state, rng=random, path=None)` reads the file each call.

## 2. Religious accuracy guard

- New file `autovideo/script/religious.py`. It holds `RULES` (one Arabic
  block), the quote/source/ruling patterns, `violations()`, `correction_prompt()`
  and `check_and_fix()`.
- `writer.generate(..., cfg=None)` appends `religious.prompt_block(cfg)` to the
  script prompt. `pipeline/job.py` passes `cfg`.
- `factcheck.fact_check()` runs `religious.check_and_fix()` last, after both
  fact-check passes.
- Flagged: a quoted hadith with no named source in the same sentence, and fatwa
  phrasing. Sources that count: البخاري، مسلم، الترمذي، أبو داود، النسائي، ابن
  ماجه، أحمد، الموطأ، متفق عليه، صحيح، سورة، آية، القرآن، رواه.
- Fix order: one model correction pass, then removal of the offending sentence
  if it is still there. A scene whose only sentence was an unsourced hadith can
  end up empty, which makes the build fail loudly instead of publishing a wrong
  hadith. That is deliberate.
- Switch off: `"religious_guard": false` in `config.json`. Both halves stop.

## 3. Network card on the panel

- `autovideo/panel/server.py`: `/api/net` used to measure in a background
  thread, so the first response was null and the card showed dashes.
- Now the first call measures synchronously through `_net_measure()` with the
  same six second timeout. Cached and background paths are unchanged.

## 4. Test-only fix

- `tests/test_quran_auto.py` had a test that assumed the suite ran on a
  Thursday (it wrote a weekday-4 schedule but let the code read the real
  clock). It now passes a fixed date. No production code changed for this.

## Test count

440, up from 416. New files: `tests/test_topics.py` (6) and
`tests/test_religious.py` (18); the rest are additions to
`tests/test_panel_routes2.py`.

## How to run

```
python3 -m unittest discover -s tests
python3 -m autovideo.panel.server        # panel on 127.0.0.1:8767
```

## Where things live

Everything the package reads at runtime stays in the project root, unchanged
from the first tarball: `config.json`, `state.json`, `history.json`,
`schedule.json`, `custom_settings.json`, `fonts/`, `font.ttf`, the background
folders, `quran_reciters.json`, `social_links.json`, the adhkar and quote data
files, and the three html files. The new optional file is `topics.json`.

## Two behaviours kept as they are on purpose

- One adhkar slot still publishes three videos, and the per-slot `fb` and
  `save` flags are still ignored. Both places carry a TODO.
- `FB_STORY_VERSION` stays at `v20.0`, matching today's behaviour.

## 5. Build entry point (added after the sections above)

- `autovideo/pipeline/build.py` had no `if __name__ == "__main__"` block, so
  `python -m autovideo.pipeline.build` (what the panel's Start button runs, and
  what the README documents) imported the module and exited 0 without doing
  anything. It now has `cli()` plus the guard.
- `cli()` calls `main()`, returns 0 for SUCCESS, INCOMPLETE and
  `hold_before_upload`, and 1 for anything else after printing one line
  `BUILD FAILED: <Type>: <message>`. `main()` itself is unchanged.
- `tests/test_entry_points.py` adds 8 tests, including one that scans the
  package for every `-m autovideo.x` launch site and requires that module to
  have a `__main__` block that actually calls something, and one that really
  runs `python -m autovideo.pipeline.build` in a temp root and asserts a
  non-zero exit with the failure line.
- The suite is now 448 tests, not the 440 quoted in the section above (that
  count was correct as of the Islamic-topics patch).

## 6. Gemini retry, notify calls, and a static call check (latest)

- `script/writer.py`: the script request now retries a transient Gemini error
  (5xx, 408/425, a dropped connection, a malformed body) four times per model
  with waits of 3, 8 and 20 seconds, logs one line per retry, and falls through
  `gemini_fallbacks` instead of aborting on the first 503. 400/401/403, a bad
  key and 429 still fail at once. A 404 on a model name moves to the next model.
- `pipeline/build.py`: the four `notify()` calls now pass a title and a message.
  They were passing one argument, so every run died with
  `TypeError: notify() missing 1 required positional argument: 'msg'` right
  after the script was written.
- `media/audio.py`: `make_audio_edge` now accepts the `cfg` keyword that
  `pipeline/build.py` was already passing. Without it the audio stage would
  have raised `TypeError` on the first scene.
- `tests/callcheck.py` + `tests/test_call_signatures.py`: a static AST check
  that every call to a package function matches its signature (missing,
  extra, unexpected keyword, duplicate). 1,001 calls checked, 5,071 skipped
  because the target cannot be known statically. It does not check return
  value counts.
- The suite is now 478 tests.

### Resuming after a failure

The build itself resumes: scene flags live in `state.json`, `scenes.parallel_phase`
skips a scene whose flag is set, and `state.reconcile` re-checks the files on
disk at the start of every run. So running
`python -m autovideo.pipeline.build` again continues where it stopped and
keeps the images already generated.

The panel is different: its Start button refuses while a job is incomplete
(409 "هناك مهمة سابقة غير مكتملة"), and its Stop button calls `reset_state()`,
which throws the job away. So Stop-then-Start regenerates everything,
images included.
