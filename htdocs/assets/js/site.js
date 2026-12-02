(() => {
  "use strict";

  const header = document.querySelector("[data-header]");
  const body = document.body;
  const menuOpenLabel = body.dataset.menuOpenLabel || "Ouvrir le menu";
  const menuCloseLabel = body.dataset.menuCloseLabel || "Fermer le menu";
  const youtubeFallbackTitle = body.dataset.youtubeTitle || "Vidéo YouTube";
  const toggle = document.querySelector(".menu-toggle");
  const mobilePanel = document.getElementById("mobile-nav");

  const updateHeader = () => header?.classList.toggle("is-scrolled", window.scrollY > 16);
  updateHeader();
  addEventListener("scroll", updateHeader, { passive: true });

  const closeMenu = () => {
    if (!toggle || !mobilePanel) return;
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-label", menuOpenLabel);
    mobilePanel.hidden = true;
    document.body.classList.remove("menu-open");
  };

  toggle?.addEventListener("click", () => {
    if (!mobilePanel) return;
    const opening = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(opening));
    toggle.setAttribute("aria-label", opening ? menuCloseLabel : menuOpenLabel);
    mobilePanel.hidden = !opening;
    document.body.classList.toggle("menu-open", opening);
  });
  mobilePanel?.querySelectorAll("a").forEach(link => link.addEventListener("click", closeMenu));
  addEventListener("keydown", event => { if (event.key === "Escape") closeMenu(); });

  document.querySelectorAll("[data-year]").forEach(node => { node.textContent = String(new Date().getFullYear()); });

  // Le paquet peut être livré sans photos : les cadres restent élégants jusqu’à l’ajout des médias.
  // On exclut l'image de la fenêtre d'agrandissement : elle n'a volontairement pas de
  // src au chargement (elle est vide tant qu'aucune photo n'est ouverte), ce qui la
  // faisait passer à tort pour "en erreur" et la cachait définitivement (hidden=true)
  // avant même le premier clic.
  document.querySelectorAll("img:not([data-lightbox-image])").forEach(image => {
    image.addEventListener("error", () => {
      const frame = image.closest(".hero-shot, .niche-star, .project-images figure, .image-button, .media-card-photo");
      frame?.classList.add("is-missing");
      image.hidden = true;
    }, { once: true });
    if (image.complete && image.naturalWidth === 0) image.dispatchEvent(new Event("error"));
  });

  // Filtres partagés par les galeries photo et vidéo.
  document.querySelectorAll("[data-filters]").forEach(group => {
    const buttons = [...group.querySelectorAll("[data-filter]")];
    const scope = group.closest("section") || document;
    const items = [...scope.querySelectorAll("[data-gallery] > [data-category]")];
    const counter = scope.querySelector("[data-result-count]");
    const empty = scope.querySelector("[data-empty]");

    const apply = value => {
      let shown = 0;
      items.forEach(item => {
        const visible = value === "all" || item.dataset.category === value;
        item.hidden = !visible;
        if (visible) shown += 1;
      });
      buttons.forEach(button => {
        const active = button.dataset.filter === value;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", String(active));
      });
      if (counter) counter.textContent = String(shown);
      if (empty) empty.hidden = shown !== 0;
      const url = new URL(location.href);
      if (value === "all") url.searchParams.delete("cat"); else url.searchParams.set("cat", value);
      history.replaceState({}, "", url);
    };

    buttons.forEach(button => button.addEventListener("click", () => apply(button.dataset.filter || "all")));
    const initial = new URL(location.href).searchParams.get("cat");
    apply(buttons.some(button => button.dataset.filter === initial) ? initial : "all");
  });

  // Lightbox accessible.
  const dialog = document.querySelector("[data-lightbox]");
  const dialogImage = dialog?.querySelector("[data-lightbox-image]");
  const dialogCaption = dialog?.querySelector("[data-lightbox-caption]");
  let lastTrigger = null;

  const openLightbox = trigger => {
    if (!dialog || !dialogImage || !trigger.dataset.lightboxSrc) return;
    lastTrigger = trigger;
    dialogImage.hidden = false;
    dialogImage.src = trigger.dataset.lightboxSrc;
    dialogImage.alt = trigger.dataset.lightboxAlt || "";
    if (dialogCaption) dialogCaption.textContent = trigger.dataset.lightboxAlt || "";
    dialog.showModal();
  };
  const closeLightbox = () => {
    if (!dialog?.open) return;
    dialog.close();
    if (dialogImage) dialogImage.src = "";
    lastTrigger?.focus();
  };

  document.addEventListener("click", event => {
    const explicit = event.target.closest("[data-lightbox-src]");
    if (explicit) { openLightbox(explicit); return; }
    const image = event.target.closest("img[data-full]");
    if (image) {
      openLightbox({ dataset: { lightboxSrc: image.dataset.full, lightboxAlt: image.alt }, focus: () => image.focus?.() });
    }
  });
  dialog?.querySelector("[data-lightbox-close]")?.addEventListener("click", closeLightbox);
  dialog?.addEventListener("click", event => { if (event.target === dialog) closeLightbox(); });

  // Les iframes YouTube sont injectées uniquement après consentement implicite par clic.
  document.querySelectorAll("[data-youtube]").forEach(container => {
    container.querySelector("[data-video-play]")?.addEventListener("click", () => {
      const id = container.dataset.youtube;
      if (!id) return;
      const iframe = document.createElement("iframe");
      iframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0&modestbranding=1`;
      iframe.title = container.dataset.title || youtubeFallbackTitle;
      iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
      iframe.referrerPolicy = "strict-origin-when-cross-origin";
      iframe.allowFullscreen = true;
      container.replaceChildren(iframe);
    }, { once: true });
  });

  // Compteur de caractères et présélection des formulaires depuis l'URL.
  document.querySelectorAll("[data-contact-form]").forEach(form => {
    const textarea = form.querySelector("textarea[maxlength]");
    const count = form.querySelector("[data-char-count]");
    const refresh = () => { if (textarea && count) count.textContent = String(textarea.value.length); };
    textarea?.addEventListener("input", refresh);
    refresh();

    const params = new URL(location.href).searchParams;
    ["service", "pack"].forEach(name => {
      const value = params.get(name);
      const field = form.elements.namedItem(name);
      if (value && field instanceof HTMLSelectElement) {
        const match = [...field.options].find(option => option.value.toLowerCase().includes(value.toLowerCase()));
        if (match) field.value = match.value;
      }
      if (value && field instanceof HTMLInputElement) field.value = value;
    });
  });

  // Révélation douce au défilement. La classe "reveal" n'est posée que par ce
  // script : si le JS ne charge pas, le contenu reste pleinement visible.
  const revealTargets = document.querySelectorAll(
    ".service-card, .media-card, .video-card, .project-row, .process li, " +
    ".price-card, .other-universe, .faq details, .niche-faq details, " +
    ".gallery-card, .universe-signature, .niche-editorial, .about-grid > div"
  );
  if (revealTargets.length) {
    if ("IntersectionObserver" in window && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const io = new IntersectionObserver(entries => {
        entries.forEach(entry => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-revealed");
          io.unobserve(entry.target);
        });
      }, { threshold: .14, rootMargin: "0px 0px -40px 0px" });
      revealTargets.forEach(el => { el.classList.add("reveal"); io.observe(el); });
    } else {
      revealTargets.forEach(el => el.classList.add("reveal", "is-revealed"));
    }
  }
})();

// Finitions de navigation premium, limitées aux pages niches.
document.addEventListener("DOMContentLoaded", () => {
  document.body.classList.add("is-page-ready");
  if (!document.querySelector(".niche-page")) return;
  if (matchMedia("(pointer: fine)").matches && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const dot = document.createElement("span");
    dot.className = "premium-cursor";
    dot.setAttribute("aria-hidden", "true");
    document.body.append(dot);
    addEventListener("mousemove", event => {
      dot.style.transform = `translate3d(${event.clientX}px,${event.clientY}px,0) translate(-50%,-50%)`;
      dot.classList.add("is-visible");
    }, { passive: true });
    document.querySelectorAll("a, button, summary").forEach(node => {
      node.addEventListener("mouseenter", () => dot.classList.add("is-active"));
      node.addEventListener("mouseleave", () => dot.classList.remove("is-active"));
    });
  }
  document.querySelectorAll('a[href]').forEach(link => link.addEventListener('click', event => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || link.target === '_blank' || url.hash && url.pathname === location.pathname) return;
    event.preventDefault();
    document.body.classList.add('is-page-leaving');
    setTimeout(() => { location.href = url.href; }, 180);
  }));
});

// Galeries longues : on montre les 12 premières réalisations, puis un bouton
// « Voir plus ». Sans JavaScript, tout reste affiché.
document.querySelectorAll("[data-collapse]").forEach(grid => {
  const limit = parseInt(grid.dataset.collapse, 10) || 12;
  const items = Array.from(grid.children);
  if (items.length <= limit + 2) return;
  const hidden = items.slice(limit);
  hidden.forEach(item => { item.hidden = true; });
  const wrap = document.createElement("div");
  wrap.className = "collapse-more";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button-ghost";
  button.textContent = `${grid.dataset.moreLabel || "Voir plus"} (${hidden.length})`;
  button.addEventListener("click", () => {
    hidden.forEach(item => { item.hidden = false; item.classList.add("is-revealed"); });
    wrap.remove();
    hidden[0].querySelector("a, button")?.focus({ preventScroll: true });
  });
  wrap.append(button);
  grid.after(wrap);
});
