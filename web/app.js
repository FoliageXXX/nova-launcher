/* Nova launcher front-end */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const S = {
  apps: [],
  meta: {},
  state: { settings: {}, pins: [], hidden: [], events: [], history: {}, custom: { sections: [], cats: [], links: {} } },
  filter: "all",
  cat: null,
  // 用户自定义分区 / 分类
  customSec: null,
  customCat: null,
  query: "",
  sort: "smart",
  view: "grid",
  focused: -1,
  rendered: [],
  drawerId: null,
  booted: false,
  seenEvents: 0,
  // 文档库（Word / PPT / 表格 / PDF / 文本）
  mode: "apps",
  docType: "all",
  docs: [],
  docMeta: { count: 0, counts: {}, scanning: false, scannedAt: 0 },
  // 图片 / 视频 / 文件夹
  mediaKind: "image",
  media: { image: { items: [], meta: {} }, video: { items: [], meta: {} } },
  // 图片 / 视频 / 音频 / 文档 当前进入的自建文件夹（null = 全部）
  fold: { image: null, video: null, audio: null, doc: null },
  folders: [],
  // 空间（磁盘占用 / 清理）
  drives: [],
  space: { path: "", items: [], total: 0, running: false, partial: false, sel: null, error: "", cleanOpen: false, cleanItems: [], timer: 0, deep: 18, view: "list", scan: null, scanError: "", fast: false, others: 0, find: "", findItems: null, findTotal: 0, findBusy: false, delArm: "", delTimer: 0, knowCache: null },
};

/* ------------------------------------------------------------------ api */
async function api(path, opts) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return r.json();
}

/* ------------------------------------------------------------------ utils */
const collator = new Intl.Collator("zh-Hans-CN", { sensitivity: "base", numeric: true });
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function relTime(ts) {
  if (!ts) return "从未";
  const d = Date.now() / 1000 - ts;
  if (d < 60) return "刚刚";
  if (d < 3600) return `${Math.floor(d / 60)} 分钟前`;
  if (d < 86400) return `${Math.floor(d / 3600)} 小时前`;
  if (d < 86400 * 30) return `${Math.floor(d / 86400)} 天前`;
  return new Date(ts * 1000).toLocaleDateString("zh-CN");
}

function initialsOf(name) {
  const parts = (name || "").match(/[A-Za-z0-9]+/g) || [];
  return parts.length > 1 ? parts.map((p) => p[0].toLowerCase()).join("") : "";
}

function score(app, q) {
  if (!q) return 0;
  const n = app.name.toLowerCase();
  const pub = (app.publisher || "").toLowerCase();
  const exe = (app.exe || "").toLowerCase();
  const path = (app.installDir || "").toLowerCase();
  const ini = initialsOf(app.name);
  let s = 0;
  if (n === q) s = 1000;
  else if (n.startsWith(q)) s = 800;
  else if (new RegExp("(^|[\\s\\-_·(（])" + q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).test(n)) s = 700;
  else if (n.includes(q)) s = 560;
  else if (ini && ini.startsWith(q)) s = 460;
  else if (pub.includes(q)) s = 320;
  else if (exe.includes(q)) s = 240;
  else if (path.includes(q)) s = 160;
  return s;
}

function highlight(name, q) {
  const safe = esc(name);
  if (!q) return safe;
  const i = name.toLowerCase().indexOf(q);
  if (i < 0) return safe;
  return (
    esc(name.slice(0, i)) +
    "<mark>" +
    esc(name.slice(i, i + q.length)) +
    "</mark>" +
    esc(name.slice(i + q.length))
  );
}

/* ------------------------------------------------------------------ views */
function matchesQuery(app, q) {
  if (!q) return true;
  return score(app, q) > 0;
}

function visibleApps() {
  const q = S.query.trim().toLowerCase();
  const showLow = !!S.state.settings.show_low_value;
  const freq = S.apps.reduce((m, a) => Math.max(m, a.count), 0);
  const uninstallView = S.filter === "uninstall";
  // 自定义分区 / 分类：一个应用可以同时属于多个分类
  const links = (S.state.custom && S.state.custom.links) || {};
  let mine = null;
  if (S.customCat) mine = new Set(Object.keys(links).filter((id) => (links[id] || []).includes(S.customCat)));
  else if (S.customSec) {
    const cats = catsOfSection(S.customSec).map((c) => c.id);
    mine = new Set(Object.keys(links).filter((id) => (links[id] || []).some((c) => cats.includes(c))));
  }

  let list = S.apps.filter((a) => {
    if (S.state.hidden.includes(a.id) && S.filter !== "hidden") return false;
    const isUninst = a.section === "uninstall";
    // 卸载器自成一分区，不混进主列表；但搜索时跨分区都能搜到
    if (!q && isUninst !== uninstallView) return false;
    if (!isUninst && a.lowValue && !showLow) return false;
    if (S.cat && a.category !== S.cat) return false;
    if (mine && !mine.has(a.id)) return false;
    if (S.filter === "pinned" && !S.state.pins.includes(a.id)) return false;
    if (S.filter === "recent" && !a.last) return false;
    if (S.filter === "frequent" && a.count < Math.max(2, Math.ceil(freq * 0.15))) return false;
    if (S.tag && !((a.tags || []).includes(S.tag))) return false;
    if (!matchesQuery(a, q)) return false;
    return true;
  });

  if (q) {
    list.sort((a, b) => score(b, q) - score(a, q) || collator.compare(a.name, b.name));
    return list;
  }
  const pinRank = (a) => (S.state.pins.includes(a.id) ? 1 : 0);
  if (S.sort === "name") {
    list.sort((a, b) => collator.compare(a.name, b.name));
  } else if (S.sort === "recent") {
    list.sort((a, b) => b.last - a.last || b.count - a.count || collator.compare(a.name, b.name));
  } else {
    list.sort(
      (a, b) =>
        pinRank(b) - pinRank(a) ||
        b.count - a.count ||
        b.last - a.last ||
        collator.compare(a.name, b.name)
    );
  }
  return list;
}

/* ------------------------------------------------------------------ 文档库 */
const DOC_LABEL = { word: "Word", ppt: "PPT", excel: "Excel", pdf: "PDF", text: "Text" };
const DOC_BADGE = { word: "W", ppt: "P", excel: "X", pdf: "PDF", text: "T" };

function humanSize(n) {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024;
    i += 1;
  }
  return `${v >= 10 || i === 0 ? Math.round(v) : v.toFixed(1)} ${u[i]}`;
}

function visibleDocs() {
  const q = S.query.trim().toLowerCase();
  const list = S.docs.filter((d) => {
    if (!inFold("doc", d.id)) return false;
    if (S.docType && S.docType !== "all" && d.kind !== S.docType) return false;
    if (!q) return true;
    return (
      d.name.toLowerCase().includes(q) ||
      d.dir.toLowerCase().includes(q) ||
      (d.ext || "").toLowerCase() === q
    );
  });
  // 智能排序：先把真正干活的文档（Word/PPT/表格/PDF）排前面，文本压后面；
  // 名称按文件名；最近使用按修改时间——用户点了排序就得看见变化。
  const KIND_RANK = { word: 0, ppt: 1, excel: 2, pdf: 3, text: 4 };
  if (S.sort === "name") {
    list.sort((a, b) => collator.compare(a.name, b.name));
  } else if (S.sort === "recent") {
    list.sort((a, b) => b.mtime - a.mtime);
  } else {
    list.sort((a, b) => (KIND_RANK[a.kind] ?? 9) - (KIND_RANK[b.kind] ?? 9) || b.mtime - a.mtime);
  }
  return list;
}

function shortDir(p) {
  const parts = String(p || "").split(/[\\/]+/).filter(Boolean);
  return parts.slice(-2).join("\\") || String(p || "");
}

function docTileHTML(doc, idx) {
  const q = S.query.trim().toLowerCase();
  const delay = idx < 26 ? ` style="animation-delay:${idx * 14}ms"` : ' style="animation-delay:0ms"';
  return `<div class="tile doc" role="button" tabindex="0" data-doc-id="${doc.id}" data-idx="${idx}"${delay} title="${esc(doc.path)}" draggable="true">
    <span class="doc-badge k-${doc.kind}">${DOC_BADGE[doc.kind] || "F"}</span>
    <span class="tile-name">${highlight(doc.name, q)}</span>
    <span class="tile-meta">${esc(shortDir(doc.dir))}</span>
    <span class="tile-ver">${humanSize(doc.size)} · ${relTime(doc.mtime)}</span>
    <span class="tile-tools">
      <button type="button" data-dact="fold" title="归到文件夹"><svg class="ic"><use href="#i-folder"/></svg></button>
      <button type="button" data-dact="reveal" title="打开位置"><svg class="ic"><use href="#i-link"/></svg></button>
      <button type="button" data-dact="more" title="更多"><svg class="ic"><use href="#i-more"/></svg></button>
    </span>
  </div>`;
}

const DOC_TYPE_CN = { word: "Word 文档", ppt: "PPT 演示文稿", excel: "Excel 表格", pdf: "PDF 文档", text: "文本文档" };

function docRowHTML(doc) {
  const q = S.query.trim().toLowerCase();
  return `<div class="fsrow is-doc" role="button" tabindex="0" data-doc-id="${doc.id}" title="${esc(doc.path)}">
    <span class="fsric"><span class="doc-badge k-${doc.kind}">${DOC_BADGE[doc.kind] || "F"}</span></span>
    <span class="fsrname">${highlight(doc.name, q)}</span>
    <span class="fsrdate">${esc(docDate(doc.mtime))}</span>
    <span class="fsrtype">${esc(DOC_TYPE_CN[doc.kind] || "文档")}</span>
    <span class="fsrsize">${esc(humanSize(doc.size))}</span>
  </div>`;
}

const DOC_HEAD = '<div class="fshd"><span></span><span>名称</span><span>修改日期</span><span>类型</span><span>大小</span></div>';

function docDate(ts) {
  const n = Number(ts) || 0;
  if (!n) return "—";
  const d = new Date(n > 1e12 ? n : n * 1000);
  const p = (x) => String(x).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
}

let docRenderToken = 0;

function renderDocs() {
  syncAdvBar();
  paintFolds("doc");
  stopGridFeed();
  /* 文档页不挂文件页的目录条与常用位置：由统一的可见性同步收掉 */
  syncViewVisibility();
  noteScrollKey(["docs", S.docType || "all", S.fold.doc || "", S.sort, FS.view, S.query.trim()].join("|"));
  const list = visibleDocs();
  S.rendered = list;
  $("#count").textContent = list.length;
  const foldName = (foldData("doc").cats.find((c) => c.id === S.fold.doc) || {}).name || "";
  $("#title").textContent = S.query.trim()
    ? "文档搜索"
    : foldName
    ? foldName
    : S.docType === "all"
    ? "全部文档"
    : DOC_LABEL[S.docType] || "文档";
  if (S.focused >= list.length) S.focused = list.length - 1;

  const empty = $("#empty");
  /* 文档页同样有两种看法：右上角角标切「大图标 / 详细信息」，两种都可用 */
  const isList = FS.view === "list";
  syncViewSegs();
  if (!list.length) {
    gridEl.innerHTML = "";
    empty.hidden = false;
    const scanning = S.docMeta.scanning;
    $("#emptyTitle").textContent = scanning
      ? "正在整理文档…"
      : S.query.trim()
      ? `未找到「${S.query.trim()}」`
      : S.docMeta.count
      ? "该分类下暂无文件"
      : "尚未建立文档索引";
    $("#emptyText").textContent = scanning
      ? "首次进入文档库时，将在后台扫描桌面、文档、下载等目录，通常需要数秒。"
      : "可点击右上角扫描按钮重新整理，或将文件放入桌面 / 文档 / 下载目录。";
    return;
  }
  empty.hidden = true;
  /* 文档库可能上万条：一次性拼进 innerHTML 会把主线程堵住几秒（看着就是「卡死」），
     这里先出第一屏，剩下的按帧补，滚动和点击一直有响应。 */
  const token = ++docRenderToken;
  const CHUNK = 90;
  if (isList) gridEl.innerHTML = DOC_HEAD;
  else gridEl.innerHTML = "";
  let at = 0;
  const flush = () => {
    if (token !== docRenderToken) return;
    const slice = list.slice(at, at + CHUNK);
    const html = isList
      ? slice.map(docRowHTML).join("")
      : slice.map((d, k) => docTileHTML(d, at + k)).join("");
    if (html) gridEl.insertAdjacentHTML("beforeend", html);
    at += CHUNK;
    if (at < list.length) requestAnimationFrame(flush);
    else syncFocus();
  };
  flush();
}

async function loadDocs(force = false) {
  if (S.docMeta.scanning && !force) return;
  const data = await api("/api/docs");
  const incoming = data.docs || [];
  const scanning = !!(data.meta && data.meta.scanning);
  // 扫描途中的结果还是半成品：别让它把已经铺好的列表越刷越短
  if (!(scanning && incoming.length < S.docs.length)) S.docs = incoming;
  S.docMeta = data.meta || S.docMeta;
  paintDocCounts();
  if (S.mode === "docs") renderDocs();
  // 第一次进来（或缓存过期）就顺手在后台扫一遍，不阻塞界面
  if (!S.docMeta.count && !S.docMeta.scanning) {
    await api("/api/docs/rescan", { method: "POST", body: "{}" });
    S.docMeta.scanning = true;
    if (S.mode === "docs") renderDocs();
    watchDocs();
  }
}

/* 扫描在后台可能要几十秒（整盘扫描）：期间只轮询几个数字，隔几秒拉一次整表，
   扫描一结束立刻换成最终结果。这样按钮不会一直转，也不会被大 JSON 堵住。 */
let docsWatchTimer = 0;
async function watchDocs() {
  clearTimeout(docsWatchTimer);
  const started = Date.now();
  let lastPull = 0;
  const tick = async () => {
    let meta = {};
    try {
      const r = await api("/api/docs?meta=1");
      meta = (r && r.meta) || {};
    } catch (e) {
      meta = {};
    }
    const wasScanning = S.docMeta.scanning;
    S.docMeta = Object.assign({}, S.docMeta, meta);
    paintDocCounts();
    paintScanButton();
    const scanning = !!S.docMeta.scanning;
    [$("#rescan"), $("#footScan")].forEach((b) => b && b.classList.toggle("spin", scanning));
    if (S.mode === "docs") {
      const now = Date.now();
      if (!scanning) {
        await loadDocs(true);
        if (wasScanning) toast(`文档库已更新，共 ${S.docMeta.count || 0} 个文件`, "ok", 2600);
      } else if (now - lastPull > 4000) {
        // 扫描中隔 4 秒补一屏：用户能看着数字往上涨，而不是盯着一个不动的空列表
        lastPull = now;
        await loadDocs(true);
        renderDocs();
      } else {
        renderDocs();
      }
    }
    if (scanning && Date.now() - started < 180000) {
      docsWatchTimer = setTimeout(tick, 1200);
    } else {
      docsWatchTimer = 0;
    }
  };
  docsWatchTimer = setTimeout(tick, 900);
}

function paintDocCounts() {
  const counts = S.docMeta.counts || {};
  const set = (id, v) => {
    const el = $(id);
    if (el) el.textContent = v;
  };
  set("#c-docs", S.docMeta.count || 0);
  set("#c-docs-all", S.docMeta.count || 0);
  set("#c-doc-word", counts.word || 0);
  set("#c-doc-ppt", counts.ppt || 0);
  set("#c-doc-excel", counts.excel || 0);
  set("#c-doc-pdf", counts.pdf || 0);
  set("#c-doc-text", counts.text || 0);
}

/* ---------------------------------------- 图片 / 视频 / 音频 / 文档的自建文件夹
   平铺、不分组，像真实文件夹：一个条目只待在一个文件夹里，拖进去就算归类。
   数据放在 state.custom.kinds[kind]，和软件的 custom 各存一份，id 不会串。 */
S.fold = S.fold || { image: null, video: null, audio: null, doc: null };
let foldArmed = "";
let foldArmTimer = 0;

/* 当前这一屏属于哪个库：软件不参与文件夹，返回空串 */
function foldKind() {
  if (S.mode === "docs") return "doc";
  if (S.mode === "images" || S.mode === "videos" || S.mode === "audio") return S.mediaKind;
  return "";
}

function foldData(kind) {
  const map = (S.state.custom && S.state.custom.kinds) || {};
  const box = map[kind] || {};
  return { cats: box.cats || [], links: box.links || {} };
}

function foldOf(kind, id) {
  return foldData(kind).links[id] || [];
}

function inFold(kind, id) {
  const f = S.fold[kind];
  return f ? foldOf(kind, id).includes(f) : true;
}

function repaintLib(kind) {
  if (kind === "doc") renderDocs();
  else renderMedia();
}

function paintFolds(kind) {
  const row = $("#foldRow");
  if (!row) return;
  const mrow = $("#mcatRow");
  /* 文件页只认目录，媒体页那两排胶囊不许在这里出现 */
  if (kind && S.mode === "folders") kind = "";
  if (!kind) {
    row.hidden = true;
    row.innerHTML = "";
    if (mrow) {
      mrow.hidden = true;
      mrow.innerHTML = "";
    }
    return;
  }
  if (mrow && kind === "doc") {
    mrow.hidden = true;
    mrow.innerHTML = "";
  }
  row.hidden = false;
  const { cats } = foldData(kind);
  const cur = S.fold[kind] || "";
  const out = ['<span class="fold-lead">文件夹</span>'];
  out.push(`<button type="button" class="fold-chip${cur ? "" : " on"}" data-fcid="">全部</button>`);
  cats.forEach((c) => {
    out.push(
      `<button type="button" class="fold-chip${cur === c.id ? " on" : ""}" data-fcid="${esc(c.id)}" data-fcidname="${esc(
        c.name
      )}" draggable="false">${esc(c.name)}</button>`
    );
  });
  out.push('<button type="button" class="fold-add" data-foldadd="1" title="新建文件夹">＋ 新建</button>');
  row.innerHTML = out.join("");
  if (foldArmed) {
    const on = row.querySelector(`.fold-chip[data-fcid="${foldArmed}"]`);
    if (on) on.classList.add("arm");
  }
}

async function foldAdd(kind, name) {
  const nm = (name || "").trim();
  if (!nm) return;
  const res = await api("/api/custom/fold", { method: "POST", body: JSON.stringify({ kind, op: "add", name: nm }) });
  if (!res.ok) return toast("新建文件夹失败", "warn");
  S.state.custom = res.custom;
  paintFolds(kind);
  toast(`已新建文件夹「${nm}」`, "check");
}

async function foldRename(kind, cid, name) {
  const nm = (name || "").trim();
  if (!nm) return;
  const res = await api("/api/custom/fold", {
    method: "POST",
    body: JSON.stringify({ kind, op: "rename", id: cid, name: nm }),
  });
  if (res.ok) S.state.custom = res.custom;
  paintFolds(kind);
}

async function foldDel(kind, cid) {
  const res = await api("/api/custom/fold", { method: "POST", body: JSON.stringify({ kind, op: "del", id: cid }) });
  if (!res.ok) return toast("删除失败", "warn");
  S.state.custom = res.custom;
  if (S.fold[kind] === cid) S.fold[kind] = null;
  paintFolds(kind);
  repaintLib(kind);
  toast("文件夹已删除，其中条目已回到全部应用", "check");
}

/* 归类：一个条目只进一个文件夹，cid 为空就是移出 */
async function foldLink(kind, id, cid) {
  const res = await api("/api/custom/link", {
    method: "POST",
    body: JSON.stringify({ kind, id, cats: cid ? [cid] : [] }),
  });
  if (!res.ok) return toast("归类失败", "warn");
  S.state.custom = res.custom;
  repaintLib(kind);
}

function foldInput(kind) {
  const row = $("#foldRow");
  if (!row || row.querySelector(".fold-input")) return;
  const box = document.createElement("input");
  box.type = "text";
  box.className = "fold-input";
  box.placeholder = "文件夹名，回车确认";
  box.maxLength = 20;
  row.appendChild(box);
  box.focus();
  const done = (save) => {
    const v = box.value;
    box.remove();
    if (save) foldAdd(kind, v);
  };
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter") done(true);
    else if (e.key === "Escape") done(false);
    e.stopPropagation();
  });
  box.addEventListener("blur", () => {
    if (document.body.contains(box)) done(true);
  });
}

function bindFolds() {
  const row = $("#foldRow");
  if (!row) return;
  const kindNow = () => foldKind() || "media";
  row.addEventListener("click", (e) => {
    const add = e.target.closest("[data-foldadd]");
    if (add) {
      foldInput(kindNow());
      return;
    }
    const chip = e.target.closest(".fold-chip");
    if (!chip) return;
    const kind = kindNow();
    const cid = chip.dataset.fcid || "";
    if (foldArmed && foldArmed === cid) {
      /* 右键已经亮过一次，这一下是确认 */
      clearTimeout(foldArmTimer);
      foldArmed = "";
      foldDel(kind, cid);
      return;
    }
    S.fold[kind] = cid || null;
    paintFolds(kind);
    repaintLib(kind);
  });
  /* 双击改名 */
  row.addEventListener("dblclick", (e) => {
    const chip = e.target.closest(".fold-chip");
    if (!chip || !chip.dataset.fcid) return;
    const kind = kindNow();
    const cid = chip.dataset.fcid;
    const name = chip.dataset.fcidname || "";
    const box = document.createElement("input");
    box.type = "text";
    box.className = "fold-input";
    box.value = name;
    box.maxLength = 20;
    chip.replaceWith(box);
    box.focus();
    box.select();
    const done = (save) => {
      if (save && box.value.trim() && box.value.trim() !== name) foldRename(kind, cid, box.value);
      else paintFolds(kind);
    };
    box.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") done(true);
      else if (ev.key === "Escape") done(false);
      ev.stopPropagation();
    });
    box.addEventListener("blur", () => {
      if (document.body.contains(box)) done(true);
    });
  });
  /* 右键：第一次点亮，再点一次才删 */
  row.addEventListener("contextmenu", (e) => {
    const chip = e.target.closest(".fold-chip");
    if (!chip || !chip.dataset.fcid) return;
    e.preventDefault();
    const cid = chip.dataset.fcid;
    if (foldArmed === cid) {
      clearTimeout(foldArmTimer);
      foldArmed = "";
      foldDel(kindNow(), cid);
      return;
    }
    foldArmed = cid;
    chip.classList.add("arm");
    toast("再次右键即可删除该文件夹", "warn");
    clearTimeout(foldArmTimer);
    foldArmTimer = setTimeout(() => {
      foldArmed = "";
      chip.classList.remove("arm");
    }, 3000);
  });
  /* 拖条目到文件夹上 */
  row.addEventListener("dragover", (e) => {
    const chip = e.target.closest(".fold-chip");
    if (!chip) return;
    e.preventDefault();
    chip.classList.add("dropon");
  });
  row.addEventListener("dragleave", (e) => {
    const chip = e.target.closest(".fold-chip");
    if (chip) chip.classList.remove("dropon");
  });
  row.addEventListener("drop", (e) => {
    const chip = e.target.closest(".fold-chip");
    if (!chip) return;
    e.preventDefault();
    chip.classList.remove("dropon");
    const raw = e.dataTransfer.getData("text/nova-item");
    if (!raw) return;
    try {
      const src = JSON.parse(raw);
      if (!src || !src.id) return;
      foldLink(src.kind || foldKind() || S.mediaKind, src.id, chip.dataset.fcid || "");
    } catch (_) {}
  });
  /* 拖卡片：把身份塞进 dataTransfer，浏览器自带的拖影就够用 */
  document.addEventListener("dragstart", (e) => {
    const el = e.target.closest("[data-mid],[data-doc-id]");
    if (!el) return;
    const id = el.dataset.mid || el.dataset.docId || "";
    if (!id) return;
    const kind = el.dataset.docId ? "doc" : S.mediaKind;
    try {
      e.dataTransfer.setData("text/nova-item", JSON.stringify({ kind, id }));
      e.dataTransfer.effectAllowed = "move";
    } catch (_) {}
    document.body.classList.add("fold-dragging");
  });
  document.addEventListener("dragend", () => document.body.classList.remove("fold-dragging"));
}

/* 点工具条上的文件夹按钮：弹一个小面板选目标文件夹 */
function foldPick(kind, id, anchor) {
  const pick = $("#foldPick");
  if (!pick) return;
  const { cats } = foldData(kind);
  const cur = (foldOf(kind, id) || [])[0] || "";
  const bits = ['<div class="fp-title">归到文件夹</div>'];
  if (cats.length) {
    cats.forEach((c) =>
      bits.push(
        `<button type="button" data-pick="${esc(c.id)}" class="${cur === c.id ? "on" : ""}">${esc(c.name)}</button>`
      )
    );
    bits.push('<button type="button" data-pick="" class="fp-out">移出文件夹</button>');
  } else {
    bits.push('<div class="fp-empty">还没有文件夹，先点顶部的「＋ 新建」</div>');
  }
  pick.innerHTML = bits.join("");
  pick.dataset.kind = kind;
  pick.dataset.id = id;
  pick.hidden = false;
  const r = (anchor || document.body).getBoundingClientRect();
  const w = pick.offsetWidth || 176;
  const h = pick.offsetHeight || 120;
  pick.style.left = Math.max(10, Math.min(window.innerWidth - w - 12, r.left)) + "px";
  pick.style.top = Math.max(10, Math.min(window.innerHeight - h - 12, r.bottom + 8)) + "px";
}

(function bindFoldPick() {
  bindFolds();
  const pick = $("#foldPick");
  if (!pick) return;
  pick.addEventListener("click", (e) => {
    const b = e.target.closest("[data-pick]");
    pick.hidden = true;
    if (!b) return;
    foldLink(pick.dataset.kind || "media", pick.dataset.id || "", b.dataset.pick || "");
  });
  document.addEventListener("click", (e) => {
    if (pick.hidden) return;
    if (e.target.closest("#foldPick")) return;
    if (e.target.closest("[data-mact='fold'],[data-dact='fold']")) return;
    pick.hidden = true;
  });
})();

function mediaLabel(kind) {
  return kind === "video" ? "视频" : kind === "audio" ? "音频" : "图片";
}

/* ============================================================ 媒体自动分类（自研判定库）
   判定顺序：作品库 → 结构证据 → 扩展名与体量兜底，每类证据单独记分，取最高分。
   结构证据包括：NVIDIA 的「标题 + 日期」录制命名、Videos\NVIDIA\<标题> 目录、
   截图前缀、日期目录、素材/壁纸/设计目录、专辑同名目录。
   同一段文字只算一次分，避免「名字里带个词就被判错」这类误判。
   作品库可继续往下加：key 用小写子串，name 是显示名。 */
const MEDIA_TITLES = [
  /* 自研与自家作品 */
  { key: "panda gun lake", name: "Panda Gun Lake" },
  { key: "pandagunlake", name: "Panda Gun Lake" },
  { key: "nova launcher", name: "Nova" },
  { key: "novacore", name: "Nova" },
  /* 常见游戏 */
  { key: "destiny 2", name: "Destiny 2" },
  { key: "destiny", name: "Destiny" },
  { key: "minecraft", name: "Minecraft" },
  { key: "我的世界", name: "我的世界" },
  { key: "scrap mechanic", name: "Scrap Mechanic" },
  { key: "delta force", name: "Delta Force" },
  { key: "三角洲", name: "三角洲行动" },
  { key: "forza horizon", name: "Forza Horizon" },
  { key: "极限竞速", name: "极限竞速" },
  { key: "bridge constructor", name: "Bridge Constructor" },
  { key: "poly bridge", name: "Poly Bridge" },
  { key: "scum", name: "SCUM" },
  { key: "wardogs", name: "Wardogs" },
  { key: "wuchang", name: "Wuchang" },
  { key: "明末", name: "明末：渊虚之羽" },
  { key: "cyberpunk", name: "Cyberpunk 2077" },
  { key: "赛博朋克", name: "赛博朋克 2077" },
  { key: "the crew 2", name: "The Crew 2" },
  { key: "the crew", name: "The Crew" },
  { key: "gta", name: "GTA" },
  { key: "elden ring", name: "Elden Ring" },
  { key: "艾尔登", name: "艾尔登法环" },
  { key: "black myth", name: "黑神话" },
  { key: "黑神话", name: "黑神话：悟空" },
  { key: "baldurs gate", name: "Baldur's Gate" },
  { key: "博德之门", name: "博德之门" },
  { key: "resident evil", name: "Resident Evil" },
  { key: "生化危机", name: "生化危机" },
  { key: "palworld", name: "Palworld" },
  { key: "幻兽帕鲁", name: "幻兽帕鲁" },
  { key: "terraria", name: "Terraria" },
  { key: "stardew", name: "Stardew Valley" },
  { key: "星露谷", name: "星露谷物语" },
  { key: "civilization", name: "Civilization" },
  { key: "hades", name: "Hades" },
  { key: "valheim", name: "Valheim" },
  { key: "apex legends", name: "Apex Legends" },
  { key: "valorant", name: "VALORANT" },
  { key: "无畏契约", name: "无畏契约" },
  { key: "league of legends", name: "League of Legends" },
  { key: "英雄联盟", name: "英雄联盟" },
  { key: "pubg", name: "PUBG" },
  { key: "overwatch", name: "Overwatch" },
  { key: "守望先锋", name: "守望先锋" },
  { key: "genshin", name: "Genshin Impact" },
  { key: "原神", name: "原神" },
  { key: "wuthering", name: "Wuthering Waves" },
  { key: "鸣潮", name: "鸣潮" },
  { key: "star rail", name: "Star Rail" },
  { key: "星穹铁道", name: "星穹铁道" },
  { key: "honkai", name: "Honkai" },
  { key: "崩坏", name: "崩坏" },
  { key: "naraka", name: "NARAKA" },
  { key: "永劫无间", name: "永劫无间" },
  { key: "portal", name: "Portal" },
  { key: "factorio", name: "Factorio" },
  { key: "rimworld", name: "RimWorld" },
  { key: "oxygen not included", name: "Oxygen Not Included" },
  { key: "缺氧", name: "缺氧" },
  { key: "satisfactory", name: "Satisfactory" },
  { key: "age of empires", name: "Age of Empires" },
  { key: "帝国时代", name: "帝国时代" },
  { key: "the sims", name: "The Sims" },
  { key: "模拟人生", name: "模拟人生" },
  { key: "euro truck", name: "Euro Truck Simulator" },
  { key: "欧洲卡车", name: "欧洲卡车模拟" },
  { key: "american truck", name: "American Truck Simulator" },
  { key: "farming simulator", name: "Farming Simulator" },
  { key: "模拟农场", name: "模拟农场" },
  { key: "house flipper", name: "House Flipper" },
  { key: "planet coaster", name: "Planet Coaster" },
  { key: "planet zoo", name: "Planet Zoo" },
  { key: "cities skylines", name: "Cities: Skylines" },
  { key: "城市天际线", name: "城市：天际线" },
  { key: "total war", name: "Total War" },
  { key: "全面战争", name: "全面战争" },
  { key: "slay the spire", name: "Slay the Spire" },
  { key: "杀戮尖塔", name: "杀戮尖塔" },
  { key: "vampire survivors", name: "Vampire Survivors" },
  { key: "dead cells", name: "Dead Cells" },
  { key: "hollow knight", name: "Hollow Knight" },
  { key: "空洞骑士", name: "空洞骑士" },
  { key: "celeste", name: "Celeste" },
  { key: "it takes two", name: "It Takes Two" },
  { key: "双人成行", name: "双人成行" },
  { key: "overcooked", name: "Overcooked" },
  { key: "胡闹厨房", name: "胡闹厨房" },
  { key: "human fall flat", name: "Human: Fall Flat" },
  { key: "人类一败涂地", name: "人类一败涂地" },
  { key: "gang beasts", name: "Gang Beasts" },
  { key: "raft", name: "Raft" },
  { key: "the forest", name: "The Forest" },
  { key: "subnautica", name: "Subnautica" },
  { key: "深海迷航", name: "深海迷航" },
  { key: "no man", name: "No Man's Sky" },
  { key: "无人深空", name: "无人深空" },
  { key: "elite dangerous", name: "Elite Dangerous" },
  { key: "star citizen", name: "Star Citizen" },
  { key: "eve online", name: "EVE Online" },
  { key: "warframe", name: "Warframe" },
  { key: "星际战甲", name: "星际战甲" },
  { key: "halo", name: "Halo" },
  { key: "光环", name: "光环" },
  { key: "doom", name: "DOOM" },
  { key: "quake", name: "Quake" },
  { key: "wolfenstein", name: "Wolfenstein" },
  { key: "battlefield", name: "Battlefield" },
  { key: "战地", name: "战地" },
  { key: "call of duty", name: "Call of Duty" },
  { key: "使命召唤", name: "使命召唤" },
  { key: "rainbow six", name: "Rainbow Six" },
  { key: "彩虹六号", name: "彩虹六号" },
  { key: "the division", name: "The Division" },
  { key: "ghost recon", name: "Ghost Recon" },
  { key: "far cry", name: "Far Cry" },
  { key: "孤岛惊魂", name: "孤岛惊魂" },
  { key: "assassin", name: "Assassin's Creed" },
  { key: "刺客信条", name: "刺客信条" },
  { key: "watch dogs", name: "Watch Dogs" },
  { key: "看门狗", name: "看门狗" },
  { key: "witcher", name: "The Witcher" },
  { key: "巫师", name: "巫师" },
  { key: "skyrim", name: "Skyrim" },
  { key: "上古卷轴", name: "上古卷轴" },
  { key: "fallout", name: "Fallout" },
  { key: "mass effect", name: "Mass Effect" },
  { key: "dragon age", name: "Dragon Age" },
  { key: "dark souls", name: "Dark Souls" },
  { key: "黑暗之魂", name: "黑暗之魂" },
  { key: "sekiro", name: "Sekiro" },
  { key: "只狼", name: "只狼" },
  { key: "nioh", name: "Nioh" },
  { key: "仁王", name: "仁王" },
  { key: "monster hunter", name: "Monster Hunter" },
  { key: "怪物猎人", name: "怪物猎人" },
  { key: "god of war", name: "God of War" },
  { key: "战神", name: "战神" },
  { key: "horizon zero", name: "Horizon Zero Dawn" },
  { key: "spider-man", name: "Spider-Man" },
  { key: "red dead", name: "Red Dead" },
  { key: "荒野大镖客", name: "荒野大镖客" },
];

const MCAT_LABEL = {
  image: { all: "全部", shot: "截图", game: "游戏截图", album: "照片", art: "素材", other: "其他" },
  video: { all: "全部", game: "游戏录像", screen: "桌面录屏", film: "影视", other: "其他" },
  audio: { all: "全部", album: "专辑", music: "音乐", voice: "录音", other: "其他" },
};
const MCAT_ORDER = {
  image: ["shot", "game", "album", "art", "other"],
  video: ["game", "screen", "film", "other"],
  audio: ["album", "music", "voice", "other"],
};

