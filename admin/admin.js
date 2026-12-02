(() => {
  "use strict";
  const token = document.querySelector('meta[name="mrprod-token"]').content;
  let state = null;
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const h = value => String(value ?? "").replace(/[&<>'"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c]));
  const uid = prefix => `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2,7)}`;
  const pathParts = path => path.split(".").map(x => /^\d+$/.test(x) ? Number(x) : x);
  const isIndex = value => Number.isInteger(value);
  const getPath = path => pathParts(path).reduce((obj, key) => obj?.[key], state);
  const setPath = (path, value) => {
    const parts = pathParts(path);
    let obj = state;
    parts.slice(0, -1).forEach((key, index) => {
      if (obj[key] === undefined || obj[key] === null) obj[key] = isIndex(parts[index + 1]) ? [] : {};
      obj = obj[key];
    });
    obj[parts.at(-1)] = value;
  };

  const toast = (message, error = false) => {
    const node = $("[data-toast]");
    node.textContent = message;
    node.classList.toggle("error", error);
    node.classList.add("show");
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => node.classList.remove("show"), 3800);
  };
  const loading = (show, text = "Traitement en cours…") => {
    const node = $("[data-loading]");
    node.hidden = !show;
    node.style.display = show ? "grid" : "none";
    $("[data-loading-text]").textContent = text;
  };
  const api = async (url, options = {}) => {
    const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json", "X-MRPROD-Token": token, ...(options.headers || {}) } });
    const data = await response.json();
    if (!response.ok || data.ok === false) throw new Error(data.error || "Erreur inconnue");
    return data;
  };

  const field = (label, path, opts = {}) => {
    const value = getPath(path) ?? "";
    const cls = opts.full ? "field full" : "field";
    const help = opts.help ? `<small>${h(opts.help)}</small>` : "";
    const dataType = opts.dataType ? ` data-type="${h(opts.dataType)}"` : "";
    if (opts.type === "textarea") {
      const text = Array.isArray(value) ? value.join(opts.separator || "\n") : value;
      return `<div class="${cls}"><label>${h(label)}</label><textarea data-path="${h(path)}"${dataType}>${h(text)}</textarea>${help}</div>`;
    }
    if (opts.type === "select") {
      return `<div class="${cls}"><label>${h(label)}</label><select data-path="${h(path)}">${opts.options.map(([v,l]) => `<option value="${h(v)}" ${String(value)===String(v)?"selected":""}>${h(l)}</option>`).join("")}</select>${help}</div>`;
    }
    if (opts.type === "checkbox") {
      return `<label class="checkline ${opts.full?'full':''}"><input type="checkbox" data-path="${h(path)}" data-type="bool" ${value ? "checked" : ""}><span>${h(label)}</span></label>`;
    }
    return `<div class="${cls}"><label>${h(label)}</label><input type="${h(opts.type || 'text')}" data-path="${h(path)}" value="${h(value)}" ${opts.placeholder ? `placeholder="${h(opts.placeholder)}"` : ""}>${help}</div>`;
  };

  const attachBindings = root => {
    $$('[data-path]', root).forEach(input => {
      const update = () => {
        let value = input.type === "checkbox" ? input.checked : input.value;
        if (input.dataset.type === "csv") value = value.split(",").map(x => x.trim()).filter(Boolean);
        if (input.dataset.type === "lines") value = value.split(/\n/).map(x => x.trim()).filter(Boolean);
        if (input.dataset.type === "number") value = Number(value) || 0;
        if (input.dataset.type === "bool") value = Boolean(value);
        setPath(input.dataset.path, value);
      };
      input.addEventListener(input.type === "checkbox" || input.tagName === "SELECT" ? "change" : "input", update);
    });
  };

  const defaultHomeSections = () => [
    {id:"hero", type:"hero", title:"Message principal", published:true, position:1},
    {id:"showreel", type:"showreel", title:"Showreel", published:true, position:2},
    {id:"services", type:"services", title:"Savoir-faire", published:true, position:3},
    {id:"about", type:"about", title:"À propos", published:true, position:4},
    {id:"projects", type:"projects", title:"Sélection photo", published:true, position:5},
    {id:"process", type:"process", title:"Méthode", published:true, position:6},
    {id:"final-cta", type:"finalCta", title:"Appel à l’action final", published:true, position:7},
  ];
  const sectionTypes = {hero:"Message principal", showreel:"Showreel", services:"Savoir-faire", about:"À propos", projects:"Univers photo", process:"Méthode", finalCta:"Appel à l’action", custom:"Bloc libre"};
  const categories = [["immobilier","Immobilier de prestige"],["sportmecanique","Sport mécanique"],["event","Événementiel haut de gamme"],["portraits","Ancien · Portrait (non affiché)"],["sport","Ancien · Outdoor (non affiché)"]];
  const categoryLabel = id => categories.find(x => x[0] === id)?.[1] || id;
  const normalizePositions = list => (list || []).forEach((item,i) => item.position = i + 1);
  const ordered = list => [...(list || [])].sort((a,b)=>(a.position||9999)-(b.position||9999));
  const move = (list, index, delta) => { const other = index + delta; if (other < 0 || other >= list.length) return; [list[index], list[other]] = [list[other], list[index]]; normalizePositions(list); };

  const migrateState = () => {
    const site = state.site;
    site.hero ||= {};
    site.hero.primaryHref ??= "contact.html";
    site.hero.secondaryHref ??= "galerie.html";
    site.hero.images ||= [];
    site.showreel ||= {eyebrow:"Film", title:"Showreel", linkLabel:"Toutes les vidéos", linkHref:"galerie-video.html", posterAlt:"Aperçu du showreel MR Prod", playLabel:"Lire le showreel"};
    site.servicesSection ||= {eyebrow:"Savoir-faire", title:"Des contenus adaptés à chaque diffusion."};
    site.about ||= {eyebrow:"À propos", title:"", paragraphs:[]};
    site.about.eyebrow ??= "À propos";
    site.projectsSection ||= {eyebrow:"Sélection photo", title:"Quelques univers.", linkLabel:"Voir toute la galerie", linkHref:"galerie.html", cardEyebrow:"Portfolio", cardLinkLabel:"Voir la série"};
    site.processSection ||= {eyebrow:"Méthode", title:"Un processus clair, de l’idée à la livraison."};
    site.finalCta ||= {eyebrow:"Votre projet", title:"Créons un contenu qui vous ressemble.", text:"Décrivez votre besoin en quelques lignes. Vous recevrez une première réponse sous 24 à 48 heures.", ctaLabel:"Obtenir un devis", ctaHref:"contact.html"};
    site.homeSections ||= defaultHomeSections();
    const defaults = defaultHomeSections();
    defaults.forEach(def => { if (!site.homeSections.some(s => s.id === def.id)) site.homeSections.push(def); });
    normalizePositions(site.homeSections);
    site.services ||= [];
    site.services.forEach(x => x.published ??= true);
    normalizePositions(site.services);
    site.homeProjects ||= [];
    site.homeProjects.forEach(x => { x.published ??= true; x.images ||= []; });
    normalizePositions(site.homeProjects);
    site.process ||= [];
    site.process.forEach(x => x.published ??= true);
    normalizePositions(site.process);
    site.pages ||= {};
    site.pages.gallery ||= {eyebrow:"Photographie", title:"Galerie photo", text:"", emptyMessage:"Aucune photographie dans cette catégorie.", ctaEyebrow:"Shooting", ctaTitle:"Vous avez une idée en tête ?", ctaText:"", ctaLabel:"Demander un devis photo", ctaHref:"contact.html?service=photo"};
    site.pages.videos ||= {eyebrow:"Vidéo", title:"Films & formats courts", text:"", emptyMessage:"Aucune vidéo dans cette catégorie.", ctaEyebrow:"Production", ctaTitle:"Un film à produire ou des contenus à décliner ?", ctaText:"", ctaLabel:"Parler de votre projet vidéo", ctaHref:"contact.html?service=video"};
    site.pages.pricing ||= {eyebrow:"Budget", title:"Tarifs indicatifs", highlightLabel:"À retenir", faqEyebrow:"Questions fréquentes", faqTitle:"Avant de demander un devis.", ctaEyebrow:"Sur mesure", ctaTitle:"Recevez une proposition adaptée.", ctaText:"", ctaLabel:"Demander un devis", ctaHref:"contact.html"};
    site.pages.contact ||= {eyebrow:"Contact", title:"Parlons de votre projet.", text:"", formSubject:"Nouveau projet — MR Prod", autoResponse:"Merci, votre demande a bien été reçue. Je reviens vers vous rapidement. — MR Prod", services:["Production vidéo","Montage / post-production","Photographie","Drone","Contenus réseaux sociaux","Autre"], budgets:["Moins de 500 €","500 à 1 000 €","1 000 à 2 000 €","2 000 à 5 000 €","Plus de 5 000 €"], formNote:"Ce formulaire utilise FormSubmit pour acheminer votre message par email."};
    site.pages.creationSite ||= {eyebrow:"Création web", title:"Un site clair, rapide et à votre image.", text:"", features:["Site vitrine ou portfolio","Design responsive","Référencement technique","Accompagnement à la mise en ligne"], formSubject:"Nouvelle demande de site — MR Prod", buttonLabel:"Demander une estimation"};
    site.nichePages ||= [];
    const themeDefaults = {"sport-mecanique":"motorsport","immobilier-prestige":"real-estate","evenementiel-premium":"event"};
    site.nichePages.forEach(niche => {
      niche.theme ||= themeDefaults[niche.slug] || "atelier";
      niche.signature ||= "Signature visuelle MR Prod";
      niche.portfolioEyebrow ||= "Portfolio";
      niche.portfolioTitle ||= "Photographies et films réunis.";
      niche.portfolioText ||= "Une sélection éditoriale de réalisations.";
      niche.heroText ||= niche.description || "";
      niche.introEyebrow ||= "Approche";
      niche.introTitle ||= "Une direction artistique pensée pour vos objectifs.";
      niche.starGalleryAriaLabel ||= "Trois réalisations signatures";
      niche.starImages ||= [];
      while (niche.starImages.length < 3) {
        const media = state.gallery.filter(x => x.published !== false && x.category === niche.category)[niche.starImages.length];
        niche.starImages.push({src:media?.src || "", alt:media?.alt || "Image signature MR Prod", label:`Signature ${String(niche.starImages.length + 1).padStart(2,"0")}`});
      }
      niche.values ||= [];
    });
  };

  const renderGeneral = () => {
    const root = $("[data-general-form]");
    root.innerHTML = [
      field("Nom de marque", "site.brand"), field("Nom et prénom", "site.person"),
      field("Métier / signature", "site.profession", { full: true }), field("Adresse du site", "site.baseUrl", { type: "url" }),
      field("Langue / locale", "site.locale"), field("Ville / zone", "site.location"),
      field("Zone d’intervention", "site.areaServed"), field("Email", "site.email", { type: "email" }),
      field("Téléphone affiché", "site.phoneDisplay"), field("Téléphone pour le lien", "site.phoneHref"),
      field("Lien Instagram", "site.instagramUrl", { type: "url" }), field("Nom Instagram", "site.instagramLabel"),
      field("Lien Google Maps", "site.mapUrl", { type: "url", full: true }),
      field("Identifiant du showreel YouTube", "site.showreelId"),
      field("FormSubmit — formulaire principal", "site.formEndpoint", { type:"url", full:true }),
      field("FormSubmit — demande création de site", "site.websiteFormEndpoint", { type:"url", full:true })
    ].join("");
    attachBindings(root);

    const seo = $("[data-seo-form]");
    const labels = {homeTitle:"Titre accueil",homeDescription:"Description accueil",galleryTitle:"Titre galerie photo",galleryDescription:"Description galerie photo",videoTitle:"Titre galerie vidéo",videoDescription:"Description galerie vidéo",pricingTitle:"Titre tarifs",pricingDescription:"Description tarifs",contactTitle:"Titre contact",contactDescription:"Description contact"};
    seo.innerHTML = Object.keys(labels).map(key => field(labels[key], `site.seo.${key}`, { type: key.includes("Description") ? "textarea" : "text", full: true })).join("");
    attachBindings(seo);
  };

  const imageOptions = current => {
    const options = state.gallery.filter(x => x.published !== false).map(x => `<option value="${h(x.src)}" ${x.src===current?'selected':''}>${h(x.src)} — ${h(x.alt)}</option>`).join("");
    return current && !state.gallery.some(x => x.src === current) ? `<option value="${h(current)}" selected>${h(current)} — image actuelle</option>${options}` : options;
  };
  const sectionCard = (title, kicker, body, actions = "") => `<article class="stack-item"><div class="stack-item-header"><div><span class="section-badge">${h(kicker)}</span><h3>${h(title)}</h3></div>${actions}</div>${body}</article>`;

  const renderHomeStructure = () => {
    const list = state.site.homeSections;
    normalizePositions(list);
    const root = $("[data-home-structure]");
    root.innerHTML = ordered(list).map((sec, displayIndex) => {
      const i = list.indexOf(sec);
      return `<article class="structure-card ${sec.published === false ? 'muted-card' : ''}" data-home-section-index="${i}">
        <div><strong>${displayIndex + 1}. ${h(sec.title || sectionTypes[sec.type] || 'Section')}</strong><small>${h(sectionTypes[sec.type] || sec.type)} · ${sec.published === false ? 'masquée' : 'publiée'}</small></div>
        <div class="row-actions"><button class="btn small secondary" data-home-section-action="up">↑</button><button class="btn small secondary" data-home-section-action="down">↓</button><button class="btn small secondary" data-home-section-action="toggle">${sec.published === false ? 'Publier' : 'Masquer'}</button>${sec.type === 'custom' ? '<button class="btn small danger" data-home-section-action="remove">Supprimer</button>' : ''}</div>
      </article>`;
    }).join("");
    $$('[data-home-section-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const i = Number(btn.closest('[data-home-section-index]').dataset.homeSectionIndex);
      const action = btn.dataset.homeSectionAction;
      if (action === 'up') move(list, i, -1);
      if (action === 'down') move(list, i, 1);
      if (action === 'toggle') list[i].published = list[i].published === false;
      if (action === 'remove' && confirm('Supprimer ce bloc libre ?')) list.splice(i, 1);
      renderHomepage(); renderStats();
    }));
  };

  const renderHeroEditor = () => {
    const heroImages = state.site.hero.images || [];
    const images = heroImages.map((img, i) => `<article class="mini-item" data-hero-image-index="${i}"><div class="stack-item-header"><strong>Image ${i+1}</strong><div class="row-actions"><button class="btn small secondary" data-hero-image-action="up">↑</button><button class="btn small secondary" data-hero-image-action="down">↓</button><button class="btn small danger" data-hero-image-action="remove">Supprimer</button></div></div><div class="grid-2"><div class="field"><label>Fichier image</label><select data-path="site.hero.images.${i}.src">${imageOptions(img.src)}</select></div>${field("Libellé affiché",`site.hero.images.${i}.label`)}${field("Texte alternatif",`site.hero.images.${i}.alt`,{full:true})}</div></article>`).join("");
    return sectionCard("Message principal", "Hero", `<div class="grid-2">${field("Sur-titre", "site.hero.eyebrow")}${field("Titre principal", "site.hero.title", {type:"textarea",full:true})}${field("Texte d’introduction", "site.hero.text", {type:"textarea",full:true})}${field("Bouton principal", "site.hero.primaryCta")}${field("Lien bouton principal", "site.hero.primaryHref")}${field("Bouton secondaire", "site.hero.secondaryCta")}${field("Lien bouton secondaire", "site.hero.secondaryHref")}${field("Texte sous les boutons", "site.hero.note", {full:true})}${field("Étiquettes, séparées par des virgules", "site.hero.tags", {type:"textarea",dataType:"csv",separator:", ",full:true})}</div><h4>Images du bandeau</h4><div class="mini-list">${images}</div>`, `<button class="btn small primary" data-home-action="add-hero-image">Ajouter une image</button>`);
  };

  const renderShowreelEditor = () => sectionCard("Showreel", "Vidéo", `<div class="grid-2">${field("Sur-titre", "site.showreel.eyebrow")}${field("Titre", "site.showreel.title")}${field("Identifiant YouTube", "site.showreelId")}${field("Texte du bouton lecture", "site.showreel.playLabel")}${field("Lien en haut à droite", "site.showreel.linkHref")}${field("Texte du lien", "site.showreel.linkLabel")}${field("Texte alternatif de la miniature", "site.showreel.posterAlt", {full:true})}</div>`);

  const renderServicesEditor = () => {
    normalizePositions(state.site.services);
    const cards = state.site.services.map((svc, i) => `<article class="mini-item" data-service-index="${i}"><div class="stack-item-header"><strong>${h(svc.title || 'Nouveau service')}</strong><div class="row-actions"><button class="btn small secondary" data-service-action="up">↑</button><button class="btn small secondary" data-service-action="down">↓</button><button class="btn small danger" data-service-action="remove">Supprimer</button></div></div><div class="grid-2">${field("Titre",`site.services.${i}.title`)}${field("Publié",`site.services.${i}.published`,{type:"checkbox"})}${field("Texte",`site.services.${i}.text`,{type:"textarea",full:true})}${field("Lien",`site.services.${i}.link`)}${field("Texte du lien",`site.services.${i}.linkLabel`)}</div></article>`).join("");
    return sectionCard("Savoir-faire", "Services", `<div class="grid-2">${field("Sur-titre", "site.servicesSection.eyebrow")}${field("Titre de section", "site.servicesSection.title", {full:true})}</div><div class="mini-list">${cards}</div>`, `<button class="btn small primary" data-home-action="add-service">Ajouter une carte</button>`);
  };

  const renderAboutEditor = () => sectionCard("À propos", "Présentation", `<div class="grid-2">${field("Sur-titre", "site.about.eyebrow")}${field("Titre", "site.about.title", {full:true})}${field("Paragraphes, un par ligne", "site.about.paragraphs", {type:"textarea",dataType:"lines",full:true})}</div>`);

  const renderProjectsEditor = () => {
    normalizePositions(state.site.homeProjects);
    const projects = state.site.homeProjects.map((p, i) => {
      const imgs = (p.images || []).map((src, j) => `<div class="field" data-project-image-index="${j}"><label>Image ${j+1}</label><select data-path="site.homeProjects.${i}.images.${j}">${imageOptions(src)}</select></div>`).join("");
      return `<article class="mini-item" data-project-index="${i}"><div class="stack-item-header"><strong>${h(p.title || 'Nouvel univers')}</strong><div class="row-actions"><button class="btn small secondary" data-project-action="up">↑</button><button class="btn small secondary" data-project-action="down">↓</button><button class="btn small primary" data-project-action="add-image">Ajouter image</button><button class="btn small danger" data-project-action="remove">Supprimer</button></div></div><div class="grid-2">${field("Identifiant",`site.homeProjects.${i}.id`)}${field("Publié",`site.homeProjects.${i}.published`,{type:"checkbox"})}${field("Titre",`site.homeProjects.${i}.title`)}${field("Lien",`site.homeProjects.${i}.link`)}${field("Texte",`site.homeProjects.${i}.text`,{type:"textarea",full:true})}${imgs}</div></article>`;
    }).join("");
    return sectionCard("Univers mis en avant", "Sélection photo", `<div class="grid-2">${field("Sur-titre", "site.projectsSection.eyebrow")}${field("Titre de section", "site.projectsSection.title")}${field("Lien global", "site.projectsSection.linkHref")}${field("Texte du lien global", "site.projectsSection.linkLabel")}${field("Sur-titre des cartes", "site.projectsSection.cardEyebrow")}${field("Texte du lien des cartes", "site.projectsSection.cardLinkLabel")}</div><div class="mini-list">${projects}</div>`, `<button class="btn small primary" data-home-action="add-project">Ajouter un univers</button>`);
  };

  const renderProcessEditor = () => {
    normalizePositions(state.site.process);
    const steps = state.site.process.map((step, i) => `<article class="mini-item" data-process-index="${i}"><div class="stack-item-header"><strong>${h(step.number || i + 1)} · ${h(step.title || 'Nouvelle étape')}</strong><div class="row-actions"><button class="btn small secondary" data-process-action="up">↑</button><button class="btn small secondary" data-process-action="down">↓</button><button class="btn small danger" data-process-action="remove">Supprimer</button></div></div><div class="grid-2">${field("Numéro",`site.process.${i}.number`)}${field("Publié",`site.process.${i}.published`,{type:"checkbox"})}${field("Titre",`site.process.${i}.title`)}${field("Texte",`site.process.${i}.text`,{type:"textarea",full:true})}</div></article>`).join("");
    return sectionCard("Méthode", "Processus", `<div class="grid-2">${field("Sur-titre", "site.processSection.eyebrow")}${field("Titre de section", "site.processSection.title", {full:true})}</div><div class="mini-list">${steps}</div>`, `<button class="btn small primary" data-home-action="add-process">Ajouter une étape</button>`);
  };

  const renderFinalCtaEditor = () => sectionCard("Appel à l’action final", "CTA", `<div class="grid-2">${field("Sur-titre", "site.finalCta.eyebrow")}${field("Titre", "site.finalCta.title")}${field("Texte", "site.finalCta.text", {type:"textarea",full:true})}${field("Texte du bouton", "site.finalCta.ctaLabel")}${field("Lien du bouton", "site.finalCta.ctaHref")}</div>`);

  const renderCustomEditors = () => state.site.homeSections.map((sec, i) => sec.type === 'custom' ? sectionCard(sec.title || 'Bloc libre', 'Bloc ajouté', `<div class="grid-2">${field("Publié",`site.homeSections.${i}.published`,{type:"checkbox"})}${field("Style",`site.homeSections.${i}.style`,{type:"select",options:[["dark","Sombre"],["light","Clair"],["accent","Accent rouge"]]})}${field("Sur-titre",`site.homeSections.${i}.eyebrow`)}${field("Titre",`site.homeSections.${i}.title`)}${field("Texte",`site.homeSections.${i}.text`,{type:"textarea",full:true})}${field("Texte du bouton",`site.homeSections.${i}.ctaLabel`)}${field("Lien du bouton",`site.homeSections.${i}.ctaHref`)}</div>`) : '').join("");

  const renderHomepage = () => {
    renderHomeStructure();
    const root = $("[data-home-editor]");
    root.innerHTML = [renderHeroEditor(), renderShowreelEditor(), renderServicesEditor(), renderAboutEditor(), renderProjectsEditor(), renderProcessEditor(), renderFinalCtaEditor(), renderCustomEditors()].join("");
    attachBindings(root);
    $$('[data-home-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const action = btn.dataset.homeAction;
      if (action === 'add-hero-image') state.site.hero.images.push({src: state.gallery[0]?.src || '', label:'Nouvelle image', alt:'Image MR Prod'});
      if (action === 'add-service') state.site.services.push({title:'Nouveau service', text:'Description du service.', link:'contact.html', linkLabel:'En savoir plus', published:true, position:state.site.services.length+1});
      if (action === 'add-project') state.site.homeProjects.push({id:uid('univers'), title:'Nouvel univers', text:'Description de cet univers.', link:'galerie.html', images:state.gallery.slice(0,3).map(x=>x.src), published:true, position:state.site.homeProjects.length+1});
      if (action === 'add-process') state.site.process.push({number:String(state.site.process.length+1).padStart(2,'0'), title:'Nouvelle étape', text:'Description de l’étape.', published:true, position:state.site.process.length+1});
      renderHomepage(); renderStats();
    }));
    $$('[data-hero-image-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const i = Number(btn.closest('[data-hero-image-index]').dataset.heroImageIndex);
      if (btn.dataset.heroImageAction === 'up') move(state.site.hero.images, i, -1);
      if (btn.dataset.heroImageAction === 'down') move(state.site.hero.images, i, 1);
      if (btn.dataset.heroImageAction === 'remove') state.site.hero.images.splice(i,1);
      renderHomepage();
    }));
    $$('[data-service-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const i = Number(btn.closest('[data-service-index]').dataset.serviceIndex);
      if (btn.dataset.serviceAction === 'up') move(state.site.services, i, -1);
      if (btn.dataset.serviceAction === 'down') move(state.site.services, i, 1);
      if (btn.dataset.serviceAction === 'remove' && confirm('Supprimer cette carte service ?')) state.site.services.splice(i,1);
      renderHomepage(); renderStats();
    }));
    $$('[data-project-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const i = Number(btn.closest('[data-project-index]').dataset.projectIndex);
      if (btn.dataset.projectAction === 'up') move(state.site.homeProjects, i, -1);
      if (btn.dataset.projectAction === 'down') move(state.site.homeProjects, i, 1);
      if (btn.dataset.projectAction === 'add-image') (state.site.homeProjects[i].images ||= []).push(state.gallery[0]?.src || '');
      if (btn.dataset.projectAction === 'remove' && confirm('Supprimer cet univers ?')) state.site.homeProjects.splice(i,1);
      renderHomepage(); renderStats();
    }));
    $$('[data-process-action]', root).forEach(btn => btn.addEventListener('click', () => {
      const i = Number(btn.closest('[data-process-index]').dataset.processIndex);
      if (btn.dataset.processAction === 'up') move(state.site.process, i, -1);
      if (btn.dataset.processAction === 'down') move(state.site.process, i, 1);
      if (btn.dataset.processAction === 'remove' && confirm('Supprimer cette étape ?')) state.site.process.splice(i,1);
      renderHomepage(); renderStats();
    }));
  };

  const renderPages = () => {
    const root = $("[data-pages-editor]");
    const pageBox = (title, body) => sectionCard(title, "Page", `<div class="grid-2">${body}</div>`);
    root.innerHTML = [
      pageBox('Tarifs', `${field('Sur-titre','site.pages.pricing.eyebrow')}${field('Titre','site.pages.pricing.title')}${field('Libellé encadré','site.pages.pricing.highlightLabel')}${field('Sur-titre FAQ','site.pages.pricing.faqEyebrow')}${field('Titre FAQ','site.pages.pricing.faqTitle')}${field('Sur-titre CTA','site.pages.pricing.ctaEyebrow')}${field('Titre CTA','site.pages.pricing.ctaTitle')}${field('Texte CTA','site.pages.pricing.ctaText',{type:'textarea',full:true})}${field('Bouton CTA','site.pages.pricing.ctaLabel')}${field('Lien CTA','site.pages.pricing.ctaHref')}`),
      pageBox('Contact', `${field('Sur-titre','site.pages.contact.eyebrow')}${field('Titre','site.pages.contact.title')}${field('Introduction','site.pages.contact.text',{type:'textarea',full:true})}${field('Sujet email FormSubmit','site.pages.contact.formSubject',{full:true})}${field('Réponse automatique','site.pages.contact.autoResponse',{type:'textarea',full:true})}${field('Types de prestation, un par ligne','site.pages.contact.services',{type:'textarea',dataType:'lines',full:true})}${field('Budgets, un par ligne','site.pages.contact.budgets',{type:'textarea',dataType:'lines',full:true})}${field('Note sous formulaire','site.pages.contact.formNote',{full:true})}`),
      pageBox('Création de site', `${field('Sur-titre','site.pages.creationSite.eyebrow')}${field('Titre','site.pages.creationSite.title')}${field('Introduction','site.pages.creationSite.text',{type:'textarea',full:true})}${field('Arguments, un par ligne','site.pages.creationSite.features',{type:'textarea',dataType:'lines',full:true})}${field('Sujet email FormSubmit','site.pages.creationSite.formSubject',{full:true})}${field('Texte du bouton','site.pages.creationSite.buttonLabel')}`),
      ...(state.site.nichePages || []).map((niche, i) => pageBox(`Univers · ${niche.navLabel || niche.eyebrow || niche.slug}`, `${field('Adresse / slug',`site.nichePages.${i}.slug`)}${field('Catégorie des médias',`site.nichePages.${i}.category`)}${field('Thème graphique',`site.nichePages.${i}.theme`,{type:'select',options:[["real-estate","Ivoire · or · pierre"],["motorsport","Carbone · métal · rouge"],["event","Noir · blanc · bleu nuit"],["atelier","Charte générale"]]})}${field('Nom dans la navigation',`site.nichePages.${i}.navLabel`)}${field('Sur-titre',`site.nichePages.${i}.eyebrow`)}${field('Titre H1',`site.nichePages.${i}.title`,{type:'textarea',full:true})}${field('Résumé court sous le titre',`site.nichePages.${i}.heroText`,{type:'textarea',full:true})}${field('Meta description',`site.nichePages.${i}.description`,{type:'textarea',full:true})}${field('Sur-titre du texte SEO',`site.nichePages.${i}.introEyebrow`)}${field('Titre du texte SEO',`site.nichePages.${i}.introTitle`,{full:true})}${field('Texte SEO principal',`site.nichePages.${i}.intro`,{type:'textarea',full:true})}${field('Signature de couleurs / matières',`site.nichePages.${i}.signature`,{full:true})}${field('Libellé accessible des 3 photos',`site.nichePages.${i}.starGalleryAriaLabel`,{full:true})}${[0,1,2].map(j=>field(`Photo star ${j+1} · fichier`,`site.nichePages.${i}.starImages.${j}.src`,{full:true})+field(`Photo star ${j+1} · texte alternatif`,`site.nichePages.${i}.starImages.${j}.alt`,{full:true})+field(`Photo star ${j+1} · étiquette`,`site.nichePages.${i}.starImages.${j}.label`)).join('')}${field('Sur-titre du portfolio',`site.nichePages.${i}.portfolioEyebrow`)}${field('Titre du portfolio mixte',`site.nichePages.${i}.portfolioTitle`,{type:'textarea',full:true})}${field('Introduction du portfolio',`site.nichePages.${i}.portfolioText`,{type:'textarea',full:true})}${field('Valeurs, une par ligne',`site.nichePages.${i}.values`,{type:'textarea',dataType:'lines',full:true})}${field('Titre du CTA',`site.nichePages.${i}.cta`,{full:true})}`))
    ].join("");
    attachBindings(root);
  };

  const renderGalleryFilters = () => {
    const select = $("[data-gallery-filter]");
    const current = select.value || "all";
    select.innerHTML = '<option value="all">Toutes les catégories</option>' + categories.map(([v,l])=>`<option value="${v}">${l}</option>`).join("");
    select.value = current;
  };
  const renderGallery = () => {
    normalizePositions(state.gallery); renderGalleryFilters();
    const term = $("[data-gallery-search]")?.value.toLowerCase() || "";
    const cat = $("[data-gallery-filter]")?.value || "all";
    const visible = state.gallery.map((item,index)=>({item,index})).filter(({item}) => (cat === 'all' || item.category === cat) && (!term || `${item.src} ${item.alt}`.toLowerCase().includes(term)));
    $("[data-gallery-count]").textContent = `${visible.length} / ${state.gallery.length} photos`;
    const root = $("[data-gallery-list]");
    root.innerHTML = visible.map(({item,index}) => `<article class="gallery-editor" data-gallery-index="${index}"><div class="gallery-thumb"><img src="/preview/${h(item.src)}" alt=""><span class="visibility">${item.published===false?'Masquée':'Publiée'}</span></div><div class="gallery-body"><div class="field"><label>Texte alternatif</label><textarea data-path="gallery.${index}.alt">${h(item.alt)}</textarea></div><div class="field"><label>Catégorie</label><select data-path="gallery.${index}.category">${categories.map(([v,l])=>`<option value="${v}" ${item.category===v?'selected':''}>${l}</option>`).join("")}</select></div>${field("Afficher sur le site",`gallery.${index}.published`,{type:"checkbox"})}<div class="row-actions"><button class="btn small secondary" data-gallery-action="up">↑ Monter</button><button class="btn small secondary" data-gallery-action="down">↓ Descendre</button><button class="btn small danger" data-gallery-action="remove">Retirer</button></div></div></article>`).join("");
    attachBindings(root);
    $$('[data-gallery-action]',root).forEach(btn=>btn.addEventListener('click',()=>{const index=Number(btn.closest('[data-gallery-index]').dataset.galleryIndex); const action=btn.dataset.galleryAction;if(action==='up')move(state.gallery,index,-1);if(action==='down')move(state.gallery,index,1);if(action==='remove'&&confirm('Retirer cette photo de la galerie ? Le fichier image sera conservé.'))state.gallery.splice(index,1);renderGallery();renderHomepage();renderStats();}));
  };

  const youtubeId = input => {
    const value = input.trim();
    const direct = value.match(/^[\w-]{11}$/); if (direct) return direct[0];
    try { const url = new URL(value); if (url.hostname.includes('youtu.be')) return url.pathname.split('/').filter(Boolean)[0] || ''; return url.searchParams.get('v') || url.pathname.match(/\/shorts\/([\w-]{11})/)?.[1] || url.pathname.match(/\/embed\/([\w-]{11})/)?.[1] || ''; } catch { return value; }
  };
  const videoCats = [["immobilier","Immobilier de prestige"],["sportmecanique","Sport mécanique"],["event","Événementiel haut de gamme"],["drone","Ancien · Drone séparé"],["interview","Ancien · Interview"],["publicite","Ancien · Publicité"],["social","Ancien · Réseaux sociaux"]];
  const renderVideos = () => {
    normalizePositions(state.videos); const root = $("[data-video-list]");
    root.innerHTML = state.videos.map((v,i)=>`<article class="stack-item" data-video-index="${i}"><div class="stack-item-header"><h3>${h(v.title||'Nouvelle vidéo')}</h3><div class="row-actions"><button class="btn small secondary" data-video-action="up">↑</button><button class="btn small secondary" data-video-action="down">↓</button><button class="btn small danger" data-video-action="remove">Supprimer</button></div></div><div class="video-preview"><img src="https://i.ytimg.com/vi/${h(v.id)}/hqdefault.jpg" alt=""><div class="grid-2">${field("URL ou identifiant YouTube",`videos.${i}.id`)}${field("Titre",`videos.${i}.title`)}${field("Catégorie",`videos.${i}.category`,{type:"select",options:videoCats})}${field("Format",`videos.${i}.layout`,{type:"select",options:[["standard","Horizontal"],["vertical","Vertical"],["big","Grand horizontal"],["big-vertical","Grand vertical"]]})}${field("Publier",`videos.${i}.published`,{type:"checkbox",full:true})}</div></div></article>`).join("");
    attachBindings(root);
    $$('[data-path$=".id"]',root).forEach(input=>input.addEventListener('change',()=>{input.value=youtubeId(input.value);setPath(input.dataset.path,input.value);renderVideos();}));
    $$('[data-video-action]',root).forEach(btn=>btn.addEventListener('click',()=>{const i=Number(btn.closest('[data-video-index]').dataset.videoIndex);if(btn.dataset.videoAction==='up')move(state.videos,i,-1);if(btn.dataset.videoAction==='down')move(state.videos,i,1);if(btn.dataset.videoAction==='remove'&&confirm('Supprimer cette vidéo de la liste ?'))state.videos.splice(i,1);renderVideos();renderStats();}));
  };

  const renderPricing = () => {
    const meta = $("[data-pricing-meta]");
    meta.innerHTML = field("Note d’introduction","pricing.meta.noteShort",{type:"textarea",full:true})+field("Déplacements inclus","pricing.travel.included")+field("Au-delà du rayon","pricing.travel.extra")+field("Mode de livraison","pricing.travel.delivery",{full:true});
    attachBindings(meta);
    const root = $("[data-pricing-list]");
    root.innerHTML = state.pricing.sections.map((sec,si)=>`<section class="stack-item pricing-section-admin" data-section-index="${si}"><div class="stack-item-header"><h3>${h(sec.title||'Nouvelle section')}</h3><div class="row-actions"><button class="btn small secondary" data-price-action="up-section">↑</button><button class="btn small secondary" data-price-action="down-section">↓</button><button class="btn small primary" data-price-action="add-item">Ajouter un pack</button><button class="btn small danger" data-price-action="remove-section">Supprimer la section</button></div></div><div class="grid-2">${field("Identifiant",`pricing.sections.${si}.id`)}${field("Titre",`pricing.sections.${si}.title`)}${field("Sous-titre",`pricing.sections.${si}.subtitle`,{full:true})}</div><div class="pricing-items">${sec.items.map((item,ii)=>`<article class="pricing-item" data-item-index="${ii}"><div class="stack-item-header"><strong>${h(item.name||'Nouveau pack')}</strong><div class="row-actions"><button class="btn small secondary" data-price-action="up-item">↑</button><button class="btn small secondary" data-price-action="down-item">↓</button><button class="btn small danger" data-price-action="remove-item">Supprimer</button></div></div><div class="grid-2">${field("Nom",`pricing.sections.${si}.items.${ii}.name`)}${field("Prix",`pricing.sections.${si}.items.${ii}.price`)}${field("Prestations, une par ligne",`pricing.sections.${si}.items.${ii}.details`,{type:"textarea",dataType:"lines",full:true})}${field("Étiquettes, séparées par des virgules",`pricing.sections.${si}.items.${ii}.tags`,{type:"textarea",dataType:"csv",separator:", ",full:true})}</div></article>`).join("")}</div></section>`).join("");
    attachBindings(root);
    $$('[data-price-action]',root).forEach(btn=>btn.addEventListener('click',()=>{const secNode=btn.closest('[data-section-index]');const si=Number(secNode.dataset.sectionIndex);const action=btn.dataset.priceAction;if(action==='up-section')move(state.pricing.sections,si,-1);if(action==='down-section')move(state.pricing.sections,si,1);if(action==='add-item')state.pricing.sections[si].items.push({name:'Nouveau pack',price:'sur devis',details:[],tags:[]});if(action==='remove-section'&&confirm('Supprimer cette section et tous ses packs ?'))state.pricing.sections.splice(si,1);if(action.includes('item')){const ii=Number(btn.closest('[data-item-index]')?.dataset.itemIndex);if(action==='up-item')move(state.pricing.sections[si].items,ii,-1);if(action==='down-item')move(state.pricing.sections[si].items,ii,1);if(action==='remove-item'&&confirm('Supprimer ce pack ?'))state.pricing.sections[si].items.splice(ii,1);}renderPricing();renderStats();}));
  };


  const humanizeKey = key => String(key)
    .replace(/([a-zà-ÿ])([A-Z])/g, "$1 $2")
    .replace(/[-_]/g, " ")
    .replace(/^./, c => c.toUpperCase());

  const renderCompleteNode = (value, path, label, depth = 0) => {
    if (Array.isArray(value)) {
      const body = value.length
        ? value.map((item, index) => renderCompleteNode(item, `${path}.${index}`, `${label} · ${index + 1}`, depth + 1)).join("")
        : '<p class="complete-empty">Liste vide — utilisez la rubrique spécialisée pour ajouter un élément.</p>';
      return `<details class="complete-group" ${depth < 1 ? "open" : ""}><summary>${h(label)} <small>${value.length} élément(s)</small></summary><div class="complete-group-body">${body}</div></details>`;
    }
    if (value && typeof value === "object") {
      const entries = Object.entries(value);
      const body = entries.length
        ? entries.map(([key, item]) => renderCompleteNode(item, `${path}.${key}`, humanizeKey(key), depth + 1)).join("")
        : '<p class="complete-empty">Objet vide.</p>';
      return `<details class="complete-group" ${depth < 1 ? "open" : ""}><summary>${h(label)} <small>${entries.length} champ(s)</small></summary><div class="complete-group-body">${body}</div></details>`;
    }
    const text = String(value ?? "");
    const opts = typeof value === "boolean"
      ? {type:"checkbox",full:true}
      : typeof value === "number"
        ? {type:"number",dataType:"number",full:true}
        : (text.length > 100 || text.includes("\n"))
          ? {type:"textarea",full:true}
          : {full:true};
    const search = `${label} ${path} ${text}`.toLowerCase();
    return `<div class="complete-leaf" data-complete-leaf data-search="${h(search)}">${field(label,path,opts)}<small class="complete-path">${h(path)}</small></div>`;
  };

  const applyCompleteSearch = () => {
    const root = $("[data-complete-editor]");
    if (!root) return;
    const term = $("[data-complete-search]")?.value.trim().toLowerCase() || "";
    const leaves = $$('[data-complete-leaf]', root);
    let shown = 0;
    leaves.forEach(node => {
      const visible = !term || node.dataset.search.includes(term);
      node.hidden = !visible;
      if (visible) shown += 1;
    });
    $("[data-complete-count]").textContent = `${shown} / ${leaves.length} champs`;
    if (term) $$('details.complete-group', root).forEach(group => group.open = true);
  };

  const renderComplete = () => {
    const root = $("[data-complete-editor]");
    if (!root) return;
    root.innerHTML = [
      renderCompleteNode(state.site, "site", "Site complet"),
      renderCompleteNode(state.pricing, "pricing", "Tarifs complets"),
      renderCompleteNode(state.gallery, "gallery", "Photographies et textes alternatifs"),
      renderCompleteNode(state.videos, "videos", "Vidéos et titres")
    ].join("");
    attachBindings(root);
    applyCompleteSearch();
  };

  const renderStats = () => { $("[data-stats]").innerHTML = [['Photos',state.gallery.filter(x=>x.published!==false).length],['Vidéos',state.videos.filter(x=>x.published!==false).length],['Packs',state.pricing.sections.reduce((n,s)=>n+s.items.length,0)],['Sections accueil',state.site.homeSections.filter(x=>x.published!==false).length]].map(([l,v])=>`<div class="stat"><strong>${v}</strong><span>${l}</span></div>`).join(''); };
  const renderAll = () => { renderStats(); renderGeneral(); renderHomepage(); renderPages(); renderGallery(); renderVideos(); renderPricing(); renderComplete(); };

  const save = async (silent=false) => {
    normalizePositions(state.gallery); state.gallery.forEach(item => item.categoryLabel = categoryLabel(item.category));
    normalizePositions(state.videos); normalizePositions(state.site.homeSections); normalizePositions(state.site.services); normalizePositions(state.site.homeProjects); normalizePositions(state.site.process);
    const result = await api('/api/save',{method:'POST',body:JSON.stringify(state)});
    if (!silent) toast(`${result.message} · sauvegarde ${result.backup}`);
  };
  const build = async () => { loading(true,'Enregistrement et génération des pages…'); try { await save(true); const result = await api('/api/build',{method:'POST',body:'{}'}); toast(result.message); } catch(e) { toast(e.message,true); } finally { loading(false); } };
  const uploadFiles = async files => {
    loading(true,`Import de ${files.length} photo(s)…`);
    try {
      for (const file of files) {
        const data = await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file);});
        const result = await api('/api/upload',{method:'POST',body:JSON.stringify({filename:file.name,data})});
        const info = result.image;
        const guessed = info.id.startsWith('portrait')?'portraits':info.id.startsWith('immo')?'immobilier':info.id.startsWith('event')?'event':info.id.startsWith('voiture')?'sportmecanique':info.id.startsWith('sport')?'sport':'portraits';
        state.gallery.push({...info, category:guessed, categoryLabel:categoryLabel(guessed), alt:file.name.replace(/[-_]/g,' ').replace(/\.[^.]+$/,''), published:true, position:state.gallery.length+1});
      }
      renderGallery(); renderHomepage(); renderStats(); toast('Photos importées. Complétez les textes alternatifs puis enregistrez.');
    } catch(e) { toast(e.message,true); } finally { loading(false); }
  };

  const setupNavigation = () => $$('.nav-item').forEach(btn => btn.addEventListener('click', () => { $$('.nav-item').forEach(x=>x.classList.toggle('active',x===btn)); $$('[data-panel]').forEach(p=>p.classList.toggle('active',p.dataset.panel===btn.dataset.tab)); $('[data-page-title]').textContent=btn.textContent; scrollTo({top:0,behavior:'smooth'}); }));
  const setupActions = () => {
    const download = $('[data-download]');
    download.href = `/api/download?token=${encodeURIComponent(token)}`;
    download.addEventListener('click', async event => { event.preventDefault(); loading(true,'Préparation du ZIP de publication…'); try { await save(true); await api('/api/build',{method:'POST',body:'{}'}); window.location.assign(download.href); toast('Archive prête à télécharger'); } catch(e) { toast(e.message,true); } finally { loading(false); } });
    $$('[data-action="save"]').forEach(b=>b.addEventListener('click', async () => { loading(true,'Enregistrement…'); try { await save(); } catch(e) { toast(e.message,true); } finally { loading(false); } }));
    $$('[data-action="build"]').forEach(b=>b.addEventListener('click', build));
    $('[data-action="backup"]')?.addEventListener('click', async()=>{try{const r=await api('/api/backup',{method:'POST',body:'{}'});toast(`${r.message} · ${r.backup}`);}catch(e){toast(e.message,true);}});
    $('[data-action="add-home-custom"]')?.addEventListener('click',()=>{state.site.homeSections.push({id:uid('bloc'),type:'custom',title:'Nouveau bloc libre',eyebrow:'Nouveau',text:'Ajoutez votre texte ici.',ctaLabel:'',ctaHref:'',style:'dark',published:true,position:state.site.homeSections.length+1});renderHomepage();renderStats();});
    $('[data-action="add-video"]')?.addEventListener('click',()=>{state.videos.push({id:'',title:'Nouvelle vidéo',category:'event',layout:'standard',published:true,position:state.videos.length+1});renderVideos();renderStats();});
    $('[data-action="add-section"]')?.addEventListener('click',()=>{state.pricing.sections.push({id:`section-${state.pricing.sections.length+1}`,title:'Nouvelle section',subtitle:'',items:[]});renderPricing();renderStats();});
    $('[data-action="add-gallery"]')?.addEventListener('click',()=>toast('Utilisez « Ajouter des photos » pour créer automatiquement une fiche.',true));
    $('[data-upload]')?.addEventListener('change',e=>{if(e.target.files.length)uploadFiles([...e.target.files]);e.target.value='';});
    $('[data-gallery-search]')?.addEventListener('input',renderGallery); $('[data-gallery-filter]')?.addEventListener('change',renderGallery);
    $('[data-complete-search]')?.addEventListener('input',applyCompleteSearch);
  };

  const init = async () => {
    setupNavigation(); setupActions(); loading(true,'Chargement du contenu…');
    try {
      const response = await fetch('/api/data',{cache:'no-store'});
      if (!response.ok) throw new Error(`Erreur serveur ${response.status}`);
      state = await response.json(); delete state.pillow; migrateState(); renderAll(); toast('Éditeur prêt');
    } catch(e) { toast(`Chargement impossible : ${e.message}`,true); }
    finally { loading(false); }
  };
  init();
})();
