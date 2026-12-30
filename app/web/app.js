/* ك3 — واجهة التطبيق */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const TOKEN = window.AIK3.token;
const state = { status: null, chatId: null, page: "home", settings: {} };

/* ------------------------------------------------------------ helpers */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function h(html) { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; }
function icon(name, cls = "ic") { return `<svg class="${cls}"><use href="#i-${name}"/></svg>`; }
function fmtSize(n) { if (!n) return ""; const u = ["بايت", "ك.ب", "م.ب", "ج.ب"]; let i = 0; while (n >= 1024 && i < 3) { n /= 1024; i++; } return n.toFixed(i ? 1 : 0) + " " + u[i]; }
function fmtDate(t) { if (!t) return ""; const d = new Date(t * 1000); return d.toLocaleDateString("ar-SA-u-ca-gregory-nu-latn", { year: "numeric", month: "short", day: "numeric" }) + " " + d.toLocaleTimeString("ar-SA-u-nu-latn", { hour: "2-digit", minute: "2-digit" }); }
function debounce(fn, ms = 300) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

async function api(method, path, body, raw, extra) {
  const opt = { method, headers: { "X-Token": TOKEN, ...(extra || {}) } };
  if (raw !== undefined) { opt.body = raw; opt.headers["Content-Type"] = "application/octet-stream"; }
  else if (body !== undefined) { opt.body = JSON.stringify(body); opt.headers["Content-Type"] = "application/json"; }
  const r = await fetch("/api" + path, opt);
  if (r.status === 423) { showLock(); throw new Error("التطبيق مقفل"); }
  if (r.status === 451) { refreshStatus(); throw new Error("التطبيق متوقف لأن الجهاز متصل بالشبكة"); }
  let data;
  try { data = await r.json(); } catch { data = {}; }
  if (!r.ok || data.error) throw new Error(data.error || ("خطأ " + r.status));
  return data;
}
const GET = p => api("GET", p), POST = (p, b) => api("POST", p, b ?? {}), PUT = (p, b) => api("PUT", p, b), DEL = p => api("DELETE", p);

/* Server-sent events over POST. handlers: {token, meta, status, done, error} */
async function stream(path, body, handlers) {
  let r;
  try { r = await fetch("/api" + path, { method: "POST", headers: { "X-Token": TOKEN, "Content-Type": "application/json" }, body: JSON.stringify(body), signal: handlers.signal }); }
  catch (e) { if (e.name === "AbortError") return; throw e; }
  if (r.status === 423) { showLock(); throw new Error("التطبيق مقفل"); }
  if (!r.ok) { let e = {}; try { e = await r.json(); } catch {} throw new Error(e.error || "تعذر الاتصال"); }
  const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
  for (;;) {
    let chunk;
    try { chunk = await reader.read(); } catch (e) { if (e.name === "AbortError") return; throw e; }
    const { value, done } = chunk;
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx); buf = buf.slice(idx + 2);
      let ev = "message", data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) ev = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      let payload = {}; try { payload = JSON.parse(data); } catch {}
      if (ev === "error") { handlers.error ? handlers.error(payload.error) : toast(payload.error, "err"); }
      else if (handlers[ev]) handlers[ev](payload);
    }
  }
}

/* Redraw streamed text at most once per frame, and follow the bottom only if the reader is already there. */
function liveView(scroller) {
  let pending = null;
  return (el, html) => {
    pending = [el, html];
    if (liveView.raf) return;
    liveView.raf = requestAnimationFrame(() => {
      liveView.raf = 0;
      const [e, hh] = pending;
      const stick = scroller ? scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80 : false;
      e.innerHTML = hh;
      if (stick) scroller.scrollTop = scroller.scrollHeight;
    });
  };
}

function toast(msg, kind = "") {
  const el = h(`<div class="toast ${kind}">${esc(msg)}</div>`);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), kind === "err" ? 7000 : 3500);
}
function modal(title, html, onMount) {
  $("#modal-title").textContent = title;
  const body = $("#modal-body"); body.innerHTML = html;
  $("#modal").classList.remove("hidden");
  if (onMount) onMount(body);
  return body;
}
function closeModal() { $("#modal").classList.add("hidden"); $("#modal-body").innerHTML = ""; }
$("#modal").addEventListener("click", e => { if (e.target.id === "modal" || e.target.closest("[data-close]")) closeModal(); });

async function busy(btn, fn) {
  const old = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spin"></span> ${btn.dataset.busy || "جارٍ التنفيذ…"}`;
  try { return await fn(); } catch (e) { toast(e.message, "err"); } finally { btn.disabled = false; btn.innerHTML = old; }
}

/* Small, safe markdown renderer for model replies */
function md(src) {
  const lines = esc(src || "").split("\n"); let out = "", list = null, table = [];
  const inline = s => s.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\[(\d+)\]/g, '<span class="chip gray">$1</span>');
  const flushList = () => { if (list) { out += `</${list}>`; list = null; } };
  const flushTable = () => {
    if (!table.length) return;
    const rows = table.filter(r => !/^\s*\|?\s*:?-{2,}/.test(r));
    out += "<table>" + rows.map((r, i) => "<tr>" + r.replace(/^\s*\||\|\s*$/g, "").split("|").map(c => i ? `<td>${inline(c.trim())}</td>` : `<th>${inline(c.trim())}</th>`).join("") + "</tr>").join("") + "</table>";
    table = [];
  };
  for (const raw of lines) {
    const l = raw.trimEnd();
    if (/^\s*\|.*\|/.test(l)) { flushList(); table.push(l); continue; } else flushTable();
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { flushList(); out += `<h${m[1].length + 1}>${inline(m[2])}</h${m[1].length + 1}>`; }
    else if ((m = l.match(/^\s*[-*•]\s+(.*)/))) { if (list !== "ul") { flushList(); out += "<ul>"; list = "ul"; } out += `<li>${inline(m[1])}</li>`; }
    else if ((m = l.match(/^\s*(\d+|[٠-٩]+)[.)]\s+(.*)/))) { if (list !== "ol") { flushList(); out += "<ol>"; list = "ol"; } out += `<li>${inline(m[2])}</li>`; }
    else if (!l.trim()) { flushList(); }
    else { flushList(); out += `<p>${inline(l)}</p>`; }
  }
  flushList(); flushTable();
  return out;
}

const KINDS = {
  document: ["مستند", "#1f5fa8", "doc"], scan: ["ممسوح", "#7c3aed", "scan"], image: ["صورة", "#db2777", "image"],
  letter: ["خطاب", "#0f766e", "letter"], note: ["ملاحظة", "#d97706", "doc"], output: ["مُنشأ", "#2e8b9a", "bolt"], chat: ["محادثة", "#475569", "chat"],
  device: ["من الجهاز", "#334155", "drive"], audio: ["تفريغ صوتي", "#b45309", "mic"],
};
const kindIcon = k => { const [, c, i] = KINDS[k] || KINDS.document; return `<div class="kind-ic" style="background:${c}">${icon(i)}</div>`; };
const kindName = k => (KINDS[k] || [k])[0];
const extIcon = ext => ({ ".docx": "word", ".pptx": "ppt", ".xlsx": "xls", ".png": "image", ".jpg": "image", ".pdf": "doc", ".zip": "folder" }[ext] || "doc");

function verifyBadge(v) {
  if (!v) return "";
  if (v.no_source) return `<span class="verify warn">${icon("shield")} لا توجد مراجع — لم يُخمَّن جواب</span>`;
  const miss = v.missing || [];
  if (v.ok && !miss.length) return v.checked ? `<span class="verify ok">${icon("check")} تحقّق: كل الأرقام والتواريخ (${v.checked}) موجودة في المصادر</span>` : `<span class="verify ok">${icon("check")} لا أرقام أو تواريخ تحتاج تحققًا</span>`;
  const parts = [];
  if (!v.ok) parts.push(`أرقام/تواريخ غير موجودة في المصادر — راجعها: <b>${v.unverified.map(esc).join("، ")}</b>`);
  if (miss.length) parts.push(`بيانات أُدخلت ولم تظهر في النص: <b>${miss.map(esc).join("، ")}</b>`);
  return `<span class="verify warn">${icon("shield")} ${parts.join(" · ")}</span>`;
}

function fileCard(f, opts = {}) {
  if (!f) return "";
  const isImg = /\.(png|jpe?g|webp|gif|bmp)$/i.test(f.name);
  return `<div class="file-card" data-path="${esc(f.path)}">
    ${isImg && opts.preview !== false ? `<img src="${esc(f.url)}" alt="">` : `<div class="kind-ic" style="background:#2e8b9a">${icon(extIcon(f.ext))}</div>`}
    <div style="flex:1;min-width:0"><div class="t" style="font-weight:600;overflow:hidden;text-overflow:ellipsis">${esc(f.name)}</div><div class="small muted" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;direction:${opts.sub ? "ltr" : "rtl"};text-align:right">${esc(opts.sub || "تم الحفظ في مجلد المخرجات")}</div></div>
    <button class="btn sm primary" data-open>${icon("open")} فتح</button>
    <button class="btn sm" data-reveal>${icon("folder")} المجلد</button>
  </div>`;
}
document.addEventListener("click", async e => {
  const card = e.target.closest(".file-card");
  if (!card) return;
  try {
    if (e.target.closest("[data-open]")) await POST("/open", { path: card.dataset.path });
    else if (e.target.closest("[data-reveal]")) await POST("/reveal", { path: card.dataset.path });
  } catch (err) { toast(err.message, "err"); }
});

