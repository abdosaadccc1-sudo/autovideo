# autovideo (clean rebuild)

A rebuild of the existing `~/autovideo` project as a package. It sits **inside**
the existing project folder, so the fonts, the background folders, the data
files and `config.json` stay exactly where they are today. Nothing has to be
copied off the phone.

## Layout

```
autovideo/
  config.py          paths, config.json, key aliases (fb_page_token/page_token)
  state.py           state.json load/save (atomic) + reconcile with the files on disk
  history.py         history.json: published videos, topic variety
  logs.py            Arabic log translation + secret redaction
  notify.py          termux notification
  upload_log.py      upload_errors.jsonl
  errors.py          transient / permanent / quota errors
  uncertain.py       the "we do not know if it uploaded" rules
  media_licenses.py  per-video rights ledger (pending -> records)

  publish/           base, desc, youtube, facebook, tiktok, tiktok_cli,
                     instagram, orchestrator
  media/             video, audio, images, text, thumbnails, thumb_pro,
                     cf_image, stock_pick, commons_pick, providers, brand
  script/            topics, writer (Gemini), factcheck
  pipeline/          scenes, job, build, deliver, maintenance, local
  adhkar/            library, reel, reel_video, bg, publish, auto, manual
  quotes/            lib, gen, auto
  quran/             text, policy, schedule, mp3quran, pick, bg, video,
                     manual, manual_cut
  panel/             server, jobs, schedule, runners, stages, smart, stats,
                     events
  keys_check.py      platform token/key checks (network only, no publishing)
tests/               440 tests, no network, no config.json needed
```

## Run

```
python3 -m unittest discover -s tests     # the whole suite
python3 -m autovideo.panel.server         # the panel on 127.0.0.1:8767
python3 -m autovideo.pipeline.build       # one long video, from custom_settings.json
python3 -m autovideo.adhkar.auto          # the adhkar schedule (cron, every 5 min)
python3 -m autovideo.quran.auto           # the quran schedule
python3 -m autovideo.quran.video 2 1 5 mp3q:1 --fb --yt
```

Each test file also runs alone: `python3 tests/test_upload_safety.py`.

## What stays in the project root

`config.json`, `state.json`, `history.json`, `schedule.json`,
`custom_settings.json`, `upload_errors.jsonl`, `work/`, `fonts/`,
`font.ttf`, `music.mp3`, `intro.mp4`, `outro.mp4`, `social_links.json`,
`tiktok.json`, `tiktok_token.json`, `quotes.json`, `quote_social.json`,
`quran_reciters.json`, `quran_schedule.json`, `quran_policy.json`,
`adhkar_raw_1.json`, `adhkar_schedule.json`, `adhkar_bgs/`, `quote_bgs/`,
`ui.html`, `adhkar_ui.html`, `quote_popup.html`.

## Topics

The long videos take their subjects from fifteen Islamic areas, listed in
`autovideo/script/topics.py`. To change them without touching code, put a
`topics.json` at the project root with a JSON list of strings:

```json
["قصص الأنبياء", "السيرة النبوية"]
```

A missing, empty, invalid or non-list file falls back to the built-in list and
raises nothing.

## The religious accuracy guard

All of it lives in `autovideo/script/religious.py`: the rules, the checker and
the fixer. The rules go into the script-writing prompt, and after fact-checking
the finished script is checked again for a quoted hadith with no named source
or for fatwa phrasing. The model gets one chance to correct it; if the sentence
is still there it is removed rather than kept with a hedge.

Switch it off in `config.json`:

```json
{"religious_guard": false}
```

## The panel

`autovideo/panel/server.py` serves his `ui.html` and `adhkar_ui.html`
**unchanged**, from three constants at the top of the file (`UI_HTML`,
ADHKAR_UI_HTML, QUOTE_POPUP_HTML). Every route keeps the old panel's name, so
the buttons on his page work as they are. There are no unported routes: the
module asserts that at import (`NOT_PORTED_GET` / `NOT_PORTED_POST` are empty).

## Deliberate behaviour that was kept as it is

- One adhkar slot still publishes three videos, and the per-slot `fb` and
  `save` flags are still ignored. Both places carry a `TODO` that says so.
- `FB_STORY_VERSION` stays at `v20.0`, matching today. If Meta has retired that
  version, Facebook stories fail the same way they fail today.
- The quote-photo path is unchanged, including its temporary image host.
- `stock_pick`, `commons_pick` and `cf_image` are verbatim ports.

## Known gaps

- The media rights ledger records `review_required` for recitation and Pixabay
  assets: recording the source is not proof of a licence to republish.
- The `stats` page and the smart scheduler need real platform tokens to show
  anything; they degrade to a clear message when a token is missing.
