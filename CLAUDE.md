# CLAUDE.md

> **ملخص عربي:** autovideo بيولّد فيديو وثائقي عربي (16:9، 720p) من غير تدخل بشري: Gemini بيكتب
> السيناريو، والصور بتيجي من Cloudflare أو Pollinations أو فيديو ستوك أو ويكيميديا، والتعليق
> بصوت edge-tts، وكل مشهد بيتحول مقطع بترجمة محروقة، وبعدين دمج واحد فيه مقدمة وخاتمة وعلامة
> مائية وموسيقى وتسوية صوت، وبعده رفع اختياري على يوتيوب وفيسبوك وتيك توك وإنستجرام. التشغيل من
> `python -m autovideo.pipeline.build`، والإعدادات من `config.json`، والناتج `work/final.mp4`.
> القواعد المهمة: `privacy` لازم unlisted، و`save_local` false في CI، والكاش بيحفظ `state.json`
> و`history.json` بس، ومفيش أي مفاتيح في الريبو.

## What this is

`autovideo` makes one Arabic documentary video per run: script, narration, images, captions,
music, upload. It runs in Termux on an Android phone and in GitHub Actions (Ubuntu, ffmpeg 6.x).

## Entry point and order

`python -m autovideo.pipeline.build` runs `autovideo/pipeline/build.py:cli()` -> `main()`.
Exit 0 = finished or stopped at a known state (e.g. `hold_before_upload`); exit 1 = unexpected error.

`main()` runs, in order:
1. `maintenance.health_check()` and `_discard_stale_job()` (6h / 3 attempts, else the old job is dropped).
2. `job.new_job()`: Gemini writes the script, then `factcheck`, then `proofread`, then tashkeel.
3. Three parallel per-scene phases (`pipeline/scenes.py`): `image`, `audio`, `clip`.
4. `pipeline/length.py`: measures the real mp3 total; if under 92% of the target, one expansion pass.
5. `media/video.py:concat()`: a single ffmpeg pass - intro/outro clips, xfade, watermark, music with
   sidechain ducking, loudnorm. Captions are burned per scene, not here.
6. `media/video.py:check_video()` then `pipeline/verify.py:verify_final()`: reads `final.mp4` itself
   (duration, audio level, captions present in the picture, watermark in its corner) and fails loudly.
7. Local save, then uploads (YouTube, Facebook, TikTok, Instagram), then `history.add()`, then work cleanup.

## Where things live

- `autovideo/script/` - Gemini calls: `writer` (prompt, generate, proofread, expand_scenes), `topics`, `factcheck`.
- `autovideo/media/` - `images` (provider order), `cf_image`, `providers`, `stock_pick`, `commons_pick`,
  `audio` (edge-tts), `video` (clips, concat, captions, watermark).
- `autovideo/pipeline/` - `build`, `job`, `scenes`, `length`, `verify`, `local`, `maintenance`, `deliver`.
- `autovideo/publish/` - one module per platform plus `desc.py` (description, tags, chapters, credits).
- `autovideo/panel/` - the local web panel; it calls the same `build.main()`.

## Config and state

- `config.json` (repo root, git-ignored) is read at import into `config.CFG`. Panel overrides live in
  `custom_settings.json` (`config.CUSTOM_CFG`). `schedule.json` supplies minutes when `AV_SCHED` is set.
- Keys that change behaviour: `gemini_key`, `gemini_model`, `cf_pool`, `privacy`, `save_local`, `minutes`,
  `scene_secs`, `max_scenes`, `image_workers`, `voice`, `voice_rate`, `voice_pitch`, `voice_wpm`,
  `intro_sec`, `outro_sec`, `subs`, `watermark`, `stock_video`, `music`, `loudnorm`.
- `state.json` holds the current job and `attempted_topics`; `history.json` holds finished videos.
  Both are the CI cache. `work/` is never cached and is wiped after a successful run.
- Output: `work/final.mp4` (plus `N.jpg`, `N.mp3`, `N.vtt`, `N.mp4` per scene), copied to the phone's
  storage when `save_local` is true.

## Rules that matter

- Never change behaviour silently. Every change ships with tests: `python -m unittest discover -s tests`.
- CI: `privacy` = `unlisted`, `save_local` = `false`, `PYTHONUNBUFFERED=1`, ffmpeg installed by the job.
- Never commit secrets. `config.json` and `.env` are git-ignored; CI writes `config.json` from secrets.
- A provider that throttles must hand over to the next provider immediately, never sleep on a quota.
