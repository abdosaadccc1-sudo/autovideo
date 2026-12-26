// مجدول المواعيد: Cloudflare Worker بيعمل dispatch للوركفلو في المعاد بالظبط.
//
// الوظيفة الوحيدة: في كل دقيقة مجدولة بيبعت workflow_dispatch للوركفلو الصح.
// مافيش أي منطق نشر هنا - لو وقع، بنخسر التريجر بس، والوركفلو لسه بيتشغل بالإيد.
// جدولة جيت هاب نفسها بتفضل شغالة كخطة تانية؛ والوركفلو بيمنع نفسه من النشر
// مرتين لنفس الموعد (شوف README).

const OWNER = "abdosaadccc1-sudo";
const REPO = "autovideo";
const REF = "main";

// بتوقيت UTC. القاهرة = UTC+2.
const SCHEDULE = [
  // أذكار ٠٥:٣٠ متوقّف مؤقتًا: الشكل القديم (خلفية باهتة ونص بلا تباين) طالع
  // رخيص، وصاحب المشروع طلب وقفه لحد ما الشكل الجديد يتوافق عليه. السطر
  // متساب معلّق مش متمسوح، عشان الرجوع يبقى سطر واحد.
  // { cron: "30 3 * * *", cairo: "05:30", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true" } },
  { cron: "30 4 * * *", cairo: "06:30", workflow: "pipelines.yml", inputs: { pipeline: "quran", publish: "true" } },
  { cron: "30 5 * * *", cairo: "07:30", workflow: "pipelines.yml", inputs: { pipeline: "quotes", publish: "true" } },
  // فيديو ٠٨:١٧ متوقّف مؤقتًا: الصوت محتاج تصليح قبل النشر، والتشغيل ١١٤
  // نزّل فيديو كان صاحبه مسحه. مفيش نشر تلقائي لحد ما الصوت يتعتمد.
  // { cron: "17 6 * * *", cairo: "08:17", workflow: "main.yml", inputs: { publish: "true", stage: "full" } },
];

async function dispatch(entry, env) {
  const url = `https://api.github.com/repos/${OWNER}/${REPO}/actions/workflows/${entry.workflow}/dispatches`;
  const res = await fetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "autovideo-scheduler",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: REF, inputs: entry.inputs || {} }),
  });
  const text = await res.text();
  console.log(`DISPATCH ${entry.cairo} ${entry.workflow} -> ${res.status} ${text.slice(0, 200)}`);
  return res.status;
}

export default {
  async scheduled(event, env, ctx) {
    const entry = SCHEDULE.find((e) => e.cron === event.cron);
    if (!entry) {
      console.log(`no entry for cron ${event.cron}`);
      return;
    }
    ctx.waitUntil(dispatch(entry, env));
  },

  async fetch(request) {
    // نقطة فحص بسيطة: بتقول الجدول اللي متسجل، وما بتنشرش حاجة.
    return new Response(
      JSON.stringify({ ok: true, slots: SCHEDULE.map((e) => ({ cairo: e.cairo, cron: e.cron, workflow: e.workflow })) }, null, 2),
      { headers: { "content-type": "application/json" } },
    );
  },
};