/* 结构证据 */
const RE_CAP_NAME = /^(.{2,}?)\s+\d{4}[.\-]\d{2}[.\-]\d{2}\s*[-\u2013\u2014]\s*\d{2}[.\-]\d{2}[.\-]\d{2}/;
const RE_DATE_SEG = /^(19|20)\d{2}[_\-.]?\d{1,2}[_\-.]?\d{1,2}$/;
const RE_EPISODE = /(^|[^a-z])s\d{1,2}\s*e\d{1,2}([^a-z]|$)|第\s*\d{1,3}\s*[集话期]/i;
const RE_SHOT_NAME = /屏幕截图|屏幕快照|截图|screenshot|screen[\s_-]?shot|snipaste|snip_\d|shot_\d|qq截图|微信截图/i;
const RE_SHOT_DIR = /(^|[\\/])(screenshots?|screen ?shots|截图|屏幕截图|屏幕快照)([\\/]|$)/i;
const RE_REC = /屏幕录制|录屏|屏幕录像|screen ?record|captura|bandicam|obs|replay|shadowplay|nvidia share/i;
const RE_FILM = /(^|[\\/])(电影|影视|剧集|影片|番剧|动漫|movie|movies|films?|tv|series|season|anime)([\\/]|$)/i;
const RE_ART = /壁纸|wallpaper|素材|贴图|纹理|texture|(^|[\\/])icons?([\\/]|$)|图标|logo|表情|sticker|渲染|render|lightroom|photoshop|psd|设计|导出|(^|[\\/])covers?([\\/]|$)|封面|字体|font|笔刷|brush/i;
const RE_CAM = /(^|[\\/])(dcim|camera|相机|相册|照片)([\\/]|$)/i;
const RE_CAM_NAME = /^img[_-]\d|^dsc[_-]?\d|^dji[_-]|^gopr\d|^pxl[_-]|^mvimg/i;
const RE_ALBUM_PATH = /音乐|music|album|专辑|song|歌曲|ost/i;

const MCAT_CACHE = {};
S.mcat = S.mcat || { image: "all", video: "all", audio: "all" };

function _mediaTitle(text) {
  const low = String(text || "").toLowerCase();
  let name = "";
  let len = 0;
  for (let i = 0; i < MEDIA_TITLES.length; i += 1) {
    const t = MEDIA_TITLES[i];
    if (!t.key || t.key.length <= len) continue;
    if (low.indexOf(t.key) >= 0) {
      name = t.name;
      len = t.key.length;
    }
  }
  return name;
}

function _segs(dir) {
  return String(dir || "").split(/[\\/]+/).filter(Boolean);
}

function _captureTitle(name, segs) {
  const m = String(name || "").match(RE_CAP_NAME);
  if (m) return m[1].trim();
  const i = segs.findIndex((x) => /^nvidia$/i.test(x));
  if (i >= 0 && segs[i + 1]) return segs[i + 1];
  return "";
}

function _pickCat(scores) {
  let best = "other";
  let top = -1;
  Object.keys(scores).forEach((k) => {
    if (scores[k] > top) {
      top = scores[k];
      best = k;
    }
  });
  return best;
}

function _oneCat(kind, it, dirUse) {
  const name = String(it.name || "");
  const segs = _segs(it.dir);
  const last = (segs[segs.length - 1] || "").toLowerCase();
  const pathLow = segs.join("/").toLowerCase();
  const both = pathLow + "/" + name.toLowerCase();
  const title = _mediaTitle(both);
  const size = Number(it.size) || 0;
  const ext = String(it.ext || "").toLowerCase();

  if (kind === "video") {
    const raw = _captureTitle(name, segs);
    const plain = /^(desktop|screen|display|monitor|window)$/i.test(raw) ? "" : raw;
    const isRec = RE_REC.test(both) || (!!raw && /^(desktop|screen|display)$/i.test(raw));
    const s = { game: 0, screen: 0, film: 0, other: 12 };
    if (title) s.game += 84;
    if (plain && !isRec) s.game += title && plain.toLowerCase() === title.toLowerCase() ? 28 : 64;
    if (isRec) s.screen += 74;
    if (RE_FILM.test(both)) s.film += 66;
    if (RE_EPISODE.test(name)) s.film += 52;
    if (size > 900 * 1024 * 1024) s.film += 44;
    if (/mkv|avi|rmvb|wmv|flv/.test(ext) && size > 300 * 1024 * 1024) s.film += 16;
    const cat = _pickCat(s);
    return { cat: cat, title: cat === "game" ? title || plain : "" };
  }

  if (kind === "image") {
    const s = { shot: 0, game: 0, album: 0, art: 0, other: 12 };
    if (RE_SHOT_NAME.test(name)) s.shot += 86;
    if (RE_SHOT_DIR.test(both)) s.shot += 74;
    if (title) s.game += 74;
    if (segs.some((x) => RE_DATE_SEG.test(x))) s.album += 70;
    if (RE_CAM.test(both)) s.album += 58;
    if (RE_CAM_NAME.test(name)) s.album += 56;
    if (RE_ART.test(both)) s.art += 68;
    if (/\.(psd|tif|tiff|hdr|exr|dng|cr2|nef|arw|raw)$/i.test(name) || /lrcat/i.test(pathLow)) s.art += 34;
    if (/[\\/](pictures|photos|图片|照片)([\\/]|$)/i.test(pathLow)) s.album += 22;
    if (size > 3 * 1024 * 1024) s.album += 8;
    const cat = _pickCat(s);
    return { cat: cat, title: cat === "game" ? title : "" };
  }

  const s = { album: 0, music: 0, voice: 0, other: 12 };
  const d = String(it.dir || "").toLowerCase();
  if ((dirUse.get(d) || 0) >= 3) s.album += 64;
  if (/录音|record|voice|memo|会议|通话|lecture|tts|配音|朗读|narration/i.test(both)) s.voice += 70;
  if (RE_ALBUM_PATH.test(pathLow)) s.music += 34;
  s.music += 16;
  const cat = _pickCat(s);
  const dirName = segs[segs.length - 1] || "";
  const inBook = dirName.match(/《(.{1,24}?)》/);
  const albumName = inBook ? inBook[1] : dirName.replace(/[《》"']/g, "").slice(0, 16);
  return { cat: cat, title: cat === "album" ? albumName : "" };
}

function classifyMedia(kind, items) {
  const map = new Map();
  const dirUse = new Map();
  if (kind === "audio") {
    items.forEach((it) => {
      const d = String(it.dir || "").toLowerCase();
      dirUse.set(d, (dirUse.get(d) || 0) + 1);
    });
  }
  items.forEach((it) => map.set(it.id, _oneCat(kind, it, dirUse)));
  return map;
}

function mediaCatTable(kind) {
  const box = S.media[kind] || {};
  const items = box.items || [];
  const hit = MCAT_CACHE[kind];
  if (hit && hit.items === items) return hit;
  const map = classifyMedia(kind, items);
  const counts = { all: items.length };
  map.forEach((v) => {
    counts[v.cat] = (counts[v.cat] || 0) + 1;
  });
  const table = { items: items, map: map, counts: counts };
  MCAT_CACHE[kind] = table;
  return table;
}

function mediaCatHit(kind, id) {
  return mediaCatTable(kind).map.get(id) || null;
}

function mediaCatSel(kind) {
  return S.mcat[kind] || "all";
}

/* 自动分类那一排：和「文件夹」那排同一套胶囊，带数量 */
function paintMediaCats(kind) {
  const row = $("#mcatRow");
  if (!row) return;
  if (kind !== "image" && kind !== "video" && kind !== "audio") {
    row.hidden = true;
    row.innerHTML = "";
    return;
  }
  const table = mediaCatTable(kind);
  const cur = mediaCatSel(kind);
  const labels = MCAT_LABEL[kind] || {};
  const order = MCAT_ORDER[kind] || [];
  const out = ['<span class="fold-lead">自动分类</span>'];
  out.push(
    `<button type="button" class="fold-chip${cur === "all" ? " on" : ""}" data-mcat="all">全部<em>${table.counts.all || 0}</em></button>`
  );
  order.forEach((id) => {
    const n = table.counts[id] || 0;
    if (!n) return;
    out.push(
      `<button type="button" class="fold-chip${cur === id ? " on" : ""}" data-mcat="${id}">${esc(
        labels[id] || id
      )}<em>${n}</em></button>`
    );
  });
  row.innerHTML = out.join("");
  row.hidden = false;
}

document.addEventListener("click", (e) => {
  const b = e.target.closest("#mcatRow .fold-chip");
  if (!b) return;
  const kind = S.mediaKind;
  S.mcat[kind] = b.dataset.mcat || "all";
  renderMedia();
});

function mediaItems() {
  const kind = S.mediaKind;
  const box = S.media[kind] || {};
  const cat = mediaCatSel(kind);
  const all = (box.items || []).filter(
    (it) => inFold(kind, it.id) && (cat === "all" || (mediaCatHit(kind, it.id) || {}).cat === cat)
  );
  const q = S.query.trim().toLowerCase();
  return q ? all.filter((it) => String(it.name || "").toLowerCase().includes(q)) : all;
}

function mediaTileHTML(it) {
  const kind = S.mediaKind;
  const cls = kind === "video" ? " is-video" : kind === "audio" ? " is-audio" : "";
  const hit = mediaCatHit(kind, it.id);
  const tag = hit && hit.title ? " · " + String(hit.title).slice(0, 20) : "";
  const meta = (it.ext ? String(it.ext).toUpperCase() : "") + (it.ext ? " · " : "") + humanSize(it.size) + tag;
  return `<article class="mtile${cls}" data-mid="${esc(it.id)}" draggable="true">
    <div class="mcrop"><img loading="lazy" decoding="async" src="/api/media/thumb?kind=${kind}&amp;id=${esc(it.id)}" alt=""></div>
    <span class="mname">${esc(it.name)}</span>
    <span class="mmeta">${esc(meta)}${kind !== "image" && it.play === false ? " · 外部播放" : ""}</span>
    <span class="tile-tools"><button type="button" data-mact="fold" title="归到文件夹"><svg class="ic"><use href="#i-folder"/></svg></button><button type="button" data-mact="reveal" title="打开位置"><svg class="ic"><use href="#i-link"/></svg></button></span>
  </article>`;
}

function folderTileHTML(f) {
  return `<article class="ftile" data-fpath="${esc(f.path)}">
    <span class="ficon"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-folder"/></svg></span>
    <span class="fname">${esc(f.label)}</span>
    <span class="fpath">${esc(f.path)}</span>
  </article>`;
}

/* 图片 / 视频 / 音频一栏常有上千条，一次性 innerHTML 会把主线程按住两三百毫秒。
   这里先画首屏那几十张，其余按 8ms 的时间片分批补进去：滚动条会立刻有长度，
   但每次只占用一小段主线程，点进去不会再"卡一下"。
   分批有个前提：离开这一页就必须停手，否则它会往文件页 / 文档页的列表底下接着补，
   表现为"点开文件夹再回来，底下多出一堆图片"。所以每一轮都给一个令牌，
   换页时令牌一变，定时器自己就收摊。 */
function stopGridFeed() {
  if (!gridEl) return;
  gridEl.__feedToken = (gridEl.__feedToken || 0) + 1;
  if (gridEl.__feedStop) {
    try { gridEl.__feedStop(); } catch (e) { /* 停不下来也不影响下一轮重画 */ }
    gridEl.__feedStop = null;
  }
}

function mediaFeed(el, list) {
  if (!el) return;
  stopGridFeed();
  const token = el.__feedToken;
  el.innerHTML = "";
  const scroller = document.querySelector(".main");
  let i = 0;
  const PUMP = 44;          // 每次补 44 张
  const LOOKAHEAD = 700;    // 离底部还有 700px 就先补，不留空白
  const pump = () => {
    if (el.__feedToken !== token) return;
    const t0 = performance.now();
    let buf = "";
    let n = 0;
    while (i < list.length && n < PUMP && performance.now() - t0 < 6) {
      buf += mediaTileHTML(list[i++]);
      n++;
    }
    if (buf) el.insertAdjacentHTML("beforeend", buf);
  };
  /* 一次没铺满就接着铺：列表只有十几条时，首屏那一下往往只塞进三四张，
     内容撑不满一屏也就"没有滚动"这个动作可做，后面永远等不到补图。 */
  const fillViewport = () => {
    for (let round = 0; round < 12 && i < list.length; round++) {
      pump();
      const sc = scroller;
      if (!sc) return;
      if (sc.scrollHeight > sc.clientHeight + 40) return;
    }
  };
  fillViewport();   // 先给一屏
  const stop = () => {
    clearInterval(timer);
    if (el.__feedStop === stop) el.__feedStop = null;
  };
  let idle = 0;
  const timer = setInterval(() => {
    if (el.__feedToken !== token) return stop();   // 已经换页，别再往新列表里补旧图
    if (!el.isConnected) return stop();            // 已经离开本页就不补
    if (i >= list.length) return stop();
    /* 换页动画里这一格可能是 0 高，这时不算"离开"，等下一轮再量 */
    if (!el.offsetHeight) {
      if (++idle > 80) stop();
      return;
    }
    idle = 0;
    const short = !scroller || scroller.scrollHeight <= scroller.clientHeight + 40;
    const nearBottom =
      short || scroller.scrollTop + scroller.clientHeight > scroller.scrollHeight - LOOKAHEAD;
    if (nearBottom) pump();
  }, 40);
  el.__feedStop = stop;
}
function renderMedia() {
  syncViewVisibility();
  noteScrollKey(["media", S.mediaKind, mediaCatSel(S.mediaKind), S.fold[S.mediaKind] || "", S.query.trim()].join("|"));
  paintFolds(S.mediaKind);
  paintMediaCats(S.mediaKind);
  const list = mediaItems();
  S.rendered = list;
  const label = mediaLabel(S.mediaKind);
  const foldName = (foldData(S.mediaKind).cats.find((c) => c.id === S.fold[S.mediaKind]) || {}).name || "";
  const catSel = mediaCatSel(S.mediaKind);
  const catName = catSel === "all" ? "" : (MCAT_LABEL[S.mediaKind] || {})[catSel] || "";
  $("#count").textContent = list.length;
  $("#title").textContent = S.query.trim()
    ? label + "搜索"
    : catName
    ? catName + (foldName ? " · " + foldName : "")
    : foldName || "全部" + label;
  const meta = (S.media[S.mediaKind] || {}).meta || {};
  const empty = $("#empty");
  if (!list.length) {
    gridEl.innerHTML = "";
    empty.hidden = false;
    $("#emptyTitle").textContent = meta.scanning
      ? "正在整理" + label + "…"
      : S.query.trim()
      ? `未找到「${S.query.trim()}」`
      : "还没有索引到" + label;
    $("#emptyText").textContent = meta.scanning
      ? "首次进入时会在后台扫描" + label + "常用目录，一般几秒钟。"
      : "把" + label + "放进桌面 / 下载 / " + label + " 目录，或点右上角重新扫描。";
    return;
  }
  empty.hidden = true;
  mediaFeed(gridEl, list);
}

/* ============================================================ 文件浏览（就在软件里）
   目录由后端读盘，按 Windows「此电脑」的路子走：先列盘与常用位置，再逐级进目录。
   这里只认文件系统，不参与音频 / 视频那几页的自动分类。 */
const FS = { path: "", data: null, drives: null, places: null, view: "list", seq: 0, busy: false };
try {
  /* 默认按"详细信息"一行一个排，和资源管理器一致；用户切过大图标就照他的选择来 */
  const v = localStorage.getItem("nova.fsview2");
  if (v === "list" || v === "grid") FS.view = v;
} catch (e) { /* 隐私模式读不到就按列表 */ }
/* 文件页与文档页各有一枚「大图标 / 详细信息」角标，共用同一份查看方式 */
function syncViewSegs() {
  ["#fsView", "#docView"].forEach((sel) => {
    const seg = document.querySelector(sel);
    if (!seg) return;
    seg.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.fsview === FS.view));
  });
}
const FS_ICON = {
  dir: "#i-folder", image: "#i-image", video: "#i-video", audio: "#i-audio",
  doc: "#i-doc", code: "#i-doc", archive: "#i-disk", exe: "#i-apps", file: "#i-doc",
};
const FS_NAME = { dir: "文件夹", image: "图片", video: "视频", audio: "音频", doc: "文档", code: "代码", archive: "压缩包", exe: "程序", file: "文件" };

/* 类型写成像资源管理器那样的一列：应用程序 / 文本文档 / MP4 视频 */
const FS_TYPE = {
  exe: "应用程序", msi: "安装包", lnk: "快捷方式", bat: "批处理文件", cmd: "命令脚本",
  zip: "压缩文件", rar: "压缩文件", "7z": "压缩文件", iso: "光盘映像", cab: "压缩文件",
  txt: "文本文档", md: "Markdown 文档", log: "日志文件", pdf: "PDF 文档",
  doc: "Word 文档", docx: "Word 文档", xls: "Excel 表格", xlsx: "Excel 表格",
  ppt: "PPT 演示文稿", pptx: "PPT 演示文稿", rtf: "写字板文档",
  json: "JSON 文件", xml: "XML 文件", html: "网页文件", htm: "网页文件",
  py: "Python 源文件", js: "JavaScript 文件", ts: "TypeScript 文件", css: "样式表",
};
function fsTypeName(it) {
  if (it.kind === "dir") return "文件夹";
  const ext = String(it.ext || "");
  if (FS_TYPE[ext]) return FS_TYPE[ext];
  if (!ext) return FS_NAME[it.kind] || "文件";
  return ext.toUpperCase() + " " + (FS_NAME[it.kind] || "文件");
}
function fsDate(ts) {
  const n = Number(ts) || 0;
  if (!n) return "—";
  const d = new Date(n * 1000);
  const p = (x) => String(x).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
}

function fsCrumbsHTML(path) {
  const out = ['<button type="button" class="fsc" data-fspath="">此电脑</button>'];
  if (!path) return out.join("");
  const parts = path.split(/[\\/]+/).filter(Boolean);
  let acc = "";
  parts.forEach((p) => {
    acc += acc ? "\\" + p : p; /* 首段是盘符，拼成 C:，末段补反斜杠由后端容忍 */
    const target = /:$/.test(acc) ? acc + "\\" : acc;
    out.push('<i class="fssep" aria-hidden="true">›</i>');
    const label = fsPlaceName(target) || (/:$/.test(acc) ? fsDriveName(acc) : "") || p;
    out.push(`<button type="button" class="fsc" data-fspath="${esc(target)}">${esc(label)}</button>`);
  });
  return out.join("");
}

/* 桌面、下载这类已知位置，路径末段是 Desktop / Downloads，显示时装回中文名 */
function fsPlaceName(path) {
  const p = String(path || "").replace(/[\\/]+$/, "").toLowerCase();
  if (!p) return "";
  const hit = (FS.places || []).find((x) => String(x.path || "").replace(/[\\/]+$/, "").toLowerCase() === p);
  return hit ? hit.name : "";
}

/* 盘符要是带卷标，面包屑里也把卷标写出来：H: 新加卷 */
function fsDriveName(letter) {
  const key = String(letter || "").toUpperCase();
  const hit = (FS.drives || []).find((d) => String(d.path || "").toUpperCase().startsWith(key));
  return hit ? hit.name : "";
}

function fsNodeHTML(it) {
  const isDir = it.kind === "dir";
  const thumbable = it.kind === "image" || it.kind === "video";
  const icon = FS_ICON[it.kind] || "#i-doc";
  const face = thumbable
    ? `<img class="fsimg" loading="lazy" decoding="async" src="/api/fs/thumb?w=320&amp;path=${encodeURIComponent(it.path)}" alt="">`
    : `<span class="fsglyph"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="${icon}"/></svg></span>`;
  const meta = isDir
    ? "文件夹"
    : (it.ext ? String(it.ext).toUpperCase() : FS_NAME[it.kind] || "文件") + " · " + humanSize(it.size);
  const badge = !isDir && !thumbable && it.ext ? `<span class="fsbadge">${esc(String(it.ext).slice(0, 4).toUpperCase())}</span>` : "";
  return `<article class="fsnode is-${it.kind}" data-fspath="${esc(it.path)}" data-fskind="${it.kind}" title="${esc(it.path)}">
    <div class="fscrop${isDir ? " is-folder" : ""}">${face}${badge}</div>
    <span class="fsname">${esc(it.name)}</span>
    <span class="fsmeta">${esc(meta)}</span>
  </article>`;
}

/* 总量上千 GB 就换 TB 读，别让人自己数位数 */
function fsBig(n) {
  const g = (Number(n) || 0) / 1073741824;
  return g >= 1024 ? (g / 1024).toFixed(2) + " TB" : humanSize(n);
}

/* 盘符卡：横向一条把话说清——盘符、占用百分比、已用/总量、剩余 */
function fsDriveHTML(d) {
  const total = Number(d.total) || 0;
  const free = Number(d.free) || 0;
  const used = Math.max(0, total - free);
  const pct = total ? Math.min(100, (used / total) * 100) : 0;
  const m = String(d.name || d.path || "").match(/[A-Za-z]/);
  const letter = m ? m[0].toUpperCase() : "?";
  return `<article class="fsnode is-drive" data-fspath="${esc(d.path)}" data-fskind="dir" title="${esc(d.path)}">
    <span class="fsdletter" aria-hidden="true">${esc(letter)}</span>
    <div class="fsdmain">
      <div class="fsdhead">
        <span class="fsname">${esc(d.name)}</span>
        <span class="fsdpct">${Math.round(pct)}%</span>
      </div>
      <span class="fsgauge" aria-hidden="true"><i style="width:${pct.toFixed(1)}%"></i></span>
      <div class="fsdfoot">
        <span class="fsmeta">${humanSize(used)} / ${humanSize(total)}</span>
        <span class="fsdfree">剩 ${humanSize(free)}</span>
      </div>
    </div>
  </article>`;
}

/* 常用位置：桌面、下载、文档、图片、音乐、视频（路径由后端按系统已知文件夹取） */
function fsPlacesHTML() {
  const list = FS.places || [];
  if (!list.length) return "";
  const out = ['<span class="fsplace-lead">常用位置</span>'];
  list.forEach((p) => {
    out.push(
      `<button type="button" class="fsplace" data-fspath="${esc(p.path)}" title="${esc(p.path)}">
        <svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-folder"/></svg><span>${esc(p.name)}</span>
      </button>`
    );
  });
  return out.join("");
}

/* 详细信息视图：一行一个，名称 / 修改日期 / 类型 / 大小，和资源管理器同一套读法 */
function fsRowHTML(it) {
  const isDir = it.kind === "dir";
  const icon = FS_ICON[it.kind] || "#i-doc";
  return `<div class="fsrow is-${it.kind}" role="button" tabindex="0" data-fspath="${esc(it.path)}" data-fskind="${it.kind}" title="${esc(it.path)}">
    <span class="fsric"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="${icon}"/></svg></span>
    <span class="fsrname">${esc(it.name)}</span>
    <span class="fsrdate">${esc(fsDate(it.mtime))}</span>
    <span class="fsrtype">${esc(fsTypeName(it))}</span>
    <span class="fsrsize">${isDir ? "—" : esc(humanSize(it.size))}</span>
  </div>`;
}

const FS_HEAD_FILES = '<div class="fshd"><span></span><span>名称</span><span>修改日期</span><span>类型</span><span>大小</span></div>';
const FS_HEAD_DRIVES = '<div class="fshd"><span></span><span>名称</span><span>类型</span><span>已用</span><span>剩余</span></div>';

function fsDriveRowHTML(d) {
  const total = Number(d.total) || 0;
  const free = Number(d.free) || 0;
  const used = Math.max(0, total - free);
  const m = String(d.name || d.path || "").match(/[A-Za-z]/);
  const letter = m ? m[0].toUpperCase() : "?";
  return `<div class="fsrow is-drive" role="button" tabindex="0" data-fspath="${esc(d.path)}" data-fskind="dir" title="${esc(d.path)}">
    <span class="fsric"><i class="fsdletter is-sm" aria-hidden="true">${esc(letter)}</i></span>
    <span class="fsrname">${esc(d.name)}</span>
    <span class="fsrdate">本地磁盘</span>
    <span class="fsrtype">${esc(humanSize(used))}</span>
    <span class="fsrsize">${esc(humanSize(free))}</span>
  </div>`;
}

function renderFolders() {
  syncViewVisibility();
  noteScrollKey(["fs", (FS.data && FS.data.path) || FS.path || "", FS.view, S.query.trim()].join("|"));
  const atRoot = !FS.path;
  const dirs = (FS.data && FS.data.dirs) || [];
  const files = (FS.data && FS.data.files) || [];
  const nodes = atRoot ? FS.drives || [] : dirs.concat(files);
  const q = S.query.trim().toLowerCase();
  const list = q ? nodes.filter((x) => String(x.name || "").toLowerCase().includes(q)) : nodes;
  S.rendered = list;
  $("#count").textContent = list.length;
  let title = "此电脑";
  if (!atRoot) {
    const cur = String((FS.data && FS.data.path) || FS.path || "");
    const place = fsPlaceName(cur);
    const m = /^([A-Za-z]):\\?$/.exec(cur);
    const drive = m ? (FS.drives || []).find((d) => String(d.path || "").toUpperCase().startsWith(m[1].toUpperCase() + ":")) : null;
    title = place || (drive ? drive.name : (FS.data && FS.data.name) || "文件夹");
  }
  $("#title").textContent = title;

  /* 文件页是纯文件系统：媒体页的「自动分类」「文件夹」两排在这里一律收掉，否则会串台 */
  const frow = $("#foldRow");
  if (frow) {
    frow.hidden = true;
    frow.innerHTML = "";
  }
  const mrow = $("#mcatRow");
  if (mrow) {
    mrow.hidden = true;
    mrow.innerHTML = "";
  }

  const places = $("#fsPlaces");
  if (places) {
    const html = atRoot ? fsPlacesHTML() : "";
    places.innerHTML = html;
    places.hidden = !html;
  }

  const bar = $("#fsBar");
  if (bar) bar.hidden = false;
  const crumbs = $("#fsCrumbs");
  if (crumbs) {
    crumbs.innerHTML = fsCrumbsHTML(FS.path);
    const cur = crumbs.querySelector(".fsc:last-of-type");
    if (cur) cur.classList.add("is-cur");
  }
  const up = $("#fsUp");
  if (up) up.disabled = atRoot || FS.busy;
  const note = $("#fsNote");
  if (note) {
    const disk = FS.data && FS.data.disk;
    if (FS.busy) {
      note.textContent = "读取中…";
    } else if (atRoot) {
      const tot = list.reduce((a, d) => a + (Number(d.total) || 0), 0);
      const fre = list.reduce((a, d) => a + (Number(d.free) || 0), 0);
      note.textContent = tot ? `${list.length} 个盘 · 共 ${fsBig(tot)} · 剩 ${fsBig(fre)}` : "";
    } else {
      note.textContent = disk ? humanSize(disk.free) + " 可用" : "";
    }
  }
  syncViewSegs();

  const isList = FS.view === "list";

  const empty = $("#empty");
  if (!list.length) {
    gridEl.innerHTML = "";
    empty.hidden = false;
    const err = FS.data && FS.data.error;
    $("#emptyTitle").textContent = err ? err : q ? `未找到「${S.query.trim()}」` : FS.busy ? "正在读取目录…" : "此文件夹为空";
    $("#emptyText").textContent = err ? "可以返回上一级，或换一个位置。" : "";
    return;
  }
  empty.hidden = true;
  if (atRoot) {
    gridEl.innerHTML = isList
      ? FS_HEAD_DRIVES + list.map(fsDriveRowHTML).join("")
      : list.map(fsDriveHTML).join("");
    return;
  }
  gridEl.innerHTML = isList
    ? FS_HEAD_FILES + list.map(fsRowHTML).join("")
    : list.map(fsNodeHTML).join("");
}

async function fsGo(path) {
  const seq = ++FS.seq;
  FS.path = path || "";
  FS.busy = true;
  FS.data = FS.path ? FS.data : null;
  renderFolders();
  try {
    if (FS.path) {
      const d = await api("/api/fs/list?path=" + encodeURIComponent(FS.path));
      if (seq !== FS.seq) return;
      FS.data = d;
      if (!d.ok) FS.path = d.path || FS.path;
    } else {
      const [d, pl] = await Promise.all([api("/api/fs/drives"), api("/api/fs/places").catch(() => null)]);
      if (seq !== FS.seq) return;
      FS.drives = d.drives || [];
      if (pl && pl.places) FS.places = pl.places;
      FS.data = null;
    }
  } catch (e) {
    if (seq !== FS.seq) return;
    FS.data = { ok: false, error: "无法读取该位置", dirs: [], files: [] };
  }
  if (seq !== FS.seq) return;
  FS.busy = false;
  /* 读盘还没回来人就换了页：别把这份目录贴到文档或别的页上 */
  if (S.mode === "folders") renderFolders();
}

/* 一个文件怎么"开"：图片进查看器，音视频进内置播放器，其它能交给系统才交 */
function fsOpenNode(path, kind) {
  if (kind === "dir") return fsGo(path);
  if (kind === "image") return ivOpenFromFs(path);
  if (kind === "video" || kind === "audio") {
    const list = ((FS.data && FS.data.files) || []).filter((x) => x.kind === kind);
    const items = list.map((x) => ({ id: x.path, name: x.name, path: x.path, ext: x.ext, size: x.size, play: x.play, raw: true }));
    const idx = Math.max(0, items.findIndex((x) => x.path === path));
    if (!items.length) return;
    P.kind = kind;
    P.list = items;
    P.idx = idx;
    return playerLoad(true);
  }
  return api("/api/fs/open", { method: "POST", body: JSON.stringify({ path }) });
}

function mediaPoll(kind, left) {
  setTimeout(async () => {
    if (S.mediaKind !== kind) return;
    const meta = (S.media[kind] || {}).meta || {};
    if (!meta.scanning && meta.count) return;
    await loadMedia(kind);
    if (left > 0) mediaPoll(kind, left - 1);
  }, 1200);
}

async function loadMedia(kind) {
  const data = await api("/api/media?kind=" + kind);
  S.media[kind] = { items: data.items || [], meta: data.meta || {} };
  const el = $(kind === "video" ? "#c-videos" : kind === "audio" ? "#c-audio" : "#c-images");
  if (el) el.textContent = (data.meta && data.meta.count) || 0;
  if (S.mediaKind === kind && (S.mode === "images" || S.mode === "videos")) renderMedia();
  const meta = data.meta || {};
  if (!meta.count || meta.scanning) mediaPoll(kind, 12);
}

async function loadFolders() {
  const el = $("#c-folders");
  if (el) el.textContent = "";
  if (S.mode === "folders") await fsGo(FS.path);
}

/* ============================================================ 自带播放器
   音频 / 视频都走同一个底部条；视频另有浮层舞台。
   取流走 /api/media/stream（后端支持 Range，所以进度条能拖）。 */
const P = { kind: "", list: [], idx: -1, mode: 0, vol: 1, muted: false, drag: false };
let bindPlayerPoke = null;

function pvA() { return $("#pvAudio"); }
function pvV() { return $("#pvVideo"); }

/* 一条流地址：索引里的媒体走 /api/media/stream，文件浏览里的走 /api/fs/raw。
   两者在后端都支持 Range，所以进度条能拖，也不用先整份下载。 */
function streamOf(it) {
  if (it.raw) return "/api/fs/raw?path=" + encodeURIComponent(it.path || "");
  return "/api/media/stream?kind=" + encodeURIComponent(P.kind) + "&id=" + encodeURIComponent(it.id);
}
function thumbOf(it) {
  if (it.raw) return "/api/fs/thumb?w=480&path=" + encodeURIComponent(it.path || "");
  return "/api/media/thumb?kind=" + encodeURIComponent(P.kind) + "&id=" + encodeURIComponent(it.id);
}

