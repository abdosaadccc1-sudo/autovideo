# autovideo cleanup, batch 3, 14 December 2026

Third package. Apply it on top of batches 1 and 2. Three files changed, one test
file added.

## How to apply

```
cd ~/autovideo
mkdir -p ~/autovideo_before_batch3
tar -czf ~/autovideo_before_batch3/code.tgz adhkar_auto.py doctor.py keys_check.py tests
tar -xzf ~/storage/downloads/autovideo_batch3_20261214.tgz
```

## 1. adhkar titles now use the real category

`adhkar_auto.py` wrote the title with a fixed string, so every dhikr came out
titled "أذكار النوم" no matter which category it belonged to.

Before, every adhkar short was titled:

```
أذكار النوم - الذكر 12
```

After:

```
<category> - الذكر 12
```

`<category>` is the exact text of the `category` field for that slot in
`adhkar_raw_1.json`. That is the same name `adhkar_manual.py` already publishes
with, and the same name the panel shows for the category. The " - الذكر " part
and the number are unchanged.

To see the exact strings before you apply this, run:

```
cd ~/autovideo
python -c "import json;print([c['category'] for c in json.load(open('adhkar_raw_1.json'))])"
```

If the file cannot be read at all, the title falls back to `أذكار - الذكر 12` and
a line is written to `adhkar.log`. That cannot really happen in a normal run,
because the video for that slot is generated from the same file first.

The first line of the description is built from the title, so it changes the
same way. The rest of the description (the 🎧 line and the hashtags) is
untouched.

## 2. Facebook Story now finds the page keys

`upload_facebook_story()` in `adhkar_auto.py` read `page_id` and `page_token`,
but `config.json` holds `fb_page_id` and `fb_page_token`, so the function
returned immediately and posted nothing.

It now reads `fb_page_id` and `fb_page_token`, and still accepts the old names if
they are the only ones present. When a key is missing it writes a clear line to
`adhkar.log` instead of returning silently:

```
⏭ فيسبوك ستوري: مفيش fb_page_id / fb_page_token في config.json
```

Nothing else in the function changed, so when the keys are there the same
request is sent as before.

**What changes for you:** if `upload_facebook` is on in `config.json`, a Facebook
Story will now be posted after each adhkar video. That is what the code was
always meant to do, but it has never run. Watch the first one: it posts the same
video file as a story, and it needs the page to allow story publishing. If the
page refuses, you will see `FB Story start failed:` in the log and the video post
itself is not affected.

## 3. The same key-name mixup, fixed where it only affects reporting

Two more files read `page_token` while your config uses `fb_page_token`. Both are
read-only checks, so the fix cannot change what gets posted:

- `keys_check.py`: the Meta / Instagram token check now reads
  `fb_page_token` first and `page_token` second. Before, the panel's key page
  could report "رمز الصفحة غير موجود" when the token was there under its real
  name.
- `doctor.py`: the required-keys check and the token check accept either name.
  Before, `python doctor.py` listed `page_token` as a missing key.

## What I did not touch

Three more places read `page_token` under the old name, all in the Instagram
upload path:

- `instagram_drive_uploader.py` line 165 (`upload_instagram`), line 318
  (`publish_instagram_story`), line 372 (`upload_instagram_reel`)
- `av/uploaders/instagram.py` line 14 (`upload_instagram_photo`)

Fixing them is the same one-line change, but unlike the two above, these send
posts. If your config only has `fb_page_token`, Instagram has been failing with
"Instagram account settings are incomplete" every time, and fixing it would make
Instagram start publishing. That is a separate decision from this batch, so I
left them and I am listing them here. Note that `stats_lib.py` and `quote_lib.py`
already read both names, which is how the mismatch was worked around elsewhere.

The manual tools in `tools/` (`ig_diag.py`, `ig_diag2.py`,
`manual/fb_live_check.py`, `get_long_token.py`, `get_real_long_token.py`) also
read the old names. They are diagnostics you run by hand, and they write nothing
to a platform, so I left them.

## What to test after copying

1. `python -m unittest discover -s tests`. Expect `Ran 32 tests` and `OK`.
2. `python doctor.py` and check that `config.json` no longer reports a missing
   `page_token`.
3. Open the panel's keys page and check the Instagram / Meta row shows the real
   state instead of a missing token.
4. `python adhkar_auto.py --test 1` and read the title in the log and on the
   published short. It should start with the category name, not "أذكار النوم".
5. Watch the first Facebook Story post after an adhkar run.

## Files in this package

```
adhkar_auto.py            changed  (category title, story key names, loud skip)
doctor.py                 changed  (required key + token check accept both names)
keys_check.py             changed  (token check accepts both names)
tests/test_adhkar.py      new      (category title, story keys, doctor alias)
CHANGELOG_BATCH3.md       new      (this file)
```
