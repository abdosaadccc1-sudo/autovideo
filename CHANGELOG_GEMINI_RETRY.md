# Patch: the script request survives a transient Gemini error

Arabic one-line summary for him:

> لو جوجل رجّع خطأ مؤقت (503 أو 502 أو 504 أو قطع اتصال) بقى الطلب بيعيد نفسه ٣ مرات بمهل قصيرة وبعدين يجرّب الموديل البديل بدل ما يفشل التشغيل كله، وأي خطأ دائم زي 400/401/403 لسه بيفشل على طول.

Files in this archive (extract at the project root, `~/autovideo`):

- `autovideo/script/writer.py` (modified)
- `tests/test_writer_gemini.py` (new)

Tests: 463 (448 before, 15 new). Full suite green on a clean extraction of
`autovideo_20261218_full.tgz` with this patch applied.

## What went wrong on his phone

`panel.log` showed `== STAGE: new_job`, then
`Gemini temporary error (model=gemini-3.5-flash-lite): GeminiTransientError('Gemini HTTP 503')`,
and the build ended. The panel then showed nothing running.

The old code did retry, three times with a flat five second wait, but then it
aborted unless `gemini_fallbacks` was filled in `config.json`. Three problems
on top of that: the wait was flat, the log line said nothing about which
attempt it was or how long it would wait, and every kind of failure went
through the same path, so a 404 for a retired model name was retried and then
reported as a "temporary" error.

## What changed

1. `RETRY_DELAYS = (3, 8, 20)`: four attempts per model, 31 seconds of waiting
   at most, then the next model in the chain. The chain is still
   `gemini_model` plus `gemini_fallbacks` from `config.json`; no default models
   were invented, so nobody's model choice changes.
2. One log line per retry, with the attempt number, the model, the reason and
   the wait, for example:
   `Gemini retry 1/3 (model=gemini-3.5-flash-lite, GeminiTransientError('Gemini HTTP 503')) in 3s`
   and one line when a model gives up:
   `Gemini model gemini-3.5-flash-lite failed all 4 attempts (...)`
3. A 404 on the model name now moves to the next model instead of aborting,
   with the line `Gemini model X not available (HTTP 404), trying the next model`.
   If every configured model is 404, it raises `PermanentError` naming them,
   because retrying will never help.
4. Unchanged on purpose: 400, 401, 403 and a missing or placeholder key fail at
   once with no retry and no wait; 429 is still `QuotaStop` at once; a 200 with
   a malformed body is still retried.
5. The final error now names every model that was tried:
   `فشل Gemini بعد كل المحاولات (model1, model2): <last error>`.

`generate()` is untouched: it still retries up to four times for a repeated
topic or a malformed script, and each of those calls gets its own retry budget.

## Tests (15 new, all in `tests/test_writer_gemini.py`)

- 503 then success returns the script, one retry, one wait of 3s.
- 503 on every attempt raises `GeminiTransientError`, the message contains the
  model name, and exactly four requests were made.
- the waits are 3, 8, 20 in that order.
- a connection reset is retried; a malformed 200 body is retried.
- one log line per retry, naming the model and the attempt.
- 400, 401 and 403 fail at once with one request and no wait; a missing key and
  the placeholder key fail with no request at all; 429 is `QuotaStop` at once.
- a 503-exhausted first model falls through to `gemini_fallbacks[0]` and
  succeeds; a 404 first model moves to the second; every model 404 is
  `PermanentError`; a 403 on the first model does not fall through.

Checked against the old file: with the previous `writer.py` and these tests,
9 of the 15 fail. So they pin the new behaviour rather than describing it.

## What this does not fix

If his `config.json` lists only `gemini-3.5-flash-lite` and Google keeps
answering 503 for a minute, the run still fails, now with a line that names the
model and the reason. The durable fix for that case is a second model in
`gemini_fallbacks`; that is his call, and nothing here chooses one for him.

A failed build still does not send a phone notification. That gap is unchanged.

## How to apply

```
cd ~/autovideo && tar xzf autovideo_patch_gemini_retry_20261218.tgz
```

No panel restart needed: the panel launches the build as a subprocess, and
that process reads the new file every time. A build that is already running
keeps the old code until it finishes.
