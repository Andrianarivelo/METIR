"use strict";
// Unknown-duration requests get a moving indicator only. Keep the true
// percentages for measured backend milestones and simultaneous injections.
const activity = (() => {
  const active = new Set();
  const paint = () => {
    document.body.classList.toggle("awaiting", active.size > 0);
  };
  function begin() {
    const item = {};
    // Most loopback reads finish in a frame. Avoid flashing between polls.
    const timer = setTimeout(() => {
      active.add(item);
      paint();
    }, 120);
    return () => {
      clearTimeout(timer);
      if (active.delete(item)) paint();
    };
  }
  function job(step, percent) {
    const progress = $("#job-progress");
    if (!progress) return;
    progress.value = Math.max(progress.value, percent);
    $("#job-label").textContent = step;
    $("#job-percent").textContent = Math.floor(progress.value) + "%";
    const history = $("#job-history");
    const phase = step.split(" · ")[0];
    if (history.lastElementChild?.textContent !== phase) {
      const row = document.createElement("li");
      row.textContent = phase;
      history.append(row);
      if (history.children.length > 4) history.firstElementChild.remove();
    }
  }
  return { begin, job };
})();
