# AI media providers, quality analysis, and analytics roadmap

> Status: design and evaluation plan. This document does not enable providers or change publishing behaviour.

## What is already in the codebase

The current media route is not starting from zero:

- `autovideo/media/providers.py` composes providers for the scene builder.
- `autovideo/media/cf_image.py` integrates Cloudflare Workers AI (currently FLUX.1 schnell by default), estimates Neuron usage, and retires exhausted/unauthorized tokens for the current run.
- `autovideo/media/images.py` contains the scene image selection path and a constrained Pollinations fallback mode. Its default fallback is `none`; Pollinations/cropping are not automatically safe for production because visible provider marks, limits, and model terms must be checked.
- Stock video, Wikimedia Commons, Pixabay/Unsplash selection and `media_licenses.py` already exist.
- `yt_analytics.py` is a basic YouTube statistics collector, not yet a full channel-performance/retention analytics system.

The objective is to expand this architecture—not create a parallel generator that bypasses its quality, licensing, or publish gates.

## Image generation provider candidates

| Provider / project | Role | Cost / availability reality | Decision |
|---|---|---|---|
| Cloudflare Workers AI — FLUX.1 schnell | Hosted primary candidate | Official Workers AI docs describe 10,000 Neurons/day on Free; model costs vary. Calls stop at quota on Free. | Keep current integration; improve health/cost telemetry and test image dimensions. |
| Pollinations | Secondary hosted candidate | Current docs require a key; free models have account-wide limits and eligibility/balance rules. Some models are paid-only. | Keep optional and disabled by default until watermark, attribution, model terms, privacy and current rate limits pass checks. |
| AI Horde | Community-powered image generation | Free/community service, but jobs depend on volunteer worker availability and queue time. | Add as an optional slow fallback after API contract and output/license checks. |
| ComfyUI | Self-hosted/remote workflow engine | Open-source backend; needs a separate GPU host or cloud endpoint for useful throughput. Not suitable to install on the Android phone. | Add a remote HTTP adapter only; use reusable workflows for consistent character/style/reference pipelines. |
| Hugging Face Inference Providers | Aggregated model API | Official pricing docs currently state Free users have no included monthly inference credits; usage requires purchased credits or an eligible paid plan. | Optional BYOK/paid adapter, not a free-tier promise. |
| Stability / Replicate / Runware / NVIDIA APIs | Additional commercial/trial options | Free credits or trial policies can change and are not dependable recurring free capacity. NVIDIA trial access may be limited to evaluation. | Keep opt-in; never activate without an explicit spending cap and account credentials. |

### Provider adapter contract

Each adapter should expose the same narrow contract and capability metadata:

- `generate(prompt, output_path, width, height, reference_image=None, options=None)`
- provider/model/version, seed if available, prompt hash, request/job ID, duration, estimated/actual cost, and license/terms reference.
- capabilities: text-to-image, image-to-image/reference support, aspect ratios, max dimensions, async job support, rate limits, and watermark/attribution behaviour.
- typed outcomes: success, permanent rejection, retryable failure, quota/rate-limit, and uncertain remote outcome.

The scene builder chooses providers from config. It must not know provider-specific HTTP payloads. A fallback is allowed only when the prior remote operation is known not to have completed or when the provider offers safe idempotency/reconciliation. An ambiguous paid request is recorded and not blindly repeated.

### Recommended order

1. Harden Cloudflare adapter: per-model schema/capability tests, quota telemetry, request deadlines, valid image decode, and no silent reference-image claims when a model does not support them.
2. Implement AI Horde adapter as a slow community fallback, behind an explicit config flag.
3. Implement ComfyUI remote adapter for high-quality repeatable workflows and reference consistency; no local GPU stack on Termux.
4. Revisit Pollinations only after a real generated sample is checked for visible branding and the exact model terms are recorded.
5. Consider Hugging Face and paid providers only with BYOK and a hard budget.

