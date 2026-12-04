/* Page behaviour: table views, sortable tables, confirmations, keep-the-frame on filter changes. */
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-table-toggle]").forEach(btn => {
      btn.addEventListener("click", () => {
        const wrap = document.getElementById(btn.dataset.tableToggle + "-table");
        if (!wrap) return;
        const on = wrap.classList.toggle("on");
        btn.textContent = on ? "Hide table" : "Table view";
      });
    });

    document.querySelectorAll("[data-confirm]").forEach(b => {
      b.addEventListener("click", e => { if (!confirm(b.dataset.confirm)) e.preventDefault(); });
    });

    // Filters re-render the page; keep the current frame visible at reduced opacity meanwhile.
    document.querySelectorAll("[data-keepframe]").forEach(a => {
      a.addEventListener("click", () => document.querySelectorAll(".chart, .tiles").forEach(n => n.classList.add("loading")));
    });

    document.querySelectorAll("table.sortable").forEach(table => {
      const ths = [...table.tHead.rows[0].cells];
      ths.forEach((th, col) => {
        th.tabIndex = 0;
        const sort = () => {
          const asc = th.getAttribute("aria-sort") === "descending";
          ths.forEach(t => t.removeAttribute("aria-sort"));
          th.setAttribute("aria-sort", asc ? "ascending" : "descending");
          const body = table.tBodies[0];
          const val = tr => {
            const cell = tr.cells[col];
            const raw = cell.dataset.sort ?? cell.textContent.replace(/[,%↑↓\s]/g, "");
            const n = parseFloat(raw);
            return isNaN(n) ? cell.textContent.trim().toLowerCase() : n;
          };
          [...body.rows].sort((a, b) => {
            const x = val(a), y = val(b);
            const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
            return asc ? c : -c;
          }).forEach(r => body.appendChild(r));
        };
        th.addEventListener("click", sort);
        th.addEventListener("keydown", e => { if (e.key === "Enter") sort(); });
      });
    });
  });
})();
