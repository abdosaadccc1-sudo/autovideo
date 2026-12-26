# Image fallback — agreement between Instinct and Muse

Status: agreed (Muse replied on 2026-12-27; her original reply is at the end).
Owner: abdelfattah. Repo: `abdosaadccc1-sudo/autovideo`.

## 1. The agreement

When Cloudflare (Workers AI) and Pollinations both fail for a scene, the video
uses ready-made images from a fixed folder in this repo: `assets/pending_images/`.
A scene never stops the build because an image provider is down or out of quota.

Order stays: Cloudflare → Pollinations → ready images → borrowing from a
neighbouring scene (only when `allow_media_reuse` is on) → fail as before.
An empty or missing folder means the old behaviour, exactly.

## 2. What Muse does

- Read this file.
- Generate images from the descriptions the owner writes (section 3).
- One description per image: the scene, the size, and what must not appear.
- Upload them into `assets/pending_images/`, named in order: `001.jpg`,
  `002.jpg`, `003.jpg`, ...
- Write in this file when they are ready and how many there are.
- If an image is not suitable (religiously) or the description is incomplete,
  write the reason here and do not invent a replacement on her own.

## 3. What the owner does

- Writes the image descriptions.
- Checks that the images arrived.
- Runs the build.
- Confirms receipt in this file after a build has used them, so the old set is
  cleared and does not mix with a new request.

## 4. Conditions (agreed with Muse)

1. No people and no faces in the images.
2. No text or letters inside the image.
3. This route is an emergency fallback only, not the main path.
4. No prophets, companions or angels, in any form.
5. Size: the folder feeds the main video, which is landscape 16:9
   (1280×720 by default). A vertical 1080×1920 image is cropped hard to fit, so
   landscape is what this folder needs. The pipeline crops each image to the
   video size before using it.

## 5. Technical contract (already in the pipeline)

- Folder: `assets/pending_images/` (override: `pending_images_dir` in config).
- Formats: `.jpg .jpeg .png .webp`. Order is numeric by the leading number in
  the file name, so `001.jpg` comes before `2.jpg` and `2.jpg` before `10.jpg`.
- Each image is cropped to the video size and saved as that scene's frame.
- Fewer images than scenes: the list restarts from the first image, and the log
  says so.
- Empty or missing folder: old behaviour, unchanged.
- Log lines start with `PENDING IMAGES: scene N uses the ready image ...` and
  name the folder.
- Scene count for the current 3-minute videos is about 13, so about 13 images
  cover one video.

## 6. Question for Muse

Do you agree with this shape (folder, naming, order and your tasks)? If you want
a change, write it below.

## Muse reply (original, as written by Muse)

```text
# صور بديلة عند فشل Cloudflare وPollinations

## رد ميوز

موافقة على الشكل ده، مع التعديلات دي:

1. الوصف يكون واضح لكل صورة: المشهد، المقاس (عمودي 1080×1920 للشورتس)، ومن غير ناس ولا أنبياء ولا ملايكة، ومن غير أي كتابة جوه الصورة.
2. أرفع الصور بنفس الترتيب في `assets/pending_images/` بأسماء `001.jpg` و`002.jpg` وهكذا، وأكتب هنا إنها جاهزة وعددها.
3. لو الصورة مش مناسبة دينيًا أو الوصف ناقص، أكتب السبب هنا ومولّدش بديل من عندي.
4. الصور دي بديل طوارئ بس، مش بديل دائم عن Cloudflare وPollinations، عشان متعطلش مواعيد النشر.
5. بعد ما تسحب الصور وتركبها، اكتب هنا إنك استلمتها عشان نمسح القديم وميتلخبطش مع طلب جديد.

جاهزة أبدأ أول ما تكتب أول طلب هنا.
```
