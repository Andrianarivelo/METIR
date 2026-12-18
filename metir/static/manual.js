"use strict";
// Filter complete chapters so a matching term always retains the instructions
// around it. All data, including each walkthrough, comes from this installation.
const search = document.querySelector("input");
const headings = [...document.querySelectorAll("main h2")];
const links = [...document.querySelectorAll("nav a")];
const sections = headings.map((h) => {
  const section = document.createElement("section");
  h.before(section);
  section.append(h);
  while (
    section.nextElementSibling &&
    !section.nextElementSibling.matches("h2,#no-match")
  )
    section.append(section.nextElementSibling);
  return section;
});
function active() {
  let index = headings.findLastIndex(
    (h) => !h.parentElement.hidden && h.getBoundingClientRect().top <= 65,
  );
  links.forEach((a, i) => a.classList.toggle("active", i === index));
}
addEventListener("scroll", active, { passive: true });
search.oninput = () => {
  const q = search.value.toLowerCase().trim();
  for (const el of document.querySelector("main").children) {
    if (el.tagName === "SECTION" || el.id === "no-match") break;
    el.hidden = !!q;
  }
  sections.forEach((section, i) => {
    const match = section.textContent.toLowerCase().includes(q);
    section.hidden = !match;
    links[i].parentElement.hidden = !match;
  });
  document.querySelector("#no-match").hidden = sections.some((s) => !s.hidden);
  window.scrollTo(0, 0);
  active();
};
// A native Qt window may not grant a page's fullscreen request. Zoom
// inside this document so Escape always returns to the current paragraph.
const zoom = document.createElement("dialog");
zoom.innerHTML = '<button autofocus>Close</button><img alt="">';
document.body.append(zoom);
zoom.onclick = () => zoom.close();
for (const img of document.querySelectorAll("main img")) {
  img.title = "Click to enlarge";
  img.tabIndex = 0;
  img.onclick = () => {
    const large = zoom.querySelector("img");
    large.src = img.src;
    large.alt = img.alt;
    zoom.showModal();
  };
  img.onkeydown = (e) => {
    if (e.key === "Enter") img.click();
  };
}
active();