/* Hijri (Umm al-Qura) date from the browser calendar, e.g. 1448/06/09هـ */
function hijriToday(d = new Date()) {
  try {
    const parts = new Intl.DateTimeFormat("ar-SA-u-ca-islamic-umalqura-nu-latn", { year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(d);
    const g = t => (parts.find(p => p.type === t) || {}).value || "";
    return `${g("year")}/${g("month")}/${g("day")}هـ`;
  } catch { return ""; }
}
function weekdayAr(d = new Date()) { try { return new Intl.DateTimeFormat("ar-SA", { weekday: "long" }).format(d); } catch { return ""; } }

/* ------------------------------------------------------------ navigation */
const PAGES = {
  home: { t: "الرئيسية", s: "نظرة عامة واختصارات سريعة", i: "home" },
  chat: { t: "المساعد الذكي", s: "اسأل، اطلب، ونفّذ الأوامر — يعتمد على مكتبتك وذاكرتك", i: "chat" },
  library: { t: "المكتبة والمرجع", s: "كل ما أدخلته محفوظ هنا وقابل للبحث", i: "book" },
  import: { t: "الإدخال والمسح الضوئي", s: "من الملفات، القرص الصلب، الفلاشة، الماسح الضوئي أو الكاميرا", i: "import" },
  device: { t: "فهرس الجهاز", s: "يتابع مجلداتك ويقرأ مستنداتها ويفهمها لتكون مرجعًا للمساعد — يبقى كل شيء على جهازك", i: "drive" },
  sep1: null,
  letters: { t: "الخطابات والمعاملات", s: "صياغة رسمية بقوالب جاهزة تتعلم من أسلوبك", i: "letter" },
  forms: { t: "النماذج", s: "أدرج معاملاتك القديمة — تُحفظ بصيغتها كما هي وتُعبّأ وتُستخرج بياناتها فورًا", i: "doc" },
  data: { t: "إدخال البيانات", s: "استخراج السجلات من النصوص والمستندات إلى جداول دقيقة", i: "table" },
  docs: { t: "استوديو المستندات", s: "Word · PowerPoint · Excel", i: "doc" },
  briefings: { t: "الإيجازات", s: "عروض موقف سير العمل بنسب الإنجاز والصور — PowerPoint وPDF", i: "chart" },
  images: { t: "أدوات الصور", s: "تصاميم، شهادات، رسوم بيانية وتحرير صور", i: "image" },
  tools: { t: "الأدوات الذكية", s: "استخراج النص من الصور · الصوت · التعرف على الملفات · صياغة الجمل · ترتيب الملفات", i: "mic" },
  reports: { t: "التقارير والإحصائيات", s: "إنجاز العمل لأسبوع أو شهر أو فترة تختارها — بالأرقام والرسوم، وتصدير وورد وPDF", i: "chart" },
  sep2: null,
  memory: { t: "الذاكرة والتعلّم", s: "ما يتذكره المساعد وما تعلمه من أعمالك المعتمدة", i: "brain" },
  security: { t: "الأمان والسرية", s: "قفل التطبيق، سجل العمليات، إخفاء البيانات الحساسة، والوثائق السرية", i: "shield" },
  settings: { t: "الإعدادات", s: "بيانات الجهة، النموذج، المسح والنسخ الاحتياطي", i: "gear" },
};
function buildNav() {
  $("#nav").innerHTML = Object.entries(PAGES).map(([k, p]) => p ? `<a href="#${k}" data-page="${k}" title="${p.t}">${icon(p.i)}<span>${p.t}</span></a>` : `<div class="sep"></div>`).join("");
}
function go(page, arg) { location.hash = page + (arg ? "/" + encodeURIComponent(arg) : ""); }
async function route() {
  const [page, arg] = (location.hash.slice(1) || "home").split("/");
  const p = PAGES[page] ? page : "home";
  state.page = p;
  $$("#nav a").forEach(a => a.classList.toggle("active", a.dataset.page === p));
  $("#page-title").textContent = PAGES[p].t;
  $("#page-sub").textContent = PAGES[p].s;
  const view = $("#view"); view.innerHTML = ""; view.scrollTop = 0;
  try { await VIEWS[p](view, arg ? decodeURIComponent(arg) : undefined); }
  catch (e) { view.innerHTML = `<div class="card empty">${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", () => { document.body.classList.remove("nav-open"); route(); });
document.addEventListener("click", e => {
  if (e.target.closest("#menu-btn")) document.body.classList.toggle("nav-open");
  else if (e.target.closest("#nav-scrim")) document.body.classList.remove("nav-open");
});

/* ------------------------------------------------------------ engine status */
async function refreshStatus() {
  try {
    const s = await GET("/status"); state.status = s;
    showNetBlock(s.network);
    if (s.locked) showLock();
    else if (s.incoming && !window._askedIncoming) { window._askedIncoming = true; askIncoming(); }
    const uc = $("#user-chip");
    if (s.user && !s.locked) { $("#user-name").textContent = s.user.name; $("#user-role").textContent = ({ admin: "مسؤول", editor: "محرر", viewer: "اطلاع فقط" })[s.user.role] || ""; uc.classList.remove("hidden"); }
    else uc.classList.add("hidden");
    const e = s.engine, pill = $("#engine-pill");
    pill.className = "engine " + e.status;
    const txt = { ready: "النموذج جاهز", starting: "جارٍ تحميل النموذج…", stopped: "النموذج متوقف", error: "تعذر تشغيل النموذج" }[e.status] || e.status;
    $(".engine-text", pill).textContent = txt;
    pill.title = e.error || e.model || "";
  } catch {}
}
$("#engine-pill").addEventListener("click", () => go("settings"));
setInterval(refreshStatus, 3000);
setInterval(() => POST("/ping").catch(() => {}), 5000);

/* ------------------------------------------------------------ lock screen & activity */
/* ------------------------------------------------------------ network isolation */
let wasBlocked = false;
function showNetBlock(n) {
  const nb = $("#netblock");
  if (n && n.blocked) {
    $("#net-detail").textContent = n.detail ? "تفاصيل الاتصال المكتشف: " + n.detail : "";
    nb.classList.remove("hidden"); wasBlocked = true;
  } else if (!nb.classList.contains("hidden")) {
    nb.classList.add("hidden");
    if (wasBlocked) { wasBlocked = false; toast("فُصلت الشبكة — عاد التطبيق للعمل", "ok"); route(); }
  }
}
$("#net-retry").onclick = async () => { try { showNetBlock(await POST("/network/check")); } catch {} };
function showNotice() {
  const n = (state.status || {}).network || {};
  $("#notice-state").innerHTML = n.connected
    ? (n.blocked ? `<span style="color:var(--danger)"><b>الجهاز متصل بالشبكة الآن</b> — التطبيق متوقف حتى تفصلها.</span>`
                 : `<span style="color:var(--danger)"><b>تنبيه:</b> الجهاز متصل بالشبكة وسياسة الحظر معطّلة من صفحة الأمان.</span>`)
    : `<span style="color:var(--ok, #15803d)">✔ الجهاز غير متصل بأي شبكة — الوضع آمن.</span>`;
  $("#notice").classList.remove("hidden");
}
$("#notice-ok").onclick = () => $("#notice").classList.add("hidden");

function askIncoming() {
  modal("بيانات منقولة من جهاز آخر", `<p>هذه النسخة جاءت ضمن <b>حزمة نقل</b> تحتوي بياناتك المشفرة (المكتبة، الخطابات، النماذج، المستخدمون والإعدادات).</p>
    <label class="f">كلمة مرور الحزمة<input class="in" type="password" id="in-pw" autocomplete="off"></label><div id="in-err" class="small mt" style="color:#b00020"></div>
    <div class="row end mt"><button class="btn" id="in-skip">البدء بدون بيانات</button><button class="btn primary" id="in-ok">استعادة البيانات</button></div>`, b => {
    $("#in-ok", b).onclick = e => busy(e.currentTarget, async () => {
      try { const r = await POST("/transfer/import", { password: $("#in-pw", b).value }); $("#in-err", b).style.color = ""; $("#in-err", b).textContent = r.message;
        $("#in-ok", b).outerHTML = `<button class="btn primary" id="in-quit">إغلاق التطبيق الآن</button>`; $("#in-skip", b).remove();
        $("#in-quit", b).onclick = () => POST("/quit").catch(() => {}).finally(() => document.body.innerHTML = `<div class="empty" style="margin-top:20vh">أُغلق التطبيق. شغّله من جديد لتطبيق البيانات المنقولة.</div>`);
      } catch (er) { $("#in-err", b).textContent = er.message; }
    });
    $("#in-skip", b).onclick = async () => { if (!confirm("ستُحذف البيانات المنقولة من هذه النسخة. متابعة؟")) return; await DEL("/transfer/incoming"); closeModal(); };
  });
}
function showLock() {
  const ls = $("#lockscreen"); if (!ls.classList.contains("hidden")) return;
  ls.classList.remove("hidden"); $("#lock-pin").value = ""; $("#lock-err").textContent = ""; setTimeout(() => $("#lock-pin").focus(), 50);
  GET("/users/login").then(us => {
    const sel = $("#lock-user");
    if (us.length > 1) {
      let last = null; try { last = localStorage.getItem("aik3-last-user"); } catch {}
      sel.innerHTML = `<option value="">— اختر المستخدم —</option>` + us.map(u => `<option value="${u.id}" ${String(u.id) === last ? "selected" : ""}>${esc(u.name)}</option>`).join("");
      sel.classList.remove("hidden"); $("#lock-sub").textContent = "اختر اسمك ثم أدخل رمزك";
    } else { sel.innerHTML = us.length ? `<option value="${us[0].id}">${esc(us[0].name)}</option>` : ""; sel.classList.add("hidden"); $("#lock-sub").textContent = "أدخل رمز القفل للمتابعة"; }
  }).catch(() => {});
}
$("#user-chip").onclick = async () => { await POST("/lock"); showLock(); };
async function tryUnlock() {
  const uid = $("#lock-user").value;
  if (!$("#lock-user").classList.contains("hidden") && !uid) { $("#lock-err").textContent = "اختر اسم المستخدم."; return; }
  try { await POST("/unlock", { pin: $("#lock-pin").value, user_id: uid ? +uid : null }); try { localStorage.setItem("aik3-last-user", uid); } catch {} $("#lockscreen").classList.add("hidden"); await refreshStatus(); route(); }
  catch (e) { $("#lock-err").textContent = e.message; $("#lock-pin").select(); }
}
$("#lock-go").onclick = tryUnlock;
$("#lock-pin").addEventListener("keydown", e => { if (e.key === "Enter") tryUnlock(); });
let lastAct = 0;
["mousedown", "keydown", "wheel", "touchstart"].forEach(ev => document.addEventListener(ev, () => {
  if (Date.now() - lastAct > 60000 && $("#lockscreen").classList.contains("hidden")) { lastAct = Date.now(); POST("/activity").catch(() => {}); }
}, { passive: true }));

/* ------------------------------------------------------------ branding (org emblem, watermark) */
function applyBranding() {
  const st = state.status || {}, s = state.settings || {}, logo = st.org_logo;
  const ob = $("#org-brand"), wm = $("#watermark");
  if (logo) { $("#org-logo").src = logo.url; $("#org-name").textContent = s.org_name || ""; ob.classList.remove("hidden"); }
  else ob.classList.add("hidden");
  const src = logo ? logo.url : "/static/logo.png";
  if (s.show_watermark !== false) {
    wm.style.backgroundImage = `url("${src}")`;
    wm.style.opacity = String(Math.min(0.3, Math.max(0.02, +(s.watermark_opacity ?? 0.06))));
    wm.classList.remove("hidden");
  } else wm.classList.add("hidden");
}

/* ------------------------------------------------------------ theme & search */
function applyTheme(t) { if (t === "auto" || !t) document.documentElement.removeAttribute("data-theme"); else document.documentElement.dataset.theme = t; }
$("#theme-btn").addEventListener("click", async () => {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = cur === "dark" ? "light" : "dark"; applyTheme(next);
  try { await POST("/settings", { theme: next }); } catch {}
});
$("#global-search").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.value.trim()) go("library", e.target.value.trim()); });
document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("#global-search").focus(); } });

/* ============================================================ VIEWS */
const VIEWS = {};

/* ------------------------------------------------------------ home */
VIEWS.home = async view => {
  const s = state.status || await GET("/status");
  const st = s.stats;
  view.append(h(`<div class="hero"><div style="flex:1">
      <h2>مرحبًا بك في ك3 👋</h2>
      <p>مساعدك الذكي يعمل بالكامل على جهازك دون إنترنت: يحفظ ويرتب ويبحث، يصيغ الخطابات، يُدخل البيانات، ويصنع ملفات Word وPowerPoint وExcel.</p>
      <div class="ask"><input id="home-ask" placeholder="اكتب طلبك… مثال: اكتب خطاب شكر لفريق المشتريات واحفظه وورد"><button class="btn" id="home-go">${icon("send")} إرسال</button></div>
    </div></div>`));
  const ask = () => { const v = $("#home-ask").value.trim(); if (v) { sessionStorage.setItem("aik3-pending", v); go("chat"); } };
  $("#home-go").onclick = ask; $("#home-ask").onkeydown = e => { if (e.key === "Enter") ask(); };

  const stats = [["book", "عنصر في المكتبة", st.items], ["star", "مثال معتمد للتعلّم", st.examples], ["chat", "محادثة", st.chats], ["table", "سجل بيانات", st.rows]];
  view.append(h(`<div class="grid g4 mt">${stats.map(([i, l, n]) => `<div class="card stat"><div class="ic-wrap">${icon(i)}</div><div><div class="num">${n ?? 0}</div><div class="muted small">${l}</div></div></div>`).join("")}</div>`));

  const quick = [
    ["letters", "letter", "#0f766e", "صياغة خطاب", "قوالب رسمية جاهزة"], ["import", "scan", "#7c3aed", "مسح ضوئي", "من الماسح أو الكاميرا"],
    ["import", "drive", "#1f5fa8", "استيراد ملفات", "من القرص أو الفلاشة"], ["data", "table", "#d97706", "إدخال بيانات", "من نص إلى جدول"],
    ["docs", "word", "#2b579a", "مستند Word", "كتابة وتنسيق عربي"], ["docs/slides", "ppt", "#c43e1c", "عرض PowerPoint", "شرائح احترافية"],
    ["docs/excel", "xls", "#217346", "جدول Excel", "جداول منسقة"], ["briefings", "chart", "#2f5a2c", "إيجاز موقف", "PowerPoint وPDF بالنسب والصور"],
    ["tools/voice", "mic", "#b45309", "الإملاء الصوتي", "تحدث ويكتب عنك"], ["tools/recognize", "eye", "#0e7490", "التعرف على ملف", "نوعه وموضوعه وتاريخه"],
    ["tools/rephrase", "pen", "#6d28d9", "صياغة الجمل", "رسمية، عسكرية، مختصرة"], ["tools/organize", "sort", "#475569", "ترتيب الملفات", "حسب النوع والسنة"],
  ];
  view.append(h(`<div class="grid g4 mt">${quick.map(([p, i, c, t, d]) => `<div class="card quick" data-go="${p}"><div class="ic-wrap" style="background:${c}">${icon(i)}</div><b>${t}</b><span>${d}</span></div>`).join("")}</div>`));
  $$("[data-go]", view).forEach(el => el.onclick = () => { const [p, a] = el.dataset.go.split("/"); go(p, a); });

  const [items, outs] = await Promise.all([GET("/items?limit=8"), GET("/outputs")]);
  const recent = h(`<div class="grid g2 mt">
    <div class="card"><h3>${icon("book")} أحدث ما في المكتبة</h3><div class="list">${items.length ? items.map(it => `<div class="li" data-id="${it.id}">${kindIcon(it.kind)}<div style="flex:1;min-width:0"><div class="t">${esc(it.title)}</div><div class="s">${esc(it.snippet || "")}</div></div><div class="meta">${fmtDate(it.updated)}</div></div>`).join("") : `<div class="empty">المكتبة فارغة — ابدأ بإدخال ملفاتك.</div>`}</div></div>
    <div class="card"><h3>${icon("bolt")} الملفات المُنشأة مؤخرًا</h3><div class="list">${outs.length ? outs.slice(0, 8).map(f => `<div class="li" data-path="${esc(f.path)}"><div class="kind-ic" style="background:#2e8b9a">${icon(extIcon(f.ext))}</div><div style="flex:1;min-width:0"><div class="t">${esc(f.name)}</div><div class="s">${fmtSize(f.size)}</div></div><div class="meta">${fmtDate(f.mtime)}</div></div>`).join("") : `<div class="empty">لم تُنشأ ملفات بعد.</div>`}</div></div></div>`);
  view.append(recent);
  $$(".li[data-id]", recent).forEach(el => el.onclick = () => go("library", "#" + el.dataset.id));
  $$(".li[data-path]", recent).forEach(el => el.onclick = () => POST("/open", { path: el.dataset.path }).catch(e => toast(e.message, "err")));
};

/* ------------------------------------------------------------ chat */
VIEWS.chat = async view => {
  view.append(h(`<div class="chat">
    <div class="card chat-list"><button class="btn primary" id="new-chat" style="width:100%;justify-content:center">${icon("plus")} محادثة جديدة</button><div class="list mt" id="chat-items"></div></div>
    <div class="card chat-main">
      <div class="msgs" id="msgs"></div>
      <div class="composer">
        <div class="row small">
          <span class="muted">أوامر سريعة:</span>
          ${["/وورد", "/عرض", "/اكسل", "/صورة", "/افتح", "/تذكر", "/بحث", "/احفظ"].map(c => `<button class="chip gray" data-cmd="${c} " style="cursor:pointer;border:1px solid var(--line)">${c}</button>`).join("")}
          <span class="spacer"></span>
          <label class="row" style="gap:6px;cursor:pointer" title="يجيب من ملفاتك فقط، ويذكر المصدر، ويقول «لم أجد» بدل التخمين"><input type="checkbox" id="strict" ${(state.settings || {}).strict_mode !== false ? "checked" : ""}> ${icon("shield")} المرجع الصارم</label>
          <label class="row" style="gap:6px;cursor:pointer"><input type="checkbox" id="use-lib" checked> الاستعانة بالمكتبة</label>
        </div>
        <div class="row" style="align-items:flex-end">
          <textarea class="in" id="chat-in" placeholder="اكتب رسالتك… (Enter للإرسال، Shift+Enter لسطر جديد)" rows="2" style="flex:1"></textarea>
          <span id="chat-mic"></span>
          <button class="btn primary" id="chat-send" style="height:56px">${icon("send")} إرسال</button>
        </div>
      </div>
    </div></div>`));
  const input = $("#chat-in"), msgsEl = $("#msgs");
  $("#chat-mic").replaceWith(micButton(input, { style: "height:56px" }));
  $$("[data-cmd]", view).forEach(b => b.onclick = () => { input.value = b.dataset.cmd + input.value.replace(/^\/\S+\s*/, ""); input.focus(); });

  async function loadList() {
    const chats = await GET("/chats");
    $("#chat-items").innerHTML = chats.map(c => `<div class="li ${c.id === state.chatId ? "active" : ""}" data-id="${c.id}"><div style="flex:1;min-width:0"><div class="t">${esc(c.title)}</div><div class="meta">${fmtDate(c.updated)}</div></div><button class="icon-btn" data-del title="حذف" style="width:30px;height:30px">${icon("trash")}</button></div>`).join("") || `<div class="empty small">لا توجد محادثات</div>`;
    $$("#chat-items .li").forEach(el => el.onclick = async e => {
      if (e.target.closest("[data-del]")) { if (confirm("حذف هذه المحادثة؟")) { await DEL("/chats/" + el.dataset.id); if (+el.dataset.id === state.chatId) state.chatId = null; loadList(); openChat(state.chatId); } return; }
      openChat(+el.dataset.id);
    });
  }
  function welcome() {
    msgsEl.innerHTML = `<div class="empty"><div class="logo" style="margin:0 auto 12px">ك3</div><b>كيف أقدر أخدمك اليوم؟</b>
      <div class="row mt" style="justify-content:center">${["لخّص آخر مستند أضفته", "اكتب تعميمًا عن مواعيد الدوام في رمضان", "/اكسل جدول بأسماء الإدارات وعدد الموظفين", "/عرض خطة تطوير الأداء للربع القادم", "/تذكر أن اسم المدير العام أ. خالد"].map(s => `<button class="btn sm soft" data-sugg>${esc(s)}</button>`).join("")}</div></div>`;
    $$("[data-sugg]", msgsEl).forEach(b => b.onclick = () => { input.value = b.textContent; input.focus(); });
  }
  function addMsg(role, content, meta = {}) {
    const el = h(`<div class="msg ${role}"><div class="bubble"></div></div>`);
    $(".bubble", el).innerHTML = role === "user" ? esc(content).replace(/\n/g, "<br>") : md(content);
    if (role === "assistant") decorate(el, content, meta);
    msgsEl.append(el); msgsEl.scrollTop = msgsEl.scrollHeight;
    return el;
  }
  function decorate(el, content, meta) {
    $$(".sources,.file-card,.msg-actions", el).forEach(x => x.remove());
    if (meta.sources && meta.sources.length) {
      el.append(h(`<div class="sources">${meta.sources.map((s, i) => `<span class="chip" data-item="${s.id ?? s}" style="cursor:pointer">${icon("book", "ic")} ${esc(s.title || ("مصدر " + (i + 1)))}</span>`).join("")}</div>`));
      $$("[data-item]", el).forEach(c => c.onclick = () => go("library", "#" + c.dataset.item));
    }
    if (meta.verify) el.append(h(`<div>${verifyBadge(meta.verify)}</div>`));
    if (meta.files && meta.files.length) meta.files.forEach(f => el.append(h(fileCard(typeof f === "string" ? { path: f, name: f.split(/[\\/]/).pop(), url: "/files?t=" + TOKEN + "&path=" + encodeURIComponent(f), ext: "." + f.split(".").pop() } : f, { preview: false, sub: typeof f === "string" ? f : f.path }))));
    if (meta.file) el.append(h(fileCard(meta.file)));
    if (meta.file_error) el.append(h(`<div class="small" style="color:var(--danger)">${esc(meta.file_error)}</div>`));
    const acts = h(`<div class="msg-actions">
      <button class="btn" data-a="copy">${icon("copy")} نسخ</button>
      <button class="btn" data-a="speak" title="قراءة الرد بصوت مسموع">${icon("speaker")} استماع</button>
      <button class="btn" data-a="docx">${icon("word")} Word</button>
      <button class="btn" data-a="letter">${icon("letter")} خطاب رسمي</button>
      <button class="btn" data-a="pptx">${icon("ppt")} عرض</button>
      <button class="btn" data-a="xlsx">${icon("xls")} إكسل</button>
      <button class="btn" data-a="save">${icon("book")} حفظ بالمكتبة</button>
      <button class="btn" data-a="approve" title="اعتماد الرد كمثال يتعلم منه المساعد">${icon("star")} اعتماد</button>
      <button class="btn" data-a="fix" title="صحّح الرد ليتعلم المساعد الإجابة الصحيحة">✎ تصحيح</button></div>`);
    el.append(acts);
    $$("[data-a]", acts).forEach(b => b.onclick = () => msgAction(b, b.dataset.a, content, el));
    // quick follow-ups on the latest answer only: refine it without typing
    $$(".followups", msgsEl).forEach(x => x.remove());
    if (!meta.no_source && content.length > 40) {
      const FU = [["أقصر", "اختصر ردك السابق مع الإبقاء على كل المعلومات المهمة."], ["أكثر رسمية", "أعد صياغة ردك السابق بلغة رسمية إدارية سليمة."],
        ["صياغة عسكرية", "أعد صياغة ردك السابق بأسلوب المراسلات العسكرية: موجز ومباشر."], ["نقاط مرتبة", "حوّل ردك السابق إلى نقاط مرتبة ومختصرة."],
        ["أكمل", "أكمل من حيث توقفت."]];
      const fu = h(`<div class="followups">${FU.map(([l], i) => `<button class="chip" data-f="${i}">${l}</button>`).join("")}</div>`);
      $$("[data-f]", fu).forEach(b => b.onclick = () => { input.value = FU[+b.dataset.f][1]; send({ use_library: false, strict: false }); });
      el.append(fu);
    }
  }
  async function msgAction(btn, a, content, el) {
    if (a === "speak") return speak(content);
    const prevUser = el.previousElementSibling && el.previousElementSibling.classList.contains("user") ? el.previousElementSibling.innerText : "";
    const title = (prevUser || content).replace(/^\/\S+\s*/, "").slice(0, 50).trim() || "مستند";
    if (a === "copy") { await navigator.clipboard.writeText(content); return toast("نُسخ النص", "ok"); }
    if (a === "save") return busy(btn, async () => { await POST("/items", { title, content, kind: "note" }); toast("حُفظ في المكتبة", "ok"); });
    if (a === "fix") return modal("تصحيح الرد — يتعلم المساعد منه", `<p class="small muted">عدّل الرد ليصبح صحيحًا. يُحفظ كمثال معتمد يرجع إليه المساعد في الأسئلة المشابهة.</p>
      <textarea class="in" id="fx-t" rows="10">${esc(content)}</textarea>
      <label class="f mt">معلومة دائمة مستفادة (اختياري)<input class="in" id="fx-f" placeholder="مثال: رقم هاتف قسم الصيانة هو 4455"></label>
      <div class="row end mt"><button class="btn primary" id="fx-ok">${icon("check")} حفظ التصحيح</button></div>`, b => {
        $("#fx-ok", b).onclick = async () => {
          await POST("/approve", { category: "chat", instruction: prevUser, output: $("#fx-t", b).value, rating: 5 });
          if ($("#fx-f", b).value.trim()) await POST("/facts", { text: $("#fx-f", b).value.trim() });
          closeModal(); toast("حُفظ التصحيح — سيتعلم منه المساعد", "ok");
        };
      });
    if (a === "approve") return busy(btn, async () => { await POST("/approve", { category: "chat", instruction: prevUser, output: content }); toast("اعتُمد كمثال — سيتعلم المساعد من هذا الأسلوب", "ok"); });
    btn.dataset.busy = "يجهز…";
    return busy(btn, async () => { const f = await POST("/export", { format: a, title, text: content }); el.append(h(fileCard(f))); toast("تم إنشاء الملف", "ok"); });
  }
  async function openChat(id) {
    state.chatId = id; msgsEl.innerHTML = "";
    $$("#chat-items .li").forEach(el => el.classList.toggle("active", +el.dataset.id === id));
    if (!id) return welcome();
    const { messages } = await GET("/chats/" + id);
    if (!messages.length) welcome();
    for (const m of messages) {
      const meta = { ...m.meta };
      if (meta.file) meta.file = { path: meta.file, name: meta.file.split(/[\\/]/).pop(), url: "/files?t=" + TOKEN + "&path=" + encodeURIComponent(meta.file), ext: "." + meta.file.split(".").pop() };
      if (meta.sources) meta.sources = meta.sources.map(s => typeof s === "object" ? s : ({ id: s, title: "مصدر #" + s }));
      addMsg(m.role, m.content, meta);
    }
  }
  let busyChat = false;
  async function send(over) {
    over = over && over.constructor === Object ? over : {};
    const text = input.value.trim(); if (!text || busyChat) return;
    busyChat = true;
    if (!state.chatId) { try { state.chatId = (await POST("/chats")).id; } catch (e) { busyChat = false; return toast(e.message, "err"); } }
    if (msgsEl.querySelector(".empty")) msgsEl.innerHTML = "";
    input.value = ""; addMsg("user", text);
    const el = h(`<div class="msg assistant"><div class="bubble"><span class="spin"></span> <span class="muted small">يفكر…</span></div></div>`);
    msgsEl.append(el); msgsEl.scrollTop = msgsEl.scrollHeight;
    let acc = "", meta = {}, finished = false; const bubble = $(".bubble", el);
    const draw = liveView(msgsEl), sendBtn = $("#chat-send"), ctl = new AbortController();
    window._chatStop = () => ctl.abort();
    const idle = sendBtn.innerHTML;
    sendBtn.innerHTML = `${icon("x")} إيقاف`; sendBtn.title = "إيقاف الرد (Esc)"; sendBtn.classList.add("danger"); sendBtn.onclick = () => ctl.abort();
    const t0 = performance.now(); let firstAt = 0;
    try {
      await stream(`/chats/${state.chatId}/send`, { text, use_library: over.use_library ?? $("#use-lib").checked, strict: over.strict ?? $("#strict").checked }, {
        signal: ctl.signal,
        meta: m => { meta.sources = m.sources; },
        status: s => { bubble.innerHTML = (acc ? md(acc) : "") + `<div class="muted small"><span class="spin"></span> ${esc(s.t)}</div>`; },
        token: t => { if (!firstAt) firstAt = performance.now(); acc += t.t; draw(bubble, md(acc)); },
        done: d => { finished = true; if (d.file) meta.file = d.file; if (d.file_error) meta.file_error = d.file_error; if (d.verify) meta.verify = d.verify; if (d.files) meta.files = d.files; cancelAnimationFrame(liveView.raf); liveView.raf = 0; bubble.innerHTML = md(acc); decorate(el, acc, meta); },
        error: e => { finished = true; bubble.innerHTML = `<span style="color:var(--danger)">${esc(e)}</span>`; },
      });
    } catch (e) { finished = true; bubble.innerHTML = `<span style="color:var(--danger)">${esc(e.message)}</span>`; }
    if (!finished) {             // stopped by the user: keep the partial answer
      cancelAnimationFrame(liveView.raf); liveView.raf = 0;
      bubble.innerHTML = acc ? md(acc) + `<div class="muted small">— أُوقف الرد</div>` : `<span class="muted small">أُوقف الرد.</span>`;
      if (acc) decorate(el, acc, meta);
    }
    if (firstAt) el.title = `أول كلمة بعد ${((firstAt - t0) / 1000).toFixed(1)} ث`;
    sendBtn.innerHTML = idle; sendBtn.title = ""; sendBtn.classList.remove("danger"); sendBtn.onclick = send;
    busyChat = false; window._chatStop = null;
    loadList();
  }
  $("#chat-send").onclick = send;
  if (!window._escBound) { window._escBound = true; document.addEventListener("keydown", e => { if (e.key === "Escape" && window._chatStop) window._chatStop(); }); }
  input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
  $("#new-chat").onclick = async () => { state.chatId = null; await loadList(); welcome(); input.focus(); };
  await loadList(); await openChat(state.chatId);
  const pending = sessionStorage.getItem("aik3-pending");
  if (pending) { sessionStorage.removeItem("aik3-pending"); state.chatId = null; welcome(); input.value = pending; send(); }
  input.focus();
};

/* ------------------------------------------------------------ library */
VIEWS.library = async (view, arg) => {
  const filters = [["", "الكل"], ["device", "من الجهاز"], ["document", "مستندات"], ["scan", "ممسوحة"], ["image", "صور"], ["letter", "خطابات"], ["note", "ملاحظات"], ["output", "مُنشأة"]];
  view.append(h(`<div class="split">
    <div class="card">
      <div class="row"><input class="in" id="lib-q" placeholder="ابحث بالكلمات… (يدعم العربية بأشكالها)" style="flex:1"><button class="btn primary" id="lib-add">${icon("plus")} ملاحظة</button></div>
      <div class="row mt" id="lib-f">${filters.map(([k, l], i) => `<button class="chip ${i ? "gray" : ""}" data-k="${k}" style="cursor:pointer;border:1px solid var(--line)">${l}</button>`).join("")}</div>
      <div class="list mt" id="lib-list"></div>
    </div>
    <div class="card" id="lib-preview"><div class="empty">${icon("book")}<br>اختر عنصرًا لعرضه</div></div></div>`));
  let kind = "";
  const q = $("#lib-q");
  if (arg && !arg.startsWith("#")) q.value = arg;
  async function load() {
    const items = await GET(`/items?limit=200&kind=${kind}&q=${encodeURIComponent(q.value.trim())}`);
    $("#lib-list").innerHTML = items.map(it => `<div class="li" data-id="${it.id}">${kindIcon(it.kind)}<div style="flex:1;min-width:0"><div class="t">${esc(it.title)}</div><div class="s">${esc(it.snippet || "").replace(/\[(.+?)\]/g, "<mark>$1</mark>")}</div></div><div class="meta">${kindName(it.kind)}<br>${fmtDate(it.updated)}</div></div>`).join("") || `<div class="empty">لا توجد نتائج</div>`;
    $$("#lib-list .li").forEach(el => el.onclick = () => show(+el.dataset.id));
  }
  async function show(id) {
    $$("#lib-list .li").forEach(el => el.classList.toggle("active", +el.dataset.id === id));
    const it = await GET("/items/" + id); const pv = $("#lib-preview");
    pv.innerHTML = `<div class="row"><input class="in" id="it-title" value="${esc(it.title)}" style="flex:1;font-weight:700"><span class="chip">${kindName(it.kind)}</span></div>
      <div class="row small mt"><span class="muted">درجة السرية:</span><select class="in" id="it-cls" style="width:150px;padding:5px 8px">${["", "عادي", "محدود", "سري", "سري للغاية"].map(c => `<option value="${c}" ${(it.classification || "") === c ? "selected" : ""}>${c || "غير محددة"}</option>`).join("")}</select>
        ${["سري", "سري للغاية"].includes(it.classification) ? `<span class="cls-badge">${esc(it.classification)} — لا يُرسل للذكاء الاصطناعي</span>` : ""}</div>
      <div class="row small muted mt">${esc(it.source)} · ${fmtDate(it.created)} ${it.size ? "· " + fmtSize(it.size) : ""} <span class="spacer"></span> الوسوم: <input class="in" id="it-tags" value="${esc(it.tags)}" style="width:200px;padding:5px 8px"></div>
      ${it.file ? fileCard(it.file, { preview: true }) : ""}
      <div class="row mt">
        <button class="btn soft" data-m="summary">${icon("bolt")} لخّص</button>
        <button class="btn soft" data-m="actions">المطلوب والإجراءات</button>
        <button class="btn soft" data-m="fields">استخراج البيانات</button>
        <button class="btn soft" data-m="reply">اقترح ردًا</button>
        <span class="spacer"></span>
        ${it.file && /\.(docx|doc|rtf|pdf)$/i.test(it.file.name) ? `<button class="btn" id="it-form" title="احفظه كنموذج يُعاد استخدامه بنفس الشكل">${icon("doc")} تحويل إلى نموذج</button>` : ""}
        <button class="btn" id="it-learn" title="أضفه لأمثلة التعلّم">${icon("star")} اعتماد كمثال</button>
        <button class="btn danger" id="it-del">${icon("trash")}</button>
      </div>
      <div id="it-ai" class="mt"></div>
      <h4 class="muted small">المحتوى النصي (قابل للتعديل)</h4>
      <textarea class="in preview" id="it-content" style="min-height:300px">${esc(it.content)}</textarea>
      <div class="row end mt"><button class="btn primary" id="it-save">${icon("check")} حفظ التعديلات</button></div>`;
    if (!it.content.trim() && /image|scan/.test(it.kind)) $("#it-ai").innerHTML = `<div class="small muted">لا يوجد نص مستخرج. تأكد من تثبيت حزمة التعرف على النص العربي من الإعدادات.</div>`;
    $("#it-cls").onchange = async e => { await PUT(`/items/${id}/classification`, { classification: e.target.value }); toast("حُدّثت درجة السرية", "ok"); show(id); };
    $("#it-save").onclick = e => busy(e.currentTarget, async () => { await PUT("/items/" + id, { title: $("#it-title").value, tags: $("#it-tags").value, content: $("#it-content").value }); toast("حُفظ", "ok"); load(); });
    if ($("#it-form")) $("#it-form").onclick = () => go("forms", "item:" + id);
    $("#it-del").onclick = async () => { if (confirm("حذف هذا العنصر من المكتبة؟")) { await DEL("/items/" + id); pv.innerHTML = `<div class="empty">حُذف</div>`; load(); } };
    $("#it-learn").onclick = () => modal("اعتماد كمثال للتعلّم", `<label class="f">الفئة<select class="in" id="lc">${["letter", "transaction", "circular", "memo", "minutes", "email", "chat"].map(c => `<option>${c}</option>`).join("")}</select></label><div class="row end mt"><button class="btn primary" id="lc-ok">اعتماد</button></div>`, b => {
      $("#lc-ok", b).onclick = async () => { await POST("/examples/import", { item_ids: [id], category: $("#lc", b).value }); closeModal(); toast("أُضيف إلى أمثلة التعلّم", "ok"); };
    });
    $$("[data-m]", pv).forEach(b => b.onclick = async () => {
      const box = $("#it-ai"); box.innerHTML = `<div class="preview"><span class="spin"></span></div>`; let acc = "";
      try { await stream(`/items/${id}/ask`, { mode: b.dataset.m }, { token: t => { acc += t.t; box.innerHTML = `<div class="preview bubble">${md(acc)}</div>`; } }); }
      catch (e) { box.innerHTML = `<div style="color:var(--danger)">${esc(e.message)}</div>`; }
      if (acc) { const r = h(`<div class="row mt"><button class="btn sm">${icon("word")} حفظ كـ Word</button><button class="btn sm">${icon("copy")} نسخ</button></div>`); box.append(r);
        r.children[0].onclick = e => busy(e.currentTarget, async () => box.append(h(fileCard(await POST("/export", { format: "docx", title: it.title + " - " + b.textContent.trim(), text: acc })))));
        r.children[1].onclick = () => navigator.clipboard.writeText(acc).then(() => toast("نُسخ", "ok")); }
    });
  }
  $$("#lib-f .chip").forEach(c => c.onclick = () => { kind = c.dataset.k; $$("#lib-f .chip").forEach(x => x.classList.toggle("gray", x !== c)); load(); });
  q.addEventListener("input", debounce(load, 250));
  $("#lib-add").onclick = () => modal("ملاحظة / معلومة جديدة", `<label class="f">العنوان<input class="in" id="n-t"></label><label class="f mt">المحتوى<textarea class="in" id="n-c" rows="8"></textarea></label><label class="f mt">الوسوم<input class="in" id="n-g" placeholder="مثال: عقود، موارد بشرية"></label><div class="row end mt"><button class="btn primary" id="n-ok">حفظ</button></div>`, b => {
    $("#n-ok", b).onclick = async () => { try { const r = await POST("/items", { title: $("#n-t", b).value, content: $("#n-c", b).value, tags: $("#n-g", b).value }); closeModal(); toast("حُفظت", "ok"); await load(); show(r.id); } catch (e) { toast(e.message, "err"); } };
  });
  await load();
  if (arg && arg.startsWith("#")) show(+arg.slice(1));
};

/* ------------------------------------------------------------ import & scan */
VIEWS.import = async view => {
  view.append(h(`<div><div class="grid g2">
    <div class="card"><h3>${icon("import")} رفع ملفات</h3>
      <div class="drop" id="drop">${icon("import")}<br><b>اسحب الملفات وأفلتها هنا</b><br><span class="small">أو انقر للاختيار — PDF، Word، PowerPoint، Excel، صور، نصوص</span></div>
      <input type="file" id="file-in" multiple hidden accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.csv,.txt,.md,.json,.html,.htm,.rtf,.png,.jpg,.jpeg,.bmp,.tif,.tiff,.gif,.webp">
      <div class="row mt"><button class="btn" id="pick-files">${icon("doc")} اختيار ملفات من الجهاز</button><button class="btn" id="pick-folder">${icon("folder")} استيراد مجلد كامل</button></div>
      <div id="up-log" class="mt small"></div></div>
    <div class="card"><h3>${icon("scan")} الماسح الضوئي والكاميرا</h3>
      <div class="row"><label class="f" style="flex:1">الجهاز<select class="in" id="sc-dev"><option value="scanner">ماسح ضوئي</option><option value="camera">كاميرا / جوال (WIA)</option><option value="any">أي جهاز متاح</option></select></label>
      <label class="f" style="flex:1">الألوان<select class="in" id="sc-col"><option value="color">ملون</option><option value="gray">رمادي</option><option value="bw">أبيض وأسود</option></select></label></div>
      <div class="row mt"><button class="btn primary" id="sc-go">${icon("scan")} مسح صفحة</button><span class="small muted">امسح عدة صفحات ثم احفظها كمستند واحد</span></div>
      <div class="thumbs mt" id="sc-pages"></div>
      <div class="row mt hidden" id="sc-finish"><input class="in" id="sc-title" placeholder="عنوان المستند (اختياري)" style="flex:1"><button class="btn primary" id="sc-save">${icon("check")} حفظ + التعرف على النص</button><button class="btn" id="sc-clear">مسح الصفحات</button></div>
      <div class="small muted mt" id="sc-devs"></div></div>
  </div>
  <div class="card mt"><h3>${icon("drive")} الأقراص والأجهزة المتصلة (قرص صلب، فلاشة USB، قرص خارجي، مجلدات الشبكة)</h3>
    <div class="row" id="drives"></div>
    <div class="row mt"><button class="btn sm" id="fs-up">↑ للأعلى</button><code id="fs-path" class="small" style="flex:1;direction:ltr;text-align:left"></code><label class="row small"><input type="checkbox" id="fs-rec" checked> يشمل المجلدات الفرعية</label><button class="btn primary sm" id="fs-import">${icon("import")} استيراد هذا المجلد</button><button class="btn sm" id="fs-import-sel">استيراد المحدد</button></div>
    <div class="list mt" id="fs-list" style="max-height:380px;overflow:auto"></div>
    <div id="jobs" class="mt"></div></div></div>`));

  const log = (html) => { $("#up-log").prepend(h(`<div>${html}</div>`)); };
  async function uploadFiles(files) {
    for (const f of files) {
      const line = h(`<div class="row"><span class="spin"></span> ${esc(f.name)}</div>`); $("#up-log").prepend(line);
      try {
        const r = await api("POST", `/import/upload?name=${encodeURIComponent(f.name)}`, undefined, f);
        line.innerHTML = r.duplicate ? `↺ ${esc(f.name)} <span class="muted">— موجود مسبقًا</span>` : `✔ ${esc(f.name)} <span class="muted">— ${r.chars} حرف ${r.ocr_error ? "· " + esc(r.ocr_error.split("\n")[0]) : ""}</span>`;
      } catch (e) { line.innerHTML = `✖ ${esc(f.name)} <span style="color:var(--danger)">${esc(e.message)}</span>`; }
    }
    refreshStatus();
  }
  const drop = $("#drop");
  drop.onclick = () => $("#file-in").click();
  $("#file-in").onchange = e => uploadFiles(e.target.files);
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => uploadFiles(e.dataTransfer.files));
  $("#pick-files").onclick = e => busy(e.currentTarget, async () => {
    const r = await POST("/import/pick", { folder: false }); if (r.cancelled) return;
    r.results.forEach(x => log(x.error ? `✖ <span style="color:var(--danger)">${esc(x.error)}</span>` : `✔ ${esc(x.title)} ${x.duplicate ? "(موجود مسبقًا)" : ""}`));
  });
  $("#pick-folder").onclick = e => busy(e.currentTarget, async () => { const r = await POST("/import/pick", { folder: true }); if (r.job) watchJob(r.job, r.path); });

  // scanner
  let pages = [];
  const renderPages = () => { $("#sc-pages").innerHTML = pages.map(p => `<img src="${esc(p.url)}" title="${esc(p.name)}">`).join(""); $("#sc-finish").classList.toggle("hidden", !pages.length); };
  $("#sc-go").onclick = e => { e.currentTarget.dataset.busy = "بانتظار الماسح…"; busy(e.currentTarget, async () => { const r = await POST("/scan", { device: $("#sc-dev").value, color: $("#sc-col").value }); pages.push(r); renderPages(); toast("تم مسح الصفحة " + pages.length, "ok"); }); };
  $("#sc-clear").onclick = () => { pages = []; renderPages(); };
  $("#sc-save").onclick = e => { e.currentTarget.dataset.busy = "يتعرف على النص…"; busy(e.currentTarget, async () => {
    const r = await POST("/scan/finish", { paths: pages.map(p => p.path), title: $("#sc-title").value });
    pages = []; renderPages(); toast(`حُفظ المستند (${r.chars} حرف)`, "ok");
    if (r.ocr_error) toast(r.ocr_error, "err");
    go("library", "#" + r.id);
  }); };
  GET("/scan/devices").then(d => { $("#sc-devs").textContent = d.length ? "الأجهزة المكتشفة: " + d.map(x => x.name).join("، ") : (state.status?.windows ? "لم يُكتشف ماسح بعد — وصّل الجهاز ثم اضغط «مسح صفحة»." : "المسح الضوئي متاح على ويندوز."); }).catch(() => {});

  // drives & file browser
  let cwd = "", selected = new Set();
  const drives = await GET("/drives");
  $("#drives").innerHTML = drives.map(d => `<button class="btn" data-p="${esc(d.path)}" title="${esc(d.type)}">${icon(d.removable ? "import" : (d.type.includes("مجلد") ? "folder" : "drive"))} ${esc(d.label || d.path)} <span class="muted small">${esc(d.path.length <= 4 ? d.path : "")} ${d.total ? fmtSize(d.free) + " متاح" : ""}</span></button>`).join("");
  $$("#drives [data-p]").forEach(b => b.onclick = () => browse(b.dataset.p));
  async function browse(p) {
    try {
      const r = await GET("/fs?path=" + encodeURIComponent(p)); cwd = r.path; selected.clear();
      $("#fs-path").textContent = r.path; $("#fs-up").dataset.p = r.parent;
      $("#fs-list").innerHTML = r.entries.map(e => `<div class="li" data-p="${esc(e.path)}" data-dir="${e.dir ? 1 : ""}">${e.dir ? `<div class="kind-ic" style="background:#d97706">${icon("folder")}</div>` : `<input type="checkbox" data-sel>${kindIcon(/\.(png|jpe?g|bmp|tiff?|gif|webp)$/i.test(e.name) ? "image" : "document")}`}<div style="flex:1;min-width:0"><div class="t">${esc(e.name)}</div></div><div class="meta">${e.dir ? "مجلد" : fmtSize(e.size)}</div></div>`).join("") || `<div class="empty">مجلد فارغ</div>`;
      $$("#fs-list .li").forEach(el => el.onclick = ev => {
        if (el.dataset.dir) return browse(el.dataset.p);
        const cb = $("[data-sel]", el); if (ev.target !== cb) cb.checked = !cb.checked;
        cb.checked ? selected.add(el.dataset.p) : selected.delete(el.dataset.p);
      });
    } catch (e) { toast(e.message, "err"); }
  }
  $("#fs-up").onclick = e => e.currentTarget.dataset.p && browse(e.currentTarget.dataset.p);
  $("#fs-import").onclick = async () => { if (!cwd) return toast("اختر قرصًا أو مجلدًا أولًا", "err"); try { const r = await POST("/import/folder", { path: cwd, recursive: $("#fs-rec").checked, source: "قرص/جهاز" }); watchJob(r.job, cwd); } catch (e) { toast(e.message, "err"); } };
  $("#fs-import-sel").onclick = e => busy(e.currentTarget, async () => {
    if (!selected.size) return toast("حدد ملفات من القائمة", "err");
    const r = await POST("/import/paths", { paths: [...selected], source: "قرص/جهاز" });
    toast(`تمت معالجة ${r.length} ملف`, "ok"); r.filter(x => x.error).forEach(x => toast(x.error, "err"));
  });
  function watchJob(id, path) {
    const box = h(`<div class="card mt"><div class="row"><b>استيراد: ${esc(path)}</b><span class="spacer"></span><button class="btn sm danger">إيقاف</button></div><div class="progress mt"><div style="width:0"></div></div><div class="small muted mt"></div></div>`);
    $("#jobs").prepend(box); $("button", box).onclick = () => POST(`/jobs/${id}/cancel`);
    const t = setInterval(async () => {
      let j; try { j = await GET("/jobs/" + id); } catch { return clearInterval(t); }
      $(".progress div", box).style.width = (j.total ? 100 * j.done / j.total : 5) + "%";
      $(".small", box).innerHTML = `${{ scanning: "يبحث عن الملفات…", importing: "يستورد…", done: "اكتمل ✔", cancelled: "أُوقف", error: "خطأ" }[j.status]} — ${j.done}/${j.total} · أُضيف ${j.added} · مكرر ${j.duplicates} · أخطاء ${j.errors.length} ${j.current ? "· " + esc(j.current) : ""}`;
      if (!["scanning", "importing"].includes(j.status)) { clearInterval(t); $("button", box).remove(); refreshStatus(); if (j.errors.length) box.append(h(`<details class="small mt"><summary>عرض الأخطاء</summary>${j.errors.map(esc).join("<br>")}</details>`)); }
    }, 1000);
  }
};

/* ------------------------------------------------------------ letters */
VIEWS.letters = async view => {
  view.append(h(`<div class="split">
    <div class="card"><div class="row"><h3 style="margin:0">${icon("letter")} القوالب</h3><span class="spacer"></span><button class="btn sm" id="tpl-new">${icon("plus")} قالب جديد</button></div>
      <div class="row mt" id="tpl-cat">${[["military", "الصياغات العسكرية"], ["civil", "المدنية والإدارية"], ["", "الكل"]].map(([k, l]) => `<button class="chip gray" data-c="${k}" style="cursor:pointer;border:1px solid var(--line)">${l}</button>`).join("")}</div>
      <div id="tpl-form" class="mt"></div>
      <div class="small muted mt">اختر قالبًا:</div>
      <div class="list mt" id="tpl-list" style="max-height:330px;overflow:auto;border:1px solid var(--line);border-radius:12px;padding:4px"></div></div>
    <div class="card"><div class="row"><h3 style="margin:0">المسودة</h3><span class="spacer"></span><span class="chip gray" id="ex-used"></span></div>
      <textarea class="in editor mt" id="letter-text" placeholder="ستظهر هنا صياغة الخطاب، ويمكنك تعديلها مباشرة."></textarea>
      <div id="l-verify" class="mt"></div>
      <div class="row mt"><input class="in" id="imp-in" placeholder="تعديل بتعليمات: مثال «اجعله أكثر رسمية وأضف شكرًا في الختام»" style="flex:1"><button class="btn soft" id="imp-go">${icon("bolt")} عدّل</button></div>
      <div class="row mt">${["أكثر رسمية", "أقصر وأوضح", "تدقيق لغوي وإملائي", "أضف صيغة ختام مناسبة"].map(s => `<button class="chip gray" data-imp="${s}" style="cursor:pointer;border:1px solid var(--line)">${s}</button>`).join("")}</div>
      <div class="grid g4 mt"><label class="f">رقم الخطاب<input class="in" id="l-ref"></label><label class="f">التاريخ<input class="in" id="l-date" placeholder="تلقائي"></label><label class="f">المرفقات<input class="in" id="l-att"></label>
        <label class="f">درجة السرية<select class="in" id="l-cls">${["عادي", "محدود", "سري", "سري للغاية"].map(c => `<option>${c}</option>`).join("")}</select></label></div>
      <div class="row mt"><button class="btn primary" id="l-save">${icon("word")} حفظ Word بترويسة رسمية</button><button class="btn" id="l-approve">${icon("star")} حفظ واعتماد كمثال</button><button class="btn" id="l-copy">${icon("copy")} نسخ</button></div>
      <div id="l-out" class="mt"></div></div></div>`));
  let templates = await GET("/templates"), current = null, lastInstruction = "";
  const ta = $("#letter-text");
  function renderList() {
    const shown = templates.filter(t => !catFilter || (catFilter === "military" ? t.category === "military" : t.category !== "military"));
    $$("#tpl-cat .chip").forEach(c => c.classList.toggle("gray", c.dataset.c !== catFilter));
    $("#tpl-list").innerHTML = shown.map(t => `<div class="li ${current && current.id === t.id ? "active" : ""}" data-id="${t.id}"><div style="flex:1;min-width:0"><div class="t">${esc(t.name)}</div><div class="s">${esc(t.description)}</div></div>${t.builtin ? "" : `<button class="icon-btn" data-edit style="width:30px;height:30px">✎</button>`}</div>`).join("");
    $$("#tpl-list .li").forEach(el => el.onclick = e => { const t = templates.find(x => x.id === +el.dataset.id); if (e.target.closest("[data-edit]")) return editTpl(t); pick(t); });
  }
  function pick(t) {
    current = t; renderList();
    $("#tpl-form").innerHTML = `<div class="card" style="background:var(--panel-2)"><b>${esc(t.name)}</b>
      ${t.doc_type && t.doc_type !== "letter" ? `<div class="small muted mt">${t.doc_type === "record" ? "محضر: تُضاف بيانات الفرد والتوقيعان تلقائيًا في ملف Word." : "يُضاف جدول بيانات الفرد تلقائيًا أعلى الخطاب."}</div>` : ""}
      <div class="grid g2 mt">${t.fields.map((f, i) => /الواقعة|نسخة إلى|مضمون|البنود|التفاصيل|المحاور|القرارات/.test(f)
        ? `<label class="f" style="grid-column:1/-1">${esc(f)}<textarea class="in" rows="2" data-field="${esc(f)}" style="min-height:56px"></textarea></label>`
        : `<label class="f">${esc(f)}<input class="in" data-field="${esc(f)}"></label>`).join("")}</div>
      <label class="f mt">تفاصيل وملاحظات إضافية<textarea class="in" id="l-notes" rows="3" placeholder="اكتب أي تفاصيل تريد تضمينها"></textarea></label>
      <div class="row mt"><label class="f" style="flex:1">النبرة<select class="in" id="l-tone"><option>رسمي</option><option>رسمي ودود</option><option>حازم</option><option>مختصر جدًا</option></select></label>
      <label class="f" style="flex:1">الطول<select class="in" id="l-len"><option>متوسط</option><option>قصير</option><option>مفصل</option></select></label></div>
      <button class="btn primary mt" id="l-gen" style="width:100%;justify-content:center">${icon("bolt")} صياغة الخطاب</button></div>`;
    $("#l-gen").onclick = generate;
    const pre = sessionStorage.getItem("aik3-letter-notes"); if (pre) { $("#l-notes").value = pre; sessionStorage.removeItem("aik3-letter-notes"); }
    if ((state.status || {}).voice !== false) $("#l-notes").after(micButton($("#l-notes"), { label: " إملاء الملاحظات", style: "margin-top:6px" }));
    // sensible defaults: today's Hijri date, weekday and the approver from settings
    const st = state.settings || {}, setF = (k, v) => { const el = $(`[data-field="${k}"]`); if (el && !el.value && v) el.value = v; };
    setF("التاريخ (هجري)", hijriToday().replace("هـ", "")); setF("اليوم", weekdayAr());
    setF("المعتمد (الرتبة)", st.signer_rank); setF("المعتمد (الاسم)", st.signer_name); setF("المعتمد (المنصب)", st.signer_title);
    if (!$("#l-date").value && st.correspondence_style === "military") $("#l-date").value = hijriToday();
  }
  let lastFields = {};
  async function generate() {
    const fields = {}; $$("[data-field]").forEach(i => fields[i.dataset.field] = i.value); lastFields = fields;
    ta.value = ""; $("#l-out").innerHTML = ""; const btn = $("#l-gen"); btn.disabled = true; btn.innerHTML = `<span class="spin"></span> يكتب…`;
    try {
      await stream("/letters/draft", { template_id: current.id, fields, notes: $("#l-notes").value, tone: $("#l-tone").value, length: $("#l-len").value }, {
        meta: m => { lastInstruction = m.instruction; $("#ex-used").textContent = m.examples ? `استعان بـ ${m.examples} مثال معتمد من أعمالك` : "لا توجد أمثلة معتمدة بعد — اعتمد الخطابات الجيدة ليتعلم أسلوبك"; },
        token: t => { ta.value += t.t; ta.scrollTop = ta.scrollHeight; },
        done: d => { if (d && d.text) ta.value = d.text; $("#l-verify").innerHTML = d && d.verify ? verifyBadge(d.verify) : ""; },
      });
    } catch (e) { toast(e.message, "err"); }
    btn.disabled = false; btn.innerHTML = `${icon("bolt")} صياغة الخطاب`;
  }
  async function improve(instruction) {
    if (!ta.value.trim()) return toast("لا يوجد نص لتعديله", "err");
    const src = ta.value; ta.value = ""; const btn = $("#imp-go"); btn.disabled = true;
    try { await stream("/text/improve", { text: src, instruction }, { token: t => { ta.value += t.t; } }); } catch (e) { ta.value = src; toast(e.message, "err"); }
    if (!ta.value.trim()) ta.value = src;
    btn.disabled = false;
  }
  $("#imp-go").onclick = () => improve($("#imp-in").value || "حسّن الصياغة");
  $$("[data-imp]").forEach(b => b.onclick = () => improve(b.dataset.imp));
  async function save(approve, btn) {
    if (!ta.value.trim()) return toast("لا يوجد نص", "err");
    await busy(btn, async () => {
      const title = (current ? current.name : "خطاب") + " - " + (($$("[data-field]")[1] || $$("[data-field]")[0] || {}).value || new Date().toLocaleDateString("ar-SA-u-nu-latn"));
      const r = await POST("/letters/save", { text: ta.value, title, template: current ? current.name : "عام", ref: $("#l-ref").value, date: $("#l-date").value, attachments: $("#l-att").value, classification: $("#l-cls").value, approve, instruction: lastInstruction, fields: lastFields, doc_type: current ? current.doc_type : "letter" });
      $("#l-out").innerHTML = fileCard(r.file); toast(approve ? "حُفظ واعتُمد — سيتعلم المساعد من هذا الخطاب" : "حُفظ الخطاب في المكتبة", "ok");
    });
  }
  $("#l-save").onclick = e => save(false, e.currentTarget);
  $("#l-approve").onclick = e => save(true, e.currentTarget);
  $("#l-copy").onclick = () => navigator.clipboard.writeText(ta.value).then(() => toast("نُسخ", "ok"));
  function editTpl(t = {}) {
    modal(t.id ? "تعديل قالب" : "قالب جديد", `<label class="f">اسم القالب<input class="in" id="t-n" value="${esc(t.name || "")}"></label>
      <label class="f mt">الوصف<input class="in" id="t-d" value="${esc(t.description || "")}"></label>
      <label class="f mt">الفئة<select class="in" id="t-c">${["letter", "military", "transaction", "circular", "memo", "minutes", "email"].map(c => `<option ${t.category === c ? "selected" : ""}>${c}</option>`).join("")}</select></label>
      <label class="f mt">تعليمات الصياغة (البنية والعبارات المطلوبة)<textarea class="in" id="t-b" rows="5">${esc(t.body || "")}</textarea></label>
      <label class="f mt">الحقول (حقل في كل سطر)<textarea class="in" id="t-f" rows="5">${esc((t.fields || []).join("\n"))}</textarea></label>
      <div class="row mt">${t.id ? `<button class="btn danger" id="t-del">${icon("trash")} حذف</button>` : ""}<span class="spacer"></span><button class="btn primary" id="t-ok">حفظ</button></div>`, b => {
      $("#t-ok", b).onclick = async () => { try { await POST("/templates", { id: t.id, name: $("#t-n", b).value, description: $("#t-d", b).value, category: $("#t-c", b).value, body: $("#t-b", b).value, fields: $("#t-f", b).value.split("\n") }); closeModal(); templates = await GET("/templates"); renderList(); toast("حُفظ القالب", "ok"); } catch (e) { toast(e.message, "err"); } };
      if (t.id) $("#t-del", b).onclick = async () => { await DEL("/templates/" + t.id); closeModal(); templates = await GET("/templates"); renderList(); };
    });
  }
  $("#tpl-new").onclick = () => editTpl();
  let catFilter = (state.settings || {}).correspondence_style === "military" ? "military" : "";
  $$("#tpl-cat .chip").forEach(c => c.onclick = () => { catFilter = c.dataset.c; renderList(); const first = templates.find(t => !catFilter || (catFilter === "military" ? t.category === "military" : t.category !== "military")); if (first) pick(first); });
  $("#l-cls").value = (state.settings || {}).classification || "عادي";
  renderList(); pick(templates.find(t => catFilter !== "military" || t.category === "military") || templates[0]);
};

/* ------------------------------------------------------------ data entry */
VIEWS.data = async view => {
  view.append(h(`<div class="split">
    <div class="card"><div class="row"><h3 style="margin:0">${icon("table")} الجداول</h3><span class="spacer"></span><button class="btn sm primary" id="ds-new">${icon("plus")} جدول جديد</button></div><div class="list mt" id="ds-list"></div>
      <div class="small muted mt">أنشئ جدولًا بالأعمدة التي تحتاجها (مثل: الاسم، رقم الهوية، الجوال، الجهة)، ثم الصق نصًا أو اختر مستندًا ممسوحًا ليستخرج المساعد السجلات. صحّح ما يلزم واحفظ مع «التعلّم» ليتقن الإدخال في المرات القادمة.</div></div>
    <div class="card" id="ds-main"><div class="empty">اختر جدولًا أو أنشئ جدولًا جديدًا</div></div></div>`));
  let datasets = [], ds = null, extracted = [], sourceText = "";
  async function loadList() {
    datasets = await GET("/datasets");
    $("#ds-list").innerHTML = datasets.map(d => `<div class="li ${ds && ds.id === d.id ? "active" : ""}" data-id="${d.id}"><div style="flex:1;min-width:0"><div class="t">${esc(d.name)}</div><div class="s">${esc(d.columns.join("، "))}</div></div><span class="chip">${d.n}</span></div>`).join("") || `<div class="empty small">لا توجد جداول</div>`;
    $$("#ds-list .li").forEach(el => el.onclick = () => open(+el.dataset.id));
  }
  function editDs(d = {}) {
    modal(d.id ? "تعديل الجدول" : "جدول بيانات جديد", `<label class="f">اسم الجدول<input class="in" id="d-n" value="${esc(d.name || "")}" placeholder="مثال: سجل المراجعين"></label>
      <div class="row mt small"><span class="muted">جاهز:</span>${[["كشف أفراد", "الرتبة، الرقم، الاسم، الوحدة"], ["كشف مرشحين / متدربين", "الرتبة، الرقم، الاسم، الوحدة، الدورة"], ["كشف قضايا", "الرتبة، الاسم، الرقم العسكري، الوحدة، التخصص، السجل، نوع القضية، الملاحظة، تاريخ الإجراء، تاريخ الواقعة"]].map(([n, c]) => `<button class="chip gray" data-preset="${esc(c)}" data-pn="${esc(n)}" style="cursor:pointer;border:1px solid var(--line)">${n}</button>`).join("")}</div>
      <label class="f mt">الأعمدة (افصل بفاصلة أو سطر)<textarea class="in" id="d-c" rows="4" placeholder="الاسم، رقم الهوية، رقم الجوال، الجهة، التاريخ">${esc((d.columns || []).join("، "))}</textarea></label>
      <label class="f mt">تعليمات خاصة للإدخال (اختياري)<textarea class="in" id="d-i" rows="3" placeholder="مثال: اكتب التواريخ بصيغة yyyy/mm/dd، الجوال يبدأ بـ 05">${esc(d.instructions || "")}</textarea></label>
      <div class="row mt">${d.id ? `<button class="btn danger" id="d-del">${icon("trash")} حذف الجدول</button>` : ""}<span class="spacer"></span><button class="btn primary" id="d-ok">حفظ</button></div>`, b => {
      $$("[data-preset]", b).forEach(x => x.onclick = () => { $("#d-c", b).value = x.dataset.preset; if (!$("#d-n", b).value) $("#d-n", b).value = x.dataset.pn; });
      $("#d-ok", b).onclick = async () => { try { const r = await POST("/datasets", { id: d.id, name: $("#d-n", b).value, columns: $("#d-c", b).value.split(/[,،\n]/), instructions: $("#d-i", b).value }); closeModal(); await loadList(); open(r.id); } catch (e) { toast(e.message, "err"); } };
      if (d.id) $("#d-del", b).onclick = async () => { if (confirm("حذف الجدول وكل سجلاته؟")) { await DEL("/datasets/" + d.id); closeModal(); ds = null; $("#ds-main").innerHTML = `<div class="empty">حُذف</div>`; loadList(); } };
    });
  }
  $("#ds-new").onclick = () => editDs();
  function gridHtml(rows, cols, withIds) {
    return `<div style="overflow:auto;max-height:420px"><table class="grid-t"><thead><tr><th>#</th>${cols.map(c => `<th>${esc(c)}</th>`).join("")}<th></th></tr></thead><tbody>${rows.map((r, i) => `<tr data-i="${i}" ${withIds ? `data-id="${r.id}"` : ""}><td class="muted small">${i + 1}</td>${cols.map(c => `<td><input data-c="${esc(c)}" value="${esc((withIds ? r.data : r)[c] || "")}"></td>`).join("")}<td><button class="icon-btn" data-rm style="width:28px;height:28px">${icon("trash")}</button></td></tr>`).join("")}</tbody></table></div>`;
  }
  async function open(id) {
    ds = await GET("/datasets/" + id); await loadList();
    const m = $("#ds-main");
    m.innerHTML = `<div class="row"><h3 style="margin:0">${esc(ds.name)}</h3><button class="btn sm" id="ds-edit">✎ تعديل</button><span class="spacer"></span><button class="btn sm" id="ds-doc">${icon("word")} كشف Word</button><button class="btn sm primary" id="ds-xls">${icon("xls")} تصدير Excel</button></div>
      <div class="row mt"><label class="btn sm soft">${icon("import")} استيراد الصفوف من ملف (Word / Excel / PDF) — فوري ودقيق<input type="file" id="ds-imp" hidden accept=".docx,.xlsx,.xlsm,.csv,.pdf"></label><span class="small muted" id="ds-imp-st"></span></div>
      <div class="tabs mt"><button class="active" data-t="ex">استخراج ذكي</button><button data-t="rows">السجلات المحفوظة (${ds.rows.length})</button><button data-t="manual">إدخال يدوي</button></div><div id="ds-tab"></div>`;
    $("#ds-edit").onclick = () => editDs(ds);
    $("#ds-imp").onchange = async e => {
      const f = e.target.files[0]; if (!f) return; $("#ds-imp-st").textContent = "يقرأ الجداول…";
      try { const r = await api("POST", `/datasets/${ds.id}/import_file?name=${encodeURIComponent(f.name)}`, undefined, f); toast(`أُضيف ${r.count} صف`, "ok"); $("#ds-imp-st").textContent = "طابق الأعمدة: " + Object.entries(r.mapped).map(([a, b]) => a === b ? a : `${a} ← ${b}`).join("، "); open(ds.id); }
      catch (er) { $("#ds-imp-st").textContent = ""; toast(er.message, "err"); }
    };
    $("#ds-xls").onclick = e => busy(e.currentTarget, async () => { const f = await POST(`/datasets/${ds.id}/export`); m.append(h(fileCard(f))); });
    $("#ds-doc").onclick = () => modal("كشف Word", `<label class="f">عنوان الكشف<input class="in" id="kd-t" value="${esc(ds.name)}"></label><label class="row small mt"><input type="checkbox" id="kd-i" checked> عمود «العدد» بالترقيم</label><p class="small muted">التوقيع أسفل الكشف يؤخذ من الإعدادات (الرتبة والاسم والمنصب).</p><div class="row end mt"><button class="btn primary" id="kd-ok">${icon("word")} إنشاء</button></div>`, b => {
      $("#kd-ok", b).onclick = e => busy(e.currentTarget, async () => { const f = await POST(`/datasets/${ds.id}/export_docx`, { title: $("#kd-t", b).value, index: $("#kd-i", b).checked }); closeModal(); m.append(h(fileCard(f))); });
    });
    $$(".tabs button", m).forEach(b => b.onclick = () => { $$(".tabs button", m).forEach(x => x.classList.toggle("active", x === b)); tab(b.dataset.t); });
    tab("ex");
  }
  async function tab(t) {
    const el = $("#ds-tab");
    if (t === "ex") {
      const docs = await GET("/items?limit=60");
      el.innerHTML = `<label class="f">الصق النص (رسالة، كشف، محضر، نص ممسوح…)<textarea class="in" id="ex-text" rows="6"></textarea></label>
        <div class="row mt"><span class="muted small">أو اختر مستندًا من المكتبة:</span><select class="in" id="ex-item" style="flex:1"><option value="">—</option>${docs.map(d => `<option value="${d.id}">${esc(d.title)} (${kindName(d.kind)})</option>`).join("")}</select><button class="btn primary" id="ex-go">${icon("bolt")} استخراج</button></div>
        <div id="ex-out" class="mt"></div>`;
      $("#ex-go").onclick = e => { e.currentTarget.dataset.busy = "يستخرج…"; busy(e.currentTarget, async () => {
        const r = await POST(`/datasets/${ds.id}/extract`, { text: $("#ex-text").value, item_id: $("#ex-item").value || null });
        extracted = r.rows; sourceText = r.source_text; renderExtract();
      }); };
    } else if (t === "rows") {
      el.innerHTML = ds.rows.length ? gridHtml(ds.rows, ds.columns, true) + `<div class="small muted mt">التعديل يُحفظ تلقائيًا عند الخروج من الخلية.</div>` : `<div class="empty">لا توجد سجلات بعد</div>`;
      $$("tr[data-id]", el).forEach(tr => {
        $$("input", tr).forEach(inp => inp.onchange = async () => { const data = {}; $$("input", tr).forEach(i => data[i.dataset.c] = i.value); await PUT("/rows/" + tr.dataset.id, { data }); toast("حُفظ", "ok"); });
        $("[data-rm]", tr).onclick = async () => { await DEL("/rows/" + tr.dataset.id); open(ds.id); };
      });
    } else {
      el.innerHTML = `<div class="grid g2">${ds.columns.map(c => `<label class="f">${esc(c)}<input class="in" data-c="${esc(c)}"></label>`).join("")}</div><div class="row end mt"><button class="btn primary" id="man-add">${icon("plus")} إضافة السجل</button></div>`;
      $("#man-add").onclick = async () => { const data = {}; $$("[data-c]", el).forEach(i => data[i.dataset.c] = i.value.trim()); if (!Object.values(data).some(Boolean)) return; await POST(`/datasets/${ds.id}/rows`, { rows: [data] }); $$("[data-c]", el).forEach(i => i.value = ""); toast("أُضيف السجل", "ok"); ds = await GET("/datasets/" + ds.id); loadList(); };
    }
  }
  function renderExtract() {
    const out = $("#ex-out");
    if (!extracted.length) { out.innerHTML = `<div class="empty">لم يُعثر على سجلات في النص.</div>`; return; }
    out.innerHTML = `<b>راجع السجلات وصحّحها قبل الحفظ (${extracted.length})</b>` + gridHtml(extracted, ds.columns, false) +
      `<div class="row mt"><label class="row small"><input type="checkbox" id="ex-learn" checked> تعلّم من تصحيحاتي (يحسّن دقة الإدخال القادم)</label><span class="spacer"></span><button class="btn primary" id="ex-save">${icon("check")} حفظ السجلات</button></div>`;
    $$("tr", out).forEach(tr => { if (tr.dataset.i === undefined) return; $$("input", tr).forEach(inp => inp.oninput = () => extracted[+tr.dataset.i][inp.dataset.c] = inp.value); const rm = $("[data-rm]", tr); if (rm) rm.onclick = () => { extracted.splice(+tr.dataset.i, 1); renderExtract(); }; });
    $("#ex-save").onclick = e => busy(e.currentTarget, async () => { await POST(`/datasets/${ds.id}/rows`, { rows: extracted, learn: $("#ex-learn").checked, source_text: sourceText, source_item: $("#ex-item").value || null }); toast(`حُفظ ${extracted.length} سجل`, "ok"); extracted = []; open(ds.id); });
  }
  await loadList();
  if (datasets.length) open(datasets[0].id);
};

/* ------------------------------------------------------------ documents studio */
VIEWS.docs = async (view, arg) => {
  view.append(h(`<div><div class="tabs"><button data-t="writer">${icon("word")} كاتب المستندات (Word)</button><button data-t="slides">${icon("ppt")} عرض تقديمي (PowerPoint)</button><button data-t="excel">${icon("xls")} جدول (Excel)</button><button data-t="outputs">${icon("folder")} الملفات المُنشأة</button></div><div id="doc-tab"></div></div>`));
  const tabs = $$(".tabs button", view);
  tabs.forEach(b => b.onclick = () => { tabs.forEach(x => x.classList.toggle("active", x === b)); T[b.dataset.t]($("#doc-tab")); });
  const T = {};
  T.writer = el => {
    el.innerHTML = `<div class="grid g2"><div class="card"><label class="f">ماذا تريد أن تكتب؟<textarea class="in" id="w-p" rows="4" placeholder="مثال: تقرير عن إنجازات الإدارة خلال الربع الثالث يتضمن مقدمة وإنجازات وتحديات وتوصيات"></textarea></label>
      <div class="row mt"><button class="btn primary" id="w-go">${icon("bolt")} اكتب المسودة</button></div>
      <label class="f mt">عنوان المستند<input class="in" id="w-t" placeholder="عنوان يظهر أعلى المستند"></label>
      <div class="small muted mt">التنسيق: # عنوان، ## عنوان فرعي، - بند، **غامق**، والجداول بصيغة | عمود | عمود |</div></div>
      <div class="card"><textarea class="in editor" id="w-text" placeholder="اكتب أو الصق النص هنا…"></textarea>
      <div class="row mt"><button class="btn primary" id="w-docx">${icon("word")} حفظ Word</button><button class="btn" id="w-pptx">${icon("ppt")} تحويل لعرض</button><button class="btn" id="w-xlsx">${icon("xls")} استخراج جدول Excel</button><button class="btn" id="w-letter">${icon("letter")} خطاب بترويسة</button></div><div id="w-out" class="mt"></div></div></div>`;
    const ta = $("#w-text");
    $("#w-go").onclick = async e => { const btn = e.currentTarget; btn.disabled = true; ta.value = ""; if (!$("#w-t").value) $("#w-t").value = $("#w-p").value.slice(0, 50);
      try { await stream("/docs/write", { prompt: $("#w-p").value }, { token: t => { ta.value += t.t; ta.scrollTop = ta.scrollHeight; } }); } catch (er) { toast(er.message, "err"); } btn.disabled = false; };
    const exp = (fmt) => e => busy(e.currentTarget, async () => { const f = await POST("/export", { format: fmt, title: $("#w-t").value || "مستند", text: ta.value }); $("#w-out").prepend(h(fileCard(f))); toast("تم إنشاء الملف", "ok"); });
    $("#w-docx").onclick = exp("docx"); $("#w-pptx").onclick = exp("pptx"); $("#w-xlsx").onclick = exp("xlsx"); $("#w-letter").onclick = exp("letter");
  };
  T.slides = el => {
    el.innerHTML = `<div class="grid g2"><div class="card"><label class="f">عنوان العرض<input class="in" id="s-t" placeholder="مثال: خطة التحول الرقمي 2027"></label>
      <label class="f mt">الموضوع أو المحتوى (نقاط، تقرير، أو فكرة)<textarea class="in" id="s-x" rows="9"></textarea></label>
      <div class="row mt"><label class="f">عدد الشرائح<input class="in" id="s-n" type="number" value="6" min="2" max="15" style="width:100px"></label>
      <label class="f">اللون الرئيسي<input type="color" class="swatch" id="s-c1" value="#1f4e79"></label><label class="f">اللون الثانوي<input type="color" class="swatch" id="s-c2" value="#2e8b9a"></label>
      <label class="row small" style="align-self:end"><input type="checkbox" id="s-ai" checked> صياغة بالذكاء الاصطناعي</label></div>
      <button class="btn primary mt" id="s-go">${icon("ppt")} إنشاء العرض</button></div>
      <div class="card"><h3>المعاينة</h3><div id="s-out"><div class="empty">ستظهر الشرائح هنا</div></div></div></div>`;
    $("#s-go").onclick = e => { e.currentTarget.dataset.busy = "يصمم الشرائح…"; busy(e.currentTarget, async () => {
      const r = await POST("/docs/slides", { title: $("#s-t").value, text: $("#s-x").value || $("#s-t").value, n: +$("#s-n").value, use_ai: $("#s-ai").checked, accent: $("#s-c1").value, accent2: $("#s-c2").value });
      $("#s-out").innerHTML = fileCard(r) + `<div class="mt">${r.deck.slides.map((s, i) => `<div class="card mt" style="padding:12px;border-inline-start:4px solid ${$("#s-c1").value}"><b>${i + 1}. ${esc(s.title)}</b><ul class="small">${(s.bullets || []).map(b => `<li>${esc(b)}</li>`).join("")}</ul></div>`).join("")}</div>`;
    }); };
  };
  T.excel = el => {
    let cols = ["العمود 1", "العمود 2", "العمود 3"], rows = [["", "", ""]];
    el.innerHTML = `<div class="card"><div class="row"><input class="in" id="x-t" placeholder="عنوان الجدول" style="flex:1"><button class="btn" id="x-addc">${icon("plus")} عمود</button><button class="btn" id="x-addr">${icon("plus")} صف</button><button class="btn primary" id="x-save">${icon("xls")} حفظ Excel</button></div>
      <details class="mt"><summary class="btn soft sm" style="display:inline-flex">${icon("bolt")} إنشاء الجدول من نص بالذكاء الاصطناعي</summary><textarea class="in mt" id="x-src" rows="4" placeholder="الصق نصًا أو صف الجدول المطلوب"></textarea><button class="btn primary mt" id="x-ai">استخراج الجدول</button></details>
      <div id="x-grid" class="mt"></div><div id="x-out" class="mt"></div></div>`;
    function render() {
      $("#x-grid").innerHTML = `<div style="overflow:auto"><table class="grid-t"><thead><tr>${cols.map((c, j) => `<th><input data-h="${j}" value="${esc(c)}" style="font-weight:700;color:var(--primary)"></th>`).join("")}</tr></thead><tbody>${rows.map((r, i) => `<tr>${cols.map((_, j) => `<td><input data-r="${i}" data-c="${j}" value="${esc(r[j] ?? "")}"></td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      $$("[data-h]", el).forEach(i => i.oninput = () => cols[+i.dataset.h] = i.value);
      $$("[data-r]", el).forEach(i => i.oninput = () => rows[+i.dataset.r][+i.dataset.c] = i.value);
    }
    $("#x-addc").onclick = () => { cols.push("عمود " + (cols.length + 1)); rows.forEach(r => r.push("")); render(); };
    $("#x-addr").onclick = () => { rows.push(cols.map(() => "")); render(); };
    $("#x-ai").onclick = e => busy(e.currentTarget, async () => { const r = await POST("/docs/table", { text: $("#x-src").value }); cols = r.columns; rows = r.rows.length ? r.rows : [cols.map(() => "")]; if (!$("#x-t").value) $("#x-t").value = r.title || ""; render(); });
    $("#x-save").onclick = e => busy(e.currentTarget, async () => { const f = await POST("/docs/table", { title: $("#x-t").value || "جدول", columns: cols, rows: rows.filter(r => r.some(v => String(v).trim())) }); $("#x-out").prepend(h(fileCard(f))); toast("تم إنشاء ملف Excel", "ok"); });
    render();
  };
  T.outputs = async el => {
    const outs = await GET("/outputs");
    el.innerHTML = `<div class="card"><div class="row"><span class="muted small">مجلد المخرجات: <code>${esc(state.status?.output_dir || "")}</code></span></div><div class="list mt">${outs.map(f => `<div class="li" data-path="${esc(f.path)}"><div class="kind-ic" style="background:#2e8b9a">${icon(extIcon(f.ext))}</div><div style="flex:1;min-width:0"><div class="t">${esc(f.name)}</div><div class="s">${fmtSize(f.size)} · ${fmtDate(f.mtime)}</div></div><button class="btn sm" data-rv>${icon("folder")}</button></div>`).join("") || `<div class="empty">لا توجد ملفات</div>`}</div></div>`;
    $$(".li[data-path]", el).forEach(li => li.onclick = e => POST(e.target.closest("[data-rv]") ? "/reveal" : "/open", { path: li.dataset.path }).catch(er => toast(er.message, "err")));
  };
  const start = { slides: "slides", excel: "excel", outputs: "outputs" }[arg] || "writer";
  tabs.find(b => b.dataset.t === start).click();
};

/* ------------------------------------------------------------ device index (فهرس الجهاز) */
VIEWS.device = async view => {
  view.append(h(`<div><div class="grid g2">
    <div class="card"><h3>${icon("folder")} المجلدات المتابَعة</h3>
      <p class="small muted">اختر مجلدات عملك فقط. يقرأ التطبيق مستنداتها (Word، PDF، Excel، PowerPoint، نصوص) ويفهم نوعها وتواريخها وأرقامها ودرجة سريتها، ويحدّثها تلقائيًا عند الإضافة أو التعديل. مجلدات النظام والبرامج مستبعدة دائمًا، ولا يخرج شيء من الجهاز.</p>
      <div class="list" id="dv-folders"></div>
      <div class="row mt"><button class="btn primary" id="dv-pick">${icon("plus")} اختيار مجلد</button><input class="in" id="dv-path" placeholder="أو اكتب المسار: D:\\المعاملات" style="flex:1;direction:ltr"><button class="btn" id="dv-add">إضافة</button></div>
      <div class="row mt small" id="dv-sugg"></div></div>
    <div class="card"><h3>${icon("bolt")} الحالة</h3><div id="dv-status"></div>
      <div class="progress mt hidden" id="dv-prog"><div style="width:30%"></div></div>
      <div class="row mt"><button class="btn primary" id="dv-scan">${icon("search")} فهرسة الآن</button><button class="btn hidden" id="dv-stop">إيقاف</button></div>
      <div class="grid g2 mt">
        <label class="row small"><input type="checkbox" id="dv-auto"> تحديث تلقائي كل <input class="in" type="number" id="dv-int" min="5" style="width:70px;padding:4px 6px"> دقيقة</label>
        <label class="row small"><input type="checkbox" id="dv-img"> الصور الممسوحة (تعرّف ضوئي — أبطأ)</label>
        <label class="row small">الحد الأقصى لحجم الملف <input class="in" type="number" id="dv-max" min="1" style="width:70px;padding:4px 6px"> م.ب</label></div></div></div>
    <div class="card mt"><div class="row"><h3 style="margin:0">${icon("book")} آخر ما فُهرس</h3><span class="spacer"></span><input class="in" id="dv-q" placeholder="ابحث في ملفات الجهاز…" style="width:300px"></div><div class="list mt" id="dv-recent"></div></div></div>`));
  let timer = null;
  async function load() {
    const st = await GET("/device/status"), cfg = st.settings;
    $("#dv-folders").innerHTML = cfg.folders.map(f => `<div class="li"><div class="kind-ic" style="background:#d97706">${icon("folder")}</div><div style="flex:1;direction:ltr;text-align:left" class="small">${esc(f)}</div><button class="icon-btn" data-rm="${esc(f)}" style="width:30px;height:30px">${icon("trash")}</button></div>`).join("") || `<div class="empty small">لم تُضف مجلدات بعد</div>`;
    $$("[data-rm]", view).forEach(b => b.onclick = async () => { await POST("/device/folders", { remove: b.dataset.rm }); load(); });
    $("#dv-sugg").innerHTML = st.suggested.filter(x => !cfg.folders.includes(x.path)).map(x => `<button class="chip gray" data-sg="${esc(x.path)}" style="cursor:pointer;border:1px solid var(--line)">+ ${esc(x.label)}</button>`).join("");
    $$("[data-sg]", view).forEach(b => b.onclick = async () => { try { await POST("/device/folders", { add: b.dataset.sg }); load(); } catch (e) { toast(e.message, "err"); } });
    $("#dv-auto").checked = cfg.auto; $("#dv-int").value = cfg.interval; $("#dv-img").checked = cfg.images; $("#dv-max").value = cfg.max_mb;
    const types = Object.entries(st.by_type).map(([k, v]) => `<span class="chip">${esc(k)}: ${v}</span>`).join(" ");
    $("#dv-status").innerHTML = `<div class="stat"><div class="ic-wrap">${icon("drive")}</div><div><div class="num">${st.total}</div><div class="muted small">مستند مفهرس من الجهاز</div></div></div>
      <div class="row mt">${types || `<span class="small muted">لا شيء بعد</span>`}</div>
      <div class="small mt">${st.classified ? `<span class="cls-badge">${st.classified} مستند سري — لا يُرسل للذكاء الاصطناعي</span> ` : ""}${st.error_files ? `<span class="muted">· ${st.error_files} ملف تعذّرت قراءته</span>` : ""}</div>
      <div class="small muted mt">${st.running ? `<span class="spin"></span> ${esc(st.phase)} — فُحص ${st.scanned} · جديد ${st.added} · محدّث ${st.updated} ${st.current ? "· " + esc(st.current) : ""}` : st.last_scan ? "آخر فهرسة: " + fmtDate(st.last_scan) + (st.finished ? ` — جديد ${st.added} · محدّث ${st.updated} · محذوف ${st.removed}` : "") : "لم تتم فهرسة بعد"}</div>
      ${st.last_error ? `<div class="small mt" style="color:var(--danger)">${esc(st.last_error)}</div>` : ""}`;
    $("#dv-prog").classList.toggle("hidden", !st.running); $("#dv-stop").classList.toggle("hidden", !st.running); $("#dv-scan").disabled = st.running;
    clearTimeout(timer); if (st.running && state.page === "device") timer = setTimeout(() => { load(); loadRecent(); }, 1500);
  }
  async function loadRecent() {
    const q = $("#dv-q").value.trim();
    const rows = q ? (await GET(`/items?kind=device&limit=60&q=${encodeURIComponent(q)}`)).map(x => ({ title: x.title, path: x.file_path, doc_type: x.category, item_id: x.id, snippet: x.snippet, classification: "" }))
      : await GET("/device/recent?limit=60");
    $("#dv-recent").innerHTML = rows.map(r => `<div class="li" data-id="${r.item_id || ""}">${kindIcon("device")}<div style="flex:1;min-width:0"><div class="t">${esc(r.title || (r.path || "").split(/[\\/]/).pop())} ${["سري", "سري للغاية"].includes(r.classification) ? `<span class="cls-badge">${esc(r.classification)}</span>` : ""}</div><div class="s" style="direction:ltr;text-align:right">${r.snippet ? esc(r.snippet).replace(/\[(.+?)\]/g, "<mark>$1</mark>") : esc(r.path || "")}</div></div><div class="meta">${esc(r.doc_type || "")}${r.status === "error" ? `<br><span style="color:var(--danger)" title="${esc(r.error)}">تعذّرت القراءة</span>` : ""}</div></div>`).join("") || `<div class="empty small">لا شيء بعد</div>`;
    $$("#dv-recent .li[data-id]").forEach(el => el.dataset.id && (el.onclick = () => go("library", "#" + el.dataset.id)));
  }
  const saveCfg = async () => { await POST("/settings", { device_auto: $("#dv-auto").checked, device_interval_min: Math.max(5, +$("#dv-int").value || 30), device_images: $("#dv-img").checked, device_max_mb: Math.max(1, +$("#dv-max").value || 50) }); toast("حُفظت إعدادات الفهرسة", "ok"); };
  ["#dv-auto", "#dv-int", "#dv-img", "#dv-max"].forEach(id => $(id).onchange = saveCfg);
  $("#dv-pick").onclick = e => busy(e.currentTarget, async () => { const r = await POST("/device/folders", { pick: true }); if (!r.cancelled) load(); });
  $("#dv-add").onclick = async () => { try { await POST("/device/folders", { add: $("#dv-path").value.trim() }); $("#dv-path").value = ""; load(); } catch (e) { toast(e.message, "err"); } };
  $("#dv-scan").onclick = async () => { await POST("/device/scan"); load(); };
  $("#dv-stop").onclick = async () => { await POST("/device/cancel"); load(); };
  $("#dv-q").addEventListener("input", debounce(loadRecent, 300));
  await load(); await loadRecent();
};

/* ------------------------------------------------------------ security (الأمان والسرية) */
VIEWS.security = async view => {
  const [st, s, pats] = await Promise.all([GET("/status"), GET("/settings"), GET("/security/patterns")]);
  view.append(h(`<div><div class="grid g2">
    <div class="card"><h3>${icon("lock")} قفل التطبيق</h3>
      <p class="small muted">${st.has_pin ? "القفل مفعّل: يُطلب الرمز عند فتح التطبيق وبعد مدة عدم الاستخدام." : "عيّن رمزًا رقميًا (4–12 رقمًا) ليُطلب عند فتح التطبيق."}</p>
      <div class="grid g2">${st.has_pin ? `<label class="f">الرمز الحالي<input class="in" type="password" inputmode="numeric" id="pn-old"></label>` : ""}<label class="f">${st.has_pin ? "رمز جديد" : "الرمز"}<input class="in" type="password" inputmode="numeric" id="pn-new"></label></div>
      <div class="row mt"><button class="btn primary" id="pn-set">${icon("check")} ${st.has_pin ? "تغيير الرمز" : "تفعيل القفل"}</button>${st.has_pin ? `<button class="btn" id="pn-lock">${icon("lock")} اقفل الآن</button><button class="btn danger" id="pn-rm">إلغاء القفل</button>` : ""}</div>
      <label class="f mt">القفل التلقائي بعد عدم الاستخدام<select class="in" id="pn-auto">${[[0, "معطّل"], [5, "5 دقائق"], [10, "10 دقائق"], [15, "15 دقيقة"], [30, "30 دقيقة"], [60, "ساعة"]].map(([v, l]) => `<option value="${v}" ${+s.auto_lock_min === v ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
    <div class="card"><h3>${icon("shield")} الدقة والوثائق السرية</h3>
      <label class="row small"><input type="checkbox" id="sc-strict" ${s.strict_mode !== false ? "checked" : ""}> <b>المرجع الصارم افتراضيًا</b> — يجيب من ملفاتك فقط ويذكر المصدر، ويقول «لم أجد» بدل التخمين</label>
      <label class="row small mt"><input type="checkbox" id="sc-cls" ${s.allow_classified_ai ? "checked" : ""}> السماح للذكاء الاصطناعي بقراءة الوثائق المصنفة «سري» و«سري للغاية»</label>
      <p class="small muted">الوثائق المصنفة سرية تبقى في المكتبة وتظهر في البحث، لكنها لا تُستخدم كمراجع للإجابات ما لم تسمح بذلك. التصنيف يُقرأ تلقائيًا من رأس المستند، ويمكن تغييره من المكتبة.</p>
      <p class="small">كل الإجابات والخطابات تمر على <b>المدقق الآلي</b>: أي رقم أو تاريخ غير موجود في المصادر أو في بياناتك يظهر لك بتنبيه أصفر، وأي بيان أدخلته ولم يظهر في الخطاب يُنبَّه عليه.</p></div></div>
    <div class="card mt" id="users-card"></div>
    <div class="grid g2 mt">
    <div class="card"><h3>${icon("shield")} العزل عن الشبكة</h3>
      <div id="net-st" class="small"></div>
      <label class="f mt">السياسة<select class="in" id="net-pol"><option value="block">إيقاف التطبيق نهائيًا عند اتصال الجهاز بأي شبكة (موصى به)</option><option value="allow">السماح بالعمل مع الاتصال (غير موصى به)</option></select></label>
      <p class="small muted">تغيير السياسة يتطلب رمز القفل، ويُسجَّل في سجل العمليات. التطبيق لا يتصل بالإنترنت في كل الأحوال، وجدار ويندوز يمنع محركاته من الاتصال.</p></div>
    <div class="card"><h3>${icon("lock")} تشفير بيانات التطبيق</h3><div id="enc-st" class="small"></div>
      <p class="small muted">يشفّر مجلد البيانات والملفات المُنشأة بتشفير نظام ملفات ويندوز (EFS) المرتبط بحسابك: لا يستطيع غيرك فتحها حتى لو نُسخ القرص. متاح في ويندوز Pro/Enterprise على أقراص NTFS، ويُطبَّق عند إعادة التشغيل. <b>تنبيه:</b> احتفظ بنسخة احتياطية محمية بكلمة مرور؛ فقدان حساب ويندوز يعني فقدان الوصول للبيانات المشفرة.</p>
      <div class="row mt"><button class="btn primary" id="enc-on">${icon("lock")} تشفير البيانات</button><button class="btn" id="enc-off">إلغاء التشفير</button></div></div></div>
    <div class="card mt"><h3>${icon("eye")} إخفاء البيانات الحساسة قبل المشاركة</h3>
      <div class="row">${Object.entries(pats).map(([k, l]) => `<label class="row small"><input type="checkbox" data-pk="${k}" ${k !== "military_no" ? "checked" : ""}> ${esc(l)}</label>`).join("")}</div>
      <div class="grid g2 mt"><div><textarea class="in" id="rd-in" rows="7" placeholder="الصق نصًا…"></textarea><div class="row mt"><button class="btn primary" id="rd-go">${icon("eye")} إخفاء في النص</button>
        <label class="btn">${icon("word")} إخفاء في ملف Word<input type="file" id="rd-file" hidden accept=".docx"></label></div></div>
        <div><textarea class="in" id="rd-out" rows="7" readonly placeholder="النتيجة"></textarea><div id="rd-res" class="small mt"></div></div></div></div>
    <div class="card mt"><div class="row"><h3 style="margin:0">${icon("book")} سجل العمليات</h3><span class="spacer"></span><input class="in" id="au-q" placeholder="بحث في السجل…" style="width:260px"></div>
      <div style="max-height:420px;overflow:auto" class="mt"><table class="grid-t"><thead><tr><th>الوقت</th><th>المستخدم</th><th>العملية</th><th>التفاصيل</th></tr></thead><tbody id="au-body"></tbody></table></div></div></div>`));
  $("#pn-set").onclick = e => busy(e.currentTarget, async () => { await POST("/security/pin", { pin: $("#pn-new").value, old_pin: $("#pn-old") ? $("#pn-old").value : "" }); toast("حُفظ رمز القفل", "ok"); route(); });
  if ($("#pn-lock")) $("#pn-lock").onclick = async () => { await POST("/lock"); showLock(); };
  if ($("#pn-rm")) $("#pn-rm").onclick = () => modal("إلغاء القفل", `<label class="f">الرمز الحالي<input class="in" type="password" id="rm-p"></label><div class="row end mt"><button class="btn danger" id="rm-ok">إلغاء القفل</button></div>`, b => {
    $("#rm-ok", b).onclick = async () => { try { await api("DELETE", "/security/pin", { pin: $("#rm-p", b).value }); closeModal(); toast("أُلغي القفل", "ok"); route(); } catch (er) { toast(er.message, "err"); } };
  });
  const setS = async (k, v) => { state.settings = await POST("/settings", { [k]: v }); toast("حُفظ", "ok"); };
  $("#pn-auto").onchange = e => setS("auto_lock_min", +e.target.value);
  // ---- users and roles (administrator only)
  const uc = $("#users-card");
  const roleOpts = cur => [["admin", "مسؤول — كل الصلاحيات"], ["editor", "محرر — إنشاء وتعديل دون إعدادات الأمان"], ["viewer", "اطلاع فقط — قراءة وبحث ومحادثة"]].map(([v, l]) => `<option value="${v}" ${v === cur ? "selected" : ""}>${l}</option>`).join("");
  const loadUsers = async () => {
    if (!st.has_pin) { uc.innerHTML = `<h3>${icon("users")} المستخدمون والصلاحيات</h3><p class="small muted">فعّل القفل أولًا (أعلاه)؛ يصبح صاحب الرمز الأول «المسؤول»، ثم يمكنه إضافة مستخدمين بصلاحيات مختلفة، ولكل مستخدم رمزه، وتُسجَّل عملياته باسمه في سجل العمليات.</p>`; return; }
    if (st.role !== "admin") { uc.innerHTML = `<h3>${icon("users")} المستخدمون والصلاحيات</h3><p class="small">أنت مسجّل باسم <b>${esc(st.user ? st.user.name : "")}</b>. إدارة المستخدمين متاحة للمسؤول فقط، ويمكنك تغيير رمزك من بطاقة القفل.</p>`; return; }
    const r = await GET("/users");
    uc.innerHTML = `<h3>${icon("users")} المستخدمون والصلاحيات</h3>
      <table class="grid-t"><thead><tr><th>الاسم</th><th>الصلاحية</th><th>الحالة</th><th>آخر دخول</th><th></th></tr></thead><tbody>${r.users.map(u => `<tr data-u="${u.id}">
        <td><b>${esc(u.name)}</b>${st.user && st.user.id === u.id ? ` <span class="role-tag">أنت</span>` : ""}</td>
        <td><select class="in" data-role style="min-width:150px">${roleOpts(u.role)}</select></td>
        <td><label class="row small"><input type="checkbox" data-active ${u.active ? "checked" : ""}> مفعّل</label></td>
        <td class="small muted">${u.last_login ? new Date(u.last_login * 1000).toLocaleString("ar-SA-u-nu-latn") : "—"}</td>
        <td><div class="row"><button class="btn sm" data-pin>تغيير الرمز</button>${st.user && st.user.id === u.id ? "" : `<button class="btn sm danger" data-del>حذف</button>`}</div></td></tr>`).join("")}</tbody></table>
      <div class="grid g3 mt"><label class="f">اسم المستخدم<input class="in" id="nu-name" maxlength="60"></label>
        <label class="f">الصلاحية<select class="in" id="nu-role">${roleOpts("editor")}</select></label>
        <label class="f">رمز الدخول (4–12 رقمًا)<input class="in" id="nu-pin" type="password" inputmode="numeric"></label></div>
      <div class="row mt"><button class="btn primary" id="nu-add">${icon("plus")} إضافة مستخدم</button><span class="small muted">لكل مستخدم رمزه؛ تبديل المستخدم من الاسم أعلى الشاشة.</span></div>`;
    $("#nu-add", uc).onclick = e => busy(e.currentTarget, async () => { await POST("/users", { name: $("#nu-name", uc).value, role: $("#nu-role", uc).value, pin: $("#nu-pin", uc).value }); toast("أُضيف المستخدم", "ok"); loadUsers(); });
    $$("[data-u]", uc).forEach(tr => {
      const id = +tr.dataset.u, put = async d => { try { await api("PUT", `/users/${id}`, d); toast("حُفظ", "ok"); } catch (er) { toast(er.message, "err"); } loadUsers(); };
      $("[data-role]", tr).onchange = e => put({ role: e.target.value });
      $("[data-active]", tr).onchange = e => put({ active: e.target.checked });
      $("[data-pin]", tr).onclick = () => modal("رمز دخول جديد", `<label class="f">الرمز الجديد (4–12 رقمًا)<input class="in" type="password" inputmode="numeric" id="up-p"></label><div class="row end mt"><button class="btn primary" id="up-ok">حفظ</button></div>`, b => { $("#up-ok", b).onclick = () => { const v = $("#up-p", b).value; closeModal(); put({ pin: v }); }; });
      const del = $("[data-del]", tr);
      if (del) del.onclick = async () => { if (!confirm("حذف هذا المستخدم؟ تبقى عملياته في السجل.")) return; try { await api("DELETE", `/users/${id}`); toast("حُذف", "ok"); } catch (er) { toast(er.message, "err"); } loadUsers(); };
    });
  };
  loadUsers();
  $("#sc-strict").onchange = e => setS("strict_mode", e.target.checked);
  $("#sc-cls").onchange = e => setS("allow_classified_ai", e.target.checked);
  const kinds = () => $$("[data-pk]").filter(x => x.checked).map(x => x.dataset.pk).join(",");
  const showCounts = c => Object.entries(c).map(([k, n]) => `${esc(pats[k] || k)}: ${n}`).join(" · ") || "لم يُعثر على بيانات حساسة";
  $("#rd-go").onclick = async () => { const r = await POST(`/security/redact?kinds=${kinds()}`, { text: $("#rd-in").value }); $("#rd-out").value = r.text; $("#rd-res").textContent = showCounts(r.counts); };
  $("#rd-file").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { const r = await api("POST", `/security/redact?kinds=${kinds()}&name=${encodeURIComponent(f.name)}`, undefined, f); $("#rd-res").innerHTML = showCounts(r.counts) + fileCard(r.file); } catch (er) { toast(er.message, "err"); } e.target.value = ""; };
  async function loadAudit() {
    const rows = await GET(`/security/audit?limit=400&q=${encodeURIComponent($("#au-q").value.trim())}`);
    $("#au-body").innerHTML = rows.map(r => `<tr><td class="small" style="white-space:nowrap">${fmtDate(r.ts)}</td><td class="small">${esc(r.user || "—")}</td><td><b>${esc(r.action)}</b></td><td class="small">${esc(r.detail)}</td></tr>`).join("") || `<tr><td colspan="4" class="empty small">لا توجد عمليات</td></tr>`;
  }
  $("#au-q").addEventListener("input", debounce(loadAudit, 300));
  loadAudit();
  // ---- network isolation policy
  const askPin = (title, fn) => st.has_pin
    ? modal(title, `<label class="f">رمز القفل<input class="in" type="password" inputmode="numeric" id="np-pin"></label><div class="row end mt"><button class="btn primary" id="np-ok">تأكيد</button></div>`, b => { $("#np-ok", b).onclick = async () => { try { await fn($("#np-pin", b).value); closeModal(); } catch (er) { toast(er.message, "err"); } }; })
    : fn("").catch(er => toast(er.message, "err"));
  const showNet = n => {
    $("#net-pol").value = n.policy;
    $("#net-st").innerHTML = (n.connected ? `<span style="color:var(--danger)">● الجهاز متصل بشبكة الآن</span>` : `<span style="color:#15803d">● الجهاز غير متصل بأي شبكة</span>`) + (n.forced ? " — (السماح مفروض بمتغير بيئة للاختبار)" : "");
  };
  showNet((await GET("/network/status")));
  $("#net-pol").onchange = e => { const v = e.target.value; showNet({ ...(st.network || {}), policy: v === "block" ? "allow" : "block" });
    askPin("تغيير سياسة الشبكة", async pin => { const n = await POST("/network/policy", { policy: v, pin }); showNet(n); toast("حُفظت سياسة الشبكة", "ok"); }); };
  // ---- EFS encryption
  const showEnc = e => { $("#enc-st").innerHTML = !e.supported ? "متاح على ويندوز فقط." : (e.encrypted ? `<b style="color:#15803d">✔ بيانات التطبيق مشفّرة</b>` : `<b>غير مشفّرة</b>`)
    + (e.pending ? `<br><span class="chip">بانتظار إعادة التشغيل: ${e.pending === "on" ? "تشفير" : "إلغاء التشفير"}</span>` : "")
    + (e.last && e.last.errors && e.last.errors.length ? `<br><span style="color:var(--danger)">${esc(e.last.errors.join(" | "))}</span>` : ""); };
  showEnc(await GET("/security/encryption"));
  const setEnc = on => askPin(on ? "تشفير البيانات" : "إلغاء التشفير", async pin => { const r = await POST("/security/encryption", { enable: on, pin }); showEnc(r); toast(r.message, "ok"); });
  $("#enc-on").onclick = () => setEnc(true);
  $("#enc-off").onclick = () => { if (confirm("إلغاء تشفير بيانات التطبيق؟")) setEnc(false); };
};

/* ------------------------------------------------------------ forms (النماذج) */
VIEWS.forms = async (view, arg) => {
  view.append(h(`<div class="split" style="grid-template-columns:minmax(280px,340px) 1fr">
    <div class="card" style="position:sticky;top:0">
      <div class="row"><h3 style="margin:0">${icon("doc")} نماذجي</h3></div>
      <label class="drop mt" id="fm-drop" style="display:block">${icon("import")}<br><b>أدرج معاملة قديمة</b><br><span class="small">Word ‏(docx / doc) أو PDF أو صورة ممسوحة</span>
        <input type="file" id="fm-file" hidden accept=".docx,.doc,.rtf,.pdf,.png,.jpg,.jpeg,.tif,.tiff,.bmp"></label>
      <label class="row small mt"><input type="checkbox" id="fm-ai"> تحليل إضافي بالذكاء الاصطناعي (أبطأ)</label>
      <div class="small muted mt" id="fm-word"></div>
      <div class="list mt" id="fm-list"></div></div>
    <div id="fm-main"><div class="card empty">${icon("doc")}<br><b>كيف تعمل النماذج؟</b>
      <ol class="small" style="text-align:right;line-height:2;max-width:560px;margin:10px auto">
        <li>أدرج معاملة قديمة (خطاب، محضر، كشف…). يُحفظ الملف الأصلي بتنسيقه كما هو.</li>
        <li>يكتشف التطبيق الأجزاء المتغيرة تلقائيًا (الاسم، الرقم، الرتبة، الوحدة، التواريخ، أرقام المراجع، صفوف الجداول) فتراجعها وتعتمدها.</li>
        <li>عند كل معاملة جديدة: اكتب القيم أو الصق نصًا/ارفع ملفًا ليستخرجها تلقائيًا، ثم «إنشاء» — يخرج Word بنفس الشكل حرفيًا.</li></ol></div></div></div>`));
  let review = null, form = null;
  const kindName = { label: "حقل معنون", date: "تاريخ", number: "رقم مرجع", day: "يوم", count: "عدد", duration: "مدة", ai: "ذكاء اصطناعي", manual: "يدوي" };
  async function loadList() {
    const r = await GET("/forms");
    $("#fm-word").innerHTML = r.word ? "✔ Microsoft Word متاح: تُقبل ملفات doc وPDF ويمكن الإخراج PDF." : "لإدراج ملفات ‎.doc‎ وPDF بشكلها الكامل يلزم Microsoft Word على الجهاز. ملفات ‎.docx‎ تعمل دائمًا.";
    state.wordAvailable = r.word;
    $("#fm-list").innerHTML = r.forms.map(f => `<div class="li ${form && form.id === f.id ? "active" : ""}" data-id="${f.id}"><div style="flex:1;min-width:0"><div class="t">${esc(f.name)}</div><div class="s">${f.nfields} حقل${f.ntables ? ` · ${f.ntables} جدول` : ""} · استُخدم ${f.uses}×</div></div></div>`).join("") || `<div class="empty small">لا توجد نماذج بعد</div>`;
    $$("#fm-list .li").forEach(el => el.onclick = () => openForm(+el.dataset.id));
  }
  async function upload(file) {
    const m = $("#fm-main");
    m.innerHTML = `<div class="card empty"><span class="spin"></span><br>يحلل «${esc(file.name)}»…</div>`;
    try {
      review = await api("POST", `/forms/analyze?name=${encodeURIComponent(file.name)}&ai=${$("#fm-ai").checked ? 1 : 0}`, undefined, file);
      review.category = "letter"; renderReview();
    } catch (e) { m.innerHTML = `<div class="card empty" style="color:var(--danger)">${esc(e.message)}</div>`; }
  }
  $("#fm-file").onchange = e => { if (e.target.files[0]) upload(e.target.files[0]); e.target.value = ""; };
  const drop = $("#fm-drop");
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", e => { if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]); });

  function highlight(text, fields) {
    let out = esc(text);
    [...fields].filter(f => f.keep !== false).sort((a, b) => b.value.length - a.value.length).forEach(f => {
      const v = esc(f.value); if (v) out = out.split(v).join(`<mark title="${esc(f.label)}">${v}</mark>`);
    });
    return out;
  }
  function renderReview(editing) {
    const r = review, m = $("#fm-main");
    m.innerHTML = `<div class="card"><div class="row"><h3 style="margin:0">${icon("check")} مراجعة الحقول المتغيرة</h3><span class="spacer"></span><span class="chip gray">${r.source === "docx" ? "Word — الشكل محفوظ كما هو" : r.source === "word" ? "حُوّل عبر Word — الشكل محفوظ" : "نص — تنسيق تقريبي"}</span></div>
      ${r.note ? `<div class="small mt" style="color:var(--danger)">${esc(r.note)}</div>` : ""}
      <div class="grid g2 mt"><label class="f">اسم النموذج<input class="in" id="rv-name" value="${esc(r.name || "")}"></label>
        <label class="f">النوع<select class="in" id="rv-cat">${[["letter", "خطاب"], ["record", "محضر"], ["list", "كشف"], ["form", "نموذج / استمارة"], ["other", "أخرى"]].map(([k, l]) => `<option value="${k}" ${r.category === k ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <p class="small muted">الأجزاء المظللة ستتغير في كل معاملة جديدة، وكل ما عداها يبقى كما هو حرفيًا. ألغِ تحديد ما لا تريد تغييره، وعدّل أسماء الحقول بما يناسبك.</p>
      <div class="preview" style="max-height:260px">${highlight(r.text, r.fields)}</div>
      <table class="grid-t mt"><thead><tr><th style="width:40px">✔</th><th>اسم الحقل</th><th>القيمة في المعاملة القديمة</th><th>النوع</th><th>مرات</th></tr></thead><tbody>
      ${r.fields.map((f, i) => `<tr data-i="${i}"><td><input type="checkbox" data-k ${f.keep !== false ? "checked" : ""}></td><td><input data-l value="${esc(f.label)}"></td><td class="small">${esc(f.value)}</td><td><span class="chip gray">${kindName[f.kind] || f.kind}</span></td><td class="small">${f.count ?? ""}</td></tr>`).join("") || `<tr><td colspan="5" class="empty small">لم تُكتشف حقول تلقائيًا — أضفها يدويًا بالأسفل</td></tr>`}</tbody></table>
      <div class="row mt"><input class="in" id="rv-val" placeholder="انسخ نصًا من المعاملة ليصبح حقلًا متغيرًا" style="flex:2"><input class="in" id="rv-lab" placeholder="اسم الحقل" style="flex:1"><button class="btn" id="rv-add">${icon("plus")} إضافة حقل</button></div>
      ${(r.tables || []).length ? `<h4>الجداول (تُعبّأ صفوفها في كل معاملة)</h4>${r.tables.map((t, i) => `<div class="row small" data-t="${i}"><input type="checkbox" data-tk ${t.keep !== false ? "checked" : ""}> <b>${esc(t.label)}</b>: ${t.headers.map(esc).join(" | ")} <span class="muted">(${t.sample_rows.length} صف)</span></div>`).join("")}` : ""}
      <div class="row mt"><button class="btn primary" id="rv-save">${icon("check")} ${editing ? "حفظ التعديلات" : "حفظ النموذج"}</button><button class="btn" id="rv-cancel">إلغاء</button></div></div>`;
    $$("tr[data-i]", m).forEach(tr => { const f = r.fields[+tr.dataset.i]; $("[data-k]", tr).onchange = e => { f.keep = e.target.checked; renderReview(editing); }; $("[data-l]", tr).oninput = e => f.label = e.target.value; });
    $$("[data-t]", m).forEach(d => { $("[data-tk]", d).onchange = e => r.tables[+d.dataset.t].keep = e.target.checked; });
    $("#rv-add").onclick = () => {
      const v = $("#rv-val").value.trim(), l = $("#rv-lab").value.trim() || "حقل";
      if (!v) return; if (!r.text.includes(v)) return toast("النص غير موجود حرفيًا في المعاملة — انسخه منها كما هو", "err");
      r.fields.push({ label: l, value: v, kind: "manual", keep: true, count: r.text.split(v).length - 1 }); renderReview(editing);
    };
    $("#rv-cancel").onclick = () => { review = null; form ? openForm(form.id) : (m.innerHTML = ""); };
    $("#rv-save").onclick = e => busy(e.currentTarget, async () => {
      const labels = r.fields.filter(f => f.keep !== false).map(f => f.label.trim());
      if (new Set(labels).size !== labels.length) throw new Error("يوجد اسم حقل مكرر — اجعل كل اسم مختلفًا");
      const body = { name: $("#rv-name").value || "نموذج", category: $("#rv-cat").value, fields: r.fields, tables: r.tables, text: r.text, file_path: r.file_path, source: r.source };
      let id = editing ? form.id : null;
      if (editing) await PUT("/forms/" + id, body); else id = (await POST("/forms", body)).id;
      toast("حُفظ النموذج", "ok"); review = null; await loadList(); openForm(id);
    });
  }
  async function openForm(id) {
    form = await GET("/forms/" + id); await loadList();
    const m = $("#fm-main"), fields = form.fields.filter(f => f.keep !== false), tables = form.tables.filter(t => t.keep !== false);
    const hist = form.history || {};
    m.innerHTML = `<div class="card"><div class="row"><h3 style="margin:0">${icon("doc")} ${esc(form.name)}</h3><span class="spacer"></span>
        ${form.file ? `<button class="btn sm" id="fm-orig">${icon("open")} الأصل</button>` : ""}<button class="btn sm" id="fm-edit">✎ الحقول</button><button class="btn sm danger" id="fm-del">${icon("trash")}</button></div>
      <div class="card mt" style="background:var(--panel-2)"><b>${icon("bolt")} تعبئة تلقائية</b> <span class="small muted">الصق نص المعاملة الواردة أو ارفع ملفها (Word / Excel / PDF / صورة) ليستخرج القيم والجداول فورًا.</span>
        <textarea class="in mt" id="fm-src" rows="3" placeholder="الصق هنا نص برقية/خطاب/كشف…"></textarea>
        <div class="row mt"><button class="btn primary" id="fm-ext">${icon("bolt")} استخراج من النص</button>
          <label class="btn">${icon("import")} استخراج من ملف<input type="file" id="fm-extf" hidden accept=".docx,.xlsx,.xlsm,.csv,.pdf,.png,.jpg,.jpeg,.txt"></label>
          <label class="row small"><input type="checkbox" id="fm-ext-ai" checked> استعن بالذكاء الاصطناعي للحقول الناقصة</label></div></div>
      <div class="grid g2 mt">${fields.map(f => `<label class="f">${esc(f.label)}<input class="in" data-fl="${esc(f.label)}" placeholder="${esc(f.value)}" list="dl-${esc(f.label).replace(/\s/g, "_")}">
          <datalist id="dl-${esc(f.label).replace(/\s/g, "_")}">${(hist[f.label] || []).map(v => `<option value="${esc(v)}">`).join("")}</datalist></label>`).join("")}</div>
      <p class="small muted">الحقل الفارغ يبقى بقيمته القديمة كما في الأصل. الأرقام تُكتب تلقائيًا بنفس نوع الأرقام في الأصل (١٢٣ أو 123).</p>
      ${tables.map(t => `<div class="mt" data-tb="${t.index}"><div class="row"><b>${esc(t.label)}</b><span class="spacer"></span>
          <button class="btn sm" data-paste>لصق من Excel</button><button class="btn sm" data-addrow>${icon("plus")} صف</button><button class="btn sm" data-keep>الصفوف القديمة</button></div>
        <div style="overflow:auto;max-height:340px" class="mt"><table class="grid-t"><thead><tr>${t.headers.map(x => `<th>${esc(x)}</th>`).join("")}<th></th></tr></thead><tbody></tbody></table></div></div>`).join("")}
      <div class="row mt"><input class="in" id="fm-title" placeholder="اسم الملف الناتج (اختياري)" style="flex:1">
        ${state.wordAvailable ? `<label class="row small"><input type="checkbox" id="fm-pdf"> PDF أيضًا</label>` : ""}
        <button class="btn primary" id="fm-go">${icon("word")} إنشاء المعاملة</button></div>
      <div id="fm-out" class="mt"></div></div>`;
    const tableRows = {};
    tables.forEach(t => { tableRows[t.index] = []; });
    function renderRows(t) {
      const box = $(`[data-tb="${t.index}"] tbody`, m), rows = tableRows[t.index];
      box.innerHTML = rows.map((r, i) => `<tr data-r="${i}">${t.headers.map((_, j) => `<td><input data-c="${j}" value="${esc(r[j] ?? "")}"></td>`).join("")}<td><button class="icon-btn" data-rm style="width:28px;height:28px">${icon("trash")}</button></td></tr>`).join("") || `<tr><td colspan="${t.headers.length + 1}" class="empty small">أضف صفوفًا أو الصقها من Excel أو استخرجها من ملف</td></tr>`;
      $$("tr[data-r]", box).forEach(tr => { const r = rows[+tr.dataset.r]; $$("[data-c]", tr).forEach(inp => inp.oninput = () => r[+inp.dataset.c] = inp.value); $("[data-rm]", tr).onclick = () => { rows.splice(+tr.dataset.r, 1); renderRows(t); }; });
    }
    tables.forEach(t => {
      const wrap = $(`[data-tb="${t.index}"]`, m);
      $("[data-addrow]", wrap).onclick = () => { tableRows[t.index].push(t.headers.map((hd, j) => /^(العدد|م|مسلسل|الرقم التسلسلي)$/.test(hd.trim()) ? String(tableRows[t.index].length + 1) : "")); renderRows(t); };
      $("[data-keep]", wrap).onclick = () => { tableRows[t.index] = t.sample_rows.map(r => [...r]); renderRows(t); };
      $("[data-paste]", wrap).onclick = () => modal("لصق صفوف من Excel", `<p class="small muted">انسخ الصفوف من Excel أو Word (بدون العناوين) والصقها هنا. الأعمدة بالترتيب: ${t.headers.map(esc).join(" | ")}</p><textarea class="in" id="ps-t" rows="10"></textarea><div class="row end mt"><button class="btn primary" id="ps-ok">إضافة</button></div>`, b => {
        $("#ps-ok", b).onclick = () => { $("#ps-t", b).value.split(/\r?\n/).filter(l => l.trim()).forEach(l => tableRows[t.index].push(l.split("\t"))); closeModal(); renderRows(t); };
      });
      renderRows(t);
    });
    function applyExtract(r) {
      let n = 0;
      Object.entries(r.fields || {}).forEach(([k, v]) => { const el = $(`[data-fl="${CSS.escape(k)}"]`, m); if (el && v) { el.value = v; n++; } });
      Object.entries(r.tables || {}).forEach(([k, rows]) => { if (tableRows[k] !== undefined) { tableRows[k] = rows; n += rows.length; renderRows(tables.find(t => String(t.index) === String(k))); } });
      toast(n ? `استُخرجت ${n} قيمة — راجعها قبل الإنشاء` : "لم يُعثر على قيم مطابقة", n ? "ok" : "err");
    }
    $("#fm-ext").onclick = e => { e.currentTarget.dataset.busy = "يستخرج…"; busy(e.currentTarget, async () => applyExtract(await POST(`/forms/${form.id}/extract`, { text: $("#fm-src").value, ai: $("#fm-ext-ai").checked }))); };
    $("#fm-extf").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { toast("يستخرج من الملف…"); applyExtract(await api("POST", `/forms/${form.id}/extract?name=${encodeURIComponent(f.name)}&ai=${$("#fm-ext-ai").checked ? 1 : 0}`, undefined, f)); } catch (er) { toast(er.message, "err"); } e.target.value = ""; };
    $("#fm-go").onclick = e => busy(e.currentTarget, async () => {
      const values = {}; $$("[data-fl]", m).forEach(i => { if (i.value.trim()) values[i.dataset.fl] = i.value.trim(); });
      const tb = {}; tables.forEach(t => { if (tableRows[t.index].length) tb[t.index] = tableRows[t.index]; });
      const r = await POST(`/forms/${form.id}/fill`, { values, tables: tb, title: $("#fm-title").value, pdf: !!($("#fm-pdf") && $("#fm-pdf").checked) });
      $("#fm-out").innerHTML = fileCard(r.docx) + (r.pdf ? `<div class="mt">${fileCard(r.pdf)}</div>` : "") + (r.pdf_error ? `<div class="small" style="color:var(--danger)">${esc(r.pdf_error)}</div>` : "");
      toast("أُنشئت المعاملة بنفس شكل الأصل", "ok");
    });
    if ($("#fm-orig")) $("#fm-orig").onclick = () => POST("/open", { path: form.file.path }).catch(er => toast(er.message, "err"));
    $("#fm-edit").onclick = () => { review = { name: form.name, category: form.category, fields: form.fields, tables: form.tables, text: form.text, source: form.source, file_path: form.file_path }; renderReview(true); };
    $("#fm-del").onclick = async () => { if (!confirm("حذف هذا النموذج؟")) return; await DEL("/forms/" + form.id); form = null; $("#fm-main").innerHTML = ""; loadList(); };
  }
  await loadList();
  if (arg && arg.startsWith("item:")) {
    $("#fm-main").innerHTML = `<div class="card empty"><span class="spin"></span><br>يحلل المستند…</div>`;
    try { review = await POST("/forms/analyze_item", { item_id: +arg.slice(5), ai: false }); review.category = "letter"; renderReview(); }
    catch (e) { $("#fm-main").innerHTML = `<div class="card empty" style="color:var(--danger)">${esc(e.message)}</div>`; }
  } else if (arg) openForm(+arg);
};

/* ------------------------------------------------------------ briefings (إيجاز) */
VIEWS.briefings = async (view, arg) => {
  view.append(h(`<div class="split" style="grid-template-columns:minmax(260px,320px) 1fr">
    <div class="card" style="position:sticky;top:0"><div class="row"><h3 style="margin:0">${icon("chart")} الإيجازات</h3><span class="spacer"></span><button class="btn sm primary" id="bf-new">${icon("plus")} إيجاز جديد</button></div>
      <div class="list mt" id="bf-list"></div>
      <p class="small muted mt">أدخل العناصر وأرقامها (الإجمالي والمنجز) وأرفق الصور، ثم أنشئ العرض بضغطة واحدة. لتحديث الموقف لاحقًا استخدم «نسخ كإيجاز جديد» وعدّل الأرقام فقط.</p></div>
    <div id="bf-main"><div class="card empty">${icon("chart")}<br>اختر إيجازًا أو أنشئ إيجازًا جديدًا</div></div></div>`));
  let bf = null, icons = [];
  const pct = s => { const t = Math.max(0, +s.total || 0), d = Math.max(0, Math.min(+s.done || 0, t || Infinity)); return { t, d, r: Math.max(0, t - d), p: t ? Math.round(100 * d / t) : 0 }; };
  async function loadList() {
    const list = await GET("/briefings");
    $("#bf-list").innerHTML = list.map(b => `<div class="li ${bf && bf.id === b.id ? "active" : ""}" data-id="${b.id}"><div style="flex:1;min-width:0"><div class="t">${esc(b.title)}</div><div class="s">${esc(b.date)} · ${b.sections} عناصر · ${b.photos} صورة</div></div><span class="chip">${b.percent}%</span></div>`).join("") || `<div class="empty small">لا توجد إيجازات بعد</div>`;
    $$("#bf-list .li").forEach(el => el.onclick = () => open(+el.dataset.id));
  }
  async function save(quiet) { await PUT("/briefings/" + bf.id, bf); if (!quiet) toast("حُفظ الإيجاز", "ok"); loadList(); }
  const saveSoon = debounce(() => save(true).catch(() => {}), 900);
  async function open(id) {
    bf = await GET("/briefings/" + id); icons = bf.icons || []; delete bf.icons;
    await loadList(); render();
  }
  function totals() {
    const secs = bf.sections.filter(s => (s.name || "").trim());
    const T = secs.reduce((a, s) => a + pct(s).t, 0), D = secs.reduce((a, s) => a + pct(s).d, 0);
    return { T, D, R: Math.max(0, T - D), P: T ? Math.round(100 * D / T) : 0 };
  }
  function render() {
    const m = $("#bf-main"), tt = totals();
    m.innerHTML = `<div class="card">
      <div class="row"><h3 style="margin:0">${icon("chart")} بيانات الإيجاز</h3><span class="spacer"></span>
        <span class="chip">الإجمالي ${tt.T}</span><span class="chip">المنجز ${tt.D}</span><span class="chip gray">المتبقي ${tt.R}</span><span class="chip" style="background:#2f5a2c;color:#fff">${tt.P}%</span></div>
      <div class="grid g3 mt">
        <label class="f">عنوان الإيجاز<input class="in" data-k="title" value="${esc(bf.title)}"></label>
        <label class="f">العنوان الفرعي<input class="in" data-k="subtitle" value="${esc(bf.subtitle)}" placeholder="موقف سير العمل"></label>
        <label class="f">الوحدة / الجهة<input class="in" data-k="unit" value="${esc(bf.unit)}"></label>
        <label class="f">التاريخ<input class="in" data-k="date" value="${esc(bf.date)}"></label>
        <label class="f">رقم الإصدار (اختياري)<input class="in" data-k="version" value="${esc(bf.version)}" placeholder="v1"></label>
        <label class="f">النمط<select class="in" data-k="theme"><option value="green">عسكري أخضر</option><option value="navy">كحلي رسمي</option><option value="sand">رملي</option></select></label>
        <label class="f">عدد الصور في الشريحة<select class="in" data-k="photos_per_slide">${[2, 3, 4, 6].map(n => `<option ${+bf.photos_per_slide === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>
        <label class="f">نص الختام<input class="in" data-k="closing" value="${esc(bf.closing)}"></label></div>
      <div class="row mt">${[["dashboard", "لوحة نسب الإنجاز"], ["basmala", "شريحة البسملة"], ["agenda", "عناصر الإيجاز"], ["summary", "ملخص تنفيذي تلقائي"]].map(([k, l]) => `<label class="row small"><input type="checkbox" data-b="${k}" ${bf[k] ? "checked" : ""}> ${l}</label>`).join("")}</div>
      <p class="small muted">الشعاران في أعلى الشرائح والخلفية الباهتة تؤخذ من الإعدادات ← شعار الجهة والخلفية.</p></div>
      <div id="bf-secs"></div>
      <div class="row mt"><button class="btn" id="bf-add">${icon("plus")} إضافة عنصر</button></div>
      <div class="card mt"><div class="row">
        <button class="btn primary" data-fmt="pptx,pdf">${icon("bolt")} إنشاء PowerPoint + PDF</button>
        <button class="btn" data-fmt="pptx">${icon("ppt")} PowerPoint فقط</button><button class="btn" data-fmt="pdf">${icon("doc")} PDF فقط</button>
        <span class="spacer"></span><button class="btn" id="bf-save">${icon("check")} حفظ</button><button class="btn" id="bf-dup">${icon("copy")} نسخ كإيجاز جديد</button><button class="btn danger" id="bf-del">${icon("trash")}</button></div>
        <div id="bf-out" class="mt"></div></div>`;
    $("[data-k=theme]", m).value = bf.theme || "green";
    $$("[data-k]", m).forEach(i => i.oninput = i.onchange = () => { bf[i.dataset.k] = i.dataset.k === "photos_per_slide" ? +i.value : i.value; saveSoon(); });
    $$("[data-b]", m).forEach(i => i.onchange = () => { bf[i.dataset.b] = i.checked; saveSoon(); });
    $("#bf-add").onclick = () => { bf.sections.push({ id: Math.random().toString(16).slice(2, 10), name: "", icon: "pin", total: 0, done: 0, note: "", layout: "grid", photos: [] }); renderSecs(); saveSoon(); };
    $("#bf-save").onclick = e => busy(e.currentTarget, () => save());
    $("#bf-dup").onclick = async () => { const keep = confirm("نسخ الصور أيضًا؟ (موافق = نعم، إلغاء = نسخ العناصر والأرقام فقط)"); await save(true); const r = await POST(`/briefings/${bf.id}/duplicate`, { keep_photos: keep }); toast("أُنشئ إيجاز جديد — حدّث الأرقام", "ok"); open(r.id); };
    $("#bf-del").onclick = async () => { if (!confirm("حذف هذا الإيجاز وصوره؟")) return; await DEL("/briefings/" + bf.id); bf = null; $("#bf-main").innerHTML = `<div class="card empty">حُذف</div>`; loadList(); };
    $$("[data-fmt]", m).forEach(b => b.onclick = () => { b.dataset.busy = "يجهز العرض…"; busy(b, async () => {
      await save(true);
      const r = await POST(`/briefings/${bf.id}/build`, { formats: b.dataset.fmt.split(",") });
      $("#bf-out").innerHTML = `<div class="small muted">${r.slides} شريحة</div>` + (r.pptx ? fileCard(r.pptx) : "") + (r.pdf ? `<div class="mt">${fileCard(r.pdf)}</div>` : "");
      toast("تم إنشاء الإيجاز", "ok");
    }); });
    renderSecs();
  }
  function renderSecs() {
    const box = $("#bf-secs");
    box.innerHTML = bf.sections.map((s, i) => { const c = pct(s); return `<div class="card mt" data-i="${i}">
      <div class="row"><span class="chip">${String(i + 1).padStart(2, "0")}</span>
        <input class="in" data-f="name" value="${esc(s.name)}" placeholder="اسم العنصر (مثال: نقاط القتال المستحدثة)" style="flex:1;font-weight:700">
        <select class="in" data-f="icon" style="width:150px">${icons.map(o => `<option value="${o.id}" ${s.icon === o.id ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>
        <button class="icon-btn" data-mv="-1" title="أعلى">↑</button><button class="icon-btn" data-mv="1" title="أسفل">↓</button><button class="icon-btn" data-rm title="حذف">${icon("trash")}</button></div>
      <div class="row mt">
        <label class="f">الإجمالي<input class="in" type="number" min="0" data-f="total" value="${+s.total || 0}" style="width:110px"></label>
        <label class="f">المنجز<input class="in" type="number" min="0" data-f="done" value="${+s.done || 0}" style="width:110px"></label>
        <div class="f"><span>المتبقي</span><b data-o="r" style="font-size:20px;color:var(--danger)">${c.r}</b></div>
        <div class="f" style="flex:1"><span>نسبة الإنجاز <b data-o="p">${c.p}%</b></span><div class="progress"><div data-o="bar" style="width:${c.p}%"></div></div></div>
        <label class="f">عرض الصور<select class="in" data-f="layout"><option value="grid" ${s.layout !== "before_after" ? "selected" : ""}>صور متتالية</option><option value="before_after" ${s.layout === "before_after" ? "selected" : ""}>قبل / بعد</option></select></label></div>
      <label class="f mt">ملاحظة تظهر تحت الجدول (اختياري)<textarea class="in" data-f="note" rows="2" style="min-height:50px">${esc(s.note || "")}</textarea></label>
      <div class="thumbs mt">${(s.photos || []).map((ph, j) => `<div class="card" style="padding:6px;width:${s.layout === "before_after" ? 250 : 130}px" data-j="${j}">
          <div class="row" style="gap:4px;flex-wrap:nowrap">${ph.path_url ? `<img src="${esc(ph.path_url)}" style="height:110px;width:${s.layout === "before_after" ? 115 : 116}px;object-fit:cover;border-radius:8px" title="قبل">` : ""}${s.layout === "before_after" ? (ph.after_url ? `<img src="${esc(ph.after_url)}" style="height:110px;width:115px;object-fit:cover;border-radius:8px" title="بعد">` : `<button class="btn sm" data-after>+ صورة «بعد»</button>`) : ""}</div>
          <input class="in mt" data-cap value="${esc(ph.caption || "")}" placeholder="تعليق (اختياري)" style="padding:5px 7px;font-size:12px">
          <button class="btn sm danger mt" data-del style="width:100%;justify-content:center">حذف</button></div>`).join("")}
        <label class="drop" style="padding:14px;min-width:130px;display:grid;place-items:center">${icon("image")}<span class="small">${s.layout === "before_after" ? "إضافة صورة «قبل»" : "إضافة صور"}</span><input type="file" accept="image/*" multiple hidden data-up></label></div></div>`; }).join("");
    $$(".card[data-i]", box).forEach(card => {
      const i = +card.dataset.i, s = bf.sections[i];
      const upd = () => { const c = pct(s); $("[data-o=r]", card).textContent = c.r; $("[data-o=p]", card).textContent = c.p + "%"; $("[data-o=bar]", card).style.width = c.p + "%"; };
      $$("[data-f]", card).forEach(inp => inp.oninput = inp.onchange = () => {
        const f = inp.dataset.f; s[f] = (f === "total" || f === "done") ? Math.max(0, +inp.value || 0) : inp.value;
        if (f === "layout") renderSecs(); else upd();
        saveSoon();
      });
      $$("[data-mv]", card).forEach(b => b.onclick = () => { const j = i + +b.dataset.mv; if (j < 0 || j >= bf.sections.length) return; [bf.sections[i], bf.sections[j]] = [bf.sections[j], bf.sections[i]]; renderSecs(); saveSoon(); });
      $("[data-rm]", card).onclick = () => { if (confirm("حذف هذا العنصر وصوره من الإيجاز؟")) { bf.sections.splice(i, 1); renderSecs(); saveSoon(); } };
      $("[data-up]", card).onchange = async e => {
        const files = [...e.target.files]; const lab = e.target.closest("label"); lab.querySelector("span").textContent = "يرفع…";
        for (const f of files) {
          try { const r = await api("POST", `/briefings/${bf.id}/photo?name=${encodeURIComponent(f.name)}`, undefined, f); s.photos.push({ path: r.path, path_url: r.url, caption: "" }); }
          catch (er) { toast(er.message, "err"); }
        }
        renderSecs(); save(true);
      };
      $$("[data-j]", card).forEach(pc => {
        const j = +pc.dataset.j, ph = s.photos[j];
        $("[data-cap]", pc).oninput = e => { ph.caption = e.target.value; saveSoon(); };
        $("[data-del]", pc).onclick = () => { s.photos.splice(j, 1); renderSecs(); saveSoon(); };
        const ab = $("[data-after]", pc);
        if (ab) ab.onclick = () => { const inp = h(`<input type="file" accept="image/*" hidden>`); document.body.append(inp); inp.onchange = async () => { const f = inp.files[0]; inp.remove(); if (!f) return; const r = await api("POST", `/briefings/${bf.id}/photo?name=${encodeURIComponent(f.name)}`, undefined, f); ph.after = r.path; ph.after_url = r.url; renderSecs(); save(true); }; inp.click(); };
      });
    });
  }
  $("#bf-new").onclick = async () => { const r = await POST("/briefings", { title: "إيجاز " + new Date().toLocaleDateString("ar-SA-u-nu-latn") }); await open(r.id); };
  await loadList();
  if (arg) open(+arg);
};

/* ------------------------------------------------------------ images */
VIEWS.images = async view => {
  const sizes = await GET("/images/sizes");
  view.append(h(`<div><div class="tabs"><button data-t="design">${icon("bolt")} تصميم ذكي</button><button data-t="cert">${icon("star")} شهادة تقدير</button><button data-t="chart">${icon("chart")} رسم بياني</button><button data-t="edit">${icon("image")} تحرير الصور</button><button data-t="gen">${icon("image")} توليد صورة بالذكاء الاصطناعي</button></div><div class="grid g2"><div id="img-tab"></div><div class="card"><h3>النتيجة</h3><div id="img-out"><div class="empty">${icon("image")}<br>ستظهر الصورة هنا</div></div></div></div></div>`));
  const out = $("#img-out");
  const showOut = f => { out.innerHTML = `<img class="img-out" src="${esc(f.url)}&v=${Date.now()}">` + (/\.(png|jpe?g|webp)$/i.test(f.name) ? "" : "") + `<div class="mt">${fileCard(f, { preview: false })}</div>`; };
  const sizeSel = id => `<select class="in" id="${id}">${Object.entries(sizes).map(([k, v]) => `<option value="${k}">${v.label} — ${v.w}×${v.h}</option>`).join("")}</select>`;
  async function upload(input) { const f = input.files[0]; if (!f) return ""; const r = await api("POST", `/images/upload?name=${encodeURIComponent(f.name)}`, undefined, f); return r.path; }
  const T = {};
  T.design = el => {
    el.innerHTML = `<div class="card"><label class="f">صف التصميم الذي تريده<textarea class="in" id="d-p" rows="3" placeholder="مثال: إعلان عن ورشة عمل بعنوان مهارات القيادة يوم الأحد القادم بألوان هادئة"></textarea></label>
      <div class="grid g2 mt"><label class="f">المقاس${sizeSel("d-s")}</label><label class="f">النمط<select class="in" id="d-st"><option value="">تلقائي</option><option value="gradient">تدرج لوني</option><option value="split">مقسوم</option><option value="frame">إطار</option><option value="solid">لون واحد</option><option value="certificate">شهادة</option></select></label></div>
      <details class="mt"><summary class="small muted" style="cursor:pointer">تحكم يدوي بالنصوص والألوان</summary>
        <div class="grid g2 mt"><label class="f">العنوان<input class="in" id="d-t"></label><label class="f">العنوان الفرعي<input class="in" id="d-sub"></label></div>
        <label class="f mt">النص<textarea class="in" id="d-b" rows="2"></textarea></label><label class="f mt">التذييل<input class="in" id="d-f" placeholder="مثال: اسم الجهة أو الموقع"></label>
        <div class="row mt"><label class="f">لون 1<input type="color" class="swatch" id="d-c1" value="#14345c"></label><label class="f">لون 2<input type="color" class="swatch" id="d-c2" value="#2e8b9a"></label><label class="f">لون مميز<input type="color" class="swatch" id="d-c3" value="#f2b705"></label><label class="row small" style="align-self:end"><input type="checkbox" id="d-uc"> استخدم ألواني</label></div></details>
      <div class="grid g2 mt"><label class="f">صورة خلفية (اختياري)<input type="file" accept="image/*" id="d-bg" class="in"></label><label class="f">شعار (اختياري)<input type="file" accept="image/*" id="d-logo" class="in"></label></div>
      <button class="btn primary mt" id="d-go">${icon("bolt")} صمّم</button></div>`;
    $("#d-go").onclick = e => { e.currentTarget.dataset.busy = "يصمم…"; busy(e.currentTarget, async () => {
      const spec = { title: $("#d-t").value, subtitle: $("#d-sub").value, body: $("#d-b").value, footer: $("#d-f").value, style: $("#d-st").value };
      if ($("#d-uc").checked) Object.assign(spec, { color1: $("#d-c1").value, color2: $("#d-c2").value, accent: $("#d-c3").value });
      const prompt = $("#d-p").value.trim();
      if (!prompt && !spec.title) throw new Error("اكتب وصفًا أو عنوانًا");
      const r = await POST("/images/design", { prompt, spec, size: $("#d-s").value, background: await upload($("#d-bg")), logo: await upload($("#d-logo")) });
      showOut(r); if (r.spec) { $("#d-t").value = r.spec.title || ""; $("#d-sub").value = r.spec.subtitle || ""; $("#d-b").value = r.spec.body || ""; $("#d-f").value = r.spec.footer || ""; }
    }); };
  };
  T.cert = el => {
    el.innerHTML = `<div class="card"><label class="f">العنوان<input class="in" id="c-t" value="شهادة شكر وتقدير"></label><label class="f mt">اسم المكرَّم<input class="in" id="c-n"></label>
      <label class="f mt">نص الشهادة<textarea class="in" id="c-b" rows="3">تقديرًا لجهوده المتميزة وإسهاماته الفاعلة، متمنين له دوام التوفيق والنجاح.</textarea></label>
      <label class="f mt">التذييل (الجهة / التوقيع / التاريخ)<input class="in" id="c-f"></label>
      <div class="row mt"><label class="f">لون رئيسي<input type="color" class="swatch" id="c-c1" value="#14345c"></label><label class="f">لون مميز<input type="color" class="swatch" id="c-c3" value="#c9a227"></label><label class="f" style="flex:1">شعار<input type="file" accept="image/*" id="c-logo" class="in"></label></div>
      <button class="btn primary mt" id="c-go">${icon("star")} إنشاء الشهادة</button></div>`;
    GET("/settings").then(s => { if (!$("#c-f").value) $("#c-f").value = [s.org_name, s.signer_name].filter(Boolean).join(" — "); });
    $("#c-go").onclick = e => busy(e.currentTarget, async () => showOut(await POST("/images/design", { spec: { title: $("#c-t").value, subtitle: $("#c-n").value, body: $("#c-b").value, footer: $("#c-f").value, color1: $("#c-c1").value, color2: $("#c-c1").value, accent: $("#c-c3").value, style: "certificate" }, size: "a4l", logo: await upload($("#c-logo")) })));
  };
  T.chart = el => {
    el.innerHTML = `<div class="card"><label class="f">عنوان الرسم<input class="in" id="ch-t" placeholder="مثال: عدد المعاملات حسب الشهر"></label>
      <label class="f mt">النوع<select class="in" id="ch-k"><option value="bar">أعمدة</option><option value="line">خطي</option><option value="pie">دائري</option></select></label>
      <label class="f mt">البيانات (سطر لكل قيمة: التسمية: القيمة)<textarea class="in" id="ch-d" rows="7" placeholder="محرم: 120&#10;صفر: 95&#10;ربيع الأول: 140"></textarea></label>
      <button class="btn primary mt" id="ch-go">${icon("chart")} إنشاء الرسم</button></div>`;
    $("#ch-go").onclick = e => busy(e.currentTarget, async () => {
      const labels = [], values = [];
      $("#ch-d").value.split("\n").forEach(l => { const m = l.split(/[:：\t,،]/); if (m.length >= 2 && m[0].trim()) { labels.push(m[0].trim()); values.push(m.slice(1).join("").trim()); } });
      if (!labels.length) throw new Error("أدخل البيانات بصيغة: التسمية: القيمة");
      showOut(await POST("/images/chart", { title: $("#ch-t").value, kind: $("#ch-k").value, labels, values }));
    });
  };
  T.edit = el => {
    let path = "";
    el.innerHTML = `<div class="card"><label class="f">اختر صورة<input type="file" accept="image/*" id="e-f" class="in" multiple></label>
      <div class="row mt">${[["scan_enhance", "تحسين صورة ممسوحة"], ["scan_bw", "مستند أبيض وأسود"], ["compress", "ضغط الحجم (JPG)"], ["resize", "تصغير (1600px)"], ["crop_square", "قص مربع"], ["rotate", "تدوير 90°"], ["grayscale", "رمادي"], ["brightness", "تفتيح وتباين"], ["watermark", "علامة مائية"], ["convert_png", "تحويل PNG"], ["convert_pdf", "تحويل PDF"]].map(([k, l]) => `<button class="btn sm" data-op="${k}">${l}</button>`).join("")}</div>
      <label class="f mt">نص العلامة المائية<input class="in" id="e-wm" placeholder="اسم الجهة"></label>
      <div class="row mt"><button class="btn soft" id="e-pdf">${icon("doc")} دمج الصور المختارة في ملف PDF</button><button class="btn soft" id="e-lib">${icon("book")} إضافة للمكتبة مع التعرف على النص</button></div></div>`;
    $("#e-f").onchange = async e => { path = await upload(e.target); if (path) out.innerHTML = `<img class="img-out" src="/files?t=${TOKEN}&path=${encodeURIComponent(path)}">`; };
    $$("[data-op]", el).forEach(b => b.onclick = () => busy(b, async () => {
      if (!path) throw new Error("اختر صورة أولًا");
      let op = b.dataset.op, params = {};
      if (op === "scan_bw") { op = "scan_enhance"; params.bw = true; }
      if (op === "convert_png") { op = "convert"; params.format = "png"; }
      if (op === "convert_pdf") { op = "convert"; params.format = "pdf"; }
      if (op === "watermark") params.text = $("#e-wm").value;
      const r = await POST("/images/process", { path, op, params }); showOut(r); if (/\.(png|jpe?g|webp)$/i.test(r.name)) path = r.path;
    }));
    $("#e-pdf").onclick = e => busy(e.currentTarget, async () => { const files = [...$("#e-f").files]; if (!files.length) throw new Error("اختر صورًا"); const paths = []; for (const f of files) paths.push((await api("POST", `/images/upload?name=${encodeURIComponent(f.name)}`, undefined, f)).path); showOut(await POST("/images/pdf", { paths, title: "صور مدمجة" })); });
    $("#e-lib").onclick = e => busy(e.currentTarget, async () => { const files = [...$("#e-f").files]; if (!files.length) throw new Error("اختر صورًا"); for (const f of files) await api("POST", `/import/upload?name=${encodeURIComponent(f.name)}&source=${encodeURIComponent("أدوات الصور")}`, undefined, f); toast("أُضيفت إلى المكتبة", "ok"); });
  };
  T.gen = el => {
    const ok = state.status?.sd;
    el.innerHTML = `<div class="card">${ok ? `<label class="f">وصف الصورة (يفضّل بالإنجليزية)<textarea class="in" id="g-p" rows="4" placeholder="a modern office building at sunset, photorealistic"></textarea></label><label class="f mt">ما لا تريده<input class="in" id="g-n" placeholder="blurry, text"></label><button class="btn primary mt" id="g-go">${icon("image")} توليد</button><div class="small muted mt">قد يستغرق التوليد عدة دقائق على المعالج.</div>`
      : `<div class="empty">${icon("image")}<br><b>مولّد الصور الواقعية غير مُفعّل في هذه النسخة التجريبية</b><p class="small">يتطلب ملف نموذج صور (حوالي 2 جيجابايت) لذلك لم يُضمَّن في الملف الواحد. يمكنك تفعيله من الإعدادات بتحديد ملف sd.exe وملف النموذج، وسيُضمَّن في نسخة Core i7.<br>حتى ذلك الحين استخدم «تصميم ذكي» لإنشاء بطاقات وإعلانات وشهادات احترافية.</p><button class="btn soft" onclick="location.hash='settings'">فتح الإعدادات</button></div>`}</div>`;
    if (ok) $("#g-go").onclick = e => { e.currentTarget.dataset.busy = "يولّد الصورة…"; busy(e.currentTarget, async () => showOut(await POST("/images/generate", { prompt: $("#g-p").value, negative: $("#g-n").value }))); };
  };
  const tabs = $$(".tabs button", view);
  tabs.forEach(b => b.onclick = () => { tabs.forEach(x => x.classList.toggle("active", x === b)); T[b.dataset.t]($("#img-tab")); });
  tabs[0].click();
};

/* ------------------------------------------------------------ memory & learning */
VIEWS.memory = async view => {
  view.append(h(`<div><div class="grid g2">
    <div class="card"><h3>${icon("brain")} الذاكرة الدائمة</h3><p class="small muted">معلومات يتذكرها المساعد في كل طلب (أسماء، مسميات، تفضيلات، قواعد عمل). يمكنك أيضًا كتابة <span class="kbd">/تذكر ...</span> في المحادثة.</p>
      <div class="row"><input class="in" id="f-in" placeholder="مثال: نوقّع الخطابات باسم مدير الإدارة أ. سعد العتيبي" style="flex:1"><button class="btn primary" id="f-add">${icon("plus")} إضافة</button></div><div class="list mt" id="f-list"></div></div>
    <div class="card"><h3>${icon("star")} كيف يتعلّم المساعد؟</h3>
      <ol class="small" style="line-height:2">
        <li>كل خطاب أو رد تعتمده (⭐) يُحفظ مثالًا في فئته.</li>
        <li>عند طلب مشابه يسترجع المساعد أقرب الأمثلة ويحاكي أسلوبك وصيغتك.</li>
        <li>في إدخال البيانات، تصحيحاتك تصبح أمثلة تزيد دقة الاستخراج.</li>
        <li>كل المدخلات والمخرجات محفوظة في المكتبة ويُستعان بها عند الإجابة.</li></ol>
      <div class="row mt"><button class="btn soft" id="ex-new">${icon("plus")} إضافة مثال يدويًا</button><button class="btn soft" id="ex-import">${icon("import")} تعليمه من خطابات في المكتبة</button></div>
      <div id="cats" class="row mt"></div></div></div>
    <div class="card mt"><h3>${icon("book")} مسرد المصطلحات والاختصارات</h3>
      <p class="small muted">علّم المساعد اختصارات عملك (مثل الوحدات والرتب والمسميات). يستخدمها في الفهم والبحث: البحث عن الاختصار يجد المعنى والعكس.</p>
      <div class="row"><input class="in" id="g-t" placeholder="الاختصار أو المصطلح (مثال: ك٣)" style="flex:1"><input class="in" id="g-m" placeholder="معناه الكامل" style="flex:2"><button class="btn primary" id="g-add">${icon("plus")} إضافة</button></div>
      <div class="list mt" id="g-list"></div></div>
    <div class="card mt"><h3>الأمثلة المعتمدة</h3><div class="row"><select class="in" id="ex-cat" style="width:260px"><option value="">كل الفئات</option></select></div><div class="list mt" id="ex-list"></div></div></div>`));
  async function loadFacts() {
    const facts = await GET("/facts");
    $("#f-list").innerHTML = facts.map(f => `<div class="li"><div style="flex:1">${esc(f.text)}</div><button class="icon-btn" data-id="${f.id}" style="width:30px;height:30px">${icon("trash")}</button></div>`).join("") || `<div class="empty small">لا توجد معلومات محفوظة بعد</div>`;
    $$("#f-list [data-id]").forEach(b => b.onclick = async () => { await DEL("/facts/" + b.dataset.id); loadFacts(); });
  }
  $("#f-add").onclick = async () => { const v = $("#f-in").value.trim(); if (!v) return; await POST("/facts", { text: v }); $("#f-in").value = ""; loadFacts(); };
  $("#f-in").onkeydown = e => { if (e.key === "Enter") $("#f-add").click(); };
  const catName = c => c.startsWith("letter:") ? "خطاب: " + c.slice(7) : c.startsWith("data:") ? "إدخال بيانات #" + c.slice(5) : ({ chat: "ردود المحادثة", letter: "خطابات", transaction: "معاملات", circular: "تعاميم", memo: "مذكرات", minutes: "محاضر", email: "بريد" }[c] || c);
  async function loadEx() {
    const cats = await GET("/examples/categories");
    $("#cats").innerHTML = cats.map(c => `<span class="chip">${esc(catName(c.category))}: ${c.n}</span>`).join("") || `<span class="small muted">لا توجد أمثلة بعد</span>`;
    const sel = $("#ex-cat"), cur = sel.value;
    sel.innerHTML = `<option value="">كل الفئات</option>` + cats.map(c => `<option value="${esc(c.category)}">${esc(catName(c.category))} (${c.n})</option>`).join(""); sel.value = cur;
    const exs = await GET("/examples?category=" + encodeURIComponent(sel.value));
    $("#ex-list").innerHTML = exs.map(x => `<div class="li" data-id="${x.id}"><span class="chip gray">${esc(catName(x.category))}</span><div style="flex:1;min-width:0"><div class="t">${esc(x.instruction.slice(0, 120) || "—")}</div><div class="s">${esc(x.output.slice(0, 240))}</div></div><div class="meta">استُخدم ${x.uses}×</div><button class="icon-btn" data-del style="width:30px;height:30px">${icon("trash")}</button></div>`).join("") || `<div class="empty">لا توجد أمثلة</div>`;
    $$("#ex-list .li").forEach(li => li.onclick = async e => {
      const x = exs.find(y => y.id === +li.dataset.id);
      if (e.target.closest("[data-del]")) { if (confirm("حذف هذا المثال؟")) { await DEL("/examples/" + x.id); loadEx(); } return; }
      modal("مثال معتمد", `<div class="small muted">${esc(catName(x.category))}</div><h4>الطلب / البيانات</h4><div class="preview">${esc(x.instruction)}</div><h4>الناتج المعتمد</h4><div class="preview">${esc(x.output)}</div>`);
    });
  }
  $("#ex-cat").onchange = loadEx;
  $("#ex-new").onclick = () => modal("إضافة مثال للتعلّم", `<label class="f">الفئة<input class="in" id="x-c" value="letter" list="cats-dl"><datalist id="cats-dl">${["letter", "transaction", "circular", "memo", "minutes", "email", "chat"].map(c => `<option>${c}</option>`).join("")}</datalist></label>
    <label class="f mt">الطلب أو البيانات<textarea class="in" id="x-i" rows="3"></textarea></label><label class="f mt">الناتج المثالي (الصيغة التي تريدها)<textarea class="in" id="x-o" rows="8"></textarea></label><div class="row end mt"><button class="btn primary" id="x-ok">حفظ</button></div>`, b => {
    $("#x-ok", b).onclick = async () => { try { await POST("/approve", { category: $("#x-c", b).value, instruction: $("#x-i", b).value, output: $("#x-o", b).value }); closeModal(); loadEx(); toast("أُضيف المثال", "ok"); } catch (e) { toast(e.message, "err"); } };
  });
  $("#ex-import").onclick = async () => {
    const items = await GET("/items?limit=200");
    modal("تعليم المساعد من مستنداتك", `<p class="small muted">اختر خطابات أو معاملات سابقة جيدة ليتعلم صيغتها وأسلوبها.</p><label class="f">الفئة<select class="in" id="m-c">${["letter", "transaction", "circular", "memo", "minutes", "email"].map(c => `<option value="${c}">${catName(c)}</option>`).join("")}</select></label>
      <div class="list mt" style="max-height:340px;overflow:auto">${items.map(i => `<label class="li"><input type="checkbox" value="${i.id}"> ${kindIcon(i.kind)}<div style="flex:1;min-width:0"><div class="t">${esc(i.title)}</div></div></label>`).join("")}</div><div class="row end mt"><button class="btn primary" id="m-ok">تعلّم من المحدد</button></div>`, b => {
      $("#m-ok", b).onclick = async () => { const ids = $$("input:checked", b).map(i => +i.value); const r = await POST("/examples/import", { item_ids: ids, category: $("#m-c", b).value }); closeModal(); toast(`تعلّم من ${r.added} مستند`, "ok"); loadEx(); };
    });
  };
  async function loadGl() {
    const g = await GET("/glossary");
    $("#g-list").innerHTML = g.map(x => `<div class="li"><b style="min-width:120px">${esc(x.term)}</b><div style="flex:1">${esc(x.meaning)}</div><button class="icon-btn" data-id="${x.id}" style="width:30px;height:30px">${icon("trash")}</button></div>`).join("") || `<div class="empty small">لا توجد مصطلحات بعد</div>`;
    $$("#g-list [data-id]").forEach(b => b.onclick = async () => { await DEL("/glossary/" + b.dataset.id); loadGl(); });
  }
  $("#g-add").onclick = async () => { try { await POST("/glossary", { term: $("#g-t").value, meaning: $("#g-m").value }); $("#g-t").value = $("#g-m").value = ""; loadGl(); } catch (e) { toast(e.message, "err"); } };
  loadFacts(); loadEx(); loadGl();
};


/* ------------------------------------------------------------ voice (offline) */
function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2), v = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
  v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true);
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) { const x = Math.max(-1, Math.min(1, samples[i])); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true); }
  return new Blob([buf], { type: "audio/wav" });
}
async function to16k(audioBuffer) {
  const len = Math.ceil(audioBuffer.duration * 16000);
  const off = new OfflineAudioContext(1, Math.max(1, len), 16000);
  const src = off.createBufferSource(); src.buffer = audioBuffer; src.connect(off.destination); src.start();
  return (await off.startRendering()).getChannelData(0);
}
async function fileToWav(file) {
  const ctx = new AudioContext();
  try { return encodeWav(await to16k(await ctx.decodeAudioData(await file.arrayBuffer())), 16000); }
  catch { throw new Error("تعذر قراءة الملف الصوتي. الصيغ المدعومة: MP3 وWAV وM4A وOGG وMP4."); }
  finally { ctx.close(); }
}
class Recorder {
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    this.ctx = new AudioContext(); this.chunks = [];
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1);
    this.node.onaudioprocess = e => this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    src.connect(this.node); this.node.connect(this.ctx.destination);
    this.t0 = Date.now();
  }
  async stop() {
    this.node.disconnect(); this.stream.getTracks().forEach(t => t.stop());
    const n = this.chunks.reduce((a, c) => a + c.length, 0), all = new Float32Array(n);
    let o = 0; for (const c of this.chunks) { all.set(c, o); o += c.length; }
    const buf = this.ctx.createBuffer(1, Math.max(1, n), this.ctx.sampleRate); buf.copyToChannel(all, 0);
    await this.ctx.close();
    return encodeWav(await to16k(buf), 16000);
  }
}
async function transcribeBlob(blob, query = "") {
  return api("POST", "/voice/transcribe" + query, undefined, blob);
}
function insertAtCursor(el, text) {
  const a = el.selectionStart ?? el.value.length, b = el.selectionEnd ?? el.value.length;
  const sep = a > 0 && !/\s$/.test(el.value.slice(0, a)) ? " " : "";
  el.value = el.value.slice(0, a) + sep + text + el.value.slice(b);
  el.dispatchEvent(new Event("input")); el.focus();
}
/* A microphone button that dictates into a textarea / input (speech recognition runs on this computer). */
function micButton(target, opts = {}) {
  const b = h(`<button class="btn mic" type="button" title="إملاء صوتي — اضغط وتحدث ثم اضغط مرة أخرى للإيقاف" style="${opts.style || ""}">${icon("mic")}<span>${opts.label || ""}</span></button>`);
  let rec = null, timer = null;
  b.onclick = async () => {
    if ((state.status || {}).voice === false) return toast("الإملاء الصوتي غير متوفر في هذه النسخة.", "err");
    if (!rec) {
      try { rec = new Recorder(); await rec.start(); }
      catch (e) { rec = null; return toast("تعذر الوصول إلى الميكروفون. تأكد من توصيله والسماح للتطبيق باستخدامه.", "err"); }
      b.classList.add("rec");
      timer = setInterval(() => { $("span", b).textContent = " " + Math.round((Date.now() - rec.t0) / 1000) + " ث — اضغط للإيقاف"; }, 500);
      return;
    }
    clearInterval(timer); b.classList.remove("rec");
    const r = rec; rec = null;
    b.disabled = true; $("span", b).textContent = " جارٍ التعرف…";
    try {
      const wav = await r.stop();
      const res = await transcribeBlob(wav);
      if (res.text) insertAtCursor(target, res.text); else toast("لم يُلتقط كلام واضح. حاول مرة أخرى بصوت أوضح.");
    } catch (e) { toast(e.message, "err"); }
    finally { b.disabled = false; $("span", b).textContent = opts.label || ""; }
  };
  return b;
}
/* Read text aloud with a voice installed on this computer (never an online voice). */
function speak(text) {
  const synth = window.speechSynthesis;
  if (!synth) return toast("القراءة الصوتية غير مدعومة.", "err");
  if (synth.speaking) { synth.cancel(); return; }
  const clean = text.replace(/[#*_`>|]/g, " ").replace(/\s+/g, " ").trim();
  const go = () => {
    const voices = synth.getVoices().filter(v => v.localService);
    const ar = voices.find(v => /^ar(-SA)?/i.test(v.lang) && /SA/i.test(v.lang)) || voices.find(v => /^ar/i.test(v.lang));
    if (!ar) return toast("لا يوجد صوت عربي مثبت على الجهاز. من إعدادات ويندوز ← الوقت واللغة ← الكلام ← إضافة أصوات، أضف «العربية (السعودية)».", "err");
    const u = new SpeechSynthesisUtterance(clean.slice(0, 6000)); u.voice = ar; u.lang = ar.lang; u.rate = 0.95;
    synth.speak(u); toast("جارٍ القراءة — اضغط «استماع» مرة أخرى للإيقاف");
  };
  if (synth.getVoices().length) go(); else synth.onvoiceschanged = () => { synth.onvoiceschanged = null; go(); };
}

/* ------------------------------------------------------------ smart tools */
VIEWS.tools = async (view, start) => {
  view.append(h(`<div><div class="tabs"><button data-t="ocr">${icon("scan")} استخراج النص</button><button data-t="voice">${icon("mic")} الصوت</button><button data-t="recognize">${icon("eye")} التعرف على الملفات</button><button data-t="rephrase">${icon("pen")} صياغة الجمل</button><button data-t="organize">${icon("sort")} ترتيب الملفات</button></div><div id="tool-tab" class="mt"></div></div>`));
  const T = {};
  const st = state.status || {};

  T.ocr = async box => {
    box.innerHTML = `<div class="grid g2"><div class="card"><h3>${icon("scan")} استخراج النص من صورة أو PDF</h3>
      <p class="small muted">صوّر الخطاب أو المعاملة بالجوال أو الماسح، ثم ضع الصورة هنا ليُستخرج نصها العربي والإنجليزي قابلًا للتعديل والنسخ والحفظ. يعمل على جهازك بالكامل.</p>
      <div class="drop" id="oc-drop">${icon("import")}<div>اسحب الصورة أو ملف PDF هنا أو</div><div class="row" style="justify-content:center"><input type="file" id="oc-file" accept="image/*,.pdf,.tif,.tiff" hidden><button class="btn primary" id="oc-pick">اختيار ملف</button></div></div>
      <div class="grid g2 mt"><label class="f">المحرك<select class="in" id="oc-eng"><option value="auto">تلقائي (الأفضل المتاح)</option><option value="tesseract">المحرك المرفق</option><option value="windows">محرك ويندوز</option></select></label>
        <label class="row small" style="align-self:end"><input type="checkbox" id="oc-clean"> تنظيف الخلفية (للصور الباهتة أو المظللة)</label></div>
      <div id="oc-st" class="small muted mt"></div><div id="oc-prev" class="mt"></div></div>
      <div class="card"><h3>النص المستخرج</h3><textarea class="in" id="oc-text" rows="16" placeholder="سيظهر النص هنا… راجعه وصحّح ما يلزم قبل الحفظ."></textarea>
        <div class="row mt"><button class="btn" id="oc-copy">${icon("copy")} نسخ</button><button class="btn" id="oc-save">${icon("book")} حفظ بالمكتبة</button><button class="btn" id="oc-word">${icon("doc")} تصدير وورد</button><button class="btn" id="oc-fix">${icon("pen")} تحسين الصياغة</button></div>
        <div id="oc-out" class="mt"></div></div></div>`;
    GET("/ocr/status").then(s => {
      $("#oc-st", box).innerHTML = s.tesseract ? `${icon("check")} المحرك المرفق جاهز (عربي + إنجليزي)${s.windows_arabic ? " · ومحرك ويندوز العربي متاح" : ""}.`
        : s.windows_arabic ? "يُستخدم محرك ويندوز للتعرف على النص." : `<span style="color:var(--danger,#b00020)">لا يوجد محرك للتعرف على النص في هذه النسخة.</span>`;
    }).catch(() => {});
    const ta = $("#oc-text", box);
    let name = "";
    const run = async f => {
      name = f.name.replace(/\.[^.]+$/, "");
      const prev = $("#oc-prev", box);
      prev.innerHTML = f.type.startsWith("image/") ? `<img class="img-out" style="max-height:260px" src="${URL.createObjectURL(f)}">` : "";
      $("#oc-st", box).innerHTML = `<span class="spin"></span> جارٍ استخراج النص…`;
      try {
        const r = await api("POST", `/ocr/text?name=${encodeURIComponent(f.name)}&engine=${$("#oc-eng", box).value}&clean=${$("#oc-clean", box).checked ? 1 : 0}`, undefined, f);
        ta.value = r.text;
        $("#oc-st", box).textContent = r.text ? `استُخرج ${r.chars} حرفًا من ${r.pages} صفحة خلال ${r.seconds} ث — ${r.engine_label}. راجع النص قبل اعتماده.` : "لم يُعثر على نص واضح. جرّب «تنظيف الخلفية» أو صورة أوضح.";
      } catch (e) { $("#oc-st", box).textContent = e.message; }
    };
    $("#oc-pick", box).onclick = () => $("#oc-file", box).click();
    $("#oc-file", box).onchange = e => { if (e.target.files[0]) run(e.target.files[0]); e.target.value = ""; };
    const drop = $("#oc-drop", box);
    drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) run(e.dataTransfer.files[0]); };
    const need = () => { if (!ta.value.trim()) throw new Error("لا يوجد نص."); };
    $("#oc-copy", box).onclick = () => { navigator.clipboard.writeText(ta.value); toast("نُسخ", "ok"); };
    $("#oc-save", box).onclick = e => busy(e.currentTarget, async () => { need(); await POST("/items", { title: name || "نص مستخرج من صورة", content: ta.value, kind: "scan" }); toast("حُفظ بالمكتبة", "ok"); });
    $("#oc-word", box).onclick = e => busy(e.currentTarget, async () => { need(); $("#oc-out", box).innerHTML = fileCard(await POST("/docs/word", { title: name || "نص مستخرج", text: ta.value })); });
    $("#oc-fix", box).onclick = () => { sessionStorage.setItem("aik3-rephrase", ta.value); go("tools", "rephrase"); };
  };

  T.voice = async box => {
    const vs = await GET("/voice/status");
    box.innerHTML = `<div class="grid g2">
      <div class="card"><h3>${icon("mic")} الإملاء الصوتي</h3>
        ${vs.available ? `<p class="small muted">اضغط زر الميكروفون وتحدث بالعربية، ثم اضغط مرة أخرى. يعمل التعرف على الكلام على جهازك بالكامل دون إنترنت. زر الميكروفون متاح أيضًا في المساعد الذكي وصياغة الجمل.</p>` : `<div class="empty">التعرف على الصوت غير مفعّل في هذه النسخة الخفيفة. لتفعيله انسخ ملف نموذج الصوت <b>ggml-small-q5_1.bin</b> إلى مجلد <b>models</b> داخل مجلد البرنامج ثم أعد تشغيل التطبيق.</div>`}
        <textarea class="in" id="vc-text" rows="9" placeholder="سيظهر النص هنا…"></textarea>
        <div class="row mt" id="vc-acts"><span id="vc-mic"></span><button class="btn" id="vc-speak">${icon("speaker")} استماع</button><button class="btn" id="vc-copy">${icon("copy")} نسخ</button><button class="btn" id="vc-fix">${icon("pen")} تحسين الصياغة</button><button class="btn" id="vc-save">${icon("book")} حفظ بالمكتبة</button></div></div>
      <div class="card"><h3>${icon("import")} تفريغ تسجيل صوتي</h3>
        <p class="small muted">حوّل تسجيل اجتماع أو مكالمة أو ملاحظة صوتية إلى نص يُحفظ في المكتبة ويصبح قابلًا للبحث. الصيغ: MP3 وWAV وM4A وOGG وMP4.</p>
        <label class="f">عنوان (اختياري)<input class="in" id="vf-title" placeholder="مثال: اجتماع القسم الأسبوعي"></label>
        <div class="row mt"><input type="file" id="vf-file" accept="audio/*,video/mp4,.m4a,.mp3,.wav,.ogg" hidden><button class="btn primary" id="vf-pick" ${vs.available ? "" : "disabled"}>${icon("import")} اختيار ملف صوتي</button></div>
        <div id="vf-out" class="mt small"></div>
        <h4 class="mt">القراءة الصوتية</h4><p class="small muted">زر «استماع» يقرأ النص بصوت عربي مثبت على ويندوز (دون إنترنت). إن لم يوجد صوت عربي: الإعدادات ← الوقت واللغة ← الكلام ← إضافة أصوات ← العربية (السعودية).</p></div></div>`;
    const ta = $("#vc-text", box);
    if (vs.available) $("#vc-mic", box).replaceWith(micButton(ta, { label: " تحدّث" })); else $("#vc-mic", box).remove();
    $("#vc-speak", box).onclick = () => ta.value.trim() && speak(ta.value);
    $("#vc-copy", box).onclick = () => { navigator.clipboard.writeText(ta.value); toast("نُسخ", "ok"); };
    $("#vc-fix", box).onclick = () => { sessionStorage.setItem("aik3-rephrase", ta.value); go("tools", "rephrase"); };
    $("#vc-save", box).onclick = e => busy(e.currentTarget, async () => { if (!ta.value.trim()) throw new Error("لا يوجد نص."); await POST("/items", { title: "ملاحظة صوتية " + new Date().toLocaleString("ar-SA-u-nu-latn"), content: ta.value, kind: "audio" }); toast("حُفظ بالمكتبة", "ok"); });
    $("#vf-pick", box).onclick = () => $("#vf-file", box).click();
    $("#vf-file", box).onchange = async e => {
      const f = e.target.files[0]; if (!f) return;
      const out = $("#vf-out", box), btn = $("#vf-pick", box);
      await busy(btn, async () => {
        out.innerHTML = `<span class="spin"></span> جارٍ قراءة الملف…`;
        const wav = await fileToWav(f);
        const mins = Math.round(wav.size / 32000 / 60 * 10) / 10;
        out.innerHTML = `<span class="spin"></span> جارٍ التفريغ (${mins} دقيقة صوت — قد يستغرق وقتًا مقاربًا لطول التسجيل)…`;
        const title = $("#vf-title", box).value.trim() || f.name.replace(/\.[^.]+$/, "");
        const r = await transcribeBlob(wav, "?save=1&title=" + encodeURIComponent(title));
        out.innerHTML = `<b>تم التفريغ وحُفظ في المكتبة</b> (${r.seconds} ثانية)<div class="card mt" style="white-space:pre-wrap;max-height:260px;overflow:auto">${esc(r.text || "لم يُلتقط كلام.")}</div>`;
        ta.value = r.text || "";
      });
      e.target.value = "";
    };
  };

  T.recognize = async box => {
    box.innerHTML = `<div class="grid g2"><div class="card"><h3>${icon("eye")} التعرف على ملف</h3>
      <p class="small muted">ضع أي ملف (Word أو PDF أو صورة ممسوحة أو Excel…) ليحدد نوعه، وموضوعه، وتاريخه، ورقمه، والجهات، ودرجة السرية، والبيانات الحساسة، ويقترح له اسمًا ومجلدًا.</p>
      <div class="drop" id="rc-drop">${icon("import")}<div>اسحب الملف هنا أو</div><div class="row" style="justify-content:center"><input type="file" id="rc-file" hidden><button class="btn primary" id="rc-pick">اختيار ملف</button></div></div>
      <label class="row small mt"><input type="checkbox" id="rc-ai" checked> استخدام الذكاء الاصطناعي للملخص والجهات (أبطأ)</label></div>
      <div class="card"><h3>النتيجة</h3><div id="rc-out"><div class="empty">${icon("eye")}<br>اختر ملفًا</div></div></div></div>`;
    const show = info => {
      const row = (k, v) => v ? `<tr><th style="width:150px">${k}</th><td>${v}</td></tr>` : "";
      const fl = (info.fields || []).slice(0, 12).map(f => `<span class="chip gray" title="${esc(f.label)}">${esc(f.label)}: ${esc(f.value)}</span>`).join(" ");
      const sensNames = { national_id: "رقم هوية", phone: "رقم جوال", iban: "آيبان", email: "بريد إلكتروني", military_no: "رقم عسكري" };
      $("#rc-out", box).innerHTML = `<table class="grid-t">
        ${row("الملف", esc(info.name))}${row("الصيغة", esc(info.kind) + " — " + fmtSize(info.size))}
        ${row("نوع المستند", info.doc_type ? `<b>${esc(info.doc_type)}</b>` : `<span class="muted">غير محدد</span>`)}
        ${row("الموضوع", esc(info.subject || ""))}${row("الجهة المرسلة", esc(info.sender || ""))}${row("المرسل إليه", esc(info.recipient || ""))}
        ${row("السنة", esc([info.hijri_year && info.hijri_year + "هـ", info.gregorian_year && info.gregorian_year + "م"].filter(Boolean).join(" / ") || (info.file_year ? info.file_year + "م (تاريخ الملف)" : "")))}
        ${row("درجة السرية", info.classification ? `<span class="chip" style="background:var(--danger)">${esc(info.classification)}</span>` : "")}
        ${row("بيانات حساسة", (info.sensitive || []).map(k => sensNames[k] || k).join("، "))}
        ${row("الملخص", esc(info.summary || ""))}${row("الإجراء المطلوب", esc(info.action || ""))}
        ${row("كلمات مفتاحية", (info.keywords || []).map(esc).join("، "))}
        ${row("في المكتبة", info.in_library ? "موجود مسبقًا: " + esc(info.in_library.title) : "")}
        ${row("حجم النص", info.has_text ? info.chars + " حرف" : "لا يحتوي نصًا مقروءًا")}</table>
        ${fl ? `<h4 class="mt">القيم المكتشفة</h4><div class="row" style="flex-wrap:wrap;gap:6px">${fl}</div>` : ""}
        ${(info.notes || []).length ? `<div class="small muted mt">${info.notes.map(esc).join("<br>")}</div>` : ""}
        <h4 class="mt">الاسم المقترح</h4><div class="row"><input class="in" id="rc-name" value="${esc(info.suggested_name || "")}" style="flex:1">${info.path ? `<button class="btn" id="rc-rename">إعادة التسمية</button>` : ""}</div>
        <div class="small muted mt">المجلد المقترح: <b>${esc(info.suggested_folder || "")}</b></div>
        ${info.excerpt ? `<details class="mt"><summary class="small">بداية النص</summary><div class="small" style="white-space:pre-wrap">${esc(info.excerpt)}</div></details>` : ""}`;
      if ($("#rc-rename", box)) $("#rc-rename", box).onclick = e => busy(e.currentTarget, async () => { const r = await POST("/recognize/rename", { path: info.path, name: $("#rc-name", box).value }); info.path = r.path; toast("أعيدت التسمية: " + r.name, "ok"); });
    };
    const run = async (fn) => { $("#rc-out", box).innerHTML = `<div class="empty"><span class="spin"></span> جارٍ التعرف…</div>`; try { show(await fn()); } catch (e) { $("#rc-out", box).innerHTML = `<div class="empty">${esc(e.message)}</div>`; } };
    const ai = () => $("#rc-ai", box).checked ? "1" : "0";
    const upload = f => run(() => api("POST", "/recognize/upload?name=" + encodeURIComponent(f.name) + "&ai=" + ai(), undefined, f));
    $("#rc-pick", box).onclick = async () => {
      if (st.windows) return run(async () => { const r = await POST("/recognize/path", { pick: true, ai: ai() === "1" }); if (r.cancelled) throw new Error("لم يُختر ملف."); return r; });
      $("#rc-file", box).click();
    };
    $("#rc-file", box).onchange = e => e.target.files[0] && upload(e.target.files[0]);
    const drop = $("#rc-drop", box);
    drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]); };
  };

  T.rephrase = async box => {
    const modes = await GET("/rephrase/modes");
    box.innerHTML = `<div class="grid g2"><div class="card"><h3>${icon("pen")} النص الأصلي</h3>
      <textarea class="in" id="rp-in" rows="10" placeholder="اكتب أو الصق الجملة أو الفقرة…"></textarea>
      <div class="row mt" style="flex-wrap:wrap;gap:6px">${modes.map((m, i) => `<button class="chip ${i ? "gray" : ""}" data-m="${m.id}" style="cursor:pointer;border:1px solid var(--line)">${esc(m.title)}</button>`).join("")}</div>
      <label class="f mt">تعليمات إضافية (اختياري)<input class="in" id="rp-extra" placeholder="مثال: وجّهها إلى قائد الوحدة"></label>
      <div class="row mt"><span id="rp-mic"></span><span class="spacer"></span><button class="btn primary" id="rp-go">${icon("bolt")} صياغة</button></div></div>
      <div class="card"><h3>النتيجة</h3><div id="rp-out" class="bubble" style="min-height:180px;white-space:pre-wrap"></div><div id="rp-verify" class="mt"></div>
      <div class="row mt"><button class="btn" id="rp-copy">${icon("copy")} نسخ</button><button class="btn" id="rp-use">↩ استخدامها كنص أصلي</button><button class="btn" id="rp-speak">${icon("speaker")} استماع</button><button class="btn" id="rp-letter">${icon("letter")} خطاب رسمي</button></div></div></div>`;
    const inp = $("#rp-in", box), out = $("#rp-out", box);
    inp.value = sessionStorage.getItem("aik3-rephrase") || ""; sessionStorage.removeItem("aik3-rephrase");
    if (st.voice !== false) $("#rp-mic", box).replaceWith(micButton(inp, { label: " إملاء" }));
    let mode = modes[0].id;
    $$("[data-m]", box).forEach(b => b.onclick = () => { mode = b.dataset.m; $$("[data-m]", box).forEach(x => x.classList.toggle("gray", x !== b)); });
    $("#rp-go", box).onclick = e => busy(e.currentTarget, async () => {
      if (!inp.value.trim()) throw new Error("اكتب النص أولًا.");
      let acc = ""; out.textContent = ""; $("#rp-verify", box).innerHTML = "";
      await stream("/rephrase", { text: inp.value, mode, extra: $("#rp-extra", box).value }, {
        token: t => { acc += t.t; out.textContent = acc; },
        status: x => { $("#rp-verify", box).innerHTML = `<span class="spin"></span> <span class="small muted">${esc(x.t)}</span>`; },
        done: d => { out.textContent = d.text; $("#rp-verify", box).innerHTML = verifyBadge(d.verify); },
        error: er => { throw new Error(er.error); },
      });
    });
    $("#rp-copy", box).onclick = () => { navigator.clipboard.writeText(out.textContent); toast("نُسخ", "ok"); };
    $("#rp-use", box).onclick = () => { if (out.textContent) inp.value = out.textContent; };
    $("#rp-speak", box).onclick = () => out.textContent && speak(out.textContent);
    $("#rp-letter", box).onclick = () => { sessionStorage.setItem("aik3-letter-notes", out.textContent || inp.value); go("letters"); };
  };

  T.organize = async box => {
    const hist = await GET("/organize/history");
    box.innerHTML = `<div class="grid g2"><div class="card"><h3>${icon("sort")} ترتيب مجلد</h3>
      <p class="small muted">يقرأ الملفات ويحدد نوعها (محضر، برقية، خطاب، كشف…) وسنتها، ثم ينقلها إلى مجلدات فرعية داخل المجلد نفسه. تُعرض المعاينة أولًا، ولا يُنقل شيء حتى تضغط «تنفيذ»، ويمكن التراجع لاحقًا. لا يُسمح بمجلدات النظام.</p>
      <label class="f">المجلد<div class="row" style="gap:6px"><input class="in" id="og-folder" style="direction:ltr;flex:1" placeholder="C:\\Users\\...\\Documents\\المعاملات"><button class="btn" id="og-pick" type="button">${icon("folder")} اختيار…</button></div></label>
      <div class="grid g2 mt"><label class="f">طريقة الترتيب<select class="in" id="og-by"><option value="type">حسب نوع المستند</option><option value="year">حسب السنة</option><option value="type_year">النوع ثم السنة</option><option value="year_type">السنة ثم النوع</option><option value="ext">حسب صيغة الملف</option></select></label>
        <div><label class="row small"><input type="checkbox" id="og-rename"> تسمية الملفات بأسماء واضحة (النوع - الموضوع - الرقم - التاريخ)</label>
        <label class="row small"><input type="checkbox" id="og-rec"> تضمين المجلدات الفرعية</label></div></div>
      <div class="row mt"><button class="btn primary" id="og-plan">${icon("eye")} معاينة</button></div>
      <h4 class="mt">عمليات سابقة</h4><div id="og-hist" class="small">${hist.length ? hist.map(b => `<div class="row" style="padding:4px 0;border-bottom:1px solid var(--line)"><span style="flex:1">${esc(fmtDate(b.ts))} — ${b.n} ملف — <span style="direction:ltr;display:inline-block">${esc(b.folder)}</span></span>${b.undone >= b.n ? `<span class="chip gray">تم التراجع</span>` : `<button class="btn sm" data-undo="${esc(b.batch)}">تراجع</button>`}</div>`).join("") : `<span class="muted">لا توجد عمليات.</span>`}</div></div>
      <div class="card"><h3>المعاينة</h3><div id="og-out"><div class="empty">${icon("sort")}<br>اختر مجلدًا ثم اضغط «معاينة»</div></div></div></div>`;
    $("#og-pick", box).onclick = e => busy(e.currentTarget, async () => {
      if (!st.windows) throw new Error("اختيار المجلد متاح على ويندوز؛ اكتب المسار يدويًا.");
      const r = await POST("/organize/pick"); if (r.path) $("#og-folder", box).value = r.path;
    });
    $$("[data-undo]", box).forEach(b => b.onclick = () => busy(b, async () => { const r = await POST("/organize/undo", { batch: b.dataset.undo }); toast("أعيد " + r.restored + " ملف إلى مكانه" + (r.errors.length ? " — تعذر " + r.errors.length : ""), "ok"); T.organize(box); }));
    $("#og-plan", box).onclick = e => busy(e.currentTarget, async () => {
      const pl = await POST("/organize/plan", { folder: $("#og-folder", box).value.trim(), by: $("#og-by", box).value, rename: $("#og-rename", box).checked, recursive: $("#og-rec", box).checked });
      const o = $("#og-out", box);
      if (!pl.moves.length) { o.innerHTML = `<div class="empty">المجلد مرتب بالفعل — لا يوجد ما يُنقل (${pl.kept} ملف في مكانه).</div>`; return; }
      o.innerHTML = `<div class="row" style="flex-wrap:wrap;gap:6px">${Object.entries(pl.summary).map(([k, n]) => `<span class="chip">${esc(k)}: ${n}</span>`).join("")}</div>
        <div style="max-height:420px;overflow:auto" class="mt"><table class="grid-t"><tr><th><input type="checkbox" id="og-all" checked></th><th>الملف</th><th>ينقل إلى</th></tr>
        ${pl.moves.map(m => `<tr><td><input type="checkbox" data-i="${m.i}" checked></td><td class="small"><bdi dir="rtl">${esc(m.rel_src.split(/[\\/]/).join(" ‹ "))}</bdi></td><td class="small"><b><bdi dir="rtl">${esc(m.rel_dst.split(/[\\/]/).join(" ‹ "))}</bdi></b><div class="muted">${esc(m.reason)}${m.renamed ? " — اسم جديد" : ""}</div></td></tr>`).join("")}</table></div>
        ${pl.limited ? `<div class="small muted">عُرضت أول 1500 ملف فقط.</div>` : ""}
        <div class="row mt"><button class="btn primary" id="og-apply">${icon("check")} تنفيذ الترتيب (${pl.moves.length})</button></div>`;
      $("#og-all", o).onchange = ev => $$("[data-i]", o).forEach(c => c.checked = ev.target.checked);
      $("#og-apply", o).onclick = ev => busy(ev.currentTarget, async () => {
        const only = $$("[data-i]", o).filter(c => c.checked).map(c => +c.dataset.i);
        if (!only.length) throw new Error("لم تختر أي ملف.");
        if (!confirm(`نقل ${only.length} ملف إلى مجلدات فرعية؟ يمكنك التراجع لاحقًا.`)) return;
        const r = await POST("/organize/apply", { plan_id: pl.plan_id, only });
        toast(`رُتّب ${r.moved} ملف` + (r.errors.length ? ` — تعذر ${r.errors.length}` : ""), "ok");
        T.organize(box);
      });
    });
  };

  const tabs = $$(".tabs button", view);
  tabs.forEach(b => b.onclick = () => { tabs.forEach(x => x.classList.toggle("active", x === b)); T[b.dataset.t]($("#tool-tab")).catch(e => toast(e.message, "err")); });
  (tabs.find(b => b.dataset.t === start) || tabs[0]).click();
};

/* ------------------------------------------------------------ reports */
VIEWS.reports = async view => {
  view.append(h(`<div><div class="card"><div class="row" style="flex-wrap:wrap;gap:10px">
      <div class="tabs" id="rp-per" style="margin:0"><button data-p="week">آخر 7 أيام</button><button data-p="month">هذا الشهر</button><button data-p="last_month">الشهر الماضي</button><button data-p="year">هذا العام</button><button data-p="custom">فترة محددة</button></div>
      <span id="rp-custom" class="row hidden"><input type="date" class="in" id="rp-a" style="width:auto"> إلى <input type="date" class="in" id="rp-b" style="width:auto"><button class="btn sm" id="rp-show">عرض</button></span>
      <span class="spacer"></span><button class="btn primary" id="rp-build">${icon("doc")} تصدير التقرير (وورد + PDF)</button></div>
      <div id="rp-files" class="mt"></div></div>
    <div id="rp-body" class="mt"></div></div>`));
  let period = "week";
  const q = () => `period=${period}` + (period === "custom" ? `&start=${$("#rp-a").value}&end=${$("#rp-b").value}` : "");
  const tile = (n, label, prev) => {
    const d = n - prev;
    const tr = !prev && !n ? "" : d > 0 ? `<span class="small" style="color:#0f7a3a">▲ ${d}</span>` : d < 0 ? `<span class="small" style="color:#b00020">▼ ${-d}</span>` : `<span class="small muted">=</span>`;
    return `<div class="card rp-tile"><div class="small muted">${esc(label)}</div><div style="font-size:28px;font-weight:700">${n}</div>${tr}</div>`;
  };
  const bars = (rows, key, lbl) => {
    const max = Math.max(1, ...rows.map(r => r[key]));
    return rows.map(r => `<div class="row" style="gap:8px;margin:3px 0"><span class="small" style="width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(r[lbl])}">${esc(r[lbl])}</span>
      <div style="flex:1;background:rgba(30,90,170,.08);border-radius:6px;height:14px"><div style="width:${100 * r[key] / max}%;background:var(--primary,#1f5fa8);height:14px;border-radius:6px"></div></div><b class="small" style="width:36px">${r[key]}</b></div>`).join("");
  };
  const load = async () => {
    const r = await GET("/reports?" + q());
    const T = r.totals, P = r.previous, L = r.labels;
    const main = ["items_added", "letters", "outputs", "forms_filled", "questions", "briefings", "ocr", "files_organized"];
    const maxD = Math.max(1, ...r.daily.map(d => d.count));
    $("#rp-body").innerHTML = `<h3 style="margin:4px 0 10px">${esc(r.label)}</h3>
      <div class="grid g4">${main.map(k => tile(T[k], L[k], P[k])).join("")}</div>
      <div class="grid g2 mt">
        <div class="card"><h3>${icon("chart")} النشاط ${r.by_month ? "الشهري" : "اليومي"}</h3>
          <div style="display:flex;align-items:flex-end;gap:4px;height:180px;direction:ltr">${r.daily.map(d => `<div title="${esc(d.day)}: ${d.count}" style="flex:1;display:flex;flex-direction:column;justify-content:flex-end;height:100%"><div style="height:${100 * d.count / maxD}%;min-height:${d.count ? 3 : 0}px;background:var(--primary,#1f5fa8);border-radius:4px 4px 0 0"></div></div>`).join("")}</div>
          <div style="display:flex;gap:4px;direction:ltr">${r.daily.map((d, i) => `<div class="small muted" style="flex:1;text-align:center;font-size:10px">${r.daily.length <= 12 || i % Math.ceil(r.daily.length / 10) === 0 ? esc(d.label) : ""}</div>`).join("")}</div>
          <p class="small muted">العمليات في سجل الأمان: <b>${T.operations}</b> (الفترة السابقة: ${P.operations})</p></div>
        <div class="card"><h3>${icon("book")} ما أُضيف إلى المكتبة حسب النوع</h3>${Object.keys(r.kinds).length ? bars(Object.entries(r.kinds).map(([k, v]) => ({ k, v })), "v", "k") : `<div class="empty">لا إضافات في هذه الفترة</div>`}
          <p class="small muted mt">المكتبة كاملة: ${r.library.total} عنصرًا.</p></div>
        <div class="card"><h3>${icon("users")} النشاط حسب المستخدم</h3>${r.by_user.length ? bars(r.by_user, "count", "user") : `<div class="empty">لا يوجد نشاط</div>`}</div>
        <div class="card"><h3>${icon("bolt")} أكثر العمليات تكرارًا</h3>${r.top_actions.length ? bars(r.top_actions, "count", "action") : `<div class="empty">لا يوجد نشاط</div>`}</div>
      </div>
      ${r.recent.length ? `<div class="card mt"><h3>آخر ما أُضيف</h3><table class="grid-t"><thead><tr><th>العنوان</th><th>النوع</th><th>التاريخ</th></tr></thead><tbody>${r.recent.map(x => `<tr><td>${esc(x.title)}</td><td class="small">${esc(x.kind)}</td><td class="small">${fmtDate(x.created)}</td></tr>`).join("")}</tbody></table></div>` : ""}
      <p class="small muted mt">الأرقام محسوبة من سجلات هذا الجهاز فقط (المكتبة، النماذج، الإيجازات، المحادثات وسجل العمليات)، وتُقارن بالفترة السابقة المماثلة.</p>`;
  };
  const tabs = $$("#rp-per button");
  tabs.forEach(b => b.onclick = () => {
    tabs.forEach(x => x.classList.toggle("active", x === b)); period = b.dataset.p;
    $("#rp-custom").classList.toggle("hidden", period !== "custom");
    if (period !== "custom") load().catch(e => toast(e.message, "err"));
  });
  const today = new Date(), iso = d => d.toISOString().slice(0, 10);
  $("#rp-b").value = iso(today); $("#rp-a").value = iso(new Date(today - 29 * 864e5));
  $("#rp-show").onclick = () => load().catch(e => toast(e.message, "err"));
  $("#rp-build").onclick = e => busy(e.currentTarget, async () => {
    const body = { period }; if (period === "custom") { body.start = $("#rp-a").value; body.end = $("#rp-b").value; }
    const r = await POST("/reports/build", body);
    $("#rp-files").innerHTML = `<div class="grid g2">${Object.values(r.files).map(f => fileCard(f)).join("")}</div>`;
    toast("أُنشئ التقرير", "ok");
  });
  tabs[0].click();
};

/* ------------------------------------------------------------ settings */
VIEWS.settings = async view => {
  const [s, st] = await Promise.all([GET("/settings"), GET("/status")]);
  const e = st.engine;
  view.append(h(`<div class="grid g2">
    <div class="card"><h3>${icon("letter")} بيانات الجهة (تظهر في الخطابات والترويسة)</h3>
      <div class="grid g2"><label class="f">اسم الجهة<input class="in" data-s="org_name" value="${esc(s.org_name)}"></label><label class="f">الإدارة / القسم<input class="in" data-s="org_unit" value="${esc(s.org_unit)}"></label>
      <label class="f">اسم الموقّع<input class="in" data-s="signer_name" value="${esc(s.signer_name)}"></label><label class="f">منصب الموقّع<input class="in" data-s="signer_title" value="${esc(s.signer_title)}"></label>
      <label class="f">المدينة<input class="in" data-s="city" value="${esc(s.city)}"></label>
      <label class="f">نمط المراسلات<select class="in" data-s="correspondence_style"><option value="civil">مدني / إداري</option><option value="military">عسكري</option></select></label>
      <label class="f">رتبة الموقّع<input class="in" data-s="signer_rank" value="${esc(s.signer_rank)}" placeholder="مثال: عقيد"></label>
      <label class="f">الرقم العسكري للموقّع<input class="in" data-s="military_no" value="${esc(s.military_no)}"></label>
      <label class="f">درجة السرية الافتراضية<select class="in" data-s="classification">${["عادي", "محدود", "سري", "سري للغاية"].map(c => `<option>${c}</option>`).join("")}</select></label>
      <label class="f">الأسبقية (تظهر مع السرية تحت الشعار)<select class="in" data-s="priority">${["عادي", "عاجل", "فوري"].map(c => `<option>${c}</option>`).join("")}</select></label></div>
      <label class="f mt">ترويسة الخطابات (الجهات بالتسلسل — سطر لكل جهة)<textarea class="in" data-s="letterhead" rows="5" placeholder="المملكة العربية السعودية&#10;وزارة الدفاع&#10;رئاسة هيئة الأركان العامة&#10;...">${esc(s.letterhead || "")}</textarea></label>
      <div class="grid g2 mt"><label class="row small"><input type="checkbox" data-s="arabic_digits" ${s.arabic_digits ? "checked" : ""}> أرقام عربية في المستندات (١٢٣)</label>
        <label class="row small"><input type="checkbox" data-s="signer_block" ${s.signer_block !== false ? "checked" : ""}> إضافة توقيع الموقّع تلقائيًا (الرتبة/الاسم/المنصب)</label></div>
      <div class="row end mt"><button class="btn primary" id="s-save">${icon("check")} حفظ</button></div></div>
    <div class="card"><h3>${icon("image")} شعار الجهة والخلفية</h3>
      <div class="row" style="align-items:flex-start"><div id="lg-prev" style="width:120px;height:120px;border:1px dashed var(--line);border-radius:12px;display:grid;place-items:center;background:var(--panel-2)"></div>
        <div style="flex:1"><p class="small muted" style="margin-top:0">ارفع شعار جهتك (PNG بخلفية شفافة يفضّل). يُحفظ على هذا الجهاز فقط، ويظهر في الشريط الجانبي وخلفية الواجهة وترويسة الخطابات والشهادات.</p>
        <div class="row"><input type="file" id="lg-file" accept="image/png,image/jpeg,image/webp" hidden><button class="btn primary" id="lg-up">${icon("import")} رفع شعار الجهة</button><button class="btn danger" id="lg-del">${icon("trash")} إزالة</button></div></div></div>
      <div class="row mt" style="align-items:flex-start"><div id="lg2-prev" style="width:120px;height:80px;border:1px dashed var(--line);border-radius:12px;display:grid;place-items:center;background:var(--panel-2)"></div>
        <div style="flex:1"><p class="small muted" style="margin-top:0">شعار ثانٍ (اختياري) يظهر في الزاوية المقابلة لشرائح الإيجاز، مثل شعار الوزارة.</p>
        <div class="row"><input type="file" id="lg2-file" accept="image/png,image/jpeg,image/webp" hidden><button class="btn" id="lg2-up">${icon("import")} رفع الشعار الثاني</button><button class="btn danger" id="lg2-del">${icon("trash")}</button></div></div></div>
      <div class="grid g2 mt"><label class="row small"><input type="checkbox" data-s="show_watermark" ${s.show_watermark !== false ? "checked" : ""}> إظهار الشعار كخلفية للواجهة</label>
        <label class="row small"><input type="checkbox" data-s="logo_in_letters" ${s.logo_in_letters !== false ? "checked" : ""}> وضع الشعار في ترويسة الخطابات</label></div>
      <label class="f mt">شفافية الخلفية<input type="range" min="0.02" max="0.25" step="0.01" data-s="watermark_opacity" value="${esc(s.watermark_opacity ?? 0.06)}"></label>
      <div class="row end mt"><button class="btn primary" id="s-save4">${icon("check")} حفظ</button></div></div>
    <div class="card"><h3>${icon("bolt")} النموذج الذكي</h3>
      <div class="row"><span class="chip ${e.status === "ready" ? "" : "gray"}">${{ ready: "جاهز", starting: "يُحمَّل", stopped: "متوقف", error: "خطأ" }[e.status]}</span><b>${esc(e.model || "—")}</b><span class="spacer"></span><button class="btn sm" id="eng-restart">إعادة تشغيل</button></div>
      ${e.error ? `<div class="small mt" style="color:var(--danger)">${esc(e.error)}</div>` : ""}
      <div class="grid g3 mt"><label class="f">عدد الأنوية (0 = تلقائي)<input class="in" type="number" data-s="threads" value="${esc(s.threads)}"></label><label class="f">طول السياق<select class="in" data-s="ctx_size">${[4096, 8192, 16384, 32768].map(n => `<option ${+s.ctx_size === n ? "selected" : ""}>${n}</option>`).join("")}</select></label><label class="f">الإبداع (0-1)<input class="in" type="number" step="0.1" min="0" max="1" data-s="temperature" value="${esc(s.temperature)}"></label></div>
      <label class="f mt">ملف نموذج مخصص (.gguf) <span>— مسار ملف على جهازك وليس رابطًا؛ اتركه فارغًا لاستخدام المرفق</span>
        <div class="row" style="gap:6px"><input class="in" id="mdl-path" data-s="model_path" value="${esc(s.model_path)}" placeholder="C:\\Models\\Qwen3.5-4B-Q4_K_M.gguf" style="direction:ltr;flex:1"><button class="btn" id="mdl-pick" type="button">${icon("folder")} اختيار ملف…</button></div></label>
      <div class="row end mt"><button class="btn" id="mdl-bench">${icon("bolt")} اختبار السرعة</button><button class="btn primary" id="s-save2">${icon("check")} حفظ وتطبيق</button></div>
      <div id="mdl-bench-out" class="small mt"></div></div>
    <div class="card"><h3>${icon("bolt")} مدير النماذج</h3><div id="mdl-mgr" class="small">جارٍ فحص الجهاز…</div></div>
    <div class="card"><h3>${icon("scan")} التعرف على النص (OCR) والمسح</h3><div id="ocr-st" class="small">جارٍ الفحص…</div>
      <div class="row mt"><button class="btn" id="ocr-install">تثبيت حزمة التعرف على النص العربي</button></div>
      <div class="small muted mt">يعتمد التطبيق على محرك التعرف المدمج في ويندوز والماسح عبر WIA — لا يحتاج برامج إضافية.</div></div>
    <div class="card"><h3>${icon("image")} مولّد الصور (اختياري)</h3>
      <label class="f">مسار sd.exe (stable-diffusion.cpp)<input class="in" data-s="sd_exe" value="${esc(s.sd_exe)}" style="direction:ltr"></label>
      <label class="f mt">ملف النموذج (.gguf / .safetensors)<input class="in" data-s="sd_model" value="${esc(s.sd_model)}" style="direction:ltr"></label>
      <div class="row end mt"><button class="btn primary" id="s-save3">${icon("check")} حفظ</button></div></div>
    <div class="card"><h3>${icon("folder")} البيانات والنسخ الاحتياطي</h3>
      <div class="small">مجلد البيانات والمكتبة: <code style="direction:ltr;display:inline-block">${esc(st.data_dir)}</code></div>
      <div class="small mt">مجلد الملفات المُنشأة: <code style="direction:ltr;display:inline-block">${esc(st.output_dir)}</code></div>
      <p class="small muted">النسخة الاحتياطية تشمل: المكتبة والملفات، النماذج والصيغ المحفوظة، الذاكرة والمصطلحات، الإيجازات، الشعارات، والإعدادات — لنقلها إلى جهاز آخر في ملف واحد.</p>
      <div class="grid g2"><label class="f">كلمة مرور لتشفير النسخة (اختياري، 6 أحرف فأكثر)<input class="in" type="password" id="bk-pw" autocomplete="new-password"></label>
        <label class="row small" style="align-self:end"><input type="checkbox" id="bk-models"> تضمين النماذج الإضافية (حجم كبير)</label></div>
      <div class="row mt"><button class="btn primary" id="bk">${icon("import")} إنشاء نسخة احتياطية</button></div><div id="bk-out" class="mt"></div>
      <h4 class="mt">استعادة نسخة احتياطية</h4>
      ${st.restore_pending ? `<div class="row"><span class="chip">استعادة جاهزة — أعد تشغيل التطبيق لتطبيقها</span><button class="btn sm" id="rs-cancel">إلغاء الاستعادة</button></div>` : ""}
      <p class="small muted">تُستبدل بيانات هذا الجهاز بمحتوى النسخة عند إعادة التشغيل، وتُحفظ بياناتك الحالية تلقائيًا في مجلد <code>before-restore</code> داخل مجلد البيانات.</p>
      <div class="grid g2"><label class="f">كلمة مرور النسخة (إن كانت محمية)<input class="in" type="password" id="rs-pw" autocomplete="off"></label></div>
      <div class="row mt"><input type="file" id="rs-file" accept=".zip,.aik3backup" hidden><button class="btn" id="rs-btn">${icon("folder")} اختيار ملف النسخة واستعادتها</button></div><div id="rs-out" class="small mt"></div></div>
    <div class="card" id="tk-card"><h3>${icon("drive")} حزمة النقل — ملف واحد لأي جهاز</h3>
      <p class="small muted">تجمع البرنامج كاملًا مع بياناتك (مشفرة) في ملف واحد. انقله بفلاشة إلى الجهاز الجديد، فك ضغطه، وشغّل <b>AIK3.exe</b> — دون تثبيت. عند أول تشغيل يطلب كلمة مرور الحزمة ويستعيد كل بياناتك.</p>
      <div class="grid g2"><label class="f">كلمة مرور الحزمة (8 أحرف فأكثر)<input class="in" type="password" id="tk-pw" autocomplete="new-password"></label>
        <label class="f">تأكيد كلمة المرور<input class="in" type="password" id="tk-pw2" autocomplete="new-password"></label></div>
      <div class="row mt"><button class="btn primary" id="tk-go">${icon("drive")} إنشاء حزمة النقل</button><span class="small muted" id="tk-note"></span></div>
      <div id="tk-out" class="mt small"></div></div>
    <div class="card"><h3>${icon("gear")} حول التطبيق</h3><div class="row"><img src="/static/logo.png" style="width:56px;height:56px"><div><b>ك3 — المساعد الذكي والمكتبة</b><div class="small muted">الإصدار ${esc(window.AIK3.version)} (نسخة تجريبية)</div></div></div>
      <p class="small"><b>${esc(st.copyright || "© 2026 ناصر مشيخي — جميع الحقوق محفوظة")}</b><br>يعمل محليًا بالكامل: لا تُرسل بياناتك لأي جهة. جدار ويندوز يمنع المحرك من الاتصال بالإنترنت.</p>
      <div class="row"><label class="f">المظهر<select class="in" data-s="theme"><option value="auto">تلقائي</option><option value="light">فاتح</option><option value="dark">داكن</option></select></label><span class="spacer"></span><button class="btn danger" id="quit">إغلاق التطبيق</button></div></div></div>`));
  // ---- transfer kit
  const tkPoll = async () => {
    const t = await GET("/transfer/status").catch(() => null); if (!t || !$("#tk-out")) return;
    $("#tk-note").textContent = t.program_available ? "" : "(تشغيل تطويري: ستُنشأ حزمة بيانات فقط)";
    if (t.running) {
      const pct = t.total ? Math.round(100 * t.done / t.total) : 0;
      $("#tk-out").innerHTML = `<div class="row"><span class="spin"></span> ${esc(t.stage)} ${t.total ? pct + "%" : ""}</div><div class="bar mt"><i style="width:${pct}%"></i></div>`;
      setTimeout(tkPoll, 1000);
    } else if (t.error) $("#tk-out").innerHTML = `<span style="color:#b00020">${esc(t.error)}</span>`;
    else if (t.result) $("#tk-out").innerHTML = fileCard({ path: t.result.path, name: t.result.name, url: `/files?t=${TOKEN}&path=${encodeURIComponent(t.result.path)}`, ext: "" }) + `<p class="small">الحجم: ${fmtSize(t.result.size)}. ${t.result.program ? "انسخ هذا الملف إلى الجهاز الجديد وفك ضغطه ثم شغّل AIK3.exe." : "استعِدها من «استعادة نسخة احتياطية» على الجهاز الآخر."} احفظ كلمة المرور في مكان آمن؛ لا يمكن استرجاع البيانات بدونها.</p>`;
  };
  if ($("#tk-go")) {
    $("#tk-go").onclick = e => busy(e.currentTarget, async () => {
      const pw = $("#tk-pw").value;
      if (pw !== $("#tk-pw2").value) throw new Error("كلمتا المرور غير متطابقتين.");
      await POST("/transfer/kit", { password: pw, program: true }); tkPoll();
    });
    if (st.role && st.role !== "admin") $("#tk-card").innerHTML = `<h3>${icon("drive")} حزمة النقل</h3><p class="small muted">متاحة للمسؤول فقط.</p>`;
    else tkPoll();
  }
  $("[data-s=theme]").value = s.theme || "auto";
  $("[data-s=correspondence_style]").value = s.correspondence_style || "civil";
  $("[data-s=classification]").value = s.classification || "عادي";
  $("[data-s=priority]").value = s.priority || "عادي";
  const save = btn => busy(btn, async () => {
    const d = {};
    $$("[data-s]").forEach(i => d[i.dataset.s] = i.type === "checkbox" ? i.checked : (i.type === "number" || i.type === "range" || i.dataset.s === "ctx_size") ? +i.value : i.value);
    state.settings = await POST("/settings", d); applyTheme(d.theme); await refreshStatus(); applyBranding(); toast("حُفظت الإعدادات", "ok");
  });
  $("#s-save").onclick = e => save(e.currentTarget); $("#s-save2").onclick = e => save(e.currentTarget); $("#s-save3").onclick = e => save(e.currentTarget); $("#s-save4").onclick = e => save(e.currentTarget);
  $("[data-s=watermark_opacity]").oninput = e => { $("#watermark").style.opacity = e.target.value; };
  const showLogo = () => { const lg = (state.status || {}).org_logo; $("#lg-prev").innerHTML = lg ? `<img src="${esc(lg.url)}" style="max-width:110px;max-height:110px">` : `<span class="small muted">لا يوجد</span>`; };
  showLogo();
  $("#lg-up").onclick = () => $("#lg-file").click();
  $("#lg-file").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { await api("POST", "/branding/logo", undefined, f); await refreshStatus(); applyBranding(); showLogo(); toast("رُفع شعار الجهة", "ok"); } catch (er) { toast(er.message, "err"); } };
  $("#lg-del").onclick = async () => { if (!confirm("إزالة شعار الجهة؟")) return; await DEL("/branding/logo"); await refreshStatus(); applyBranding(); showLogo(); };
  const showLogo2 = () => { const lg = (state.status || {}).org_logo2; $("#lg2-prev").innerHTML = lg ? `<img src="${esc(lg.url)}" style="max-width:110px;max-height:72px">` : `<span class="small muted">لا يوجد</span>`; };
  showLogo2();
  $("#lg2-up").onclick = () => $("#lg2-file").click();
  $("#lg2-file").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { await api("POST", "/branding/logo2", undefined, f); await refreshStatus(); showLogo2(); toast("رُفع الشعار الثاني", "ok"); } catch (er) { toast(er.message, "err"); } };
  $("#lg2-del").onclick = async () => { await DEL("/branding/logo2"); await refreshStatus(); showLogo2(); };
  $("[data-s=theme]").onchange = e => save(e.currentTarget);
  $("#eng-restart").onclick = e => busy(e.currentTarget, async () => { await POST("/engine/restart"); toast("يعاد تشغيل النموذج…"); });
  $("#bk").onclick = e => busy(e.currentTarget, async () => {
    const pw = $("#bk-pw").value;
    if (pw && pw.length < 6) throw new Error("كلمة المرور قصيرة (6 أحرف على الأقل).");
    $("#bk-out").innerHTML = fileCard(await POST("/backup", { password: pw, include_models: $("#bk-models").checked }));
    if (pw) toast("احفظ كلمة المرور في مكان آمن — لا يمكن استعادة النسخة بدونها.", "ok");
  });
  const restoreDone = r => { $("#rs-out").innerHTML = `<b>${esc(r.message)}</b><br>إصدار النسخة: ${esc(r.version || "")} — تاريخها: ${esc(fmtDate(r.created))}`; refreshStatus(); };
  const rsHeaders = () => ({ "X-Backup-Password": encodeURIComponent($("#rs-pw").value || "") });
  $("#rs-btn").onclick = e => busy(e.currentTarget, async () => {
    if (!confirm("استعادة نسخة احتياطية ستستبدل بيانات هذا الجهاز عند إعادة التشغيل (مع حفظ نسخة من بياناتك الحالية). متابعة؟")) return;
    if (st.windows) {
      const p = (await POST("/restore/pick")).path;
      if (!p) return;
      restoreDone(await api("POST", "/restore", { path: p }, undefined, rsHeaders()));
    } else $("#rs-file").click();
  });
  $("#rs-file").onchange = async e => { const f = e.target.files[0]; if (!f) return; try { restoreDone(await api("POST", "/restore", undefined, f, rsHeaders())); } catch (er) { toast(er.message, "err"); } };
  if ($("#rs-cancel")) $("#rs-cancel").onclick = async () => { await DEL("/restore"); toast("أُلغيت الاستعادة", "ok"); go("settings"); };
  // ---- model manager
  $("#mdl-pick").onclick = e => busy(e.currentTarget, async () => {
    if (!st.windows) throw new Error("اختيار الملف متاح على ويندوز؛ اكتب المسار يدويًا.");
    const p = (await POST("/models/pick")).path; if (p) $("#mdl-path").value = p;
  });
  $("#mdl-bench").onclick = e => busy(e.currentTarget, async () => {
    $("#mdl-bench-out").textContent = "جارٍ القياس… (قد يستغرق دقيقة)";
    const b = await POST("/models/benchmark");
    $("#mdl-bench-out").innerHTML = `النموذج <b>${esc(b.model || "")}</b>: <b>${b.tokens_per_sec}</b> رمز/ثانية — <b>${esc(b.verdict)}</b> (قراءة الطلب ${b.prompt_ms} ملي ثانية، الإجمالي ${b.seconds} ثانية)`;
  });
  const useModel = (path, btn) => busy(btn, async () => {
    const r = await POST("/models/select", { path });
    $("#mdl-path").value = path; state.settings.model_path = path;
    toast("يُحمَّل النموذج: " + (r.engine.model || "المرفق"), "ok"); await refreshStatus(); loadModels();
  });
  const copyText = async txt => { try { await navigator.clipboard.writeText(txt); } catch { const t = document.createElement("textarea"); t.value = txt; document.body.append(t); t.select(); document.execCommand("copy"); t.remove(); } toast("نُسخ الرابط — الصقه في المتصفح لتنزيل الملف", "ok"); };
  const loadModels = async () => {
    const m = await GET("/models"), box = $("#mdl-mgr");
    const cur = (m.current || "").toLowerCase();
    box.innerHTML = `<div>المعالج: <b style="direction:ltr;display:inline-block">${esc(m.cpu || "—")}</b> — ${m.cores} نواة — الذاكرة: <b>${m.ram_gb || "؟"} جيجابايت</b>${m.best ? ` — الأنسب لجهازك: <b>${esc(m.best)}</b>` : ""}</div>
      <h4 class="mt">النماذج الموجودة على هذا الجهاز</h4>
      ${m.found.length ? `<table class="grid-t"><tr><th>الملف</th><th>الحجم</th><th></th></tr>${m.found.map((f, i) => `<tr><td style="direction:ltr;text-align:right"><b>${esc(f.name)}</b>${f.bundled ? ` <span class="chip gray">المرفق</span>` : ""}${f.valid ? "" : ` <span class="chip gray">غير صالح</span>`}<div class="muted" style="font-size:11px">${esc(f.path)}</div></td><td>${f.size_gb} ج.ب</td>
        <td>${f.path.toLowerCase() === cur ? `<span class="chip">قيد الاستخدام</span>` : f.valid ? `<button class="btn sm" data-use="${i}">استخدام</button>` : ""}</td></tr>`).join("")}</table>` : `<div class="muted">لم يُعثر على نماذج إضافية في مجلد التنزيلات أو المستندات أو سطح المكتب أو C:\\Models.</div>`}
      <div class="row mt"><button class="btn sm" id="mdl-default">العودة إلى النموذج المرفق</button><button class="btn sm" id="mdl-rescan">إعادة البحث</button></div>
      <h4 class="mt">نماذج موصى بها (تنزيل يدوي من جهاز متصل بالإنترنت)</h4>
      ${m.recommended.map((r, i) => `<div style="padding:10px;margin:6px 0;border:1px solid var(--line);border-radius:10px;${r.fits ? "" : "opacity:.6"}"><div class="row"><b>${esc(r.name)}</b><span class="chip gray">${r.size_gb} ج.ب</span><span class="chip ${r.fits ? "" : "gray"}">يحتاج ${r.min_ram} ج.ب رام${r.fits ? " ✔" : " — ذاكرتك لا تكفي"}</span><span class="spacer"></span><button class="btn sm" data-copy="${i}">نسخ رابط التنزيل</button></div>
        <div class="muted" style="margin-top:4px">${esc(r.note)}</div><code style="direction:ltr;display:block;font-size:11px;word-break:break-all;margin-top:4px">${esc(r.url)}</code></div>`).join("")}
      <div class="muted mt">الخطوات: ١) نزّل الملف ٢) ضعه في <code>C:\\Models</code> أو مجلد التنزيلات ٣) اضغط «إعادة البحث» ثم «استخدام». يمكن نقله بذاكرة USB إلى الأجهزة غير المتصلة بالإنترنت.</div>`;
    box.querySelectorAll("[data-use]").forEach(b => b.onclick = () => useModel(m.found[+b.dataset.use].path, b));
    box.querySelectorAll("[data-copy]").forEach(b => b.onclick = () => copyText(m.recommended[+b.dataset.copy].url));
    $("#mdl-default").onclick = e => useModel("", e.currentTarget);
    $("#mdl-rescan").onclick = e => busy(e.currentTarget, loadModels);
  };
  loadModels().catch(er => { $("#mdl-mgr").textContent = er.message; });
  $("#quit").onclick = async () => { if (confirm("إغلاق التطبيق؟")) { await POST("/quit"); document.body.innerHTML = `<div class="empty" style="padding-top:30vh">أُغلق التطبيق. يمكنك إغلاق هذه النافذة.</div>`; window.close(); } };
  $("#ocr-install").onclick = e => busy(e.currentTarget, async () => toast((await POST("/ocr/install")).message, "ok"));
  GET("/ocr/langs").then(l => { $("#ocr-st").innerHTML = !st.windows ? "متاح على ويندوز فقط." : l.length ? `لغات التعرف المثبتة: <b>${esc(l.join("، "))}</b> ${l.some(x => x.startsWith("ar")) ? "✔ العربية مدعومة" : `<br><span style="color:var(--danger)">العربية غير مثبتة — اضغط الزر أدناه أو ثبّت اللغة العربية من إعدادات ويندوز.</span>`}` : "لم يُعثر على محرك تعرف."; }).catch(() => {});
};

/* ------------------------------------------------------------ boot */
(async function boot() {
  buildNav();
  try { const s = await GET("/settings"); state.settings = s; applyTheme(s.theme); } catch {}
  await refreshStatus();
  applyBranding();
  showNotice();   // shown every time the app opens
  route();
})();
