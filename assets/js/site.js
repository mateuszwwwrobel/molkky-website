// Mobile menu toggle
document.addEventListener("click", (event) => {
  const toggle = event.target.closest("[data-menu-toggle]");
  if (!toggle) return;
  const menu = document.getElementById(toggle.getAttribute("aria-controls"));
  const open = menu.classList.toggle("hidden") === false;
  toggle.setAttribute("aria-expanded", String(open));
});

// Teammate picker on the tournament registration form
document.addEventListener("click", (event) => {
  const add = event.target.closest("[data-pick-player]");
  if (add) {
    const picker = add.closest("[data-player-picker]");
    const list = picker.querySelector("[data-picked]");
    const max = Number(picker.dataset.max);
    if (list.querySelectorAll("[data-picked-player]").length >= max) return;
    const template = picker.querySelector("template");
    const chip = template.content.firstElementChild.cloneNode(true);
    chip.querySelector("input").value = add.dataset.id;
    chip.querySelector("[data-name]").textContent = add.dataset.name;
    list.appendChild(chip);
    picker.querySelector("input[type=search]").value = "";
    picker.querySelector("[data-results]").innerHTML = "";
    return;
  }
  const remove = event.target.closest("[data-remove-player]");
  if (remove) remove.closest("[data-picked-player]").remove();
});
