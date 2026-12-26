# Ready images (emergency fallback)

This folder is read only when both image providers fail for a scene
(Cloudflare, then Pollinations). See `docs/coordination/images-fallback.md`.

- Drop images here named in order: `001.jpg`, `002.jpg`, `003.jpg`, ...
- `.jpg`, `.jpeg`, `.png`, `.webp` are accepted.
- Order is numeric by the leading number in the file name.
- If there are fewer images than scenes, the list restarts from the first image.
- No people, no faces, no text or letters inside the image.
- An empty folder means the pipeline behaves exactly as before.

Files that are not images (like this one) are ignored.
