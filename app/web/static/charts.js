/* Small dependency-free SVG charts for the portal.
   Rules followed: one y-axis, thin marks, hairline grid, crosshair + tooltip on lines, per-mark tooltip on bars,
   legend for 2+ series, a table view for every line chart, labels inserted with textContent only. */
(function () {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  // Categorical slots in fixed order (reference palette). Colour follows the entity, never its rank.
  const SLOTS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
  const MODULE_ORDER = ["blog", "social", "seo", "whatsapp", "analytics", "system"];
  const ORDINAL = ["#1b64be", "#338ced", "#84b9f3"];

  const fmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
  const num = v => (v == null ? "—" : fmt.format(v));
  const pct = v => (v == null ? "—" : (v * 100).toFixed(1) + "%");
  const dLabel = (iso, long) => new Date(iso + "T00:00:00").toLocaleDateString("en-IN",
    long ? { day: "numeric", month: "short", year: "numeric", weekday: "short" } : { day: "numeric", month: "short" });

  function el(tag, attrs, parent) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs || {}) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }
  function h(tag, cls, text, parent) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    if (parent) parent.appendChild(n);
    return n;
  }
  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function pick(obj, path) { return path.split(".").reduce((o, k) => (o == null ? o : o[k]), obj); }
  function dataFor(node) {
    const src = document.getElementById(node.dataset.src);
    return src ? pick(JSON.parse(src.textContent), node.dataset.path) : null;
  }
  function tipBox(host) {
    let t = host.querySelector(".tip");
    if (!t) t = h("div", "tip", null, host);
    return t;
  }
  function placeTip(tip, host, x, y) {
    tip.style.display = "block";
    const w = tip.offsetWidth, hw = host.clientWidth;
    tip.style.left = Math.min(Math.max(0, x + 14), hw - w) + "px";
    tip.style.top = Math.max(0, y - 10) + "px";
  }

  /* Line: this period vs previous period, aligned by day index. */
  function line(node) {
    const d = dataFor(node);
    if (!d || !d.current || !d.current.length) { h("p", "muted", "Too few records to draw this trend.", node); return; }
    const cur = d.current, prev = d.previous || [];
    const weekly = d.grain === "week";
    const tLabel = iso => (weekly ? "Week of " : "") + dLabel(iso, !weekly);
    const unit = node.dataset.unit || "";
    const lc = node.dataset.labelCurrent || "This period", lp = node.dataset.labelPrevious || "Previous period";
    const legend = h("div", "legend", null, node);
    const a = h("span", null, null, legend); h("span", "key", null, a); a.append(lc);
    const b = h("span", null, null, legend); h("span", "key prev", null, b); b.append(lp);

    const W = Math.max(node.clientWidth, 320), H = 220, m = { t: 10, r: 64, b: 26, l: 44 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const max = niceMax(Math.max(...cur.map(p => p.v), ...prev.map(p => p.v)));
    const x = i => m.l + (cur.length === 1 ? iw / 2 : (i / (cur.length - 1)) * iw);
    const y = v => m.t + ih - (v / max) * ih;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img",
      "aria-label": `${unit} per day, ${lc.toLowerCase()} against ${lp.toLowerCase()}` }, node);

    const grid = el("g", { class: "grid" }, svg), axis = el("g", { class: "axis" }, svg);
    for (let i = 0; i <= 4; i++) {
      const v = (max / 4) * i, yy = y(v);
      if (i > 0) el("line", { x1: m.l, x2: m.l + iw, y1: yy, y2: yy }, grid);
      const t = el("text", { x: m.l - 8, y: yy + 4, "text-anchor": "end" }, axis); t.textContent = num(v);
    }
    el("line", { class: "baseline", x1: m.l, x2: m.l + iw, y1: y(0), y2: y(0) }, svg);
    const ticks = Math.min(6, cur.length);
    for (let k = 0; k < ticks; k++) {
      const i = Math.round((k / Math.max(1, ticks - 1)) * (cur.length - 1));
      const t = el("text", { x: x(i), y: H - 6, "text-anchor": k === 0 ? "start" : k === ticks - 1 ? "end" : "middle" }, axis);
      t.textContent = dLabel(cur[i].d);
    }
    const path = arr => arr.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
    if (prev.length) el("path", { class: "prev", d: path(prev.slice(0, cur.length)) }, svg);
    el("path", { class: "area", d: path(cur) + `L${x(cur.length - 1)},${y(0)}L${x(0)},${y(0)}Z` }, svg);
    el("path", { class: "cur", d: path(cur) }, svg);

    // Direct labels on the endpoints only.
    const sum = arr => arr.reduce((s, p) => s + p.v, 0);
    const endC = el("text", { class: "endlabel", x: m.l + iw + 6, y: y(cur[cur.length - 1].v) + 4 }, svg);
    endC.textContent = num(cur[cur.length - 1].v);

    const xh = el("line", { class: "xhair", y1: m.t, y2: m.t + ih, visibility: "hidden" }, svg);
    const dc = el("circle", { class: "dot", r: 4, visibility: "hidden" }, svg);
    const dp = el("circle", { class: "dot p", r: 3.5, visibility: "hidden" }, svg);
    const tip = tipBox(node);
    const hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent", tabindex: 0 }, svg);

    function show(i) {
      const px = x(i);
      [xh].forEach(n => { n.setAttribute("x1", px); n.setAttribute("x2", px); n.setAttribute("visibility", "visible"); });
      dc.setAttribute("cx", px); dc.setAttribute("cy", y(cur[i].v)); dc.setAttribute("visibility", "visible");
      if (prev[i]) { dp.setAttribute("cx", px); dp.setAttribute("cy", y(prev[i].v)); dp.setAttribute("visibility", "visible"); }
      tip.replaceChildren();
      h("div", "td", tLabel(cur[i].d), tip);
      const r1 = h("div", "tr", null, tip); const l1 = h("span", null, null, r1); h("span", "tk", null, l1); l1.append(lc);
      h("b", null, num(cur[i].v), r1);
      if (prev[i]) {
        const r2 = h("div", "tr", null, tip); const l2 = h("span", "muted", null, r2); h("span", "tk prev", null, l2);
        l2.append(dLabel(prev[i].d)); h("b", null, num(prev[i].v), r2);
      }
      const rect = svg.getBoundingClientRect();
      placeTip(tip, node, (px / W) * rect.width, (y(cur[i].v) / H) * rect.height + legend.offsetHeight);
    }
    function hide() { [xh, dc, dp].forEach(n => n.setAttribute("visibility", "hidden")); tip.style.display = "none"; }
    let focusI = cur.length - 1;
    hit.addEventListener("pointermove", e => {
      const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
      focusI = Math.max(0, Math.min(cur.length - 1, Math.round(((px - m.l) / iw) * (cur.length - 1))));
      show(focusI);
    });
    hit.addEventListener("pointerleave", hide);
    hit.addEventListener("focus", () => show(focusI));
    hit.addEventListener("blur", hide);
    hit.addEventListener("keydown", e => {
      if (e.key === "ArrowRight") focusI = Math.min(cur.length - 1, focusI + 1);
      else if (e.key === "ArrowLeft") focusI = Math.max(0, focusI - 1);
      else return;
      e.preventDefault(); show(focusI);
    });

    // Table view (same data, no hover needed).
    const wrap = h("div", "tablewrap", null, node); wrap.id = node.id + "-table";
    const tbl = h("table", "ctable", null, wrap), hr = h("tr", null, null, h("thead", null, null, tbl));
    [weekly ? "Week of" : "Day", lc, weekly ? "Week of (previous)" : "Day (previous)", lp].forEach(t => h("th", null, t, hr));
    const tb = h("tbody", null, null, tbl);
    cur.forEach((p, i) => {
      const tr = h("tr", null, null, tb);
      [dLabel(p.d), num(p.v), prev[i] ? dLabel(prev[i].d) : "—", prev[i] ? num(prev[i].v) : "—"].forEach(t => h("td", null, t, tr));
    });
    const tr = h("tr", null, null, tb);
    ["Total", num(sum(cur)), "", num(sum(prev))].forEach(t => h("td", null, t, tr));
  }

  /* Horizontal ranked bars with previous-period tick and change. One series → one colour. */
  function hbar(node) {
    const rows = dataFor(node);
    if (!rows || !rows.length) { h("p", "muted", "No data for this period.", node); return; }
    const max = Math.max(...rows.map(r => Math.max(r.value, r.prev || 0))) || 1;
    const box = h("div", "hbars", null, node);
    const lg = h("div", "legend", null, node);
    const a = h("span", null, null, lg); const k1 = h("span", "key box", null, a); k1.style.background = SLOTS[0]; a.append("This period");
    const b = h("span", null, null, lg); const k2 = h("span", "key box", null, b); k2.style.background = "#5f5f5f"; k2.style.width = "2px"; b.append("Previous period");
    node.insertBefore(lg, box);
    const tip = tipBox(node);
    rows.slice(0, 8).forEach(r => {
      const row = h("div", "hb-row", null, box); row.tabIndex = 0;
      h("div", "hb-name", r.name, row);
      const track = h("div", "hb-track", null, row);
      const bar = h("span", null, null, track); bar.style.width = (r.value / max * 100) + "%";
      if (r.prev) { const t = h("i", null, null, track); t.style.left = (r.prev / max * 100) + "%"; }
      const val = h("div", "hb-val", num(r.value), row);
      const dl = h("small", r.delta == null ? "muted" : r.delta >= 0 ? "up" : "down",
        r.delta == null ? (r.prev ? "no change" : "new") : (r.delta >= 0 ? "↑ " : "↓ ") + Math.round(Math.abs(r.delta) * 100) + "%", val);
      const showTip = () => {
        tip.replaceChildren();
        h("div", "td", r.name, tip);
        const r1 = h("div", "tr", null, tip); h("span", null, "This period", r1); h("b", null, num(r.value), r1);
        const r2 = h("div", "tr", null, tip); h("span", "muted", "Previous", r2); h("b", null, num(r.prev), r2);
        placeTip(tip, node, row.offsetLeft + 140, row.offsetTop + row.offsetHeight);
      };
      row.addEventListener("pointerenter", showTip); row.addEventListener("focus", showTip);
      row.addEventListener("pointerleave", () => (tip.style.display = "none"));
      row.addEventListener("blur", () => (tip.style.display = "none"));
      void dl;
    });
    if (rows.length > 8) h("p", "foot", `${rows.length - 8} smaller channels not shown.`, node);
  }

  /* Funnel: ordered stages → ordinal ramp, drop-off stated in words. */
  function funnel(node) {
    const st = dataFor(node);
    if (!st || !st.length || !st[0].value) { h("p", "muted", "No visits recorded in this period.", node); return; }
    const max = st[0].value, box = h("div", "funnel", null, node);
    let worst = null;
    st.forEach((s, i) => {
      const row = h("div", "fstage", null, box);
      h("div", null, s.stage, row);
      const bar = h("div", "fbar", null, row);
      bar.style.width = Math.max(0.6, (s.value / max) * 100) + "%";
      bar.style.background = ORDINAL[Math.min(i, ORDINAL.length - 1)];
      bar.title = `${s.stage}: ${num(s.value)}`;
      h("div", "fval", num(s.value), row);
      if (i > 0) {
        const drop = h("div", "fdrop", null, box);
        if (s.rate == null) drop.textContent = "Below reporting threshold: at least 5 records needed for a rate.";
        else {
          const lost = st[i - 1].value - s.value;
          drop.append(`${pct(s.rate)} continue · `); h("b", null, num(lost), drop); drop.append(" lost");
          if (!worst || s.rate < worst.rate) worst = { rate: s.rate, stage: s.stage };
        }
      }
    });
    if (worst) {
      const p = h("p", "foot", null, node);
      p.append("Biggest drop: before "); h("b", null, worst.stage.toLowerCase(), p); p.append(".");
    }
  }

  /* Columns for a small ordered set (position buckets). */
  function columns(node) {
    const rows = dataFor(node);
    if (!rows || !rows.length) return;
    const W = Math.max(node.clientWidth, 280), H = 180, m = { t: 18, r: 8, b: 24, l: 8 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b, max = Math.max(...rows.map(r => r.value)) || 1;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": "Queries by position band" }, node);
    const bw = iw / rows.length, gap = Math.min(28, bw * 0.35), tip = tipBox(node);
    el("line", { class: "baseline", x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih }, svg);
    rows.forEach((r, i) => {
      const hgt = (r.value / max) * ih, x0 = m.l + i * bw + gap / 2, w = bw - gap;
      const g = el("g", { tabindex: 0 }, svg);
      el("rect", { x: m.l + i * bw, y: m.t, width: bw, height: ih, fill: "transparent" }, g);
      const bar = el("rect", { class: "bar", x: x0, y: m.t + ih - hgt, width: w, height: Math.max(hgt, 1), rx: 4 }, g);
      const t = el("text", { x: x0 + w / 2, y: m.t + ih - hgt - 5, "text-anchor": "middle", class: "endlabel" }, svg); t.textContent = num(r.value);
      const lab = el("text", { x: x0 + w / 2, y: H - 6, "text-anchor": "middle" }, el("g", { class: "axis" }, svg)); lab.textContent = "Position " + r.name;
      const on = () => { bar.classList.add("hover"); tip.replaceChildren(); h("div", "td", "Position " + r.name, tip);
        const rr = h("div", "tr", null, tip); h("span", null, node.dataset.unit || "", rr); h("b", null, num(r.value), rr);
        const rect = svg.getBoundingClientRect(); placeTip(tip, node, ((x0 + w) / W) * rect.width, ((m.t + ih - hgt) / H) * rect.height); };
      const off = () => { bar.classList.remove("hover"); tip.style.display = "none"; };
      g.addEventListener("pointerenter", on); g.addEventListener("focus", on);
      g.addEventListener("pointerleave", off); g.addEventListener("blur", off);
    });
  }

  /* Stacked daily columns by module (model calls). Fixed module → slot mapping. */
  function stack(node) {
    const rows = dataFor(node) || [];
    if (!rows.length) { h("p", "muted", "No model calls in the last 30 days.", node); return; }
    const days = [...new Set(rows.map(r => r.d))].sort();
    const mods = MODULE_ORDER.filter(mo => rows.some(r => r.module === mo));
    const by = {}; rows.forEach(r => { (by[r.d] = by[r.d] || {})[r.module] = r.calls; });
    const totals = days.map(d => mods.reduce((s, mo) => s + ((by[d] || {})[mo] || 0), 0));
    const lg = h("div", "legend", null, node);
    mods.forEach(mo => { const s = h("span", null, null, lg); const k = h("span", "key box", null, s); k.style.background = SLOTS[MODULE_ORDER.indexOf(mo)]; s.append(mo); });
    const W = Math.max(node.clientWidth, 320), H = 180, m = { t: 8, r: 8, b: 24, l: 36 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b, max = niceMax(Math.max(...totals));
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": "Model calls per day by module" }, node);
    const grid = el("g", { class: "grid" }, svg), axis = el("g", { class: "axis" }, svg);
    for (let i = 1; i <= 3; i++) { const yy = m.t + ih - (i / 3) * ih; el("line", { x1: m.l, x2: m.l + iw, y1: yy, y2: yy }, grid);
      const t = el("text", { x: m.l - 6, y: yy + 4, "text-anchor": "end" }, axis); t.textContent = num(max * i / 3); }
    el("line", { class: "baseline", x1: m.l, x2: m.l + iw, y1: m.t + ih, y2: m.t + ih }, svg);
    const bw = iw / days.length, tip = tipBox(node);
    days.forEach((d, i) => {
      let y0 = m.t + ih; const g = el("g", { tabindex: 0 }, svg);
      el("rect", { x: m.l + i * bw, y: m.t, width: bw, height: ih, fill: "transparent" }, g);
      mods.forEach(mo => {
        const v = (by[d] || {})[mo] || 0; if (!v) return;
        const hh = (v / max) * ih;
        el("rect", { x: m.l + i * bw + 1, y: y0 - hh + 1, width: Math.max(1, bw - 2), height: Math.max(0, hh - 2), fill: SLOTS[MODULE_ORDER.indexOf(mo)] }, g);
        y0 -= hh;
      });
      const on = () => { tip.replaceChildren(); h("div", "td", dLabel(d, true), tip);
        mods.forEach(mo => { const rr = h("div", "tr", null, tip); const l = h("span", null, null, rr); const k = h("span", "tk", null, l); k.style.borderTopColor = SLOTS[MODULE_ORDER.indexOf(mo)]; l.append(mo); h("b", null, num((by[d] || {})[mo] || 0), rr); });
        const rect = svg.getBoundingClientRect(); placeTip(tip, node, ((m.l + (i + 1) * bw) / W) * rect.width, 20); };
      g.addEventListener("pointerenter", on); g.addEventListener("focus", on);
      g.addEventListener("pointerleave", () => (tip.style.display = "none"));
    });
    const lab = (i, anchor) => { const t = el("text", { x: m.l + (i + 0.5) * bw, y: H - 6, "text-anchor": anchor }, axis); t.textContent = dLabel(days[i]); };
    lab(0, "start"); if (days.length > 1) lab(days.length - 1, "end");
  }

  function capbars() {
    document.querySelectorAll(".capbar").forEach(b => {
      const spent = +b.dataset.spent, cap = b.dataset.cap === "" ? null : +b.dataset.cap, alert = +b.dataset.alert;
      const fill = b.querySelector(".fill"), tick = b.querySelector(".tick");
      if (cap == null || cap <= 0) { fill.style.width = spent > 0 ? "100%" : "0"; fill.style.opacity = ".25"; return; }
      fill.style.width = Math.min(100, (spent / cap) * 100) + "%";
      if (spent >= cap) b.classList.add("over");
      if (alert) { tick.style.display = "block"; tick.style.left = alert + "%"; }
    });
  }

  const KINDS = { line, hbar, funnel, columns, stack };
  function renderAll() {
    document.querySelectorAll("[data-chart]").forEach(n => {
      n.replaceChildren();
      try { KINDS[n.dataset.chart](n); } catch (e) { console.error(e); h("p", "muted", "This chart could not be drawn.", n); }
    });
    capbars();
  }
  document.addEventListener("DOMContentLoaded", renderAll);
  let rt; window.addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(renderAll, 150); });
})();
