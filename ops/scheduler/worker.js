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
// الجدول الجديد (١٠ مواعيد) متجمّع في تعبيرين cron بس، لأن الخطة المجانية
// بتسمح بـ٥ triggers للحساب كله. الاختيار بيتم من event.scheduledTime، مش من
// نص التعبير، عشان كذا تعبير يغطوا ١٠ مواعيد.
// المواعيد اللي مالهاش مسار في الريبو مسجّلة بـworkflow: null وبتتسجل سطر
// واضح من غير dispatch.
const SCHEDULE = [
  // 30 3,4,5,6 * * *
  { utc: "03:30", cairo: "05:30", label: "أذكار الصبح", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true" } },
  { utc: "04:30", cairo: "06:30", label: "قرآن", workflow: "pipelines.yml", inputs: { pipeline: "quran", publish: "true" } },
  { utc: "05:30", cairo: "07:30", label: "حديث", workflow: null },
  { utc: "06:30", cairo: "08:30", label: "فيديو", workflow: "main.yml", inputs: { publish: "true", stage: "full" } },

  // 0 8,13,15,18,19,20 * * *
  { utc: "08:00", cairo: "10:00", label: "أسماء الله", workflow: null },
  { utc: "13:00", cairo: "15:00", label: "كاروسيل", workflow: null },
  { utc: "15:00", cairo: "17:00", label: "أذكار المساء", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true" } },
  { utc: "18:00", cairo: "20:00", label: "قصة", workflow: null },
  { utc: "19:00", cairo: "21:00", label: "كليب", workflow: null },
  { utc: "20:00", cairo: "22:00", label: "دعاء قبل النوم", workflow: null },
];

// event.scheduledTime -> "HH:MM" بتوقيت UTC
function slotKey(scheduledTime) {
  const d = new Date(scheduledTime);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${hh}:${mm}`;
}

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


async function gh(path, env, init) {
  const res = await fetch(`https://api.github.com${path}`, {
    method: (init && init.method) || "GET",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "autovideo-scheduler",
      "Content-Type": "application/json",
    },
    body: init && init.body ? JSON.stringify(init.body) : undefined,
  });
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    data = null;
  }
  return { status: res.status, data };
}

// فحص ما بعد المعاد: run ناجح عنده artifact، وإلا إعادة إطلاق، وإلا تنبيه.
async function verifyAndRetry(entry, env) {
  const since = new Date(Date.now() - 60 * 60 * 1000).toISOString();
  const list = await gh(
    `/repos/${OWNER}/${REPO}/actions/workflows/${entry.verify.workflow}/runs?per_page=20`,
    env,
  );
  const runs = ((list.data || {}).workflow_runs || []).filter(
    (r) => r.created_at >= since,
  );
  for (const run of runs) {
    if (run.status !== "completed" || run.conclusion !== "success") continue;
    const arts = await gh(
      `/repos/${OWNER}/${REPO}/actions/runs/${run.id}/artifacts`,
      env,
    );
    if (((arts.data || {}).total_count || 0) > 0) {
      console.log(`VERIFY ${entry.verify.label}: run ${run.id} ok with artifacts`);
      return;
    }
  }
  const target = SCHEDULE.find(
    (e) => e.cairo === entry.verify.label && e.workflow === entry.verify.workflow,
  );
  if (entry.verify.attempt < 2 && target) {
    const status = await dispatch(target, env);
    console.log(`VERIFY ${entry.verify.label}: no good run, re-dispatched (${status})`);
    return;
  }
  const body = [
    `المعاد ${entry.verify.label} فات: مفيش تشغيل ناجح عنده artifact في آخر ساعة.`,
    "",
    `آخر تشغيلات ${entry.verify.workflow}:`,
    ...runs.slice(0, 5).map((r) => `- #${r.run_number} ${r.status} ${r.conclusion || ""}`),
  ].join("\n");
  const issue = await gh(`/repos/${OWNER}/${REPO}/issues`, env, {
    method: "POST",
    body: { title: `المعاد ${entry.verify.label} فات بدون فيديو`, body },
  });
  console.log(`VERIFY ${entry.verify.label}: opened issue ${issue.status}`);
}

export default {
  async scheduled(event, env, ctx) {
    const key = slotKey(event.scheduledTime);
    const entry = SCHEDULE.find((e) => e.utc === key);
    if (!entry) {
      console.log(`no entry for ${key} UTC (cron ${event.cron})`);
      return;
    }
    if (!entry.workflow) {
      console.log(`SKIP ${entry.cairo} (${entry.utc} UTC) ${entry.label}: مفيش مسار في الريبو`);
      return;
    }
    ctx.waitUntil(entry.verify ? verifyAndRetry(entry, env) : dispatch(entry, env));
  },

  async fetch(request) {
    // نقطة فحص بسيطة: بتقول الجدول اللي متسجل، وما بتنشرش حاجة.
    return new Response(
      JSON.stringify({ ok: true, slots: SCHEDULE.map((e) => ({ cairo: e.cairo, utc: e.utc, label: e.label, workflow: e.workflow })) }, null, 2),
      { headers: { "content-type": "application/json" } },
    );
  },
};
