import os
import shutil

from gradio_client import Client, handle_file

HF_SPACE = "alexnasa/ltx-2-TURBO"

_CAMERA_LORAS = (
    "No LoRA", "Static", "Detailer", "Zoom In", "Zoom Out",
    "Slide Left", "Slide Right", "Slide Down", "Slide Up",
)


def generate_video_from_image(
    image_path,
    prompt,
    output_path,
    hf_token=None,
    duration=5,           # متبقى للتوافق مع الاستدعاءات القديمة، مش مستخدم
    camera_lora="No LoRA",
    height=512,
    width=768,
    end_frame_path=None,
):
    """
    يولّد فيديو من صورة عبر HF Space (LTX-2).
    - duration: متجاهل (الـ Space مش بيقبلها، المدة بتتحدد من الموديل)
    - camera_lora: يحدد نوع الحركة ("Zoom In", "Slide Left", ...)
    - end_frame_path: لو None، يستخدم نفس الصورة كـ end_frame
    """
    if not os.path.exists(image_path):
        print("❌ ملف الصورة غير موجود: %s" % image_path)
        return False

    if camera_lora not in _CAMERA_LORAS:
        camera_lora = "No LoRA"

    end_path = end_frame_path if end_frame_path and os.path.exists(end_frame_path) else image_path

    try:
        client = Client(HF_SPACE, token=hf_token, verbose=False)
        print("⏳ جاري إرسال الصورة إلى %s (camera_lora=%s)..." % (HF_SPACE, camera_lora))

        result = client.predict(
            first_frame=handle_file(image_path),
            end_frame=handle_file(end_path),
            prompt=prompt or "Make this image come alive with cinematic motion, smooth animation",
            input_video=None,
            generation_mode="Image-to-Video",
            enhance_prompt=False,
            seed=10,
            randomize_seed=True,
            height=int(height),
            width=int(width),
            camera_lora=camera_lora,
            audio_path=None,
            api_name="/generate_video",
        )

        # النتيجة ممكن list / dict / str
        video_path = None
        if isinstance(result, (list, tuple)):
            video_path = result[0]
        elif isinstance(result, dict):
            video_path = result.get("path") or result.get("video")
        elif isinstance(result, str):
            video_path = result

        if video_path and os.path.exists(video_path):
            shutil.move(video_path, output_path)
            print("✅ تم توليد الفيديو بنجاح: %s" % output_path)
            return True

        print("⚠️ لم يتم العثور على مسار الفيديو في النتيجة: %r" % (result,))
        return False

    except Exception as e:
        print("❌ فشل توليد الفيديو عبر Hugging Face: %s" % e)
        return False


if __name__ == "__main__":
    test_img = "test.jpg"
    if os.path.exists(test_img):
        ok = generate_video_from_image(
            test_img,
            "gentle cinematic motion",
            "hf_test.mp4",
            camera_lora="Zoom In",
        )
        print("نتيجة:", "✅ نجح" if ok else "❌ فشل")
    else:
        print("حط صورة test.jpg عشان تجرب.")
