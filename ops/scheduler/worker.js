// مجدول المواعيد: Cloudflare Worker بيعمل dispatch للوركفلو في المعاد بالظبط.
//
// الوظيفة الوحيدة: في كل دقيقة مجدولة بيبعت workflow_dispatch للوركفلو الصح.
// مافيش أي منطق نشر هنا - لو وقع، بنخسر التريجر بس، والوركفلو لسه بيتشغل بالإيد.
// جدولة جيت هاب نفسها بتفضل شغالة كخطة تانية؛ والوركفلو بيمنع نفسه من النشر
// مرتين لنفس الموعد (شوف README).

const OWNER = "abdosaadccc1-sudo";
const REPO = "autovideo";
const REF = "main";

// الـcron شغال كل نصف ساعة UTC، لكن تحديد السلوت والتحويل لتاريخ النشر
// بيستخدموا Africa/Cairo من IANA عشان التوقيت الصيفي والشتوي.
// الجدول الجديد (١٠ مواعيد) متجمّع في تعبيرين cron بس، لأن الخطة المجانية
// بتسمح بـ٥ triggers للحساب كله. الاختيار بيتم من event.scheduledTime، مش من
// نص التعبير، عشان كذا تعبير يغطوا ١٠ مواعيد.
// مفيش سلوت بـworkflow: null هنا: المواعيد اللي مالهاش مسار اتشالت من الجدول
// في ٢٨ ديسمبر ٢٠٢٦ (issues #54 و#55 و#56) بدل ما تتسجل skip_no_pipeline كل
// يوم. أي سلوت جديد مايتضافش غير لما يكون ليه مسار بينشر فعلًا.
//
// slot_hour = ساعة السلوت بتوقيت القاهرة. autovideo/carousel/auto.py بيحدد
// النوع (أذكار/آية) والماركر منها، مش من ساعة بدء التشغيل: لو سلوت 17:00
// اتأخر في طابور جيت هاب وبدأ 18:05، الساعة الحالية تبقى 18 فالنوع كان
// بيتحول «آية وتفسير» والماركر #وقفة_مع_آية_18، وينشر محتوى غلط.
const SCHEDULE = [
  // 30 3,4,5,6 * * *
  // adhkar_category لازم يتحدد صريح: الافتراضي في pipelines.yml هو "2"، ورقم 2
  // في adhkar/auto.py:33-50 هو «أذكار الاستيقاظ من النوم»، فكان سلوت الصبح
  // بينشر أذكار الاستيقاظ. 0 = أذكار الصباح والمساء، 1 = أذكار النوم.
  // كل سلوت أذكار يرسل pipeline=adhkar وتصنيفه صراحةً: 0 للصباح/المساء، 1 للنوم.
  // 15:00 فقط هو مسار carousel؛ لا نخلط توقيت السلوت مع نوع المحتوى.
  { utc: "03:30", cairo: "05:30", label: "أذكار الصباح", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true", adhkar_category: "0" } },
  { utc: "04:30", cairo: "06:30", label: "قرآن", workflow: "pipelines.yml", inputs: { pipeline: "quran", publish: "true" } },
  // 07:30 حكم: نفس مسار quotes اللي كان شغال قبل كده.
  { utc: "05:30", cairo: "07:30", label: "حكم", workflow: "pipelines.yml", inputs: { pipeline: "quotes", publish: "true" } },
  // privacy صريح: افتراضي main.yml هو "unlisted"، فسلوت الفيديو كان بيطلع
  // unlisted ومش بيظهر في تاب الفيديوهات على القناة. القاعدة (٢٤ ديسمبر):
  // كل النشر عام، فالسلوت هو اللي بيبعت public مش الافتراضي.
  { utc: "06:30", cairo: "08:30", label: "فيديو", workflow: "main.yml", inputs: { publish: "true", stage: "full", privacy: "public" } },

  // 0 8,13,15,18,19,20 * * *
  // 10:00 أسماء الله: اتشال (issue #54) — مفيش محتوى ولا مولّد.
  // 20:00 قصة: اتشال مؤقتًا (issue #55) — المسار شغال بس مستني اختيار الصوت.
  // 21:00 كليب: اتشال (issue #56) — الريندرر العمودي موجود، مفيش uploader شورتس.
  // 15:00 كاروسيل: شرائح محلية + ألبوم فيسبوك + كاروسيل إنستجرام (ستايل e).
  { utc: "13:00", cairo: "15:00", label: "كاروسيل", workflow: "pipelines.yml", inputs: { pipeline: "carousel", publish: "true", slot_hour: "15" } },
  { utc: "15:00", cairo: "17:00", label: "أذكار المساء", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true", adhkar_category: "0" } },
  { utc: "20:00", cairo: "22:00", label: "دعاء قبل النوم", workflow: "pipelines.yml", inputs: { pipeline: "adhkar", publish: "true", adhkar_category: "1" } },
];

// أجزاء التاريخ/الوقت بتوقيت القاهرة من قاعدة IANA، لا نفترض UTC+2 ثابتة.
function cairoParts(date) {
  const values = {};
  for (const part of new Intl.DateTimeFormat("en-GB", {
    timeZone: "Africa/Cairo", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(date)) {
    if (part.type !== "literal") values[part.type] = part.value;
  }
  return values;
}

// event.scheduledTime -> "HH:MM" بتوقيت القاهرة (صيفًا وشتاءً).
function slotKey(scheduledTime) {
  const p = cairoParts(new Date(scheduledTime));
  return `${p.hour}:${p.minute}`;
}

// التجهيز بيبدأ قبل المعاد بـ١١ ساعة، مش ١٠ (تعديل ٣٠ ديسمبر ٢٠٢٦).
// السبب: الرقم المطلوب هو **جاهزية** ١٠ ساعات قبل السلوت، مش إطلاق قبلها
// بعشر ساعات. البناء نفسه بياخد ٣٠-٤٥ دقيقة، فالجاهزية كانت بتبقى ٩.٣-٩.٥
// ساعات. ١١ ساعة إطلاق = جاهزية ١٠+ ساعات، والكرون كل نص ساعة فالمعاد
// الثابت هو ٢١:٣٠ لسلوت ٠٨:٣٠.
const PREP_LEAD_MIN = 11 * 60;

function minutesOf(hhmm) {
  const [h, m] = hhmm.split(":").map(Number);
  return h * 60 + m;
}

function keyOf(mins) {
  const m = ((mins % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

// طابع القاهرة بالشكل اللي الـworkflow بيستناه: YYYY-MM-DD HH:MM.
function cairoStamp(date) {
  const p = cairoParts(date);
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

// المعاد اللي بيتبعت في publish_at: نفس لحظة السلوت بتوقيت القاهرة.
// المقارنة بـ< مش <=: لو لحظة الإطلاق هي السلوت بالظبط (وده الطبيعي، لأن
// fired = event.scheduledTime)، السلوت النهاردة مش بكرة. بـ<= كان بيزوّد يوم
// كامل، فالسجل يتكتب ٢٠٢٦-١٢-٢٩ بدل ٢٠٢٦-١٢-٢٨ والبوابة ماتلاقيهوش.
function publishAtFor(slot, firedAt) {
  // السلوت النهاردة لو لسه مجاش، وإلا بكرة (الحالة دي بتحصل في التجهيز بس)
  const p = cairoParts(firedAt);
  const today = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day));
  const currentMinutes = minutesOf(`${p.hour}:${p.minute}`);
  const targetMinutes = minutesOf(slot.cairo);
  // Date.UTC هنا لزيادة يوم تقويمي فقط؛ لا نحسب فرق الساعات بين UTC والقاهرة.
  const targetDay = today + (targetMinutes < currentMinutes ? 86400000 : 0);
  return `${new Date(targetDay).toISOString().slice(0, 10)} ${slot.cairo}`;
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

async function postDispatch(url, entry, env) {
  return fetch(url, {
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
}

// فشل الإرسال مش بيتسجل في اللوج بس: أي 4xx/5xx معناه موعد مش هينشر، وعبود
// مش هيبص على لوج Cloudflare. بنفتح issue، ولو فيه issue مفتوح بنفس العنوان
// مش بنكرره كل يوم.
const ALERT_PREFIX = "فشل dispatch";

async function alertDispatchFailure(entry, env, status, body) {
  const title = `${ALERT_PREFIX}: ${entry.cairo} ${entry.workflow} (${status})`;
  try {
    const open = await gh(`/repos/${OWNER}/${REPO}/issues?state=open&per_page=50`, env);
    const existing = (open.data || []).find((x) => x && x.title === title);
    if (existing) {
      console.log(`DISPATCH-ALERT ${entry.cairo}: issue #${existing.number} already open`);
      return existing.number;
    }
    const text = [
      `الـWorker حاول يبعت dispatch لموعد ${entry.cairo} (${entry.label || ""}) وفشل.`,
      "",
      `- الـworkflow: ${entry.workflow}`,
      `- رد جيت هاب: ${status}`,
      `- المدخلات: ${JSON.stringify(entry.inputs || {})}`,
      `- نص الرد: ${String(body || "").slice(0, 400)}`,
      "",
      "معناه إن الموعد ده غالبًا مش هيتنشر، ومحتاج تشغيل يدوي.",
    ].join("\n");
    const issue = await gh(`/repos/${OWNER}/${REPO}/issues`, env, {
      method: "POST",
      body: { title, body: text },
    });
    console.log(`DISPATCH-ALERT ${entry.cairo}: opened issue ${issue.status}`);
    return issue.status;
  } catch (e) {
    console.error(`DISPATCH-ALERT ${entry.cairo}: could not open issue ${e}`);
    return null;
  }
}

async function dispatch(entry, env) {
  const bad = missingAdhkarCategory(entry);
  if (bad) {
    console.error(`REFUSED ${bad}`);
    return { status: 0, body: bad, refused: true };
  }
  const url = `https://api.github.com/repos/${OWNER}/${REPO}/actions/workflows/${entry.workflow}/dispatches`;
  const _pa = (entry.inputs || {}).publish_at;
  if (_pa) console.log(`DISPATCH ${entry.cairo}: mode=${entry.inputs.mode || ""} publish_at=${_pa}`);
  let res = await postDispatch(url, entry, env);
  let text = await res.text();
  // أي 4xx/5xx أو نتيجة ملتبسة تُسجّل كما هي؛ لا نعيد dispatch بمدخلات
  // ناقصة لأن ذلك قد يغيّر نوع المحتوى وينشر نسخة ثانية/خاطئة.
  console.log(`DISPATCH ${entry.cairo} ${entry.workflow} -> ${res.status} ${text.slice(0, 200)}`);
  if (res.status >= 400) await alertDispatchFailure(entry, env, res.status, text);
  return { status: res.status, body: text.slice(0, 300) };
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

// لحظة السلوت نفسها بصيغة ISO UTC. pipelines.yml بيقراها من GITHUB_EVENT_PATH
// (autovideo/history.py)، فمفتاح السلوت في السجل بيفضل هو الموعد الأصلي حتى لو
// الـrunner اتأخر ساعات. التحويل Cairo -> UTC من قاعدة IANA مش UTC+2 ثابتة.
function slotInstantIso(slot, fired) {
  const p = cairoParts(fired);
  const wall = `${p.year}-${p.month}-${p.day}T${slot.cairo}:00Z`;
  const target = Date.parse(wall);
  let guess = target;
  for (let i = 0; i < 2; i++) {
    const q = cairoParts(new Date(guess));
    const seen = Date.UTC(Number(q.year), Number(q.month) - 1, Number(q.day),
                          Number(q.hour), Number(q.minute));
    guess -= seen - target;
  }
  return new Date(guess).toISOString();
}

async function runSlot(key, fired, env) {
  const result = { slot_cairo: key, fired_at: fired.toISOString(), action: null,
                   slot: null, inputs: null, dispatch_status: null, dispatch_body: null };
  const due = SCHEDULE.find((e) => e.cairo === key);
  if (due) {
    result.slot = { cairo: due.cairo, label: due.label, workflow: due.workflow };
    if (!due.workflow) { result.action = "skip_no_pipeline"; return result; }
    if (due.verify) { result.action = "verify"; await verifyAndRetry(due, env); return result; }
    const entry = { ...due, inputs: { ...(due.inputs || {}) } };
    if (due.workflow === "main.yml") {
      entry.inputs.mode = "publish";
      entry.inputs.publish_at = publishAtFor(due, fired);
    }
    if (due.workflow === "pipelines.yml") {
      entry.inputs.slot_at = slotInstantIso(due, fired);
    }
    result.action = "publish";
    result.inputs = entry.inputs;
    const r = await dispatch(entry, env);
    result.dispatch_status = r.status;
    result.dispatch_body = r.body;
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
      // This endpoint can trigger public publishing. Require an explicit private
      // Cloudflare secret and POST; never expose token metadata in the response.
      const expected = String(env.SCHEDULER_RUN_TOKEN || "");
      const supplied = String(request.headers.get("authorization") || "");
      if (request.method !== "POST") {
        return new Response("Method Not Allowed", {
          status: 405, headers: { "Allow": "POST" },
        });
      }
      if (!expected || supplied !== `Bearer ${expected}`) {
        return new Response("Forbidden", { status: 403 });
      }
      const atValue = url.searchParams.get("at");
      const at = atValue ? new Date(atValue) : new Date();
      if (Number.isNaN(at.getTime())) {
        return new Response("Invalid at timestamp", { status: 400 });
      }
      const key = url.searchParams.get("slot") || slotKey(at);
      const result = await runSlot(key, at, env);
      return new Response(
        JSON.stringify({ ok: true, now: at.toISOString(), ...result }, null, 2),
        { headers: { "content-type": "application/json" } },
      );
    }
    return new Response(
      JSON.stringify({ ok: true, slots: SCHEDULE.map((e) => ({ cairo: e.cairo, utc: e.utc, label: e.label, workflow: e.workflow })) }, null, 2),
      { headers: { "content-type": "application/json" } },
    );
  },
};
