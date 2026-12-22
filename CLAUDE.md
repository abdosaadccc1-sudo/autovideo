# CLAUDE.md

> **ملخص عربي:** autovideo بيولّد فيديو وثائقي عربي (16:9، 720p) من غير تدخل بشري: Gemini بيكتب السيناريو،
> والصور من فيديو ستوك أو Cloudflare أو بديل حسب `image_fallback`، والتعليق بصوت edge-tts، وكل مشهد بيتحول
> مقطع بترجمة محروقة، وبعدين دمج واحد فيه مقدمة وخاتمة وعلامة مائية وموسيقى وتسوية صوت، وبعده رفع اختياري
> على يوتيوب وفيسبوك وتيك توك وإنستجرام. التشغيل `python -m autovideo.pipeline.build`، والإعدادات `config.json`،
## Run

`python -m autovideo.pipeline.build` -> `autovideo/pipeline/build.py:cli()` -> `main()`; runs in Termux
and in GitHub Actions. Exit 0 = finished or a known stop (`hold_before_upload`, `AV_STAGE=script`);
1 = unexpected error. `main()` in order:
1. `health_check()`, then `_discard_stale_job()` (6h / 3 attempts, else the old job is dropped).
2. `job.new_job()`: Gemini script, `factcheck` (strict - a failure stops the build), `proofread`,
   tashkeel. The religious guard re-runs after each of those and blocks on any violation.
3. Per-scene phases (`pipeline/scenes.py`): `image` (`image_workers`, default 2), `audio`, `clip`.
4. `pipeline/length.py`: real mp3 total vs target; under 92% -> one expansion pass, guarded again.
5. `media/video.py:concat()`: one ffmpeg pass - intro/outro, xfade, watermark, music ducking,
   loudnorm. Captions are burned per scene, not here.
6. `check_video()` then `verify.verify_final()`: reads `final.mp4` itself (duration, audio level,
   captions in the picture, watermark in its corner) and fails the build loudly.
7. Local save, uploads, `history.add()`, cleanup. `job["uploaded"]` is set only here, and only when
   the local save and every required platform are complete with no uncertain upload.
## Media order per scene (`media/images.py:make_image`)

1. **Stock video** when `stock_video` is true - first, whether `ai_first` is true or false (the name
   is legacy). `ai_first: true` (default) needs `stock_pick.video_ok` and a minimum length to pass;
   `ai_first: false` takes the first hit unchecked.
2. **Cloudflare image**. A 429 or auth error retires that token for the run; the next provider is
   tried at once, never after a sleep.
3. **`image_fallback`** when Cloudflare fails: `none` (default) fails the scene and stops the build;
   `pollinations` uses their image as is (test only, it carries their logo); `crop` removes their
   bottom logo strip and refills the frame.
4. Only when `ai_first` is false: Commons, then Pixabay, then the previous scene's image.
## Layout and config

- `autovideo/script/` - `writer`, `topics`, `factcheck`, `religious`. `autovideo/media/` - `images`,
  `cf_image`, `providers`, `stock_pick`, `commons_pick`, `audio`, `video`.
- `autovideo/pipeline/` - `build`, `job`, `scenes`, `length`, `verify`, `review`, `local`;
  `autovideo/publish/` - one module per platform plus `desc.py`; `autovideo/panel/` calls `main()`;
  `autovideo/compat/` holds OS shims (Windows fcntl).
- `config.json` (repo root, git-ignored) loads into `config.CFG`; panel overrides live in
  `custom_settings.json` (`config.CUSTOM_CFG`); `schedule.json` supplies minutes when `AV_SCHED` is set.
- Keys that change behaviour: `gemini_key`, `gemini_model`, `cf_pool`, `privacy`, `save_local`, `minutes`,
  `scene_secs`, `max_scenes`, `image_workers`, `image_fallback`, `voice`, `voice_rate` (falls back to the
  old `tts_rate`), `voice_pitch`, `voice_wpm`, `intro_sec`, `outro_sec`, `subs`, `watermark`, `stock_video`,
  `music`, `loudnorm`, `fact_check_strict`, `religious_guard`.
- `AV_STAGE=script` stops after the script phase for review and writes `script_review.md`; `full`
  (default) builds the video and resumes the same job from `state.json`.
- `state.json` = current job + `attempted_topics`; `history.json` = finished videos. Both are the CI
  cache; `work/` is never cached and is wiped after a successful run. Output is `work/final.mp4`
  (plus per-scene `N.jpg`, `N.mp3`, `N.vtt`, `N.mp4`), copied to the phone when `save_local` is true.
## Rules

- Never change behaviour silently; every change ships with tests: `python -m unittest discover -s tests`.
- CI: `privacy` = `unlisted` (also the default in `publish/youtube.py`), `save_local` = `false`,
  `PYTHONUNBUFFERED=1`, ffmpeg installed by the job.
- Never commit secrets; `config.json` and `.env` are git-ignored and CI writes `config.json` from them.
- A throttling provider hands over to the next one immediately, never sleeps on a quota.
- Nothing in the repo root may shadow a stdlib module (`tests/test_repo_hygiene.py`).
