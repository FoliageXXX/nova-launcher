/* ============================================================
   v350 动效层（脚本）· 只对高级模式生效
   负责四件 CSS 做不到的事：
   1) 给卡片写交错入场的序号 --i；
   2) 切页面/切分类时按方向做一次横向位移进场（WAAPI，元素级，不写全局动画名）；
   3) 点击涟漪与启动脉冲；
   4) 侧栏大栏位被点亮时的一次轻微推入。
   全部可失败降级：拿不到节点就静默跳过，绝不阻断原有逻辑。
   ============================================================ */
(() => {
  "use strict";
  const ADV = () => document.body.classList.contains("mode-advanced");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  const EASE = "cubic-bezier(0.22, 1, 0.36, 1)";
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  if (reduce.matches) return;

  /* ---------------------------------------------------------- 1. 交错序号 */
  const MAX_STAGGER = 14;
  let markQueued = false;

  function markTiles() {
    if (markQueued) return;
    markQueued = true;
    requestAnimationFrame(() => {
      markQueued = false;
      const grid = document.getElementById("grid");
      if (!grid) return;
      const q = document.getElementById("q");
      // 搜索时每敲一个字都会整体重排，这里不交错，避免连续闪
      if (q && q.value.trim()) {
        $$(".tile", grid).forEach((t) => t.style.removeProperty("--i"));
        return;
      }
      const tiles = $$(".tile", grid);
      for (let i = 0; i < tiles.length; i++) {
        if (i < MAX_STAGGER) tiles[i].style.setProperty("--i", String(i));
        else tiles[i].style.removeProperty("--i");
      }
    });
  }

  /* ---------------------------------------------------------- 2. 方向性切换 */
  const NAV_SEL = ".rail .rail-label-big, .rail .nav, .crail-chip, .advseg button, .seg-btn";

  function orderOf(target) {
    const big = target.closest(".rail .rail-label-big");
    const items = $$(".rail .rail-label-big");
    if (big) {
      const on = $(".rail .rail-label-big.on");
      if (!on || on === big) return null;
      const a = items.indexOf(on);
      const b = items.indexOf(big);
      if (a < 0 || b < 0 || a === b) return null;
      return { dx: b > a ? 18 : -18 };
    }
    const nav = target.closest(".rail .nav");
    if (nav) {
      const navs = $$(".rail .nav");
      const on = $(".rail .nav.on");
      if (!on || on === nav) return null;
      const a = navs.indexOf(on);
      const b = navs.indexOf(nav);
      if (a < 0 || b < 0 || a === b) return null;
      return { dx: b > a ? 18 : -18 };
    }
    const chip = target.closest(".crail-chip");
    if (chip) {
      const chips = $$(".crail-chip");
      const on = $(".crail-chip.on");
      if (on && on !== chip) {
        const a = chips.indexOf(on);
        const b = chips.indexOf(chip);
        if (a >= 0 && b >= 0 && a !== b) return { dx: b > a ? 18 : -18 };
      }
    }
    return { dx: 10 };
  }

  let gridAnim = null;

  function slideGrid(dir) {
    const grid = document.getElementById("grid");
    if (!grid || !dir) return;
    try {
      /* 同一个元素上只留一条位移动画：重复触发时先收掉旧的，避免两次进场打架 */
      if (gridAnim) {
        try { gridAnim.cancel(); } catch (e) {}
        gridAnim = null;
      }
      gridAnim = grid.animate(
        [
          { opacity: 0.42, transform: "translate3d(" + dir.dx + "px, 0, 0)" },
          { opacity: 1, transform: "translate3d(0, 0, 0)" },
        ],
        { duration: 460, easing: EASE }
      );
    } catch (err) {
      /* 没有 animate 就退回 CSS 那层淡入 */
    }
  }

  /* ---------------------------------------------------------- 3. 涟漪 + 启动脉冲 */
  const RIPPLE_HOST =
    ".grid .tile, .rail .rail-label-big, .rail .nav, .crail-chip, .advseg button, .advbar button:not(.advsw), .sort button";

  function ripple(host, x, y) {
    try {
      const r = host.getBoundingClientRect();
      const d = Math.max(r.width, r.height) * 1.7;
      const s = document.createElement("span");
      s.className = "mo-ripple";
      s.style.width = d + "px";
      s.style.height = d + "px";
      s.style.left = x - r.left + "px";
      s.style.top = y - r.top + "px";
      host.appendChild(s);
      setTimeout(() => s.remove(), 980);
    } catch (err) {}
  }


  document.addEventListener(
    "pointerdown",
    (e) => {
      if (!ADV() || e.button > 0) return;
      const host = e.target.closest(RIPPLE_HOST);
      if (!host) return;
      ripple(host, e.clientX, e.clientY);
    },
    true
  );

  function fallbackTarget() {
    const cands = ["#space", "#settingsPage", "#foldRow", "#mcatRow", "#grid"];
    for (const s of cands) {
      const el = document.querySelector(s);
      if (el && el.offsetHeight > 0) return el;
    }
    return null;
  }

  /* 切换后 50ms 再动：那时新内容已经重绘完，动的是"新的一页"而不是旧的 */
  function animateSwitch(nav) {
    const dir = orderOf(nav) || { dx: 10 };
    setTimeout(() => {
      const grid = document.getElementById("grid");
      if (grid && grid.offsetHeight > 0) {
        slideGrid(dir);
      } else {
        const el = fallbackTarget();
        if (!el || el === grid) return;
        try {
          el.animate(
            [
              { opacity: 0.42, transform: "translate3d(0, 8px, 0)" },
              { opacity: 1, transform: "translate3d(0, 0, 0)" },
            ],
            { duration: 460, easing: EASE }
          );
        } catch (err) {}
      }
    }, 50);
  }

  document.addEventListener(
    "click",
    (e) => {
      if (!ADV()) return;
      const tile = e.target.closest(".grid .tile");
      if (tile) {
        tile.classList.remove("mo-launch");
        void tile.offsetWidth;
        tile.classList.add("mo-launch");
        setTimeout(() => tile.classList.remove("mo-launch"), 900);
      }
      const nav = e.target.closest(NAV_SEL);
      if (!nav) return;
      animateSwitch(nav);
    },
    true
  );

  /* ---------------------------------------------------------- 4. 滚动落地 */
  const main = document.querySelector(".main");
  if (main) {
    main.addEventListener(
      "scroll",
      () => {
        document.body.classList.toggle("mo-scrolled", main.scrollTop > 6);
      },
      { passive: true }
    );
  }

  /* ---------------------------------------------------------- 启动 */
  function start() {
    if (!ADV()) return;
    const grid = document.getElementById("grid");
    if (grid) new MutationObserver(markTiles).observe(grid, { childList: true, subtree: true });
    markTiles();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(start, 60));
  } else {
    setTimeout(start, 60);
  }
})();

/* ------------------------------------------------------------------
   流光皮肤：滚动期间暂停面板底纹动画，手指停下 260ms 后继续。
   动的是背景位置，一帧一重绘；滚动时再叠上去就会拖慢手感，
   所以只在静止时让它流。
   ------------------------------------------------------------------ */
(function () {
  const main = document.querySelector(".main");
  if (!main) return;
  let timer = 0;
  main.addEventListener("scroll", () => {
    if (!document.body.classList.contains("flowskin")) return;
    if (!document.body.classList.contains("fx-pause")) document.body.classList.add("fx-pause");
    clearTimeout(timer);
    timer = setTimeout(() => document.body.classList.remove("fx-pause"), 260);
  }, { passive: true });
})();
