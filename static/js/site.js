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
