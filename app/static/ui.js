// PPA Workbench page behaviour. Plain JavaScript, no build step. Everything is delegated from document, or
// re-run through htmx.onLoad, so it keeps working after htmx swaps a panel.
(function () {
  "use strict";
  const SVG = (d) => '<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + "</svg>";
  const CHEVRON = SVG('<path d="m6 9 6 6 6-6"/>');
  const CHECK = SVG('<path d="M20 6 9 17l-5-5"/>');
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // ---------------------------------------------------------------- toast
  let toastTimer;
  function toast(msg) {
    const t = $("#toast");
    if (!t) { alert(msg); return; }
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 6000);
  }
  window.toast = toast;

  document.addEventListener("htmx:responseError", (e) => {
    const xhr = e.detail.xhr;
    let msg = "Something went wrong (" + xhr.status + ").";
    try {
      const d = JSON.parse(xhr.responseText).detail;
      if (typeof d === "string") msg = d;
      else if (Array.isArray(d) && d[0] && d[0].msg) msg = d[0].msg;
    } catch (_) { /* not JSON: keep the generic message */ }
    toast(msg);
  });
  document.addEventListener("htmx:sendError", () => toast("Could not reach the workbench. Is it still running?"));

  // ---------------------------------------------------------------- dropdowns
  // A native <select data-select> stays in the form (hidden by CSS) so htmx and form posts work unchanged;
  // a button and a popover list stand in for it. data-options="#tpl" fills the options from a shared
  // <template> the first time the list opens, and data-v holds the current value until then.
  let openMenu = null;

  function fillOptions(sel) {
    if (!sel.dataset.options || sel.dataset.filled) return;
    const tpl = $(sel.dataset.options);
    if (!tpl) return;
    const v = sel.dataset.v || sel.value;
    sel.innerHTML = tpl.innerHTML;
    sel.value = v;
    sel.dataset.filled = "1";
  }

  function labelOf(sel) {
    const o = sel.options[sel.selectedIndex];
    return o ? o.textContent.trim() : "Choose";
  }

  function enhance(sel) {
    if (sel.dataset.enhanced) return;
    sel.dataset.enhanced = "1";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "select";
    btn.setAttribute("aria-haspopup", "listbox");
    btn.setAttribute("aria-expanded", "false");
    if (sel.getAttribute("aria-label")) btn.setAttribute("aria-label", sel.getAttribute("aria-label"));
    btn.disabled = sel.disabled;
    btn.innerHTML = "<span></span>" + CHEVRON;
    btn.firstChild.textContent = labelOf(sel);
    sel.insertAdjacentElement("afterend", btn);
    sel.tabIndex = -1;
    sel._button = btn;
    btn._select = sel;
    btn.addEventListener("click", () => (openMenu && openMenu._button === btn ? closeMenu() : openSelect(sel)));
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); openSelect(sel); }
    });
  }

  function closeMenu(refocus) {
    if (!openMenu) return;
    const b = openMenu._button;
    openMenu.remove();
    openMenu = null;
    b.setAttribute("aria-expanded", "false");
    if (refocus) b.focus();
  }

  function pick(sel, value) {
    const changed = sel.value !== value;
    sel.value = value;
    sel.dataset.v = value;
    sel._button.firstChild.textContent = labelOf(sel);
    closeMenu(true);
    if (!changed) return;
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function openSelect(sel) {
    closeMenu();
    fillOptions(sel);
    const btn = sel._button;
    const menu = document.createElement("div");
    menu.className = "select-menu";
    menu.setAttribute("role", "listbox");
    menu._button = btn;
    let group = null;
    const items = [];
    Array.from(sel.options).forEach((o) => {
      const g = o.dataset.group || (o.parentElement.tagName === "OPTGROUP" ? o.parentElement.label : null);
      if (g && g !== group) {
        group = g;
        const h = document.createElement("div");
        h.className = "select-group";
        h.textContent = g;
        menu.appendChild(h);
      }
      const it = document.createElement("button");
      it.type = "button";
      it.setAttribute("role", "option");
      it.setAttribute("aria-selected", o.value === sel.value ? "true" : "false");
      it.dataset.value = o.value;
      it.innerHTML = "<span></span>" + CHECK;
      it.firstChild.textContent = o.textContent.trim();
      it.addEventListener("click", () => pick(sel, o.value));
      menu.appendChild(it);
      items.push(it);
    });
    if (items.length > 12) {
      const s = document.createElement("input");
      s.type = "search";
      s.className = "select-search";
      s.placeholder = "Search";
      s.setAttribute("aria-label", "Search the list");
      s.addEventListener("input", () => {
        const q = s.value.toLowerCase();
        items.forEach((it) => { it.hidden = q && !it.textContent.toLowerCase().includes(q); });
        $$(".select-group", menu).forEach((h) => {
          let n = h.nextElementSibling, any = false;
          while (n && !n.classList.contains("select-group")) { if (!n.hidden) any = true; n = n.nextElementSibling; }
          h.hidden = !any;
        });
      });
      s.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown") { e.preventDefault(); const f = items.find((i) => !i.hidden); if (f) f.focus(); }
        if (e.key === "Enter") { e.preventDefault(); const f = items.find((i) => !i.hidden); if (f) f.click(); }
      });
      menu.prepend(s);
    }
    menu.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeMenu(true); return; }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      e.preventDefault();
      const vis = items.filter((i) => !i.hidden);
      const i = vis.indexOf(document.activeElement);
      const next = e.key === "ArrowDown" ? vis[Math.min(i + 1, vis.length - 1)] : vis[Math.max(i - 1, 0)];
      if (next) next.focus();
    });
    document.body.appendChild(menu);
    // place it under the button, or above when there is no room below
    const r = btn.getBoundingClientRect();
    menu.style.minWidth = Math.max(r.width, 220) + "px";
    menu.style.left = Math.min(r.left, window.innerWidth - menu.offsetWidth - 8) + "px";
    const below = window.innerHeight - r.bottom - 8;
    if (below < Math.min(menu.offsetHeight, 240) && r.top > below) {
      menu.style.maxHeight = Math.min(340, r.top - 12) + "px";
      menu.style.top = (r.top - 4 - menu.offsetHeight) + "px";
    } else {
      menu.style.maxHeight = Math.min(340, below) + "px";
      menu.style.top = (r.bottom + 4) + "px";
    }
    btn.setAttribute("aria-expanded", "true");
    openMenu = menu;
    const cur = items.find((i) => i.getAttribute("aria-selected") === "true");
    const s = $(".select-search", menu);
    (s || cur || items[0] || menu).focus();
    if (cur) cur.scrollIntoView({ block: "nearest" });
  }

  document.addEventListener("mousedown", (e) => {
    if (openMenu && !openMenu.contains(e.target) && !openMenu._button.contains(e.target)) closeMenu();
  });
  window.addEventListener("resize", () => closeMenu());
  document.addEventListener("scroll", (e) => { if (openMenu && !openMenu.contains(e.target)) closeMenu(); }, true);
  document.addEventListener("htmx:beforeSwap", () => closeMenu());

  function init(root) {
    $$("select[data-select]", root).forEach(enhance);
    if (root.matches && root.matches("select[data-select]")) enhance(root);
    mapFilter();
    const box = $("#mapgrid");
    if (box && map.back) { box.scrollTop = map.top; box.scrollLeft = map.left; map.back = false; }   // rows have their final height now
  }

  // ---------------------------------------------------------------- evidence drawer
  // Links inside the drawer that open more evidence keep a trail, so Back returns to the figure you came from.
  let trail = [];        // [{url, label}] of the pages behind the current one
  let current = null;    // {url, label} of the page showing now
  let navigating = false;

  function drawerLabel() {
    const h = $("#drawer-body [data-ev-label]");
    return h ? h.dataset.evLabel : "previous evidence";
  }

  function renderTrail() {
    const back = $("#drawer-back"), nav = $("#drawer-trail");
    if (!back || !nav) return;
    const prev = trail[trail.length - 1];
    back.hidden = !prev;
    if (prev) back.querySelector("span").textContent = "Back to " + prev.label;
    nav.hidden = trail.length === 0;
    nav.innerHTML = "";
    trail.forEach((t, i) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = t.label;
      b.addEventListener("click", () => goTo(i));
      nav.appendChild(b);
      nav.appendChild(document.createTextNode("›"));
    });
    if (trail.length && current) {
      const here = document.createElement("span");
      here.className = "here";
      here.textContent = current.label;
      nav.appendChild(here);
    }
  }

  function goTo(i) {
    const t = trail[i];
    trail = trail.slice(0, i);
    navigating = true;
    htmx.ajax("GET", t.url, { target: "#drawer-body", swap: "innerHTML" });
  }

  window.closeDrawer = function () {
    document.body.classList.remove("drawer-open");
    const d = $("#drawer");
    if (d) d.setAttribute("aria-hidden", "true");
    $$(".cell.on").forEach((c) => c.classList.remove("on"));
    trail = [];
    current = null;
    renderTrail();
  };

  document.addEventListener("click", (e) => {
    if (e.target.closest("#drawer-back") && trail.length) goTo(trail.length - 1);
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || openMenu) return;
    if (document.body.classList.contains("drawer-open") && !$("dialog[open]")) window.closeDrawer();
  });

  document.addEventListener("htmx:beforeRequest", (e) => {
    const t = e.detail.target;
    if (!t || t.id !== "drawer-body") return;
    const el = e.detail.elt;
    if (navigating) return;
    if (el && el.closest && el.closest("#drawer") && current) trail.push(current);
    else trail = [];
    if (el && el.classList && el.classList.contains("cell")) {
      $$(".cell.on").forEach((c) => c.classList.remove("on"));
      el.classList.add("on");
    } else if (!(el && el.closest && el.closest("#drawer"))) {
      $$(".cell.on").forEach((c) => c.classList.remove("on"));
    }
  });

  document.addEventListener("htmx:afterSwap", (e) => {
    const t = e.detail.target;
    if (!t || t.id !== "drawer-body") return;
    navigating = false;
    const path = (e.detail.pathInfo && (e.detail.pathInfo.finalRequestPath || e.detail.pathInfo.requestPath)) ||
      (e.detail.xhr && e.detail.xhr.responseURL) || "";
    current = { url: path, label: drawerLabel() };
    renderTrail();
    document.body.classList.add("drawer-open");
    const d = $("#drawer");
    if (d) d.setAttribute("aria-hidden", "false");
    t.scrollTop = 0;
    // centre each preview on the figure being checked
    $$(".xl, .pdfwin", t).forEach((box) => {
      const el = $(".x-focus, .fig.focus, .hl.focus", box);
      if (!el) return;
      const b = box.getBoundingClientRect(), r = el.getBoundingClientRect();
      box.scrollTop += (r.top - b.top) - box.clientHeight / 2 + r.height / 2;
      box.scrollLeft += (r.left - b.left) - box.clientWidth / 2 + r.width / 2;
    });
  });
  document.addEventListener("htmx:responseError", (e) => {
    if (e.detail.target && e.detail.target.id === "drawer-body") navigating = false;
  });

  // A source chip in the evidence scrolls to the card that shows that file and sheet or page.
  window.showSource = function (chip) {
    const body = $("#drawer-body") || document;
    const cards = $$(".srccard", body);
    const f = chip.dataset.file, k = chip.dataset.key;
    const card = cards.find((c) => c.dataset.file === f && c.dataset.key === k) ||
      cards.find((c) => c.dataset.file === f) || cards[0];
    if (!card) return;
    card.scrollIntoView({ behavior: "smooth", block: "start" });
    card.classList.remove("flash");
    void card.offsetWidth;
    card.classList.add("flash");
    setTimeout(() => card.classList.remove("flash"), 1400);
  };

  // Document viewer: jump to a highlighted figure and pulse it.
  window.flash = function (id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
    if (el.animate) {
      el.animate([{ boxShadow: "0 0 0 4px rgba(79,45,127,.6)" }, { boxShadow: "0 0 0 0 rgba(79,45,127,0)" }], { duration: 1400 });
    }
  };

  // ---------------------------------------------------------------- mapping grid: filter, search, place
  const map = { f: "", q: "", top: 0, left: 0 };      // kept while the grid is redrawn after a change
  function mapFilter() {
    const panel = $("#mappings-panel"), q = $("#map-q"), box = $("#mapgrid");
    if (!panel || !q || !box) return;
    const chips = $$(".chipbtn", panel);
    if (!map.f) map.f = new URLSearchParams(location.search).get("tab") || "all";
    if (!chips.some((c) => c.dataset.f === map.f)) map.f = "all";
    chips.forEach((c) => c.setAttribute("aria-pressed", c.dataset.f === map.f ? "true" : "false"));
    const text = map.q.toLowerCase(), plain = map.f === "all" && !text;
    let shown = 0;
    $$("tbody.grp", box).forEach((g) => {
      let n = 0;
      $$("tr[data-line]", g).forEach((tr) => {
        const ok = (map.f === "all" || tr.dataset[map.f] === "1") && (!text || tr.dataset.text.includes(text));
        tr.hidden = !ok;
        if (ok) n += 1;
      });
      const sum = $("tr.sum", g);
      if (sum) sum.hidden = n !== $$("tr[data-line]", g).length;       // a total only under all of its lines
      g.hidden = !n;
      shown += n;
    });
    $$("tbody.sec", box).forEach((s) => {
      let n = s.nextElementSibling, any = false;
      while (n && n.classList.contains("grp")) { any = any || !n.hidden; n = n.nextElementSibling; }
      s.hidden = !any;
    });
    $("tbody.none", box).hidden = plain || shown > 0;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("#mappings-panel .chipbtn");
    if (!b) return;
    map.f = b.dataset.f;
    mapFilter();
    $("#mapgrid").scrollTop = 0;
  });
  document.addEventListener("input", (e) => { if (e.target.id === "map-q") { map.q = e.target.value; mapFilter(); } });
  document.addEventListener("htmx:beforeSwap", () => {
    const box = $("#mapgrid");
    if (box) { map.top = box.scrollTop; map.left = box.scrollLeft; map.typing = document.activeElement === $("#map-q"); }
  });
  document.addEventListener("htmx:afterSwap", () => {
    const box = $("#mapgrid"), q = $("#map-q");
    if (!box) return;
    if (q && map.q && q.value !== map.q) q.value = map.q;
    if (q && map.typing && document.activeElement !== q) { q.focus(); q.setSelectionRange(q.value.length, q.value.length); }
    mapFilter();
    box.scrollTop = map.top;
    box.scrollLeft = map.left;
    map.back = true;
  });

  // ---------------------------------------------------------------- upload drop zone
  function sendFiles(drop, files) {
    const max = parseInt(drop.dataset.maxFiles || "0", 10);
    const mb = parseFloat(drop.dataset.maxMb || "0");
    if (!files || !files.length) return;
    if (max >= 0 && files.length > max) {
      toast(max > 0 ? "This deal can take " + max + " more file" + (max === 1 ? "" : "s") + "." :
        "This deal already has the most files allowed. Remove one first.");
      return;
    }
    const big = Array.from(files).find((f) => mb && f.size > mb * 1024 * 1024);
    if (big) { toast(big.name + " is larger than " + mb + " MB."); return; }
    const input = $("input[type=file]", drop);
    if (input.files !== files) input.files = files;
    drop.classList.add("busy");
    drop.closest("form").requestSubmit();
  }
  document.addEventListener("change", (e) => {
    const drop = e.target.closest && e.target.closest("#drop");
    if (drop && e.target.type === "file") sendFiles(drop, e.target.files);
  });
  ["dragenter", "dragover"].forEach((ev) => document.addEventListener(ev, (e) => {
    const d = e.target.closest && e.target.closest("#drop");
    if (d) { e.preventDefault(); d.classList.add("over"); }
  }));
  document.addEventListener("dragleave", (e) => {
    const d = e.target.closest && e.target.closest("#drop");
    if (d && !d.contains(e.relatedTarget)) d.classList.remove("over");
  });
  document.addEventListener("drop", (e) => {
    const d = e.target.closest && e.target.closest("#drop");
    if (!d) return;
    e.preventDefault();
    d.classList.remove("over");
    sendFiles(d, e.dataTransfer.files);
  });

  // ---------------------------------------------------------------- dialogs: a click on the backdrop closes
  document.addEventListener("click", (e) => {
    if (e.target.tagName === "DIALOG" && e.target.open) {
      const r = e.target.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      if (!inside) e.target.close();
    }
  });

  // ---------------------------------------------------------------- start
  if (window.htmx) htmx.onLoad(init);
  if (document.readyState !== "loading") init(document);
  else document.addEventListener("DOMContentLoaded", () => init(document));
})();