function fmtTime(sec) {
  if (!isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m + ":" + String(s).padStart(2, "0");
}

function pvMedia() {
  return P.kind === "video" ? pvV() : pvA();
}

function paintPlayIcon() {
  const m = pvMedia();
  const playing = HIFI.active ? !!(HIFI.st && HIFI.st.playing) : (m && !m.paused && !m.ended);
  const path = $("#pvPlayIcon");
  if (path) path.setAttribute("d", playing ? "M8.6 5.6h2.9v12.8H8.6zM12.5 5.6h2.9v12.8h-2.9z" : "M8 5.2 19 12 8 18.8z");
  const vpath = $("#vPlayIcon");
  if (vpath) vpath.setAttribute("d", playing ? "M8.6 5.6h2.9v12.8H8.6zM12.5 5.6h2.9v12.8h-2.9z" : "M8 5.2 19 12 8 18.8z");
  const btn = $("#pvPlay");
  if (btn) btn.setAttribute("aria-label", playing ? "暂停" : "播放");
  const pl = $("#player");
  if (pl) pl.classList.toggle("is-playing", !!playing);
  /* 视频控件别在播放时自动藏掉，鼠标停一会儿再淡出 */
  const stage = $("#pvStage");
  if (stage) stage.classList.toggle("is-playing", !!playing);
}

function playerOpen(kind, id) {
  const list = mediaItems();
  if (!list.length) return;
  let i = list.findIndex((x) => x.id === id);
  if (i < 0) i = 0;
  P.kind = kind;
  P.list = list;
  P.idx = i;
  playerLoad(true);
}

/* ============================================================ 高保真独占
   走 WASAPI 独占把 PCM 原样推给声卡，绕开浏览器的共享混音器——那里会把
   96kHz/24bit 统一重采样成设备采样率。独占通道只吃 WAV；设备不接受或
   格式不对时自动退回普通播放，不留死路。 */
const HIFI = {
  // 三态：ask 每次询问 / always 一直独占 / never 一直普通
  mode: (function () {
    const m = localStorage.getItem("nova.hifi.mode");
    // 默认每次询问：无损开播前先问一句，用户自己决定要不要把声卡独占掉
    return m === "ask" || m === "always" || m === "never" ? m : "ask";
  })(),
  on: false,          // 由 mode 派生：只有 always 才不打招呼直接直推
  active: false,
  st: null,
  timer: 0,
  ended: false,
  pending: null,      // 正在等用户回答的那一次播放
  askTimer: 0,
  sessionPick: null,  // 本次开着软件里已经答过一次，接着听就照上次来，不再每首都问
};
HIFI.on = HIFI.mode === "always";

function hifiSetMode(m) {
  HIFI.mode = m;
  HIFI.on = m === "always";
  HIFI.sessionPick = null;
  try {
    localStorage.setItem("nova.hifi.mode", m);
  } catch (e) {}
  hifiRefresh();
}

function hifiRefresh() {
  const b = $("#pvHifi");
  if (!b) return;
  b.classList.toggle("on", HIFI.mode === "always");
  b.classList.toggle("ask", HIFI.mode === "ask");
  b.title =
    HIFI.mode === "always"
      ? "高保真独占：一直开 · 无损 WAV 直接 WASAPI 直推（点一下改成每次询问）"
      : HIFI.mode === "ask"
      ? "高保真独占：每次询问 · 无损文件开播前问你一句（点一下改成一直开）"
      : "高保真独占：关 · 全部走系统混音（点一下改成每次询问）";
}

function hifiStop(force) {
  if (HIFI.timer) {
    clearInterval(HIFI.timer);
    HIFI.timer = 0;
  }
  // force：视频要出声时必须把独占放开（否则声卡被占着，视频就是哑的）
  if (HIFI.active || force) {
    api("/api/hifi/ctl", { method: "POST", body: JSON.stringify({ action: "stop" }) }).catch(() => {});
  }
  HIFI.active = false;
  HIFI.st = null;
  hifiRefresh();
}

function hifiCtl(action, sec) {
  const body = { action };
  if (sec !== undefined) body.sec = sec;
  return api("/api/hifi/ctl", { method: "POST", body: JSON.stringify(body) }).catch(() => null);
}

function hifiVolume(v) {
  return api("/api/hifi/volume", { method: "POST", body: JSON.stringify({ volume: v }) }).catch(() => null);
}

function hifiPaint() {
  const s = HIFI.st;
  if (!s || !s.open) return;
  const dur = s.duration || 0;
  const cur = s.position || 0;
  const ratio = dur > 0 ? Math.min(1, cur / dur) : 0;
  $("#pvFill").style.transform = "scaleX(" + ratio.toFixed(4) + ")";
  $("#pvKnob").style.left = (ratio * 100).toFixed(2) + "%";
  $("#pvCur").textContent = fmtTime(cur);
  $("#pvDur").textContent = dur > 0 ? fmtTime(dur) : "--:--";
}

function hifiEnded() {
  if (HIFI.ended) return;
  HIFI.ended = true;
  setTimeout(() => {
    HIFI.ended = false;
  }, 800);
  if (P.mode === 1) {
    hifiCtl("seek", 0).then(() => hifiCtl("play"));
    return;
  }
  if (P.mode === 2) {
    paintPlayIcon();
    return;
  }
  playerStep(1);
}

function hifiTick() {
  if (HIFI.timer) clearInterval(HIFI.timer);
  HIFI.timer = setInterval(async () => {
    if (!HIFI.active) return;
    const s = await api("/api/hifi/state").catch(() => null);
    if (!s || !s.ok) {
      hifiStop();
      return;
    }
    HIFI.st = s;
    hifiPaint();
    paintPlayIcon();
    if (!s.playing && s.duration && s.position >= s.duration - 0.25) hifiEnded();
  }, 250);
}

async function hifiOpen(it, autoplay) {
  try {
    const r = await api("/api/hifi/open", {
      method: "POST",
      body: JSON.stringify({ path: it.path || "", autoplay: !!autoplay }),
    });
    if (!r || !r.ok) {
      hifiSetMode("never");
      toast((r && r.reason ? r.reason : "独占通道打不开") + "，这次走普通播放", "warn", 3600);
      return false;
    }
    HIFI.active = true;
    HIFI.st = {
      open: true,
      playing: !!autoplay,
      position: 0,
      duration: r.duration || 0,
      exact: r.exact,
      format: r.format,
    };
    $("#pvSub").textContent = [String(it.ext || "").toUpperCase(), r.format, "独占直推"].filter(Boolean).join(" · ");
    const chName = r.channels === 1 ? "单声道" : r.channels === 2 ? "立体声" : r.channels ? r.channels + " 声道" : "";
    $("#pvSub").title =
      "WASAPI 独占 · " + (r.device || "") + (chName ? " · " + chName : "") +
      (r.exact ? " · 位完美，未经过混音器" : " · " + (r.reason || ""));
    hifiRefresh();
    hifiTick();
    hifiPaint();
    paintPlayIcon();
    return true;
  } catch (e) {
    return false;
  }
}

/* 音量：播放器底部那一条和视频条里那一条永远是同一个值，改一边两边都动 */
function paintVol() {
  const s = "scaleX(" + (P.muted ? 0 : P.vol).toFixed(3) + ")";
  const f1 = $("#pvVolFill");
  if (f1) f1.style.transform = s;
  const f2 = $("#vVolFill");
  if (f2) f2.style.transform = s;
  const b1 = $("#pvMute");
  if (b1) b1.classList.toggle("on", P.muted);
  const b2 = $("#vMute");
  if (b2) b2.classList.toggle("on", P.muted);
}

/* 无损开播前的独占询问：贴在播放器上方的一条窄卡，不遮画面 */
function hifiAskClose() {
  const el = $("#hifiAsk");
  if (el) el.hidden = true;
  if (HIFI.askTimer) {
    clearTimeout(HIFI.askTimer);
    HIFI.askTimer = 0;
  }
  HIFI.pending = null;
}

function hifiAskShow(spec, act) {
  HIFI.pending = { act };
  const box = $("#hifiAsk");
  if (!box) {
    act("normal");
    return;
  }
  const t = $("#haTitle");
  const s = $("#haSub");
  if (t) t.textContent = "这条是无损音频 · " + spec;
  if (s) s.textContent = "要不要独占直推？独占时别的软件会没声音";
  const rm = $("#haRemember");
  if (rm) rm.checked = false;
  box.hidden = false;
  if (HIFI.askTimer) clearTimeout(HIFI.askTimer);
  // 十二秒没人搭理就按普通播放走，别把开播卡在这儿
  HIFI.askTimer = setTimeout(() => {
    if (HIFI.pending) hifiAskPick("normal");
  }, 12000);
}

function hifiAskPick(which) {
  const pd = HIFI.pending;
  if (!pd) return;
  const rm = $("#haRemember");
  const remember = !!(rm && rm.checked);
  HIFI.sessionPick = which;
  hifiAskClose();
  if (remember) hifiSetMode(which === "hifi" ? "always" : "never");
  pd.act(which);
}

function playerLoad(autoplay) {
  const it = P.list[P.idx];
  if (!it) return;
  const src = streamOf(it);
  const pl = $("#player");
  pl.hidden = false;
  document.body.classList.add("player-on");
  const cover = $("#pvCover");
  cover.classList.remove("is-empty");
  cover.onerror = () => cover.classList.add("is-empty");
  cover.src = thumbOf(it);
  $("#pvTitle").textContent = it.name || "未命名";
  $("#pvTitle").title = it.path || it.name || "";
  $("#pvSub").textContent =
    (it.ext ? String(it.ext).toUpperCase() + " · " : "") + humanSize(it.size) + (it.play === false ? " · 交给系统播放" : "");
  $("#pvCur").textContent = "0:00";
  $("#pvDur").textContent = "0:00";
  $("#pvFill").style.transform = "scaleX(0)";
  $("#pvKnob").style.left = "0%";

  const a = pvA();
  const v = pvV();
  const stage = $("#pvStage");
  if (P.kind === "video") {
    hifiStop(true);          // 视频走浏览器出声，先把独占让出来
    hifiAskClose();
    a.pause();
    a.removeAttribute("src");
    a.load();
    stage.hidden = false;
    const vc = $("#vCur");
    const vd = $("#vDur");
    const vf2 = $("#vFill");
    if (vc) vc.textContent = "0:00";
    if (vd) vd.textContent = "0:00";
    if (vf2) vf2.style.transform = "scaleX(0)";
    v.src = src;
    v.muted = !!P.muted;
    v.volume = P.muted ? 0 : P.vol;
    if (bindPlayerPoke) bindPlayerPoke();
    if (autoplay) v.play().catch(() => toast("内置内核不支持该视频格式，双击卡片可交由系统播放器打开", "warn", 4200));
  } else {
    v.pause();
    v.removeAttribute("src");
    v.load();
    stage.hidden = true;
    hifiStop();
    a.removeAttribute("src");
    a.load();
    hifiAskClose();

    const startNormal = () => {
      a.src = src;
      a.volume = P.muted ? 0 : P.vol;
      if (autoplay) a.play().catch(() => toast("内置播放器不支持该格式，双击卡片可交由系统播放器打开", "warn", 4200));
    };
    // 独占通道只吃 WAV，别的格式就算无损也只能走系统混音
    const isWav = /^wav$/i.test(String(it.ext || ""));
    const startHifi = () => {
      if (!isWav) return startNormal();
      return hifiOpen(it, autoplay).then((ok) => {
        if (!ok) startNormal();
      });
    };

    // 先读文件头：副标题要标真实规格，同时据此决定这一条要不要问"走不走独占"
    const key = it.id || it.path;
    fetch("/api/audio/info?" + (it.raw
      ? "path=" + encodeURIComponent(it.path || "")
      : "id=" + encodeURIComponent(it.id || "")))
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .then((sp) => {
        const cur = P.list[P.idx];
        if (!cur || (cur.id || cur.path) !== key) return;   // 已经切到别的曲目，这次作废
        if ($("#player").hidden) return;                    // 播放器在等这份数据的路上被关了
        const bits = [];
        if (sp && sp.bits && sp.sample_rate) {
          bits.push(sp.bits + "bit/" + (sp.sample_rate % 1000 ? (sp.sample_rate / 1000).toFixed(1) : sp.sample_rate / 1000) + "kHz");
        } else if (sp && sp.sample_rate) {
          bits.push((sp.sample_rate / 1000).toFixed(1) + "kHz");
        }
        const lossless = !!(sp && sp.lossless);
        if (sp && (bits.length || lossless)) {
          const short = [String(cur.ext || "").toUpperCase(), bits.join(""), lossless ? "无损" : "有损"].filter(Boolean).join(" · ");
          $("#pvSub").textContent = short;
          $("#pvSub").title = sp.spec || short;
        }
        if (HIFI.mode === "always") return void startHifi();
        if (HIFI.mode === "never" || !lossless || !isWav) return void startNormal();
        // 这一轮已经答过一次就照上次来，听整张专辑不必每首都问
        if (HIFI.sessionPick) return void (HIFI.sessionPick === "hifi" ? startHifi() : startNormal());
        hifiAskShow(bits.join("") || "无损", (which) => {
          if (which === "hifi") startHifi();
          else startNormal();
        });
      });
  }
  paintVol();
  paintPlayIcon();
}

function playerToggle() {
  if (HIFI.active) {
    const playing = !!(HIFI.st && HIFI.st.playing);
    hifiCtl(playing ? "pause" : "play").then((r) => {
      if (HIFI.st) HIFI.st.playing = r && r.playing !== undefined ? !!r.playing : !playing;
      paintPlayIcon();
    });
    return;
  }
  const m = pvMedia();
  if (!m || !m.src) return;
  if (m.paused) m.play().catch(() => {});
  else m.pause();
}

function playerStep(delta) {
  if (!P.list.length) return;
  const next = (P.idx + delta + P.list.length) % P.list.length;
  P.idx = next;
  playerLoad(true);
}

function playerClose() {
  hifiStop();
  hifiAskClose();
  const a = pvA();
  const v = pvV();
  a.pause();
  v.pause();
  a.removeAttribute("src");
  v.removeAttribute("src");
  a.load();
  v.load();
  $("#pvStage").hidden = true;
  $("#player").hidden = true;
  document.body.classList.remove("player-on");
  paintPlayIcon();
}

function paintSeek() {
  const m = pvMedia();
  if (!m) return;
  const dur = isFinite(m.duration) ? m.duration : 0;
  const cur = m.currentTime || 0;
  const ratio = dur > 0 ? Math.min(1, cur / dur) : 0;
  $("#pvFill").style.transform = "scaleX(" + ratio.toFixed(4) + ")";
  $("#pvKnob").style.left = (ratio * 100).toFixed(2) + "%";
  $("#pvCur").textContent = fmtTime(cur);
  $("#pvDur").textContent = dur > 0 ? fmtTime(dur) : "--:--";
  /* 视频舞台那套控件同步 */
  if (P.kind === "video") {
    const f = $("#vFill");
    const k = $("#vKnob");
    if (f) f.style.transform = "scaleX(" + ratio.toFixed(4) + ")";
    if (k) k.style.left = (ratio * 100).toFixed(2) + "%";
    const c = $("#vCur");
    const d = $("#vDur");
    if (c) c.textContent = fmtTime(cur);
    if (d) d.textContent = dur > 0 ? fmtTime(dur) : "--:--";
  }
}

function bindPlayer() {
  const a = pvA();
  const v = pvV();
  [a, v].forEach((m) => {
    m.addEventListener("timeupdate", () => {
      if (m === pvMedia()) paintSeek();
    });
    m.addEventListener("loadedmetadata", () => {
      if (m === pvMedia()) paintSeek();
    });
    m.addEventListener("play", paintPlayIcon);
    m.addEventListener("pause", paintPlayIcon);
    m.addEventListener("ended", () => {
      if (m !== pvMedia()) return;
      if (P.mode === 1) {
        m.currentTime = 0;
        m.play().catch(() => {});
        return;
      }
      if (P.mode === 2) {
        paintPlayIcon();
        return;
      }
      playerStep(1);
    });
    m.addEventListener("error", () => {
      if (m !== pvMedia()) return;
      toast("内置播放器无法播放该文件，双击卡片可交由系统播放器处理", "warn", 4200);
      paintPlayIcon();
    });
  });

  $("#pvPlay").addEventListener("click", playerToggle);
  $("#pvPrev").addEventListener("click", () => playerStep(-1));
  $("#pvNext").addEventListener("click", () => playerStep(1));
  $("#pvClose").addEventListener("click", playerClose);
  $("#pvStageClose").addEventListener("click", playerClose);

  const modeTip = ["列表循环", "单曲循环", "播完就停"];
  $("#pvLoop").addEventListener("click", () => {
    P.mode = (P.mode + 1) % 3;
    $("#pvLoop").classList.toggle("on", P.mode === 1);
    $("#pvLoop").title = "播放模式：" + modeTip[P.mode];
    toast("播放模式：" + modeTip[P.mode], "bolt", 1600);
  });

  const seekTo = (clientX, trackSel) => {
    const box = $(trackSel || "#pvTrack").getBoundingClientRect();
    if (!box.width) return;
    const r = Math.max(0, Math.min(1, (clientX - box.left) / box.width));
    if (HIFI.active) {
      const dur = (HIFI.st && HIFI.st.duration) || 0;
      if (!dur) return;
      hifiCtl("seek", r * dur).then(() => {
        if (HIFI.st) HIFI.st.position = r * dur;
        hifiPaint();
      });
      return;
    }
    const m = pvMedia();
    if (!m || !isFinite(m.duration)) return;
    m.currentTime = r * m.duration;
    paintSeek();
  };
  const bindTrack = (sel) => {
    const track = $(sel);
    if (!track) return;
    track.addEventListener("pointerdown", (e) => {
      P.drag = true;
      track.setPointerCapture(e.pointerId);
      seekTo(e.clientX, sel);
    });
    track.addEventListener("pointermove", (e) => {
      if (P.drag) seekTo(e.clientX, sel);
    });
    track.addEventListener("pointerup", (e) => {
      P.drag = false;
      try {
        track.releasePointerCapture(e.pointerId);
      } catch {}
    });
    track.addEventListener("pointercancel", () => {
      P.drag = false;
    });
  };
  bindTrack("#pvTrack");
  bindTrack("#vTrack");

  /* 视频舞台自己的一套控件 */
  const vStage = $("#pvStage");
  let ctlTimer = 0;
  const pokeCtl = () => {
    if (!vStage) return;
    vStage.classList.add("ctl-on");
    clearTimeout(ctlTimer);
    ctlTimer = setTimeout(() => vStage.classList.remove("ctl-on"), 2600);
  };
  window.pokeVideoCtl = pokeCtl;
  if (vStage) {
    vStage.addEventListener("mousemove", pokeCtl);
    vStage.addEventListener("mouseenter", pokeCtl);
    vStage.addEventListener("pointerdown", pokeCtl);
    bindPlayerPoke = pokeCtl;
  }
  const vPlay = $("#vPlay");
  if (vPlay) vPlay.addEventListener("click", playerToggle);
  const vMute = $("#vMute");
  if (vMute)
    vMute.addEventListener("click", () => {
      P.muted = !P.muted;
      const m = pvMedia();
      if (m) m.volume = P.muted ? 0 : P.vol;
      paintVol();
    });
  const vLoop = $("#vLoop");
  if (vLoop)
    vLoop.addEventListener("click", () => {
      const v = pvV();
      v.loop = !v.loop;
      vLoop.classList.toggle("on", v.loop);
      toast(v.loop ? "单个视频循环播放" : "循环已关", "bolt", 1500);
    });

  const volSet = (clientX) => {
    const box = $("#pvVolTrack").getBoundingClientRect();
    if (!box.width) return;
    P.vol = Math.max(0, Math.min(1, (clientX - box.left) / box.width));
    P.muted = false;
    if (HIFI.active) hifiVolume(P.vol);
    else {
      const m = pvMedia();
      if (m) m.volume = P.vol;
    }
    paintVol();
  };
  const vt = $("#pvVolTrack");
  vt.addEventListener("pointerdown", (e) => {
    vt.setPointerCapture(e.pointerId);
    volSet(e.clientX);
  });
  vt.addEventListener("pointermove", (e) => {
    if (e.buttons) volSet(e.clientX);
  });

  // 视频全屏时那一条控制栏里的音量：拖它同一个 P.vol，两边显示同步
  const vvt = $("#vVolTrack");
  if (vvt) {
    const vset = (clientX) => {
      const box = vvt.getBoundingClientRect();
      if (!box.width) return;
      P.vol = Math.max(0, Math.min(1, (clientX - box.left) / box.width));
      P.muted = false;
      const m = pvMedia();
      if (m) m.volume = P.vol;
      paintVol();
    };
    vvt.addEventListener("pointerdown", (e) => {
      vvt.setPointerCapture(e.pointerId);
      vset(e.clientX);
    });
    vvt.addEventListener("pointermove", (e) => {
      if (e.buttons) vset(e.clientX);
    });
  }

  $("#pvMute").addEventListener("click", () => {
    P.muted = !P.muted;
    if (HIFI.active) hifiVolume(P.muted ? 0 : P.vol);
    else {
      const m = pvMedia();
      if (m) m.volume = P.muted ? 0 : P.vol;
    }
    paintVol();
  });
  paintVol();

  // 无损开播询问条上的两个按钮
  const haHi = $("#haHi");
  if (haHi) haHi.addEventListener("click", () => hifiAskPick("hifi"));
  const haNorm = $("#haNorm");
  if (haNorm) haNorm.addEventListener("click", () => hifiAskPick("normal"));

  const hb = $("#pvHifi");
  if (hb)
    hb.addEventListener("click", () => {
      // 每次询问 → 一直独占 → 一直普通 → 每次询问
      const next = HIFI.mode === "ask" ? "always" : HIFI.mode === "always" ? "never" : "ask";
      hifiSetMode(next);
      toast(
        next === "always"
          ? "高保真独占：一直开 · 无损 WAV 直接直推声卡"
          : next === "ask"
          ? "高保真独占：每次询问 · 无损开播前问你一句"
          : "高保真独占：关 · 全部走系统混音",
        "bolt",
        2400
      );
      if (P.kind === "audio" && P.list.length && !$("#player").hidden) {
        const wasPlaying = !!(HIFI.st && HIFI.st.playing);
        playerLoad(wasPlaying || next === "always");
      }
    });
  hifiRefresh();

  document.addEventListener("keydown", (e) => {
    if (e.code !== "Space") return;
    const el = document.activeElement;
    const tag = el && el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || (el && el.isContentEditable)) return;
    if ($("#player").hidden) return;
    e.preventDefault();
    playerToggle();
  });
}

bindPlayer();

/* ============================================================ 图片查看器
   直接把原文件字节喂给 <img>，所以 4K 就是 4K 解码、放大看细节也是真的。
   fit 是"整张塞进舞台"的倍率，scale 是在 fit 之上再乘的倍率。 */
const IV = { list: [], idx: 0, fit: 1, scale: 1, tx: 0, ty: 0, natW: 0, natH: 0, drag: null };

function ivNorm(it, kindHint) {
  const ext = (it.ext || (it.name || "").split(".").pop() || "").toLowerCase();
  return {
    path: it.path || "",
    name: it.name || "未命名",
    size: it.size || 0,
    ext,
    kind: it.kind || kindHint || "image",
  };
}

function ivShowList(items, idx) {
  const box = $("#iv");
  if (!box || !items.length) return;
  IV.list = items;
  IV.idx = Math.max(0, Math.min(items.length - 1, idx));
  box.hidden = false;
  document.body.classList.add("iv-on");
  ivLoad();
}

function ivLoad() {
  const it = IV.list[IV.idx];
  if (!it) return;
  const img = $("#ivImg");
  IV.scale = 1;
  IV.tx = 0;
  IV.ty = 0;
  $("#ivLoading").hidden = false;
  $("#ivName").textContent = it.name;
  $("#ivInfo").textContent = "解码中…";
  img.src = "/api/fs/raw?path=" + encodeURIComponent(it.path);
  const prev = $("#ivPrev");
  const next = $("#ivNext");
  if (prev) prev.disabled = IV.list.length < 2;
  if (next) next.disabled = IV.list.length < 2;
}

function ivPaint() {
  const img = $("#ivImg");
  const stage = $("#ivStage");
  if (!img || !stage || !IV.natW) return;
  const sw = stage.clientWidth - 40;
  const sh = stage.clientHeight - 40;
  IV.fit = Math.min(sw / IV.natW, sh / IV.natH, 1);
  const w = Math.max(16, IV.natW * IV.fit * IV.scale);
  img.style.width = w + "px";
  img.style.height = "auto";
  img.style.transform = `translate3d(${IV.tx.toFixed(1)}px, ${IV.ty.toFixed(1)}px, 0)`;
  const pct = Math.round(IV.fit * IV.scale * 100);
  $("#ivPct").textContent = pct + "%";
  stage.classList.toggle("is-pan", IV.scale * IV.fit > 1.001);
}

function ivInfoText() {
  const it = IV.list[IV.idx];
  if (!it) return;
  const mp = (IV.natW * IV.natH) / 1e6;
  let tag = "";
  if (IV.natW >= 7680) tag = " · 8K";
  else if (IV.natW >= 3840 || IV.natH >= 2160) tag = " · 4K";
  else if (IV.natW >= 2560 || IV.natH >= 1440) tag = " · 2K";
  $("#ivInfo").textContent =
    IV.natW + " × " + IV.natH + tag + " · " + mp.toFixed(1) + " MP · " +
    (it.ext ? it.ext.toUpperCase() : "图片") + " · " + humanSize(it.size);
}

function ivZoom(mul, cx, cy) {
  const stage = $("#ivStage");
  const next = Math.max(0.2, Math.min(24, IV.scale * mul));
  if (Math.abs(next - IV.scale) < 0.0001) return;
  if (cx != null && stage) {
    const r = stage.getBoundingClientRect();
    const ox = cx - r.left - r.width / 2 - IV.tx;
    const oy = cy - r.top - r.height / 2 - IV.ty;
    const k = next / IV.scale;
    IV.tx -= ox * (k - 1);
    IV.ty -= oy * (k - 1);
  }
  IV.scale = next;
  ivPaint();
}

function ivStep(delta) {
  if (IV.list.length < 2) return;
  IV.idx = (IV.idx + delta + IV.list.length) % IV.list.length;
  ivLoad();
}

function ivClose() {
  const box = $("#iv");
  if (!box || box.hidden) return;
  box.hidden = true;
  document.body.classList.remove("iv-on");
  const img = $("#ivImg");
  img.removeAttribute("src");
  IV.list = [];
}

function ivOpen(it, list) {
  const items = (list || [it]).filter((x) => x && x.path).map((x) => ivNorm(x, "image"));
  const idx = Math.max(0, items.findIndex((x) => x.path === it.path));
  ivShowList(items.length ? items : [ivNorm(it, "image")], idx);
}

function ivOpenFromFs(path) {
  const files = ((FS.data && FS.data.files) || []).filter((x) => x.kind === "image");
  const items = files.map((x) => ivNorm(x, "image"));
  const idx = Math.max(0, items.findIndex((x) => x.path === path));
  ivShowList(items.length ? items : [ivNorm({ path, name: path.split(/[\\/]/).pop(), ext: (path.split(".").pop() || "") }, "image")], idx);
}

function bindImage() {
  const img = $("#ivImg");
  if (!img) return;
  img.addEventListener("load", () => {
    IV.natW = img.naturalWidth || 1;
    IV.natH = img.naturalHeight || 1;
    IV.scale = 1;
    IV.tx = 0;
    IV.ty = 0;
    $("#ivLoading").hidden = true;
    ivPaint();
    ivInfoText();
  });
  img.addEventListener("error", () => {
    $("#ivLoading").hidden = true;
    $("#ivInfo").textContent = "浏览器内核不支持该格式（HEIC / TIFF 等）";
  });
  $("#ivClose").addEventListener("click", ivClose);
  $("#ivPrev").addEventListener("click", () => ivStep(-1));
  $("#ivNext").addEventListener("click", () => ivStep(1));
  $("#ivFit").addEventListener("click", () => {
    IV.scale = 1;
    IV.tx = 0;
    IV.ty = 0;
    ivPaint();
  });
  $("#ivOne").addEventListener("click", () => {
    IV.scale = IV.fit > 0 ? 1 / IV.fit : 1;
    IV.tx = 0;
    IV.ty = 0;
    ivPaint();
  });
  $("#ivZoomIn").addEventListener("click", () => ivZoom(1.25));
  $("#ivZoomOut").addEventListener("click", () => ivZoom(0.8));

  const stage = $("#ivStage");
  stage.addEventListener(
    "wheel",
    (e) => {
      if ($("#iv").hidden) return;
      e.preventDefault();
      ivZoom(e.deltaY < 0 ? 1.12 : 0.892, e.clientX, e.clientY);
    },
    { passive: false }
  );
  stage.addEventListener("dblclick", () => {
    if (IV.scale * IV.fit > 1.001) {
      IV.scale = 1;
      IV.tx = 0;
      IV.ty = 0;
    } else {
      IV.scale = IV.fit > 0 ? 1 / IV.fit : 1;
      IV.tx = 0;
      IV.ty = 0;
    }
    ivPaint();
  });
  stage.addEventListener("pointerdown", (e) => {
    if (IV.scale * IV.fit <= 1.001) return;
    IV.drag = { x: e.clientX, y: e.clientY, tx: IV.tx, ty: IV.ty };
    stage.setPointerCapture(e.pointerId);
    stage.classList.add("is-grabbing");
  });
  stage.addEventListener("pointermove", (e) => {
    if (!IV.drag) return;
    IV.tx = IV.drag.tx + (e.clientX - IV.drag.x);
    IV.ty = IV.drag.ty + (e.clientY - IV.drag.y);
    ivPaint();
  });
  const endDrag = (e) => {
    if (!IV.drag) return;
    IV.drag = null;
    stage.classList.remove("is-grabbing");
    try { stage.releasePointerCapture(e.pointerId); } catch (_) {}
  };
  stage.addEventListener("pointerup", endDrag);
  stage.addEventListener("pointercancel", endDrag);
  window.addEventListener("resize", () => {
    if ($("#iv").hidden) return;
    ivPaint();
  });
}

bindImage();

/* 文件浏览条：上一级 / 面包屑 / 刷新 */
function bindFs() {
  const up = $("#fsUp");
  if (up) up.addEventListener("click", () => {
    if (FS.data && FS.data.parent) return fsGo(FS.data.parent);
    fsGo("");
  });
  const crumbs = $("#fsCrumbs");
  if (crumbs) crumbs.addEventListener("click", (e) => {
    const b = e.target.closest(".fsc");
    if (b) fsGo(b.dataset.fspath || "");
  });
  const rf = $("#fsRefresh");
  if (rf) rf.addEventListener("click", () => fsGo(FS.path));
  const places = $("#fsPlaces");
  if (places) places.addEventListener("click", (e) => {
    const b = e.target.closest(".fsplace");
    if (b) fsGo(b.dataset.fspath || "");
  });
  const seg = $("#fsView");
  if (seg) seg.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-fsview]");
    if (!b) return;
    setFsView(b.dataset.fsview);
  });
}
bindFs();

/* 文件页与文档页共用这套查看方式：角标点一下，当场换排法并记住 */
function setFsView(next) {
  const v = next === "list" ? "list" : "grid";
  if (v === FS.view) return;
  FS.view = v;
  try {
    localStorage.setItem("nova.fsview2", v);
  } catch (err) { /* 记不住也不影响本次查看 */ }
  if (S.mode === "docs") return renderDocs();
  if (S.mode === "folders") return renderFolders();
  syncViewSegs();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("#docView button[data-fsview]");
  if (!b) return;
  e.stopPropagation();
  setFsView(b.dataset.fsview);
});

function openMedia(kind) {
  showSpace(false);
  S.mode = kind === "video" ? "videos" : kind === "audio" ? "audio" : "images";
  S.mediaKind = kind;
  S.cat = null;
  S.customCat = null;
  S.customSec = null;
  S.focused = 0;
  $("#q").value = "";
  S.query = "";
  $(".search").classList.remove("has-value");
  paintRailState();
  renderMedia();
  const box = S.media[kind] || {};
  if (!(box.items || []).length) loadMedia(kind);
}

function openFolders() {
  showSpace(false);
  S.mode = "folders";
  S.focused = 0;
  $("#q").value = "";
  S.query = "";
  $(".search").classList.remove("has-value");
  paintRailState();
  /* 点侧栏「文件」就当点开了「此电脑」：从别的页回来不一定停在
     上次那个几千条的目录里，进去自己再逐级点 */
  FS.path = "";
  FS.data = null;
  fsGo("");
}

async function openDoc(id) {
  const res = await api("/api/doc/open", { method: "POST", body: JSON.stringify({ id }) });
  if (!res.ok) {
    toast(res.error || "无法打开该文件", "warn", 4200);
    loadDocs(true);
  }
}

async function revealDoc(id) {
  const res = await api("/api/doc/reveal", { method: "POST", body: JSON.stringify({ id }) });
  if (!res.ok) toast("找不到该位置", "warn");
}

/* ------------------------------------------------------------------ 空间（磁盘占用 / 清理） */
const SAFETY_TEXT = { safe: "可清理", care: "谨慎", keep: "勿删" };

function human(n) {
  n = Number(n) || 0;
  const u = [["TB", 1099511627776], ["GB", 1073741824], ["MB", 1048576], ["KB", 1024]];
  for (const [name, base] of u) if (n >= base) return (n / base).toFixed(n / base >= 100 ? 0 : 1) + " " + name;
  return Math.round(n) + " B";
}

async function loadDrives() {
  try {
    const d = await api("/api/storage/drives");
    S.drives = d.drives || [];
    buildDrives();
  } catch (e) {
    S.drives = [];
  }
}

function driveLevel(pct) {
  if (pct >= 90) return "hot";
  if (pct >= 75) return "warm";
  return "ok";
}

function buildDrives() {
  const box = $("#driveChips");
  if (!box) return;
  box.innerHTML = "";
  if (!S.drives.length) {
    box.innerHTML = '<span class="sp-drive-empty">未读取到磁盘</span>';
    return;
  }
  S.drives.forEach((d) => {
    const pct = d.total ? Math.round((d.used / d.total) * 100) : 0;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sp-drive" + (S.mode === "space" && S.space.path === d.path ? " on" : "");
    b.dataset.drive = d.path;
    b.title = `${d.letter}: ${d.label}　已用 ${pct}%　剩余 ${human(d.free)}`;
    b.innerHTML =
      `<span class="sp-drive-top"><b>${esc(d.letter)}:</b><i>${esc(d.label)}</i></span>` +
      `<span class="sp-drive-bar ${driveLevel(pct)}"><u style="width:${Math.max(pct, 1.5)}%"></u></span>` +
      `<span class="sp-drive-bot"><em>${pct}%</em><small>${human(d.free)} 可用</small></span>`;
    box.appendChild(b);
  });
}

function crumbsOf(path) {
  const parts = (path || "").split("\\").filter(Boolean);
  const out = [{ name: "此电脑", path: "" }];
  let acc = "";
  parts.forEach((p) => {
    acc += p + "\\";
    out.push({ name: p.replace(/:$/, ": 盘"), path: acc });
  });
  return out;
}

async function openSpace(path, force = false) {
  S.mode = "space";
  if (!S.drives.length) await loadDrives();
  const grp = $('.rail-group[data-fold="space"]');
  if (grp) {
    grp.classList.remove("collapsed");
    setTimeout(() => grp.scrollIntoView({ block: "nearest", behavior: "smooth" }), 30);
  }
  S.space.cleanOpen = false;
  S.space.sel = null;
  S.space.path = path || "";
  S.space.deep = 18;
  S.space.items = [];
  S.space.total = 0;
  S.space.fast = false;
  S.space.others = 0;
  S.space.scanError = "";
  S.space.find = "";
  S.space.findItems = null;
  S.space.findTotal = 0;
  S.space.findBusy = false;
  S.space.delArm = "";
  S.space.knowCache = null;
  const sf = $("#spFind");
  if (sf) sf.value = "";
  $("#q").value = "";
  S.query = "";
  $(".search").classList.remove("has-value");
  paintRailState();
  showSpace(true);
  if (!path) {
    S.space.scan = null;
    renderSpace();
    return;
  }
  S.space.running = true;
  renderSpace();
  // 先确认这一盘的目录表在不在：在就直接秒开，不在就当场读一遍（几秒，带进度）
  const hot = await ensureVolume(path, force);
  if (!hot) S.space.scan = null;
  await fetchSpace(force);
}

/* 整盘目录表：第一次要读几秒，之后整盘每一层都是毫秒级 */
function driveOf(path) {
  const m = /^([A-Za-z]):/.exec(path || "");
  return m ? m[1].toUpperCase() : "";
}

async function ensureVolume(path, force = false) {
  const letter = driveOf(path);
  if (!letter) return false;
  let st;
  try {
    st = await api("/api/storage/volume?drive=" + letter);
  } catch (e) {
    return false;
  }
  if (!st || !st.ok) return false;
  if (st.state === "ready" && !force) {
    S.space.scan = null;
    return true;
  }
  if (st.state === "error") {
    S.space.scanError = st.error || "";
    S.space.scan = null;
    return false;
  }
  S.space.scan = { drive: letter, state: st.state, pct: st.pct || 0, secs: st.secs || 0, total: st.total || 0 };
  if (st.state !== "scanning") {
    await api("/api/storage/volume/scan", { method: "POST", body: JSON.stringify({ drive: letter, force }) });
  }
  return await watchVolume(letter);
}

function watchVolume(letter) {
  renderSpace();
  return new Promise((resolve) => {
    const tick = async () => {
      let st = null;
      try {
        st = await api("/api/storage/volume?drive=" + letter);
      } catch (e) {
        /* 网络抖一下就再等一轮 */
      }
      if (st && st.state === "ready") {
        S.space.scan = null;
        S.space.scanError = "";
        return resolve(true);
      }
      if (st && st.state === "error") {
        S.space.scan = null;
        S.space.scanError = st.error || "无法读取该磁盘的目录表";
        return resolve(false);
      }
      S.space.scan = {
        drive: letter, state: (st && st.state) || "scanning",
        pct: (st && st.pct) || 0, secs: (st && st.secs) || 0, total: (st && st.total) || 0,
      };
      if (S.mode === "space") renderSpace();
      setTimeout(tick, 320);
    };
    setTimeout(tick, 240);
  });
}

async function fetchSpace(force = false) {
  // 点一次「重新扫描」就多给一倍时间：急着看就先给 18 秒，认真看就给到两分钟
  if (force) S.space.deep = Math.min(150, Math.round((S.space.deep || 18) * 2.2));
  const res = await api("/api/storage/list", {
    method: "POST",
    body: JSON.stringify({ path: S.space.path, force: !S.space.fast && force, budget: force ? S.space.deep : 18 }),
  });
  applySpace(res);
}

