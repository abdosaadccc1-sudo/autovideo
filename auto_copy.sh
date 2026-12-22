#!/data/data/com.termux/files/usr/bin/bash
# تشغيل الأمر اللي هيتبعت
eval "$@"
# الانتظار 3 ثواني بعد ما الأمر يخلص أو يوقف
sleep 3
# نسخ آخر مخرجات الشاشة (آخر 100 سطر) للحافظة
history | tail -n 100 | termux-clipboard-set
echo "✅ تم نسخ النتيجة تلقائياً بعد 3 ثواني (جاهزة للصق)."
