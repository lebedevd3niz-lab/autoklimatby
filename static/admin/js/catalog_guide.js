document.addEventListener("DOMContentLoaded", () => {
  const guide = document.querySelector("[data-catalog-guide]");
  if (!guide) return;

  const steps = [...guide.querySelectorAll("[data-guide-step]")];
  const tracker = guide.querySelector("[data-guide-tracker]");
  const progress = guide.querySelector("[data-guide-progress]");
  const bar = guide.querySelector("[data-guide-bar]");
  const reset = guide.querySelector("[data-guide-reset]");
  if (!steps.length || !tracker || !progress || !bar || !reset) return;

  const storageKey = `autoklimatby-admin-guide-v1:${guide.dataset.guideUser}`;
  let completed = new Set();
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (Array.isArray(saved)) {
      completed = new Set(
        saved.filter((index) => Number.isInteger(index) && index >= 0 && index < steps.length)
      );
    }
  } catch (_) {
    // The guide stays usable when local storage is unavailable or corrupt.
  }

  const buttons = steps.map((step, index) => {
    const heading = step.querySelector("h3");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "guide-complete";
    button.addEventListener("click", () => {
      if (completed.has(index)) {
        completed.delete(index);
      } else {
        completed.add(index);
      }
      update();
      if (completed.has(index)) {
        const next = steps.find((_, position) => position > index && !completed.has(position));
        if (next) {
          const nextHeading = next.querySelector("h3");
          nextHeading.tabIndex = -1;
          nextHeading.scrollIntoView({
            behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
            block: "center",
          });
          nextHeading.focus({ preventScroll: true });
        }
      }
    });
    step.appendChild(button);
    return { button, heading };
  });

  function update() {
    steps.forEach((step, index) => {
      const done = completed.has(index);
      const { button, heading } = buttons[index];
      step.classList.toggle("is-complete", done);
      button.textContent = done ? "Снять отметку" : "Отметить выполненным";
      button.setAttribute("aria-pressed", String(done));
      button.setAttribute("aria-label", `${button.textContent}: ${heading.textContent}`);
    });
    progress.textContent = `Отмечено ${completed.size} из ${steps.length} шагов`;
    bar.max = steps.length;
    bar.value = completed.size;
    bar.textContent = progress.textContent;
    try {
      localStorage.setItem(storageKey, JSON.stringify([...completed]));
    } catch (_) {
      // The visible checklist still works for the current page.
    }
  }

  reset.addEventListener("click", () => {
    completed.clear();
    update();
    steps[0].scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "center",
    });
  });
  tracker.hidden = false;
  update();
});
