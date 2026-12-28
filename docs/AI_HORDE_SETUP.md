# Optional AI Horde image generation

AI Horde is integrated as an optional image provider in `autovideo/media/providers.py`.
It is **off by default**. No production config is changed by this PR.

## Preserve Cloudflare quota

Add these keys to the local `config.json` only when you intentionally want to use AI Horde:

```json
{
  "ai_horde_enabled": true,
  "image_provider_order": "horde_first"
}
```

With this setting:
1. AutoVideo asks AI Horde first.
2. If Horde returns a validated image, it is saved and resized locally to the video frame. Cloudflare is not called for that image.
3. If Horde is unavailable, times out, rejects the request, or returns invalid image data, AutoVideo falls back to Cloudflare.

This is the setting that can materially reduce Cloudflare image-generation usage. It may increase build time because AI Horde is a volunteer-worker queue with variable latency.

## Keep Cloudflare as primary

To preserve the existing behavior while gaining a backup provider, use:

```json
{
  "ai_horde_enabled": true,
  "image_provider_order": "cloudflare_first"
}
```

Cloudflare is tried first; Horde is used only if Cloudflare fails.

If `ai_horde_enabled` is absent or not exactly `true`, the Horde adapter makes no network requests. Unknown `image_provider_order` values safely default to `cloudflare_first`.

## API key and privacy

A registered API key must be supplied as `ai_horde_api_key` in the private local config or through the `AI_HORDE_API_KEY` environment variable. Do not commit either value. The adapter deliberately refuses the anonymous key: AI Horde terms state that anonymous text-to-image generations and their metadata (including prompts) are shared with LAION. For registered users, the adapter explicitly sends `shared: false`; review the current privacy policy before use.

Prompts and generated requests are sent to the community AI Horde service and may be processed by volunteer workers. Do not send confidential, personal, or unpublished sensitive material. Community worker availability, speed, model choice, and output rights may vary; review the applicable service/model terms before commercial reuse. The current service terms describe model outputs under CreativeML Open RAIL-M and place responsibility for compliant use on the requester.

## Resource limits and safety

- Generation is capped at a moderate resolution (long edge at most 768 px; dimensions aligned to 64 px) to limit queue demand and transfer size.
- The returned image is validated and resized locally using Pillow; no Cloudflare neurons are used for this local resize.
- HTTP requests have bounded timeouts and the queue wait is capped at 120 seconds.
- A generation submission is sent once only. If the result is ambiguous or times out, AutoVideo does not submit a duplicate automatically.
- Only base64 image data is accepted; worker-provided URLs are never fetched.
- This adapter does not publish, schedule, change platform permissions, or alter TikTok draft behavior.

The feature remains opt-in and must pass CI/review before merge.