function applySpace(res) {
  if (!res || !res.ok) {
    S.space.running = false;
    S.space.error = (res && res.error) || "无法读取该文件夹";
    renderSpace();
    return;
  }
  S.space.items = res.items || [];
  S.space.total = res.total || 0;
  S.space.partial = !!res.partial;
  S.space.running = !!res.running;
  S.space.fast = !!res.fast;
  S.space.others = res.others || 0;
  if (S.space.sel && !S.space.items.some((x) => x.path === S.space.sel.path)) S.space.sel = null;
  renderSpace();
  if (S.space.running) {
    clearTimeout(S.space.timer);
    S.space.timer = setTimeout(() => pollSpace(), 600);
  }
}

async function pollSpace() {
  if (S.mode !== "space" || !S.space.path || !S.space.running) return;
  const res = await api("/api/storage/state?path=" + encodeURIComponent(S.space.path));
  applySpace(res);
}

/* 树图（squarified）：先把大的摆成接近正方的块，再往里塞小的，
   这样每个方块都尽量方，标签才放得下、眼睛才看得懂 */
function packTreemap(items, W, H) {
  const out = [];
  const total = items.reduce((s, x) => s + Math.max(1, x.size), 0) || 1;
  const list = items
    .map((x) => ({
      ...x,
      // 还没统计完的项只给一小块：看得见，但不会假装它占了很多
      area: ((x.partial && !x.size ? total * 0.004 : Math.max(1, x.size)) / total) * W * H,
    }))
    .sort((a, b) => b.area - a.area);

  let x = 0;
  let y = 0;
  let w = W;
  let h = H;
  const worst = (row, side) => {
    const s = row.reduce((a, b) => a + b.area, 0) || 1;
    const r = s / side;
    let m = 0;
    for (const c of row) {
      const l = c.area / r;
      m = Math.max(m, Math.max(r / l, l / r));
    }
    return m;
  };

  let i = 0;
  let guard = 0;
  while (i < list.length && w > 0.5 && h > 0.5 && guard++ < 500) {
    const side = Math.min(w, h);
    const row = [list[i]];
    let j = i + 1;
    let best = worst(row, side);
    while (j < list.length) {
      const next = worst(row.concat([list[j]]), side);
      if (next > best) break;
      row.push(list[j]);
      best = next;
      j++;
    }
    const sum = row.reduce((a, b) => a + b.area, 0) || 1;
    if (w <= h) {
      const rh = Math.min(h, sum / w);
      let cx = x;
      for (const c of row) {
        const cw = Math.min(w - (cx - x), (c.area / sum) * w);
        out.push({ ...c, x: cx, y, w: Math.max(0, cw), h: rh });
        cx += cw;
      }
      y += rh;
      h -= rh;
    } else {
      const rw = Math.min(w, sum / h);
      let cy = y;
      for (const c of row) {
        const chh = Math.min(h - (cy - y), (c.area / sum) * h);
        out.push({ ...c, x, y: cy, w: rw, h: Math.max(0, chh) });
        cy += chh;
      }
      x += rw;
      w -= rw;
    }
    i = j;
  }
  return out;
}

// 主区是可以滚的，直接 100% 会把底部按钮顶出屏幕；按「主区底边 - 现在的位置」算，永远一屏放下
function fitSpaceHeight() {
  const box = $("#space");
  const main = $(".main");
  if (!box || !main || S.mode !== "space") return;
  const want = main.getBoundingClientRect().bottom - 10 - box.getBoundingClientRect().top;
  if (want > 320 && Math.abs((parseFloat(box.style.height) || 0) - want) > 2) {
    box.style.height = Math.round(want) + "px";
  }
}

/* 方块里的字不能跑出方块：中文按 12px、英文按 6.6px 估宽，超了就截断加省略号 */
function clipText(str, w) {
  const s = String(str || "");
  let used = 0;
  let out = "";
  for (const ch of s) {
    used += ch.charCodeAt(0) > 127 ? 12 : 6.6;
    if (used > w) return out.length > 1 ? out.slice(0, -1) + "…" : out + "…";
    out += ch;
  }
  return out;
}

function renderSpace() {
  const box = $("#space");
  if (!box || S.mode !== "space") return;
  noteScrollKey(["space", S.space.path || "", S.space.cleanOpen ? "clean" : ""].join("|"));
  fitSpaceHeight();
  const path = S.space.path;
  $("#spCrumbs").innerHTML = crumbsOf(path)
    .map((c, i) =>
      `<button type="button" class="crumb${i === crumbsOf(path).length - 1 ? " last" : ""}" data-crumb="${esc(c.path)}">${esc(c.name)}</button>`
    )
    .join('<span class="crumb-sep">›</span>');

  const drive = S.drives.find((d) => d.path === path);
  $("#title").textContent = path ? (drive ? `${drive.letter}: ${drive.label}` : path.split("\\").filter(Boolean).pop()) : "空间";
  $("#count").textContent = path
    ? S.space.scan
      ? "统计中…"
      : S.space.running
      ? `${human(S.space.total)} · 统计中…`
      : human(S.space.total)
    : "";
  $("#spOpen").disabled = !path;
  const spReBtn = $("#spRescan");
  if (spReBtn) spReBtn.disabled = !path;
  const viewBtn = $("#spView");
  if (viewBtn) {
    viewBtn.textContent = S.space.view === "map" ? "列表" : "地图";
    viewBtn.disabled = !path || !!S.space.scan;
  }
  paintRailState();
  $$("#driveChips .sp-drive").forEach((n) => n.classList.toggle("on", n.dataset.drive === path));

  const tree = $("#spTree");
  const side = $("#spSide");
  const clean = $("#spClean");
  const list = $("#spList");
  const scan = $("#spScan");
  clean.hidden = !S.space.cleanOpen;
  const body = $(".space-body");
  if (body) body.hidden = !!S.space.cleanOpen; // 清理面板要独占整页，别留半个空地图

  if (S.space.cleanOpen) {
    tree.innerHTML = "";
    if (list) list.hidden = true;
    if (scan) scan.hidden = true;
    side.hidden = true;
    renderClean();
    return;
  }
  side.hidden = false;

  if (!path) {
    if (scan) scan.hidden = true;
    if (list) list.hidden = true;
    tree.hidden = false;
    tree.innerHTML = `<div class="map-hint">请在左侧选择一个磁盘，查看各目录的占用情况，再逐层进入。</div>`;
    side.innerHTML = `<div class="side-empty"><b>使用说明</b>
      <p>选择磁盘 → 查看占用最大的目录 → 点击进入该文件夹。</p>
      <p>每行说明包含三项内容：<b>项目用途、包含内容、删除影响</b>。</p>
      <p>如需直接释放空间，请点击左侧「清理建议」。</p></div>`;
    $("#spNote").textContent = "";
    return paintMeta();
  }

  // 正在读整盘目录表：只显示一条进度，不要半截数字晃来晃去
  if (S.space.scan) {
    tree.hidden = true;
    if (list) list.hidden = true;
    if (scan) {
      const d = S.space.scan;
      const pct = Math.max(2, Math.min(99, d.pct || 0));
      scan.hidden = false;
      scan.innerHTML = `
        <div class="scan-title">正在读取 ${esc(d.drive)}: 的目录表…</div>
        <div class="scan-bar"><i style="width:${pct}%"></i></div>
        <div class="scan-sub">${pct}% · 已用 ${Math.max(1, Math.round(d.secs || 0))} 秒 · 仅读取名称与大小，不修改、不上传任何文件</div>
        <div class="scan-tip">读取完成后，该盘各层级均可即时打开；下次启动直接读取缓存。</div>`;
    }
    $("#spNote").textContent = "";
    side.innerHTML = `<div class="side-empty"><b>为何需要先读取一次</b>
      <p>Windows 将每个文件的名称、位置与大小记录在 MFT 主文件表中。Nova 直接读取该表即可一次完成整盘统计，无需逐目录遍历。</p>
      <p>WizTree 等工具的高速度同样来自这一机制。</p></div>`;
    return paintMeta();
  }
  if (scan) scan.hidden = true;

  // 整盘检索：结果直接铺成列表，点一行就跳过去
  if (S.space.findItems) {
    tree.hidden = true;
    if (list) list.hidden = false;
    paintList(S.space.findItems, true);
    const n = S.space.findTotal || 0;
    $("#spNote").textContent = S.space.findBusy
      ? "正在检索…"
      : n
      ? `共找到 ${n} 个名称包含「${S.space.find}」的项目${n > S.space.findItems.length ? `，此处显示最大的 ${S.space.findItems.length} 个` : ""} · 点击可跳转至所在位置`
      : `该盘中没有名称包含「${S.space.find}」的项目`;
    side.hidden = false;
    paintSide(S.space.sel || S.space.findItems[0] || null);
    return paintMeta();
  }

  const items = S.space.items || [];
  const showList = S.space.view !== "map";
  tree.hidden = showList;
  if (list) list.hidden = !showList;

  if (!items.length) {
    if (list) list.innerHTML = "";
    tree.hidden = false;
    tree.innerHTML = `<div class="map-hint">${
      S.space.running ? "正在统计该文件夹…" : S.space.scanError || "该文件夹为空，或当前账号无访问权限。"
    }</div>`;
    if (S.space.scanError) {
      $("#spNote").textContent = "无法读取该盘的目录表（非 NTFS 格式，或缺少管理员权限）。已改用逐目录统计，速度会较慢。";
    }
  } else if (showList) {
    paintList(items);
  } else {
    paintMap(items);
  }

  if (items.length) {
    const top = items.slice(0, 3).reduce((s, x) => s + (x.size || 0), 0);
    const pct = S.space.total ? Math.round((top / S.space.total) * 100) : 0;
    $("#spNote").textContent = S.space.running
      ? `正在统计… 当前已列出 ${items.length} 项`
      : S.space.partial
      ? "部分目录过大未能统计完整，可点击右下角扫描按钮再次统计。"
      : `共 ${items.length} 项${S.space.others ? `（另有 ${S.space.others} 项较小未显示）` : ""} · 占用最大的 3 项合计 ${pct}%${
          S.space.fast ? " · 极速模式" : ""
        }`;
  } else {
    $("#spNote").textContent = "";
  }
  paintSide(S.space.sel || (items[0] && items[0].dir ? items[0] : items[0]));
  paintMeta();
}

/* 列表：一行一个，名字 + 人话说明 + 大小 + 占比条，比方块更好读 */
function paintList(items, findMode) {
  const list = $("#spList");
  if (!list) return;
  const total = S.space.total || items.reduce((s, x) => s + (x.size || 0), 0) || 1;
  const rows = items
    .map((it, i) => {
      const pct = Math.max(0, Math.min(100, ((it.size || 0) / total) * 100));
      const tag = SAFETY_TEXT[it.safety || "care"] || "谨慎";
      const name = it.title && it.title !== it.name ? `${it.title}<i>${esc(it.name)}</i>` : esc(it.title || it.name);
      const where = findMode ? it.path.replace(/\\[^\\]+$/, "") : "";
      const sub = [it.dir ? `${it.files ? it.files + " 个文件" : "文件夹"}` : "单个文件", it.owner ? "属于 " + it.owner : ""]
        .filter(Boolean)
        .join(" · ");
      return `<button type="button" class="sp-row${findMode ? " find" : ""}" data-row="${i}" title="${esc(it.path || "")}">
        <span class="c-name"><b>${name}</b><em>${esc(findMode ? where : String(it.note || "").slice(0, 46))}</em></span>
        <span class="c-size">${it.partial && !it.size ? "没算完" : human(it.size)}</span>
        <span class="c-bar"><i style="width:${pct.toFixed(1)}%"></i></span>
        <span class="c-pct">${findMode ? "" : pct >= 0.1 ? pct.toFixed(pct >= 10 ? 0 : 1) + "%" : "—"}</span>
        <span class="c-kind">${esc(sub)}</span>
        <span class="c-tag ${it.safety || "care"}">${tag}</span>
      </button>`;
    })
    .join("");
  list.innerHTML =
    (findMode
      ? `<div class="sp-head find"><span>名称</span><span>大小</span><span>所在位置</span><span>建议</span></div>`
      : `<div class="sp-head"><span>名称</span><span>大小</span><span></span><span>占比</span><span>内容说明</span><span>建议</span></div>`) +
    rows;
  list.scrollTop = 0;
  list.querySelectorAll(".sp-row").forEach((row) => {
    const it = items[Number(row.dataset.row)];
    row.addEventListener("mouseenter", () => paintSide(it));
    row.addEventListener("focus", () => paintSide(it));
    row.addEventListener("click", () => {
      if (it.dir) openSpace(it.path);
      else paintSide(it);
    });
  });
}

