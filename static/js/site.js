document.documentElement.classList.add("js-enabled");

const backToTop = document.querySelector("[data-back-to-top]");
if (backToTop) {
  const updateBackToTop = () => {
    backToTop.classList.toggle("is-visible", window.scrollY > 420);
  };
  window.addEventListener("scroll", updateBackToTop, { passive: true });
  updateBackToTop();
}

document.querySelectorAll("[data-gallery-src]").forEach((button) => {
  button.addEventListener("click", () => {
    const main = document.querySelector("#detail-image");
    if (!main) return;
    main.src = button.dataset.gallerySrc;
    main.alt = button.dataset.galleryAlt || "Фотография товара";
    document.querySelectorAll("[data-gallery-src]").forEach((thumb) => {
      thumb.setAttribute("aria-pressed", String(thumb === button));
    });
  });
});

document.querySelectorAll("[data-equipment-quiz]").forEach((form) => {
  const steps = [...form.querySelectorAll("[data-quiz-step]")];
  const previous = form.querySelector("[data-quiz-prev]");
  const next = form.querySelector("[data-quiz-next]");
  const submit = form.querySelector("[data-quiz-submit]");
  const progress = form.querySelector("[data-quiz-progress]");
  if (!steps.length || !previous || !next || !submit || !progress) return;

  let current = 0;
  form.classList.add("quiz-enhanced");

  const showStep = (index) => {
    current = index;
    steps.forEach((step, position) => {
      step.hidden = position !== index;
    });
    previous.hidden = index === 0;
    next.hidden = index === steps.length - 1;
    submit.hidden = index !== steps.length - 1;
    progress.textContent = `Вопрос ${index + 1} из ${steps.length}`;
  };

  const answered = (step) => {
    const hasAnswer = Boolean(step.querySelector("input[type=radio]:checked"));
    const error = step.querySelector("[data-quiz-error]");
    if (error) error.hidden = hasAnswer;
    if (!hasAnswer) step.querySelector("input[type=radio]")?.focus();
    return hasAnswer;
  };

  previous.addEventListener("click", () => showStep(current - 1));
  next.addEventListener("click", () => {
    if (answered(steps[current])) showStep(current + 1);
  });
  form.addEventListener("submit", (event) => {
    const missing = steps.findIndex((step) => !step.querySelector("input[type=radio]:checked"));
    if (missing !== -1) {
      event.preventDefault();
      showStep(missing);
      answered(steps[missing]);
    }
  });
  showStep(0);
});
