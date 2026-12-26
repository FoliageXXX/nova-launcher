/* ===================== Nova v300：聚合层前端 =====================
   命令栏（Ctrl+K）/ 右键扩展（终端·标签·改名·场景·卸载）/ 拖入添加 /
   标签行 / 磁贴徽标。全部复用 app.js 的全局（$、S、api、launch、render）。
   ================================================================ */
(function () {
  const $$ = (sel, root) => (root || document).querySelector(sel);
  const HALF = "lib-";
  const S2 = { pal: { open: false, items: [], focus: 0, q: "", timer: 0 } };

  function api2(url, opt) {
    if (typeof api === "function") return api(url, opt);
    return fetch(url, opt).then((r) => r.json());
  }
  function toast2(msg, kind, ms) {
    if (typeof toast === "function") return toast(msg, kind, ms);
    return null;
  }
  function rerender() {
    if (typeof refreshFromServer === "function") return refreshFromServer();
    if (typeof render === "function") return render();
    return null;
  }
  function esc2(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }
  const isMine = (id) => /^(lib-|stm-)/.test(String(id || ""));

  /* ------------------------------------------------------------ 通用小对话框 */
  let quick = null;
  function quickBox() {
    if (quick) return quick;
    const wrap = document.createElement("div");
    wrap.className = "dlg";
    wrap.id = "quickDlg";
    wrap.hidden = true;
    wrap.innerHTML = `
      <div class="dlg-scrim" data-q="cancel"></div>
      <div class="dlg-panel small" role="dialog">
        <div class="dlg-head"><b id="qTitle">—</b><button class="dlg-x" type="button" data-q="cancel">×</button></div>
        <div class="dlg-body">
          <div class="dlg-hint" id="qText"></div>
          <label class="dlg-row" id="qRow"><span id="qLabel">内容</span>
            <input id="qInput" type="text" autocomplete="off">
          </label>
          <div class="dlg-hint" id="qHint"></div>
        </div>
        <div class="dlg-foot">
          <button type="button" class="mini" data-q="cancel">取消</button>
          <button type="button" class="mini solid" id="qOk">确定</button>
        </div>
      </div>`;
    document.body.appendChild(wrap);
    quick = wrap;
    return wrap;
  }

  function ask(opts) {
    return new Promise((resolve) => {
      const box = quickBox();
      $("#qTitle", box).textContent = opts.title || "确认";
      const text = $("#qText", box);
      text.textContent = opts.text || "";
      text.hidden = !opts.text;
      const row = $("#qRow", box);
      row.hidden = opts.input === false;
      $("#qLabel", box).textContent = opts.label || "内容";
      const inp = $("#qInput", box);
      inp.value = opts.value || "";
      inp.placeholder = opts.placeholder || "";
      $("#qHint", box).textContent = opts.hint || "";
      $("#qOk", box).textContent = opts.okLabel || "确定";
      $("#qOk", box).classList.toggle("danger", !!opts.danger);
      box.hidden = false;
      const done = (v) => {
        box.hidden = true;
        box.onclick = null;
        document.removeEventListener("keydown", onKey, true);
        resolve(v);
      };
      const onKey = (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          done(null);
        }
        if (e.key === "Enter" && document.activeElement === inp) {
          e.preventDefault();
          done(opts.input === false ? true : inp.value);
        }
      };
      box.onclick = (e) => {
        const b = e.target.closest("[data-q]");
        if (!b) return;
        if (b.dataset.q === "cancel") done(null);
      };
      $("#qOk", box).onclick = () => done(opts.input === false ? true : inp.value);
      document.addEventListener("keydown", onKey, true);
      setTimeout(() => (opts.input === false ? $("#qOk", box) : inp).focus(), 30);
    });
  }

  /* ------------------------------------------------------------ 命令栏 */
  const CMDS = [
    { id: "cmd:add", label: "添加条目…", hint: "网页 / 文件夹 / 文件 / 命令 / 场景", run: () => openAdd() },
    { id: "cmd:rescan", label: "重新扫描软件", hint: "扫描开始菜单与注册表", run: () => runCmd("/api/rescan", "已开始扫描") },
    { id: "cmd:icons", label: "修复全部图标", hint: "重新提取缺失图标", run: () => runCmd("/api/icons/repair", "图标修复已开始", { ids: null }) },
    { id: "cmd:files", label: "重建文件索引", hint: "常用目录 + 各盘三层", run: () => runCmd("/api/files/reindex", "正在重建文件索引") },
    { id: "cmd:steam", label: "刷新 Steam 库", hint: "重新读取已安装游戏", run: () => runCmd("/api/steam/rescan", "正在刷新 Steam 库") },
    { id: "cmd:settings", label: "打开设置", hint: "外观 / 主题 / 维护", run: () => gotoPage("settings") },
    { id: "cmd:docs", label: "文档", hint: "Word / PPT / 表格 / PDF", run: () => gotoPage("docs") },
    { id: "cmd:images", label: "图片", hint: "图库", run: () => gotoPage("images") },
    { id: "cmd:videos", label: "视频", hint: "片库", run: () => gotoPage("videos") },
    { id: "cmd:audio", label: "音频", hint: "音乐与录音", run: () => gotoPage("audio") },
    { id: "cmd:folders", label: "文件", hint: "磁盘与文件夹", run: () => gotoPage("folders") },
    { id: "cmd:space", label: "存储", hint: "空间占用", run: () => gotoPage("space") },
  ];

  function runCmd(url, okMsg, body) {
    api2(url, { method: "POST", body: JSON.stringify(body || {}) })
      .then(() => toast2(okMsg, "refresh", 2400))
      .catch(() => toast2("操作失败", "warn"));
    return null;
  }

  function gotoPage(mode) {
    const btn =
      mode === "settings"
        ? $("#navSettings")
        : document.querySelector(`[data-media="${mode}"]`) ||
          document.querySelector(`[data-doc="${mode}"]`) ||
          document.querySelector(`[data-folders]`) ||
          document.querySelector(`[data-space="1"]`);
    if (btn) return btn.click();
    if (typeof openMedia === "function" && ["images", "videos", "audio"].includes(mode)) return openMedia(mode);
    if (mode === "folders" && typeof openFolders === "function") return openFolders();
    if (mode === "space" && typeof showSpace === "function") return showSpace(true);
    return null;
  }

  const palette = () => $("#palette");
  const palList = () => $("#palList");

  function palOpen(prefill) {
    const box = palette();
    if (!box) return;
    box.hidden = false;
    S2.pal.open = true;
    const inp = $("#palQ");
    inp.value = prefill || "";
    S2.pal.q = inp.value;
    S2.pal.focus = 0;
    searchPal();
    setTimeout(() => inp.focus(), 20);
  }
  function palClose() {
    const box = palette();
    if (box) box.hidden = true;
    S2.pal.open = false;
  }

  function palRender(groups) {
    const list = palList();
    if (!list) return;
    const all = [];
    const chunk = (title, arr, kind) => {
      if (!arr.length) return "";
      const rows = arr
        .map((it) => {
          const i = all.push({ ...it, _kind: kind }) - 1;
          const on = i === S2.pal.focus ? " on" : "";
          const icon =
            kind === "app" && it.icon
              ? `<img src="${esc2(it.icon)}&v=${(S.meta && S.meta.revision) || 0}" alt="">`
              : `<span class="pal-gl">${kind === "file" ? (it.isDir ? "夹" : "文") : kind === "page" ? "页" : "令"}</span>`;
          return `<button type="button" class="pal-row${on}" data-i="${i}">
            ${icon}
            <b>${esc2(it.label || it.name || "")}</b>
            <em>${esc2(it.hint || it.path || it.publisher || "")}</em>
          </button>`;
        })
        .join("");
      return `<div class="pal-group"><div class="pal-gt">${title}</div>${rows}</div>`;
    };
    let html = "";
    html += chunk("命令", groups.cmds, "cmd");
    html += chunk("我的条目", groups.mine, "app");
    html += chunk("软件", groups.apps, "app");
    html += chunk("文件", groups.files, "file");
    html += chunk("页面", groups.pages, "page");
    list.innerHTML = html || '<div class="pal-empty">没有匹配的东西</div>';
    S2.pal.items = all;
    const on = list.querySelector(".pal-row.on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }

  function searchPal() {
    const q = ($("#palQ") ? $("#palQ").value : "").trim();
    S2.pal.q = q;
    const cmdMode = q.startsWith(">");
    const term = cmdMode ? q.slice(1).trim() : q;
    const ql = term.toLowerCase();
    const cmds = CMDS.filter((c) => !ql || c.label.toLowerCase().includes(ql) || (c.hint || "").toLowerCase().includes(ql)).map(
      (c) => ({ id: c.id, label: c.label, hint: c.hint, run: c.run })
    );
    if (!term) {
      palRender({ cmds: cmds.slice(0, 6), mine: [], apps: [], files: [], pages: [] });
      return;
    }
    api2(`/api/search?q=${encodeURIComponent(term)}`)
      .then((res) => {
        const apps = (res.apps || []).filter((a) => !isMine(a.id)).map((a) => ({ id: a.id, label: a.name, hint: a.publisher || a.installDir || "软件", icon: a.icon }));
        const mine = (res.apps || []).filter((a) => isMine(a.id)).map((a) => ({ id: a.id, label: a.name, hint: a.badge || "我的", icon: a.icon }));
        const files = (res.files || []).map((f) => ({ path: f.path || f[1], label: f.name || f[0], hint: f.path || f[1], isDir: !!(f.isDir || f[2]) }));
        const pages = (res.pages || []).map((p) => ({ mode: p.mode, label: p.label, hint: "页面" }));
        palRender({ cmds: cmdMode ? cmds : cmds.slice(0, 3), mine, apps, files, pages: cmdMode ? [] : pages });
      })
      .catch(() => palRender({ cmds, mine: [], apps: [], files: [], pages: [] }));
  }

  function palRun(item) {
    if (!item) return;
    palClose();
    if (item._kind === "cmd") return item.run && item.run();
    if (item._kind === "app") {
      if (typeof launch === "function") return launch(item.id);
      return api2("/api/launch", { method: "POST", body: JSON.stringify({ id: item.id }) });
    }
    if (item._kind === "file") {
      const isDir = item.isDir;
      return api2(isDir ? "/api/folder/open" : "/api/fs/open", {
        method: "POST",
        body: JSON.stringify(isDir ? { path: item.path } : { path: item.path }),
      }).then((r) => {
        if (r && r.ok === false) toast2(r.error || "无法打开该文件", "warn");
      });
    }
    if (item._kind === "page") return gotoPage(item.mode);
    return null;
  }

  function palMove(step) {
    const n = S2.pal.items.length;
    if (!n) return;
    S2.pal.focus = (S2.pal.focus + step + n) % n;
    const rows = palList().querySelectorAll(".pal-row");
    rows.forEach((r) => r.classList.toggle("on", Number(r.dataset.i) === S2.pal.focus));
    const on = palList().querySelector(".pal-row.on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("keydown", (e) => {
    const k = (e.key || "").toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "k") {
      e.preventDefault();
      if (S2.pal.open) palClose();
      else palOpen();
      return;
    }
    if (S2.pal.open) {
      if (e.key === "Escape") {
        e.preventDefault();
        palClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        palMove(1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        palMove(-1);
      } else if (e.key === "Enter") {
        e.preventDefault();
        const row = palList().querySelector(".pal-row.on");
        palRun(S2.pal.items[Number(row ? row.dataset.i : S2.pal.focus)]);
      }
      return;
    }
    if (e.key === "F2" && document.activeElement && document.activeElement.id === "q") {
      e.preventDefault();
      palOpen($("#q").value);
    }
  });

  document.addEventListener("input", (e) => {
    if (e.target && e.target.id === "palQ") {
      clearTimeout(S2.pal.timer);
      S2.pal.timer = setTimeout(searchPal, 110);
    }
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("#palScrim")) return palClose();
    const row = e.target.closest("#palList .pal-row");
    if (row) {
      e.preventDefault();
      return palRun(S2.pal.items[Number(row.dataset.i)]);
    }
    if (e.target.closest(".pal-foot")) return null;
    return null;
  });

  /* ------------------------------------------------------------ 添加条目 */
  const ADD = { kind: "url", scene: [] };

  function addDlg() {
    return $("#addDlg");
  }
  function setAddKind(kind) {
    ADD.kind = kind;
    const box = addDlg();
    box.querySelectorAll("#addTabs button").forEach((b) => b.classList.toggle("on", b.dataset.kind === kind));
    const t = $("#addTarget");
    const rowT = $("#addTargetRow");
    const rowA = $("#addArgsRow");
    const rowS = $("#addSceneRow");
    $("#addTitle").textContent =
      { url: "添加网页应用", folder: "添加文件夹入口", file: "添加文件入口", script: "添加命令", scene: "新建场景" }[kind] || "添加条目";
    rowT.hidden = kind === "scene";
    rowA.hidden = kind !== "script";
    rowS.hidden = kind !== "scene";
    t.placeholder =
      { url: "example.com 或 https://…", folder: "C:\\Users\\…", file: "C:\\…\\文件.pdf", script: "一段命令、.ps1 或 .py 路径" }[kind] || "";
    $("#addPick").hidden = !(kind === "folder" || kind === "file");
    $("#addHint").textContent =
      kind === "url"
        ? "用自带浏览器开成独立窗口，不占主界面。"
        : kind === "scene"
        ? "场景会被打包成一个磁贴，一点按顺序起全部条目。"
        : "启动时交给系统默认程序。";
    if (kind === "scene") buildScenePicker();
  }

  function buildScenePicker() {
    const box = $("#addSceneList");
    if (!box) return;
    const list = (S.apps || []).filter((a) => !a.section || a.section === "apps");
    const pick = new Set(ADD.scene);
    box.innerHTML =
      list
        .slice(0, 60)
        .map(
          (a) => `<label class="scn-item"><input type="checkbox" value="${esc2(a.id)}"${
            pick.has(a.id) ? " checked" : ""
          }><span>${esc2(a.name)}</span></label>`
        )
        .join("") || '<div class="dlg-hint">还没有可加入的条目</div>';
    box.onchange = () => {
      ADD.scene = [...box.querySelectorAll("input:checked")].map((i) => i.value);
    };
  }

  function openAdd(kind) {
    const box = addDlg();
    if (!box) return;
    box.hidden = false;
    $("#addName").value = "";
    $("#addTarget").value = "";
    $("#addArgs").value = "";
    $("#addNote").value = "";
    $("#addCat").value = "";
    if (kind && kind.target) {
      $("#addTarget").value = kind.target;
      if (kind.name) $("#addName").value = kind.name;
    }
    setAddKind((kind && kind.kind) || "url");
    setTimeout(() => $("#addTarget").focus(), 30);
  }

  function saveAdd() {
    const kind = ADD.kind;
    const body = {
      kind,
      name: $("#addName").value.trim(),
      target: $("#addTarget").value.trim(),
      args: $("#addArgs").value.trim(),
      note: $("#addNote").value.trim(),
      cat: $("#addCat").value.trim(),
      items: kind === "scene" ? ADD.scene : [],
    };
    if (kind === "scene" && !ADD.scene.length) {
      $("#addHint").textContent = "场景里至少要勾一个条目。";
      return;
    }
    if (kind !== "scene" && !body.target) {
      $("#addHint").textContent = "地址 / 路径不能为空。";
      return;
    }
    api2("/api/library/add", { method: "POST", body: JSON.stringify(body) }).then((res) => {
      if (!res || res.ok === false) {
        $("#addHint").textContent = (res && res.error) || "添加失败";
        return;
      }
      addDlg().hidden = true;
      toast2("已添加「" + (res.item.name || body.name) + "」", "check", 2200);
      rerender();
    });
  }

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#addDlg")) return;
    if (e.target.closest("[data-dlg-close]")) {
      addDlg().hidden = true;
      return;
    }
    const tab = e.target.closest("#addTabs button");
    if (tab) return setAddKind(tab.dataset.kind);
    if (e.target.closest("#addPick")) {
      const kind = ADD.kind === "folder" ? "folder" : "file";
      api2("/api/pick", { method: "POST", body: JSON.stringify({ kind }) }).then((res) => {
        if (res && res.path) $("#addTarget").value = res.path;
      });
      return;
    }
    if (e.target.closest("#addSave")) return saveAdd();
    return null;
  });

  /* 拖入添加：网址 / 路径 / 文本 */
  let dragDepth = 0;
  window.addEventListener("dragenter", (e) => {
    if (!e.dataTransfer) return;
    dragDepth += 1;
    const mask = $("#dropMask");
    if (mask) mask.hidden = false;
  });
  window.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) {
      const mask = $("#dropMask");
      if (mask) mask.hidden = true;
    }
  });
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => {
    dragDepth = 0;
    const mask = $("#dropMask");
    if (!mask) return;
    mask.hidden = true;
    if (e.target.closest("#addDlg") || e.target.closest("#palette")) return;
    e.preventDefault();
    const dt = e.dataTransfer;
    if (!dt) return;
    const uri = (dt.getData("text/uri-list") || "").split("\n")[0] || "";
    const text = (dt.getData("text/plain") || "").trim();
    const raw = uri || text;
    if (!raw) {
      toast2("本地文件请使用右上角「添加」中的浏览按钮", "warn", 3200);
      return;
    }
    if (/^https?:\/\//i.test(raw) || /^[\w-]+(\.[\w-]+)+(\/|$)/.test(raw)) {
      return openAdd({ kind: "url", target: raw });
    }
    if (/^[a-zA-Z]:\\/.test(raw)) {
      const isFile = /\.[a-z0-9]{2,5}$/i.test(raw);
      return openAdd({ kind: isFile ? "file" : "folder", target: raw });
    }
    return openAdd({ kind: "script", target: raw });
  });

  /* ------------------------------------------------------------ 标签 */
  function allTags() {
    const out = new Map();
    (S.apps || []).forEach((a) => (a.tags || []).forEach((t) => out.set(t, (out.get(t) || 0) + 1)));
    return [...out.entries()].sort((a, b) => b[1] - a[1]);
  }

  function paintTags() {
    const bar = $("#tagBar");
    const chips = $("#tagChips");
    if (!bar || !chips) return;
    const tags = allTags();
    if (!tags.length) {
      bar.hidden = true;
      chips.innerHTML = "";
      if (S.tag) S.tag = null;
      return;
    }
    if (uiMode && typeof uiMode === "function" && uiMode() !== "advanced") {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    chips.innerHTML =
      `<span class="taglab">标签</span>` +
      (S.tag ? `<button type="button" class="tagchip" data-tag="">全部</button>` : "") +
      tags
        .map(
          ([t, n]) =>
            `<button type="button" class="tagchip${S.tag === t ? " on" : ""}" data-tag="${esc2(t)}"><span class="tgn">${esc2(t)}</span><em>${n}</em></button>`
        )
        .join("");
  }

  document.addEventListener("click", (e) => {
    const chip = e.target.closest(".tagchip");
    if (chip) {
      S.tag = chip.dataset.tag || null;
      paintTags();
      if (typeof render === "function") render();
      return;
    }
    if (e.target.closest(".nav")) {
      if (S.tag) {
        S.tag = null;
        paintTags();
      }
    }
  });

  let tagTarget = null;
  function novaEditTags(app) {
    tagTarget = app;
    const box = $("#tagDlg");
    if (!box) return;
    $("#tagTitle").textContent = "标签 · " + app.name;
    $("#tagInput").value = (app.tags || []).join(" ");
    const pool = allTags().map((t) => t[0]).join("、");
    $("#tagPool").textContent = pool || "（还没有）";
    box.hidden = false;
    setTimeout(() => $("#tagInput").focus(), 30);
  }

  function saveTags() {
    const box = $("#tagDlg");
    const raw = $("#tagInput").value || "";
    const tags = raw
      .split(/[\s,，、]+/)
      .map((t) => t.trim())
      .filter(Boolean)
      .slice(0, 8);
    const id = tagTarget ? tagTarget.id : "";
    api2("/api/library/tag", { method: "POST", body: JSON.stringify({ id, tags }) }).then((res) => {
      if (res && res.ok === false) return toast2(res.error || "保存失败", "warn");
      box.hidden = true;
      if (tagTarget) tagTarget.tags = tags;
      else if (res && res.tags) tagTarget && (tagTarget.tags = res.tags);
      toast2(tags.length ? "标签已保存" : "标签已清空", "check", 1800);
      paintTags();
      if (typeof render === "function") render();
    });
  }

  document.addEventListener("click", (e) => {
    if (!e.target.closest("#tagDlg")) return;
    if (e.target.closest("[data-dlg-close]")) {
      $("#tagDlg").hidden = true;
      return;
    }
    if (e.target.closest("#tagSave")) return saveTags();
    return null;
  });

  /* ------------------------------------------------------------ 右键动作 */
  window.novaOpenTerminal = function (app) {
    const dir = (app && (app.installDir || "")) || "";
    api2("/api/action/terminal", { method: "POST", body: JSON.stringify({ path: dir }) })
      .then((r) => {
        if (!r || r.ok === false) toast2("无法打开终端", "warn");
        else toast2("已在 " + (r.cwd || dir) + " 打开终端", "check", 2000);
      })
      .catch(() => toast2("无法打开终端", "warn"));
  };

  window.novaEditAlias = function (app) {
    ask({
      title: "改个名字",
      label: "显示名",
      value: app.name,
      input: true,
      hint: "只改 Nova 里显示的名字，不动原文件。",
    }).then((val) => {
      if (val == null) return;
      api2("/api/library/alias", { method: "POST", body: JSON.stringify({ id: app.id, alias: val }) }).then(() => {
        toast2("名称已更新", "check", 1600);
        rerender();
      });
    });
  };

  window.novaAddToScene = function (app) {
    const scenes = (S.apps || []).filter((a) => a.id.startsWith("lib-") && a.kind === "scene");
    const hint = scenes.length ? "已有场景：" + scenes.map((s) => s.name).join("、") : "还没有场景，输入个名字就会新建一个。";
    ask({
      title: "加入场景",
      label: "场景名",
      value: scenes.length ? scenes[0].name : "",
      input: true,
      hint,
    }).then((name) => {
      if (name == null || !name.trim()) return;
      const found = scenes.find((s) => s.name === name.trim());
      const label = name.trim();
      const post = (items) =>
        api2("/api/library/update", {
          method: "POST",
          body: JSON.stringify({ id: found.id.replace(HALF, ""), patch: { items } }),
        }).then(() => {
          toast2("「" + app.name + "」已加入「" + label + "」", "check", 2000);
          rerender();
        });
      if (found) return post([...(found.items || []), app.id]);
      return api2("/api/library/add", {
        method: "POST",
        body: JSON.stringify({ kind: "scene", name: label, items: [app.id] }),
      }).then(() => {
        toast2("场景「" + label + "」已创建", "check", 2000);
        rerender();
      });
    });
  };

  window.novaEditEntry = function (app) {
    if (!app.id.startsWith(HALF)) return toast2("Steam 游戏条目不支持编辑", "warn");
    const id = app.id.slice(HALF.length);
    ask({
      title: "编辑 · " + app.name,
      label: "地址 / 命令",
      value: app.installDir || app.exe || "",
      input: true,
      hint: "改完按确定保存；分类和标签在右键菜单里单独改。",
    }).then((val) => {
      if (val == null) return;
      api2("/api/library/update", { method: "POST", body: JSON.stringify({ id, patch: { target: val } }) }).then((r) => {
        toast2(r && r.ok ? "已保存" : "保存失败", r && r.ok ? "check" : "warn", 1800);
        rerender();
      });
    });
  };

  window.novaDeleteEntry = function (app) {
    ask({
      title: "删除条目",
      text: "把「" + app.name + "」从 Nova 里移除？不会动硬盘上的任何文件。",
      input: false,
      okLabel: "删除",
      danger: true,
    }).then((ok) => {
      if (!ok) return;
      const id = String(app.id).replace(HALF, "");
      api2("/api/library/remove", { method: "POST", body: JSON.stringify({ id }) }).then(() => {
        toast2("该条目已删除", "check", 1600);
        rerender();
      });
    });
  };

  window.novaUninstall = function (app) {
    ask({
      title: "卸载 " + app.name,
      text: "会调用它自己的卸载程序（和你去控制面板一样）。继续吗？",
      input: false,
      okLabel: "继续卸载",
      danger: true,
    }).then((ok) => {
      if (!ok) return;
      api2("/api/action/uninstall", { method: "POST", body: JSON.stringify({ id: app.id }) }).then((r) => {
        if (r && r.ok) toast2("卸载程序已启动", "check", 2600);
        else toast2((r && r.error) || "没找到卸载命令", "warn", 3000);
      });
    });
  };

  /* ------------------------------------------------------------ 挂载 */
  function mount() {
    const add = $("#addEntry");
    if (add) add.onclick = () => openAdd();
    paintTags();
    // 顶部提示：Ctrl+K
    if (!sessionStorage.getItem("novaPalHint")) {
      sessionStorage.setItem("novaPalHint", "1");
      setTimeout(() => toast2("按 Ctrl+K 可搜索软件、文件与页面", "bolt", 3600), 1600);
    }
  }

  const oldRender = null;
  window.novaPaintTags = paintTags;

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else setTimeout(mount, 400);
  window.novaPalette = palOpen;
})();