/* 方块地图：想一眼看出面积对比的时候用 */
function paintMap(items) {
  const tree = $("#spTree");
  const rect = tree.getBoundingClientRect();
  const W = Math.max(320, Math.round(rect.width) || 640);
  const H = Math.max(220, Math.round(rect.height) || 360);
  // 只摆最大的十几块：更小的攒成一块「其他」，不然满屏碎渣谁也看不清
  const sorted = items.slice().sort((a, b) => (b.size || 0) - (a.size || 0));
  const all0 = sorted.reduce((s, x) => s + (x.size || 0), 0) || 1;
  const HEAD = 12;
  let placed = sorted;
  // 太碎的一堆（每项都不到 1.5%）攒成一块「其他」，不然整屏都是细缝
  const smallIdx = sorted.findIndex((x, i) => i >= 2 && (x.size || 0) < all0 * 0.015);
  if (sorted.length > HEAD + 2 || (smallIdx >= 2 && sorted.length - smallIdx >= 3)) {
    const cut = smallIdx >= 2 && sorted.length - smallIdx >= 3 ? smallIdx : HEAD;
    const head = sorted.slice(0, cut);
    const tail = sorted.slice(cut);
    placed = head.concat([
      {
        name: `其他 ${tail.length} 项`, title: `其他 ${tail.length} 项`,
        path: "", dir: false,
        size: Math.max(tail.reduce((s, x) => s + (x.size || 0), 0), all0 * 0.035),
        safety: "care", agg: tail, partial: false,
        note: "其余为占用较小的项目，合计占比有限，可在列表视图中逐项查看。",
      },
    ]);
  }
  // 普通模式下按「建议」上色：可清的安全项走主色，需谨慎的走暖色，勿删保持中性
  const std = document.body.classList.contains("mode-standard");
  const cs = getComputedStyle(document.documentElement);
  const rgbOf = (v, fb) => {
    const s = (v || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(s))
      return [parseInt(s.slice(1, 3), 16), parseInt(s.slice(3, 5), 16), parseInt(s.slice(5, 7), 16)];
    const m = s.match(/(\d+)[,\s]+(\d+)[,\s]+(\d+)/);
    return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : fb;
  };
  const accMain = rgbOf(cs.getPropertyValue("--accent"), [79, 109, 245]);
  const accWarm = rgbOf(cs.getPropertyValue("--accent-4"), [232, 160, 19]);
  const mix = (rgb, a) => `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a.toFixed(3)})`;
  const cells = packTreemap(placed, W, H);
  const svg = cells
    .map((c, i) => {
      const big = c.w > 96 && c.h > 44;
      const mid = c.w > 64 && c.h > 26;
      const label =
        big || mid
          ? `<text x="${c.x + 10}" y="${c.y + 20}" class="tm-name">${esc(clipText(c.title || c.name, c.w - 16))}</text>`
          : "";
      const size = big
        ? `<text x="${c.x + 10}" y="${c.y + 38}" class="tm-size">${c.partial && !c.size ? "没算完" : human(c.size)}</text>`
        : "";
      const pctTxt =
        big && !c.agg && S.space.total
          ? `<text x="${c.x + 10}" y="${c.y + 55}" class="tm-pct">占 ${((c.size / S.space.total) * 100).toFixed(0)}%</text>`
          : "";
      const n = Math.max(1, cells.length - 1);
      const rank = 1 - Math.min(1, i / n);
      const safety = c.safety || "care";
      let fill;
      if (c.agg) fill = "rgba(19,21,25,0.03)";
      else if (!std) fill = `rgba(19,21,25,${(0.06 + rank * 0.1).toFixed(3)})`;
      else if (safety === "keep") fill = "rgba(19,21,25,0.05)";
      else if (safety === "care") fill = mix(accWarm, 0.1 + rank * 0.16);
      else fill = mix(accMain, 0.11 + rank * 0.2);
      const cls = "tm-cell" + (c.agg ? " tm-agg" : "");
      return `<g class="${cls}" data-i="${i}" tabindex="0">
        <rect x="${c.x + 0.5}" y="${c.y + 0.5}" width="${Math.max(0, c.w - 1)}" height="${Math.max(0, c.h - 1)}" style="fill:${fill}"/>
        ${label}${size}${pctTxt}
      </g>`;
    })
    .join("");
  tree.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="100%" preserveAspectRatio="none">${svg}</svg>`;
  tree._cells = cells;
  tree.querySelectorAll(".tm-cell").forEach((g) => {
    const c = cells[Number(g.dataset.i)];
    g.addEventListener("mouseenter", () => paintSide(c));
    g.addEventListener("click", () => {
      if (c.agg) return paintSide(c);
      if (c.dir) return openSpace(c.path);
      paintSide(c);
    });
  });
}

/* 这些地方后端一律不放行，界面上干脆不显示删除按钮，免得点了才被拒 */
const NO_DEL_TREES = new Set(["windows", "$recycle.bin", "system volume information", "recovery", "boot", "efi", "windows.old", "perflogs"]);
const NO_DEL_TOP = new Set(["windows", "program files", "program files (x86)", "programdata", "users", "$recycle.bin", "system volume information", "recovery", "boot"]);
function noDel(path) {
  const parts = String(path || "").split("\\").filter(Boolean);
  if (parts.length < 2) return true;
  const top = parts[1].toLowerCase();
  if (NO_DEL_TREES.has(top)) return true;
  if (parts.length === 2 && NO_DEL_TOP.has(top)) return true;
  const base = parts[parts.length - 1].toLowerCase();
  return ["pagefile.sys", "hiberfil.sys", "swapfile.sys", "desktop.ini", "ntuser.dat", "ntuser.ini"].includes(base);
}

function paintSide(item) {  const side = $("#spSide");
  if (!side) return;
  if (!item) {
    side.innerHTML = `<div class="side-empty">把鼠标放到左边的方块上，这里会说明它是什么。</div>`;
    return;
  }
  S.space.sel = item;
  const safety = item.safety || "care";
  if (item.agg) {
    side.innerHTML = `
      <div class="side-head">
        <div class="side-title">${esc(item.name)}</div>
        <div class="side-name">这些项加起来</div>
      </div>
      <div class="side-size">${human(item.size)}</div>
      <div class="side-list">${item.agg
        .map(
          (x) => `<button type="button" class="side-li" ${x.dir ? "data-space-in" : "data-space-open"}="${esc(x.path)}">
            <span class="li-name">${esc(x.title || x.name)}</span>
            <span class="li-size">${x.partial && !x.size ? "没算完" : human(x.size)}</span>
          </button>`
        )
        .join("")}</div>
      <p class="side-note">${esc(item.note || "")}</p>`;
    return;
  }
  const unknown = !!item.unknown;
  const canDel = !!item.path && safety !== "keep" && !noDel(item.path);
  side.innerHTML = `
    <div class="side-head">
      <div class="side-title">${esc(item.title || item.name)}</div>
      <div class="side-name">${esc(item.name)}${item.dir ? " · 文件夹" : " · 文件"}</div>
    </div>
    <div class="side-size">${human(item.size)}<small>${item.partial ? "（统计未完成）" : ""}</small></div>
    <div class="side-sub">${item.dir ? `${item.files ? item.files + " 个文件" : "内容未统计"}` : (item.ext || "文件")}${
    item.owner ? " · 归属 " + esc(item.owner) : ""
  }</div>
    ${
      item.sample && item.sample.length
        ? `<div class="side-sublist">主要包含：${item.sample.map((s) => esc(s)).join("、")}${
            item.sample.length >= 3 ? " 等" : ""
          }</div>`
        : ""
    }
    <p class="side-note">${esc(item.note || "暂无说明，删除前请先确认目录内容。")}</p>
    <div class="side-flag ${safety}"><i></i>${SAFETY_TEXT[safety] || "谨慎"}</div>
    <div class="side-actions">
      ${item.dir ? `<button class="mini" data-space-in="${esc(item.path)}">进入</button>` : ""}
      <button class="mini" data-space-open="${esc(item.path)}">打开位置</button>
      ${
        canDel
          ? `<button class="mini danger" data-del="${esc(item.path)}" data-name="${esc(item.name)}" data-size="${item.size || 0}">${
              S.space.delArm === item.path ? "再次点击，删除至回收站" : "删除"
            }</button>`
          : ""
      }
      ${
        unknown
          ? `<button class="mini ghost" data-know="${esc(item.name)}">查看详情</button>`
          : ""
      }
    </div>
    <div class="side-path">${esc(item.path)}</div>
    <div class="side-extra" id="sideExtra"></div>`;
  if (S.space.knowCache && S.space.knowCache.key === item.name) renderKnow(S.space.knowCache.data);
}

/* 认不出来的文件夹：翻内置说明表（纯本地，不联网） */
function renderKnow(data) {
  const box = $("#sideExtra");
  if (!box) return;
  if (!data || !data.ok) {
    box.innerHTML = `<div class="know-empty">${esc(
      (data && data.error) || "内置资料里没有这一条。判断不了就先别删。"
    )}</div>`;
    return;
  }
  const owner = data.owner ? `<span class="know-src">归属 ${esc(data.owner)}</span>` : "";
  box.innerHTML = `
    <div class="know-item">
      <b>${esc(data.kind || "本地说明")}</b>
      <p>${esc(data.note || "")}</p>
      ${owner}
    </div>`;
}

async function askKnow(name) {
  S.space.knowCache = { key: name, data: null };
  const box = $("#sideExtra");
  if (box) box.innerHTML = `<div class="know-tip">正在翻本地资料：${esc(name)}</div>`;
  const res = await api("/api/storage/know", { method: "POST", body: JSON.stringify({ name }) });
  S.space.knowCache = { key: name, data: res };
  renderKnow(res);
}

async function deleteItem(btn) {
  const path = btn.dataset.del;
  const name = btn.dataset.name || path.split("\\").pop();
  if (S.space.delArm !== path) {
    S.space.delArm = path;
    paintSide(S.space.sel);
    toast(`确认删除「${name}」？再次点击将移入回收站，可在回收站还原。`, "warn", 3600);
    clearTimeout(S.space.delTimer);
    S.space.delTimer = setTimeout(() => {
      S.space.delArm = "";
      if (S.space.sel) paintSide(S.space.sel);
    }, 5200);
    return;
  }
  S.space.delArm = "";
  btn.disabled = true;
  btn.textContent = "正在删除…";
  const res = await api("/api/storage/delete", { method: "POST", body: JSON.stringify({ paths: [path] }) });
  const okOne = res && res.ok && (res.done || []).length;
  const bad = res && res.ok && (res.failed || [])[0];
  if (okOne) {
    toast(`已移入回收站：${name}（${human(res.freed || 0)}），正在更新数据…`, "ok", 3600);
    S.space.sel = null;
    S.space.items = (S.space.items || []).filter((x) => x.path !== path);
    renderSpace();
    // 后台重读这张盘的目录表，几秒后数字就是新的
    const letter = driveOf(path);
    if (letter) {
      S.space.scan = { drive: letter, state: "scanning", pct: 0, secs: 0 };
      await watchVolume(letter);
      await fetchSpace(false);
      toast("数据已更新", "ok", 1800);
    }
  } else {
    toast((bad && bad.error) || "删除未完成", "warn", 3600);
    btn.disabled = false;
    btn.textContent = "删除";
  }
}

async function openClean() {
  S.mode = "space";
  S.space.cleanOpen = true;
  S.space.sel = null;
  showSpace(true);
  paintRailState();
  renderSpace();
  $("#spTree").innerHTML = `<div class="map-hint">正在统计可清理的空间…</div>`;
  const res = await api("/api/storage/suggest", { method: "POST", body: "{}" });
  // 能直接清的默认勾上，会影响的（微信缓存）先不勾，让用户自己决定
  S.space.cleanItems = (res.items || []).map((x) => ({ ...x, on: x.safety === "safe" && x.size > 0 }));
  renderClean();
}

function renderClean() {
  const box = $("#spClean");
  if (!box || !S.space.cleanOpen) return;
  const items = S.space.cleanItems || [];
  const total = items.reduce((s, x) => s + (x.size || 0), 0);
  const selTotal = items.filter((x) => x.on).reduce((s, x) => s + (x.size || 0), 0);
  $("#title").textContent = "清理建议";
  $("#count").textContent = total ? `可腾出 ${human(total)}` : "正在统计…";
  if (!items.length) {
    box.innerHTML = `<div class="clean-empty">正在逐项统计，请稍候…</div>`;
    return;
  }
  box.innerHTML =
    `<div class="clean-head"><div>勾选需要清理的项目，每项均标注删除后的影响</div>
      <div class="clean-sum">已选 <b>${human(selTotal)}</b></div></div>
     <div class="clean-list">` +
    items
      .map(
        (it, i) => `
      <label class="clean-row${it.on ? " on" : ""}" data-clean-i="${i}">
        <input type="checkbox" ${it.on ? "checked" : ""} data-clean-toggle="${i}">
        <div class="clean-main">
          <div class="clean-title">${esc(it.name)}<span class="size">${human(it.size)}</span>${
          it.admin ? '<span class="tag">需要管理员权限的目录</span>' : ""
        }</div>
          <div class="clean-why">${esc(it.why)}</div>
        </div>
      </label>`
      )
      .join("") +
    `</div><div class="clean-foot">
       <button class="mini" id="cleanAll" type="button">全选可清理项</button>
       <button class="primary" id="cleanGo" type="button">清理选中项 ${human(selTotal)}</button>
     </div>`;
}

function showSpace(on) {
  const box = $("#space");
  if (!box) return;
  box.hidden = !on;
  const body = $(".space-body");
  if (!on && body) body.hidden = false;
  document.body.classList.toggle("mode-space", !!on);
  $("#grid").hidden = !!on;
  $("#skeleton").hidden = true;
  if (on) $("#empty").hidden = true;
  const sort = $("#sortChip");
  if (sort) {
    sort.style.visibility = on ? "hidden" : "";
    sort.style.display = on ? "none" : "";
  }
}



/* ------------------------------------------------------------------ render */
const gridEl = $("#grid");

function tileHTML(app, idx) {
  const q = S.query.trim().toLowerCase();
  const pinned = S.state.pins.includes(app.id);
  const delay = idx < 26 ? ` style="animation-delay:${idx * 14}ms"` : ' style="animation-delay:0ms"';
  const iconUrl = `${app.icon}&v=${S.meta.revision || 0}`;
  const used = Number(app.count || 0);
  return `<div class="tile${app.exists ? "" : " missing"}" role="button" tabindex="0" draggable="true" data-id="${app.id}" data-idx="${idx}"${delay}>
    <img class="tile-icon" src="${iconUrl}" alt="" loading="lazy" decoding="async">
    <span class="tile-name">${highlight(app.name, q)}</span>
    <span class="tile-meta">${esc(app.installDir || app.exe || "")}</span>
    ${app.badge ? `<i class="tile-badge">${esc(app.badge)}</i>` : ""}
    <span class="tile-ver">${esc(app.version || "")}</span>
    ${used >= 2 ? `<span class="tile-use">${used} 次</span>` : ""}
    ${pinned ? '<span class="tile-pin"><svg class="ic"><use href="#i-pin"/></svg></span>' : ""}
    <span class="tile-tools">
      ${app.exe ? '<button type="button" data-act="admin" title="以管理员身份启动"><svg class="ic"><use href="#i-shield"/></svg></button>' : ""}
      <button type="button" data-act="reveal" title="打开位置"><svg class="ic"><use href="#i-folder"/></svg></button>
      <button type="button" data-act="pin" title="${pinned ? "取消固定" : "固定"}"><svg class="ic"><use href="#i-pin"/></svg></button>
      <button type="button" data-act="more" title="更多"><svg class="ic"><use href="#i-more"/></svg></button>
    </span>
  </div>`;
}

/* 换页、换分类、换视图、改搜索词时回到顶端；后台刷新同一条内容时不动滚动位置，
   否则从别的页点回来会停在上一次的半腰处，像是"页面串了"。 */
function noteScrollKey(key) {
  if (S._scrollKey === key) return;
  S._scrollKey = key;
  const box = document.querySelector(".main");
  if (box) box.scrollTop = 0;
}

/* 网格的排法只在这一处定：文件 / 文档看 FS.view，软件页看 S.view，图片视频音频一律大图标。
   以前 dataset.view 与 fs-list / doc-cards 由各页自己挂、自己摘，换页时总有摘不干净的一份，
   结果就是"文件页切成大图标却还是一列、图片页突然竖着排、软件页被文档的卡片样式带跑"。
   现在每次换页都按当前页重算一遍，谁也不用记着替别人收拾。 */
function applyGridChrome() {
  const mode = S.mode;
  const inFs = mode === "folders" || mode === "docs";
  const view = inFs
    ? FS.view === "grid" ? "grid" : "list"
    : mode === "apps" && (S.view || "grid") === "list"
    ? "list"
    : "grid";
  gridEl.dataset.view = view;
  gridEl.classList.toggle("fs-list", inFs && view === "list");
  gridEl.classList.toggle("doc-cards", mode === "docs" && view === "grid");
}

/* 哪个视图显示只在这一处决定：以前打开设置后，侧栏点击会把网格重新放出来，设置页就叠在软件列表下面 */
function syncViewVisibility() {
  const settingsOn = S.mode === "settings";
  const spaceOn = S.mode === "space";
  const mediaOn = S.mode === "images" || S.mode === "videos" || S.mode === "folders" || S.mode === "audio";
  document.body.classList.toggle("media-mode", mediaOn);
  const page = $("#settingsPage");
  if (page) page.hidden = !settingsOn;
  const box = $("#space");
  if (box) box.hidden = !spaceOn;
  const fsbar = $("#fsBar");
  if (fsbar) fsbar.hidden = S.mode !== "folders";
  $("#grid").hidden = settingsOn || spaceOn;
  if (settingsOn || spaceOn) {
    const fr = $("#foldRow");
    if (fr) {
      fr.hidden = true;
      fr.innerHTML = "";
    }
    const mr = $("#mcatRow");
    if (mr) {
      mr.hidden = true;
      mr.innerHTML = "";
    }
  }
  const sort = $("#sortChip");
  if (sort) {
    sort.style.display = settingsOn || mediaOn ? "none" : "";
    sort.style.visibility = spaceOn ? "hidden" : "";
  }
  /* 「＋添加」是给软件库用的，文件/图片/视频/音频/设置里不出现 */
  const add = $("#addEntry");
  if (add) add.style.display = settingsOn || spaceOn || mediaOn ? "none" : "";
  if (S.mode !== "folders") {
    const places = $("#fsPlaces");
    if (places) {
      places.hidden = true;
      places.innerHTML = "";
    }
  }
  /* 文档页也走同一种"一行一个"的排法；其余页面把这两种列表样式摘掉 */
  applyGridChrome();
  /* 离开图片/视频/音频页就把分批补图停掉，免得旧缩略图补到别的列表底下 */
  if (S.mode !== "images" && S.mode !== "videos" && S.mode !== "audio") stopGridFeed();
  syncAdvBar();
}

/* ------------------------------------------------------------------ 密度 */
/* comfy 宽松 / normal 标准 / dense 紧凑；高级顶栏三档、设置页仍是布尔开关 */
function densityName() {
  const d = (S.state && S.state.settings && S.state.settings.density) || "comfy";
  return d === "dense" || d === "normal" ? d : "comfy";
}
function applyDensity() {
  const d = densityName();
  document.body.classList.toggle("dense", d === "dense");
  document.body.classList.toggle("cozy", d === "normal");
}

/* -------------------------------------------------------------- 分类分组 */
/* 只在「高级 + 网格 + 自动分类开启 + 无搜索/无筛选」时生效，其余一律平铺 */
function groupByCat() {
  if (uiMode() !== "advanced") return false;
  if ((S.view || "grid") === "list") return false;
  if (!(S.state && S.state.settings && S.state.settings.group_by_cat)) return false;
  if (!autoCatOn()) return false;
  if (S.query.trim() || S.cat || S.customCat || S.customSec) return false;
  return true;
}
const CAT_ORDER = ["我的", "游戏", "设计", "开发", "办公", "影音", "网络", "系统", "其他"];
function groupedHTML(list) {
  const buckets = new Map();
  list.forEach((app) => {
    const k = app.category || "其他";
    if (!buckets.has(k)) buckets.set(k, []);
    buckets.get(k).push(app);
  });
  const rank = (k) => (CAT_ORDER.indexOf(k) < 0 ? 99 : CAT_ORDER.indexOf(k));
  const keys = [...buckets.keys()].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b, "zh"));
  let idx = 0;
  return keys
    .map((k) => {
      const rows = buckets.get(k);
      const body = rows
        .map((app, i) => {
          const html = tileHTML(app, idx);
          idx += 1;
          return html;
        })
        .join("");
      return `<section class="ggroup" data-cat="${esc(k)}">
        <div class="ghead"><span class="gname">${esc(k)}</span><em>${rows.length}</em><i aria-hidden="true"></i></div>
        <div class="ggrid">${body}</div>
      </section>`;
    })
    .join("");
}

function render() {
  if (S.mode !== "settings") closeSettings();
  if (window.novaPaintTags) window.novaPaintTags();
  syncViewVisibility();
  noteScrollKey(["apps", S.filter || "", S.cat || "", S.customCat || "", S.customSec || "", S.sort, S.view || "grid", S.query.trim()].join("|"));
  if (S.mode === "docs") return renderDocs();
  if (S.mode === "space") return renderSpace();
  if (S.mode === "images" || S.mode === "videos" || S.mode === "audio") return renderMedia();
  if (S.mode === "folders") return renderFolders();
  paintFolds("");
  const list = visibleApps();
  S.rendered = list;
  $("#count").textContent = list.length;
  $("#title").textContent = S.query.trim() ? "搜索结果" : (S._title || "全部应用");
  if (S.focused >= list.length) S.focused = list.length - 1;

  const empty = $("#empty");
  if (!list.length) {
    gridEl.innerHTML = "";
    empty.hidden = false;
    const q = S.query.trim();
    $("#emptyTitle").textContent = q ? `未找到「${q}」` : "此分类暂无内容";
    $("#emptyText").textContent = q
      ? "请更换关键词，或检查设置中是否隐藏了低优先级条目。"
      : "可切换左侧其他分类，或重新执行扫描。";
    return;
  }
  empty.hidden = true;
  gridEl.innerHTML = groupByCat() ? groupedHTML(list) : list.map(tileHTML).join("");
  syncFocus();
  updateCounts();
}

function updateCounts() {
  const showLow = !!S.state.settings.show_low_value;
  const base = S.apps.filter((a) => !S.state.hidden.includes(a.id) && (showLow || !a.lowValue));
  const main = base.filter((a) => a.section !== "uninstall");
  const uninst = base.filter((a) => a.section === "uninstall");
  $("#c-all").textContent = main.length;
  const hdr = $("#c-apps-all");
  if (hdr) hdr.textContent = main.length;
  $("#c-recent").textContent = main.filter((a) => a.last).length;
  $("#c-pin").textContent = S.state.pins.length;
  const freq = main.reduce((m, a) => Math.max(m, a.count), 0);
  $("#c-freq").textContent = main.filter((a) => a.count >= Math.max(2, Math.ceil(freq * 0.15))).length;
  $("#c-unins").textContent = uninst.length;
  syncAdvBar();
}

function buildCats() {
  const group = $("#catGroup");
  if (!group) return;
  const label = $("#catLabel");
  const addBtn = $("#addCatBtn");
  group.innerHTML = "";
  const on = autoCatOn();
  if (label) {
    label.hidden = false;
    const nameEl = $("#catName");
    const noteEl = $("#catNote");
    const sw = $("#railAutoCat");
    if (nameEl) nameEl.textContent = on ? "自动分类" : "我的分类";
    if (noteEl) noteEl.textContent = on ? "按名称与发布者判定，可能不准确" : "自建分类；在应用上右键可归入";
    if (sw) {
      sw.classList.toggle("on", on);
      sw.setAttribute("aria-checked", on ? "true" : "false");
    }
  }
  if (addBtn) addBtn.hidden = on;
  group.hidden = false;

  if (!on) {
    const mine = customData().cats || [];
    if (!mine.length) {
      const empty = document.createElement("div");
      empty.className = "cat-empty";
      empty.textContent = "尚无自建分类";
      group.appendChild(empty);
      syncCatRail();
      return;
    }
    mine.forEach((c) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "nav cat" + (S.customCat === c.id ? " on" : "");
      b.dataset.ccat = c.id;
      b.innerHTML = `<span>${esc(c.name)}</span><em>${customCatCount(c.id)}</em>`;
      group.appendChild(b);
    });
    syncCatRail();
    return;
  }

  const cats = S.meta.categories || {};
  const order = ["我的", "游戏", "设计", "开发", "办公", "影音", "网络", "系统", "其他"];
  const keys = Object.keys(cats).sort(
    (a, b) => (order.indexOf(a) < 0 ? 99 : order.indexOf(a)) - (order.indexOf(b) < 0 ? 99 : order.indexOf(b))
  );
  keys.forEach((k) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "nav cat" + (S.cat === k ? " on" : "");
    b.dataset.cat = k;
    b.innerHTML = `<span>${esc(k)}</span><em>${cats[k]}</em>`;
    group.appendChild(b);
  });
  syncCatRail();
}

/* ---------------- 分类轨道：整条就是滑轨 ----------------
   在条上任意位置按住横向拖，金框吸附到最近的分类并点亮，松手切过去；
   不拖只点，仍走原来的点击逻辑。拖动全程不读布局，只用缓存几何 + transform。 */
let crailThumbDrag = false;
let crailThumbKey = "";
/* 滑块的金线在分类文字两侧各伸出这么多：让它像一截轨道，而不是套字的框 */
const CRAIL_PAD = 1;

function crailThumbEl() {
  return document.getElementById("crailThumb");
}

/* 摆金框（非拖动路径）：一次 rect 读取，写入 transform 交给合成层 */
function placeCrailThumb(chip) {
  const th = crailThumbEl();
  const rail = document.getElementById("advCatRail");
  const box = document.getElementById("catRailInner");
  if (!th || !rail || !box) return;
  if (!rail.offsetWidth) {
    th.hidden = true;
    return;
  }
  const c = chip || box.querySelector(".crail-chip.on") || box.querySelector(".crail-chip");
  if (!c) {
    th.hidden = true;
    return;
  }
  const rr = rail.getBoundingClientRect();
  const cr = c.getBoundingClientRect();
  th.hidden = false;
  th.style.width = Math.round(cr.width + CRAIL_PAD * 2) + "px";
  th.style.transform = "translate3d(" + Math.round(cr.left - rr.left - CRAIL_PAD) + "px,0,0)";
  crailThumbKey = c.dataset.crail || "";
}

/* 滑块落地：从当前位置弹到目标，路过时冲过头一点再收回来 */
function springThumb(toX, toW) {
  const th = crailThumbEl();
  if (!th) return;
  const cs = getComputedStyle(th);
  let fromX = 0;
  const m = cs.transform;
  if (m && m !== "none") {
    const parts = m.match(/matrix3?d?\(([^)]+)\)/);
    if (parts) {
      const nums = parts[1].split(",").map(Number);
      fromX = m.indexOf("matrix3d") === 0 ? nums[12] : nums[4];
    }
  }
  const fromW = th.getBoundingClientRect().width;
  const T = (v) => "translate3d(" + v.toFixed(1) + "px,0,0)";
  th.hidden = false;
  th.style.transform = T(toX);
  th.style.width = toW + "px";
  if (typeof th.animate !== "function") return;
  const dist = toX - fromX;
  if (Math.abs(dist) < 3) return;
  /* 先把这套弹簧手感写死：冲过去一点，回弹一点，再收住 —— 幅度跟着拖动距离走 */
  const dir = dist >= 0 ? 1 : -1;
  const over = Math.min(30, Math.max(8, Math.abs(dist) * 0.46));
  th.animate(
    [
      { transform: T(fromX), width: fromW + "px", offset: 0 },
      { transform: T(toX + dir * over), offset: 0.5 },
      { transform: T(toX - dir * over * 0.32), offset: 0.72 },
      { transform: T(toX + dir * over * 0.12), offset: 0.87 },
      { transform: T(toX), width: toW + "px", offset: 1 },
    ],
    { duration: 460, easing: "ease-out" }
  );
}

/* 拖动时把正落着的那个 chip 点亮，松手就切过去 */
function markCrailNear(chip) {  const box = document.getElementById("catRailInner");
  if (!box) return;
  const cur = box.querySelector(".crail-chip.near");
  if (cur === chip) return;
  if (cur) cur.classList.remove("near");
  if (chip) chip.classList.add("near");
}

(function bindCrailRail() {
  const rail = document.getElementById("advCatRail");
  const box = document.getElementById("catRailInner");
  const th = crailThumbEl();
  if (!rail || !box || !th) return;

  let down = false;
  let dragging = false;
  let startX = 0;
  let lastX = 0;
  let rafId = 0;
  let geo = null;
  let suppressClick = false;
  let bypassClick = false;
  /* 拖动中实时切换：吸附到新分类就先切一次画面，不用等松手 */
  let liveKey = "";
  let liveAt = 0;
  /* 拖动中真正切过去过的那一个（分类 nav 是 toggle 语义，松手再点一次同一个会把选中取消掉） */
  let appliedKey = "";

  /* 按下时把每个 chip 的可视坐标量一次（相对轨道左沿），之后拖动只做加减法，绝不碰布局 */
  function cacheGeo() {
    const rr = rail.getBoundingClientRect();
    const items = [];
    box.querySelectorAll(".crail-chip").forEach((c) => {
      const r = c.getBoundingClientRect();
      items.push({
        el: c,
        key: c.dataset.crail || "",
        l: r.left - rr.left,
        w: r.width,
      });
    });
    geo = items.length ? { left: rr.left, right: rr.right, items } : null;
  }

  function nearestIdx(clientX) {
    if (!geo) return -1;
    const x = clientX - geo.left;
    let bi = -1;
    let bd = Infinity;
    for (let i = 0; i < geo.items.length; i++) {
      const it = geo.items[i];
      const d = Math.abs(it.l + it.w / 2 - x);
      if (d < bd) {
        bd = d;
        bi = i;
      }
    }
    return bi;
  }

  /* 金线两端各伸出分类文字多少：滑块是一节轨道，不是套在字上的框 */
  const PAD = CRAIL_PAD;
  let grabOff = 0;

  /* 拖动中：滑块跟着手走，不做逐格跳；只有「最近的是哪一类」变了才补一次画面切换 */
  function follow(clientX) {
    if (!geo) return;
    const items = geo.items;
    const w = parseFloat(th.style.width) || items[0].w + PAD * 2;
    const minL = items[0].l - PAD;
    const last = items[items.length - 1];
    const maxL = last.l + last.w + PAD - w;
    let x = clientX - geo.left - grabOff;
    if (x < minL) x = minL;
    if (maxL > minL && x > maxL) x = maxL;
    th.hidden = false;
    th.style.transform = "translate3d(" + x.toFixed(1) + "px,0,0)";
    const i = nearestIdx(clientX - grabOff + w / 2);
    if (i < 0) return;
    const it = items[i];
    crailThumbKey = it.key;
    markCrailNear(it.el);
    if (it.key !== liveKey) {
      const now = performance.now();
      if (now - liveAt > 90) {
        liveKey = it.key;
        liveAt = now;
        try {
          bypassClick = true;
          it.el.click();
          appliedKey = it.key;
        } finally {
          bypassClick = false;
        }
      }
    }
  }

  /* 拖动期间每帧：贴边就横滚一点，然后让滑块继续跟手 */
  function tick() {
    rafId = 0;
    if (!dragging) return;
    if (geo && box.scrollWidth > box.clientWidth + 2) {
      const pad = 52;
      let v = 0;
      if (lastX > geo.right - pad) v = Math.min(16, 3 + (lastX - (geo.right - pad)) * 0.5);
      else if (lastX < geo.left + pad) v = -Math.min(16, 3 + (geo.left + pad - lastX) * 0.5);
      if (v) {
        const before = box.scrollLeft;
        box.scrollLeft = before + v;
        const dl = box.scrollLeft - before;
        /* 轨道自己滚了，缓存的可视坐标跟着挪，否则滑块和分类会错位 */
        if (dl && geo) geo.items.forEach((it) => { it.l -= dl; });
      }
    }
    follow(lastX);
    rafId = requestAnimationFrame(tick);
  }

  /* 轨道只认点按：点哪个分类就切哪个，滑块自己带过冲地滑过去（transition 那套）。
     跟手拖动、贴边横滚、松手回弹整段停用——手感和点按式相冲，留一套就够。 */
  rail.addEventListener("pointerdown", () => {
    if (down) finish(true);
    down = false;
    dragging = false;
  });

  rail.addEventListener("pointermove", (e) => {
    if (!down) return;
    lastX = e.clientX;
    if (!dragging) {
      if (Math.abs(e.clientX - startX) < 4) return;
      dragging = true;
      crailThumbDrag = true;
      try {
        rail.setPointerCapture(e.pointerId);
      } catch (_) {}
      /* 起拖时把滑块收到掌心：宽度先按当前分类，跟手期间不再变 */
      if (geo) {
        const cur = geo.items.find((it) => it.key === crailThumbKey) || geo.items[0];
        th.style.width = cur.w + PAD * 2 + "px";
      }
      th.classList.add("dragging");
      document.body.classList.add("crail-dragging");
      if (!rafId) rafId = requestAnimationFrame(tick);
    }
    follow(e.clientX);
    if (e.cancelable) e.preventDefault();
  });

  function finish(cancel) {
    if (!down) return;
    down = false;
    const was = dragging;
    dragging = false;
    crailThumbDrag = false;
    liveKey = "";
    liveAt = 0;
    th.classList.remove("dragging");
    document.body.classList.remove("crail-dragging");
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    markCrailNear(null);
    if (!was) {
      geo = null;
      return;
    }
    const goal = geo ? geo.items.find((it) => it.key === crailThumbKey) : null;
    const done = crailThumbKey;
    const items = geo ? geo.items : [];
    geo = null;
    if (cancel) {
      placeCrailThumb(null);
      return;
    }
    /* 拖完这一下不要让原生的 click 再切一次别的分类 */
    suppressClick = true;
    /* 松手：滑块弹到最近的分类，宽度收成那一节 —— 带过冲的回弹，落点一眼看得出来。
       用 WAAPI 而不是 CSS transition：界面关了动效（html.anim-off）时这一下也得有。
       位置直接按 chip 的实时矩形算，不用缓存坐标，滚到哪都对得上 */
    if (goal) {
      const rr = rail.getBoundingClientRect();
      const cr = goal.el.getBoundingClientRect();
      springThumb(cr.left - rr.left - PAD, Math.round(cr.width + PAD * 2));
    } else if (items.length) {
      placeCrailThumb(null);
    }
    if (goal && goal.key !== appliedKey) {
      /* 节流把最后一次跟手挡掉了，这里补一刀；已经切过的绝不重复点（分类是 toggle） */
      bypassClick = true;
      goal.el.click();
      bypassClick = false;
      appliedKey = done;
    }
    setTimeout(() => {
      suppressClick = false;
    }, 0);
  }

  rail.addEventListener("pointerup", () => finish(false));
  rail.addEventListener("pointercancel", () => finish(true));
  /* 指针在轨道外面抬起也要收尾，不然 down 会一直挂着 */
  window.addEventListener("pointerup", () => finish(false));
  window.addEventListener("pointercancel", () => finish(true));

  document.addEventListener(
    "click",
    (e) => {
      if (bypassClick) return;
      if (!suppressClick) return;
      suppressClick = false;
      e.stopPropagation();
      e.preventDefault();
    },
    true
  );

  box.addEventListener("scroll", () => {
    if (!crailThumbDrag) placeCrailThumb(null);
  });
  window.addEventListener("resize", () => placeCrailThumb(null));
})();

/* ------------------------------------------------ 横栏下的分类滑轨（高级）
   把侧栏那份分类列表镜像成一条可横滑的轨道：分组视图里点击是定位到该组，
   平铺视图里点击等同于按分类筛选。数据仍以 #catGroup 里的 nav 为唯一来源。 */
function syncCatRail() {
  const box = $("#catRailInner");
  if (!box) return;
  /* 拖动中只改选中灯，不重建 chip：一重建，拖动的几何缓存全废、滑块会跳、手感就断了 */
  if (crailThumbDrag && box.children.length) {
    const onKeys = new Set();
    if (!S.cat && !S.customCat) onKeys.add("all");
    $$("#catGroup .nav.cat").forEach((n) => {
      if (n.classList.contains("on"))
        onKeys.add(n.dataset.cat ? "cat:" + n.dataset.cat : "ccat:" + n.dataset.ccat);
    });
    box.querySelectorAll(".crail-chip").forEach((c) => {
      c.classList.toggle("on", onKeys.has(c.dataset.crail || ""));
    });
    return;
  }
  const src = $$("#catGroup .nav.cat");
  const bits = [];
  const allOn = !S.cat && !S.customCat;
  bits.push(
    `<button type="button" class="crail-chip${allOn ? " on" : ""}" data-crail="all">全部<em>${S.apps.length}</em></button>`
  );
  src.forEach((n) => {
    const name = (n.querySelector("span") || {}).textContent || "";
    const count = (n.querySelector("em") || {}).textContent || "0";
    const key = n.dataset.cat ? "cat:" + n.dataset.cat : "ccat:" + n.dataset.ccat;
    const on = n.classList.contains("on");
    bits.push(
      `<button type="button" class="crail-chip${on ? " on" : ""}" data-crail="${esc(key)}">${esc(name)}<em>${esc(count)}</em></button>`
    );
  });
  box.innerHTML = bits.join("");
  placeCrailThumb(null);
}

/* ---------------------------------------------------- 自定义分区 / 分类 */
function customData() {
  return (S.state && S.state.custom) || { sections: [], cats: [], links: {} };
}

function catsOfSection(sid) {
  return (customData().cats || []).filter((c) => c.sid === sid);
}

function customCatCount(cid) {
  const links = customData().links || {};
  return Object.keys(links).filter((id) => (links[id] || []).includes(cid)).length;
}

function buildCustom() {
  const list = $("#customList");
  if (!list) return;
  const cm = customData();
  list.innerHTML = "";
  (cm.sections || []).forEach((sec) => {
    const cats = catsOfSection(sec.id);
    const catIds = cats.map((c) => c.id);
    const links = cm.links || {};
    const inSec = Object.keys(links).filter((id) => (links[id] || []).some((c) => catIds.includes(c))).length;
    const b = document.createElement("button");
    b.type = "button";
    b.className = "nav sec" + (S.mode === "apps" && S.customSec === sec.id && !S.customCat ? " on" : "");
    b.dataset.csec = sec.id;
    b.innerHTML = `<span>${esc(sec.name)}</span><em>${inSec}</em>`;
    list.appendChild(b);
    cats.forEach((c) => {
      const n = document.createElement("button");
      n.type = "button";
      n.className = "nav sub" + (S.customCat === c.id ? " on" : "");
      n.dataset.ccat = c.id;
      n.innerHTML = `<span>${esc(c.name)}</span><em>${customCatCount(c.id)}</em>`;
      list.appendChild(n);
    });
  });
  if (!(cm.sections || []).length) {
    list.innerHTML = '<div class="rail-empty">还没有分区，点下面新建</div>';
  }
}

function syncFocus() {
  $$(".tile", gridEl).forEach((t) => t.classList.toggle("focused", Number(t.dataset.idx) === S.focused));
  const el = $(`.tile[data-idx="${S.focused}"]`, gridEl);
  if (el) el.scrollIntoView({ block: "nearest" });
}

/* ------------------------------------------------------------------ drawer */
function findApp(id) {
  return S.apps.find((a) => a.id === id);
}

function openDrawer(id) {
  const app = findApp(id);
  if (!app) return;
  S.drawerId = id;
  $("#dIcon").src = `${app.icon}&v=${S.meta.revision || 0}`;
  $("#dName").textContent = app.name;
  $("#dCat").textContent = app.category;
  $("#dVer").textContent = app.version ? `v${app.version}` : app.kind === "uwp" ? "商店应用" : "—";
  $("#dPin").classList.toggle("on", S.state.pins.includes(id));
  const adminBtn = $("#dAdmin");
  if (adminBtn) adminBtn.hidden = !(app.exe || app.lnk);

  const rows = [];
  const push = (k, v, mono) => v && rows.push(`<div class="row"><dt>${k}</dt><dd class="${mono ? "mono" : ""}">${v}</dd></div>`);
  push("发布者", esc(app.publisher || "—"));
  push("类别", esc(app.category));
  push("安装位置", esc(app.installDir || "—"), true);
  if (app.exe) push("启动目标", esc(app.exe), true);
  if (app.kind === "uwp") push("应用标识", esc(app.kind === "uwp" ? "Windows 商店应用" : ""), false);
  if (app.lnk) push("快捷方式", esc(app.lnk), true);
  push("启动次数", `${app.count} 次${app.last ? " · 最近 " + relTime(app.last) : ""}`);
  push("索引来源", esc((app.sources || []).join(" · ")));
  $("#dMeta").innerHTML = rows.join("");

  const vs = (app.variants || []).filter((v) => v.name && v.name !== app.name);
  const wrap = $("#dVariantsWrap");
  if (vs.length) {
    wrap.hidden = false;
    $("#dVariants").innerHTML = vs
      .map(
        (v) =>
          `<button type="button" disabled><span>${esc(v.name)}</span><small>${esc(v.version || "")}</small></button>`
      )
      .join("");
  } else wrap.hidden = true;

  const hist = (S.state.history || {})[id] || [];
  const hw = $("#dHistoryWrap");
  if (hist.length > 1) {
    hw.hidden = false;
    $("#dHistory").innerHTML = hist
      .slice()
      .reverse()
      .map((p) => `<li>${esc(p)}</li>`)
      .join("");
  } else hw.hidden = true;

  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
}

function closeDrawer() {
  S.drawerId = null;
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
}

/* ------------------------------------------------------------------ actions */
async function launch(id, silent = false, admin = false) {
  const app = findApp(id);
  if (!app) return;
  if (!silent) toast(admin ? `正在以管理员身份启动 ${app.name}` : `正在启动 ${app.name}`, admin ? "check" : "bolt");
  const res = await api("/api/launch", { method: "POST", body: JSON.stringify({ id, admin }) });
  if (!res.ok) {
    // 同名 exe 有多个：不替用户决定用哪一个，把完整路径列出来让他选
    if (res.needsPick && (res.candidates || []).length) {
      pickExe(res, app, admin);
      return;
    }
    toast(res.error || "启动失败", "warn");
    return;
  }
  if (res.healed) {
    toast(`已自动修正启动路径：${app.name}`, "bolt");
    app.exists = true;
    refresh(true);
  }
  await bumpUsage(id);
}

/* 候选路径浮层：每行一个完整路径，点哪一行就用哪一个启动，选定后写回记录 */
function pickExe(res, app, admin = false) {
  const shade = document.createElement("div");
  shade.className = "npick";
  shade.innerHTML = `
    <div class="npick-box" role="dialog" aria-modal="true" aria-label="选择启动路径">
      <div class="npick-title">找到多个「${esc(res.name || (app && app.name) || "")}」</div>
      <div class="npick-sub">${esc(res.old || "") ? `原来的位置：${esc(res.old)}<br>` : ""}这些文件名相同，选一个后用它的路径启动，并记下来。</div>
      <div class="npick-list">
        ${(res.candidates || [])
          .map(
            (p, i) => `<button class="npick-row" data-i="${i}" title="${esc(p)}">
              <span class="npick-path">${esc(p)}</span>
              <span class="npick-tag">${i === 0 ? "首选" : ""}</span>
            </button>`
          )
          .join("")}
      </div>
      <div class="npick-foot">
        <button class="npick-cancel">取消</button>
      </div>
    </div>`;
  const close = () => {
    shade.classList.remove("show");
    setTimeout(() => shade.remove(), 200);
  };
  shade.addEventListener("click", (e) => {
    if (e.target === shade) return close();
    if (e.target.closest(".npick-cancel")) return close();
    const row = e.target.closest(".npick-row");
    if (!row) return;
    const path = (res.candidates || [])[Number(row.dataset.i)];
    if (!path) return;
    close();
    startWithPath(res.appId || (app && app.id), path, admin);
  });
  document.body.appendChild(shade);
  requestAnimationFrame(() => shade.classList.add("show"));
  setTimeout(() => {
    const first = shade.querySelector(".npick-row");
    if (first) first.focus();
  }, 120);
}

async function startWithPath(id, path, admin = false) {
  const app = findApp(id);
  const res = await api("/api/launch", { method: "POST", body: JSON.stringify({ id, path, admin }) });
  if (!res.ok) {
    if (res.needsPick) return pickExe(res, app, admin);
    toast(res.error || "启动失败", "warn");
    return;
  }
  if (res.healed) {
    toast(`已换成这个路径：${(app && app.name) || ""}`, "bolt");
    if (app) app.exists = true;
    refresh(true);
  }
  await bumpUsage(id);
}

async function bumpUsage(id) {
  const app = findApp(id);
  if (app) {
    app.count += 1;
    app.last = Math.floor(Date.now() / 1000);
  }
}

async function togglePin(id) {
  const res = await api("/api/pin", { method: "POST", body: JSON.stringify({ id }) });
  if (res.ok) {
    const idx = S.state.pins.indexOf(id);
    if (res.pinned && idx < 0) S.state.pins.push(id);
    if (!res.pinned && idx >= 0) S.state.pins.splice(idx, 1);
    toast(res.pinned ? "已固定到顶部" : "已取消固定", "check");
    render();
    if (S.drawerId === id) openDrawer(id);
  }
}

async function hideApp(id) {
  const res = await api("/api/hide", { method: "POST", body: JSON.stringify({ id }) });
  if (res.ok) {
    const idx = S.state.hidden.indexOf(id);
    if (res.hidden && idx < 0) S.state.hidden.push(id);
    if (!res.hidden && idx >= 0) S.state.hidden.splice(idx, 1);
    toast(res.hidden ? "已从列表隐藏（设置中可恢复）" : "已恢复显示", "check");
    closeDrawer();
    render();
  }
}

async function reveal(id) {
  const res = await api("/api/reveal", { method: "POST", body: JSON.stringify({ id }) });
  if (!res.ok) toast("找不到该位置", "warn");
}

/* 状态栏那颗「扫描」：按当前所在界面决定扫描对象 —— 空间扫当前盘、文档扫文档、其余扫软件 */
async function rescan() {
  const btns = [$("#rescan"), $("#sbScanBtn"), $("#footScan")].filter(Boolean);
  btns.forEach((b) => b.classList.add("spin"));
  const stop = () => {
    btns.forEach((b) => b.classList.remove("spin"));
    paintScanButton();
  };
  if (S.mode === "space") {
    const letter = driveOf(S.space.path);
    if (!letter) {
      stop();
      return toast("请先在左侧选择需要扫描的磁盘。", "warn");
    }
    S.space.scan = { drive: letter, state: "scanning", pct: 0, secs: 0 };
    renderSpace();
    toast(`正在重新读取 ${letter}: 的目录表…`, "refresh");
    await api("/api/storage/volume/scan", { method: "POST", body: JSON.stringify({ drive: letter, force: true }) });
    await watchVolume(letter);
    S.space.scan = null;
    await fetchSpace(false);
    await loadDrives();
    stop();
    paintMeta();
    toast("扫描完成，占用数据已更新。", "ok", 2400);
    return;
  }
  if (S.mode === "docs") {
    await api("/api/docs/rescan", { method: "POST", body: "{}" });
    toast("正在重新整理文档…", "refresh");
    S.docMeta.scanning = true;
    paintScanButton();
    renderDocs();
    watchDocs();
    return;
  }
  await api("/api/rescan", { method: "POST", body: "{}" });
  toast("正在重新扫描本机软件…", "refresh");
  setTimeout(() => {
    stop();
    refresh(true);
  }, 1800);
}

/* 状态栏右下角那颗「扫描」：手动扫描入口，文案随当前界面变化，扫描中自动旋转并禁用 */
function paintScanButton() {
  const btn = $("#sbScanBtn");
  if (!btn) return;
  const letter = S.mode === "space" ? driveOf(S.space.path) : "";
  const spaceBusy = S.mode === "space" && !!(S.space.scan && S.space.scan.state === "scanning");
  const busy = spaceBusy || !!(S.meta && S.meta.scanning) || ((S.mode === "docs") && !!S.docMeta.scanning);
  btn.classList.toggle("spin", busy);
  btn.disabled = busy;
  const label = btn.querySelector("span");
  let text;
  if (busy) text = "扫描中";
  else if (S.mode === "space") text = letter ? `扫描 ${letter} 盘` : "扫描磁盘";
  else if (S.mode === "docs") text = "扫描文档";
  else text = "扫描软件";
  if (label) label.textContent = text;
  btn.title =
    S.mode === "space"
      ? letter
        ? `重新读取 ${letter}: 的目录表并刷新占用数据`
        : "请先在左侧选择磁盘"
      : S.mode === "docs"
      ? "重新整理本机文档索引"
      : "重新扫描本机已安装的软件";
}

/* ------------------------------------------------------------------ toast */
function toast(text, icon = "check", ms = 3600) {
  const el = document.createElement("div");
  el.className = "toast" + (icon === "warn" ? " warn" : "");
  const glyph = icon && icon !== "bolt" ? `<svg class="ic"><use href="#i-${icon}"/></svg>` : "";
  el.innerHTML = `${glyph}<span>${esc(text)}</span>`;
  $("#toasts").appendChild(el);
  setTimeout(() => {
    el.classList.add("out");
    setTimeout(() => el.remove(), 260);
  }, ms);
}

/* ------------------------------------------------------------------ context menu */
function showMenu(x, y, app) {
  const menu = $("#menu");
  const pinned = S.state.pins.includes(app.id);
  const isMine = /^(lib-|stm-)/.test(String(app.id || ""));
  const cm = customData();
  const mine = (cm.links || {})[app.id] || [];
  const secName = (sid) => ((cm.sections || []).find((s) => s.id === sid) || {}).name || "分区";
  const catBtns = (cm.cats || [])
    .map(
      (c) =>
        `<button data-m="ccat" data-cid="${c.id}"><i class="mk">${mine.includes(c.id) ? "✓" : ""}</i>${esc(
          secName(c.sid)
        )} · ${esc(c.name)}</button>`
    )
    .join("");
  // 菜单按条目类型给：聚合条目没有 exe，就不可能「以管理员身份启动」或「卸载」，
  // 与其摆一排点了没反应的按钮，不如不摆。
  const isSteam = String(app.id || "").startsWith("stm-");
  const isLib = String(app.id || "").startsWith("lib-");
  // 网页和场景没有本地路径，别给出「打开所在位置/开终端」这种点了报错的项
  const pathOk = !(isMine && (app.kind === "url" || app.kind === "scene"));
  const row = (m, icon, text, cls) =>
    `<button data-m="${m}"${cls ? ` class="${cls}"` : ""}><svg class="ic"><use href="#${icon}"/></svg>${text}</button>`;
  const head = [
    row("launch", "i-play", "启动 " + esc(app.name)),
    !isMine && app.exe ? row("admin", "i-shield", "以管理员身份启动") : "",
    pathOk && (app.installDir || app.exe) ? row("reveal", "i-folder", "打开所在位置") : "",
    row("pin", "i-pin", pinned ? "取消固定" : "固定到顶部"),
    row("copy", "i-link", "复制" + (isMine ? "地址" : "启动路径")),
  ]
    .filter(Boolean)
    .join("");
  const mid = [
    pathOk && (app.installDir || app.exe) ? row("term", "i-term", "在此处打开终端") : "",
    isMine ? "" : row("icon", "i-refresh", "重新提取图标"),
  ]
    .filter(Boolean)
    .join("");
  const tail = [
    row("tag", "i-doc", "设置标签…"),
    isMine ? "" : row("alias", "i-link", "重命名…"),
    row("scene", "i-grid", "加入场景…"),
    isLib ? row("edit", "i-doc", "编辑条目…") : "",
    isLib ? row("del", "i-close", "删除条目", "danger") : "",
    !isMine && app.exe ? row("unins", "i-trash", "卸载该软件…", "danger") : "",
    row("hide", "i-close", "从列表隐藏", "danger"),
  ]
    .filter(Boolean)
    .join("");
  menu.innerHTML = `
    ${head}
    <hr>
    <div class="menu-title">归入分区</div>
    ${catBtns}
    <button data-m="newcat"><i class="mk">＋</i>新建分类并归入…</button>
    ${mid ? "<hr>" + mid : ""}
    <hr>
    ${tail}`;
  menu.hidden = false;
  const rect = menu.getBoundingClientRect();
  const left = clamp(x, 8, window.innerWidth - rect.width - 8);
  const top = clamp(y, 8, window.innerHeight - rect.height - 8);
  menu.style.left = `${left}px`;
  menu.style.top = `${top}px`;
  menu.onclick = async (e) => {
    const b = e.target.closest("button[data-m]");
    if (!b) return;
    const m = b.dataset.m;
    if (m === "ccat") {
      // 勾选式：点了不关菜单，原地刷新勾
      const cid = b.dataset.cid;
      const cur = ((customData().links || {})[app.id] || []).slice();
      const idx = cur.indexOf(cid);
      if (idx >= 0) cur.splice(idx, 1);
      else cur.push(cid);
      await setAppCats(app.id, cur);
      showMenu(left, top, app);
      return;
    }
    menu.hidden = true;
    if (m === "launch") launch(app.id);
    if (m === "admin") launch(app.id, false, true);
    if (m === "reveal") reveal(app.id);
    if (m === "pin") togglePin(app.id);
    if (m === "copy") {
      navigator.clipboard.writeText(app.exe || app.installDir || "").then(
        () => toast("路径已复制", "check"),
        () => toast("复制失败", "warn")
      );
    }
    if (m === "newcat") {
      S.pendingAssign = app.id;
      openCustomManager();
      toast("请先新建分类，创建后「" + app.name + "」将自动归入该分类", "check", 4200);
    }
    if (m === "icon") {
      const res = await api("/api/icons/repair", { method: "POST", body: JSON.stringify({ ids: [app.id] }) });
      toast(res.ok ? `正在重新提取「${app.name}」的图标…` : "图标修复任务已在运行", "refresh", 2600);
    }
    if (m === "hide") hideApp(app.id);
    if (m === "term") window.novaOpenTerminal && window.novaOpenTerminal(app);
    if (m === "tag") window.novaEditTags && window.novaEditTags(app);
    if (m === "alias") window.novaEditAlias && window.novaEditAlias(app);
    if (m === "scene") window.novaAddToScene && window.novaAddToScene(app);
    if (m === "edit") window.novaEditEntry && window.novaEditEntry(app);
    if (m === "del") window.novaDeleteEntry && window.novaDeleteEntry(app);
    if (m === "unins") window.novaUninstall && window.novaUninstall(app);
  };
}

function findDoc(id) {
  return S.docs.find((d) => d.id === id);
}

function showDocMenu(x, y, docId) {
  const doc = findDoc(docId);
  if (!doc) return;
  const menu = $("#menu");
  menu.innerHTML = `
    <button data-dm="open"><svg class="ic"><use href="#i-play"/></svg>打开 ${esc(doc.name)}</button>
    <button data-dm="reveal"><svg class="ic"><use href="#i-folder"/></svg>在文件夹中定位</button>
    <button data-dm="copy"><svg class="ic"><use href="#i-link"/></svg>复制文件路径</button>`;
  menu.hidden = false;
  const rect = menu.getBoundingClientRect();
  menu.style.left = `${clamp(x, 8, window.innerWidth - rect.width - 8)}px`;
  menu.style.top = `${clamp(y, 8, window.innerHeight - rect.height - 8)}px`;
  menu.onclick = (e) => {
    const b = e.target.closest("button[data-dm]");
    if (!b) return;
    const m = b.dataset.dm;
    menu.hidden = true;
    if (m === "open") openDoc(doc.id);
    if (m === "reveal") revealDoc(doc.id);
    if (m === "copy") {
      navigator.clipboard.writeText(doc.path).then(
        () => toast("路径已复制", "check"),
        () => toast("复制失败", "warn")
      );
    }
  };
}

/* ------------------------------------------------------------------ events */
gridEl.addEventListener("click", (e) => {
  /* 文件页的行才当作文件系统节点；文档行是同款样式，别被这里接管（否则单击打不开） */
  const fsnode = e.target.closest(".fsnode, .fsrow:not(.is-doc)");
  if (fsnode) return fsOpenNode(fsnode.dataset.fspath || "", fsnode.dataset.fskind || "file");
  const mtile = e.target.closest(".mtile");
  if (mtile) {
    const mid = mtile.dataset.mid;
    const mact = e.target.closest("[data-mact]")?.dataset.mact;
    if (mact === "fold") {
      e.stopPropagation();
      return foldPick(S.mediaKind, mid, e.target.closest("button") || mtile);
    }
    if (mact === "reveal") {
      e.stopPropagation();
      const it0 = (S.rendered || []).find((x) => String(x.id) === String(mid));
      if (it0 && it0.path) return openInBrowser(it0.path, false);
      return api("/api/media/reveal", {
        method: "POST",
        body: JSON.stringify({ kind: S.mediaKind, id: mid }),
      });
    }
    /* 自己的查看器 / 播放器：不再交给系统程序 */
    const it = (S.rendered || []).find((x) => String(x.id) === String(mid));
    if (!it) return;
    if (S.mediaKind === "image") return ivOpen(it, S.rendered);
    if (S.mediaKind === "video" || S.mediaKind === "audio") {
      P.kind = S.mediaKind;
      P.list = S.rendered.slice();
      P.idx = Math.max(0, S.rendered.indexOf(it));
      return playerLoad(true);
    }
    return api("/api/media/open", { method: "POST", body: JSON.stringify({ kind: S.mediaKind, id: mid }) });
  }
  const ftile = e.target.closest(".ftile");
  if (ftile) {
    return api("/api/folder/open", {
      method: "POST",
      body: JSON.stringify({ path: ftile.dataset.fpath || "" }),
    });
  }
  const docTile = e.target.closest(".tile.doc, .fsrow.is-doc");
  if (docTile) {
    const dact = e.target.closest("[data-dact]")?.dataset.dact;
    if (dact === "fold") {
      e.stopPropagation();
      return foldPick("doc", docTile.dataset.docId, e.target.closest("button") || docTile);
    }
    if (dact === "reveal") return revealDoc(docTile.dataset.docId);
    if (dact === "more") {
      e.stopPropagation(); // 别让这一下点击又冒到 document 上把菜单立刻关掉（原来"更多"要双击的根源）
      const r = e.target.closest(".tile-tools").getBoundingClientRect();
      return showDocMenu(r.right, r.bottom + 6, docTile.dataset.docId);
    }
    const di = (S.rendered || []).findIndex((d) => String(d.id) === String(docTile.dataset.docId));
    S.focused = di >= 0 ? di : 0;
    return openDoc(docTile.dataset.docId);
  }
  const tile = e.target.closest(".tile");
  if (!tile) return;
  const app = findApp(tile.dataset.id);
  if (!app) return;
  const act = e.target.closest("[data-act]")?.dataset.act;
  if (act === "admin") {
    e.stopPropagation();
    return launch(app.id, false, true);
  }
  if (act === "pin") return togglePin(app.id);
  if (act === "reveal") return reveal(app.id);
  if (act === "more") {
    e.stopPropagation(); // 同理：单击就开，不会再被 document 的全局关闭逻辑吃掉
    const r = e.target.closest(".tile-tools").getBoundingClientRect();
    return showMenu(r.right, r.bottom + 6, app);
  }
  S.focused = Number(tile.dataset.idx);
  launch(app.id);
});

gridEl.addEventListener("contextmenu", (e) => {
  const docTile = e.target.closest(".tile.doc, .fsrow.is-doc");
  if (docTile) {
    e.preventDefault();
    return showDocMenu(e.clientX, e.clientY, docTile.dataset.docId);
  }
  const tile = e.target.closest(".tile");
  if (!tile) return;
  e.preventDefault();
  const app = findApp(tile.dataset.id);
  if (app) showMenu(e.clientX, e.clientY, app);
});

gridEl.addEventListener("mousemove", (e) => {
  const tile = e.target.closest(".tile");
  if (!tile) return;
  const r = tile.getBoundingClientRect();
  tile.style.setProperty("--mx", `${e.clientX - r.left}px`);
  tile.style.setProperty("--my", `${e.clientY - r.top}px`);
});

gridEl.addEventListener("dblclick", (e) => {
  const tile = e.target.closest(".tile");
  /* 文档卡片没有软件 id（单击就已打开），双击别再弹一个空抽屉出来 */
  if (!tile || !tile.dataset.id || tile.classList.contains("doc")) return;
  openDrawer(tile.dataset.id);
});

/* 一碰鼠标就回到"鼠标态"：焦点黑框只在键盘导航时出现 */
["mousedown", "wheel", "touchstart"].forEach((ev) =>
  document.addEventListener(ev, () => document.body.classList.remove("kbd"), { capture: true, passive: true })
);

/* search */
const qEl = $("#q");
qEl.addEventListener("input", () => {
  S.query = qEl.value;
  $(".search").classList.toggle("has-value", !!qEl.value);
  S.focused = 0;
  render();
});
$("#clear").addEventListener("click", () => {
  qEl.value = "";
  S.query = "";
  $(".search").classList.remove("has-value");
  qEl.focus();
  render();
});

/* rail
   分类按钮是 buildCats() 在拿到数据之后动态建的，页面加载时给 ".nav" 逐个绑事件根本绑不到它们
   （这就是"分类一个都点不开"的原因）。改成在 document 上做事件委托，动态建的按钮照样生效。 */
const RAIL_TITLES = {
  all: "全部应用", recent: "最近使用", frequent: "常用", pinned: "已固定", uninstall: "卸载与维护",
};

function applyRail(btn) {
  if (!btn) return;
  // 设置是从「维护」里进的一个独立页面，别走后面的分类逻辑（那会把网格重新解隐藏）
  if (btn.id === "navSettings" || btn.dataset.set === "1") {
    openSettings();
    return;
  }
  if (S.settingsOpen) closeSettings();
  if (btn.dataset.media) {
    openMedia(btn.dataset.media);
    return;
  }
  if (btn.dataset.folders) {
    openFolders();
    return;
  }
  if (btn.dataset.space === "1") {
    showSpace(true);
    const first = S.space.path || (S.drives[0] && S.drives[0].path) || "";
    if (first) openSpace(first);
    else renderSpace();
    return;
  }
  if ("drive" in btn.dataset) {
    showSpace(true);
    openSpace(btn.dataset.drive);
    return;
  }
  if (btn.dataset.clean === "1") {
    openClean();
    return;
  }
  showSpace(false);
  const isDoc = "doc" in btn.dataset;
  if (isDoc) {
    S.mode = "docs";
    S.docType = btn.dataset.doc;
    S.cat = null;
    S.customSec = null;
    S.customCat = null;
    S.focused = 0;
    $("#q").value = "";
    S.query = "";
    $(".search").classList.remove("has-value");
    paintRailState();
    renderDocs();
    if (!S.docs.length && !S.docMeta.scanning) loadDocs();
    return;
  }
  if (btn.dataset.cat) {
    S.mode = "apps";
    S.cat = S.cat === btn.dataset.cat ? null : btn.dataset.cat;
    S.customSec = null;
    S.customCat = null;
    if (S.cat) S.filter = "all";
  } else if (btn.dataset.filter) {
    S.mode = "apps";
    S.filter = btn.dataset.filter;
    S.cat = null;
    S.customSec = null;
    S.customCat = null;
  } else if (btn.dataset.ccat) {
    S.mode = "apps";
    const id = btn.dataset.ccat;
    if (S.customCat === id) {
      S.customCat = null;
    } else {
      S.customCat = id;
      const c = (customData().cats || []).find((x) => x.id === id);
      S.customSec = c ? c.sid : null;
    }
    S.filter = "all";
    S.cat = null;
  } else if (btn.dataset.csec) {
    S.mode = "apps";
    const id = btn.dataset.csec;
    S.customSec = S.customSec === id && !S.customCat ? null : id;
    S.customCat = null;
    S.filter = "all";
    S.cat = null;
  } else {
    return;
  }
  S._title = titleOfRail();
  S.focused = 0;
  paintRailState();
  render();
}

function titleOfRail() {
  if (S.customCat) {
    const c = (customData().cats || []).find((x) => x.id === S.customCat);
    if (c) return c.name;
  }
  if (S.customSec) {
    const s = (customData().sections || []).find((x) => x.id === S.customSec);
    if (s) return s.name;
  }
  return S.cat || RAIL_TITLES[S.filter] || "全部应用";
}

function paintRailState() {
  $$('[data-cat]').forEach((n) => n.classList.toggle("on", S.mode === "apps" && !!S.cat && n.dataset.cat === S.cat));
  $$('[data-filter]').forEach((n) =>
    n.classList.toggle("on", S.mode === "apps" && !S.cat && !S.customSec && !S.customCat && n.dataset.filter === S.filter)
  );
  $$('[data-csec]').forEach((n) =>
    n.classList.toggle("on", S.mode === "apps" && !S.customCat && n.dataset.csec === S.customSec)
  );
  $$('[data-ccat]').forEach((n) => n.classList.toggle("on", S.mode === "apps" && n.dataset.ccat === S.customCat));
  $$("[data-doc]").forEach((n) => n.classList.toggle("on", S.mode === "docs" && n.dataset.doc === S.docType));
  const navSt = $("#navSettings");
  if (navSt) navSt.classList.toggle("on", S.mode === "settings");
  document.body.classList.toggle("mode-docs", S.mode === "docs");
  document.body.classList.toggle("mode-space", S.mode === "space");
  document.body.classList.toggle("mode-settings", S.mode === "settings");
  $$("#driveChips .sp-drive").forEach((n) =>
    n.classList.toggle("on", S.mode === "space" && !S.space.cleanOpen && n.dataset.drive === S.space.path)
  );
  const spaceBtn = $("#spaceBtn");
  if (spaceBtn) spaceBtn.classList.toggle("on", S.mode === "space");
  const railSpace = $("#railSpace");
  if (railSpace) railSpace.classList.toggle("on", S.mode === "space");
  [["railImages", "images"], ["railVideos", "videos"], ["railAudio", "audio"], ["railFolders", "folders"]].forEach(([id, m]) => {
    const b = $("#" + id);
    if (b) b.classList.toggle("on", S.mode === m);
  });
  /* 软件 / 文档两个大栏位本身也要亮：原来只有里面被藏起来的子项 .nav 会亮，
     侧栏七个栏位里这两行永远灰着，待在「全部应用」也看不出自己在哪。 */
  $$(".rail .rail-block > .rail-label-big").forEach((b) => {
    const k = b.dataset.foldkey;
    b.classList.toggle("on", (k === "sw" && S.mode === "apps") || (k === "doc" && S.mode === "docs"));
  });
  const search = $("#q");
  if (search)
    search.placeholder =
      S.mode === "docs" ? "搜索文档名、目录或扩展名" :
      S.mode === "images" ? "搜索图片文件名" :
      S.mode === "videos" ? "搜索视频文件名" :
      S.mode === "audio" ? "搜索音频文件名" :
      S.mode === "folders" ? "在当前文件夹中搜索" :
      S.mode === "space" ? "搜索应用（磁盘文件请使用空间页顶部的检索框）" : "搜索应用、发布者或路径";
}

document.addEventListener("click", (e) => {
  const btn = e.target.closest(".nav");
  if (btn) applyRail(btn);
});

/* 空间页顶部的盘符卡：是从侧栏「空间」组拆出来的按钮，不带 .nav class，
   所以 applyRail 那条委托接不到——必须单独委托一次，否则所有盘都点不动。 */
document.addEventListener("click", (e) => {
  const chip = e.target.closest("#driveChips .sp-drive");
  if (!chip || !chip.dataset.drive) return;
  e.preventDefault();
  if (S.settingsOpen) closeSettings();
  showSpace(true);
  if (S.space.path === chip.dataset.drive && !S.space.cleanOpen) return;
  openSpace(chip.dataset.drive);
});

/* 从别的页面（存储空间）跳到软件内的文件浏览：不给系统资源管理器 */
function openInBrowser(path, isDir) {
  const it = String(path || "");
  const dir = isDir === false ? it.replace(/[\\/][^\\/]*$/, "") : it;
  if (S.mode === "settings") closeSettings();
  showSpace(false);
  S.mode = "folders";
  S.focused = 0;
  S.query = "";
  $("#q").value = "";
  $(".search").classList.remove("has-value");
  paintRailState();
  syncViewVisibility();
  fsGo(dir || "");
}

/* 空间视图里的点击：面包屑 / 进目录 / 打开文件夹 / 清理勾选 */
document.addEventListener("click", (e) => {
  const crumb = e.target.closest("[data-crumb]");
  if (crumb) return openSpace(crumb.dataset.crumb || "");
  const into = e.target.closest("[data-space-in]");
  if (into) return openSpace(into.dataset.spaceIn);
  const open = e.target.closest("[data-space-open]");
  if (open) {
    /* 在 Nova 里打开所在目录，不再甩给资源管理器 */
    openInBrowser(open.dataset.spaceOpen, false);
    return;
  }
  const del = e.target.closest("[data-del]");
  if (del) return deleteItem(del);
  const know = e.target.closest("[data-know]");
  if (know) return askKnow(know.dataset.know);
  const url = e.target.closest("[data-open-url]");
  if (url) {
    api("/api/open_url", { method: "POST", body: JSON.stringify({ url: url.dataset.openUrl }) }).then((r) => {
      if (!r || !r.ok) toast("无法打开浏览器", "warn");
    });
    return;
  }
  const all = e.target.closest("#cleanAll");
  if (all) {
    (S.space.cleanItems || []).forEach((it) => (it.on = it.safety === "safe"));
    return renderClean();
  }
  const go = e.target.closest("#cleanGo");
  if (go) {
    if (!go.dataset.armed) {
      go.dataset.armed = "1";
      go.textContent = "再次点击，确认清理";
      toast("清理操作不可撤销，确认后开始执行。", "warn", 3200);
      return;
    }
    return runClean();
  }
});

document.addEventListener("change", (e) => {
  const box = e.target.closest("[data-clean-toggle]");
  if (!box) return;
  const it = (S.space.cleanItems || [])[Number(box.dataset.cleanToggle)];
  if (it) it.on = box.checked;
  renderClean();
});

async function runClean() {
  const ids = (S.space.cleanItems || []).filter((x) => x.on).map((x) => x.id);
  if (!ids.length) return toast("尚未勾选任何项目", "warn");
  S.space.cleanItems = [];
  $("#spClean").innerHTML = `<div class="map-hint">正在清理，请勿关闭窗口…</div>`;
  const res = await api("/api/storage/clean", { method: "POST", body: JSON.stringify({ ids }) });
  toast(res.text || "清理完成", "ok", 4200);
  await loadDrives();
  await openClean();
}

/* 分组折叠：点分组标题就收起/展开，状态记在本地，下次打开还是这个样子 */
const FOLD_KEY = "nova.rail.folded";
function foldState() {
  try {
    return JSON.parse(localStorage.getItem(FOLD_KEY) || "{}") || {};
  } catch (e) {
    return {};
  }
}
/* 极简模式的侧栏只有 840px 高，六个大栏位全展开会溢出到看不见；
   默认手风琴：只展开当前所在的那一组，其余收起，保证「图片/视频/音频/文件夹」都在首屏 */
function railAccordion(group) {
  $$(".rail-group[data-fold]").forEach((g) => {
    const on = g === group;
    g.classList.toggle("collapsed", !on);
    try {
      const st = foldState();
      st[g.dataset.fold] = !on;
      localStorage.setItem(FOLD_KEY, JSON.stringify(st));
    } catch (err) {}
  });
  if (group) setTimeout(() => group.scrollIntoView({ block: "nearest" }), 30);
}
function applyFolds() {
  /* 早期初始化时 UI_MODES 尚未定义，这里只看 body 类，避免 TDZ 报错 */
  const adv = document.body.classList.contains("mode-advanced");
  const groups = $$(".rail-group[data-fold]");
  if (adv) {
    /* 高级模式没有折叠箭头，一律展开 */
    groups.forEach((g) => g.classList.toggle("collapsed", false));
    return;
  }
  /* 极简：以当前激活项所在组为准，只展开它 */
  const onNav = $(".rail .nav.on");
  const active = onNav ? onNav.closest(".rail-group[data-fold]") : groups[0];
  groups.forEach((g) => g.classList.toggle("collapsed", g !== active));
}
document.addEventListener("click", (e) => {
  const label = e.target.closest(".rail-label.foldable");
  if (!label) return;
  const group = label.closest(".rail-group");
  if (!group) return;
  const key = group.dataset.fold;
  const adv = document.body.classList.contains("mode-advanced");
  /* 箭头：只做纯折叠切换，不进入区 */
  if (e.target.closest(".fold-chev") && !adv) {
    const next = !group.classList.contains("collapsed");
    group.classList.toggle("collapsed", next);
    try {
      const st = foldState();
      st[key] = next;
      localStorage.setItem(FOLD_KEY, JSON.stringify(st));
    } catch (err) {}
    return;
  }
  /* 点标题本体：进入该区，并让这一组成为唯一展开的组 */
  if (!adv) railAccordion(group);
  if (key === "doc") {
    const nav = document.querySelector('.rail .nav[data-doc="all"]');
    if (nav) nav.click();
  } else if (key === "sw") {
    const nav = document.querySelector('.rail .nav[data-filter="all"]');
    if (nav) nav.click();
  }
});
applyFolds();

/* sort */
$("#sortChip").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-sort]");
  if (!b) return;
  S.sort = b.dataset.sort;
  $$("#sortChip button").forEach((x) => x.classList.toggle("on", x === b));
  render();
});

/* view */
$$(".seg-btn").forEach((b) =>
  b.addEventListener("click", () => {
    S.view = b.dataset.view;
    gridEl.dataset.view = S.view;
    $("#skeleton").dataset.view = S.view;
    $$(".seg-btn").forEach((x) => x.classList.toggle("on", x === b));
    render();
    syncAdvBar();
    /* 高级模式下给整块列表一次淡入，让「网格↔列表」的切换有交代 */
    if (gridEl) {
      gridEl.classList.remove("advswap");
      void gridEl.offsetWidth;
      gridEl.classList.add("advswap");
    }
  })
);

const rescanBtn = $("#rescan");
if (rescanBtn) rescanBtn.addEventListener("click", rescan);
$("#sbScanBtn").addEventListener("click", rescan);
/* 扫描软件搬到左下角（替掉数据目录），顶栏那颗隐藏但仍留着，所有旧逻辑复用 */
const footScanBtn = $("#footScan");
if (footScanBtn) footScanBtn.addEventListener("click", rescan);

/* 空间与清理从侧栏挪到顶栏：点一次进当前系统盘，再点一次回到软件列表 */
function openSpaceEntry() {
  if (S.mode === "space") {
    showSpace(false);
    S.mode = "apps";
    S.filter = "all";
    S.cat = null;
    S.customSec = null;
    S.customCat = null;
    S._title = "全部应用";
    paintRailState();
    render();
    return;
  }
  showSpace(true);
  const first = S.space.path || (S.drives[0] && S.drives[0].path) || "";
  if (first) openSpace(first);
  else renderSpace();
  syncViewVisibility();
}
const spaceBtnEl = $("#spaceBtn");
if (spaceBtnEl) spaceBtnEl.addEventListener("click", openSpaceEntry);

/* 自动分类开关：侧栏小开关与设置页开关共用一套逻辑 */
async function setAutoCat(on, opts) {
  const quiet = opts && opts.quiet;
  S.state.settings.auto_cat = on;
  await api("/api/settings", { method: "POST", body: JSON.stringify({ auto_cat: on }) });
  // 「自动分类」开了就该先看到分类：顺手把展示方式切到「分类」，
  // 否则全部应用还是一片平铺，看起来像开关没生效。
  if (on && S.state.settings.group_by_cat !== true) {
    S.state.settings.group_by_cat = true;
    await api("/api/settings", { method: "POST", body: JSON.stringify({ group_by_cat: true }) });
  }
  if (!on) {
    S.cat = null;
    if (!S.customSec && !S.customCat) S.filter = "all";
  }
  const box = $("#optAutoCat");
  if (box) box.checked = on;
  buildCats();
  paintRailState();
  if (S.mode === "apps") render();
  if (!quiet) toast(on ? "已开启自动分类" : "已关闭自动分类，侧栏改用自建分类", "check", 2600);
}
const railSW = $("#railAutoCat");
if (railSW)
  railSW.addEventListener("click", () => {
    setAutoCat(!autoCatOn());
  });

/* drawer buttons */
$("#dClose").addEventListener("click", closeDrawer);
$("#dLaunch").addEventListener("click", () => S.drawerId && launch(S.drawerId));
$("#dAdmin").addEventListener("click", () => S.drawerId && launch(S.drawerId, false, true));
$("#dReveal").addEventListener("click", () => S.drawerId && reveal(S.drawerId));
$("#dPin").addEventListener("click", () => S.drawerId && togglePin(S.drawerId));
$("#dHide").addEventListener("click", () => S.drawerId && hideApp(S.drawerId));
$("#openData").addEventListener("click", async () => {
  const dir = (S.meta && S.meta.dataDir) || "";
  if (!dir) {
    toast("数据目录暂不可用", "warn", 2200);
    return;
  }
  openInBrowser(dir, true);
});

/* settings —— 独立页面（不再用弹出面板） */
function autoCatOn() {
  return (S.state.settings || {}).auto_cat !== false;
}

/* ---------------- 侧栏排版：版块顺序 ---------------- */
const RAIL_SECTIONS = [
  ["sw", "软件"],
  ["doc", "文档"],
];
const RAIL_DEFAULT = RAIL_SECTIONS.map((x) => x[0]);
const RAIL_NAME = Object.fromEntries(RAIL_SECTIONS);

function railOrder() {
  const raw = ((S.state.settings || {}).rail_order || []).filter((k) => RAIL_NAME[k]);
  const seen = [];
  raw.forEach((k) => {
    if (!seen.includes(k)) seen.push(k);
  });
  RAIL_DEFAULT.forEach((k) => {
    if (!seen.includes(k)) seen.push(k);
  });
  return seen;
}

/* 只重排 DOM，不重绘内容：各 .rail-group 依次挪到总览格（或页脚）前面 */
function applyRailOrder() {
  const rail = $(".rail");
  if (!rail) return;
  /* 锚点必须落在「图片」大栏位或存储空间上：若锚在 rail-space 上，软件/文档两组会被
     插到图片/视频/文件夹之后，顺序颠倒——这三个栏位是 DOM 里排在文档组后面的。 */
  const anchor =
    rail.querySelector(".rail-ov") ||
    rail.querySelector("#railImages") ||
    rail.querySelector(".rail-space") ||
    rail.querySelector(".rail-foot");
  railOrder().forEach((k) => {
    const g = rail.querySelector('.rail-group[data-fold="' + k + '"]');
    if (!g) return;
    if (anchor) rail.insertBefore(g, anchor);
    else rail.appendChild(g);
  });
}

const ORDER_CHEV = {
  up: '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 6.3 5 3.3l3 3" stroke="currentColor" stroke-width="1.15" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  down: '<svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2 3.7 5 6.7l3-3" stroke="currentColor" stroke-width="1.15" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};

function paintOrder() {
  const box = $("#stOrder");
  if (!box) return;
  const order = railOrder();
  box.innerHTML = "";
  order.forEach((k, i) => {
    const row = document.createElement("div");
    row.className = "ord-row";
    row.dataset.sec = k;
    row.innerHTML =
      `<span>${esc(RAIL_NAME[k])}</span>` +
      `<span class="ord-tools">` +
      `<button class="ord-btn" type="button" data-move="-1" title="上移" aria-label="上移"${i === 0 ? " disabled" : ""}>${ORDER_CHEV.up}</button>` +
      `<button class="ord-btn" type="button" data-move="1" title="下移" aria-label="下移"${i === order.length - 1 ? " disabled" : ""}>${ORDER_CHEV.down}</button>` +
      `</span>`;
    box.appendChild(row);
  });
}

async function saveRailOrder(order) {
  S.state.settings.rail_order = order;
  applyRailOrder();
  paintOrder();
  await api("/api/settings", { method: "POST", body: JSON.stringify({ rail_order: order }) });
}

function syncSettingsPage() {
  const st = S.state.settings || {};
  const set = (sel, v) => {
    const el = $(sel);
    if (el) el.checked = !!v;
  };
  set("#optAutoCat", autoCatOn());
  set("#optDense", st.density === "dense");
  set("#optLow", !!st.show_low_value);
  const dir = $("#stDataDir");
  if (dir) dir.textContent = "数据目录 " + ((S.meta && S.meta.dataDir) || "—");
  paintOrder();
  syncScanUI();
  paintIconFix();
  syncLookUI();
  if (!ABOUT.data) loadAbout();
  else paintAbout();
  loadChangelog();
  paintPkg();
  paintAudio();
}

function openSettings() {
  if (S.mode !== "settings") S.settingsBack = { filter: S.filter, cat: S.cat, title: S._title };
  S.mode = "settings";
  S.settingsOpen = true;
  S.query = "";
  const q = $("#q");
  if (q) q.value = "";
  const sbox = $(".search");
  if (sbox) sbox.classList.remove("has-value");
  showSpace(false);
  $("#empty").hidden = true;
  const page = $("#settingsPage");
  if (page) page.hidden = false;
  syncViewVisibility();
  $("#title").textContent = "设置";
  $("#count").textContent = "";
  S._title = "设置";
  S._scrollKey = "settings";
  const main = $(".main");
  if (main) main.scrollTop = 0;
  paintRailState();
  syncSettingsPage();
  deskRefresh(false);
  paintMeta();
}

function closeSettings() {
  const page = $("#settingsPage");
  if (page) page.hidden = true;
  const sort = $("#sortChip");
  if (sort) sort.style.display = "";
  /* 关掉设置页时必须把模式退回去：否则后面任何一次 render 都会按
     S.mode === "settings" 重新把设置页显示出来（标题也会停在「设置」） */
  if (S.mode === "settings") S.mode = "apps";
  document.body.classList.remove("mode-settings");
  /* 网格显隐只由 syncViewVisibility 统一裁决：这里硬写 hidden=false 会把
     从文档页跳转存储页的布局冲掉 */
  syncViewVisibility();
  if (S.settingsOpen) {
    S.settingsOpen = false;
    const back = S.settingsBack || {};
    S._title = back.title || "全部应用";
  }
}

/* 只做白色一版：深色主题整条下线，任何入口都落到 dawn */
function applyTheme(name, persist = true) {
  const theme = "dawn";
  document.body.classList.remove("theme-glass");
  document.querySelectorAll("#themePick .theme-card").forEach((el) => {
    el.classList.toggle("on", el.dataset.theme === theme);
  });
  // 让 Edge 的窗口标题栏跟着主题走，顶部才不会出现一条别的颜色
  const cap = getComputedStyle(document.body).getPropertyValue("--cap").trim() || "#e9f2fc";
  let meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "theme-color";
    document.head.appendChild(meta);
  }
  meta.content = cap;
  S.appliedTheme = theme;
  if (S.state && S.state.settings) S.state.settings.theme = theme;
  // 标题栏也跟着换色：常驻调用，开机/切主题都能对上
  api("/api/window/theme", { method: "POST", body: JSON.stringify({ theme }) });
  if (persist) api("/api/settings", { method: "POST", body: JSON.stringify({ theme }) });
}

/* 顶栏的设置按钮已移除（左下角「设置」是唯一入口） */
const setBtnEl = $("#settingsBtn");
if (setBtnEl)
  setBtnEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openSettings();
  });
const navSettingsEl = $("#navSettings");
if (navSettingsEl) navSettingsEl.addEventListener("click", () => openSettings());
const themePickEl = $("#themePick");
if (themePickEl) themePickEl.addEventListener("click", (e) => {
  const btn = e.target.closest(".theme-card");
  if (btn) applyTheme(btn.dataset.theme);
});
$("#optLow").addEventListener("change", async (e) => {
  S.state.settings.show_low_value = e.target.checked;
  await api("/api/settings", { method: "POST", body: JSON.stringify({ show_low_value: e.target.checked }) });
  render();
  buildCats();
});
$("#optDense").addEventListener("change", async (e) => {
  S.state.settings.density = e.target.checked ? "dense" : "comfy";
  applyDensity();
  await api("/api/settings", { method: "POST", body: JSON.stringify({ density: S.state.settings.density }) });
  syncAdvBar();
});
/* ---------------- 扫描：自动/手动 + 间隔自选 ---------------- */
const SCAN_LABEL = {
  60: "1 分钟",
  300: "5 分钟",
  900: "15 分钟",
  1800: "30 分钟",
  3600: "1 小时",
  21600: "6 小时",
  86400: "每天",
};

function scanInterval() {
  const v = Number((S.state.settings || {}).scan_interval || 900);
  return SCAN_LABEL[v] ? v : 900;
}

function autoScanOn() {
  return (S.state.settings || {}).auto_scan !== false;
}

/* 把设置面板里的扫描区同步成当前状态（打开面板、扫描结束都会调） */
function syncScanUI() {
  const box = $("#optAutoScan");
  if (!box) return;
  const auto = autoScanOn();
  const iv = scanInterval();
  box.checked = auto;
  $("#scanChannels")
    .querySelectorAll(".chip")
    .forEach((el) => {
      el.classList.toggle("on", Number(el.dataset.interval) === iv);
      el.disabled = !auto;
    });
  const stamp = (S.meta && S.meta.scannedAt) || 0;
  const secs = (S.meta && S.meta.scanSeconds) || 0;
  const busy = !!(S.meta && S.meta.scanning);
  $("#scanLast").textContent = busy
    ? "正在扫描本机软件…"
    : (stamp ? `上次 ${relTime(stamp)} · ${secs}s` : "尚未扫描") + (auto ? ` · 每 ${SCAN_LABEL[iv]}` : " · 自动扫描已关");
  $("#optScanNow").disabled = busy;
  $("#optScanNow").textContent = busy ? "扫描中…" : "立即扫描";
}

$("#optAutoScan").addEventListener("change", async (e) => {
  const on = e.target.checked;
  S.state.settings.auto_scan = on;
  syncScanUI();
  await api("/api/settings", { method: "POST", body: JSON.stringify({ auto_scan: on }) });
  toast(on ? `已开启自动扫描 · 每 ${SCAN_LABEL[scanInterval()]}` : "已关闭自动扫描，只在你点击时扫描", "check", 2600);
});

$("#scanChannels").addEventListener("click", async (e) => {
  const chip = e.target.closest(".chip");
  if (!chip || chip.disabled) return;
  const sec = Number(chip.dataset.interval);
  S.state.settings.scan_interval = sec;
  syncScanUI();
  await api("/api/settings", { method: "POST", body: JSON.stringify({ scan_interval: sec }) });
  toast(`自动扫描间隔已设为每 ${SCAN_LABEL[sec]}`, "check", 2200);
});

$("#optScanNow").addEventListener("click", () => {
  $("#optScanNow").disabled = true;
  rescan();
  setTimeout(syncScanUI, 600);
});

/* ---------------- 排版：版块上下移动 ---------------- */
$("#stOrder").addEventListener("click", (e) => {
  const btn = e.target.closest(".ord-btn");
  if (!btn || btn.disabled) return;
  const row = btn.closest(".ord-row");
  const key = row && row.dataset.sec;
  const step = Number(btn.dataset.move);
  const order = railOrder();
  const at = order.indexOf(key);
  const to = at + step;
  if (at < 0 || to < 0 || to >= order.length) return;
  order.splice(to, 0, order.splice(at, 1)[0]);
  saveRailOrder(order);
});

$("#optOrderReset").addEventListener("click", () => {
  saveRailOrder(RAIL_DEFAULT.slice());
  toast("侧栏顺序已恢复默认", "check", 2000);
});

/* ---------------- 外观：界面模式 / 极简色调 / 自定义背景 ---------------- */
const BG_GRADS = {
  aurora: "linear-gradient(135deg, #5b7cfa 0%, #8b5cf6 45%, #22d3ee 100%)",
  sunset: "linear-gradient(135deg, #ff9a5b 0%, #f5557d 55%, #7c4dff 100%)",
  mint: "linear-gradient(135deg, #38d9a9 0%, #63b3ed 60%, #a78bfa 100%)",
};

/* 软件本体只保留「高级」这一套：极简与普通模式已从产品里删掉。
   uiMode() 恒为 advanced —— body 上仍挂着 mode-standard，那是高级的底层皮肤，
   高级的所有差异都叠在它上面，所以这个底层类名不能一起删。 */
function uiMode() {
  return "advanced";
}
function richMode() {
  return true;
}

function toneName() {
  return (S.state.settings || {}).minimal_tone === "black" ? "black" : "light";
}

/* 主题：只保留第一排六套静面材质 */
const STD_THEMES = ["golddark", "goldwhite", "diamond", "jade", "watch", "moon"];
const ADV_THEMES = STD_THEMES.slice();
/* 已无流光皮肤：底色不再自行流动 */
const FLOW_THEMES = [];
/* 深底主题：窗口标题栏与背景遮罩按暗色处理 */
const DARK_THEMES = ["black", "golddark", "moon"];
function stdTheme() {
  const t = (S.state.settings || {}).std_theme;
  return STD_THEMES.includes(t) ? t : "goldwhite";
}

/* 外观落到页面：只切 body 上的类名，颜色和动效全由 mode.css 承担 */
function applyLook() {
  const mode = uiMode();
  const theme = stdTheme();
  const rich = richMode();
  const black = (mode === "minimal" && toneName() === "black") || (rich && DARK_THEMES.includes(theme));
  document.body.classList.toggle("mode-standard", rich);
  document.body.classList.toggle("mode-advanced", mode === "advanced");
  document.body.classList.toggle("flowskin", rich && FLOW_THEMES.includes(theme));
  document.body.classList.toggle("tone-black", mode === "minimal" && toneName() === "black");
  const advBar = $("#advBar");
  if (advBar) advBar.hidden = mode !== "advanced";
  syncAdvBar();
  applyFolds();  STD_THEMES.forEach((t) => document.body.classList.toggle("std-" + t, t === theme));
  applyBackground();
  const cap = getComputedStyle(document.body).getPropertyValue("--cap").trim();
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = cap || (black ? "#0d0f12" : "#ffffff");
  api("/api/window/theme", { method: "POST", body: JSON.stringify({ theme: black ? "glass" : "dawn" }) });
}

/* 背景层：纯色改 --bg；渐变/图片铺在 body::before，并叠一层同色遮罩控制浓淡 */
function applyBackground() {
  const st = S.state.settings || {};
  const kind = st.bg_kind || "none";
  // 变量写在 body 上：body.tone-black / body.mode-standard 自己声明了 --bg，写在 html 上会被它们盖住
  const root = document.body;
  const black =
    document.body.classList.contains("tone-black") ||
    document.body.classList.contains("std-black") ||
    (document.body.classList.contains("mode-advanced") && DARK_THEMES.includes(stdTheme()));
  const dim = clamp(Number(st.bg_dim == null ? 34 : st.bg_dim), 0, 80) / 100;
  const shade = black ? "10, 12, 15" : "255, 255, 255";
  root.style.removeProperty("--bg");
  root.style.removeProperty("--bg-image");
  root.style.removeProperty("--bg-dim-layer");
  root.style.removeProperty("--bg-tint");
  document.body.classList.remove("has-bg");
  document.body.classList.remove("solid-bg");
  if (kind === "solid" && st.bg_color) {
    root.style.setProperty("--bg", st.bg_color);
    root.style.setProperty("--bg-tint", st.bg_color);
    document.body.classList.add("solid-bg");
    return;
  }
  if (kind !== "gradient" && kind !== "image") return;
  const img = kind === "gradient"
    ? BG_GRADS[st.bg_grad] || BG_GRADS.aurora
    : st.bg_image ? 'url("/api/background?v=' + (S.bgStamp || 1) + '")' : "";
  if (!img) return;
  root.style.setProperty("--bg-image", img);
  root.style.setProperty("--bg-dim-layer", "linear-gradient(rgba(" + shade + "," + dim.toFixed(2) + "), rgba(" + shade + "," + dim.toFixed(2) + "))");
  document.body.classList.add("has-bg");
}

async function saveLook(patch) {
  /* 模式切换入口已删掉，这段只是兜底：万一别的路径传来非 advanced，主题退回白烫金 */
  if ("ui_mode" in patch && patch.ui_mode !== "advanced" && ADV_THEMES.includes(stdTheme())) {
    patch.std_theme = "goldwhite";
  }
  Object.assign(S.state.settings, patch);
  if ("ui_mode" in patch) {
    /* 网格/列表切换是「高级」专属控件，换模式时统一回到网格，
       免得普通模式停在一个自己切不回来的列表态 */
    S.view = "grid";
    if (gridEl) gridEl.dataset.view = "grid";
    const sk = $("#skeleton");
    if (sk) sk.dataset.view = "grid";
    $$(".seg-btn[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === "grid"));
  }
  applyLook();
  syncLookUI();
  await api("/api/settings", { method: "POST", body: JSON.stringify(patch) });
}

function syncLookUI() {
  const st = S.state.settings || {};
  const mode = uiMode();
  const rich = richMode();
  const kind = st.bg_kind || "none";
  $$("#optUIMode button").forEach((b) => b.classList.toggle("on", b.dataset.val === mode));
  const minToneRow = $("#minToneRow");
  if (minToneRow) minToneRow.hidden = rich;
  const themeRow = $("#stdThemeRow");
  if (themeRow) themeRow.hidden = !rich;
  $$("#optStdTheme button").forEach((b) => b.classList.toggle("on", b.dataset.val === stdTheme()));
  $$("#optTone button").forEach((b) => {
    b.classList.toggle("on", !rich && b.dataset.val === toneName());
    b.disabled = rich;
  });
  $$("#optBgKind button").forEach((b) => b.classList.toggle("on", b.dataset.val === kind));
  const detail = $("#bgDetail");
  if (detail) detail.hidden = kind === "none";
  const cWrap = $("#bgColors");
  if (cWrap) cWrap.hidden = kind !== "solid";
  const gWrap = $("#bgGrads");
  if (gWrap) gWrap.hidden = kind !== "gradient";
  const pWrap = $("#bgPickRow");
  if (pWrap) pWrap.hidden = kind !== "image";
  $$("#bgColors button").forEach((b) => b.classList.toggle("on", String(st.bg_color || "").toLowerCase() === b.dataset.color));
  $$("#bgGrads button").forEach((b) => b.classList.toggle("on", (st.bg_grad || "aurora") === b.dataset.grad));
  const nameEl = $("#bgFileName");
  if (nameEl) nameEl.textContent = st.bg_image ? "已选择 " + st.bg_image : "尚未选择图片";
  const dimRow = $("#bgDimRow");
  if (dimRow) dimRow.hidden = kind !== "gradient" && kind !== "image";
  const dim = $("#optBgDim");
  if (dim) dim.value = String(clamp(Number(st.bg_dim == null ? 34 : st.bg_dim), 0, 80));
  const dimVal = $("#bgDimVal");
  if (dimVal) dimVal.textContent = (dim ? dim.value : "34") + "%";
}

async function uploadBackground(file) {
  if (!file) return;
  if (file.size > 20 * 1024 * 1024) {
    toast("图片超过 20 MB，请更换体积较小的图片", "warn", 3000);
    return;
  }
  const ext = (file.name.split(".").pop() || "png").toLowerCase();
  const dataUrl = await new Promise((res, rej) => {
    const fr = new FileReader();
    fr.onload = () => res(String(fr.result || ""));
    fr.onerror = () => rej(new Error("read"));
    fr.readAsDataURL(file);
  }).catch(() => "");
  if (!dataUrl) {
    toast("该图片无法读取，请更换图片", "warn", 2800);
    return;
  }
  const res = await api("/api/background", { method: "POST", body: JSON.stringify({ data: dataUrl, ext }) });
  if (!res || !res.ok) {
    toast("背景没有设置成功：" + ((res && res.error) || "未知原因"), "warn", 3000);
    return;
  }
  S.state.settings.bg_image = res.name || "bg.png";
  S.state.settings.bg_kind = "image";
  S.bgStamp = Date.now();
  applyLook();
  syncLookUI();
  toast("背景已应用", "check", 2000);
}

/* 模式切换入口已随极简 / 普通一起删掉：产品里只有高级这一套，不再有可切的按钮 */

/* ---------------- 高级模式：顶部状态条 ---------------- */
function syncDocChips() {
  const pairs = [
    ["#advDocAll", "#c-docs"],
    ["#advDocWord", "#c-doc-word"],
    ["#advDocPpt", "#c-doc-ppt"],
    ["#advDocXls", "#c-doc-excel"],
    ["#advDocPdf", "#c-doc-pdf"],
    ["#advDocTxt", "#c-doc-text"],
  ];
  pairs.forEach(([a, b]) => {
    const s = $(b);
    const d = $(a);
    if (s && d) d.textContent = s.textContent;
  });
  const cur = S.docType || "all";
  $$("#advDocChips .docchip").forEach((c) => c.classList.toggle("on", (c.dataset.docchip || "all") === cur));
  const note = $("#advDocNote");
  if (note) note.textContent = (S.docs || []).length ? "共 " + S.docs.length + " 份" : "尚未扫描";
  const sc = $("#advDocScope b");
  if (sc) {
    const map = { all: "全部文档", word: "Word", ppt: "PPT", excel: "Excel", pdf: "PDF", text: "Text" };
    sc.textContent = map[cur] || "全部文档";
  }
}

function syncAdvBar() {
  const bar = $("#advBar");
  if (!bar) return;
  const adv = uiMode() === "advanced";
  /* 软件区、文档区各有一条横栏：设置页 / 存储页 / 文件浏览 / 媒体页都不占 */
  const nonApps = ["settings", "space", "docs", "folders", "images", "videos", "audio"];
  const isApps = !nonApps.includes(S.mode);
  const isDocs = S.mode === "docs";
  bar.hidden = !(adv && isApps);
  const docBar = $("#advDocBar");
  if (docBar) docBar.hidden = !(adv && isDocs);
  /* 列表列头同理，且必须在这里判掉，否则从列表切到文档页会留一条表头 */
  const head0 = $("#advHead");
  if (head0) head0.hidden = !(adv && (S.view || "grid") === "list" && isApps);
  /* 自动分类开关搬到横栏：状态与侧栏开关同源 */
  const swA = $("#advAutoCat");
  if (swA) {
    swA.classList.toggle("on", autoCatOn());
    swA.setAttribute("aria-checked", autoCatOn() ? "true" : "false");
  }
  const capN = $("#capCatN");
  if (capN) capN.textContent = String(document.querySelectorAll("#catGroup .nav.cat").length);
  /* 分类滑轨：只在「高级 + 软件区」出现，跟在横栏下面 */
  const catRail = $("#advCatRail");
  if (catRail) {
    catRail.hidden = !(adv && isApps);
    if (!catRail.hidden) syncCatRail();
  }
  /* 侧栏「存储空间」栏位右侧写总可用容量 */
  const spaceNum = $("#c-space");
  if (spaceNum) {
    if (!(S.drives || []).length && !S._drivesTried && adv) {
      /* 软件页也要显示可用容量：只在首次缺数据时补拉一次 */
      S._drivesTried = true;
      loadDrives().then(() => syncAdvBar());
    }
    const avail = (S.drives || []).reduce((n, d) => n + (Number(d.free) || 0), 0);
    spaceNum.textContent = avail ? "可用 " + human(avail) : "—";
  }
  if (isDocs) syncDocChips();
  if (bar.hidden) return;
  const st = S.state || {};
  const settings = st.settings || {};
  const showLow = !!settings.show_low_value;
  const hidden = st.hidden || [];
  const base = (S.apps || []).filter((a) => !hidden.includes(a.id) && (showLow || !a.lowValue));
  const main = base.filter((a) => a.section !== "uninstall");
  const put = (sel, v) => {
    const el = $(sel);
    if (el) el.textContent = String(v);
  };
  put("#advAll", main.length);
  /* 滑轨上的「全部」要和横栏同一个口径 */
  const allChip = document.querySelector('#catRailInner .crail-chip[data-crail="all"] em');
  if (allChip) allChip.textContent = String(main.length);
  put("#advPin", (st.pins || []).length);
  put("#advRecent", main.filter((a) => a.last).length);
  put("#advUnins", base.length - main.length);
  const den = densityName();
  $$("#advDensity button").forEach((b) => b.classList.toggle("on", b.dataset.density === den));
  const gb = (settings.group_by_cat && autoCatOn()) ? "cat" : "none";
  $$("#advGroup button").forEach((b) => b.classList.toggle("on", b.dataset.group === gb));
  const view = S.view || "grid";
  $$("#advView button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
  const cur = S.cat || S.customCat || S.customSec ? "" : S.filter || "all";
  $$("#advBar .advstat").forEach((b) => b.classList.toggle("on", !!cur && b.dataset.goto === cur));

  /* 面包屑：当前在看哪一栏，跟着标题走 */
  const scope = $("#advScope");
  if (scope) {
    const b = scope.querySelector("b");
    if (b) b.textContent = ($("#title") || {}).textContent || "全部应用";
    scope.classList.toggle("in-docs", S.mode === "docs");
  }

  /* 列表列头只在「高级 + 列表」时出现（显隐已在函数开头处理） */
}

/* 分类滑轨的点击：分组视图里滚到对应分组，平铺视图里当成筛选 */
const catRailEl = $("#catRailInner");
/* 滚轮落在滑轨上时只让滑轨横滑，不带动整页滚动（否则上面的横栏/滑轨会被顶着走，看着像被压扁） */
if (catRailEl)
  catRailEl.addEventListener(
    "wheel",
    (e) => {
      if (catRailEl.scrollWidth <= catRailEl.clientWidth + 1) return;
      const d = Math.abs(e.deltaY) >= Math.abs(e.deltaX) ? e.deltaY : e.deltaX;
      if (!d) return;
      e.preventDefault();
      catRailEl.scrollLeft += d;
    },
    { passive: false }
  );
if (catRailEl)
  catRailEl.addEventListener("click", (e) => {
    const chip = e.target.closest(".crail-chip");
    if (!chip) return;
    const key = chip.dataset.crail || "";
    if (key === "all") {
      const nav = document.querySelector('.rail .nav[data-filter="all"]');
      if (nav) nav.click();
      if (groupByCat()) {
        const main = $(".main");
        if (main) main.scrollTo({ top: 0, behavior: "smooth" });
      }
      syncAdvBar();
      return;
    }
    const [kind, val] = key.split(/:(.+)/);
    /* 点分类 = 按这个分类筛选（与侧栏分类同一套逻辑），页面直接回顶。
       不再"滚动定位到某一组"：那样会把标题行顶出视口，看着像上面那条被收缩。 */
    const navs = [...document.querySelectorAll(".rail .nav.cat")];
    const nav =
      kind === "ccat" ? navs.find((n) => n.dataset.ccat === val) : navs.find((n) => n.dataset.cat === val);
    if (nav) nav.click();
    const mainEl = $(".main");
    if (mainEl) mainEl.scrollTo({ top: 0, behavior: "auto" });
    syncAdvBar();
  });

/* 横栏上的自动分类开关：与侧栏开关共用 setAutoCat */
const advSwEl = $("#advAutoCat");
if (advSwEl)
  advSwEl.addEventListener("click", (e) => {
    e.preventDefault();
    setAutoCat(!autoCatOn());
  });

/* 文档横栏：六个类型 chip 直接驱动侧栏那组隐藏的 nav，逻辑只维护一份 */
const docChipsEl = $("#advDocChips");
if (docChipsEl) {
  docChipsEl.addEventListener("click", (e) => {
    const b = e.target.closest(".docchip");
    if (!b) return;
    const nav = document.querySelector('.rail .nav[data-doc="' + b.dataset.docchip + '"]');
    if (nav) nav.click();
    syncAdvBar();
  });
}

/* 侧栏「存储空间」：走和顶栏磁盘按钮同一个入口；必须拦住冒泡，
   否则会被 .rail 上的 applyRail 再当普通 nav 处理一遍（会把空间页关掉） */
const railSpaceEl = $("#railSpace");
if (railSpaceEl)
  railSpaceEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openSpaceEntry();
  });

/* 图片 / 视频 / 文件夹三个大栏位：和存储空间一样独立绑定，别被 .rail 的 applyRail 二次处理 */
const railImagesEl = $("#railImages");
if (railImagesEl)
  railImagesEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openMedia("image");
  });
const railVideosEl = $("#railVideos");
if (railVideosEl)
  railVideosEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openMedia("video");
  });
const railFoldersEl = $("#railFolders");
if (railFoldersEl)
  railFoldersEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openFolders();
  });
const railAudioEl = $("#railAudio");
if (railAudioEl)
  railAudioEl.addEventListener("click", (e) => {
    e.stopPropagation();
    openMedia("audio");
  });

if ($("#advBar")) {
  $("#advBar").addEventListener("click", (e) => {
    const stat = e.target.closest(".advstat");
    if (stat) {
      const nav = document.querySelector('.rail .nav[data-filter="' + stat.dataset.goto + '"]');
      if (nav) nav.click();
      syncAdvBar();
      return;
    }
    const grp = e.target.closest("#advGroup button");
    if (grp) {
      const want = grp.dataset.group === "cat";
      if (want && !autoCatOn()) {
        toast("分类分组需先开启自动分类", "info", 2200);
        return;
      }
      if (want !== !!S.state.settings.group_by_cat) {
        S.state.settings.group_by_cat = want;
        api("/api/settings", { method: "POST", body: JSON.stringify({ group_by_cat: want }) });
        render();
      }
      syncAdvBar();
      return;
    }
    const den = e.target.closest("#advDensity button");
    if (den) {
      const v = den.dataset.density;
      if (v !== densityName()) {
        S.state.settings.density = v;
        applyDensity();
        const box = $("#optDense");
        if (box) box.checked = v === "dense";
        api("/api/settings", { method: "POST", body: JSON.stringify({ density: v }) });
      }
      syncAdvBar();
      return;
    }
    const vw = e.target.closest("#advView button");
    if (vw) {
      const seg = document.querySelector('.seg-btn[data-view="' + vw.dataset.view + '"]');
      if (seg) seg.click();
      syncAdvBar();
    }
  });
}

$("#optStdTheme").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || b.dataset.val === stdTheme()) return;
  saveLook({ std_theme: b.dataset.val });
});

/* ---------------- 自动分类 ---------------- */
$("#optAutoCat").addEventListener("change", async (e) => {
  await setAutoCat(e.target.checked);
});

/* ---------------- 数据目录 ---------------- */
$("#optOpenData").addEventListener("click", async () => {
  const dir = (S.meta && S.meta.dataDir) || "";
  if (!dir) {
    toast("数据目录暂不可用", "warn", 2200);
    return;
  }
  openInBrowser(dir, true);
});

$("#optQuit").addEventListener("click", async () => {
  toast("Nova 已退出", "check", 1200);
  await api("/api/shutdown", { method: "POST", body: "{}" });
  setTimeout(() => window.close(), 400);
});

/* ---------------- 桌面快捷方式：统计 / 看清单 / 一键清理 ---------------- */
const deskUI = { items: [], armed: false, timer: 0, busy: false };

function deskPaint(info) {
  deskUI.items = (info && info.items) || [];
  const n = deskUI.items.length;
  const cnt = $("#stDeskCount");
  const note = $("#stDeskNote");
  const cleanBtn = $("#optDeskClean");
  if (cnt) cnt.textContent = n ? n + " 个" : "已清空";
  if (note) {
    note.textContent = n
      ? "只统计 .lnk；桌面上的文件、文件夹和网页链接都不动"
      : "桌面上已经没有 .lnk 快捷方式";
  }
  if (cleanBtn) {
    cleanBtn.disabled = !n || deskUI.busy;
    cleanBtn.classList.toggle("armed", false);
  }
  deskUI.armed = false;
  clearTimeout(deskUI.timer);
  const btnText = document.querySelector("#optDeskClean");
  if (btnText) btnText.textContent = "一键清理";
  const box = $("#stDeskList");
  if (box && !n) box.hidden = true;
  if (box && n) {
    box.innerHTML = deskUI.items
      .map((it) => '<span class="dl-item" title="' + esc(it.path) + '">' + esc(it.name) + "</span>")
      .join("");
  }
}

async function deskRefresh(notify) {
  try {
    const info = await api("/api/desk/scan");
    deskPaint(info);
    if (notify) {
      toast(info.count ? "桌面上有 " + info.count + " 个快捷方式" : "桌面暂无快捷方式", "check", 2400);
    }
    return info;
  } catch (e) {
    if (notify) toast("读取桌面失败", "warn", 2400);
    return null;
  }
}

function deskDisarm() {
  const btn = $("#optDeskClean");
  deskUI.armed = false;
  clearTimeout(deskUI.timer);
  if (btn) {
    btn.classList.remove("armed");
    btn.textContent = "一键清理";
  }
}

$("#optDeskScan").addEventListener("click", () => deskRefresh(true));

$("#optDeskList").addEventListener("click", () => {
  const box = $("#stDeskList");
  if (!box) return;
  if (!deskUI.items.length) {
    toast("桌面暂无快捷方式", "check", 2000);
    return;
  }
  box.hidden = !box.hidden;
});

$("#optDeskClean").addEventListener("click", async () => {
  const btn = $("#optDeskClean");
  if (!btn || deskUI.busy || !deskUI.items.length) return;
  /* 第一次点只是上膛，第二次点才真清：桌面快捷方式毕竟在用户眼皮底下 */
  if (!deskUI.armed) {
    deskUI.armed = true;
    btn.classList.add("armed");
    btn.textContent = "确认清理 " + deskUI.items.length + " 个？";
    clearTimeout(deskUI.timer);
    deskUI.timer = setTimeout(deskDisarm, 4000);
    return;
  }
  deskDisarm();
  deskUI.busy = true;
  btn.disabled = true;
  try {
    const res = await api("/api/desk/clean", { method: "POST", body: "{}" });
    deskPaint(res);
    if (res && res.removed) {
      toast("已清理 " + res.removed + " 个快捷方式，均已移入回收站", "check", 3200);
    } else if (res && res.failed && res.failed.length) {
      toast("有 " + res.failed.length + " 个未能清理（文件可能正被占用）", "warn", 3600);
    } else {
      toast("桌面暂无可清理的快捷方式", "check", 2200);
    }
  } catch (e) {
    toast("清理失败，请稍后重试", "warn", 2800);
  } finally {
    deskUI.busy = false;
    if (btn) btn.disabled = !deskUI.items.length;
  }
});

/* ---------------- PowerShell：只有状态栏这一条输入，输出就地弹在它上方 ---------------- */
const termPanel = $("#sbTermOut");
const termLog = $("#termLog");
const termHist = { list: [], idx: -1, busy: false };

function termOpen(on) {
  if (!termPanel) return;
  termPanel.classList.toggle("off", !on);
  document.body.classList.toggle("term-on", !!on);
  const input = $("#sbTerm");
  if (on) {
    setTimeout(() => input && input.focus(), 40);
    if (termLog) termLog.scrollTop = termLog.scrollHeight;
  } else if (input) {
    input.blur();
  }
}

function termPrint(html, cls) {
  if (!termLog) return;
  const tip = termLog.querySelector(".term-tip");
  if (tip) tip.remove();
  const row = document.createElement("div");
  row.className = "term-line" + (cls ? " " + cls : "");
  row.innerHTML = html;
  termLog.appendChild(row);
  termLog.scrollTop = termLog.scrollHeight;
}

function termEsc(s) {
  return String(s == null ? "" : s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
}

async function termRun(cmd) {
  const text = (cmd || "").trim();
  if (!text || termHist.busy) return;
  termHist.busy = true;
  termHist.list.push(text);
  termHist.idx = termHist.list.length;
  termOpen(true);
  termPrint(
    `<span class="term-echo">PS&gt; ${termEsc(text)}</span><span class="term-pending">执行中…</span>`
  );
  const row = termLog.lastElementChild;
  const res = await api("/api/shell", { method: "POST", body: JSON.stringify({ cmd: text, timeout: 120 }) });
  termHist.busy = false;
  if (row) row.remove();
  const out = res && res.out ? `<pre>${termEsc(res.out)}</pre>` : "";
  const err = res && res.err ? `<pre class="term-err">${termEsc(res.err)}</pre>` : "";
  const meta = res && res.error
    ? `<span class="term-warn">${termEsc(res.error)}</span>`
    : `<span class="term-meta">${res && res.rc === 0 ? "完成" : "退出码 " + (res && res.rc)} · ${res && res.ms} ms</span>`;
  termPrint(`<span class="term-echo">PS&gt; ${termEsc(text)}</span>${out}${err}${meta}`);
}

if (termPanel) {
  const sbtClose = $("#sbtClose");
  if (sbtClose) sbtClose.addEventListener("click", () => termOpen(false));

  const sbForm = $("#sbTermForm");
  const sbInput = $("#sbTerm");
  const sbOpenBtn = $("#sbTermOpen");
  /* 命令条默认收起，只留一个 >_ 小按钮；点开后输入，回车就跑 */
  function sbTermShow(on) {
    if (!sbForm) return;
    sbForm.classList.toggle("off", !on);
    if (sbOpenBtn) sbOpenBtn.style.display = on ? "none" : "";
    if (on) {
      sbForm.classList.remove("in");
      void sbForm.offsetWidth;
      sbForm.classList.add("in");
      setTimeout(() => sbInput && sbInput.focus(), 20);
    } else if (sbInput) {
      sbInput.value = "";
      sbInput.blur();
    }
  }
  if (sbOpenBtn) sbOpenBtn.addEventListener("click", () => sbTermShow(true));
  if (sbForm && sbInput) {
    sbForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = sbInput.value.trim();
      if (!v) {
        termOpen(document.body.classList.contains("term-on") ? false : true);
        return;
      }
      sbInput.value = "";
      termRun(v);
      setTimeout(() => {
        if (sbForm.classList.contains("off")) sbTermShow(true);
        else sbInput.focus();
      }, 30);
    });
    /* 失焦且没输入内容时自动收回成 >_ 小按钮 */
    sbInput.addEventListener("blur", () => {
      if (!sbInput.value.trim()) sbTermShow(false);
    });
    sbInput.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        termOpen(false);
      } else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        e.preventDefault();
        if (!termHist.list.length) return;
        if (e.key === "ArrowUp") {
          termHist.idx = Math.max(0, (termHist.idx < 0 ? termHist.list.length : termHist.idx) - 1);
        } else {
          termHist.idx = Math.min(termHist.list.length, termHist.idx + 1);
        }
        sbInput.value = termHist.list[termHist.idx] || "";
      }
    });
  }
  /* Ctrl + ` ：展开/收起命令条（只在前端有这条的高级模式里生效） */
  document.addEventListener("keydown", (e) => {
    if (e.key === "`" && e.ctrlKey) {
      if (!document.body.classList.contains("mode-advanced")) return;
      e.preventDefault();
      const off = sbForm && sbForm.classList.contains("off");
      if (off) sbTermShow(true);
      else {
        sbTermShow(false);
        termOpen(false);
      }
    }
  });
}

