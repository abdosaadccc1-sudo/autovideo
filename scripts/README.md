# scripts/ — ready fallbacks

## `pending_script.json` — ready script

Used only when every text model fails (Gemini and OpenRouter both out of
quota → `QuotaStop`). The model is still asked first; this file is never a
shortcut. If the file is missing or not valid, the run stops with the same
error as before.

Copy `pending_script.example.json` to `pending_script.json` and fill it in.
Path override: `pending_script` in config.

### Required fields (same shape the model returns)

| Field | Type | Notes |
| --- | --- | --- |
| `topic` | string | Topic name in Arabic. `English name` in brackets is read as `topic_en` |
| `title` | string | Video title |
| `scenes` | list, not empty | One entry per scene, in order |
| `scenes[].narration` | string | The spoken narration |
| `scenes[].image_prompt` | string | English image description, one concrete subject, no people |

### Optional fields (same as the model)

`thumb_text`, `description`, `tags` (list), `hashtags` (list), `sources`,
`scenes[].chapter`, `scenes[].search_query`, `scenes[].tts`.

### What happens with a ready script

- No model call at all after the failure: no length expansion, no fact check,
  no proofread, no tashkeel.
- The job is marked `fact_check_skipped: true`.
- The target length is set to what the script actually fills, so a short script
  builds a short video instead of stopping at the length gate.
- The log says `PENDING SCRIPT: using the ready script from <path> (...)` and
  `PENDING SCRIPT: all models are out of quota - continuing with the ready
  script, no model calls from here`.
