// مجدول المواعيد: Cloudflare Worker بيعمل dispatch للوركفلو في المعاد بالظبط.
//
// الوظيفة الوحيدة: في كل دقيقة مجدولة بيبعت workflow_dispatch للوركفلو الصح.
// مافيش أي منطق نشر هنا - لو وقع، بنخسر التريجر بس، والوركفلو لسه بيتشغل بالإيد.
// جدولة جيت هاب نفسها بتفضل شغالة كخطة تانية؛ والوركفلو بيمنع نفسه من النشر
// مرتين لنفس الموعد (شوف README).

const OWNER = "abdosaadccc1-sudo";
const REPO = "autovideo";
const REF = "main";

// المواعيد ثابتة بتوقيت القاهرة المحلي؛ utc في كل صف مرجع شتوي للتوثيق فقط.
// وقت التشغيل يحوّل event.scheduledTime إلى Africa/Cairo، فيراعي UTC+2/UTC+3.
// تعبير cron واحد كل نصف ساعة يكفي لكل المواعيد والتجهيز قبلها بعشر ساعات.
// المواعيد اللي مالهاش مسار إنتاجي تفضل workflow: null، وتتسجل بوضوح من غير dispatch.
// لا نوجّه موعدًا لنوع محتوى مختلف لمجرد ملء الجدول.
const SCHEDULE = [
  // 30 3,4,5,6 * * *
  // adhkar_category لازم يتحدد صريح: الافتراضي في pipelines.yml هو "2"، ورقم 2
  // في adhkar/auto.py:33-50 هو «أذكار الاستيقاظ من النوم»، فكان سلوت الصبح
  // بينشر أذكار الاستيقاظ. 0 = أذكار الصباح والمساء، 1 = أذكار النوم.
  { utc: "03:30", cairo: "05:30", label: "أذكار الصباح", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", adhkar_category: "0", publish: "true" } },
  { utc: "04:30", cairo: "06:30", label: "قرآن", workflow: "pipelines.yml", inputs: { pipeline: "quran", publish: "true" } },
  // 07:30 حكم: نفس مسار quotes اللي كان شغال قبل كده.
  { utc: "05:30", cairo: "07:30", label: "حكم", workflow: "pipelines.yml", inputs: { pipeline: "quotes", publish: "true" } },
  { utc: "06:30", cairo: "08:30", label: "فيديو", workflow: "main.yml", inputs: { publish: "true", stage: "full" } },

  // 0 8,13,15,18,19,20 * * *
  // 10:00 أسماء الله: مفيش مولّد ولا محتوى ولا ناشر.
  { utc: "08:00", cairo: "10:00", label: "أسماء الله", workflow: null },
  // 15:00 كاروسيل: مسار autovideo.carousel.auto - شرائح محلية + ألبوم فيسبوك.
  // إنستجرام لسه TODO (محتاج instagram_content_publish + استضافة عامة للصور).
  // publish:false لحد ما عبود يشوف أول كاروسيل (قاعدته: عيّنة قبل التعميم).
  // العينة لم تعتمد للنشر بعد: نبنيها فقط ونترك النشر مقفولًا حتى موافقة المستخدم.
  { utc: "13:00", cairo: "15:00", label: "كاروسيل (عينة فقط)", workflow: "pipelines.yml", inputs: { pipeline: "carousel", publish: "false" } },
  { utc: "15:00", cairo: "17:00", label: "أذكار المساء", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", adhkar_category: "0", publish: "true" } },
  // 20:00 قصة: المسار موجود بس فيديو تاني كامل في اليوم = كوتة؛ يتأجل لحد ما البناء يستقر.
  { utc: "18:00", cairo: "20:00", label: "قصة", workflow: null },
  // 21:00 كليب: المقاطع بتتعمل جوه البناء بس مفيش uploader ولا إخراج رأسي.
  { utc: "19:00", cairo: "21:00", label: "كليب", workflow: null },
  { utc: "20:00", cairo: "22:00", label: "أذكار النوم", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", adhkar_category: "1", publish: "true" } },
];

// IANA timezone conversion keeps local slots correct in Egypt's winter and summer time.
const CAIRO_TZ = "Africa/Cairo";

function cairoParts(date) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: CAIRO_TZ,
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(date);
  return Object.fromEntries(parts.filter((p) => p.type !== "literal")
    .map((p) => [p.type, p.value]));
}

// event.scheduledTime -> "HH:MM" بتوقيت القاهرة الفعلي (UTC+2 أو UTC+3).
function slotKey(scheduledTime) {
  const p = cairoParts(new Date(scheduledTime));
  return `${p.hour}:${p.minute}`;
}

// التجهيز بيبدأ قبل المعاد بـ١٠ ساعات (طلب المستخدم ٢٧ ديسمبر ٢٠٢٦).
const PREP_LEAD_MIN = 10 * 60;

function minutesOf(hhmm) {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

function keyOf(mins) {
  const m = ((mins % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

// التاريخ المحلي في القاهرة + وقت السلوت، بصيغة workflow: YYYY-MM-DD HH:MM.
function cairoStamp(date, slotTime) {
  const p = cairoParts(date);
  const day = new Date(Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day)));
  const currentMinutes = minutesOf(`${p.hour}:${p.minute}`);
  if (minutesOf(slotTime) < currentMinutes) day.setUTCDate(day.getUTCDate() + 1);
  const pad = (n) => String(n).padStart(2, "0");
  return `${day.getUTCFullYear()}-${pad(day.getUTCMonth() + 1)}-${pad(day.getUTCDate())} ${slotTime}`;
}

// publish_at يظل توقيتًا محليًا للقاهرة؛ prep.py يفسره باستخدام Africa/Cairo.
function publishAtFor(slot, firedAt) {
  return cairoStamp(firedAt, slot.cairo);
}

// أي سلوت أذكار لازم يحدد adhkar_category صريح. الافتراضي في pipelines.yml هو "2"
// = أذكار الاستيقاظ، فسلوت من غير تصنيف كان بينشر محتوى غلط في صمت (باگ 05:30).
// هنا بنرفض الإرسال ونسجل خطأ واضح بدل ما ناخد الافتراضي الغلط.
function missingAdhkarCategory(entry) {
  const inputs = entry.inputs || {};
  if (String(inputs.pipeline || "") !== "adhkar") return null;
  const category = String(inputs.adhkar_category ?? "").trim();
  if (category === "") {
    return `${entry.cairo} ${entry.label}: أذكار من غير adhkar_category - الإرسال مرفوض`;
  }
  return null;
}

async function dispatch(entry, env) {
  const bad = missingAdhkarCategory(entry);
  if (bad) {
    console.error(`REFUSED ${bad}`);
    return { status: 0, body: bad, refused: true };
  }
  const url = `https://api.github.com/repos/${OWNER}/${REPO}/actions/workflows/${entry.workflow}/dispatches`;
  try {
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
    return { status: res.status, body: text.slice(0, 300) };
  } catch (error) {
    // نتيجة النقل قد تكون ملتبسة: لا نعيد dispatch تلقائيًا حتى لا نكرر النشر.
    const detail = `transport outcome uncertain: ${String(error).slice(0, 180)}`;
    console.error(`DISPATCH UNCERTAIN ${entry.cairo}: ${detail}`);
    return { status: 0, body: detail, uncertain: true };
  }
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

async function alertDispatchFailure(entry, result, stage, env) {
  const title = `AutoVideo dispatch problem: ${entry.cairo} ${entry.label} (${stage})`;
  const body = [
    `تعذر تأكيد إرسال ${entry.label} في موعد القاهرة ${entry.cairo}.`,
    `Workflow: ${entry.workflow}`,
    `Stage: ${stage}`,
    `HTTP status: ${result.status}`,
    `Outcome uncertain: ${!!result.uncertain}`,
    `Response: ${String(result.body || "").slice(0, 250)}`,
    "",
    "لم تتم إعادة الإرسال تلقائيًا لأن نتيجة الطلب قد تكون ملتبسة وقد يؤدي التكرار إلى نشر مزدوج.",
    "افحص GitHub Actions لهذا الموعد أولًا؛ لا تعِد التشغيل يدويًا قبل التأكد من عدم وجود تشغيل قائم أو مكتمل.",
  ].join("\n");
  try {
    const issue = await gh(`/repos/${OWNER}/${REPO}/issues`, env, {
      method: "POST",
      body: { title, body },
    });
    if (issue.status >= 200 && issue.status < 300) {
      console.warn(`DISPATCH ALERT created: ${issue.status} ${title}`);
      return issue.status;
    }
    console.error(`DISPATCH ALERT failed: ${issue.status}`);
    return issue.status;
  } catch (error) {
    console.error(`DISPATCH ALERT error: ${String(error).slice(0, 160)}`);
    return 0;
  }
}

// فحص ما بعد المعاد: run ناجح عنده artifact، وإلا إعادة إطلاق، وإلا تنبيه.
// Post-dispatch verification is alert-only. A missing artifact can mean that
// GitHub is still creating the run or the artifact is delayed; redispatching
// here could create a duplicate public upload.
async function verifyAndRetry(entry, env) {
  const since = new Date(Date.now() - 60 * 60 * 1000).toISOString();
  const list = await gh(
    `/repos/${OWNER}/${REPO}/actions/workflows/${entry.verify.workflow}/runs?per_page=20`,
    env,
  );
  const runs = ((list.data || {}).workflow_runs || []).filter(
    (r) => r.created_at >= since,
  );
  const active = runs.filter((r) => r.status !== "completed");
  if (active.length) {
    console.log(`VERIFY ${entry.verify.label}: ${active.length} run(s) still active; no redispatch`);
    return;
  }
  for (const run of runs) {
    if (run.status !== "completed" || run.conclusion !== "success") continue;
    const arts = await gh(
      `/repos/${OWNER}/${REPO}/actions/runs/${run.id}/artifacts`,
      env,
    );
    if (((arts.data || {}).total_count || 0) > 0) {
      console.log(`VERIFY ${entry.verify.label}: run ${run.id} succeeded with artifacts`);
      return;
    }
  }
  const body = [
    `المعاد ${entry.verify.label} فات: مفيش تشغيل ناجح عنده artifact في آخر ساعة.`,
    "",
    `آخر تشغيلات ${entry.verify.workflow}:`,
    ...runs.slice(0, 5).map((r) => `- #${r.run_number} ${r.status} ${r.conclusion || ""}`),
    "",
    "تنبيه فقط: لم تتم إعادة الإرسال تلقائيًا لتجنب تكرار النشر.",
    "افحص Actions وتأكد من عدم وجود تشغيل أو نشر قائم قبل أي إعادة يدوية.",
  ].join("\n");
  const issue = await gh(`/repos/${OWNER}/${REPO}/issues`, env, {
    method: "POST",
    body: { title: `المعاد ${entry.verify.label} فات بدون artifact`, body },
  });
  console.log(`VERIFY ${entry.verify.label}: alert issue status ${issue.status}`);
}

async function runSlot(key, fired, env) {
  const result = { slot_cairo: key, fired_at: fired.toISOString(), action: null,
                   slot: null, inputs: null, dispatch_status: null, dispatch_body: null, alert_status: null };
  const due = SCHEDULE.find((e) => e.cairo === key);
  if (due) {
    result.slot = { cairo: due.cairo, label: due.label, workflow: due.workflow };
    if (!due.workflow) {
      result.action = "skip_no_pipeline";
      console.warn(`SKIP ${due.cairo} ${due.label}: no production workflow is configured; nothing was published.`);
      return result;
    }
    if (due.verify) { result.action = "verify"; await verifyAndRetry(due, env); return result; }
    const entry = { ...due, inputs: { ...(due.inputs || {}) } };
    if (due.workflow === "main.yml") {
      entry.inputs.mode = "publish";
      entry.inputs.publish_at = publishAtFor(due, fired);
    }
    result.action = "publish";
    result.inputs = entry.inputs;
    const r = await dispatch(entry, env);
    result.dispatch_status = r.status;
    result.dispatch_body = r.body;
    if (r.status < 200 || r.status >= 300) result.alert_status = await alertDispatchFailure(entry, r, "publish", env);
    return result;
  }
  const prep = SCHEDULE.find(
    (e) => e.workflow === "main.yml" && keyOf(minutesOf(e.cairo) - PREP_LEAD_MIN) === key,
  );
  if (!prep) { result.action = "none"; return result; }
  const entry = { ...prep, inputs: { ...(prep.inputs || {}) } };
  entry.inputs.mode = "prep";
  // بنبعت لحظة الإطلاق نفسها (وقت الكرون) مش لحظة السلوت: publishAtFor بتحسب
  // السلوت من يوم الإطلاق، ولو الساعة عدّت بتحوّله لبكرة. تمرير لحظة السلوت
  // كان بيخلي المقارنة متساوية ويضيف يوم زيادة.
  entry.inputs.publish_at = publishAtFor(prep, fired);
  result.action = "prep";
  result.slot = { cairo: prep.cairo, label: prep.label, workflow: prep.workflow };
  result.inputs = entry.inputs;
  const r = await dispatch(entry, env);
  result.dispatch_status = r.status;
  result.dispatch_body = r.body;
  if (r.status < 200 || r.status >= 300) result.alert_status = await alertDispatchFailure(entry, r, "prep", env);
  return result;
}

export default {
  async scheduled(event, env, ctx) {
    const fired = new Date(event.scheduledTime);
    ctx.waitUntil(runSlot(slotKey(event.scheduledTime), fired, env));
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/run") {
      const at = url.searchParams.get("at") ? new Date(url.searchParams.get("at")) : new Date();
      const key = url.searchParams.get("slot") || slotKey(at);
      const result = await runSlot(key, at, env);
      return new Response(
        JSON.stringify({ ok: true, now: at.toISOString(), token_present: !!env.GITHUB_TOKEN,
                         token_length: env.GITHUB_TOKEN ? String(env.GITHUB_TOKEN).length : 0,
                         ...result }, null, 2),
        { headers: { "content-type": "application/json" } },
      );
    }
    return new Response(
      JSON.stringify({ ok: true, slots: SCHEDULE.map((e) => ({ cairo: e.cairo, utc: e.utc, label: e.label, workflow: e.workflow })) }, null, 2),
      { headers: { "content-type": "application/json" } },
    );
  },
};