/* ---------------- 关于、更新与高级版 ---------------- */
const ABOUT = { data: null, pkg: null };

function fmtSize(n) {
  const v = Number(n) || 0;
  if (v >= 1024 * 1024 * 1024) return (v / 1073741824).toFixed(1) + " GB";
  if (v >= 1024 * 1024) return Math.round(v / 1048576) + " MB";
  if (v >= 1024) return Math.round(v / 1024) + " KB";
  return v + " B";
}

function paintAbout() {
  const a = ABOUT.data || {};
  const ver = $("#stVersion");
  if (ver) ver.textContent = a.version ? "v" + a.version : "—";
  const build = $("#stBuild");
  if (build) build.textContent = "构建时间 " + (a.build || "—");
  const dir = $("#stAppDir");
  if (dir) {
    dir.textContent = a.app_dir || "—";
    dir.title = a.app_dir || "";
  }
}

async function loadAbout() {
  const a = await api("/api/about");
  if (a && !a.error) {
    ABOUT.data = a;
    paintAbout();
  }
}

async function paintAudio() {
  const dev = $("#stAudioDev");
  const vol = $("#stAudioVol");
  if (!dev) return;
  try {
    const s = await api("/api/audio/status");
    if (!s || s.ok === false) {
      dev.textContent = "读取失败";
      if (vol) vol.textContent = "—";
      return;
    }
    const ep = s.endpoint || {};
    dev.textContent = s.device || "默认输出设备";
    if (vol) {
      const pct = Math.round((ep.volume || 0) * 100);
      vol.textContent = ep.mute ? "静音" : pct + "%";
      vol.classList.toggle("st-warn", !!ep.mute || pct < 30);
      vol.title = ep.mute ? "系统把输出设备静音了" : "系统主音量 " + pct + "%";
    }
  } catch (e) {
    dev.textContent = "读取失败";
  }
}