## Media and image quality analysis

### Lightweight mandatory gate (no large new runtime dependencies)

Use existing FFmpeg/ffprobe and Pillow to check:

- container opens and the full stream can be decoded;
- video codec, dimensions, aspect ratio, FPS, duration and file size;
- audio stream presence, duration alignment, silence, clipping and loudness bounds;
- black/frozen frames and stale/reused output files;
- image decode, dimensions, color mode/alpha, near-blank images, repeated files and perceptual duplicates;
- unexpected text/watermarks where an available OCR tool can be run safely.

Every failure should include filename, measured value, expected range and a clear reason. QA runs before upload and never silently repairs a source asset in place.

### Optional advanced analysis (not for Termux)

- CLIP image/text similarity for scene relevance and style consistency.
- OCR (Tesseract or a hosted OCR service) for unwanted text and watermark detection.
- Face/person detection only where it supports the existing content policy; never use it to infer identity.
- Audio speech/noise analysis as an optional cloud job. Do not add a large ASR model to the phone until Arabic accuracy and cost are proven.

Heavy ML dependencies such as PyTorch must stay off the Android/Termux runtime. Run optional semantic analysis on a cloud/GPU runner or leave it disabled.

## Script and religious-content analysis

- Preserve the existing religious guard and source/citation gate.
- Distinguish Quran text, hadith quotations, paraphrase, and general narration.
- Require a named, verifiable source for quoted religious material; if verification is unavailable, hold for human review.
- Validate Arabic shaping/rendering and ensure generated overlays do not clip.
- Model-generated fact checks are not proof and cannot self-approve a blocked script.

## Channel analytics and operations

### YouTube

Extend the existing `yt_analytics.py` using authorized YouTube Analytics API data where available:

- impressions, click-through rate, views, watch time, average view duration, audience retention, traffic sources and subscriber changes;
- compare by content category, duration, publishing slot and thumbnail variant;
- report unavailable metrics distinctly from numeric zero.

### Facebook / Instagram / TikTok

Use only official APIs and scopes already approved for the connected account. No scraping, unofficial endpoints, or scope bypass. TikTok remains Inbox Draft only until the app receives public-post approval.

### Operations dashboard

Track provider health and generation outcomes: success rate, median/p95 latency, quota remaining, rate-limit counts, estimated cost, fallback rate, duplicate/invalid image count, QA failures, and license status. Never put tokens or full signed URLs in logs.

## Non-negotiable safety and rollout rules

- All new providers start disabled; experiments use `publish=false`.
- Every asset goes through the existing media-license ledger and the same QA gate.
- No provider can publish directly or bypass platform-specific rules.
- Never store API keys, account tokens or secrets in Git.
- No hidden rotation between different user accounts or credentials.
- Keep the Android app light; no model downloads or heavyweight ML frameworks on Termux.
- TikTok remains Inbox Draft until approval; carousel publishing remains limited to the trusted exact-sample allowlist.
- Deliver as small, tested Draft PRs. Instinct remains the merge/release owner.

## Official references checked 2026-12-27

- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Hugging Face Inference Providers text-to-image: https://huggingface.co/docs/inference-providers/en/guides/text-to-image
- Hugging Face Inference Providers pricing: https://huggingface.co/docs/inference-providers/en/pricing
- Pollinations API docs and limits: https://gen.pollinations.ai/docs/tag/image
- Pollinations help / current free-model limits: https://enter.pollinations.ai/help
- ComfyUI source and API backend: https://github.com/Comfy-Org/ComfyUI
- AI Horde source and service model: https://github.com/Haidra-Org/AI-Horde
- Hugging Face Diffusers: https://github.com/huggingface/diffusers
- OpenAI CLIP: https://github.com/openai/CLIP

Provider quotas, pricing, model availability and licences can change. Re-check the official source and model-specific licence immediately before enabling any adapter.
