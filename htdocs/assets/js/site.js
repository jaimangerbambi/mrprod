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

// Bouton « Showreel » de l'en-tête : ouvre la vidéo YouTube (sans cookie)
// dans une fenêtre, uniquement au clic.
document.querySelectorAll("[data-showreel]").forEach(button => {
  button.addEventListener("click", () => {
    const id = button.dataset.showreel;
    if (!id) return;
    const dialog = document.createElement("dialog");
    dialog.className = "showreel-dialog";
    dialog.setAttribute("aria-label", button.dataset.title || "Showreel");
    const frame = document.createElement("div");
    frame.className = "showreel-frame";
    const iframe = document.createElement("iframe");
    iframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0&modestbranding=1`;
    iframe.title = button.dataset.title || "Showreel";
    iframe.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    iframe.allowFullscreen = true;
    const close = document.createElement("button");
    close.type = "button";
    close.className = "showreel-close";
    close.setAttribute("aria-label", "Fermer");
    close.textContent = "×";
    frame.append(iframe);
    dialog.append(close, frame);
    document.body.append(dialog);
    const shut = () => { dialog.close(); };
    close.addEventListener("click", shut);
    dialog.addEventListener("click", event => { if (event.target === dialog) shut(); });
    dialog.addEventListener("close", () => { dialog.remove(); button.focus(); });
    dialog.showModal();
  });
});

// Effets au défilement : bandes de texte, photos flottantes, logo, apparitions,
// phrase manifeste, et défilement « une molette = une étape » sur ordinateur.
(() => {
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const html = document.documentElement;

  // 1. Apparitions (les classes ne sont posées que si le JS tourne).
  const groups = [
    [".eyebrow", "rv"],
    [".sub-title .line, .col-title .line, .cine-contact .display .line, .testimonials h2, .page-hero h1, .contact-intro h1, .niche-editorial h2, .section-heading h2", "rv-line"],
    [".cine-heading p, .cine-contact .cine-lead, .cine-contact .cine-actions, .cine-direct, .mf-by, .testimonial-card, .page-hero > p, .contact-intro > p, .direct-contact, .contact-form, .niche-editorial p", "rv"],
    [".uni-card, .sel-item, .niche-star, .media-card", "rv-img"],
    [".client-list li", "rv-side"],
    [".nb-fig", "rv-img"],
    [".nb-label, .nb-title, .nb-text, .nb-audience, .nb-sub, .nb-list, .nb .cine-actions, .nb-pricing", "rv"],
    [".tp-card, .tp-head, .tp-intro, .tp-inc-list li, .fq-item, .fq-head p", "rv"]
  ];
  if (!reduce && "IntersectionObserver" in window) {
    const targets = [];
    groups.forEach(([sel, cls]) => document.querySelectorAll(sel).forEach(el => {
      if (el.classList.contains("reveal") || el.closest(".cine-hero") || el.classList.contains("rv") || el.classList.contains("rv-line")) return;
      el.classList.add(cls);
      const sibs = el.parentElement ? [...el.parentElement.children].filter(c => c.classList.contains(cls)) : [];
      const idx = Math.max(sibs.indexOf(el), 0);
      const order = cls === "rv-side" ? [0, 1, 1, 0][idx] ?? idx : Math.min(idx, 6);
      el.style.setProperty("--d", `${order * (cls === "rv-side" ? 0.18 : 0.09)}s`);
      targets.push(el);
    }));
    // Un élément entièrement masqué (clip-path) n'est jamais « visible » pour
    // l'observateur : on surveille alors son parent à la place.
    const watched = new Map();
    targets.forEach(t => {
      const masked = t.classList.contains("rv-line") || t.classList.contains("uni-card") || t.classList.contains("rv-side") || t.classList.contains("nb-fig");
      const node = masked && t.parentElement ? t.parentElement : t;
      if (!watched.has(node)) watched.set(node, []);
      watched.get(node).push(t);
    });
    const io = new IntersectionObserver(entries => entries.forEach(e => {
      if (!e.isIntersecting) return;
      (watched.get(e.target) || []).forEach(t => t.classList.add("in"));
      io.unobserve(e.target);
    }), { threshold: 0.12, rootMargin: "0px 0px -6% 0px" });
    watched.forEach((_, node) => io.observe(node));
  }

  // Page tarifs : onglet actif selon l'univers affiché.
  const tabs = [...document.querySelectorAll(".tp-tabs a[data-tab]")];
  if (tabs.length) {
    const bar = document.querySelector(".tp-tabs"), hdr = document.querySelector(".site-header");
    const place = () => { if (bar && hdr) bar.style.top = `${Math.round(hdr.getBoundingClientRect().height)}px`; };
    place(); window.addEventListener("resize", place);
  }
  if (tabs.length && "IntersectionObserver" in window) {
    const setActive = id => tabs.forEach(a => a.classList.toggle("is-active", a.dataset.tab === id));
    const tio = new IntersectionObserver(entries => entries.forEach(e => { if (e.isIntersecting) setActive(e.target.id); }), { rootMargin: "-45% 0px -50% 0px" });
    tabs.forEach(a => { const s = document.getElementById(a.dataset.tab); if (s) tio.observe(s); });
  }

  // 2. Signature de l'accueil + phrase manifeste (mots allumés un par un).
  const signs = document.querySelectorAll(".mq-sign");
  const words = [...document.querySelectorAll(".mf-w")];
  const manifesto = document.querySelector(".mf-text");
  if (reduce || !("IntersectionObserver" in window)) {
    signs.forEach(s => s.classList.add("is-drawn"));
    words.forEach(w => w.classList.add("is-on"));
  } else {
    const io2 = new IntersectionObserver(entries => entries.forEach(e => {
      if (!e.isIntersecting) return;
      if (e.target === manifesto) words.forEach((w, i) => setTimeout(() => w.classList.add("is-on"), 250 + i * 85));
      else e.target.classList.add("is-drawn");
      io2.unobserve(e.target);
    }), { threshold: 0.45 });
    signs.forEach(s => io2.observe(s));
    if (manifesto) io2.observe(manifesto);
  }
  if (reduce) return;

  // 3. Mouvements liés au défilement.
  const rows = [...document.querySelectorAll("[data-mq]")];
  const collage = document.querySelector(".col");
  const tiles = [...document.querySelectorAll(".col-item")];
  const split = document.querySelector(".cine-split");
  const heroBg = document.querySelector(".cine-hero:not(.cine-split) .cine-bg");
  const heroInner = document.querySelector(".cine-hero-inner");
  const brandSign = document.querySelector(".brand-sign");
  const desktop = window.matchMedia("(min-width: 761px)");
  let queued = false, lastY = window.scrollY, settle = 0;

  // Positions mesurées une seule fois (puis à chaque changement de taille) :
  // pendant le défilement on ne lit plus la mise en page, on ne fait que des
  // écritures -> pas de recalcul forcé, animations plus fluides.
  let geo = null;
  const measure = () => {
    const sy = window.scrollY, vw = window.innerWidth, cols = desktop.matches ? 3 : 2;
    const top = el => el.getBoundingClientRect().top + sy;
    geo = {
      max: Math.max(1, document.documentElement.scrollHeight - window.innerHeight),
      rows: rows.map(row => ({ row, top: top(row), h: row.offsetHeight })),
      split: split ? { top: top(split), h: split.offsetHeight } : null,
      collage: collage ? { top: top(collage), h: collage.offsetHeight } : null,
      tiles: tiles.map(t => {
        const b = t.getBoundingClientRect();   // le zoom se fait autour du centre : le centre reste juste
        return { t, c: (b.top + b.bottom) / 2 + sy, col: Math.min(cols - 1, Math.floor(((b.left + b.right) / 2) / vw * cols)) };
      })
    };
  };
  const update = () => {
    queued = false;
    if (!geo) measure();
    const vh = window.innerHeight, y = window.scrollY;
    // Logo : le trait sous la signature suit la progression dans la page,
    // et la signature s'incline légèrement selon la vitesse de défilement.
    if (brandSign) {
      brandSign.style.setProperty("--sign-left", (1 - Math.min(1, y / geo.max)).toFixed(3));
      const tilt = Math.max(-6, Math.min(6, (y - lastY) * 0.12));
      brandSign.style.transform = `rotate(${-tilt}deg)`;
      clearTimeout(settle);
      settle = setTimeout(() => { brandSign.style.transform = ""; }, 160);
    }
    lastY = y;
    if (heroBg && y < vh * 1.2) {
      heroBg.style.translate = `0 ${(y * 0.28).toFixed(1)}px`;
      if (heroInner) heroInner.style.opacity = Math.max(0, 1 - y / (vh * 0.7)).toFixed(3);
    }
    geo.rows.forEach(({ row, top, h }) => {
      const rt = top - y;
      if (rt + h < -100 || rt > vh + 100) return;
      const dir = Number(row.dataset.mq);
      row.firstElementChild.style.transform = `translate3d(calc(${dir > 0 ? -50 : 0}% + ${((vh - rt) * 0.3 * dir).toFixed(1)}px),0,0)`;
    });
    // Accueil : ouverture du grand titre (0 = titre centré, 1 = photo ouverte).
    if (geo.split) {
      const p = Math.min(1, Math.max(0, (y - geo.split.top) / Math.max(1, geo.split.h - vh)));
      split.style.setProperty("--p", p.toFixed(4));
      split.classList.toggle("is-open", p > 0.7);
    }
    if (geo.collage && geo.tiles.length) zoomTiles(vh, y);
  };
  // Projets : chaque photo part petite, grossit en passant à « son » point de
  // l'écran (décalé selon la colonne, pour que les zooms se suivent au lieu
  // d'arriver tous ensemble), puis rapetisse. Le mouvement est amorti.
  const zoomState = new Map();
  let zoomRunning = false;
  const zoomTiles = (vh, y) => {
    const rt = geo.collage.top - y;
    if (rt > vh * 1.2 || rt + geo.collage.h < -vh * 0.2) return;
    geo.tiles.forEach(({ t, c }) => {
      // La photo grossit en entrant par le bas, reste en grand tant qu'elle
      // est dans la zone centrale de l'écran, puis rapetisse en sortant en haut.
      const p = (c - y) / vh;
      const k = p > 0.78 ? Math.max(0, 1 - (p - 0.78) / 0.3) : p < 0.22 ? Math.max(0, 1 - (0.22 - p) / 0.3) : 1;
      const e = k * k * (3 - 2 * k);
      const st = zoomState.get(t) || { cur: 0.6, shown: -1 };
      st.target = 0.6 + 0.4 * e;
      zoomState.set(t, st);
    });
    if (!zoomRunning) { zoomRunning = true; requestAnimationFrame(zoomStep); }
  };
  const zoomStep = () => {
    let moving = false;
    zoomState.forEach((st, t) => {
      const d = st.target - st.cur;
      if (Math.abs(d) > 0.0008) { st.cur += d * 0.085; moving = true; } else st.cur = st.target;
      const v = st.cur.toFixed(3);
      if (v !== st.shown) { st.shown = v; t.style.setProperty("--s", v); }   // n'écrit que ce qui change
    });
    if (moving) requestAnimationFrame(zoomStep); else zoomRunning = false;
  };
  const remeasure = () => { geo = null; queue(); };
  window.addEventListener("load", remeasure);
  if ("ResizeObserver" in window) new ResizeObserver(remeasure).observe(document.body);
  const queue = () => { if (!queued) { queued = true; requestAnimationFrame(update); } };
  window.addEventListener("scroll", queue, { passive: true });
  window.addEventListener("resize", remeasure);
  window.addEventListener("load", queue);
  update();

  // 4. Une molette = une étape (ordinateur avec souris / pavé tactile uniquement).
  if (!window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  let stops = [], animating = false, lastWheel = 0, animEnd = 0, lastAbs = 0;
  const computeStops = () => {
    const vh = window.innerHeight;
    const max = document.documentElement.scrollHeight - vh;
    const list = [0, max];
    document.querySelectorAll("main > section, main > header, main > article, .site-footer").forEach(el => {
      const top = Math.round(el.getBoundingClientRect().top + window.scrollY);
      list.push(Math.min(top, max));
      const h = el.offsetHeight;
      if (el.hasAttribute("data-pin")) { list.push(Math.min(top + h - vh, max)); return; }
      const steps = el.querySelectorAll("[data-step]");
      if (steps.length) {
        // Une molette = un univers entier (titre de section puis chaque bloc).
        steps.forEach(st => list.push(Math.min(Math.round(st.getBoundingClientRect().top + window.scrollY - 80), max)));
        return;
      }
      if (h > vh * 1.15) for (let s = top + vh * 0.7; s < top + h - vh * 0.5; s += vh * 0.7) list.push(Math.min(Math.round(s), max));
    });
    stops = [...new Set(list)].filter(v => v >= 0).sort((a, b) => a - b).filter((v, i, a) => i === 0 || v - a[i - 1] > 90);
  };
  const easeInOut = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const goTo = target => {
    animating = true;
    html.style.scrollBehavior = "auto";
    const start = window.scrollY, dist = target - start;
    const dur = Math.min(1150, 700 + Math.abs(dist) * 0.25), t0 = performance.now();
    const frame = now => {
      const t = Math.min(1, (now - t0) / dur);
      window.scrollTo(0, start + dist * easeInOut(t));
      if (t < 1) requestAnimationFrame(frame);
      else { animating = false; animEnd = performance.now(); html.style.scrollBehavior = ""; }
    };
    requestAnimationFrame(frame);
  };
  window.addEventListener("wheel", event => {
    if (event.ctrlKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    if (document.querySelector("dialog[open]") || document.body.classList.contains("menu-open")) return;
    if (html.classList.contains("intro-on") && !html.classList.contains("intro-done")) { event.preventDefault(); return; }
    if (event.target.closest && event.target.closest("textarea, select, [data-free-scroll]")) return;
    event.preventDefault();
    // Un nouveau pas seulement pour un nouveau geste : après une pause, ou si
    // l'intensité remonte nettement (pas l'inertie qui décroît du pavé tactile).
    const now = performance.now(), gap = now - lastWheel, abs = Math.abs(event.deltaY);
    const fresh = gap > 220 || (now - animEnd > 350 && abs > lastAbs * 1.5 + 4);
    lastWheel = now; lastAbs = abs;
    if (animating || !fresh) return;
    const y = window.scrollY, down = event.deltaY > 0;
    const target = down ? stops.find(s => s > y + 6) : [...stops].reverse().find(s => s < y - 6);
    if (target !== undefined) goTo(target);
  }, { passive: false });
  computeStops();
  window.addEventListener("resize", computeStops);
  window.addEventListener("load", computeStops);
  setTimeout(computeStops, 1500);
})();

// Intro : après le tracé, la grande signature rejoint le logo en haut à gauche.
(() => {
  const html = document.documentElement;
  const intro = document.querySelector(".intro");
  if (!intro || !html.classList.contains("intro-on")) return;
  const big = intro.querySelector(".intro-sign");
  const small = document.querySelector(".brand-sign");
  const fly = () => {
    if (!big || !small) { html.classList.add("intro-done"); return; }
    const a = big.getBoundingClientRect(), b = small.getBoundingClientRect();
    const k = b.width / a.width;
    intro.classList.add("is-leaving");
    big.style.transform = `translate(${b.left - a.left}px, ${b.top - a.top}px) scale(${k})`;
    big.querySelectorAll("path").forEach(p => {
      p.style.strokeWidth = p.classList.contains("sign-under") ? "8" : "10";
    });
    setTimeout(() => html.classList.add("intro-done"), 1050);
  };
  setTimeout(fly, Math.max(0, 1650 - performance.now()));
})();


/* Accueil : showreel YouTube en fond, sans le son. Chargé après la page,
   affiché seulement quand il joue vraiment, mis en pause hors de l'écran. */
(() => {
  const box = document.querySelector("[data-yt-bg]");
  if (!box) return;
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || navigator.connection?.saveData) return;
  const id = encodeURIComponent(box.dataset.ytBg);
  const startAt = Number(box.dataset.ytStart) || 0;
  const ORIGIN = "https://www.youtube-nocookie.com";
  let frame = null, visible = true;
  const send = (func) => frame?.contentWindow?.postMessage(JSON.stringify({ event: "command", func, args: [] }), ORIGIN);
  const start = () => {
    frame = document.createElement("iframe");
    frame.src = `${ORIGIN}/embed/${id}?autoplay=1&mute=1&loop=1&playlist=${id}${startAt ? `&start=${startAt}` : ""}&controls=0&playsinline=1&rel=0&modestbranding=1&disablekb=1&iv_load_policy=3&fs=0&enablejsapi=1&origin=${encodeURIComponent(location.origin)}`;
    frame.title = box.dataset.ytTitle || "Showreel";
    frame.allow = "autoplay; encrypted-media; picture-in-picture";
    frame.referrerPolicy = "strict-origin-when-cross-origin";
    frame.tabIndex = -1;
    frame.setAttribute("aria-hidden", "true");
    frame.addEventListener("load", () => {
      frame.contentWindow?.postMessage(JSON.stringify({ event: "listening", id: 1, channel: "widget" }), ORIGIN);
    });
    box.appendChild(frame);
  };
  window.addEventListener("message", (e) => {
    if (e.origin !== ORIGIN || !frame || e.source !== frame.contentWindow) return;
    let data;
    try { data = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch { return; }
    const time = data?.info?.currentTime;
    if (startAt && typeof time === "number" && time < startAt - 1) {
      frame.contentWindow?.postMessage(JSON.stringify({ event: "command", func: "seekTo", args: [startAt, true] }), ORIGIN);
    }
    const state = data?.info?.playerState;
    if (state === 1 && !box.classList.contains("is-playing")) {
      setTimeout(() => box.classList.add("is-playing"), 900);
      if (!visible) send("pauseVideo");
    }
  });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      send(visible ? "playVideo" : "pauseVideo");
    }).observe(box.closest(".cine-hero") || box);
  }
  const go = () => setTimeout(start, 400);
  if (document.readyState === "complete") go(); else window.addEventListener("load", go, { once: true });
})();

// Accueil : quand la signature se pose sur le logo, la photo se révèle.
// Plusieurs mises en scène possibles : « data-reveal » sur l'en-tête (réglé
// dans site.json > hero.reveal), ou « ?transi=nom » dans l'adresse pour comparer.
(() => {
  const html = document.documentElement;
  const hero = document.querySelector(".home-hero");
  if (!hero || !html.classList.contains("hero-wait")) return;
  const bg = hero.querySelector(".cine-bg");
  const sign = document.querySelector(".brand-sign");
  const VARIANTS = {
    onde: "Onde",
    diaphragme: "Diaphragme",
    cinema: "Format cinéma",
    focus: "Mise au point",
    lames: "Lames"
  };
  const param = new URLSearchParams(location.search).get("transi");
  const variant = VARIANTS[param] ? param : (VARIANTS[hero.dataset.reveal] ? hero.dataset.reveal : "onde");
  html.classList.add("reveal-" + variant);
  if (variant !== "onde") html.classList.add("tx-mask");

  const clamp = v => Math.max(0, Math.min(1, v));
  const outCubic = t => 1 - Math.pow(1 - t, 3);
  const outExpo = t => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));
  const inOutQuart = t => (t < .5 ? 8 * t * t * t * t : 1 - Math.pow(-2 * t + 2, 4) / 2);
  const inOutCubic = t => (t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const tween = (dur, step, done) => {
    const t0 = performance.now();
    const frame = now => {
      const t = clamp((now - t0) / dur);
      step(t);
      if (t < 1) requestAnimationFrame(frame); else if (done) done();
    };
    requestAnimationFrame(frame);
  };
  let textShown = false;
  const showText = () => { if (!textShown) { textShown = true; html.classList.add("hero-in"); } };
  const reset = () => {
    bg.style.webkitMaskImage = bg.style.maskImage = bg.style.clipPath = "";
    bg.style.scale = bg.style.filter = bg.style.opacity = bg.style.transformOrigin = "";
    showText();
  };
  const layer = (cls, tag = "div") => {
    const el = document.createElement(tag);
    el.className = cls;
    el.setAttribute("aria-hidden", "true");
    hero.appendChild(el);
    return el;
  };
  const geo = () => {
    const h = hero.getBoundingClientRect();
    const s = sign ? sign.getBoundingClientRect() : { left: 40, top: 40, width: 0, height: 0 };
    return { w: h.width, h: h.height, lx: s.left + s.width / 2 - h.left, ly: s.top + s.height / 2 - h.top };
  };

  const run = {
    // Onde « goutte d'eau » partant du logo, avec trois cercles dorés.
    onde() {
      const { w, h, lx: x, ly: y } = geo();
      const R = Math.hypot(Math.max(x, w - x), Math.max(y, h - y)) + 60;
      const feather = Math.max(110, R * 0.12);
      const setMask = r => {
        const m = `radial-gradient(circle at ${x.toFixed(1)}px ${y.toFixed(1)}px, #000 ${Math.max(0, r - feather).toFixed(1)}px, transparent ${r.toFixed(1)}px)`;
        bg.style.webkitMaskImage = m;
        bg.style.maskImage = m;
      };
      bg.style.transformOrigin = `${x.toFixed(1)}px ${y.toFixed(1)}px`;
      setMask(0);
      html.classList.add("hero-reveal");
      const rings = [[0, 1, .9], [.12, .82, .55], [.26, .64, .35]].map(([delay, k, alpha]) => ({ el: layer("hero-ripple", "span"), delay, k, alpha }));
      const ease = t => 1 - Math.pow(1 - t, 3.2);
      tween(2200, t => {
        const e = ease(t);
        setMask(e * (R + feather));
        bg.style.scale = (1.07 - 0.07 * e).toFixed(4);
        bg.style.filter = `brightness(${(0.65 + 0.35 * e).toFixed(3)})`;
        for (const { el, delay, k, alpha } of rings) {
          const tt = clamp((t - delay) / (1 - delay));
          const rr = ease(tt) * R * k;
          el.style.width = el.style.height = `${(rr * 2).toFixed(1)}px`;
          el.style.transform = `translate(${(x - rr).toFixed(1)}px, ${(y - rr).toFixed(1)}px)`;
          el.style.opacity = tt <= 0 ? "0" : (Math.pow(1 - tt, 1.3) * alpha).toFixed(3);
        }
        if (t > 0.16) showText();
      }, () => { rings.forEach(r => r.el.remove()); reset(); });
    },

    // Diaphragme d'objectif : un octogone qui tourne en s'ouvrant, l'image fait sa mise au point.
    diaphragme() {
      const { w, h } = geo();
      const cx = w / 2, cy = h / 2, N = 8;
      const R = Math.hypot(cx, cy) / Math.cos(Math.PI / N) + 6;
      const NS = "http://www.w3.org/2000/svg";
      const svg = document.createElementNS(NS, "svg");
      svg.setAttribute("class", "hero-iris");
      svg.setAttribute("aria-hidden", "true");
      svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
      const poly = document.createElementNS(NS, "polygon");
      svg.appendChild(poly);
      hero.appendChild(svg);
      const pts = (r, a) => Array.from({ length: N }, (_, i) => {
        const t = a + i * 2 * Math.PI / N;
        return [cx + r * Math.cos(t), cy + r * Math.sin(t)];
      });
      const apply = (r, a) => {
        const p = pts(r, a);
        bg.style.clipPath = `polygon(${p.map(([px, py]) => `${px.toFixed(1)}px ${py.toFixed(1)}px`).join(",")})`;
        poly.setAttribute("points", p.map(([px, py]) => `${px.toFixed(1)},${py.toFixed(1)}`).join(" "));
      };
      bg.style.transformOrigin = "50% 50%";
      apply(0, 1);
      html.classList.add("hero-reveal");
      tween(2500, t => {
        const e = inOutQuart(t), o = outCubic(t);
        apply(e * R, (1 - e) * Math.PI * 0.55);
        poly.style.opacity = (Math.sin(Math.PI * clamp(t * 1.15)) * 0.75).toFixed(3);
        bg.style.scale = (1.14 - 0.14 * o).toFixed(4);
        bg.style.filter = `blur(${(9 * (1 - o)).toFixed(2)}px) brightness(${(0.55 + 0.45 * e).toFixed(3)})`;
        if (t > 0.5) showText();
      }, () => { svg.remove(); reset(); });
    },

    // Format cinéma : un trait doré, l'image s'ouvre en 2.39:1, puis en plein écran.
    cinema() {
      const { w, h } = geo();
      const lb = clamp((h - w / 2.39) / 2 / h) * 100;
      const line = layer("hero-hairline");
      bg.style.transformOrigin = "50% 50%";
      bg.style.clipPath = "inset(50% 0 50% 0)";
      bg.style.scale = "1.16";
      bg.style.filter = "brightness(.6)";
      html.classList.add("hero-reveal");
      const D = 2600;
      tween(D, t => {
        const ms = t * D;
        const a = inOutCubic(clamp(ms / 550));
        line.style.transform = `scaleX(${a.toFixed(4)})`;
        line.style.opacity = (1 - clamp((ms - 450) / 450)).toFixed(3);
        const b = outExpo(clamp((ms - 420) / 800));
        const c = inOutQuart(clamp((ms - 1350) / 1250));
        const inset = 50 - (50 - lb) * b - lb * c;
        bg.style.clipPath = `inset(${inset.toFixed(2)}% 0 ${inset.toFixed(2)}% 0)`;
        bg.style.scale = (1.16 - 0.16 * outCubic(clamp((ms - 420) / 2180))).toFixed(4);
        bg.style.filter = `brightness(${(0.6 + 0.25 * b + 0.15 * c).toFixed(3)})`;
        if (ms > 1650) showText();
      }, () => { line.remove(); reset(); });
    },

    // Mise au point : l'image sort du noir floue, cherche le point, puis se fige nette.
    focus() {
      bg.style.transformOrigin = "50% 55%";
      bg.style.opacity = "0";
      bg.style.scale = "1.09";
      bg.style.filter = "blur(20px) brightness(.35)";
      html.classList.add("hero-reveal");
      const blurAt = t => {
        if (t < .55) return 20 * (1 - outCubic(t / .55));
        if (t < .72) return 3 * Math.sin(Math.PI * (t - .55) / .17);
        return 0;
      };
      tween(2300, t => {
        bg.style.opacity = outCubic(clamp(t / .35)).toFixed(3);
        bg.style.scale = (1.09 - 0.09 * outCubic(t)).toFixed(4);
        bg.style.filter = `blur(${blurAt(t).toFixed(2)}px) brightness(${(0.35 + 0.65 * outCubic(clamp(t / .8))).toFixed(3)})`;
        if (t > 0.5) showText();
      }, reset);
    },

    // Lames verticales qui s'ouvrent en cascade, comme un volet de lumière.
    lames() {
      const n = window.innerWidth < 761 ? 5 : 8;
      const wrap = layer("hero-blades");
      const blades = Array.from({ length: n }, (_, i) => {
        const b = document.createElement("span");
        b.style.transformOrigin = i % 2 ? "50% 100%" : "50% 0%";
        wrap.appendChild(b);
        return b;
      });
      bg.style.transformOrigin = "50% 50%";
      bg.style.scale = "1.12";
      html.classList.add("hero-reveal");
      const D = 2100, STEP = 75, ONE = D - STEP * (n - 1);
      tween(D, t => {
        const ms = t * D;
        blades.forEach((b, i) => { b.style.transform = `scaleY(${(1 - inOutQuart(clamp((ms - i * STEP) / ONE))).toFixed(4)})`; });
        bg.style.scale = (1.12 - 0.12 * outCubic(t)).toFixed(4);
        if (t > 0.5) showText();
      }, () => { wrap.remove(); reset(); });
    }
  };

  // Petit menu de comparaison, seulement quand « ?transi= » est dans l'adresse.
  if (param !== null) {
    const bar = document.createElement("nav");
    bar.className = "transi-demo";
    bar.setAttribute("aria-label", "Comparer les transitions");
    bar.innerHTML = Object.entries(VARIANTS).map(([k, label]) =>
      `<a href="?transi=${k}"${k === variant ? ' aria-current="true"' : ""}>${label}</a>`).join("");
    document.body.appendChild(bar);
  }

  let started = false;
  const start = () => {
    if (started) return;
    started = true;
    if (!bg) { html.classList.add("hero-reveal", "hero-in"); return; }
    if (sign) { sign.classList.remove("is-drop"); void sign.offsetWidth; sign.classList.add("is-drop"); }
    run[variant]();
  };
  const ready = bg && bg.decode ? bg.decode().catch(() => {}) : Promise.resolve();
  const go = () => Promise.race([ready, new Promise(r => setTimeout(r, 1200))]).then(start);
  if (html.classList.contains("intro-on") && !html.classList.contains("intro-done")) {
    new MutationObserver((_, obs) => {
      if (html.classList.contains("intro-done")) { obs.disconnect(); go(); }
    }).observe(html, { attributes: true, attributeFilter: ["class"] });
  } else {
    setTimeout(go, 120);
  }
})();