async function fixAudio(btn) {
  if (btn) btn.disabled = true;
  try {
    const r = await api("/api/audio/heal", { method: "POST", body: "{}" });
    const n = (r && r.healed) ? r.healed.length : 0;
    toast(n ? "已把 " + n + " 个被静音的播放恢复" : "没有发现被静音的播放", n ? "check" : "bolt", 2600);
  } catch (e) {
    toast("修复失败", "warn", 2400);
  } finally {
    if (btn) btn.disabled = false;
    paintAudio();
  }
}

function paintPkg() {
  const name = $("#stUpdName");
  const note = $("#stUpdNote");
  const btn = $("#optUpdApply");
  const p = ABOUT.pkg;
  if (!p) {
    if (name) name.textContent = "未选择更新包";
    if (btn) btn.disabled = true;
    return;
  }
  if (!p.ok) {
    if (name) name.textContent = "该文件不可用";
    if (note) note.textContent = p.error || "更新包校验未通过";
    if (btn) btn.disabled = true;
    return;
  }
  const base = p.path.split(/[\\/]/).pop();
  if (name) {
    name.textContent = base;
    name.title = p.path;
  }
  const rel = p.newer ? "高于当前版本" : p.same ? "与当前版本相同" : "低于当前版本";
  if (note) {
    note.textContent =
      `版本 v${p.version}（${rel}，${fmtSize(p.size)}）` + (p.notes ? " · " + p.notes : "") +
      (p.newer ? "。点击「安装并重启」后程序将替换文件并自动重启。" : "。仍可安装，但可能回退功能。");
  }
  if (btn) btn.disabled = false;
}

$("#optOpenAppDir").addEventListener("click", async () => {
  const dir = (ABOUT.data && ABOUT.data.app_dir) || "";
  if (!dir) return;
  openInBrowser(dir, true);
});

$("#optAudioFix").addEventListener("click", () => fixAudio($("#optAudioFix")));

