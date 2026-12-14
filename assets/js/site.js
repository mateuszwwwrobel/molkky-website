// Mobile menu toggle
document.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-menu-toggle]");
  if (!toggle) return;
  const menu = document.getElementById(toggle.getAttribute("aria-controls"));
  const open = menu.classList.toggle("hidden") === false;
  toggle.setAttribute("aria-expanded", String(open));
});
