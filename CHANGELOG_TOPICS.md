# patch: Islamic topics, religious accuracy guard, net card fix

Apply over the project root (the folder that holds `autovideo/`). It changes
only the files listed at the end; nothing is deleted and no data file is
touched.

## 1. Islamic topics for the main pipeline

`autovideo/script/topics.py` now defaults to fifteen Islamic areas, in this
order: قصص الأنبياء، قصص الصحابة، قصص القرآن وأخبار الأمم السابقة، معجزات النبي ﷺ،
السيرة النبوية، التاريخ الإسلامي والفتوحات، علماء وأئمة، أشراط الساعة والغيبيات،
العقيدة وأركان الإيمان، فقه العبادات مبسط، أخلاق النبي ﷺ وسلوكه، إعجاز القرآن واللغة
العربية، أذكار وأدعية وأثرها، قصص التابعين والصالحين، أحكام ومعاملات يومية.

To change them without editing code, put a `topics.json` at the project root:

```json
["قصص الأنبياء", "السيرة النبوية"]
```

If the file is missing, empty, not valid JSON, not a list, or has no usable
strings in it, the built-in list is used and nothing is raised.

## 2. Religious accuracy guard

One place: `autovideo/script/religious.py`. It holds the rules, the checker
and the fixer.

- The rules are appended to the script-writing prompt, so the model is told
  up front: no invented or unknown hadith, no fatwa and no ruling on a
  disputed matter, nothing about the unseen beyond clear Quranic or
  well-known authentic text, every hadith must name its source and every ayah
  its surah and number, and an unsure hadith is left out rather than hedged.
- After fact-checking, the same rules are enforced on the finished script:
  a quoted hadith with no named source, or fatwa phrasing, is flagged, the
  model is asked once to fix it, and if it is still there the offending
  sentence is removed. A quotation with a named source is left alone.
- Switch it off with `"religious_guard": false` in `config.json`. The prompt
  block disappears and the checker does nothing.

## 3. Network card on the panel

`/api/net` measured in a background thread, so the first response was null and
the card showed dashes until a later poll. The first call now measures before
answering, with the same 6 second timeout; the cached and background paths are
unchanged.

## Files in this patch

```
autovideo/script/topics.py        default list + topics.json override
autovideo/script/religious.py     new: the guard (rules, checker, fixer)
autovideo/script/writer.py        rules in the prompt, cfg passed through
autovideo/script/factcheck.py     guard runs after the fact-check chain
autovideo/pipeline/job.py         passes cfg to the writer
autovideo/panel/server.py         first net call measures synchronously
tests/test_topics.py              new: 6 tests
tests/test_religious.py           new: 18 tests
tests/test_panel_routes2.py       net card tests
tests/test_quran_auto.py          test-only: pins the weekday so it does not
                                  depend on the day the suite runs
```

Test count after the patch: 440 (was 416).