$("#optUpdPick").addEventListener("click", async () => {
  const btn = $("#optUpdPick");
  btn.disabled = true;
  btn.textContent = "选择中…";
  try {
    const res = await api("/api/update/pick", { method: "POST", body: "{}" });
    if (res && res.ok) {
      ABOUT.pkg = res.inspect || null;
      if (!ABOUT.pkg) {
        ABOUT.pkg = { ok: false, error: "无法读取更新包信息" };
      }
      paintPkg();
    } else if (res && !res.cancelled) {
      toast((res && res.error) || "无法打开文件对话框", "warn", 2600);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "选择更新包";
  }
});

$("#optUpdApply").addEventListener("click", async () => {
  const p = ABOUT.pkg;
  if (!p || !p.ok) return;
  const btn = $("#optUpdApply");
  btn.disabled = true;
  btn.textContent = "安装中…";
  const res = await api("/api/update/apply", {
    method: "POST",
    body: JSON.stringify({ path: p.path }),
  });
  if (!res || !res.ok) {
    toast((res && res.error) || "更新未能开始", "warn", 3200);
    btn.disabled = false;
    btn.textContent = "安装并重启";
    return;
  }
  toast(`正在安装 v${res.version}，程序将自动重启`, "check", 4000);
  const note = $("#stUpdNote");
  if (note) note.textContent = "文件替换完成后 Nova 会自动重新启动，请勿手动打开其它实例。";
});

/* 在线更新：问一次发布页，有新版本就直接把包下下来走同一套安装流程 */
const UPD = { online: null };

async function loadChangelog() {
  const box = $("#stChangelog");
  if (!box) return;
  try {
    const r = await api("/api/changelog");
    const rel = (r && r.releases) || [];
    box.innerHTML = rel
      .map((v) => {
        /* 中英各存一份，靠 body.lang-en 显示其中一份，切语言不用重新取数据 */
        const zh = (v.items || []).map((t) => `<li>${esc(t)}</li>`).join("");
        const en = (v.items_en || []).map((t) => `<li>${esc(t)}</li>`).join("");
        return `<div class="st-log-rel">
          <div class="st-log-head"><b>v${esc(v.version || "")}</b><span>${esc(v.date || "")}</span></div>
          <ul class="st-log-zh">${zh}</ul>
          ${en ? `<ul class="st-log-en">${en}</ul>` : ""}
        </div>`;
      })
      .join("");
  } catch (e) {
    box.textContent = "更新日志读取失败";
  }
}

function stampTime(ts) {
  const n = Number(ts) || 0;
  if (!n) return "—";
  const d = new Date(n * 1000);
  const p = (x) => String(x).padStart(2, "0");
  return `${d.getMonth() + 1}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

async function checkUpdate(manual = true) {
  const btn = $("#optUpdCheck");
  const name = $("#stUpdOnline");
  const note = $("#stUpdOnlineNote");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "检查中…";
  }
  if (name) name.textContent = "正在连接发布页…";
  let r = null;
  try {
    r = await api("/api/update/check", {
      method: "POST",
      body: JSON.stringify({ force: !!manual }),
    });
  } catch (e) {
    r = null;
  }
  if (btn) {
    btn.disabled = false;
    btn.textContent = "检查更新";
  }
  if (!r || r.ok === false) {
    if (name) name.textContent = "没有检查成功";
    if (note) note.textContent = (r && r.error) || "连不上更新服务，稍后再试";
    return;
  }
  UPD.online = r;
  const hasPkg = !!(r.asset && r.asset.url);
  if (name) name.textContent = r.newer ? `发现新版本 v${r.latest}` : `已是最新版本 v${r.current}`;
  if (note) {
    note.textContent = r.newer
      ? hasPkg
        ? `安装包 ${r.asset.name} · ${fmtSize(r.asset.size)}。点「下载并安装」会替换文件并自动重启。`
        : "发布页上的这个版本还没有上传安装包，可以先用下面的离线更新包。"
      : `上次检查 ${stampTime(r.checked_at)}${r.cached ? "（缓存）" : ""}`;
  }
  const dl = $("#optUpdOnline");
  if (dl) dl.disabled = !(r.newer && hasPkg);
  if (r.newer && !hasPkg) toast("有新版本，但发布页还没挂安装包", "warn", 3200);
}

$("#optUpdCheck").addEventListener("click", () => checkUpdate(true));

$("#optUpdOnline").addEventListener("click", async () => {
  const r = UPD.online;
  if (!r || !r.asset || !r.asset.url) return;
  const btn = $("#optUpdOnline");
  const note = $("#stUpdOnlineNote");
  btn.disabled = true;
  btn.textContent = "下载中…";
  if (note) note.textContent = "正在下载安装包，完成后程序会自动重启，期间请不要关闭它。";
  const res = await api("/api/update/fetch", {
    method: "POST",
    body: JSON.stringify({ url: r.asset.url }),
  });
  if (!res || !res.ok) {
    toast((res && res.error) || "下载或安装失败", "warn", 3600);
    if (note) note.textContent = (res && res.error) || "下载或安装失败";
    btn.disabled = false;
    btn.textContent = "下载并安装";
    return;
  }
  toast(`正在安装 v${res.version}，程序将自动重启`, "check", 4000);
  if (note) note.textContent = "文件替换完成后 Nova 会自动重新启动，请勿手动打开其它实例。";
});

/* ---------------- 图标修复 ---------------- */
function paintIconFix() {
  const info = $("#iconFixInfo");
  const btn = $("#optFixIcons");
  const all = $("#optFixAll");
  if (!info || !btn) return;
  const rep = (S.meta && S.meta.iconRepair) || {};
  const n = (S.meta && S.meta.iconsToFix) || 0;
  if (rep.running) {
    info.textContent = `正在修复 ${rep.done || 0}/${rep.total || 0}…`;
    btn.disabled = true;
    btn.textContent = "修复中…";
    if (all) all.disabled = true;
    return;
  }
  btn.disabled = false;
  btn.textContent = "修复图标";
  if (all) all.disabled = false;
  if (rep.fixed) info.textContent = `上次修复 ${rep.fixed} 个` + (n ? ` · 仍有 ${n} 个待修复` : "");
  else info.textContent = n ? `${n} 个图标是字母兜底` : "图标全部正常";
}

async function startIconRepair(payload, busyText) {
  const res = await api("/api/icons/repair", { method: "POST", body: JSON.stringify(payload) });
  if (!res.ok) {
    toast(res.reason === "running" ? "修复任务已经在跑了" : "没有需要修复的图标", "check", 2400);
    return;
  }
  if (!res.total) {
    toast("没有需要修复的图标", "check", 2400);
    paintIconFix();
    return;
  }
  toast(busyText(res.total), "refresh", 2600);
  S.meta.iconRepair = res.state || { running: true, done: 0, total: res.total, fixed: 0 };
  paintIconFix();
}

$("#optFixIcons").addEventListener("click", () =>
  startIconRepair({}, (n) => `开始修复 ${n} 个图标，稍等…`)
);

$("#optFixAll").addEventListener("click", () =>
  startIconRepair({ all: true }, (n) => `重新提取全部 ${n} 个图标，约 1 分钟，期间可以照常用`)
);

/* ---------------- 自定义分区 / 分类 ---------------- */
const cmPop = $("#cmPop");

function applyCustom(custom) {
  if (custom) S.state.custom = custom;
  cmRender();
  buildCustom();
  buildCats();
  paintRailState();
  render();
}

async function setAppCats(appId, cats) {
  const res = await api("/api/app/cats", { method: "POST", body: JSON.stringify({ id: appId, cats }) });
  if (res.ok) {
    S.state.custom = res.custom || S.state.custom;
    buildCustom();
    paintRailState();
  }
  return res;
}

function cmRender() {
  const body = $("#cmBody");
  if (!body) return;
  const cm = customData();
  const cats = cm.cats || [];
  if (!cats.length) {
    body.innerHTML = '<div class="cm-empty">尚未建立分类。可在侧栏点击「新建分类」添加，或使用下方按钮。</div>';
  } else {
    body.innerHTML =
      '<div class="cm-cats">' +
      cats
        .map(
          (c) =>
            `<span class="cm-chip"><span>${esc(c.name)}</span><button type="button" class="cm-x" data-cat-del="${c.id}" title="删除分类">×</button></span>`
        )
        .join("") +
      "</div>";
  }
  const add = document.createElement("button");
  add.type = "button";
  add.className = "cm-addcat";
  add.textContent = "＋ 新建分类";
  add.addEventListener("click", () => {
    cmPop.hidden = true;
    const row = $("#catNewRow");
    const inp = $("#catNew");
    if (row && inp) {
      row.hidden = false;
      inp.value = "";
      inp.focus();
    }
  });
  body.appendChild(add);
}

function openCustomManager() {
  cmRender();
  cmPop.hidden = false;
  const inp = $("#cmNewSec");
  if (inp) setTimeout(() => inp.focus(), 40);
}

$("#optManageCustom").addEventListener("click", (e) => {
  e.stopPropagation();
  openCustomManager();
});
$("#cmClose").addEventListener("click", () => {
  cmPop.hidden = true;
  S.pendingAssign = null;
});

$("#cmAddSec").addEventListener("click", async () => {
  const inp = $("#cmNewSec");
  const name = (inp.value || "").trim();
  if (!name) {
    inp.focus();
    return;
  }
  const res = await api("/api/custom/section", { method: "POST", body: JSON.stringify({ name }) });
  if (res.ok) {
    inp.value = "";
    applyCustom(res.custom);
    toast(`已新建分区「${name}」`, "check", 2400);
  }
});
$("#cmNewSec").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#cmAddSec").click();
});

cmPop.addEventListener("click", async (e) => {
  const addCat = e.target.closest("[data-cat-add]");
  if (addCat) {
    const sid = addCat.dataset.catAdd;
    const wrap = addCat.parentElement;
    const input = document.createElement("input");
    input.className = "cm-newcat";
    input.placeholder = "分类名";
    input.maxLength = 20;
    wrap.replaceChild(input, addCat);
    input.focus();
    const commit = async () => {
      const name = (input.value || "").trim();
      if (!name) {
        cmRender();
        return;
      }
      const res = await api("/api/custom/cat", { method: "POST", body: JSON.stringify({ sid, name }) });
      if (res.ok) {
        applyCustom(res.custom);
        if (S.pendingAssign && res.id) {
          const appId = S.pendingAssign;
          const cur = ((customData().links || {})[appId] || []).slice();
          cur.push(res.id);
          await setAppCats(appId, cur);
          S.pendingAssign = null;
          applyCustom();
          toast("已新建分类并归入", "check", 2600);
        }
      }
    };
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") commit();
      if (ev.key === "Escape") cmRender();
    });
    input.addEventListener("blur", () => setTimeout(commit, 120));
    return;
  }

  const delCat = e.target.closest("[data-cat-del]");
  if (delCat) {
    if (delCat.dataset.armed !== "1") {
      delCat.dataset.armed = "1";
      delCat.classList.add("armed");
      return;
    }
    const res = await api("/api/custom/cat", {
      method: "POST",
      body: JSON.stringify({ id: delCat.dataset.catDel, delete: true }),
    });
    if (res.ok) applyCustom(res.custom);
    return;
  }

  const delSec = e.target.closest("[data-sec-del]");
  if (delSec) {
    if (delSec.dataset.armed !== "1") {
      delSec.dataset.armed = "1";
      delSec.textContent = "确认删除？";
      delSec.classList.add("danger");
      return;
    }
    const res = await api("/api/custom/section", {
      method: "POST",
      body: JSON.stringify({ id: delSec.dataset.secDel, delete: true }),
    });
    if (res.ok) {
      applyCustom(res.custom);
      if (!(customData().sections || []).some((s) => s.id === S.customSec)) {
        S.customSec = null;
        S.customCat = null;
        render();
      }
    }
  }
});

cmPop.addEventListener("change", async (e) => {
  const inp = e.target.closest("[data-sec-name]");
  if (!inp) return;
  const res = await api("/api/custom/section", {
    method: "POST",
    body: JSON.stringify({ id: inp.dataset.secName, name: inp.value }),
  });
  if (res.ok) applyCustom(res.custom);
});

const addSectionBtn = $("#addSection");
if (addSectionBtn) addSectionBtn.addEventListener("click", () => openCustomManager());

/* 侧栏内联新建分类：不依赖分区概念，首次使用时自动建一个容器分区 */
async function ensureCatSection() {
  const cm = customData();
  const sec = (cm.sections || [])[0];
  if (sec) return sec.id;
  const res = await api("/api/custom/section", {
    method: "POST",
    body: JSON.stringify({ name: "我的分类" }),
  });
  if (res && res.ok) {
    S.state.custom = res.custom || S.state.custom;
    return res.id || "";
  }
  return "";
}

const catNewRow = $("#catNewRow");
const catNewInput = $("#catNew");
if ($("#addCatBtn") && catNewRow && catNewInput) {
  $("#addCatBtn").addEventListener("click", () => {
    catNewRow.hidden = false;
    catNewInput.value = "";
    catNewInput.focus();
  });
  catNewInput.addEventListener("keydown", async (e) => {
    if (e.key === "Escape") {
      catNewRow.hidden = true;
      catNewInput.value = "";
      return;
    }
    if (e.key !== "Enter") return;
    const name = catNewInput.value.trim();
    if (!name) {
      catNewRow.hidden = true;
      return;
    }
    const sid = await ensureCatSection();
    if (!sid) {
      toast("分类创建失败", "alert", 2400);
      return;
    }
    const res = await api("/api/custom/cat", {
      method: "POST",
      body: JSON.stringify({ sid, name }),
    });
    if (res && res.ok) {
      catNewInput.value = "";
      catNewRow.hidden = true;
      applyCustom(res.custom);
      toast(`已新建分类「${name}」`, "check", 2000);
    } else {
      toast("分类创建失败", "alert", 2400);
    }
  });
  catNewInput.addEventListener("blur", () => {
    if (!catNewInput.value.trim()) catNewRow.hidden = true;
  });
}

/* global dismiss */
document.addEventListener("click", (e) => {
  if (!e.target.closest("#menu")) $("#menu").hidden = true;
  if (!e.target.closest("#cmPop") && !e.target.closest("#optManageCustom") && !e.target.closest("#addSection"))
    cmPop.hidden = true;
});
document.addEventListener("contextmenu", (e) => {
  if (!e.target.closest(".tile")) e.preventDefault();
});

/* ------------------------------------------------------------------ keyboard */
function columns() {
  if (S.view === "list") return 1;
  const st = getComputedStyle(gridEl);
  return st.gridTemplateColumns.split(" ").filter(Boolean).length || 1;
}

document.addEventListener("keydown", (e) => {
  const ae = document.activeElement;
  const inBox = !!ae && (ae.id === "sbTerm" || ae.id === "termCmd");
  const typing = ae === qEl || (!!ae && (ae.tagName === "INPUT" || ae.tagName === "TEXTAREA"));
  /* Ctrl+K 归命令面板（nova3.js 里那套能搜到软件、页面和命令），
     这里不再抢同一个键，否则两处都动手，搜索框刚亮起焦点就被面板拿走。
     本页自己的搜索框用「/」。 */
  if (inBox) return; // 命令输入框自己处理按键，别被网格的快捷键截走
  /* 图片查看器开着的时候，键盘只服务它：Esc 关、左右翻、0 适应、1 原图 */
  if (!$("#iv").hidden) {
    if (e.key === "Escape") return ivClose();
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      return ivStep(-1);
    }
    if (e.key === "ArrowRight") {
      e.preventDefault();
      return ivStep(1);
    }
    if (e.key === "0") return $("#ivFit").click();
    if (e.key === "1") return $("#ivOne").click();
    if (e.key === "+" || e.key === "=") return ivZoom(1.25);
    if (e.key === "-") return ivZoom(0.8);
    if (e.key !== "Tab") return;
  }
  if (e.key === "/" && !typing) {
    e.preventDefault();
    qEl.focus();
    return;
  }
  if (e.key === "Escape") {
    if (!$("#menu").hidden) return ($("#menu").hidden = true);
    if (S.mode === "settings") {
      const back = S.settingsBack || { filter: "all" };
      S.filter = back.filter || "all";
      S.cat = back.cat || null;
      S.mode = "apps";
      closeSettings();
      paintRailState();
      render();
      return;
    }
    if (S.drawerId) return closeDrawer();
    if (qEl.value) {
      qEl.value = "";
      S.query = "";
      $(".search").classList.remove("has-value");
      render();
      return;
    }
  }
  if (e.key === "Enter") {
    const item = S.rendered[S.focused];
    if (item) {
      e.preventDefault();
      if (S.mode === "docs") openDoc(item.id);
      else if (S.mode === "folders") fsOpenNode(item.path, item.kind || "dir");
      else launch(item.id);
    }
    return;
  }

  const arrows = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] };
  if (arrows[e.key] && (typing || !typing)) {
    if (typing && (e.key === "ArrowLeft" || e.key === "ArrowRight")) return; // caret movement
    if (!typing) e.preventDefault();
    document.body.classList.add("kbd"); // 只有真的在用键盘，才显示焦点框
    const [dx, dy] = arrows[e.key];
    const cols = columns();
    let next = S.focused;
    if (dx) next += dx;
    else next += dy * cols;
    if (e.key === "ArrowDown" && typing) {
      e.preventDefault();
      next = 0;
    }
    S.focused = clamp(next, 0, Math.max(0, S.rendered.length - 1));
    syncFocus();
    const app = S.rendered[S.focused];
    if (app && S.drawerId) openDrawer(app.id);
  }
});

/* ------------------------------------------------------------------ boot / polling */
function paintMeta() {
  const m = S.meta;
  const scanning = m.scanning;
  const dot = $("#syncDot");
  dot.className = "dot" + (m.error ? " err" : scanning ? " busy" : "");
  $("#syncLabel").textContent = m.error ? "同步异常" : scanning ? "正在扫描…" : "自动同步中";
  $("#syncMeta").textContent = m.scannedAt
    ? `${m.total} 个应用 · ${new Date(m.scannedAt * 1000).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })} 更新`
    : "首次扫描进行中";
  $("#sbIndex").textContent = `已索引 ${m.total} 个应用 · 可见 ${m.visible}` + (m.uninstall ? ` · 卸载器 ${m.uninstall}` : "");
  $("#sbScan").textContent = m.scanning
    ? "正在扫描本机软件…"
    : m.scannedAt
    ? `上次扫描 ${relTime(m.scannedAt)} · 耗时 ${m.scanSeconds}s`
    : "尚未扫描";
  $("#progress").hidden = !scanning && !(S.mode === "docs" && S.docMeta.scanning);
  if (S.mode === "docs") {
    const dm = S.docMeta;
    $("#sbIndex").textContent = `文档 ${dm.count || 0} 个` + (dm.roots && dm.roots.length ? ` · ${dm.roots.length} 个位置` : "");
    $("#sbScan").textContent = dm.scanning
      ? "正在整理文档…"
      : dm.scannedAt
      ? `上次整理 ${relTime(dm.scannedAt)} · 耗时 ${dm.seconds}s`
      : "尚未整理文档";
  }
  if (S.mode === "space") {
    const letter = driveOf(S.space.path);
    const d = (S.drives || []).find((x) => x.letter === letter);
    const sc = S.space.scan;
    if (!letter) {
      $("#sbIndex").textContent = "磁盘概览" + ((S.drives || []).length ? ` · ${S.drives.length} 个磁盘` : "");
      $("#sbScan").textContent = "选择磁盘后可查看占用";
    } else {
      $("#sbIndex").textContent = d
        ? `${letter}: ${d.label || "本地磁盘"} · 已用 ${human(d.used)} / ${human(d.total)} · 可用 ${human(d.free)}`
        : `${letter}: 本地磁盘`;
      $("#sbScan").textContent =
        sc && sc.state === "scanning"
          ? `正在读取 ${letter}: · ${Math.round(sc.pct || 0)}%`
          : S.space.fast
          ? `目录表已就绪 · ${S.space.items.length} 项 · 点「扫描 ${letter} 盘」可重新读取`
          : S.space.items.length
          ? `${S.space.items.length} 项 · 未使用极速模式`
          : "尚未读取目录表";
    }
  }
  if (S.mode === "settings") {
    $("#sbIndex").textContent = "设置 · 改动立即生效，仅保存在本机";
    $("#sbScan").textContent =
      (autoScanOn() ? `自动扫描每 ${SCAN_LABEL[scanInterval()]}` : "自动扫描已关闭") +
      " · " +
      (autoCatOn() ? "自动分类已开启" : "自动分类已关闭");
  }
  if (S.mode !== "space" && S.mode !== "settings") $("#count").textContent = S.rendered.length;
  paintScanButton();
  paintIconFix();
}

async function refresh(withRender = true) {
  const data = await api("/api/bootstrap");
  S.apps = data.apps;
  S.meta = data.meta;
  S.state = data.state;
  if (!S.booted) {
    S.booted = true;
    $("#skeleton").hidden = true;
    applyDensity();
    applyTheme(S.state.settings.theme || "dawn", false);
    applyLook();
    // 首屏动画跑完就关掉，之后重绘不再做透明度动画（避免窗口被遮挡时停在半透明）
    setTimeout(() => document.body.classList.add("anim-off"), 900);
    // 侧栏图片/视频/文件夹三个大栏位的数字：静默取一次（不切页、不渲染），只把数字填上
    setTimeout(() => {
      loadMedia("image");
      loadMedia("video");
      loadMedia("audio");
      loadFolders();
    }, 1400);
  }
  buildCats();
  buildCustom();
  applyRailOrder();
  if (withRender) render();
  paintMeta();
  updateCounts();
  reportEvents();
  // 设置里换了主题，其它窗口/自动刷新也跟着换
  const t = (S.state.settings && S.state.settings.theme) || "dawn";
  if (S.appliedTheme && S.appliedTheme !== t) applyTheme(t, false);
}

function reportEvents() {
  const events = (S.state.events || []).filter((e) => e.kind === "healed" || e.kind === "moved");
  if (!events.length) return;
  const fresh = events.filter((e) => e.ts * 1000 > (S.lastEventSeen || 0));
  if (!fresh.length) return;
  S.lastEventSeen = Date.now();
  fresh.slice(0, 2).forEach((e) => {
    const to = (e.new || "").split("\\").slice(-2).join("\\");
    toast(`${e.name} 启动路径已自动更新 → ${to}`, "bolt", 6000);
  });
}

setInterval(async () => {
  if (document.hidden) return;
  try {
    const m = await api("/api/meta");
    const changed = m.meta.revision !== S.meta.revision;
    const scanningChanged = m.meta.scanning !== S.meta.scanning;
    if (changed || scanningChanged) {
      const keepFocus = S.focused;
      await refresh(true);
      S.focused = clamp(keepFocus, 0, Math.max(0, S.rendered.length - 1));
      syncFocus();
    } else {
      S.meta = m.meta;
      paintMeta();
    }
    if (S.mode === "settings") { syncSettingsPage(); }
    // 文档库正在后台整理时，每轮顺手取一次进度（只在小 JSON 上做，代价可忽略）
    if (S.mode === "docs" && S.docMeta.scanning) await loadDocs(true);
  } catch (err) {
    /* server restarting */
  }
}, 5000);

/* image fallback */
document.addEventListener(
  "error",
  (e) => {
    const t = e.target;
    if (t.tagName === "IMG" && t.classList.contains("tile-icon")) {
      t.style.visibility = "hidden";
    }
  },
  true
);

refresh(true).then(() => {
  setTimeout(() => qEl.focus(), 260);
  // 侧栏「文档」的计数走缓存，开机不触发任何磁盘扫描
  api("/api/docs?meta=1")
    .then((d) => {
      if (d && d.meta) {
        S.docMeta = d.meta;
        paintDocCounts();
      }
    })
    .catch(() => {});
  // 磁盘列表只读盘符和容量，几毫秒的事，不扫任何目录
  loadDrives();
  const spRe = $("#spRescan");
  if (spRe)
    spRe.addEventListener("click", async () => {
      if (!S.space.path) return;
      const letter = driveOf(S.space.path);
      if (letter) {
        // 目录表重新读一遍：几秒，读数会是最新的
        await api("/api/storage/volume/scan", { method: "POST", body: JSON.stringify({ drive: letter, force: true }) });
        S.space.scan = { drive: letter, state: "scanning", pct: 0, secs: 0 };
        const ok = await watchVolume(letter);
        if (ok) await fetchSpace(false);
        return;
      }
      fetchSpace(true);
    });
  const spView = $("#spView");
  if (spView)
    spView.addEventListener("click", () => {
      S.space.view = S.space.view === "map" ? "list" : "map";
      renderSpace();
    });
  const spOpen = $("#spOpen");
  if (spOpen)
    spOpen.addEventListener("click", () => {
      if (S.space.path) openInBrowser(S.space.path, true);
    });
  const spCleanBtn = $("#spCleanBtn");
  if (spCleanBtn)
    spCleanBtn.addEventListener("click", () => {
      showSpace(true);
      openClean();
    });
  // 整盘检索：停手 300ms 才发请求，别每敲一个字母就找一遍
  const spFind = $("#spFind");
  if (spFind) {
    let timer = 0;
    const run = async () => {
      const q = (spFind.value || "").trim();
      S.space.find = q;      if (q.length < 2) {
        S.space.findItems = null;
        S.space.findTotal = 0;
        renderSpace();
        return;
      }
      const letter = driveOf(S.space.path || "");
      if (!letter) return;
      S.space.findBusy = true;
      S.space.findItems = S.space.findItems || [];
      renderSpace();
      let res = await api("/api/storage/find", { method: "POST", body: JSON.stringify({ drive: letter, q }) });
      if (res && !res.ok && res.error === "lazy") {
        // 目录表被回收/过期了：读回来（有缓存 0.2 秒，没有就重扫一次约 6 秒），再找
        await ensureVolume(S.space.path);
        for (let i = 0; i < 30 && (!res || res.error === "lazy"); i++) {
          res = await api("/api/storage/find", { method: "POST", body: JSON.stringify({ drive: letter, q }) });
          if (res && res.error === "lazy") await new Promise((r) => setTimeout(r, 400));
        }
      }
      S.space.findBusy = false;
      S.space.findItems = (res && res.items) || [];
      S.space.findTotal = (res && res.total) || 0;
      S.space.sel = null;
      renderSpace();
    };
    spFind.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(run, 300);
    });
    spFind.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        clearTimeout(timer);
        run();
      } else if (e.key === "Escape") {
        spFind.value = "";
        S.space.findItems = null;
        renderSpace();
      }
    });
  }
  // 窗口尺寸变了，树图要重排
  let spResize = 0;
  window.addEventListener("resize", () => {
    if (S.mode !== "space") return;
    fitSpaceHeight();
    if (S.space.cleanOpen) return;
    clearTimeout(spResize);
    spResize = setTimeout(renderSpace, 160);
  });
  // 字体/图标加载完、主区高度会变一次，补一脚把高度对齐
  setTimeout(fitSpaceHeight, 260);
  // 预览/截图用：?theme=glass&settings=1 直接落到指定主题并打开设置面板
  const qs = new URLSearchParams(location.search);
  // 预览/截图用：?spfind=xxx 直接把盘内检索跑起来；&spknow=1 顺手展开联网说明
  if (qs.get("spfind")) {
    const word = qs.get("spfind");
    let tries = 0;
    const kick = () => {
      const sf = $("#spFind");
      if (!sf) return;
      if (!S.space.path && tries++ < 40) return setTimeout(kick, 300);
      sf.value = word;
      sf.dispatchEvent(new Event("input"));
    };
    setTimeout(kick, 500);
  }
  if (qs.get("spknow")) {
    setTimeout(() => {
      const it = (S.space.findItems || S.space.items || [])[0];
      if (it) {
        paintSide(it);
        if (it.unknown) askKnow(it.name);
      }
    }, 1800);
  }
  if (qs.get("theme")) applyTheme(qs.get("theme"), false);
  if (qs.get("settings") === "1") openSettings();
  // 预览/截图用：?cm=1 直接打开「我的分区」管理面板
  if (qs.get("cm") === "1") openCustomManager();
  // 预览/截图用：?space=C: 直接落到某个磁盘的空间视图
  const qsp = qs.get("space");
  if (qsp) {
    const p = qsp.length <= 2 ? qsp.toUpperCase() + "\\" : qsp;
    if (qs.get("spview") === "map") S.space.view = "map";
    if (qs.get("spscan") === "1")
      setTimeout(() => {
        S.space.scan = { drive: "C", state: "scanning", pct: 42, secs: 3 };
        renderSpace();
      }, 1200);
    setTimeout(() => (qs.get("clean") === "1" ? openClean() : openSpace(p)), 400);
    // 预览/截图用：?sprescan=1 触发一次状态栏扫描，验证按钮与进度态
    if (qs.get("sprescan") === "1") setTimeout(() => rescan(), 5000);
  }
  // 预览/截图用：?drawer=1 直接打开第一个应用的详情抽屉
  if (qs.get("drawer") === "1" && S.rendered && S.rendered.length) {
    openDrawer(S.rendered[0].id);
  }
});

/* ------------------------------------------- 无边框窗口：裁掉浏览器标题栏 + 自绘按钮 */
let chromeTimer = 0;
function reportChrome() {
  clearTimeout(chromeTimer);
  chromeTimer = setTimeout(() => {
    const dpr = window.devicePixelRatio || 1;
    const viewport = Math.round(window.innerHeight * dpr);
    const viewport_w = Math.round(window.innerWidth * dpr);
    api("/api/window/chrome", { method: "POST", body: JSON.stringify({ viewport, viewport_w }) }).catch(() => {});
  }, 120);
}

function windowAction(action) {
  api("/api/window/action", { method: "POST", body: JSON.stringify({ action }) }).catch(() => {});
}

(function wireWindowChrome() {
  const bar = $(".topbar");
  if (bar) {
    bar.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      if (e.target.closest("button, input, kbd, a, .tile, .winbtns, .toolbar, .searchwrap")) return;
      e.preventDefault(); // 别在拖动时顺手选中标题文字
      windowAction("drag");
    });
    bar.addEventListener("dblclick", (e) => {
      if (e.target.closest("button, input, kbd, a, .tile, .winbtns, .toolbar, .searchwrap")) return;
      windowAction("max"); // 双击标题区 = 最大化 / 还原
    });
  }
  document.querySelectorAll(".winbtn").forEach((b) => {
    b.addEventListener("click", () => windowAction(b.dataset.win));
  });
  reportChrome();
  setTimeout(reportChrome, 900);
  setTimeout(reportChrome, 2200);
  window.addEventListener("resize", reportChrome);
})();

/* ------------------------------------------- 性能探针：?perf=1 时量实际帧率（只用于调优，平时不跑） */
(function perfProbe() {
  if (!/[?&]perf=1/.test(location.search)) return;

  const scroller = document.querySelector(".main");

  function sample(ms, onTick) {
    return new Promise((resolve) => {
      const times = [];
      let last = 0;
      const started = performance.now();
      function tick(now) {
        if (last) times.push(now - last);
        last = now;
        if (onTick) onTick(now - started, ms);
        if (now - started < ms) {
          requestAnimationFrame(tick);
          return;
        }
        const sorted = times.slice().sort((a, b) => a - b);
        const avg = times.reduce((a, b) => a + b, 0) / Math.max(1, times.length);
        resolve({
          fps: Math.round((1000 / Math.max(1, avg)) * 10) / 10,
          p95: Math.round((sorted[Math.floor(sorted.length * 0.95)] || 0) * 10) / 10,
          frames: times.length,
        });
      }
      requestAnimationFrame(tick);
    });
  }

  setTimeout(async () => {
    try {
      const idle = await sample(2000);
      // 滚动才是真正会掉帧的地方：滚动整屏磁贴再测一次
      const scroll = await sample(2600, (elapsed) => {
        if (!scroller) return;
        const max = scroller.scrollHeight - scroller.clientHeight;
        scroller.scrollTop = (max * (elapsed % 2600)) / 2600;
      });
      if (scroller) scroller.scrollTop = 0;
      const summary = "idle=" + idle.fps + " p95=" + idle.p95 + " scroll=" + scroll.fps + " scrollP95=" + scroll.p95;
      // 标题也写一份：不用截图也能从窗口标题读到结果
      document.title = "PERF " + summary;
      api("/api/perf", {
        method: "POST",
        body: JSON.stringify({
          fps: idle.fps,
          frames: idle.frames,
          p95: idle.p95,
          theme: (document.body.className || "default") + " " + summary,
        }),
      }).catch(() => {});
    } catch (err) {
      document.title = "PERF error " + err;
    }
  }, 1200);
})();

/* --------------------------------- 自检钩子：?selftest=1（只给自动化验收用，平时不跑）
   程序化点一遍左侧分类，把「点完之后的标题/计数/高亮状态」写回 DOM，
   这样 headless --dump-dom 就能读到真实点击结果，而不是靠截图猜。 */
(function selfTest() {
  if (!/[?&]selftest=1/.test(location.search)) return;
  let tries = 0;
  const timer = setInterval(async () => {
    tries += 1;
    const navs = $$(".nav[data-cat]");
    if (!navs.length || !$$(".tile").length) {
      if (tries > 80) {
        clearInterval(timer);
        document.body.dataset.selftest = JSON.stringify({ error: "timeout", navs: navs.length });
      }
      return;
    }
    clearInterval(timer);
    const out = [];
    for (const n of navs.slice(0, 5)) {
      n.click();
      out.push({
        cat: n.dataset.cat,
        on: n.classList.contains("on"),
        title: $("#title").textContent,
        pill: $("#count").textContent,
        tiles: $$(".tile").length,
      });
      n.click(); // 再点一次收起，回到「全部应用」
    }
    const filters = [];
    for (const f of ["uninstall", "recent", "all"]) {
      const b = $(`.nav[data-filter="${f}"]`);
      if (!b) continue;
      b.click();
      filters.push({ filter: f, title: $("#title").textContent, tiles: $$(".tile").length, on: b.classList.contains("on") });
    }
    const result = { cats: out, filters };

    // 「更多」：单击就该打开菜单（以前会被全局点击立刻关掉，等于要双击）
    try {
      $('.nav[data-filter="all"]').click();
      const more = $$(".tile:not(.doc) .tile-tools [data-act='more']")[0];
      let opened = false;
      if (more) {
        more.click();
        opened = !$("#menu").hidden;
        $("#menu").hidden = true;
      }
      result.moreMenu = { found: !!more, openedOnSingleClick: opened };
    } catch (e) {
      result.moreError = String(e && e.message ? e.message : e);
    }

    // 文档

    try {
      const waitFor = async (fn, ms) => {
        const t0 = Date.now();
        while (Date.now() - t0 < ms) {
          if (fn()) return true;
          await new Promise((r) => setTimeout(r, 250));
        }
        return false;
      };
      const docNav = $('.nav[data-doc="all"]');
      if (docNav) {
        docNav.click();
        result.docTitleAfterClick = $("#title").textContent;
        const got = await waitFor(() => $$(".tile.doc").length > 0, 20000);
        const allNavOn = docNav.classList.contains("on");
        const allCount = docNav.querySelector("em").textContent;
        const allTiles = $$(".tile.doc").length;
        const wordNav = $('.nav[data-doc="word"]');
        if (wordNav) wordNav.click();
        result.docs = {
          got,
          allOn: allNavOn,
          allCount,
          allTiles,
          wordTiles: $$(".tile.doc").length,
          wordOn: wordNav ? wordNav.classList.contains("on") : false,
          firstBadge: (($$(".tile.doc .doc-badge")[0] || {}).textContent || "").trim(),
          title: $("#title").textContent,
        };
        $('.nav[data-filter="all"]').click();
      }
    } catch (e) {
      result.docError = String(e && e.message ? e.message : e);
    }

    // 折叠：收起「软件」（视图 + 分类合并后的那一栏）后，里面的项应该全不可见
    try {
      const grp = $('.rail-group[data-fold="sw"]');
      const label = $(".rail-label.foldable", grp);
      const before = $$(".nav", grp).filter((n) => n.offsetParent !== null).length;
      label.click();
      const after = $$(".nav", grp).filter((n) => n.offsetParent !== null).length;
      label.click();
      const restored = $$(".nav", grp).filter((n) => n.offsetParent !== null).length;
      result.fold = { before, after, restored };
    } catch (e) {
      result.foldError = String(e && e.message ? e.message : e);
    }

    // 这一轮新增：状态栏扫描按钮 / 合并后的「软件」栏 / 自定义分区栏
    try {
      const sbBtn = $("#sbScanBtn");
      result.ui = {
        scanButton: !!sbBtn && (sbBtn.textContent || "").trim(),
        swNavs: $$('.rail-group[data-fold="sw"] .nav').length,
        hasCustomGroup: !!$("#customGroup"),
        addSection: !!$("#addSection"),
        iconFixBtn: !!$("#optFixIcons"),
        customNavs: $$("#customList .nav").length,
      };
    } catch (e) {
      result.uiError = String(e && e.message ? e.message : e);
    }
    // ?selftest=1&keep=系统 → 验完停在某个分类上，方便截图取证
    const keep = (location.search.match(/[?&]keep=([^&]+)/) || [])[1];
    if (keep) {
      const k = decodeURIComponent(keep);
      if (k.startsWith("fold:")) {
        // ?keep=fold:cat,doc → 收起指定分组，用于截「折叠」效果
        k.slice(5)
          .split(",")
          .forEach((key) => {
            const g = $(`.rail-group[data-fold="${key}"]`);
            const lb = g && $(".rail-label.foldable", g);
            if (lb && !g.classList.contains("collapsed")) lb.click();
          });
        result.keep = { fold: k.slice(5) };
      } else if (k.startsWith("ccat:")) {
        // ?keep=ccat:设计工具 → 点开某个自定义分类，便于截图
        const want = k.slice(5);
        const target = $$("[data-ccat]").find((n) => (n.textContent || "").includes(want));
        if (target) {
          target.click();
          await new Promise((r) => setTimeout(r, 250));
          result.keep = { ccat: want, title: $("#title").textContent, tiles: $$(".tile").length };
        }
      } else if (k.startsWith("doc:")) {
        const dn = $(`.nav[data-doc="${k.slice(4)}"]`);
        if (dn) {
          dn.click();
          await new Promise((r) => setTimeout(r, 300));
          result.keep = { doc: k.slice(4), title: $("#title").textContent, tiles: $$(".tile.doc").length };
        }
      } else {
        const target = $$(".nav[data-cat]").find((n) => n.dataset.cat === k);
        if (target) {
          target.click();
          result.keep = { cat: target.dataset.cat, title: $("#title").textContent, tiles: $$(".tile").length };
        }
      }
    }
    document.body.dataset.selftest = JSON.stringify(result);
    // 顺手回传一份，自动化验收直接读文件，不用解析 DOM
    try {
      fetch("/__selftest", { method: "POST", body: JSON.stringify(result) }).catch(() => {});
    } catch (e) {}
  }, 150);
})();

/* ------------------------------------------------------------ 拖动归类 */
/* 把卡片拖到侧栏分类上即可改归类：写进 cat_override，重扫不会丢 */
const catGroupEl = $("#catGroup");
let dragAppId = "";
if (gridEl) {
  gridEl.addEventListener("dragstart", (e) => {
    const t = e.target.closest(".tile");
    if (!t) return;
    dragAppId = t.dataset.id || "";
    t.classList.add("dragging");
    document.body.classList.add("dragging-app");
    try {
      e.dataTransfer.setData("text/plain", dragAppId);
      e.dataTransfer.effectAllowed = "move";
    } catch (_) {}
  });
  gridEl.addEventListener("dragend", () => {
    dragAppId = "";
    document.body.classList.remove("dragging-app");
    $$("#grid .tile.dragging").forEach((t) => t.classList.remove("dragging"));
    $$(".nav.cat.dropon").forEach((n) => n.classList.remove("dropon"));
    $$(".crail-chip.dropon").forEach((n) => n.classList.remove("dropon"));
  });
}
if (catGroupEl) {
  catGroupEl.addEventListener("dragover", (e) => {
    const nav = e.target.closest(".nav.cat");
    if (!nav || !nav.dataset.cat || !dragAppId) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    $$(".nav.cat.dropon").forEach((n) => {
      if (n !== nav) n.classList.remove("dropon");
    });
    nav.classList.add("dropon");
  });
  catGroupEl.addEventListener("dragleave", (e) => {
    const nav = e.target.closest(".nav.cat");
    if (nav && !nav.contains(e.relatedTarget)) nav.classList.remove("dropon");
  });
  catGroupEl.addEventListener("drop", async (e) => {
    const nav = e.target.closest(".nav.cat");
    if (!nav || !nav.dataset.cat) return;
    e.preventDefault();
    const id = dragAppId || (e.dataTransfer && e.dataTransfer.getData("text/plain"));
    const cat = nav.dataset.cat;
    $$(".nav.cat.dropon").forEach((n) => n.classList.remove("dropon"));
    if (!id) return;
    /* 这里要主动收掉拖动态：drop 里会重渲染，浏览器随后的 dragend 派发在旧节点上，
       冒泡不到 grid，靠事件清会留下 body.dragging-app 和半透明卡片 */
    document.body.classList.remove("dragging-app");
    $$("#grid .tile.dragging").forEach((t) => t.classList.remove("dragging"));
    dragAppId = "";
    const app = findApp(id);
    if (app) {
      app.category = cat;
      render();
      buildCats();
    }
    await api("/api/app/cat", { method: "POST", body: JSON.stringify({ id, cat }) });
    /* 拉一次后端统计，让侧栏各分类的条数与分组同时对齐 */
    await refresh();
  });
}

/* 滑轨上的分类 chip 也是投放目标：把卡片拖上去就归到那一类（与侧栏那份逻辑一致） */
const catRailDropEl = $("#catRailInner");
if (catRailDropEl) {
  const clearChipDrop = () => $$(".crail-chip.dropon").forEach((n) => n.classList.remove("dropon"));
  catRailDropEl.addEventListener("dragover", (e) => {
    const chip = e.target.closest(".crail-chip");
    if (!chip || !dragAppId) return;
    const key = chip.dataset.crail || "";
    if (key.indexOf("cat:") !== 0) return; /* 只有具体分类能接，全部/自定义分区不接 */
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    $$(".crail-chip.dropon").forEach((n) => {
      if (n !== chip) n.classList.remove("dropon");
    });
    chip.classList.add("dropon");
  });
  catRailDropEl.addEventListener("dragleave", (e) => {
    const chip = e.target.closest(".crail-chip");
    if (chip && !chip.contains(e.relatedTarget)) chip.classList.remove("dropon");
  });
  catRailDropEl.addEventListener("drop", async (e) => {
    const chip = e.target.closest(".crail-chip");
    if (!chip) return;
    const key = chip.dataset.crail || "";
    if (key.indexOf("cat:") !== 0) return;
    e.preventDefault();
    const id = dragAppId || (e.dataTransfer && e.dataTransfer.getData("text/plain"));
    const cat = key.slice(4);
    clearChipDrop();
    document.body.classList.remove("dragging-app");
    $$("#grid .tile.dragging").forEach((t) => t.classList.remove("dragging"));
    dragAppId = "";
    if (!id) return;
    const app = findApp(id);
    if (app) {
      app.category = cat;
      render();
      buildCats();
    }
    await api("/api/app/cat", { method: "POST", body: JSON.stringify({ id, cat }) });
    await refresh();
  });
}

/* v167 网格竖线为什么"隔一列才有一条"：列宽是 159.5px 这种小数，
   1px 的 border-right 落在半像素边界上，抗锯齿后只剩一半、看起来像没有。
   把列宽改成整数像素，每条边框就能整条落在同一个像素上。 */
(function fitGridCols() {
  let raf = 0;
  function fit() {
    const g = document.querySelector('.grid[data-view="grid"]');
    if (!g) return;
    const W = Math.round(g.clientWidth);
    if (W < 120) return;
    const MIN = 154;
    const n = Math.max(1, Math.floor(W / MIN));
    let spec;
    if (n === 1) {
      spec = W + "px";
    } else {
      const cw = Math.floor(W / n);
      const last = W - cw * (n - 1);
      spec = "repeat(" + (n - 1) + ", " + cw + "px) " + last + "px";
    }
    if (g.style.gridTemplateColumns !== spec) g.style.gridTemplateColumns = spec;
  }
  function later() {
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(function () {
      requestAnimationFrame(fit);
    });
  }
  window.addEventListener("resize", later);
  window.addEventListener("load", later);
  try {
    new MutationObserver(later).observe(document.body, { childList: true, subtree: true });
  } catch (e) {}
  later();
})();

/* v192：初次加载时 paintRailState 没跑到（侧栏「软件」「文档」两行初始永远是灰的），
   这里补一次，等软件数据刷出来再补一次。paintRailState 按 S.mode 幂等计算，重复调用无副作用。 */
(function fixRailInit() {
  function once() { try { paintRailState(); } catch (e) {} }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", once);
  else setTimeout(once, 0);
  setTimeout(once, 700);
})();