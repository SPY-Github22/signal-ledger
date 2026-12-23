"use strict";

(() => {
  const filters = document.querySelector(".filters");
  const buttons = [...filters.querySelectorAll("button")];
  const rows = [...document.querySelectorAll(".reading")];
  const empty = document.getElementById("empty");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      const filter = button.dataset.filter;
      for (const row of rows) row.hidden = filter !== "all" && row.dataset.filterGroup !== filter;
      for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
      empty.hidden = rows.some((row) => !row.hidden);
    });
  }
  filters.hidden = false;
})();
