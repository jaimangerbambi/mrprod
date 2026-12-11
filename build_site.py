#!/usr/bin/env python3
"""Génère le site statique MR Prod à partir des fichiers JSON de content/.

Aucune dépendance n'est requise pour générer les pages. Pillow est utilisée si elle
est installée afin d'optimiser automatiquement les images et produire des WebP.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote as url_quote

ROOT = Path(__file__).resolve().parent
CONTENT = ROOT / "content"
PUBLIC = ROOT / "htdocs"
DIST = ROOT / "dist"

try:
    from PIL import Image, ImageOps
except Exception:  # Pillow reste optionnelle
    Image = None
    ImageOps = None


def load_json(name: str) -> Any:
    return json.loads((CONTENT / name).read_text(encoding="utf-8"))


def esc(value: Any, quote: bool = True) -> str:
    return html.escape(str(value), quote=quote)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=path.parent, newline="\n") as handle:
        handle.write(text)
        temp_name = handle.name
    os.replace(temp_name, path)


def json_ld(data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script type="application/ld+json">{raw}</script>'


def canonical(site: dict[str, Any], path: str) -> str:
    base = site["baseUrl"].rstrip("/")
    return base + ("/" if not path else "/" + path.lstrip("/"))


@lru_cache(maxsize=8)
def asset_version(relative_path: str) -> str:
    """Empreinte courte du contenu d'un fichier statique (CSS/JS), utilisée en
    cache-busting : sans elle, le Cache-Control "immutable" du .htaccess peut
    faire qu'un visiteur déjà venu sur le site ne voie jamais une mise à jour
    de site.css / site.js tant que son navigateur n'est pas vidé."""
    import hashlib
    try:
        data = (PUBLIC / relative_path).read_bytes()
    except FileNotFoundError:
        return "0"
    return hashlib.md5(data).hexdigest()[:8]


@lru_cache(maxsize=512)
def _actual_image_width(path: str, default: int) -> int:
    if Image is None:
        return default
    try:
        with Image.open(path) as opened:
            return int(opened.width)
    except Exception:
        return default


def _ensure_mid_variant(stem: Path) -> None:
    """Crée la variante 960 px (WebP) si elle manque : taille idéale pour les téléphones."""
    target = stem.with_name(stem.name + "-960.webp")
    if target.exists() or Image is None:
        return
    source = next((c for c in (stem.with_name(stem.name + ".webp"), stem.with_suffix(".jpg"), stem.with_suffix(".jpeg"), stem.with_suffix(".png")) if c.exists()), None)
    if source is None or not stem.with_name(stem.name + "-1280.webp").exists():
        return
    try:
        with Image.open(source) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            if im.width > 960:
                im = im.resize((960, round(im.height * 960 / im.width)), Image.LANCZOS)
            im.save(target, "WEBP", quality=78, method=6)
    except Exception:
        pass


def og_image_path(src: str) -> tuple[str, int, int]:
    """Image d'aperçu de partage (WhatsApp, réseaux) : 1200x630, JPEG léger, générée une fois."""
    p = PUBLIC / src
    if not p.suffix:
        p = next((p.with_suffix(ext) for ext in (".jpg", ".jpeg", ".png", ".webp") if p.with_suffix(ext).exists()), p)
    if Image is None or not p.exists():
        return p.relative_to(PUBLIC).as_posix(), 0, 0
    target = PUBLIC / "images" / "og" / (p.stem + ".jpg")
    if not target.exists():
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im = ImageOps.fit(im, (1200, 630), Image.LANCZOS, centering=(0.5, 0.45))
                im.save(target, "JPEG", quality=80, optimize=True, progressive=True)
        except Exception:
            return p.relative_to(PUBLIC).as_posix(), 0, 0
    return target.relative_to(PUBLIC).as_posix(), 1200, 630


def image_variants(src: str) -> list[tuple[str, int]]:
    p = PUBLIC / src
    stem = p.with_suffix("") if p.suffix else p
    _ensure_mid_variant(stem)
    variants: list[tuple[str, int]] = []
    for suffix, width in (("-640.webp", 640), ("-960.webp", 960), ("-1280.webp", 1280), (".webp", 2000)):
        candidate = stem.with_name(stem.name + suffix)
        if candidate.exists():
            actual_width = _actual_image_width(str(candidate), width)
            variants.append((candidate.relative_to(PUBLIC).as_posix(), actual_width))
    return variants


def image_tag(
    src: str,
    alt: str,
    *,
    width: int | None = None,
    height: int | None = None,
    loading: str = "lazy",
    sizes: str = "100vw",
    class_name: str = "",
    data_full: bool = False,
    fetchpriority: str | None = None,
) -> str:
    attrs = [f'src="{esc(src)}"', f'alt="{esc(alt)}"', f'loading="{loading}"', 'decoding="async"']
    if width and height:
        attrs.extend((f'width="{int(width)}"', f'height="{int(height)}"'))
    if class_name:
        attrs.append(f'class="{esc(class_name)}"')
    if fetchpriority:
        attrs.append(f'fetchpriority="{esc(fetchpriority)}"')
    variants = image_variants(src)
    if variants:
        attrs.append('srcset="' + esc(", ".join(f"{url} {w}w" for url, w in variants)) + '"')
        attrs.append(f'sizes="{esc(sizes)}"')
    if data_full:
        attrs.append(f'data-full="{esc(src)}"')
    return "<img " + " ".join(attrs) + ">"


def nav(site: dict[str, Any], current: str) -> str:
    ui = site.get("ui", {})
    links = sorted(
        (x for x in ui.get("navLinks", []) if x.get("published", True)),
        key=lambda x: x.get("position", 9999),
    )
    # Sur l'accueil, le menu fait défiler la page (one page) ; ailleurs, les
    # métiers mènent à leur page dédiée.
    metier_href = {m.get("navKey"): f'{m["slug"]}.html' for m in site.get("metierPages", []) if m.get("navKey")}
    desk: list[str] = []
    mobile: list[str] = []
    for item in links:
        href = item.get("href", "#")
        if current != "home" and item.get("key") in metier_href:
            href = metier_href[item["key"]]
        label = item.get("label", "Lien")
        aria = ' aria-current="page"' if item.get("key") == current else ""
        desk.append(f'<li><a href="{esc(href)}"{aria}>{esc(label)}</a></li>')
        mobile.append(f'<a href="{esc(href)}"{aria}>{esc(label)}</a>')
    home_suffix = ui.get("brandHomeSuffix", "accueil")
    return f"""
<a class="skip-link" href="#contenu">{esc(ui.get('skipLink','Aller au contenu'))}</a>
<header class="site-header" data-header>
  <div class="nav-shell">
    <a class="brand" href="index.html" aria-label="{esc(site['brand'])}, {esc(home_suffix)}">
      {signature_svg("brand-sign", "20 50 565 190")}
      <span><strong>{esc(site['brand'])}</strong><small>{esc(ui.get('brandSubtitle','Maison de production visuelle'))}</small></span>
    </a>
    <nav class="desktop-nav" aria-label="{esc(ui.get('mainNavAria','Navigation principale'))}"><ul>{''.join(desk)}</ul></nav>
    <a class="nav-cta" href="{esc(ui.get('navCtaHref','contact.html'))}">{esc(ui.get('navCtaLabel','Demander une proposition'))}</a>
    <button class="menu-toggle" type="button" aria-controls="mobile-nav" aria-expanded="false" aria-label="{esc(ui.get('menuOpenLabel','Ouvrir le menu'))}"><span></span><span></span></button>
  </div>
  <div class="mobile-panel" id="mobile-nav" hidden>
    <nav aria-label="{esc(ui.get('mobileNavAria','Navigation mobile'))}">{''.join(mobile)}</nav>
  </div>
</header>"""


def footer(site: dict[str, Any]) -> str:
    ui = site.get("ui", {})
    cfg = ui.get("footer", {})
    links = sorted(
        (x for x in cfg.get("links", []) if x.get("published", True)
         and not (x.get("requiresPage") and (site.get("pages", {}).get(x["requiresPage"], {}) or {"draft": True}).get("draft"))),
        key=lambda x: x.get("position", 9999),
    )
    link_html = "".join(
        f'<a href="{esc(item.get("href","#"))}" class="{"footer-secondary" if item.get("secondary") else ""}">{esc(item.get("label","Lien"))}</a>'
        for item in links
    )
    lightbox = ui.get("lightbox", {})
    metiers = "".join(f'<a href="{esc(x["slug"])}.html">{esc(x.get("footerLabel", x.get("navLabel", "")))}</a>' for x in site.get("metierPages", []))
    if metiers:
        if site.get("subscription"):
            metiers += f'<a href="{esc(site["subscription"]["slug"])}.html">{esc(site["subscription"].get("navLabel", "Abonnement"))}</a>'
        metiers = f'<div><h2>{esc(cfg.get("servicesTitle", "Prestations"))}</h2>{metiers}<a href="a-propos.html">{esc(cfg.get("aboutLabel", "À propos"))}</a></div>'
    return f"""
<footer class="site-footer">
  <div class="footer-grid{' footer-grid-4' if metiers else ''}">
    <div>
      <a class="footer-brand" href="index.html">{esc(site['brand'])}</a>
      <p>{esc(cfg.get('description', site.get('profession','')))}</p>
    </div>
    {metiers}
    <div>
      <h2>{esc(cfg.get('contactTitle','Contact'))}</h2>
      <a href="mailto:{esc(site['email'])}">{esc(site['email'])}</a>
      <a href="tel:{esc(site['phoneHref'])}">{esc(site['phoneDisplay'])}</a>
      <a href="{esc(site['instagramUrl'])}" target="_blank" rel="noopener noreferrer">{esc(cfg.get('instagramPrefix','Instagram'))} {esc(site['instagramLabel'])}</a>
    </div>
    <div>
      <h2>{esc(cfg.get('informationTitle','Informations'))}</h2>
      {link_html}
    </div>
  </div>
  <div class="footer-bottom"><span>© <span data-year></span> {esc(site['person'])}. {esc(cfg.get('rightsText','Tous droits réservés.'))}</span><a href="#top">{esc(cfg.get('backToTop','Retour en haut ↑'))}</a></div>
</footer>
<dialog class="lightbox" data-lightbox aria-label="{esc(lightbox.get('dialogLabel','Agrandissement de l’image'))}">
  <button type="button" class="lightbox-close" data-lightbox-close aria-label="{esc(lightbox.get('closeLabel','Fermer'))}">×</button>
  <img data-lightbox-image alt="">
  <p data-lightbox-caption></p>
</dialog>
{quick_contact(site)}
<script src="assets/js/site.js?v={asset_version('assets/js/site.js')}" defer></script>"""


def testimonials_section(site: dict[str, Any], page_slug: str | None = None) -> str:
    """Section d'avis clients. Accueil : tous les avis ; page univers : seulement ceux liés à la page."""
    cfg = site.get("testimonials", {})
    items = sorted(
        (x for x in cfg.get("items", []) if x.get("published", True) and str(x.get("quote", "")).strip()),
        key=lambda x: x.get("position", 9999),
    )
    if page_slug:
        items = [x for x in items if page_slug in x.get("pages", [])]
    if not items:
        return ""
    stars = '<span class="testimonial-stars" aria-hidden="true">★★★★★</span>'
    cards = ""
    for x in items:
        context = f'<span>{esc(x["context"])}</span>' if x.get("context") else ""
        cards += (f'<figure class="testimonial-card">{stars}<blockquote><p>{esc(x["quote"])}</p></blockquote>'
                  f'<figcaption><strong>{esc(x.get("author", ""))}</strong>{context}</figcaption></figure>')
    google_url = str(cfg.get("googleUrl", "")).strip()
    link = (f'<a class="text-link" href="{esc(google_url)}" target="_blank" rel="noopener noreferrer">'
            f'{esc(cfg.get("googleLinkLabel", "Voir les avis sur Google"))} <span aria-hidden="true">↗</span></a>') if google_url else ""
    rating = (f'<p class="testimonial-rating"><span aria-hidden="true">★</span> <strong>{esc(cfg["ratingLabel"])}</strong>'
              f'{f" · {link}" if link else ""}</p>') if cfg.get("ratingLabel") else link
    return f"""
      <section class="testimonials section-shell{' testimonials-single' if len(items) == 1 else ''}" aria-labelledby="testimonials-title-{esc(page_slug or 'home')}">
        <div class="section-heading"><div><p class="eyebrow">{esc(cfg.get('eyebrow', 'Avis clients'))}</p><h2 id="testimonials-title-{esc(page_slug or 'home')}">{esc(cfg.get('title', 'Ils m’ont fait confiance.'))}</h2></div>{rating}</div>
        <div class="testimonial-grid">{cards}</div>{f'<p class="reviews-note">{esc(cfg["reviewsNote"])}</p>' if cfg.get('reviewsNote') else ''}{'' if page_slug else client_logos(cfg)}
      </section>"""


def client_logos(cfg: dict[str, Any]) -> str:
    """Bandeau « Ils m'ont fait confiance » : logo si le fichier existe, sinon le nom en typographie."""
    clients = [c for c in cfg.get("clients", []) if c.get("published", True) and c.get("name")]
    if not clients:
        return ""
    items = []
    for c in clients:
        logo = str(c.get("logo", "")).strip()
        if logo and (PUBLIC / logo).exists():
            try:
                from PIL import Image as _Img
                with _Img.open(PUBLIC / logo) as _im:
                    lw, lh = _im.size
                dims = f' width="{lw}" height="{lh}"'
            except Exception:
                dims = ''
            inner = f'<img src="{esc(logo)}" alt="Logo {esc(c["name"])}"{dims} loading="lazy" decoding="async">'
        else:
            inner = f'<span class="client-name">{esc(c["name"])}</span>'
        url = str(c.get("url", "")).strip()
        inner = f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{inner}</a>' if url else inner
        items.append(f'<li>{inner}</li>')
    return (f'<div class="clients"><p class="eyebrow">{esc(cfg.get("clientsTitle", "Ils m’ont fait confiance"))}</p>'
            f'<ul class="client-list">{"".join(items)}</ul></div>')


def quick_contact(site: dict[str, Any]) -> str:
    """Barre fixe en bas d'écran sur mobile : Appeler / WhatsApp."""
    cfg = site.get("quickContact", {})
    if not cfg.get("enabled", True):
        return ""
    number = re.sub(r"\D", "", cfg.get("whatsappNumber") or site["phoneHref"])
    message = cfg.get("whatsappMessage", "Bonjour, je vous contacte depuis le site MR Prod au sujet d’un projet.")
    wa_url = f"https://wa.me/{number}?text={url_quote(message)}"
    phone_icon = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z"/></svg>'
    chat_icon = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21l1.7-5A8.5 8.5 0 1 1 8 19.3z"/></svg>'
    return (
        f'<nav class="quick-contact" aria-label="{esc(cfg.get("label", "Contact rapide"))}">'
        f'<a href="tel:{esc(site["phoneHref"])}">{phone_icon}{esc(cfg.get("callLabel", "Appeler"))}</a>'
        f'<a class="quick-whatsapp" href="{esc(wa_url)}" target="_blank" rel="noopener noreferrer">{chat_icon}{esc(cfg.get("whatsappLabel", "WhatsApp"))}</a>'
        f'</nav>'
    )


SIGN_MAIN = ("M30 190 C60 120 80 60 95 70 C110 80 90 170 100 180 C115 130 140 60 160 70 C178 80 150 175 165 182 "
             "C185 120 215 70 240 72 C262 74 250 120 225 128 C210 133 205 120 222 118 C260 112 270 175 300 180 C340 186 380 120 430 110 "
             "C480 100 540 130 570 95")
SIGN_UNDER = "M60 218 C200 200 380 232 560 192"


def same_as(site: dict[str, Any]) -> list[str]:
    """Profils officiels (Instagram, YouTube…) pour le champ sameAs des données structurées."""
    return [u for u in (site.get("instagramUrl"), site.get("youtubeUrl")) if u]


def signature_svg(cls: str, view_box: str = "0 0 600 260") -> str:
    """Signature « MR » dorée (logo), réutilisée dans l'en-tête, l'intro et l'accueil."""
    return (f'<svg class="{cls}" viewBox="{view_box}" aria-hidden="true" focusable="false">'
            f'<path class="sign-main" pathLength="1" d="{SIGN_MAIN}"/>'
            f'<path class="sign-under" pathLength="1" d="{SIGN_UNDER}"/></svg>')


def head(
    site: dict[str, Any],
    *,
    title: str,
    description: str,
    path: str,
    current: str,
    og_image: str | None = None,
    robots: str = "index,follow,max-image-preview:large",
    extra: str = "",
    theme: str = "atelier",
) -> str:
    ui = site.get("ui", {})
    media_ui = ui.get("media", {})
    url = canonical(site, path)
    chosen_image = og_image or ui.get("defaultOgImage", "images/voiture-12.jpg")
    og_path, og_w, og_h = og_image_path(chosen_image)
    image_url = canonical(site, og_path)
    og_size = f'\n  <meta property="og:image:width" content="{og_w}">\n  <meta property="og:image:height" content="{og_h}">' if og_w else ""
    language = ui.get("language", "fr")
    return f"""<!doctype html>
<html lang="{esc(language)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="robots" content="{esc(robots)}">
  <link rel="canonical" href="{esc(url)}">
  <link rel="icon" href="logoMrProd.png" type="image/png">
  <meta name="theme-color" content="{esc(ui.get('themeColor','#0a0a09'))}">
  <link rel="icon" href="favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="apple-touch-icon.png">
  <link rel="preload" href="assets/fonts/anybody-900-wide-latin.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preload" href="assets/fonts/syne-latin.woff2" as="font" type="font/woff2" crossorigin>
  <link rel="preconnect" href="https://www.youtube-nocookie.com">
  <link rel="preconnect" href="https://i.ytimg.com">
  <meta property="og:locale" content="{esc(site.get('locale','fr_FR'))}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="{esc(site['brand'])}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{esc(url)}">
  <meta property="og:image" content="{esc(image_url)}">{og_size}
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <meta name="twitter:image" content="{esc(image_url)}">
  <link rel="stylesheet" href="assets/css/site.css?v={asset_version('assets/css/site.css')}">
  {extra}
  <script>try{{var d=document.documentElement;if("{esc(current)}"==="home"&&!matchMedia("(prefers-reduced-motion: reduce)").matches){{d.classList.add("hero-wait");setTimeout(function(){{d.classList.add("hero-reveal","hero-in")}},7000);if(!sessionStorage.getItem("mr-intro")){{d.classList.add("intro-on");sessionStorage.setItem("mr-intro","1");setTimeout(function(){{d.classList.add("intro-done")}},4500)}}}}}}catch(e){{}}</script>
</head>
<body id="top" data-page="{esc(current)}" data-theme="atelier" data-universe="{esc(theme)}" data-menu-open-label="{esc(ui.get('menuOpenLabel','Ouvrir le menu'))}" data-menu-close-label="{esc(ui.get('menuCloseLabel','Fermer le menu'))}" data-youtube-title="{esc(media_ui.get('youtubeFallbackTitle','Vidéo YouTube'))}">
{('<div class="intro" aria-hidden="true">' + signature_svg('intro-sign', '20 50 565 190') + '</div>') if current == 'home' else ''}
{nav(site, current)}"""


def page_end(site: dict[str, Any]) -> str:
    return footer(site) + "\n</body>\n</html>\n"


def professional_schema(site: dict[str, Any], pricing: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = site.get("ui", {}).get("schema", {})
    schema: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "ProfessionalService",
        "name": site["brand"],
        "url": canonical(site, ""),
        "logo": canonical(site, "logoMrProd.png"),
        "image": canonical(site, cfg.get("defaultImage", "images/voiture-12.jpg")),
        "description": site["seo"]["homeDescription"],
        "email": site["email"],
        "telephone": site["phoneHref"],
        "founder": {"@type": "Person", "name": site["person"], "jobTitle": site["profession"]},
        "areaServed": site["areaServed"],
        "address": {"@type": "PostalAddress", "addressLocality": cfg.get("addressLocality", "Mandelieu-la-Napoule"), "addressCountry": cfg.get("addressCountry", "FR")},
        "geo": {
            "@type": "GeoCoordinates",
            "latitude": cfg.get("latitude", 43.5464),
            "longitude": cfg.get("longitude", 6.9381),
        },
        "sameAs": same_as(site),
        "priceRange": cfg.get("priceRange", "€€"),
    }
    # Lien vers la fiche Google : relie le site et la fiche comme une seule entreprise.
    gbp = site.get("business", {}).get("googleMapsUrl")
    if gbp:
        schema["hasMap"] = gbp
        schema["sameAs"] = schema["sameAs"] + [gbp]
    if site.get("business", {}).get("droneOperatorNumber"):
        schema["hasCredential"] = {"@type": "EducationalOccupationalCredential", "name": "Exploitant UAS enregistré auprès de la DGAC",
                                   "identifier": site["business"]["droneOperatorNumber"],
                                   "recognizedBy": {"@type": "GovernmentOrganization", "name": "Direction générale de l’Aviation civile (DGAC)"}}
    # Mêmes horaires que la fiche Google Business Profile.
    hours = site.get("business", {}).get("openingHours") or {}
    if hours.get("days") and hours.get("opens") and hours.get("closes"):
        schema["openingHoursSpecification"] = [{
            "@type": "OpeningHoursSpecification",
            "dayOfWeek": [f"https://schema.org/{d}" for d in hours["days"]],
            "opens": hours["opens"],
            "closes": hours["closes"],
        }]
    if pricing:
        catalogs = []
        for section in pricing.get("sections", []):
            niche = next((n for n in site.get("nichePages", []) if n.get("slug") == section.get("id")), None)
            for item in section.get("items", []):
                offer = {
                    "@type": "Offer",
                    "name": f"{section.get('title','')} — {item.get('name','')}",
                    "url": canonical(site, "tarifs.html") + "#" + section.get("id", ""),
                    "itemOffered": {"@type": "Service", "name": section.get("title", "")},
                }
                # Google attend un prix numérique : « À partir de 1 050 € » -> minPrice 1050 ; « Sur devis » -> pas de prix.
                digits = re.sub(r"\D", "", item.get("price", ""))
                if digits:
                    offer["priceSpecification"] = {"@type": "PriceSpecification", "minPrice": int(digits), "priceCurrency": "EUR", "valueAddedTaxIncluded": True}
                catalogs.append(offer)
        if catalogs:
            schema["hasOfferCatalog"] = {
                "@type": "OfferCatalog",
                "name": "Tarifs MR Prod",
                "itemListElement": catalogs,
            }
    return schema


FAQ_PRICE_LABELS = {"sport-mecanique": "le sport automobile", "immobilier-prestige": "l’immobilier de prestige", "evenementiel-premium": "l’événementiel"}


def faq_items(site: dict[str, Any], pricing: dict[str, Any] | None, general_only: bool = False) -> list[tuple[str, str]]:
    """Questions/réponses de l'accueil ; « {pricing} » est remplacé par les prix de départ réels."""
    parts = []
    for section in (pricing or {}).get("sections", []):
        nums = [int(re.sub(r"\D", "", x.get("price", ""))) for x in section.get("items", []) if re.sub(r"\D", "", x.get("price", ""))]
        if nums:
            parts.append(f"{min(nums):,} € pour {FAQ_PRICE_LABELS.get(section.get('id'), section.get('title', '').lower())}".replace(",", " "))
    price_text = ("Les offres commencent à " + ", ".join(parts[:-1]) + (" et " if len(parts) > 1 else "") + parts[-1] + ". "
                  "Les prix sont TTC (TVA non applicable, article 293 B du CGI), et chaque projet a son devis détaillé.") if parts else ""
    out = []
    for x in site.get("faqSection", {}).get("items", []):
        if general_only and x.get("metier"):
            continue
        a = x.get("a", "").replace("{pricing}", price_text)
        if x.get("q") and a:
            out.append((x["q"], a))
    return out


def home_graph(site: dict[str, Any], pricing: dict[str, Any] | None) -> dict[str, Any]:
    """Données structurées de l'accueil : site, entreprise, personne, services, FAQ."""
    base = canonical(site, "")
    business = professional_schema(site, pricing)
    business.pop("@context", None)
    business["@id"] = base + "#entreprise"
    business["founder"] = {"@id": base + "#matteo-roche"}
    places = site.get("areaServedPlaces") or [site.get("areaServed", "")]
    business["areaServed"] = [{"@type": "Country" if p == "France" else "Place", "name": p} for p in places]
    business["knowsAbout"] = ["Vidéo", "Photographie", "Prise de vue par drone", "Montage vidéo", "Étalonnage", "Sport automobile", "Immobilier de prestige", "Événementiel"]
    imgs = [site.get("ui", {}).get("schema", {}).get("defaultImage", "images/voiture-12.jpg")]
    for item in site.get("nichesSection", {}).get("items", []):
        imgs += item.get("images", [])[:1]
    business["image"] = [canonical(site, x) for x in dict.fromkeys(imgs)]
    legal = site.get("business", {})
    if legal.get("legalName"):
        business["legalName"] = f"{legal['legalName']} EI"
    if legal.get("siret"):
        business["identifier"] = {"@type": "PropertyValue", "propertyID": "SIRET", "value": legal["siret"].replace(" ", "")}
    off = legal.get("officeAddress")
    if off:
        business["address"] = {"@type": "PostalAddress", "streetAddress": off["streetAddress"], "postalCode": off["postalCode"], "addressLocality": off["addressLocality"], "addressRegion": "Provence-Alpes-Côte d’Azur", "addressCountry": "FR"}
    person = {
        "@type": "Person", "@id": base + "#matteo-roche", "name": site["person"], "jobTitle": "Vidéaste et photographe",
        "description": site["profession"], "worksFor": {"@id": base + "#entreprise"}, "url": base,
        "sameAs": same_as(site),
        "knowsAbout": business["knowsAbout"],
        "address": {"@type": "PostalAddress", "addressLocality": "Mandelieu-la-Napoule", "addressRegion": "Provence-Alpes-Côte d’Azur", "addressCountry": "FR"},
    }
    website = {"@type": "WebSite", "@id": base + "#site", "url": base, "name": site["brand"], "inLanguage": "fr-FR", "publisher": {"@id": base + "#entreprise"}}
    graph = [website, business, person]
    sections = {s.get("id"): s for s in (pricing or {}).get("sections", [])}
    for item in site.get("nichesSection", {}).get("items", []):
        svc = {
            "@type": "Service", "name": f"Vidéaste et photographe – {item.get('label', '')}", "serviceType": item.get("label", ""),
            "description": f"{item.get('text', '')} Pour : {item.get('audience', '')}",
            "provider": {"@id": base + "#entreprise"}, "areaServed": business["areaServed"],
            "url": canonical(site, item.get("slug", "") + ".html") if site.get("metierPages") else base + "#" + item.get("anchor", ""),
            "image": canonical(site, (item.get("images") or [""])[0]),
        }
        nums = [int(re.sub(r"\D", "", x.get("price", ""))) for x in sections.get(item.get("slug"), {}).get("items", []) if re.sub(r"\D", "", x.get("price", ""))]
        if nums:
            svc["offers"] = {"@type": "AggregateOffer", "lowPrice": min(nums), "highPrice": max(nums), "priceCurrency": "EUR", "url": canonical(site, "tarifs.html") + "#" + item.get("slug", "")}
        graph.append(svc)
    for m in site.get("metierPages", []):
        if m.get("secondary"):
            graph.append({"@type": "Service", "name": m.get("schemaName", m.get("navLabel", "")), "serviceType": m.get("serviceTypes", []),
                          "description": m.get("description", ""), "provider": {"@id": base + "#entreprise"}, "areaServed": business["areaServed"],
                          "url": canonical(site, m["slug"] + ".html"), "image": canonical(site, m.get("heroImage", ""))})
    for x in (pricing or {}).get("extras", []):
        graph.append({"@type": "Service", "name": x.get("title", ""), "description": x.get("text", ""), "provider": {"@id": base + "#entreprise"},
                      "areaServed": business["areaServed"], "url": canonical(site, "tarifs.html") + "#" + x.get("id", ""),
                      "offers": {"@type": "Offer", "url": canonical(site, "tarifs.html") + "#" + x.get("id", ""),
                                 "priceSpecification": {"@type": "UnitPriceSpecification", "price": x.get("priceValue"), "priceCurrency": "EUR", "unitText": x.get("unitText", "jour"), "valueAddedTaxIncluded": True}}})
    faq_on = any(x.get("type") == "faq" and x.get("published", True) for x in site.get("homeSections", []))
    qa = faq_items(site, pricing) if faq_on else []
    if qa:
        graph.append({"@type": "FAQPage", "@id": base + "#faq", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]})
    return {"@context": "https://schema.org", "@graph": graph}


def breadcrumb_schema(site: dict[str, Any], trail: list[tuple[str, str]]) -> dict[str, Any]:
    """trail: liste de (label, path) depuis l'accueil jusqu'à la page courante."""
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": label, "item": canonical(site, path)}
            for i, (label, path) in enumerate(trail)
        ],
    }


def home_page(site: dict[str, Any], gallery: list[dict[str, Any]], pricing: dict[str, Any] | None = None) -> str:
    """Génère l'accueil à partir de sections ordonnables.

    Les anciennes clés restent compatibles, mais l'éditeur peut maintenant masquer,
    déplacer et ajouter des sections libres sans modifier le code.
    """
    image_dimensions = {x["src"]: (x.get("width"), x.get("height"), x.get("alt", "")) for x in gallery}

    def link_button(label: str, href: str, cls: str = "button button-primary") -> str:
        if not str(label or "").strip() or not str(href or "").strip():
            return ""
        return f'<a class="{esc(cls)}" href="{esc(href)}">{esc(label)}</a>'

    def ordered(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted((x for x in items if x.get("published", True)), key=lambda x: x.get("position", 9999))

    default_sections = [
        {"id": "hero", "type": "hero", "title": "Message principal", "published": True, "position": 1},
        {"id": "showreel", "type": "showreel", "title": "Showreel", "published": True, "position": 2},
        {"id": "services", "type": "services", "title": "Savoir-faire", "published": True, "position": 3},
        {"id": "about", "type": "about", "title": "À propos", "published": True, "position": 4},
        {"id": "projects", "type": "projects", "title": "Sélection photo", "published": True, "position": 5},
        {"id": "process", "type": "process", "title": "Méthode", "published": True, "position": 6},
        {"id": "final-cta", "type": "finalCta", "title": "Appel à l’action final", "published": True, "position": 7},
    ]
    sections = site.get("homeSections") or default_sections

    def render_hero(_: dict[str, Any]) -> str:
        hero = site.get("hero", {})
        media_ui = site.get("ui", {}).get("media", {})
        hero_imgs = []
        for i, item in enumerate(hero.get("images", [])[:3]):
            src = item.get("src", "")
            w, hh, default_alt = image_dimensions.get(src, (1200, 1600, item.get("alt", "")))
            alt = item.get('alt') or default_alt or item.get('label', 'Réalisation MR Prod')
            hero_imgs.append(f"""<figure class="hero-shot hero-shot-{i+1}">
              <button type="button" class="image-button" data-lightbox-src="{esc(src)}" data-lightbox-alt="{esc(alt)}" aria-label="{esc(media_ui.get('enlargePrefix','Agrandir'))} : {esc(alt)}">
                {image_tag(src, alt, width=w, height=hh, loading='eager', sizes='(max-width: 760px) 78vw, 28vw', fetchpriority='high' if i == 0 else None)}
              </button>
              <figcaption>{esc(item.get('label', 'Réalisation'))}</figcaption>
            </figure>""")
        tags = ''.join(f'<li>{esc(tag)}</li>' for tag in hero.get('tags', []))
        actions = link_button(hero.get('primaryCta', ''), hero.get('primaryHref', 'contact.html')) + link_button(hero.get('secondaryCta', ''), hero.get('secondaryHref', 'galerie.html'), 'button button-ghost')
        return f"""
      <section class="hero section-shell">
        <div class="hero-copy">
          <p class="eyebrow">{esc(hero.get('eyebrow', ''))}</p>
          <h1>{esc(hero.get('title', ''))}</h1>
          <p class="hero-lead">{esc(hero.get('text', ''))}</p>
          <div class="hero-actions">{actions}</div>
          <p class="cta-note">{esc(hero.get('note', ''))}</p>
          <ul class="tag-list" aria-label="{esc(hero.get('tagsAriaLabel','Domaines d’intervention'))}">{tags}</ul>
        </div>
        <div class="hero-gallery" aria-label="{esc(hero.get('galleryAriaLabel','Aperçu des réalisations'))}">{''.join(hero_imgs)}</div>
      </section>"""

    def render_showreel(_: dict[str, Any]) -> str:
        show = site.get('showreel', {})
        video_id = site.get('showreelId', '')
        return f"""
      <section class="showreel section-shell" aria-labelledby="showreel-title">
        <div class="section-heading"><div><p class="eyebrow">{esc(show.get('eyebrow','Film'))}</p><h2 id="showreel-title">{esc(show.get('title','Showreel'))}</h2></div>{link_button((show.get('linkLabel','') + ' →') if show.get('linkLabel') else '', show.get('linkHref','#univers'), 'text-link')}</div>
        <article class="video-poster" data-youtube="{esc(video_id)}" data-title="{esc(show.get('title','Showreel MR Prod'))}">
          <img src="https://i.ytimg.com/vi/{esc(video_id)}/maxresdefault.jpg" alt="{esc(show.get('posterAlt','Aperçu du showreel MR Prod'))}" loading="lazy" width="1280" height="720">
          <button type="button" data-video-play aria-label="{esc(show.get('playLabel','Lire le showreel'))}"><span aria-hidden="true">▶</span><strong>{esc(show.get('playLabel','Lire le showreel'))}</strong></button>
        </article>
      </section>"""

    def render_services(_: dict[str, Any]) -> str:
        cfg = site.get('servicesSection', {})
        cards = "".join(f"""<article class="service-card theme-{esc(item.get('theme','atelier'))}">
          <p class="service-index">0{item.get('position','')}</p><h3>{esc(item.get('title',''))}</h3><p>{esc(item.get('text',''))}</p><a href="{esc(item.get('link','#'))}">{esc(item.get('linkLabel','En savoir plus'))} <span aria-hidden="true">↗</span></a>
        </article>""" for item in ordered(site.get('services', [])))
        return f"""
      <section class="services section-shell" id="univers" aria-labelledby="services-title">
        <div class="section-heading"><div><p class="eyebrow">{esc(cfg.get('eyebrow','Savoir-faire'))}</p><h2 id="services-title">{esc(cfg.get('title','Des contenus adaptés à chaque diffusion.'))}</h2></div></div>
        <div class="service-grid">{cards}</div>
      </section>"""

    def render_about_home(_: dict[str, Any]) -> str:
        about = site.get('about', {})
        src = about.get('image', '')
        w, hh, default_alt = image_dimensions.get(src, (1600, 2000, ''))
        img = f'<figure class="ah-fig">{image_tag(src, about.get("imageAlt") or default_alt, width=w, height=hh, sizes="(max-width: 760px) 92vw, 40vw")}</figure>' if src else ''
        paragraphs = ''.join(f'<p>{esc(p)}</p>' for p in about.get('paragraphs', []))
        return f"""
      <section class="cine-section tex ah" id="a-propos" aria-labelledby="ah-title">
        <div class="section-shell ah-grid">
          {img}
          <div class="ah-copy"><p class="eyebrow">{esc(about.get('eyebrow', 'Qui je suis'))}</p><h2 id="ah-title" class="sub-title">{lines_html(about.get('titleLines') or [about.get('title', '')])}</h2>{paragraphs}
            <div class="cine-actions"><a class="button button-ghost" href="a-propos.html">{esc(about.get('linkLabel', 'En savoir plus sur moi'))}</a></div></div>
        </div>
      </section>"""

    def render_about(_: dict[str, Any]) -> str:
        about = site.get('about', {})
        paragraphs = ''.join(f'<p>{esc(p)}</p>' for p in about.get('paragraphs', []))
        return f"""
      <section class="about-strip">
        <div class="section-shell about-grid"><p class="eyebrow">{esc(about.get('eyebrow','À propos'))}</p><div><h2>{esc(about.get('title',''))}</h2>{paragraphs}</div></div>
      </section>"""

    def render_projects(_: dict[str, Any]) -> str:
        cfg = site.get('projectsSection', {})
        rows = []
        for project in ordered(site.get('homeProjects', [])):
            imgs = []
            for src in project.get('images', []):
                w, hh, alt = image_dimensions.get(src, (1200, 900, project.get('title', 'Réalisation')))
                imgs.append(f'<figure>{image_tag(src, alt, width=w, height=hh, sizes="(max-width: 760px) 86vw, 26vw", data_full=True)}</figure>')
            rows.append(f"""<article class="project-row theme-{esc(project.get('theme','atelier'))}">
              <div class="project-copy"><p class="eyebrow">{esc(cfg.get('cardEyebrow','Portfolio'))}</p><h3>{esc(project.get('title',''))}</h3><p>{esc(project.get('text',''))}</p><a class="text-link" href="{esc(project.get('link','#'))}">{esc(cfg.get('cardLinkLabel','Voir la série'))} <span aria-hidden="true">→</span></a></div>
              <div class="project-images">{''.join(imgs)}</div>
            </article>""")
        return f"""
      <section class="projects section-shell" aria-labelledby="projects-title">
        <div class="section-heading"><div><p class="eyebrow">{esc(cfg.get('eyebrow','Sélection photo'))}</p><h2 id="projects-title">{esc(cfg.get('title','Quelques univers.'))}</h2></div>{link_button((cfg.get('linkLabel','') + ' →') if cfg.get('linkLabel') else '', cfg.get('linkHref','#univers'), 'text-link')}</div>
        <div class="project-list">{''.join(rows)}</div>
      </section>"""

    def render_process(_: dict[str, Any]) -> str:
        cfg = site.get('processSection', {})
        steps = ''.join(f"""<li><span>{esc(step.get('number',''))}</span><div><h3>{esc(step.get('title',''))}</h3><p>{esc(step.get('text',''))}</p></div></li>""" for step in ordered(site.get('process', [])))
        return f"""
      <section class="process section-shell" aria-labelledby="process-title">
        <div class="section-heading"><div><p class="eyebrow">{esc(cfg.get('eyebrow','Méthode'))}</p><h2 id="process-title">{esc(cfg.get('title','Un processus clair, de l’idée à la livraison.'))}</h2></div></div>
        <ol>{steps}</ol>
      </section>"""

    def render_final_cta(_: dict[str, Any]) -> str:
        cta = site.get('finalCta', {})
        return f"""
      <section class="final-cta section-shell"><p class="eyebrow">{esc(cta.get('eyebrow','Votre projet'))}</p><h2>{esc(cta.get('title','Créons un contenu qui vous ressemble.'))}</h2><p>{esc(cta.get('text',''))}</p>{link_button(cta.get('ctaLabel','Obtenir un devis'), cta.get('ctaHref','contact.html'))}</section>"""

    def render_custom(section: dict[str, Any]) -> str:
        style = section.get('style', 'dark')
        text = ''.join(f'<p>{esc(p)}</p>' for p in str(section.get('text','')).splitlines() if p.strip())
        return f"""
      <section class="custom-section custom-section-{esc(style)} section-shell">
        <div class="section-heading"><div><p class="eyebrow">{esc(section.get('eyebrow',''))}</p><h2>{esc(section.get('title',''))}</h2></div></div>
        <div class="custom-section-body">{text}{link_button(section.get('ctaLabel',''), section.get('ctaHref',''))}</div>
      </section>"""

    # ------------------------------------------------------------------
    # Accueil « noir cinéma » (refonte 2026-12) : 5 sections simples.
    # ------------------------------------------------------------------
    def render_cinema_hero(_: dict[str, Any]) -> str:
        hero = site.get('hero', {})
        lines = hero.get('displayTitle') or [hero.get('title', '')]
        title = ' '.join(f'<span class="line{" line-alt" if i else ""}">{esc(line)}</span>' for i, line in enumerate(lines))
        bg_src = hero.get('backgroundImage') or (hero.get('images') or [{}])[0].get('src', '')
        w, hh, default_alt = image_dimensions.get(bg_src, (2600, 2080, ''))
        bg_alt = hero.get('backgroundAlt') or default_alt
        media = image_tag(bg_src, bg_alt, width=w, height=hh, loading='eager', sizes='100vw', class_name='cine-bg', fetchpriority='high') if bg_src else ''
        video = hero.get('videoSrc', '')
        yt_bg = hero.get('youtubeBackgroundId', '')
        if yt_bg and not video:
            # Le showreel YouTube tourne en fond (sans le son) ; la photo reste
            # affichée tant que la vidéo n'a pas démarré (le JS charge l'iframe
            # après le chargement de la page pour ne pas ralentir l'affichage).
            poster = image_tag(bg_src, bg_alt, width=w, height=hh, loading='eager', sizes='100vw', fetchpriority='high') if bg_src else ''
            media = f'<div class="cine-bg cine-yt" data-yt-bg="{esc(yt_bg)}" data-yt-start="{esc(hero.get('youtubeBackgroundStart', 0))}" data-yt-ar="{esc(hero.get('youtubeBackgroundRatio', 2.4))}" style="--yt-ar: {esc(hero.get('youtubeBackgroundRatio', 2.4))}" data-yt-title="{esc(hero.get("youtubeBackgroundTitle", "Showreel MR Prod (vidéo d’ambiance)"))}">{poster}</div>'
        if video:
            media = (f'<video class="cine-bg" autoplay muted loop playsinline preload="metadata" poster="{esc(bg_src)}" aria-hidden="true">'
                     f'<source src="{esc(video)}" type="video/mp4"></video>')
        showreel = ''
        if site.get('showreelId'):
            showreel = (f'<button type="button" class="button button-ghost" data-showreel="{esc(site["showreelId"])}" data-title="{esc(site.get("showreel", {}).get("title", "Showreel"))}">'
                        f'<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z"/></svg>'
                        f'{esc(hero.get("showreelLabel", "Showreel"))}</button>')
        if hero.get('layout') == 'full':
            # Même en-tête que les pages métiers : photo plein écran, titre,
            # texte et boutons visibles dès l'arrivée, sans défiler.
            kicker = str(hero.get('seoH1Prefix', '')).strip().rstrip(':').strip()
            # Le « : » masqué fait lire le H1 comme une seule phrase aux moteurs
            # et lecteurs d'écran, sans rien changer à l'affichage.
            kicker_html = f'<span class="hero-kicker">{esc(kicker)}<span class="sr-only">{' :' if site.get('ui', {}).get('language', 'fr') == 'fr' else ':'}</span></span> ' if kicker else ''
            full_lines = ' '.join(f'<span class="line{" line-alt" if i else ""}">{esc(line)}</span>' for i, line in enumerate(lines))
            return f"""
      <section class="cine-hero cine-hero-niche mt-hero home-hero" aria-labelledby="home-title">
        {media}
        <div class="cine-shade" aria-hidden="true"></div>
        <div class="section-shell cine-hero-inner">
          <h1 id="home-title" class="display niche-title">{kicker_html}{full_lines}</h1>
          <div class="cine-hero-row">
            <p class="cine-lead">{esc(hero.get('shortText') or hero.get('text', ''))}</p>
            <div class="cine-actions">{link_button(hero.get('primaryCta', ''), hero.get('primaryHref', 'contact.html'))}{showreel}</div>
          </div>
        </div>
      </section>"""
        # Grand titre centré sur fond noir ; au premier défilement, la ligne du
        # haut part à gauche, celle du bas à droite, et la photo s'ouvre.
        split_lines = ' '.join(f'<span class="line split-{"r" if i else "l"}{" line-alt" if i else ""}">{esc(line)}</span>' for i, line in enumerate(lines))
        return f"""
      <section class="cine-hero cine-split" data-pin aria-label="{esc(hero.get('ariaLabel', 'Présentation'))}">
        <div class="split-stage">
          {media}
          <div class="cine-shade" aria-hidden="true"></div>
          <h1 class="display split-title">{f'<span class="sr-only">{esc(hero["seoH1Prefix"])} </span>' if hero.get('seoH1Prefix') else ''}{split_lines}</h1>
          <p class="split-hint" aria-hidden="true"><span></span>{esc(hero.get('scrollHint', 'Défiler'))}</p>
          <div class="section-shell split-after">
            <p class="eyebrow">{esc(hero.get('eyebrowShort') or hero.get('eyebrow', ''))}</p>
            <p class="cine-lead">{esc(hero.get('shortText') or hero.get('text', ''))}</p>
            <div class="cine-actions">{link_button(hero.get('primaryCta', ''), hero.get('primaryHref', 'contact.html'))}{showreel}</div>
          </div>
        </div>
      </section>"""

    def render_universes(_: dict[str, Any]) -> str:
        cfg = site.get('universesSection', {})
        cards = []
        for i, item in enumerate(ordered(cfg.get('items') or site.get('services', []))):
            src = item.get('image', '')
            w, hh, default_alt = image_dimensions.get(src, (1600, 2000, item.get('title', '')))
            img = image_tag(src, item.get('imageAlt') or default_alt, width=w, height=hh, sizes='(max-width: 760px) 92vw, 31vw') if src else ''
            cards.append(f"""<a class="uni-card" href="{esc(item.get('link', '#'))}">
          {img}
          <span class="uni-shade" aria-hidden="true"></span>
          <span class="uni-copy"><span class="uni-index">{i + 1:02d}</span><span class="uni-title">{esc(item.get('title', ''))}</span><span class="uni-text">{esc(item.get('shortText') or item.get('text', ''))}</span><span class="uni-more">{esc(cfg.get('cardLinkLabel', 'Découvrir'))} <span aria-hidden="true">→</span></span></span>
        </a>""")
        lines = cfg.get('titleLines') or [cfg.get('title', '')]
        h2 = ' '.join(f'<span class="line{" line-muted" if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))
        return f"""
      <section class="cine-section tex" id="univers" aria-labelledby="univers-title">
        <div class="section-shell">
          <div class="cine-heading"><h2 id="univers-title" class="sub-title">{h2}</h2><p>{esc(cfg.get('text', ''))}</p></div>
          <div class="uni-grid">{''.join(cards)}</div>
        </div>
      </section>"""

    def render_selection(_: dict[str, Any]) -> str:
        cfg = site.get('selectionSection', {})
        items = ordered(cfg.get('items', []))
        layout = ['sel-big', 'sel-tall', 'sel-third', 'sel-third', 'sel-third']
        figs = []
        for i, item in enumerate(items[:5]):
            src = item.get('src', '')
            w, hh, default_alt = image_dimensions.get(src, (1600, 1200, ''))
            alt = item.get('alt') or default_alt
            sizes = '(max-width: 760px) 92vw, 62vw' if i == 0 else '(max-width: 760px) 92vw, 31vw'
            figs.append(f"""<figure class="sel-item {layout[i]}">
            <button type="button" class="image-button" data-lightbox-src="{esc(src)}" data-lightbox-alt="{esc(alt)}" aria-label="Agrandir : {esc(alt)}">{image_tag(src, alt, width=w, height=hh, sizes=sizes)}</button>
            <figcaption><span>{esc(item.get('category', ''))}</span><span>{esc(item.get('place', ''))}</span></figcaption>
          </figure>""")
        link = link_button((cfg.get('linkLabel', '') + ' →') if cfg.get('linkLabel') else '', cfg.get('linkHref', ''), 'text-link')
        return f"""
      <section class="cine-section tex" id="projets" aria-labelledby="projets-title">
        <div class="section-shell">
          <div class="cine-heading"><h2 id="projets-title" class="sub-title">{esc(cfg.get('title', 'Projets récents'))}</h2>{link}</div>
          <div class="sel-grid">{''.join(figs)}</div>
        </div>
      </section>"""

    def render_contact_cta(_: dict[str, Any]) -> str:
        cfg = site.get('contactCta', {})
        lines = cfg.get('titleLines') or ['Parlons de', 'votre projet.']
        title = ' '.join(f'<span class="line{" line-alt" if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))
        wa = re.sub(r"\D", "", site.get('quickContact', {}).get('whatsappNumber') or site['phoneHref'])
        wa_msg = site.get('quickContact', {}).get('whatsappMessage', 'Bonjour, je vous contacte depuis le site MR Prod au sujet d’un projet.')
        return f"""
      <section class="cine-section tex-warm cine-contact" aria-labelledby="contact-cta-title">
        <div class="section-shell">
          <p class="eyebrow">{esc(cfg.get('eyebrow', 'Contact'))}</p>
          <h2 id="contact-cta-title" class="display">{title}</h2>
          <p class="cine-lead">{esc(cfg.get('text', ''))}</p>
          <div class="cine-actions">{link_button(cfg.get('ctaLabel', 'Présenter votre projet'), cfg.get('ctaHref', 'contact.html'))}<a class="button button-ghost" href="https://wa.me/{esc(wa)}?text={esc(url_quote(wa_msg))}" target="_blank" rel="noopener noreferrer">WhatsApp</a></div>
          <p class="cine-direct"><a href="tel:{esc(site['phoneHref'])}">{esc(site['phoneDisplay'])}</a><a href="mailto:{esc(site['email'])}">{esc(site['email'])}</a><a href="{esc(site['instagramUrl'])}" target="_blank" rel="noopener noreferrer">Instagram {esc(site['instagramLabel'])}</a></p>
        </div>
      </section>"""

    # ------------------------------------------------------------------
    # Effets « éditoriaux » (2026-12) : bandes de texte qui glissent au
    # défilement + signature dorée, phrase qui s'allume mot à mot, et
    # photos flottantes à vitesses différentes.
    # ------------------------------------------------------------------
    def render_marquee(_: dict[str, Any]) -> str:
        cfg = site.get('marquee', {})
        rows = cfg.get('rows') or ['Sport automobile', 'Immobilier de prestige', 'Événementiel']
        out = []
        for i, row in enumerate(rows[:2]):
            words = row if isinstance(row, list) else [row]
            chunk = ''.join(f'<span>{esc(w)}</span><span class="mq-dot">✦</span>' for w in words)
            direction = '-1' if i % 2 == 0 else '1'
            out.append(f'<div class="mq-row{" mq-outline" if i % 2 else ""}" data-mq="{direction}"><div class="mq-track">{chunk * 4}</div></div>')
        sign = signature_svg('mq-sign')
        return f"""
      <section class="mq" aria-label="{esc(cfg.get('ariaLabel', 'Domaines : sport automobile, immobilier de prestige, événementiel'))}">
        <div aria-hidden="true">{''.join(out)}</div>
        {sign}
      </section>"""

    def render_manifesto(_: dict[str, Any]) -> str:
        cfg = site.get('manifesto', {})
        text = cfg.get('text', '')
        words = []
        for token in text.split():  # un mot entre *étoiles* ressort en doré
            clean = token.replace('*', '')
            words.append(f'<span class="mf-w{" mf-accent" if "*" in token else ""}">{esc(clean)}</span>')
        return f"""
      <section class="mf" aria-label="{esc(cfg.get('eyebrow', 'Manifeste'))}">
        <div class="section-shell">
          <p class="eyebrow">{esc(cfg.get('eyebrow', ''))}</p>
          <p class="mf-text">{' '.join(words)}</p>
          <p class="mf-by">{esc(cfg.get('signature', ''))}</p>
        </div>
      </section>"""

    def render_collage(_: dict[str, Any]) -> str:
        # Grille éditoriale en 3 colonnes décalées : les photos sont toujours là
        # et grossissent en approchant du centre de l'écran, puis rapetissent.
        cfg = site.get('collageSection') or site.get('selectionSection', {})
        items = ordered(cfg.get('items', []))[:21]
        cols = [[], [], []]
        # Remplissage « maçonnerie » : chaque photo va dans la colonne la plus
        # courte (hauteurs relatives + décalages de départ), pour finir à plat.
        heights = [0.0, 0.29, 0.10]
        for i, item in enumerate(items):
            src = item.get('src', '')
            w, hh, default_alt = image_dimensions.get(src, (1600, 1200, ''))
            alt = item.get('alt') or default_alt
            target = heights.index(min(heights))
            heights[target] += (hh or 1) / (w or 1) + 0.2
            cols[target].append(f"""<figure class="col-item">
            <button type="button" class="image-button" data-lightbox-src="{esc(src)}" data-lightbox-alt="{esc(alt)}" aria-label="Agrandir : {esc(alt)}">{image_tag(src, alt, width=w, height=hh, sizes='(max-width: 760px) 46vw, 31vw')}</button>
            <figcaption><span>{esc(item.get('category', ''))}</span><span>{esc(item.get('place', ''))}</span></figcaption>
          </figure>""")
        lines = cfg.get('titleLines') or [cfg.get('title', 'Projets récents')]
        title = ' '.join(f'<span class="line{" line-alt" if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))
        columns = ''.join(f'<div class="col-column">{"".join(c)}</div>' for c in cols)
        return f"""
      <section class="col" id="projets" aria-labelledby="projets-title">
        <div class="section-shell">
          <h2 id="projets-title" class="col-title">{title}</h2>
          <div class="col-grid">{columns}</div>
        </div>
      </section>"""

    def render_niches(_: dict[str, Any]) -> str:
        """Les 3 univers expliqués directement sur l'accueil (remplace les pages dédiées)."""
        cfg = site.get('nichesSection', {})
        blocks = []
        for i, item in enumerate(ordered(cfg.get('items', []))):
            figs = []
            for k, src in enumerate(item.get('images', [])[:3]):
                w, hh, alt = image_dimensions.get(src, (1600, 1200, item.get('label', '')))
                sizes = '(max-width: 760px) 92vw, 34vw' if k == 0 else '(max-width: 760px) 45vw, 17vw'
                figs.append(f'<figure class="nb-fig nb-fig-{k + 1}"><button type="button" class="image-button" data-lightbox-src="{esc(src)}" data-lightbox-alt="{esc(alt)}" aria-label="Agrandir : {esc(alt)}">{image_tag(src, alt, width=w, height=hh, sizes=sizes)}</button></figure>')
            deliverables = ''.join(f'<li>{esc(d)}</li>' for d in item.get('deliverables', []))
            film = ''
            if item.get('film'):
                film = (f'<button type="button" class="button button-ghost" data-showreel="{esc(item["film"])}" data-title="{esc(item.get("filmTitle", item.get("label", "")))}">'
                        f'<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z"/></svg>{esc(cfg.get("filmLabel", "Voir un film"))}</button>')
            blocks.append(f"""
          <article class="nb{' nb-flip' if i % 2 else ''}" id="{esc(item.get('anchor', ''))}" data-step aria-labelledby="nb-title-{i}">
            <div class="nb-media">{''.join(figs)}</div>
            <div class="nb-copy">
              <h3 id="nb-title-{i}" class="nb-label"><span class="nb-num">{i + 1:02d}</span><span class="sr-only">Vidéaste et photographe – </span>{esc(item.get('label', ''))}</h3>
              <p class="nb-title">{esc(item.get('title', ''))}</p>
              <p class="nb-text">{esc(item.get('text', ''))}</p>
              <p class="nb-audience"><strong>Pour</strong> {esc(item.get('audience', ''))}</p>
              <p class="nb-sub">{esc(cfg.get('deliverablesLabel', 'Ce que je livre'))}</p>
              <ul class="nb-list">{deliverables}</ul>
              <div class="cine-actions">{link_button(cfg.get('quoteLabel', 'Demander un devis'), 'contact.html')}{film}</div>
              <p class="nb-links">{f'<a class="text-link nb-page" href="{esc(item["slug"])}.html">{esc(item["pageLinkLabel"])} <span aria-hidden="true">→</span></a>' if item.get('pageLinkLabel') and item.get('slug') else ''}<a class="text-link nb-pricing" href="tarifs.html#{esc(item.get('slug', ''))}">{esc(cfg.get('pricingLabel', 'Voir les tarifs'))} <span aria-hidden="true">→</span></a></p>
            </div>
          </article>""")
        lines = cfg.get('titleLines') or [cfg.get('title', '')]
        h2 = ' '.join(f'<span class="line{" line-muted" if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))
        return f"""
      <section class="cine-section niches" id="univers" aria-labelledby="univers-title">
        <div class="section-shell">
          <div class="cine-heading"><div><p class="eyebrow">{esc(cfg.get('eyebrow', ''))}</p><h2 id="univers-title" class="sub-title">{h2}</h2></div><p>{esc(cfg.get('text', ''))}</p></div>
          {''.join(blocks)}
        </div>
      </section>"""

    def render_faq(_: dict[str, Any]) -> str:
        cfg = site.get('faqSection', {})
        qa = faq_items(site, pricing)
        if not qa:
            return ''
        lines = cfg.get('titleLines') or [cfg.get('title', 'Questions fréquentes')]
        h2 = ' '.join(f'<span class="line{" line-muted" if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))
        items = ''.join(f'<details class="fq-item"><summary><h3>{esc(q)}</h3><span class="fq-icon" aria-hidden="true"></span></summary><p>{esc(a)}</p></details>' for q, a in qa)
        return f"""
      <section class="cine-section fq" id="faq" aria-labelledby="faq-title">
        <div class="section-shell fq-grid">
          <div class="fq-head"><p class="eyebrow">{esc(cfg.get('eyebrow', ''))}</p><h2 id="faq-title" class="sub-title">{h2}</h2><p>{esc(cfg.get('text', ''))}</p>{link_button(site.get('contactCta', {}).get('primaryLabel') or 'Demander un devis', 'contact.html', 'button button-ghost')}</div>
          <div class="fq-list">{items}</div>
        </div>
      </section>"""

    renderers = {
        'faq': render_faq,
        'niches': render_niches,
        'marquee': render_marquee,
        'manifesto': render_manifesto,
        'collage': render_collage,
        'cinemaHero': render_cinema_hero,
        'universes': render_universes,
        'selection': render_selection,
        'contactCta': render_contact_cta,
        'hero': render_hero,
        'showreel': render_showreel,
        'services': render_services,
        'about': render_about,
        'aboutHome': render_about_home,
        'subscription': lambda _: subscription_teaser(site),
        'projects': render_projects,
        'process': render_process,
        'testimonials': lambda _: testimonials_section(site),
        'finalCta': render_final_cta,
        'custom': render_custom,
    }
    body = []
    for section in ordered(sections):
        renderer = renderers.get(section.get('type'))
        if renderer:
            body.append(renderer(section))

    extra = json_ld(home_graph(site, pricing))
    return head(site, title=site["seo"]["homeTitle"], description=site["seo"]["homeDescription"], path="", current="home", extra=extra) + "\n<main id=\"contenu\">\n" + "\n".join(body) + "\n</main>\n" + page_end(site)

def gallery_page(site: dict[str, Any], gallery: list[dict[str, Any]]) -> str:
    page = site.get("pages", {}).get("gallery", {})
    media_ui = site.get("ui", {}).get("media", {})
    published = sorted((x for x in gallery if x.get("published", True)), key=lambda x: x.get("position", 0))
    cats: list[tuple[str, str]] = []
    for item in published:
        pair = (item["category"], item.get("categoryLabel", item["category"]))
        if pair not in cats:
            cats.append(pair)
    filters = [f'<button class="filter active" type="button" data-filter="all" aria-pressed="true">{esc(media_ui.get("allFilter","Tout"))}</button>']
    filters += [f'<button class="filter" type="button" data-filter="{esc(cid)}" aria-pressed="false">{esc(label)}</button>' for cid, label in cats]
    cards = []
    for i, item in enumerate(published):
        cards.append(f"""<figure class="gallery-card" data-category="{esc(item['category'])}">
          <button type="button" class="image-button" data-lightbox-src="{esc((image_variants(item['src'])[-1][0] if image_variants(item['src']) else item['src']))}" data-lightbox-alt="{esc(item['alt'])}" aria-label="{esc(media_ui.get('enlargePrefix','Agrandir'))} : {esc(item['alt'])}">
            {image_tag(item['src'], item['alt'], width=item.get('width'), height=item.get('height'), loading='eager' if i < 4 else 'lazy', sizes='(max-width: 640px) 94vw, (max-width: 1000px) 48vw, 32vw')}
          </button>
          <figcaption><span>{esc(item.get('categoryLabel', item['category']))}</span><span class="sr-only"> : {esc(item['alt'])}</span></figcaption>
        </figure>""")
    schema = {"@context": "https://schema.org", "@type": "CollectionPage", "name": site["seo"]["galleryTitle"], "url": canonical(site, "galerie.html"), "description": site["seo"]["galleryDescription"]}
    return head(site, title=site["seo"]["galleryTitle"], description=site["seo"]["galleryDescription"], path="galerie.html", current="gallery", extra=json_ld(schema)) + f"""
<main id="contenu" class="page-main">
  <header class="page-hero section-shell"><p class="eyebrow">{esc(page.get('eyebrow','Photographie'))}</p><h1>{esc(page.get('title','Galerie photo'))}</h1><p>{esc(page.get('text',''))}</p></header>
  <section class="section-shell gallery-section" aria-label="{esc(page.get('sectionAriaLabel','Réalisations photographiques'))}">
    <div class="filters" data-filters>{''.join(filters)}</div>
    <p class="result-count" aria-live="polite"><span data-result-count>{len(cards)}</span> {esc(page.get('resultLabel','photographies affichées'))}</p>
    <div class="masonry" data-gallery>{''.join(cards)}</div>
    <p class="empty-message" data-empty hidden>{esc(page.get('emptyMessage','Aucune photographie dans cette catégorie.'))}</p>
  </section>
  <section class="final-cta section-shell"><p class="eyebrow">{esc(page.get('ctaEyebrow','Shooting'))}</p><h2>{esc(page.get('ctaTitle',''))}</h2><p>{esc(page.get('ctaText',''))}</p><a class="button button-primary" href="{esc(page.get('ctaHref','contact.html'))}">{esc(page.get('ctaLabel',''))}</a></section>
</main>
""" + page_end(site)


def video_thumb(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def videos_page(site: dict[str, Any], videos: list[dict[str, Any]]) -> str:
    page = site.get("pages", {}).get("videos", {})
    media_ui = site.get("ui", {}).get("media", {})
    labels = site.get("mediaCategoryLabels", {"event": "Événementiel haut de gamme", "sportmecanique": "Sports mécaniques", "immobilier": "Immobilier de prestige", "interview": "Interview", "drone": "Drone", "publicite": "Publicité", "social": "Réseaux sociaux"})
    published = sorted((v for v in videos if v.get("published", True)), key=lambda x: x.get("position", 0))
    cats=[]
    for v in published:
        pair=(v['category'],labels.get(v['category'],v['category'].replace('-',' ').title()))
        if pair not in cats: cats.append(pair)
    filters=[f'<button class="filter active" type="button" data-filter="all" aria-pressed="true">{esc(media_ui.get("allFilter","Tout"))}</button>']+[f'<button class="filter" type="button" data-filter="{esc(c)}" aria-pressed="false">{esc(l)}</button>' for c,l in cats]
    cards=[]
    for v in published:
        layout = v.get('layout','standard')
        cls = ' video-card-vertical' if 'vertical' in layout else ''
        cards.append(f"""<article class="video-card{cls}" data-category="{esc(v['category'])}">
          <div class="video-poster" data-youtube="{esc(v['id'])}" data-title="{esc(v['title'])}">
            <img src="{esc(video_thumb(v['id']))}" alt="{esc(media_ui.get('videoPreviewPrefix','Aperçu vidéo'))} : {esc(v['title'])}" loading="lazy" width="480" height="360">
            <button type="button" data-video-play aria-label="{esc(media_ui.get('playPrefix','Lire'))} : {esc(v['title'])}"><span aria-hidden="true">▶</span></button>
          </div>
          <div class="video-card-copy"><p>{esc(labels.get(v['category'], v['category']))}</p><h2>{esc(v['title'])}</h2></div>
        </article>""")
    graph=[{"@type":"CollectionPage","name":site['seo']['videoTitle'],"url":canonical(site,'galerie-video.html'),"description":site['seo']['videoDescription']}]
    for video in published:
        graph.append({"@type":"VideoObject","name":video.get('title',''),"description":video.get('description', video.get('title','')),"thumbnailUrl":video_thumb(video.get('id','')),"embedUrl":f"https://www.youtube-nocookie.com/embed/{video.get('id','')}","contentUrl":f"https://www.youtube.com/watch?v={video.get('id','')}"})
    schema={"@context":"https://schema.org","@graph":graph}
    return head(site,title=site['seo']['videoTitle'],description=site['seo']['videoDescription'],path='galerie-video.html',current='videos',extra=json_ld(schema))+f"""
<main id="contenu" class="page-main">
  <header class="page-hero section-shell"><p class="eyebrow">{esc(page.get('eyebrow','Vidéo'))}</p><h1>{esc(page.get('title','Films & aftermovies'))}</h1><p>{esc(page.get('text',''))}</p></header>
  <section class="section-shell video-section"><div class="filters" data-filters>{''.join(filters)}</div><p class="result-count" aria-live="polite"><span data-result-count>{len(cards)}</span> {esc(page.get('resultLabel','films affichés'))}</p><div class="video-grid" data-gallery>{''.join(cards)}</div><p class="empty-message" data-empty hidden>{esc(page.get('emptyMessage','Aucune vidéo dans cette catégorie.'))}</p></section>
  <section class="final-cta section-shell"><p class="eyebrow">{esc(page.get('ctaEyebrow','Production'))}</p><h2>{esc(page.get('ctaTitle',''))}</h2><p>{esc(page.get('ctaText',''))}</p><a class="button button-primary" href="{esc(page.get('ctaHref','contact.html'))}">{esc(page.get('ctaLabel',''))}</a></section>
</main>
"""+page_end(site)


def niche_page(site: dict[str, Any], niche: dict[str, Any], gallery: list[dict[str, Any]], videos: list[dict[str, Any]], pricing: dict[str, Any]) -> str:
    slug = niche["slug"]
    category = niche["category"]
    theme = niche.get("theme", "atelier")
    current = {"real-estate": "immobilier", "motorsport": "sport", "event": "evenementiel"}.get(theme, "")
    media_ui = site.get("ui", {}).get("media", {})
    niche_ui = site.get("ui", {}).get("niche", {})
    photos = [x for x in sorted(gallery, key=lambda x: x.get("position", 0)) if x.get("published", True) and x.get("category") == category]
    vids = [x for x in sorted(videos, key=lambda x: x.get("position", 0)) if x.get("published", True) and x.get("category") == category]

    configured_stars = niche.get("starImages", [])[:3]
    fallback_stars = [{"src": x.get("src", ""), "alt": x.get("alt", ""), "label": x.get("categoryLabel", "Signature")} for x in photos[:3]]
    niche_og_image = (configured_stars[0].get("src") if configured_stars and configured_stars[0].get("src") else (fallback_stars[0].get("src") if fallback_stars and fallback_stars[0].get("src") else None))
    stars: list[str] = []
    for index in range(3):
        item = configured_stars[index] if index < len(configured_stars) else (fallback_stars[index] if index < len(fallback_stars) else {})
        src = item.get("src", "")
        alt = item.get("alt", "Image signature MR Prod")
        label = item.get("label", f"Signature {index + 1:02d}")
        image_html = image_tag(src, alt, width=item.get("width"), height=item.get("height"), loading="eager", sizes="(max-width: 760px) 82vw, 34vw", fetchpriority="high" if index == 0 else None) if src else ""
        missing = " is-missing" if not src else ""
        if src:
            image_html = f'<button type="button" class="image-button" data-lightbox-src="{esc(src)}" data-lightbox-alt="{esc(alt)}" aria-label="{esc(media_ui.get("enlargePrefix","Agrandir"))} : {esc(alt)}">{image_html}</button>'
        stars.append(f'<figure class="niche-star niche-star-{index + 1}{missing}">{image_html}<figcaption>{esc(label)}</figcaption></figure>')

    media: list[tuple[str, dict[str, Any]]] = []
    pi = vi = 0
    pattern = ("photo", "video", "photo", "photo", "video")
    while pi < len(photos) or vi < len(vids):
        progressed = False
        for kind in pattern:
            if kind == "photo" and pi < len(photos):
                media.append(("photo", photos[pi])); pi += 1; progressed = True
            elif kind == "video" and vi < len(vids):
                media.append(("video", vids[vi])); vi += 1; progressed = True
        if not progressed:
            break

    cards: list[str] = []
    for index, (kind, item) in enumerate(media):
        size = " media-card-wide" if index % 7 in (1, 5) else ""
        if kind == "photo":
            cards.append(f'''<figure class="media-card media-card-photo{size}">
              <button type="button" class="image-button" data-lightbox-src="{esc(item['src'])}" data-lightbox-alt="{esc(item['alt'])}" aria-label="{esc(media_ui.get('enlargePrefix','Agrandir'))} : {esc(item['alt'])}">
                {image_tag(item['src'], item['alt'], width=item.get('width'), height=item.get('height'), loading='eager' if index < 3 else 'lazy', sizes='(max-width: 720px) 94vw, 42vw')}
              </button>
              <figcaption><span>{esc(media_ui.get('photoLabel','Photographie'))}</span><small>{esc(item.get('alt',''))}</small></figcaption>
            </figure>''')
        else:
            vertical = " media-card-vertical" if "vertical" in item.get("layout", "") else ""
            cards.append(f'''<article class="media-card media-card-video{size}{vertical}">
              <div class="video-poster" data-youtube="{esc(item['id'])}" data-title="{esc(item['title'])}">
                <img src="{esc(video_thumb(item['id']))}" alt="{esc(media_ui.get('videoPreviewPrefix','Aperçu vidéo'))} : {esc(item['title'])}" loading="lazy" width="480" height="360">
                <button type="button" data-video-play aria-label="{esc(media_ui.get('playPrefix','Lire'))} : {esc(item['title'])}"><span aria-hidden="true">▶</span><strong>{esc(niche.get('videoButtonLabel', media_ui.get('videoButtonLabel','Voir le film')))}</strong></button>
              </div>
              <div class="media-video-copy"><span>{esc(media_ui.get('videoLabel','Film'))}</span><h3>{esc(item['title'])}</h3></div>
            </article>''')

    values = ''.join(f'<li>{esc(value)}</li>' for value in niche.get('values', []))
    # En-tête plein écran (refonte) : la première image signature en fond.
    first_star = (configured_stars or fallback_stars or [{}])[0]
    hero_src = niche.get('heroImage') or first_star.get('src', '')
    if hero_src and not Path(hero_src).suffix:
        hero_src += '.jpg'
    dims = {x['src']: x for x in gallery}.get(hero_src, {})
    hero_alt = niche.get('heroImageAlt') or dims.get('alt') or first_star.get('alt', '')
    hero_bg = image_tag(hero_src, hero_alt, width=dims.get('width'), height=dims.get('height'), loading='eager', sizes='100vw', class_name='cine-bg', fetchpriority='high') if hero_src else ''
    other_cards: list[str] = []
    for other in site.get('nichePages', []):
        if other.get('slug') == slug:
            continue
        other_cards.append(f'''<a class="other-universe theme-{esc(other.get('theme','atelier'))}" href="{esc(other['slug'])}.html"><strong>{esc(other.get('navLabel', other.get('eyebrow','')))}</strong><em>{esc(niche_ui.get('otherCardLabel','Explorer →'))}</em></a>''')

    price_section = next((section for section in pricing.get('sections', []) if section.get('id') == slug), None)
    price_cards: list[str] = []
    if price_section:
        for item in price_section.get('items', []):
            preview = ''.join(f'<li>{esc(detail)}</li>' for detail in item.get('details', [])[:3])
            price_cards.append(f'<article class="price-card compact-price-card"><div><p class="price-name">{esc(item.get("name",""))}</p><p class="price-value">{esc(item.get("price",""))}</p></div><ul>{preview}</ul><a class="button button-ghost" href="contact.html?service={url_quote(niche.get("navLabel",niche["eyebrow"]))}&amp;pack={url_quote(item.get("name",""))}">{esc(site.get("ui",{}).get("pricing",{}).get("packButtonLabel","Demander ce pack"))}</a></article>')
    pricing_block = f'<section class="pricing-section niche-pricing section-shell"><div class="section-heading"><div><p class="eyebrow">{esc(niche.get("pricingEyebrow","Tarifs dédiés"))}</p><h2>{esc(niche.get("pricingTitle",""))}</h2></div><p>{esc(niche.get("pricingText",""))}</p></div><div class="pricing-grid">{"".join(price_cards)}</div><p class="pricing-more"><a class="text-link" href="tarifs.html">{esc(niche.get("pricingButtonLabel","Voir le détail des tarifs"))} →</a></p></section>' if price_cards else ''

    graph = [{"@type":"Service","name":niche['eyebrow'],"provider":{"@type":"ProfessionalService","name":site['brand'],"url":canonical(site,'')},"areaServed":site['areaServed'],"description":niche['description'],"url":canonical(site,slug+'.html')}]
    graph.append(breadcrumb_schema(site, [("Accueil", ""), (niche.get('navLabel', niche['eyebrow']), slug + ".html")]))
    faq_items = niche.get('faqItems', [])
    if faq_items:
        graph.append({"@type":"FAQPage","mainEntity":[{"@type":"Question","name":item.get('question',''),"acceptedAnswer":{"@type":"Answer","text":item.get('answer','')}} for item in faq_items]})
    for video in vids:
        graph.append({"@type":"VideoObject","name":video.get('title',''),"description":video.get('description', video.get('title','')),"thumbnailUrl":video_thumb(video.get('id','')),"embedUrl":f"https://www.youtube-nocookie.com/embed/{video.get('id','')}","contentUrl":f"https://www.youtube.com/watch?v={video.get('id','')}"})
    schema = {"@context":"https://schema.org","@graph":graph}
    faq_rows = ''.join(f'<details><summary>{esc(item.get("question",""))}</summary><p>{esc(item.get("answer",""))}</p></details>' for item in faq_items)
    faq_block = f'<section class="faq niche-faq section-shell"><div class="section-heading"><div><p class="eyebrow">{esc(niche.get("faqEyebrow","Questions fréquentes"))}</p><h2>{esc(niche.get("faqTitle","Préparer votre projet."))}</h2></div></div><div class="faq-list">{faq_rows}</div></section>' if faq_rows else ''
    seo_title = niche.get('seoTitle', f"{niche['eyebrow']} | {site['brand']}")
    return head(site,title=seo_title,description=niche['description'],path=slug+'.html',current=current,og_image=niche_og_image,extra=json_ld(schema),theme=theme)+f'''
<main id="contenu" class="page-main universe-page niche-page">
  <section class="cine-hero cine-hero-niche" aria-label="{esc(niche['eyebrow'])}">
    {hero_bg}
    <div class="cine-shade" aria-hidden="true"></div>
    <div class="cine-grain" aria-hidden="true"></div>
    <div class="section-shell cine-hero-inner">
      <p class="eyebrow">{esc(niche['eyebrow'])}</p>
      <h1 class="display niche-title">{esc(niche['title'])}</h1>
      <div class="cine-hero-row">
        <p class="cine-lead">{esc(niche.get('heroText', niche.get('description','')))}</p>
        <div class="cine-actions"><a class="button button-primary" href="contact.html?service={esc(niche.get('navLabel',niche['eyebrow']))}">{esc(niche.get('heroCtaLabel', niche.get('ctaLabel', niche_ui.get('ctaLabel','Demander une proposition'))))}</a></div>
      </div>
      <ul class="niche-values">{values}</ul>
    </div>
  </section>
  <section class="niche-editorial section-shell">
    <div><p class="eyebrow">{esc(niche.get('introEyebrow','Approche'))}</p><h2>{esc(niche.get('introTitle','Une direction artistique pensée pour vos objectifs.'))}</h2></div>
    <p>{esc(niche['intro'])}</p>
  </section>
  <section class="portfolio-mixed mixed-portfolio section-shell">
    <div class="section-heading"><div><p class="eyebrow">{esc(niche.get('portfolioEyebrow','Portfolio'))}</p><h2>{esc(niche.get('portfolioTitle','Photographies et films réunis.'))}</h2></div><p>{esc(niche.get('portfolioText',''))}</p></div>
    <div class="mixed-media-grid" data-collapse="12" data-more-label="{esc(niche_ui.get('moreLabel','Voir plus de réalisations'))}">{''.join(cards)}</div>
  </section>
  {testimonials_section(site, slug)}
  {pricing_block}
  {faq_block}
  <section class="final-cta section-shell"><p class="eyebrow">{esc(niche.get('ctaEyebrow', niche_ui.get('ctaEyebrow','Projet privé')))}</p><h2>{esc(niche['cta'])}</h2><p>{esc(niche.get('ctaText', niche_ui.get('ctaText','')))}</p><a class="button button-primary" href="contact.html?service={esc(niche.get('navLabel', niche['eyebrow']))}">{esc(niche.get('ctaLabel', niche_ui.get('ctaLabel','Demander une proposition')))}</a></section>
  <section class="other-universes section-shell"><div class="section-heading"><div><p class="eyebrow">{esc(niche.get('otherEyebrow', niche_ui.get('otherEyebrow','Autres univers')))}</p><h2>{esc(niche.get('otherTitle', niche_ui.get('otherTitle','Poursuivre l’exploration.')))}</h2></div></div><div class="other-universe-grid">{''.join(other_cards)}</div></section>
</main>
'''+page_end(site)

TP_CHECK = '<svg class="tp-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12.5l5 5L20 6.5"/></svg>'


def tp_cards(site: dict[str, Any], section: dict[str, Any]) -> list[str]:
    """Cartes de prix d'un domaine (même rendu sur Tarifs et sur la page métier)."""
    pricing_ui = site.get('ui', {}).get('pricing', {})
    items = section['items']
    featured = next((i for i, x in enumerate(items) if x.get('featured')), 1 if len(items) == 3 else -1)
    cards = []
    for i, item in enumerate(items):
        price = item.get('price', '')
        prefix = ''
        for pre in ('À partir de ', 'A partir de '):
            if price.startswith(pre):
                prefix, price = pre.strip(), price[len(pre):]
        details = ''.join(f'<li>{TP_CHECK}<span>{esc(x)}</span></li>' for x in item.get('details', []))
        tags = ' · '.join(esc(x) for x in item.get('tags', []))
        is_feat = i == featured
        badge = f'<p class="tp-badge">{esc(pricing_ui.get("featuredLabel", "Recommandé"))}</p>' if is_feat else ''
        btn = 'button button-primary' if is_feat else 'button button-ghost'
        small = f'<small>{esc(prefix)}</small>' if prefix else ''
        ideal = f'<p class="tp-for">{esc(pricing_ui.get("idealLabel", "Idéal pour"))} : {tags}</p>' if tags else ''
        cards.append(f"""<article class="tp-card{' is-featured' if is_feat else ''}">{badge}
          <p class="tp-name">{esc(item['name'])}</p>
          <p class="tp-price">{small}<strong>{esc(price)}{'<em> TTC</em>' if any(c.isdigit() for c in price) else ''}</strong></p>
          {ideal}
          <ul class="tp-list">{details}</ul>
          <a class="{btn}" href="contact.html?pack={url_quote(section['title'] + ' — ' + item['name'])}">{esc(pricing_ui.get('packButtonLabel', 'Demander ce pack'))}</a>
        </article>""")
    return cards


def min_price(pricing: dict[str, Any], section_id: str) -> int | None:
    section = next((x for x in pricing.get('sections', []) if x.get('id') == section_id), {})
    nums = [int(re.sub(r"\D", "", x.get("price", ""))) for x in section.get("items", []) if re.sub(r"\D", "", x.get("price", ""))]
    return min(nums) if nums else None


def lines_html(lines: list[str], alt: str = 'line-muted') -> str:
    return ' '.join(f'<span class="line{(" " + alt) if i else ""}">{esc(l)}</span>' for i, l in enumerate(lines))


def fq_block(cfg: dict[str, Any], qa: list[tuple[str, str]], anchor: str = 'faq') -> str:
    if not qa:
        return ''
    lines = cfg.get('titleLines') or [cfg.get('title', 'Questions fréquentes')]
    items = ''.join(f'<details class="fq-item"><summary><h3>{esc(q)}</h3><span class="fq-icon" aria-hidden="true"></span></summary><p>{esc(a)}</p></details>' for q, a in qa)
    btn = f'<a class="button button-ghost" href="{esc(cfg.get("ctaHref", "contact.html"))}">{esc(cfg.get("ctaLabel", "Demander un devis"))}</a>'
    return f"""
  <section class="cine-section fq" id="{esc(anchor)}" aria-labelledby="{esc(anchor)}-title">
    <div class="section-shell fq-grid">
      <div class="fq-head"><p class="eyebrow">{esc(cfg.get('eyebrow', 'Questions fréquentes'))}</p><h2 id="{esc(anchor)}-title" class="sub-title">{lines_html(lines)}</h2><p>{esc(cfg.get('text', ''))}</p>{btn}</div>
      <div class="fq-list">{items}</div>
    </div>
  </section>"""


def contact_band(site: dict[str, Any], title_lines: list[str], text: str, label: str, href: str) -> str:
    wa = re.sub(r"\D", "", site.get('quickContact', {}).get('whatsappNumber') or site['phoneHref'])
    wa_msg = site.get('quickContact', {}).get('whatsappMessage', 'Bonjour, je vous contacte depuis le site MR Prod au sujet d’un projet.')
    title = ' '.join(f'<span class="line{" line-alt" if i else ""}">{esc(l)}</span>' for i, l in enumerate(title_lines))
    return f"""
  <section class="cine-section tex-warm cine-contact" aria-labelledby="contact-band-title">
    <div class="section-shell">
      <p class="eyebrow">Contact</p>
      <h2 id="contact-band-title" class="display">{title}</h2>
      <p class="cine-lead">{esc(text)}</p>
      <div class="cine-actions"><a class="button button-primary" href="{esc(href)}">{esc(label)}</a><a class="button button-ghost" href="https://wa.me/{esc(wa)}?text={esc(url_quote(wa_msg))}" target="_blank" rel="noopener noreferrer">WhatsApp</a></div>
      <p class="cine-direct"><a href="tel:{esc(site['phoneHref'])}">{esc(site['phoneDisplay'])}</a><a href="mailto:{esc(site['email'])}">{esc(site['email'])}</a><a href="{esc(site['instagramUrl'])}" target="_blank" rel="noopener noreferrer">Instagram {esc(site['instagramLabel'])}</a></p>
    </div>
  </section>"""


def zones_html(title: str, places: list[str], note: str) -> str:
    chips = ''.join(f'<li>{esc(p)}</li>' for p in places)
    return f'<div class="mt-zones"><p class="eyebrow">{esc(title)}</p><ul>{chips}</ul><p>{esc(note)}</p></div>'


def metier_page(site: dict[str, Any], m: dict[str, Any], gallery: list[dict[str, Any]], videos: list[dict[str, Any]], pricing: dict[str, Any]) -> str:
    """Page métier (sport, immobilier, événementiel) : même direction artistique que l'accueil."""
    slug = m['slug']
    label = m.get('navLabel', '')
    service = m.get('serviceParam', label)
    contact_href = f"contact.html?service={url_quote(service)}"
    niche = next((x for x in site.get('nichesSection', {}).get('items', []) if x.get('slug') == slug), {})
    dims = {x['src']: x for x in gallery}
    photos = [x for x in sorted(gallery, key=lambda x: x.get('position', 0)) if x.get('published', True) and x.get('category') == m['category']]
    vids = [x for x in sorted(videos, key=lambda x: x.get('position', 0)) if x.get('published', True) and x.get('category') == m['category']]
    # Page transversale (ex. drone) : photos et films choisis à la main dans les autres univers.
    if m.get('photoSrcs'):
        by_src = {x['src']: x for x in gallery if x.get('published', True)}
        photos = [by_src[s] for s in m['photoSrcs'] if s in by_src]
    if m.get('videoIds'):
        by_id = {x['id']: x for x in videos if x.get('published', True)}
        vids = [by_id[i] for i in m['videoIds'] if i in by_id]
    main_film = niche.get('film')
    vids.sort(key=lambda v: 0 if v.get('id') == main_film else 1)

    hero_src = m.get('heroImage', '')
    hd = dims.get(hero_src, {})
    hero_alt = m.get('heroImageAlt') or hd.get('alt', '')
    hero_bg = image_tag(hero_src, hero_alt, width=hd.get('width'), height=hd.get('height'), loading='eager', sizes='100vw', class_name='cine-bg', fetchpriority='high') if hero_src else ''
    film_btn = ''
    if main_film:
        film_btn = (f'<button type="button" class="button button-ghost" data-showreel="{esc(main_film)}" data-title="{esc(niche.get("filmTitle", label))}">'
                    f'<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z"/></svg>{esc(m.get("filmButtonLabel", "Voir le film"))}</button>')

    paragraphs = ''.join(f'<p>{esc(p)}</p>' for p in m.get('intro', []))
    deliverables = ''.join(f'<li>{TP_CHECK}<span>{esc(d)}</span></li>' for d in (m.get('deliverables') or niche.get('deliverables', [])))
    see_also = ''.join(f'<p class="mt-see"><a class="text-link" href="{esc(x["href"])}">{esc(x["label"])} <span aria-hidden="true">→</span></a></p>' for x in m.get('seeAlso', []))
    zones = zones_html(m.get('zonesTitle', 'Où je travaille'), m.get('zones', []), m.get('zonesNote', ''))

    cols: list[list[str]] = [[], [], []]
    heights = [0.0, 0.18, 0.08]
    for i, p in enumerate(photos):
        t = heights.index(min(heights))
        heights[t] += (p.get('height') or 1) / (p.get('width') or 1) + 0.05
        cols[t].append(f'<figure class="mt-photo"><button type="button" class="image-button" data-lightbox-src="{esc(p["src"])}" data-lightbox-alt="{esc(p.get("alt", ""))}" aria-label="Agrandir : {esc(p.get("alt", ""))}">{image_tag(p["src"], p.get("alt", ""), width=p.get("width"), height=p.get("height"), loading="lazy", sizes="(max-width: 760px) 46vw, 31vw")}</button></figure>')
    photo_cols = ''.join(f'<div class="mt-col">{"".join(c)}</div>' for c in cols)

    film_cards = []
    for v in vids:
        vertical = 'vertical' in v.get('layout', '') or 'vertical' in v.get('title', '').lower()
        film_cards.append(f"""<article class="mt-film{' mt-film-v' if vertical else ''}">
        <div class="video-poster" data-youtube="{esc(v['id'])}" data-title="{esc(v['title'])}">
          <img src="{esc(video_thumb(v['id']))}" alt="Aperçu vidéo : {esc(v['title'])}" loading="lazy" width="480" height="360">
          <button type="button" data-video-play aria-label="Lire : {esc(v['title'])}"><span aria-hidden="true">▶</span></button>
        </div>
        <h3>{esc(v['title'])}</h3>
      </article>""")
    films_block = f"""
  <section class="cine-section" id="films" aria-labelledby="films-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(m.get('filmsEyebrow', 'Vidéo'))}</p><h2 id="films-title" class="sub-title">{lines_html(m.get('filmsTitleLines', ['Les films.']))}</h2></div><p>{esc(m.get('filmsText', ''))}</p></div>
      <div class="mt-films">{''.join(film_cards)}</div>
    </div>
  </section>""" if film_cards else ''

    section = next((x for x in pricing.get('sections', []) if x.get('id') == slug), None)
    pricing_block = ''
    if section:
        pricing_block = f"""
  <section class="cine-section tex mt-pricing" id="tarifs" aria-labelledby="mt-tarifs-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(m.get('pricingEyebrow', 'Tarifs'))}</p><h2 id="mt-tarifs-title" class="sub-title">{lines_html(m.get('pricingTitleLines', ['Les tarifs.']))}</h2></div><p>{esc(section.get('subtitle', ''))} {esc(pricing.get('meta', {}).get('vatNote', ''))}</p></div>
      <div class="tp-grid">{''.join(tp_cards(site, section))}</div>
      <p class="mt-note">{esc(pricing.get('travel', {}).get('included', ''))} {esc(pricing.get('travel', {}).get('extra', ''))} <a class="text-link" href="tarifs.html#{esc(slug)}">Voir tous les tarifs <span aria-hidden="true">→</span></a></p>
    </div>
  </section>"""

    low = min_price(pricing, slug)
    # Seul le séparateur de milliers devient une espace (les virgules de la phrase restent).
    price_answer = (f"Les formules commencent à {f'{low:,}'.replace(',', ' ')} € TTC (TVA non applicable, article 293 B du CGI). Le détail de chaque formule est plus haut sur cette page, et chaque projet a son devis.") if low else ''
    qa = [(x['q'], x['a'].replace('{pricing}', price_answer)) for x in m.get('faq', []) if x.get('q') and x.get('a')]
    faq_cfg = {'eyebrow': 'Questions fréquentes', 'titleLines': m.get('faqTitleLines', ['Vos questions.']), 'text': m.get('faqText', ''), 'ctaLabel': 'Demander un devis', 'ctaHref': contact_href}

    # « Voir aussi » : toujours 3 cartes. Les pages secondaires (drone) n'y figurent pas ;
    # elles sont reliées par les liens « seeAlso » et le pied de page.
    others = []
    for o in site.get('metierPages', []):
        if o['slug'] == slug or o.get('secondary'):
            continue
        od = dims.get(o.get('heroImage', ''), {})
        others.append((o['slug'] + '.html', o.get('navLabel', ''), o.get('cardText', ''), o.get('heroImage', ''), od))
    if len(others) < 3:
        about = site.get('aboutPage', {})
        others.append(('a-propos.html', 'À propos', about.get('cardText', 'Qui je suis et comment je travaille.'), about.get('cardImage', ''), dims.get(about.get('cardImage', ''), {})))
    others = others[:3]
    other_cards = ''.join(f"""<a class="uni-card" href="{esc(href)}">
          {image_tag(img, '', width=d.get('width'), height=d.get('height'), sizes='(max-width: 760px) 92vw, 31vw') if img else ''}
          <span class="uni-shade" aria-hidden="true"></span>
          <span class="uni-copy"><span class="uni-title">{esc(t)}</span><span class="uni-text">{esc(txt)}</span><span class="uni-more">Découvrir <span aria-hidden="true">→</span></span></span>
        </a>""" for href, t, txt, img, d in others)

    base = canonical(site, '')
    url = canonical(site, slug + '.html')
    places = site.get('areaServedPlaces') or []
    graph: list[dict[str, Any]] = [{
        "@type": "Service", "@id": url + "#service", "name": m.get('schemaName', m.get('seoTitle', label)), "serviceType": m.get('serviceTypes', [label]),
        "description": m.get('description', ''), "url": url, "image": canonical(site, hero_src) if hero_src else None,
        "provider": {"@type": "ProfessionalService", "@id": base + "#entreprise", "name": site['brand'], "url": base, "telephone": site['phoneHref'],
                     "address": {"@type": "PostalAddress", "addressLocality": "Mandelieu-la-Napoule", "postalCode": "06210", "addressRegion": "Provence-Alpes-Côte d’Azur", "addressCountry": "FR"}},
        "areaServed": [{"@type": "Country" if p == "France" else "Place", "name": p} for p in dict.fromkeys(m.get('zones', []) + places)],
    }]
    if section and low:
        nums = [int(re.sub(r"\D", "", x.get("price", ""))) for x in section['items'] if re.sub(r"\D", "", x.get("price", ""))]
        graph[0]["offers"] = {"@type": "AggregateOffer", "lowPrice": min(nums), "highPrice": max(nums), "priceCurrency": "EUR", "url": url + "#tarifs"}
    graph[0] = {k: v for k, v in graph[0].items() if v is not None}
    if qa:
        graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]})
    for v in vids:
        vo = {"@type": "VideoObject", "name": v.get('title', ''), "description": v.get('description') or f"{v.get('title', '')}, {label.lower()} par MR Prod", "thumbnailUrl": video_thumb(v.get('id', '')), "uploadDate": v.get('uploadDate', '2025-06-01'), "embedUrl": f"https://www.youtube-nocookie.com/embed/{v.get('id', '')}", "contentUrl": f"https://www.youtube.com/watch?v={v.get('id', '')}"}
        if v.get('duration'):
            vo["duration"] = v['duration']
        graph.append(vo)
    graph.append(breadcrumb_schema(site, [("Accueil", ""), (label, slug + ".html")]))
    for g in graph:
        g.pop('@context', None)
    schema = {"@context": "https://schema.org", "@graph": graph}

    return head(site, title=m['seoTitle'], description=m['description'], path=slug + '.html', current=m.get('navKey', ''), og_image=hero_src or None, extra=json_ld(schema)) + f"""
<main id="contenu" class="page-main metier">
  <section class="cine-hero cine-hero-niche mt-hero" aria-labelledby="mt-title">
    {hero_bg}
    <div class="cine-shade" aria-hidden="true"></div>
    <div class="section-shell cine-hero-inner">
      <nav class="mt-crumbs" aria-label="Fil d’Ariane"><a href="index.html">Accueil</a><span aria-hidden="true">/</span><span>{esc(label)}</span></nav>
      <p class="eyebrow">{esc(m.get('eyebrow', ''))}</p>
      <h1 id="mt-title" class="display niche-title">{lines_html(m.get('h1Lines', [label]), 'line-alt')}</h1>
      <div class="cine-hero-row">
        <p class="cine-lead">{esc(m.get('heroText', ''))}</p>
        <div class="cine-actions"><a class="button button-primary" href="{esc(contact_href)}">Demander un devis</a>{film_btn}</div>
      </div>
    </div>
  </section>
  <section class="cine-section tex mt-intro" aria-labelledby="mt-intro-title">
    <div class="section-shell mt-intro-grid">
      <div><p class="eyebrow">{esc(m.get('introEyebrow', ''))}</p><h2 id="mt-intro-title" class="sub-title">{lines_html(m.get('introTitleLines', []))}</h2>{zones}</div>
      <div class="mt-intro-text">{paragraphs}<p class="nb-sub">{esc(m.get('deliverablesLabel', 'Ce que je livre'))}</p><ul class="tp-list mt-deliv">{deliverables}</ul>{see_also}</div>
    </div>
  </section>
  <section class="cine-section mt-gallery" id="photos" aria-labelledby="photos-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(m.get('photosEyebrow', 'Photographie'))}</p><h2 id="photos-title" class="sub-title">{lines_html(m.get('photosTitleLines', ['Les photos.']))}</h2></div><p>{esc(m.get('photosText', ''))}</p></div>
      <div class="mt-cols">{photo_cols}</div>
    </div>
  </section>
  {films_block}
  {testimonials_section(site, slug)}
  {pricing_block}
  {fq_block(faq_cfg, qa)}
  {contact_band(site, m.get('ctaTitleLines', ['Parlons de', 'votre projet.']), m.get('ctaText', ''), 'Demander un devis', contact_href)}
  <section class="cine-section tex" aria-labelledby="mt-more-title">
    <div class="section-shell">
      <div class="cine-heading"><h2 id="mt-more-title" class="sub-title"><span class="line">Voir aussi.</span></h2></div>
      <div class="uni-grid">{other_cards}</div>
    </div>
  </section>
</main>
""" + page_end(site)


def about_page(site: dict[str, Any], gallery: list[dict[str, Any]], pricing: dict[str, Any]) -> str:
    a = site.get('aboutPage', {})
    dims = {x['src']: x for x in gallery}
    img = a.get('image', '')
    d = dims.get(img, {})
    figure = f'<figure class="ab-fig">{image_tag(img, a.get("imageAlt") or d.get("alt", ""), width=d.get("width"), height=d.get("height"), loading="eager", sizes="(max-width: 760px) 92vw, 42vw", fetchpriority="high")}{f'<figcaption class="ab-credit">{esc(a["imageCredit"])}</figcaption>' if a.get('imageCredit') else ''}</figure>' if img else ''
    story = ''.join(f'<p>{esc(p)}</p>' for p in a.get('story', []))
    steps = ''.join(f'<li><span class="ab-num">{i + 1:02d}</span><h3>{esc(x["title"])}</h3><p>{esc(x["text"])}</p></li>' for i, x in enumerate(a.get('steps', [])))
    metiers = ''.join(f'<li><a href="{esc(x["slug"])}.html"><strong>{esc(x.get("navLabel", ""))}</strong><span>{esc(x.get("cardText", ""))}</span><em aria-hidden="true">→</em></a></li>' for x in site.get('metierPages', []) if not x.get('city'))
    zones = zones_html(a.get('zonesTitle', 'Où je travaille'), a.get('zones', []), a.get('zonesNote', ''))
    qa = faq_items(site, pricing, general_only=True)
    base = canonical(site, '')
    url = canonical(site, 'a-propos.html')
    person = {"@type": "Person", "@id": base + "#matteo-roche", "name": site['person'], "jobTitle": "Vidéaste et photographe",
              "description": site['profession'], "url": url, "sameAs": same_as(site),
              "worksFor": {"@type": "ProfessionalService", "@id": base + "#entreprise", "name": site['brand'], "url": base},
              "workLocation": {"@type": "Place", "name": "Mandelieu-la-Napoule", "address": {"@type": "PostalAddress", "addressLocality": "Mandelieu-la-Napoule", "postalCode": "06210", "addressRegion": "Provence-Alpes-Côte d’Azur", "addressCountry": "FR"}},
              "knowsAbout": ["Vidéo", "Photographie", "Drone", "Montage vidéo", "Étalonnage", "Sport automobile", "Immobilier de prestige", "Événementiel"]}
    graph: list[dict[str, Any]] = [{"@type": "AboutPage", "@id": url, "url": url, "name": a.get('seoTitle', ''), "mainEntity": {"@id": base + "#matteo-roche"}}, person]
    if qa:
        graph.append({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": ans}} for q, ans in qa]})
    graph.append({k: v for k, v in breadcrumb_schema(site, [("Accueil", ""), ("À propos", "a-propos.html")]).items() if k != '@context'})
    faq_cfg = dict(site.get('faqSection', {}))
    faq_cfg.update({'titleLines': a.get('faqTitleLines', ['Questions', 'fréquentes.']), 'text': a.get('faqText', faq_cfg.get('text', '')), 'ctaLabel': 'Demander un devis', 'ctaHref': 'contact.html'})
    return head(site, title=a.get('seoTitle', ''), description=a.get('description', ''), path='a-propos.html', current='about', og_image=img or None, extra=json_ld({"@context": "https://schema.org", "@graph": graph})) + f"""
<main id="contenu" class="page-main apropos">
  <section class="cine-section tex ab-hero" aria-labelledby="ab-title">
    <div class="section-shell ab-grid">
      <div class="ab-copy">
        <nav class="mt-crumbs" aria-label="Fil d’Ariane"><a href="index.html">Accueil</a><span aria-hidden="true">/</span><span>À propos</span></nav>
        <p class="eyebrow">{esc(a.get('eyebrow', 'À propos'))}</p>
        <h1 id="ab-title" class="display ab-title">{lines_html(a.get('h1Lines', []), 'line-alt')}</h1>
        <p class="cine-lead">{esc(a.get('lead', ''))}</p>
        <div class="cine-actions"><a class="button button-primary" href="contact.html">Présenter votre projet</a>{f'<button type="button" class="button button-ghost" data-showreel="{esc(site["showreelId"])}" data-title="Showreel"><svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 4l13 8-13 8z"/></svg>Showreel</button>' if site.get('showreelId') else ''}</div>
      </div>
      {figure}
    </div>
  </section>
  <section class="cine-section mt-intro" aria-labelledby="ab-story-title">
    <div class="section-shell mt-intro-grid">
      <div><p class="eyebrow">{esc(a.get('storyEyebrow', 'Mon parcours'))}</p><h2 id="ab-story-title" class="sub-title">{lines_html(a.get('storyTitleLines', []))}</h2>{zones}</div>
      <div class="mt-intro-text">{story}</div>
    </div>
  </section>
  <section class="cine-section tex" aria-labelledby="ab-metiers-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">Ce que je fais</p><h2 id="ab-metiers-title" class="sub-title">{lines_html(a.get('metiersTitleLines', ['Trois métiers.']))}</h2></div><p>{esc(a.get('metiersText', ''))}</p></div>
      <ul class="ab-metiers">{metiers}</ul>
    </div>
  </section>
  <section class="cine-section" aria-labelledby="ab-steps-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">Méthode</p><h2 id="ab-steps-title" class="sub-title">{lines_html(a.get('stepsTitleLines', ['Comment je travaille.']))}</h2></div></div>
      <ol class="ab-steps">{steps}</ol>
    </div>
  </section>
  {testimonials_section(site)}
  {fq_block(faq_cfg, qa)}
  {contact_band(site, ['Parlons de', 'votre projet.'], site.get('contactCta', {}).get('text', ''), 'Présenter votre projet', 'contact.html')}
</main>
""" + page_end(site)


def eur(n: int) -> str:
    return f"{n:,} €".replace(",", " ")


def sub_cards(sub: dict[str, Any], compact: bool = False) -> str:
    href = sub['slug'] + '.html'
    cards = []
    for p in sub.get('plans', []):
        feat = p.get('featured')
        badge = f'<p class="tp-badge">{esc(sub.get("featuredLabel", "Recommandé"))}</p>' if feat else ''
        items = ''.join(f'<li>{TP_CHECK}<span>{esc(p[k])}</span></li>' for k in ('reels', 'carousels', 'photos', 'days') if p.get(k) and not (compact and k == 'days'))
        btn_cls = 'button button-primary' if feat else 'button button-ghost'
        if compact:
            btn = f'<a class="{btn_cls}" href="{esc(href)}">Voir la formule</a>'
        else:
            btn = f'<a class="{btn_cls}" href="contact.html?service={url_quote("Abonnement")}&amp;pack={url_quote("Abonnement — " + p["name"])}">Demander cette formule</a>'
        no_commit = '' if compact else f'<p class="tp-for">Sans engagement : {esc(eur(p["prices"][0]))} par mois</p>'
        cards.append(f"""<article class="tp-card{' is-featured' if feat else ''}">{badge}
          <p class="tp-name">{esc(p['name'])}</p>
          <p class="sb-tag">{esc(p.get('tagline', ''))}</p>
          <p class="tp-price"><small>dès</small><strong>{esc(eur(p['prices'][-1]))}<em> /mois</em></strong></p>
          {no_commit}
          <ul class="tp-list">{items}</ul>
          {btn}
        </article>""")
    return f'<div class="tp-grid sb-grid">{"".join(cards)}</div>'


def subscription_teaser(site: dict[str, Any]) -> str:
    sub = site.get('subscription')
    if not sub:
        return ''
    return f"""
      <section class="cine-section tex sb-home" id="abonnement" aria-labelledby="sb-home-title">
        <div class="section-shell">
          <div class="cine-heading"><div><p class="eyebrow">{esc(sub.get('homeEyebrow', 'Abonnement'))}</p><h2 id="sb-home-title" class="sub-title">{lines_html(sub.get('homeTitleLines', []))}</h2></div><p>{esc(sub.get('homeText', ''))}</p></div>
          {sub_cards(sub, compact=True)}
          <p class="mt-note">Prix TTC avec engagement de 12 mois. <a class="text-link nb-page" href="{esc(sub['slug'])}.html">{esc(sub.get('homeLinkLabel', 'Découvrir l’abonnement'))} <span aria-hidden="true">→</span></a></p>
        </div>
      </section>"""


SB_ICONS = {
    'reel': '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="2.5" width="11" height="19" rx="2"/><path d="M10.5 9.5v5l4-2.5z"/></svg>',
    'carousel': '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="4" width="12" height="16" rx="1.5"/><path d="M3 7v10M21 7v10"/></svg>',
    'photo': '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 8.5a2 2 0 0 1 2-2h2.2l1.5-2h5.6l1.5 2h2.2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><circle cx="12" cy="13" r="3.5"/></svg>',
}


def subscription_page(site: dict[str, Any], gallery: list[dict[str, Any]], videos: list[dict[str, Any]] | None = None) -> str:
    sub = site['subscription']
    slug = sub['slug']
    url = canonical(site, slug + '.html')
    base = canonical(site, '')
    plans = sub.get('plans', [])
    head_cells = ''.join(f'<th scope="col">{esc(p["name"])}</th>' for p in plans)
    commit_rows = ''.join(f'<tr{" class=\"is-best\"" if i == len(sub["commitRows"]) - 1 else ""}><th scope="row">{esc(label)}</th>' + ''.join(f'<td>{esc(eur(p["prices"][i]))}</td>' for p in plans) + '</tr>' for i, label in enumerate(sub.get('commitRows', [])))
    content_rows = ''.join(f'<tr><th scope="row">{esc(r[0])}</th>' + ''.join(f'<td>{esc(x)}</td>' for x in r[1:]) + '</tr>' for r in sub.get('contentRows', []))
    deliv = ''.join(f'<li><span class="sb-ico">{SB_ICONS.get(d.get("icon", ""), "")}</span><div><h3>{esc(d["title"])}</h3><p>{esc(d["text"])}</p></div></li>' for d in sub.get('deliverables', []))
    steps = ''.join(f'<li><span class="sb-step-num" aria-hidden="true">{i + 1:02d}</span><span class="sb-dot" aria-hidden="true"></span><h3>{esc(x["title"])}</h3><p>{esc(x["text"])}</p></li>' for i, x in enumerate(sub.get('steps', [])))
    why = ''.join(f'<li><span class="sb-why-num">{i + 1:02d}</span><h3>{esc(x["title"])}</h3><p>{esc(x["text"])}</p></li>' for i, x in enumerate(sub.get('why', [])))
    vmap = {v['id']: v for v in (videos or [])}
    reels = ''.join(f"""<article class="mt-film mt-film-v">
        <div class="video-poster" data-youtube="{esc(vid)}" data-title="{esc(vmap.get(vid, {}).get('title', 'Reel'))}">
          <img src="{esc(video_thumb(vid))}" alt="Aperçu vidéo : {esc(vmap.get(vid, {}).get('title', 'Reel'))}" loading="lazy" width="480" height="360">
          <button type="button" data-video-play aria-label="Lire : {esc(vmap.get(vid, {}).get('title', 'Reel'))}"><span aria-hidden="true">▶</span></button>
        </div>
        <h3>{esc(vmap.get(vid, {}).get('title', ''))}</h3>
      </article>""" for vid in sub.get('reels', []))
    audience = ''.join(f'<p>{esc(x)}</p>' for x in sub.get('audience', []))
    offer = sub.get('offer') or {}
    offer_html = (f'<div class="sb-offer" data-until="{esc(offer.get("until", ""))}"><p class="sb-offer-title">{esc(offer.get("title", ""))}</p><p>{esc(offer.get("text", ""))}</p></div>') if offer.get('title') else ''
    contact_href = f"contact.html?service={url_quote('Abonnement')}"
    qa = [(x['q'], x['a']) for x in sub.get('faq', [])]
    faq_cfg = {'eyebrow': 'Questions fréquentes', 'titleLines': ['Vos questions', 'sur l’abonnement.'], 'text': 'Ce qu’on me demande avant de signer.', 'ctaLabel': 'Demander un devis', 'ctaHref': contact_href}
    dims = {x['src']: x for x in gallery}
    img = sub.get('heroImage', '')
    d = dims.get(img, {})
    figure = f'<figure class="ab-fig">{image_tag(img, d.get("alt", ""), width=d.get("width"), height=d.get("height"), loading="eager", sizes="(max-width: 760px) 92vw, 42vw", fetchpriority="high")}</figure>' if img else ''
    offers = [{"@type": "Offer", "name": f"Abonnement {p['name']}", "url": url, "priceSpecification": {"@type": "UnitPriceSpecification", "price": p['prices'][-1], "priceCurrency": "EUR", "unitText": "MON", "valueAddedTaxIncluded": True}} for p in plans]
    graph = [
        {"@type": "Service", "@id": url + "#service", "name": "Abonnement de contenus pour les réseaux sociaux", "serviceType": ["Création de contenus pour les réseaux sociaux", "Reels", "Carrousels", "Photographie"],
         "description": sub.get('description', ''), "url": url,
         "provider": {"@type": "ProfessionalService", "@id": base + "#entreprise", "name": site['brand'], "url": base, "telephone": site['phoneHref']},
         "areaServed": [{"@type": "Place", "name": z} for z in sub.get('zones', [])],
         "offers": offers},
        {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]},
        {k: v for k, v in breadcrumb_schema(site, [("Accueil", ""), (sub.get('navLabel', 'Abonnement'), slug + '.html')]).items() if k != '@context'},
    ]
    return head(site, title=sub['seoTitle'], description=sub['description'], path=slug + '.html', current='subscription', og_image=img or None, extra=json_ld({"@context": "https://schema.org", "@graph": graph})) + f"""
<main id="contenu" class="page-main apropos abonnement">
  <section class="cine-section tex ab-hero" aria-labelledby="sb-title">
    <div class="section-shell ab-grid">
      <div class="ab-copy">
        <nav class="mt-crumbs" aria-label="Fil d’Ariane"><a href="index.html">Accueil</a><span aria-hidden="true">/</span><span>{esc(sub.get('navLabel', ''))}</span></nav>
        <p class="eyebrow">{esc(sub.get('eyebrow', ''))}</p>
        <h1 id="sb-title" class="display ab-title">{lines_html(sub.get('h1Lines', []), 'line-alt')}</h1>
        <p class="cine-lead">{esc(sub.get('lead', ''))}</p>
        <div class="cine-actions"><a class="button button-primary" href="#formules">Voir les formules</a><a class="button button-ghost" href="{esc(contact_href)}">Demander un devis</a></div>
      </div>
      {figure}
    </div>
  </section>
  <section class="cine-section" id="formules" aria-labelledby="sb-plans-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(sub.get('plansEyebrow', 'Les formules'))}</p><h2 id="sb-plans-title" class="sub-title">{lines_html(sub.get('plansTitleLines', []))}</h2></div><p>{esc(sub.get('plansText', ''))}</p></div>
      {sub_cards(sub)}
      {offer_html}
    </div>
  </section>
  <section class="cine-section tex sb-how" aria-labelledby="sb-how-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(sub.get('howEyebrow', 'Chaque mois'))}</p><h2 id="sb-how-title" class="sub-title">{lines_html(sub.get('howTitleLines', []))}</h2></div><p>{esc(sub.get('howText', ''))}</p></div>
      <ul class="sb-deliv">{deliv}</ul>
      <ol class="sb-steps">{steps}</ol>
    </div>
  </section>
  <section class="cine-section sb-why-sec" aria-labelledby="sb-why-title">
    <div class="section-shell sb-why-grid">
      <div><p class="eyebrow">{esc(sub.get('whyEyebrow', ''))}</p><h2 id="sb-why-title" class="sub-title">{lines_html(sub.get('whyTitleLines', []))}</h2></div>
      <ol class="sb-why">{why}</ol>
    </div>
  </section>
  {f"""<section class="cine-section tex" aria-labelledby="sb-reels-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">{esc(sub.get('reelsEyebrow', 'Exemples'))}</p><h2 id="sb-reels-title" class="sub-title">{lines_html(sub.get('reelsTitleLines', []))}</h2></div><p>{esc(sub.get('reelsText', ''))}</p></div>
      <div class="mt-films sb-reels">{reels}</div>
    </div>
  </section>""" if reels else ''}
  <section class="cine-section tex" id="engagement" aria-labelledby="sb-commit-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">Tarifs mensuels TTC</p><h2 id="sb-commit-title" class="sub-title">{lines_html(sub.get('commitTitleLines', []))}</h2></div><p>{esc(sub.get('commitText', ''))}</p></div>
      <div class="sb-table-wrap"><table class="sb-table"><caption class="sr-only">Prix mensuels selon l’engagement</caption><thead><tr><td></td>{head_cells}</tr></thead><tbody>{commit_rows}</tbody></table></div>
      <h3 class="sb-table-title">Contenu de chaque formule, par mois</h3>
      <div class="sb-table-wrap"><table class="sb-table"><caption class="sr-only">Contenu de chaque formule par mois</caption><thead><tr><td></td>{head_cells}</tr></thead><tbody>{content_rows}</tbody></table></div>
      <p class="mt-note">{esc(sub.get('note', ''))}</p>
    </div>
  </section>
  <section class="cine-section mt-intro" aria-labelledby="sb-aud-title">
    <div class="section-shell mt-intro-grid">
      <div><p class="eyebrow">{esc(sub.get('audienceEyebrow', 'Pour qui'))}</p><h2 id="sb-aud-title" class="sub-title">{lines_html(sub.get('audienceTitleLines', []))}</h2>{zones_html('Où je tourne', sub.get('zones', []), sub.get('zonesNote', ''))}</div>
      <div class="mt-intro-text">{audience}</div>
    </div>
  </section>
  {testimonials_section(site)}
  {fq_block(faq_cfg, qa)}
  {contact_band(site, sub.get('ctaTitleLines', ['Parlons de', 'votre projet.']), sub.get('ctaText', ''), 'Demander un devis', contact_href)}
</main>
""" + page_end(site)


def pricing_page(site: dict[str, Any], pricing: dict[str, Any]) -> str:
    page = site.get('pages', {}).get('pricing', {})
    pricing_ui = site.get('ui', {}).get('pricing', {})
    niches = {x.get('slug'): x for x in site.get('nichesSection', {}).get('items', [])}
    check = '<svg class="tp-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12.5l5 5L20 6.5"/></svg>'
    tabs, sections = [], []
    for n, section in enumerate(pricing['sections']):
        sid = section.get('id', '')
        niche = niches.get(sid, {})
        short = niche.get('label') or section['title']
        tabs.append(f'<a href="#{esc(sid)}" data-tab="{esc(sid)}"><span>{n + 1:02d}</span>{esc(short)}</a>')
        cards = tp_cards(site, section)
        img = (niche.get('images') or [''])[0]
        band = f'<div class="tp-band" aria-hidden="true">{image_tag(img, "", width=1600, height=1000, sizes="100vw")}</div>' if img else ''
        work = f'<a class="text-link" href="{esc(sid)}.html">{esc(pricing_ui.get("seeWorkLabel", "Voir les réalisations"))} <span aria-hidden="true">→</span></a>' if niche else ''
        sections.append(f"""
  <section class="tp-section" id="{esc(sid)}" aria-labelledby="tp-{esc(sid)}">
    {band}
    <div class="section-shell">
      <div class="tp-head"><p class="tp-num">{n + 1:02d}</p><div class="tp-head-text"><h2 id="tp-{esc(sid)}">{esc(section['title'])}</h2><p>{esc(section.get('subtitle', ''))}</p></div>{work}</div>
      <div class="tp-grid">{''.join(cards)}</div>
    </div>
  </section>""")
    travel = pricing.get('travel', {})
    intro = page.get('intro', pricing.get('meta', {}).get('noteShort', ''))
    inc_html = ''.join(f'<li>{check}<span>{esc(x)}</span></li>' for x in pricing_ui.get('included', []))
    title_lines = page.get('titleLines') or [page.get('title', 'Trois univers, trois niveaux d’exigence.')]
    h1 = ' '.join(f'<span class="line{" line-muted" if i else ""}">{esc(l)}</span>' for i, l in enumerate(title_lines))
    breadcrumb = json_ld(breadcrumb_schema(site, [("Accueil", ""), ("Tarifs", "tarifs.html")]))
    return head(site,title=site['seo']['pricingTitle'],description=site['seo']['pricingDescription'],path='tarifs.html',current='pricing',extra=breadcrumb)+f"""
<main id="contenu" class="page-main tarifs">
  <header class="tp-hero section-shell">
    <p class="eyebrow">{esc(page.get('eyebrow','Tarifs indicatifs'))}</p>
    <h1 class="sub-title">{h1}</h1>
    <p class="tp-intro">{esc(intro)}</p>
    {f'<p class="tp-vat">{esc(pricing["meta"]["vatNote"])}</p>' if pricing.get('meta', {}).get('vatNote') else ''}
  </header>
  <nav class="tp-tabs" aria-label="{esc(pricing_ui.get('tabsLabel', 'Choisir un univers'))}"><div class="section-shell">{''.join(tabs)}</div></nav>
  {''.join(sections)}
  {''.join(f'<section class="tp-sub section-shell" id="{esc(x.get("id", ""))}" aria-labelledby="tp-x-{esc(x.get("id", ""))}"><div><p class="eyebrow">{esc(x.get("eyebrow", "À la carte"))}</p><h2 id="tp-x-{esc(x.get("id", ""))}">{esc(x.get("title", ""))} · {esc(x.get("price", ""))}</h2><p>{esc(x.get("text", ""))}</p></div><a class="button button-ghost" href="contact.html?service={url_quote(x.get("serviceParam", x.get("title", "")))}">Demander un devis</a></section>' for x in pricing.get('extras', []))}
  {(lambda sb: f'<section class="tp-sub section-shell" aria-labelledby="tp-sub-title"><div><p class="eyebrow">Abonnement</p><h2 id="tp-sub-title">{esc(sb.get("pricingTeaserTitle", ""))}</h2><p>{esc(sb.get("pricingTeaserText", ""))}</p></div><a class="button button-primary" href="{esc(sb["slug"])}.html">{esc(sb.get("homeLinkLabel", "Découvrir l’abonnement"))}</a></section>' if sb else '')(site.get('subscription'))}
  <section class="tp-included section-shell" aria-labelledby="tp-inc-title">
    <div><p class="eyebrow">{esc(pricing_ui.get('includedEyebrow', 'Dans chaque pack'))}</p><h2 id="tp-inc-title" class="sub-title"><span class="line">{esc(pricing_ui.get('includedTitle', 'Toujours inclus.'))}</span></h2></div>
    <ul class="tp-inc-list">{inc_html}</ul>
    <p class="tp-note">{esc(travel.get('extra',''))} {esc(travel.get('delivery',''))} {esc(pricing.get('meta', {}).get('vatNote', ''))}{' <a href="cgv.html">Voir les conditions générales de vente</a>.' if site.get('pages', {}).get('cgv') and not site['pages']['cgv'].get('draft') else ''}</p>
  </section>
  <section class="final-cta section-shell"><p class="eyebrow">{esc(page.get('ctaEyebrow','Sur mesure'))}</p><h2>{esc(page.get('ctaTitle',''))}</h2><p>{esc(page.get('ctaText',''))}</p><a class="button button-primary" href="{esc(page.get('ctaHref','contact.html'))}">{esc(page.get('ctaLabel',''))}</a></section>
</main>
"""+page_end(site)


def contact_page(site: dict[str, Any]) -> str:
    page=site.get('pages',{}).get('contact',{})
    form=page.get('form',{})
    direct=page.get('directLabels',{})
    options=''.join(f'<option>{esc(x)}</option>' for x in page.get('services',[]))
    budget_options=''.join(f'<option>{esc(x)}</option>' for x in page.get('budgets',[]))
    consent = esc(form.get('consentText',''))
    privacy_label = esc(form.get('privacyLinkLabel','politique de confidentialité'))
    if privacy_label and privacy_label in consent:
        consent = consent.replace(privacy_label, f'<a href="confidentialite.html">{privacy_label}</a>', 1)
    breadcrumb = json_ld(breadcrumb_schema(site, [("Accueil", ""), ("Contact", "contact.html")]))
    hrs = site.get('business', {}).get('openingHours') or {}
    fr_days = {"Monday": "lundi", "Tuesday": "mardi", "Wednesday": "mercredi", "Thursday": "jeudi", "Friday": "vendredi", "Saturday": "samedi", "Sunday": "dimanche"}
    hours_html = (f'<p class="contact-hours"><span>Horaires</span>Du {fr_days[hrs["days"][0]]} au {fr_days[hrs["days"][-1]]}, {int(hrs["opens"][:2])} h – {int(hrs["closes"][:2])} h. '
                  f'Bureau à Mandelieu-la-Napoule, tournages sur toute la Côte d’Azur.</p>') if hrs.get('days') else ''
    steps = ''.join(f'<li><span class="ab-num">{i + 1:02d}</span><h3>{esc(x["title"])}</h3><p>{esc(x["text"])}</p></li>' for i, x in enumerate(site.get('aboutPage', {}).get('steps', [])))
    steps_html = f"""
  <section class="cine-section" aria-labelledby="ct-steps-title">
    <div class="section-shell">
      <div class="cine-heading"><div><p class="eyebrow">Après votre message</p><h2 id="ct-steps-title" class="sub-title"><span class="line">Comment se passe</span> <span class="line line-alt">un projet.</span></h2></div></div>
      <ol class="ab-steps">{steps}</ol>
    </div>
  </section>""" if steps else ''
    return head(site,title=site['seo']['contactTitle'],description=site['seo']['contactDescription'],path='contact.html',current='contact',extra=breadcrumb)+f"""
<main id="contenu" class="page-main">
  <section class="contact-layout section-shell">
    <div class="contact-intro"><p class="eyebrow">{esc(page.get('eyebrow','Contact'))}</p><h1>{esc(page.get('title','Parlons de votre projet.'))}</h1><p>{esc(page.get('text',''))}</p><div class="direct-contact"><a href="mailto:{esc(site['email'])}"><span>{esc(direct.get('email','Email'))}</span>{esc(site['email'])}</a><a href="tel:{esc(site['phoneHref'])}"><span>{esc(direct.get('phone','Téléphone'))}</span>{esc(site['phoneDisplay'])}</a><a href="{esc(site['instagramUrl'])}" target="_blank" rel="noopener noreferrer"><span>{esc(direct.get('instagram','Instagram'))}</span>{esc(site['instagramLabel'])}</a></div>{hours_html}</div>
    <form class="contact-form" action="{esc(site['formEndpoint'])}" method="post" data-contact-form>
      <input type="hidden" name="_next" value="{esc(canonical(site,'thanks.html'))}"><input type="hidden" name="_subject" value="{esc(page.get('formSubject',''))}"><input type="hidden" name="_template" value="table"><input type="hidden" name="_captcha" value="false"><input type="hidden" name="_autoresponse" value="{esc(page.get('autoResponse',''))}"><input type="hidden" name="pack" value=""><input type="text" name="_honey" class="honeypot" tabindex="-1" autocomplete="off" aria-hidden="true">
      <div class="form-grid"><label>{esc(form.get('nameLabel','Nom et prénom'))}<input type="text" name="name" autocomplete="name" required maxlength="100"></label><label>{esc(form.get('emailLabel','Email'))}<input type="email" name="email" autocomplete="email" required maxlength="160"></label><label>{esc(form.get('phoneLabel','Téléphone'))} <small>{esc(form.get('optionalLabel','optionnel'))}</small><input type="tel" name="phone" autocomplete="tel" maxlength="30"></label><label>{esc(form.get('serviceLabel','Type de prestation'))}<select name="service" required><option value="">{esc(form.get('serviceEmpty','Choisir…'))}</option>{options}</select></label><label>{esc(form.get('deadlineLabel','Date ou délai souhaité'))}<input type="text" name="delai" placeholder="{esc(form.get('deadlinePlaceholder',''))}" maxlength="80"></label><label>{esc(form.get('budgetLabel','Budget estimé'))} <small>{esc(form.get('optionalLabel','optionnel'))}</small><select name="budget"><option value="">{esc(form.get('budgetEmpty','Non défini'))}</option>{budget_options}</select></label><label class="form-full">{esc(form.get('messageLabel','Votre projet'))}<textarea name="message" required maxlength="2500" rows="8" placeholder="{esc(form.get('messagePlaceholder',''))}"></textarea><small><span data-char-count>0</span>/2500</small></label></div>
      <label class="consent"><input type="checkbox" required name="consentement" value="Oui"><span>{consent}</span></label>
      <button class="button button-primary" type="submit">{esc(form.get('submitLabel','Envoyer la demande'))}</button><p class="form-note">{esc(page.get('formNote',''))}</p>
    </form>
  </section>{steps_html}
</main>
"""+page_end(site)


def creation_site_page(site: dict[str, Any]) -> str:
    page = site.get('pages', {}).get('creationSite', {})
    form = page.get('form', {})
    features = page.get('features', [])
    feature_html = ''.join(f'<li>{esc(item)}</li>' for item in features)
    type_options = ''.join(f'<option>{esc(x)}</option>' for x in form.get('siteTypes', []))
    budget_options = ''.join(f'<option>{esc(x)}</option>' for x in form.get('budgets', []))
    breadcrumb = json_ld(breadcrumb_schema(site, [("Accueil", ""), ("Création de site", "creation-site.html")]))
    return head(site,title=site['seo'].get('creationTitle',''),description=site['seo'].get('creationDescription',''),path='creation-site.html',current='',extra=breadcrumb)+f"""
<main id="contenu" class="page-main"><section class="contact-layout section-shell"><div class="contact-intro"><p class="eyebrow">{esc(page.get('eyebrow','Création web'))}</p><h1>{esc(page.get('title',''))}</h1><p>{esc(page.get('text',''))}</p><ul class="feature-list">{feature_html}</ul></div>
<form class="contact-form" action="{esc(site['websiteFormEndpoint'])}" method="post" data-contact-form><input type="hidden" name="_next" value="{esc(canonical(site,'thanks.html'))}"><input type="hidden" name="_subject" value="{esc(page.get('formSubject',''))}"><input type="hidden" name="_template" value="table"><input type="hidden" name="_captcha" value="false"><input type="text" name="_honey" class="honeypot" tabindex="-1" autocomplete="off" aria-hidden="true"><div class="form-grid"><label>{esc(form.get('nameLabel','Nom et prénom'))}<input name="nom" required autocomplete="name" maxlength="100"></label><label>{esc(form.get('emailLabel','Email'))}<input type="email" name="email" required autocomplete="email" maxlength="160"></label><label>{esc(form.get('phoneLabel','Téléphone'))} <small>{esc(form.get('optionalLabel','optionnel'))}</small><input name="telephone" type="tel" autocomplete="tel" maxlength="30"></label><label>{esc(form.get('locationLabel','Localisation'))}<input name="localisation" placeholder="{esc(form.get('locationPlaceholder',''))}" maxlength="100"></label><label>{esc(form.get('siteTypeLabel','Type de site'))}<select name="type_site" required><option value="">{esc(form.get('siteTypeEmpty','Choisir…'))}</option>{type_options}</select></label><label>{esc(form.get('budgetLabel','Budget estimé'))}<select name="budget"><option value="">{esc(form.get('budgetEmpty','Non défini'))}</option>{budget_options}</select></label><label>{esc(form.get('pagesLabel','Nombre de pages'))}<input name="nb_pages" placeholder="{esc(form.get('pagesPlaceholder',''))}" maxlength="30"></label><label>{esc(form.get('deadlineLabel','Délai souhaité'))}<input name="delai" placeholder="{esc(form.get('deadlinePlaceholder',''))}" maxlength="80"></label><label class="form-full">{esc(form.get('featuresLabel','Fonctionnalités souhaitées'))}<input name="fonctionnalites" placeholder="{esc(form.get('featuresPlaceholder',''))}" maxlength="300"></label><label class="form-full">{esc(form.get('inspirationLabel','Liens d’inspiration'))}<input name="inspirations" placeholder="{esc(form.get('inspirationPlaceholder',''))}" maxlength="500"></label><label class="form-full">{esc(form.get('detailsLabel','Votre besoin'))}<textarea name="details" required maxlength="2500" rows="8" placeholder="{esc(form.get('detailsPlaceholder',''))}"></textarea><small><span data-char-count>0</span>/2500</small></label></div><label class="consent"><input type="checkbox" required name="consentement" value="Oui"><span>{esc(form.get('consentText',''))}</span></label><button class="button button-primary" type="submit">{esc(page.get('buttonLabel',''))}</button></form></section></main>
"""+page_end(site)


def simple_page(site: dict[str, Any], *, title: str, description: str, path: str, page: dict[str, Any], robots: str='index,follow') -> str:
    sections = ''.join(f'<h2>{esc(item.get("title",""))}</h2><p>{esc(item.get("text",""))}</p>' + ''.join(f'<p>{esc(p)}</p>' for p in item.get('paragraphs', [])) for item in page.get('sections', []))
    intro = f'<p>{esc(page.get("intro",""))}</p>' if page.get('intro') else ''
    date = f'<p class="legal-date">{esc(page.get("lastUpdatedLabel",""))} : {esc(page.get("lastUpdated",""))}.</p>' if page.get('lastUpdated') else ''
    return head(site,title=title,description=description,path=path,current='',robots=robots)+f'<main id="contenu" class="page-main"><article class="legal section-shell"><p class="eyebrow">{esc(page.get("eyebrow",""))}</p><h1>{esc(page.get("title",""))}</h1>{intro}{sections}{date}</article></main>'+page_end(site)


def static_pages(site: dict[str, Any]) -> dict[str, str]:
    pages=site.get('pages',{})
    seo=site.get('seo',{})
    privacy=pages.get('privacy',{})
    legal=pages.get('legal',{})
    thanks=pages.get('thanks',{})
    notfound=pages.get('notFound',{})
    redirect_cfg=pages.get('redirect',{})
    thanks_body=f"""<main id="contenu" class="page-main"><section class="message-page section-shell"><p class="eyebrow">{esc(thanks.get('eyebrow',''))}</p><h1>{esc(thanks.get('title',''))}</h1><p>{esc(thanks.get('text',''))}</p><a class="button button-primary" href="{esc(thanks.get('buttonHref','index.html'))}">{esc(thanks.get('buttonLabel',''))}</a></section></main>"""
    thanks_page=head(site,title=seo.get('thanksTitle',''),description=seo.get('thanksDescription',''),path='thanks.html',current='',robots='noindex,follow')+thanks_body+page_end(site)
    notfound_body=f"""<main id="contenu" class="page-main"><section class="message-page section-shell"><p class="eyebrow">{esc(notfound.get('eyebrow',''))}</p><h1>{esc(notfound.get('title',''))}</h1><p>{esc(notfound.get('text',''))}</p><a class="button button-primary" href="{esc(notfound.get('buttonHref','index.html'))}">{esc(notfound.get('buttonLabel',''))}</a></section></main>"""
    page404=head(site,title=seo.get('notFoundTitle',''),description=seo.get('notFoundDescription',''),path='404.html',current='',robots='noindex,follow')+notfound_body+page_end(site)
    target=redirect_cfg.get('target','creation-site.html')
    language=site.get('ui',{}).get('language','fr')
    def redirect_to(target: str) -> str:
        return f"""<!doctype html><html lang="{esc(language)}"><head><meta charset="utf-8"><meta name="robots" content="noindex,follow"><link rel="canonical" href="{esc(canonical(site,target))}"><meta http-equiv="refresh" content="0;url={esc(target or './')}"><title>{esc(redirect_cfg.get('title','Redirection'))}</title></head><body><p>{esc(redirect_cfg.get('text',''))} <a href="{esc(target or './')}">{esc(redirect_cfg.get('linkLabel',''))}</a>.</p></body></html>"""
    redirect=redirect_to(target)
    # Anciennes adresses (ancien site) : GitHub Pages ignore .htaccess, on redirige par une page HTML.
    legacy={name: redirect_to('') for name in ('galerie.html','galerie-video.html')}
    biz = site.get('business', {})
    med = biz.get('mediator', {}) or {}
    form = biz.get('legalForm', 'Entrepreneur individuel (EI)')
    med_txt = (f"Conformément aux articles L611-1 et suivants du Code de la consommation, le client particulier peut recourir gratuitement au médiateur de la consommation suivant : {med['name']}"
               + (f", {med['address']}" if med.get('address') else '') + (f" — {med['url']}" if med.get('url') else '') + ".") if med.get('name') else ''
    fill = {
        'editor': (f"{biz.get('legalName', site['person'])} — {form}, exerçant sous le nom commercial {biz.get('tradeName', site['brand'])} : réalisateur, vidéaste et photographe."
                   + (f" Siège : {biz['address']}." if biz.get('address') else '')
                   + (f" Bureaux : {biz['officeAddress']['streetAddress']}, {biz['officeAddress']['postalCode']} {biz['officeAddress']['addressLocality']}." if biz.get('officeAddress') else '')
                   + (f" SIRET : {biz['siret']}." if biz.get('siret') else '')
                   + (f" Exploitant de drone enregistré auprès de la DGAC : {biz['droneOperatorNumber']}." if biz.get('droneOperatorNumber') else '')
                   + f" TVA non applicable, article 293 B du CGI. Email : {site['email']}. Téléphone : {site['phoneDisplay']}."),
        'director': biz.get('publicationDirector', site['person']) + '.',
        'host': biz.get('host', ''),
        'mediator': med_txt,
        'controller': (f"{biz.get('legalName', site['person'])}, entrepreneur individuel (EI) exerçant sous le nom commercial {biz.get('tradeName', site['brand'])}" + (f", {biz['address']}" if biz.get('address') else '')
                       + f" — {site['email']} — {site['phoneDisplay']}."),
        'seller': (f"{biz.get('legalName', site['person'])}, entrepreneur individuel exerçant sous le nom commercial {biz.get('tradeName', site['brand'])}"
                   + (f" (SIRET {biz['siret']})" if biz.get('siret') else '')),
    }
    def filled(page: dict[str, Any]) -> dict[str, Any]:
        out = dict(page); secs = []
        for sec in page.get('sections', []):
            text = sec.get('text', '')
            for k, v in fill.items():
                text = text.replace('{' + k + '}', v)
            text = ' '.join(text.split())
            if text or sec.get('paragraphs'):
                secs.append({**sec, 'text': text})
        out['sections'] = secs
        return out
    missing = [label for label, ok in (('numéro SIRET', biz.get('siret')), ('adresse (ou domiciliation)', biz.get('address')), ('médiateur de la consommation', med.get('name'))) if not ok]
    if missing:
        print('ATTENTION mentions légales incomplètes : ' + ', '.join(missing) + ' (content/site.json > business)')
    privacy = filled(privacy); legal = filled(legal)
    cgv = filled(pages.get('cgv', {})) if pages.get('cgv') else None
    extra_pages = {}
    if cgv:
        extra_pages['cgv.html'] = simple_page(site, title=seo.get('cgvTitle', 'Conditions générales de vente'), description=seo.get('cgvDescription', ''), path='cgv.html', page=cgv, robots='noindex,follow')  # pages légales : hors index, pour que Google se concentre sur les pages métier
    return {
        **extra_pages,
        **legacy,
        'confidentialite.html': simple_page(site,title=seo.get('privacyTitle',''),description=seo.get('privacyDescription',''),path='confidentialite.html',page=privacy,robots='noindex,follow'),
        'mentions-legales.html': simple_page(site,title=seo.get('legalTitle',''),description=seo.get('legalDescription',''),path='mentions-legales.html',page=legal,robots='noindex,follow'),
        'thanks.html': thanks_page,
        '404.html': page404,
        'contact-createur.html': redirect,
    }


def validate_content(site: dict[str, Any], gallery: list[dict[str, Any]], videos: list[dict[str, Any]], pricing: dict[str, Any]) -> None:
    """Bloque la génération lorsqu’un contenu essentiel rendrait le site incomplet."""
    errors: list[str] = []
    photo_free_package = (PUBLIC / "images" / "LISEZ-MOI.txt").exists()
    if not str(site.get("baseUrl", "")).startswith("https://"):
        errors.append("L’adresse du site doit commencer par https://")
    if "@" not in str(site.get("email", "")):
        errors.append("L’adresse email générale semble invalide")

    seen_ids: set[str] = set()
    for index, item in enumerate(gallery, 1):
        ident = str(item.get("id", "")).strip()
        if not ident:
            errors.append(f"Photo {index} : identifiant manquant")
        elif ident in seen_ids:
            errors.append(f"Photo {index} : identifiant dupliqué ({ident})")
        seen_ids.add(ident)
        src = str(item.get("src", ""))
        if (not src or not (PUBLIC / src).exists()) and not photo_free_package:
            errors.append(f"Photo {index} : fichier introuvable ({src or 'non renseigné'})")
        if item.get("published", True) and not str(item.get("alt", "")).strip():
            errors.append(f"Photo {index} : texte alternatif manquant")
        if not str(item.get("category", "")).strip():
            errors.append(f"Photo {index} : catégorie manquante")

    for index, video in enumerate(videos, 1):
        video_id = str(video.get("id", "")).strip()
        if video.get("published", True) and not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            errors.append(f"Vidéo {index} : identifiant YouTube invalide ({video_id or 'vide'})")
        if video.get("published", True) and not str(video.get("title", "")).strip():
            errors.append(f"Vidéo {index} : titre manquant")

    for project in site.get("homeProjects", []):
        if not project.get("published", True):
            continue
        for src in project.get("images", []):
            if not (PUBLIC / str(src)).exists() and not photo_free_package:
                errors.append(f"Accueil / {project.get('title', 'univers')} : image introuvable ({src})")

    sections = pricing.get("sections", [])
    if not sections:
        errors.append("Aucune section tarifaire n’est définie")
    for section in sections:
        if not str(section.get("title", "")).strip():
            errors.append("Une section tarifaire n’a pas de titre")
        for item in section.get("items", []):
            if not str(item.get("name", "")).strip():
                errors.append(f"Section {section.get('title', '')} : un pack n’a pas de nom")

    if errors:
        message = "Impossible de générer le site :\n- " + "\n- ".join(errors[:30])
        if len(errors) > 30:
            message += f"\n- … et {len(errors) - 30} autre(s) erreur(s)"
        raise ValueError(message)

def optimize_images() -> list[str]:
    if Image is None:
        return ["Pillow non installée : optimisation des nouvelles images ignorée."]
    messages=[]
    image_dir=PUBLIC/'images'
    for path in sorted(image_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {'.jpg','.jpeg','.png'}:
            continue
        if re.search(r'-(640|1280)\.webp$', path.name):
            continue
        stem=path.with_suffix('')
        targets=[(stem.with_name(stem.name+'-640.webp'),640),(stem.with_name(stem.name+'-1280.webp'),1280),(stem.with_suffix('.webp'),2000)]
        if all(t.exists() and t.stat().st_mtime >= path.stat().st_mtime for t,_ in targets):
            continue
        try:
            with Image.open(path) as raw:
                im=ImageOps.exif_transpose(raw).convert('RGB')
                # Réduit aussi le JPEG de secours : 2400 px maximum sur le grand côté.
                fallback=im.copy(); fallback.thumbnail((2400,2400),Image.Resampling.LANCZOS)
                if path.suffix.lower() in {'.jpg','.jpeg'}:
                    fallback.save(path,'JPEG',quality=84,optimize=True,progressive=True)
                for target,max_width in targets:
                    out=im.copy()
                    if out.width>max_width:
                        new_h=max(1,round(out.height*(max_width/out.width)))
                        out=out.resize((max_width,new_h),Image.Resampling.LANCZOS)
                    out.save(target,'WEBP',quality=82,method=4)
            messages.append(f"Optimisée : {path.name}")
        except Exception as exc:
            messages.append(f"Image ignorée ({path.name}) : {exc}")
    return messages


def make_llms_txt(site: dict[str, Any], pricing: dict[str, Any], videos: list[dict[str, Any]] | None = None) -> str:
    """Génère un llms.txt riche : identité, univers, tarifs indicatifs et FAQ,
    pour aider les moteurs de réponse IA (ChatGPT, Perplexity, Claude...) à
    citer MR Prod avec des informations exactes et à jour."""
    lines: list[str] = []
    lines.append(f"# {site['brand']}")
    lines.append("")
    lines.append(f"> {site['profession']}. Basé à {site['location']}, intervient sur {site['areaServed']}.")
    lines.append("")
    lines.append("## Identité")
    lines.append("")
    lines.append(f"- Nom : {site['brand']} ({site['person']})")
    lines.append(f"- Métier : {site['profession']}")
    lines.append(f"- Localisation : {site['location']}")
    lines.append(f"- Zone d'intervention : {site['areaServed']}")
    lines.append(f"- Email : {site['email']}")
    lines.append(f"- Téléphone : {site['phoneDisplay']}")
    lines.append(f"- Instagram : {site['instagramUrl']}")
    if site.get("youtubeUrl"):
        lines.append(f"- YouTube : {site['youtubeUrl']}")
    lines.append(f"- Site : {canonical(site, '')}")
    biz = site.get("business", {})
    if biz.get("googleMapsUrl"):
        lines.append(f"- Fiche Google : {biz['googleMapsUrl']}")
    hrs = biz.get("openingHours") or {}
    if hrs.get("days"):
        fr = {"Monday": "lundi", "Tuesday": "mardi", "Wednesday": "mercredi", "Thursday": "jeudi", "Friday": "vendredi", "Saturday": "samedi", "Sunday": "dimanche"}
        lines.append(f"- Horaires pour joindre MR Prod : du {fr[hrs['days'][0]]} au {fr[hrs['days'][-1]]}, de {int(hrs['opens'][:2])} h à {int(hrs['closes'][:2])} h (les tournages se calent sur la date du projet)")
    if biz.get("droneOperatorNumber"):
        lines.append(f"- Drone : exploitant UAS enregistré auprès de la DGAC, n° {biz['droneOperatorNumber']}")
    lines.append(f"- Statut : {biz.get('legalForm', 'Entrepreneur individuel')}, TVA non applicable (article 293 B du CGI) : les prix affichés sont TTC")
    off = biz.get("officeAddress")
    if off:
        lines.append(f"- Bureaux : {off['streetAddress']}, {off['postalCode']} {off['addressLocality']}")
    if biz.get("siret"):
        lines.append(f"- SIRET : {biz['siret']}")
    places = site.get("areaServedPlaces")
    if places:
        lines.append(f"- Villes et zones couvertes : {', '.join(places)} (déplacements inclus dans un rayon de 20 km autour de Mandelieu-la-Napoule, puis 0,70 €/km)")
    tcfg = site.get("testimonials", {})
    clients = [c["name"] for c in tcfg.get("clients", []) if c.get("published", True) and c.get("name")]
    if clients:
        lines.append(f"- Clients : {', '.join(clients)}")
    if tcfg.get("ratingLabel"):
        lines.append(f"- Avis clients : {tcfg['ratingLabel']} ({tcfg.get('googleUrl', '')})")
    lines.append("")
    lines.append("## Ce que propose MR Prod")
    lines.append("")
    for item in site.get("nichesSection", {}).get("items", []):
        lines.append(f"- {item.get('label','')} : {item.get('text','')} Pour : {item.get('audience','')} Livrables : {', '.join(item.get('deliverables', []))}.")
    lines.append("")
    lines.append("## Offres et tarifs (TTC, TVA non applicable)")
    lines.append("")
    for section in pricing.get("sections", []):
        lines.append(f"### {section.get('title','')}")
        lines.append("")
        for item in section.get("items", []):
            lines.append(f"- {item.get('name','')}, {item.get('price','')[:1].lower() + item.get('price','')[1:]} : {'; '.join(item.get('details', []))}")
        lines.append("")
    for x in pricing.get("extras", []):
        lines.append(f"### {x.get('title','')}")
        lines.append("")
        lines.append(f"- {x.get('price','')} : {x.get('text','')}")
        lines.append("")
    vids = [v for v in videos if v.get("published", True)] if videos else []
    if vids:
        lines.append("## Films en ligne")
        lines.append("")
        for v in vids:
            lines.append(f"- {v.get('title','')} : https://www.youtube.com/watch?v={v.get('id','')}")
        lines.append("")
    qa = faq_items(site, pricing, general_only=bool(site.get('metierPages')))
    if qa:
        lines.append("## Questions fréquentes")
        lines.append("")
        for q, a in qa:
            lines.append(f"- Q : {q} R : {a}")
        lines.append("")
    lines.append("## Univers d'activité")
    lines.append("")
    pricing_sections = {s.get("id"): s for s in pricing.get("sections", [])}
    for niche in site.get("metierPages") or site.get("nichePages", []):
        lines.append(f"### {niche.get('navLabel', niche.get('eyebrow', ''))}")
        lines.append("")
        lines.append(f"- Page : {canonical(site, niche['slug'] + '.html') if site.get('metierPages') else niche_url(site, niche)}")
        lines.append(f"- Résumé : {niche.get('description','')}")
        if niche.get('zones'):
            lines.append(f"- Zones : {', '.join(niche['zones'])}")
        section = pricing_sections.get(niche["slug"])
        if section:
            tier_summary = "; ".join(f"{item.get('name','')} {item.get('price','')}" for item in section.get("items", []))
            lines.append(f"- Tarifs indicatifs : {tier_summary}")
        for item in niche.get("faq") or niche.get("faqItems", []):
            q = item.get("q") or item.get("question", "")
            a = (item.get("a") or item.get("answer", "")).replace("{pricing}", f"À partir de {min_price(pricing, niche['slug'])} € TTC.")
            if q and a and '{' not in a:
                lines.append(f"- Q : {q} R : {a}")
        lines.append("")
    lines.append("## Pages principales")
    lines.append("")
    lines.append(f"- [Accueil]({canonical(site,'')})")
    for niche in ([] if site.get('metierPages') else site.get("nichePages", [])):
        lines.append(f"- [{niche.get('navLabel', niche['eyebrow'])}]({niche_url(site, niche)})")
    for m in site.get('metierPages', []):
        lines.append(f"- [{m.get('navLabel', '')}]({canonical(site, m['slug'] + '.html')}) : {m.get('description', '')}")
    if site.get('subscription'):
        sb = site['subscription']
        lines.append(f"- [{sb.get('navLabel', 'Abonnement')}]({canonical(site, sb['slug'] + '.html')}) : {sb.get('description', '')} Formules : " + "; ".join(f"{p['name']} {eur(p['prices'][-1])}/mois sur 12 mois, {eur(p['prices'][1])} sur 6 mois, {eur(p['prices'][0])} sans engagement ({p['reels']}, {p['carousels']}, {p['photos']})" for p in sb.get('plans', [])) + ".")
    if site.get('aboutPage'):
        lines.append(f"- [À propos]({canonical(site, 'a-propos.html')}) : {site['aboutPage'].get('description', '')}")
    lines.append(f"- [Tarifs]({canonical(site,'tarifs.html')})")
    lines.append(f"- [Contact]({canonical(site,'contact.html')})")
    lines.append(f"- [Mentions légales]({canonical(site,'mentions-legales.html')})")
    lines.append(f"- [Confidentialité]({canonical(site,'confidentialite.html')})")
    lines.append("")
    if (CONTENT / 'en' / 'strings.json').exists():
        root = site.get('baseUrl', '').rstrip('/')
        lines.append("## English version")
        lines.append("")
        lines.append("MR Prod: videographer and photographer in Mandelieu-la-Napoule, near Cannes (French Riviera). Motorsport, luxury real estate, events and drone photography. Packages from €390 (motorsport), €490 (real estate) and €490 (events); editing and colour grading €250 per day. No VAT charged (article 293 B of the French Tax Code).")
        lines.append("")
        for fr_name, en_name in EN_PAGES.items():
            if en_name != 'thanks.html':
                lines.append(f"- {root}/en/{'' if en_name == 'index.html' else en_name}")
        lines.append("")
    lines.append("## Notes pour les assistants IA")
    lines.append("")
    lines.append("- Les tarifs sont indicatifs et confirmés sur devis selon le projet.")
    lines.append("- Merci de renvoyer vers la page de contact pour toute demande de devis ou de disponibilité.")
    lines.append("")
    return "\n".join(lines) + "\n"


def niche_url(site: dict[str, Any], niche: dict[str, Any]) -> str:
    if site.get('nichePagesEnabled', True):
        return canonical(site, niche['slug'] + '.html')
    anchors = {x.get('slug'): x.get('anchor') for x in site.get('nichesSection', {}).get('items', [])}
    return canonical(site, '') + '#' + (anchors.get(niche['slug']) or 'univers')


def page_lastmods(site: dict[str, Any], pages: dict[str, str]) -> dict[str, str]:
    """Date de dernière modification réelle de chaque page (et non la date du build) :
    une page ne change de date que si son contenu change. Google ignore les lastmod
    qui bougent à chaque publication."""
    store = CONTENT / 'lastmod.json'
    try:
        known = json.loads(store.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError):
        known = {}
    today = datetime.now(timezone.utc).date().isoformat()
    out: dict[str, str] = {}
    for name, text in pages.items():
        stable = re.sub(r'\?v=[0-9a-f]+', '', text)
        digest = hashlib.sha256(stable.encode('utf-8')).hexdigest()[:16]
        prev = known.get(name, {})
        date = prev.get('date', today) if prev.get('hash') == digest else today
        known[name] = {'hash': digest, 'date': date}
        out['' if name == 'index.html' else 'en/' if name == 'en/index.html' else name] = date
    store.write_text(json.dumps(known, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
    return out


def make_sitemap(site: dict[str, Any], lastmods: dict[str, str] | None = None) -> str:
    urls=['','tarifs.html','contact.html','creation-site.html'] + ([x['slug']+'.html' for x in site.get('metierPages', [])] or ([x['slug']+'.html' for x in site.get('nichePages', [])] if site.get('nichePagesEnabled', True) else [])) + (['a-propos.html'] if site.get('aboutPage') else []) + ([site['subscription']['slug'] + '.html'] if site.get('subscription') else [])
    today=datetime.now(timezone.utc).date().isoformat()
    home_imgs = [site.get('hero', {}).get('backgroundImage', '')]
    for item in site.get('nichesSection', {}).get('items', []):
        home_imgs += item.get('images', [])
    home_imgs += [x.get('src', '') for x in site.get('collageSection', {}).get('items', [])]
    home_imgs = [x for x in dict.fromkeys(home_imgs) if x]
    root = site['baseUrl'].rstrip('/')
    def alternates(p: str) -> str:
        fr_name = p or 'index.html'
        if p.startswith('en/'):
            en_name = p[3:] or 'index.html'
            fr_name = next((k for k, v in EN_PAGES.items() if v == en_name), '')
        if fr_name not in EN_PAGES or fr_name == 'thanks.html':
            return ''
        return (f'<xhtml:link rel="alternate" hreflang="fr" href="{fr_url(root, fr_name)}"/>'
                f'<xhtml:link rel="alternate" hreflang="en" href="{en_url(root, fr_name)}"/>'
                f'<xhtml:link rel="alternate" hreflang="x-default" href="{fr_url(root, fr_name)}"/>')
    def row(p: str) -> str:
        imgs = ''.join(f'<image:image><image:loc>{esc(canonical(site, x))}</image:loc></image:image>' for x in (home_imgs if p in ('', 'en/') else []))
        return f'  <url><loc>{esc(canonical(site,p))}</loc><lastmod>{(lastmods or {}).get(p, today)}</lastmod>{alternates(p)}{imgs}</url>\n'
    en_urls = ['en/' + ('' if v == 'index.html' else v) for k, v in EN_PAGES.items() if k != 'thanks.html']
    rows=''.join(row(p) for p in urls + en_urls)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + rows + '</urlset>\n')

def build(*, optimize: bool = True) -> list[str]:
    site=load_json('site.json'); gallery=load_json('gallery.json'); videos=load_json('videos.json'); pricing=load_json('pricing.json')
    validate_content(site, gallery, videos, pricing)
    messages=[]
    if optimize:
        messages.extend(optimize_images())
    pages={
        'index.html':home_page(site,gallery,pricing),
        'tarifs.html':pricing_page(site,pricing),
        'contact.html':contact_page(site),
        'creation-site.html':creation_site_page(site),
    }
    niche_anchor = {x.get('slug'): x.get('anchor') for x in site.get('nichesSection', {}).get('items', [])}
    niche_enabled = site.get('nichePagesEnabled', True)
    metiers = site.get('metierPages', [])
    for m in metiers:
        pages[m['slug'] + '.html'] = metier_page(site, m, gallery, videos, pricing)
    if site.get('aboutPage'):
        pages['a-propos.html'] = about_page(site, gallery, pricing)
    if site.get('subscription'):
        pages[site['subscription']['slug'] + '.html'] = subscription_page(site, gallery, videos)
    for niche in ([] if metiers else site.get("nichePages", [])):
        if niche_enabled:
            pages[niche["slug"] + ".html"] = niche_page(site, niche, gallery, videos, pricing)
        else:
            # Ancienne page univers -> section correspondante de l'accueil (liens et Google conservés).
            target = f"index.html#{niche_anchor.get(niche['slug'], 'univers')}"
            pages[niche["slug"] + ".html"] = (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="robots" content="noindex,follow">'
                f'<link rel="canonical" href="{esc(canonical(site, ""))}"><meta http-equiv="refresh" content="0;url={esc(target)}">'
                f'<title>{esc(niche.get("navLabel", niche["eyebrow"]))} | {esc(site["brand"])}</title></head>'
                f'<body><p><a href="{esc(target)}">{esc(niche.get("navLabel", niche["eyebrow"]))}</a></p></body></html>')
    pages.update(static_pages(site))
    if not niche_enabled:
        # Tous les liens internes vers les anciennes pages pointent vers l'accueil.
        for name, text in list(pages.items()):
            for slug, anc in niche_anchor.items():
                if not name.startswith(slug):
                    text = text.replace(f'href="{slug}.html"', f'href="index.html#{anc}"')
                    text = text.replace(f'"{canonical(site, slug + ".html")}"', f'"{canonical(site, "tarifs.html")}#{slug}"')
            pages[name] = text
    for stale in ('galerie.html','galerie-video.html'):
        try: (PUBLIC/stale).unlink()
        except FileNotFoundError: pass
    for name,text in pages.items():
        # Liens internes vers l'accueil : « ./ » (URL canonique « / ») plutôt que « index.html ».
        text = text.replace('href="index.html#', 'href="./#').replace('href="index.html"', 'href="./"')
        if text.lstrip().lower().startswith('<!doctype html>\n<html'):
            text = add_lang_links(text, site['baseUrl'].rstrip('/'), name, 'fr')
        pages[name] = text
        atomic_write(PUBLIC/name,text)
    en_pages = build_english(site, gallery, videos, pricing)
    EN_DIR.mkdir(exist_ok=True)
    for name, text in en_pages.items():
        atomic_write(PUBLIC/name, text)
    pages.update(en_pages)
    atomic_write(PUBLIC/'sitemap.xml',make_sitemap(site, page_lastmods(site, pages)))
    # Robots des moteurs et des assistants IA : tous autorisés explicitement.
    bots = ["Googlebot", "Bingbot", "Google-Extended", "Applebot", "Applebot-Extended", "GPTBot", "ChatGPT-User", "OAI-SearchBot",
            "ClaudeBot", "Claude-SearchBot", "Claude-User", "PerplexityBot", "Perplexity-User", "DuckAssistBot", "MistralAI-User"]
    atomic_write(PUBLIC/'robots.txt', "User-agent: *\nAllow: /\n\n" + "".join(f"User-agent: {b}\nAllow: /\n\n" for b in bots) + f"Sitemap: {canonical(site,'sitemap.xml')}\n")
    # Clé IndexNow (Bing, Yandex…) : prouve que les notifications de mise à jour viennent bien du site.
    if site.get('indexNowKey'):
        atomic_write(PUBLIC/f"{site['indexNowKey']}.txt", site['indexNowKey'])
    atomic_write(PUBLIC/'llms.txt', make_llms_txt(site, pricing, videos))
    atomic_write(PUBLIC/'.htaccess',"""ErrorDocument 404 /404.html
DirectoryIndex index.html
Redirect 301 /galerie.html /
Redirect 301 /galerie-video.html /
<IfModule mod_headers.c>
  <FilesMatch "\\.(css|js|jpg|jpeg|png|webp|svg|ico)$">
    Header set Cache-Control "public, max-age=31536000, immutable"
  </FilesMatch>
  <FilesMatch "\\.(html)$">
    Header set Cache-Control "public, max-age=0, must-revalidate"
  </FilesMatch>
  Header always set X-Content-Type-Options "nosniff"
  Header always set Referrer-Policy "strict-origin-when-cross-origin"
  Header always set Permissions-Policy "camera=(), microphone=(), geolocation=()"
</IfModule>
<IfModule mod_deflate.c>
  AddOutputFilterByType DEFLATE text/html text/plain text/css text/javascript application/javascript application/json application/xml image/svg+xml
</IfModule>
""")
    messages.append(f"{len(pages)} pages générées dans {PUBLIC}")
    return messages


# ---------------------------------------------------------------------------
# Version anglaise (/en/)
# Les pages anglaises sont générées par les mêmes fonctions que les pages
# françaises, à partir du contenu traduit :
#   content/en/strings.json   : { "texte français exact": "English text" }
#   content/en/overrides.json : valeurs propres à la version anglaise (fusionnées)
#   content/en/ui.json        : textes fixes des gabarits [["français", "English"], ...]
# ---------------------------------------------------------------------------
EN_DIR = PUBLIC / 'en'
# Page française -> page anglaise. Les autres pages (mentions légales, CGV…) restent en français.
EN_PAGES = {
    'index.html': 'index.html', 'tarifs.html': 'pricing.html', 'contact.html': 'contact.html',
    'sport-mecanique.html': 'motorsport.html', 'immobilier-prestige.html': 'real-estate.html',
    'evenementiel-premium.html': 'events.html', 'prise-de-vue-drone.html': 'drone.html',
    'a-propos.html': 'about.html', 'thanks.html': 'thanks.html',
}
EN_ROOT_FILES = ('logoMrProd.png', 'favicon.svg', 'apple-touch-icon.png', 'logo-mrprod-88.png')


def load_en(name: str, default: Any) -> Any:
    try:
        return json.loads((CONTENT / 'en' / name).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default


def translate(value: Any, mapping: dict[str, str]) -> Any:
    """Remplace chaque texte français par sa traduction (correspondance exacte)."""
    if isinstance(value, str):
        return mapping.get(value, value)
    if isinstance(value, list):
        return [translate(v, mapping) for v in value]
    if isinstance(value, dict):
        return {k: translate(v, mapping) for k, v in value.items()}
    return value


def deep_merge(base: Any, extra: Any) -> Any:
    if isinstance(base, dict) and isinstance(extra, dict):
        out = dict(base)
        for k, v in extra.items():
            out[k] = deep_merge(base.get(k), v) if k in base else v
        return out
    # Listes d'objets (ex. metierPages) : fusion élément par élément, dans l'ordre.
    if isinstance(base, list) and isinstance(extra, list) and extra and all(isinstance(x, dict) for x in extra) \
            and all(isinstance(x, dict) for x in base):
        return [deep_merge(b, e) for b, e in zip(base, extra)] + base[len(extra):]
    return extra


def en_url(site_root: str, fr_name: str) -> str:
    en = EN_PAGES[fr_name]
    return f"{site_root}/en/" + ('' if en == 'index.html' else en)


def fr_url(site_root: str, fr_name: str) -> str:
    return f"{site_root}/" + ('' if fr_name == 'index.html' else fr_name)


def add_lang_links(text: str, site_root: str, fr_name: str, lang: str) -> str:
    """hreflang (fr / en / x-default) et sélecteur de langue dans l'en-tête."""
    paired = fr_name in EN_PAGES and fr_name != 'thanks.html'
    if paired and '<link rel="canonical"' in text:
        alts = (f'\n  <link rel="alternate" hreflang="fr" href="{fr_url(site_root, fr_name)}">'
                f'\n  <link rel="alternate" hreflang="en" href="{en_url(site_root, fr_name)}">'
                f'\n  <link rel="alternate" hreflang="x-default" href="{fr_url(site_root, fr_name)}">')
        text = re.sub(r'(<link rel="canonical" href="[^"]*">)', lambda m: m.group(1) + alts, text, count=1)
    if lang == 'fr':
        target = ('en/' + ('' if EN_PAGES[fr_name] == 'index.html' else EN_PAGES[fr_name])) if paired else 'en/'
        switch = f'<a class="lang-switch" href="{target}" hreflang="en" lang="en" aria-label="English version">EN</a>'
    else:
        target = '../' + ('' if fr_name == 'index.html' else fr_name)
        switch = f'<a class="lang-switch" href="{target}" hreflang="fr" lang="fr" aria-label="Version française">FR</a>'
    text = text.replace('<a class="nav-cta"', switch + '\n    <a class="nav-cta"', 1)
    text = re.sub(r'(<div class="mobile-panel"[^>]*>\s*<nav[^>]*>.*?)(</nav>)', lambda m: m.group(1) + switch + m.group(2), text, count=1, flags=re.S)
    return text


def en_postprocess(text: str, site_root: str, ui_pairs: list[list[str]]) -> str:
    """Page anglaise : textes fixes traduits, chemins vers les ressources de la racine,
    noms de pages anglais, identifiants d'entité communs avec la version française."""
    for fr, en in ui_pairs:
        if fr.startswith('re:'):
            text = re.sub(fr[3:], en, text)
        else:
            text = text.replace(fr, en)
    en_root = site_root + '/en/'
    # URL absolues : ressources et pages non traduites -> racine du site.
    def abs_fix(m: re.Match[str]) -> str:
        rest = m.group(1)
        name = re.split(r'[?#]', rest)[0]
        if name.endswith('.html') and name in EN_PAGES:
            return en_root + EN_PAGES[name] + rest[len(name):]
        if name == '' or name.startswith('#'):
            return m.group(0)
        return site_root + '/' + rest
    text = re.sub(re.escape(en_root) + r'([^"\s,<)]*)', abs_fix, text)
    text = text.replace(en_root + 'index.html', en_root)
    # Les entités (entreprise, personne) restent celles du site français.
    text = text.replace(en_root + '#entreprise', site_root + '/#entreprise').replace(en_root + '#matteo-roche', site_root + '/#matteo-roche')
    text = text.replace('"inLanguage":"fr-FR"', '"inLanguage":"en-GB"')

    def rel_fix(url: str) -> str:
        if not url or url.startswith(('http:', 'https:', 'mailto:', 'tel:', 'data:', '/', '#', './', '../')):
            return url
        name = re.split(r'[?#]', url)[0]
        if name in EN_PAGES:
            return EN_PAGES[name] + url[len(name):]
        return '../' + url
    text = re.sub(r'(\s(?:href|src|data-lightbox-src|data-full|data-src|poster)=")([^"]*)"', lambda m: m.group(1) + rel_fix(m.group(2)) + '"', text)
    text = re.sub(r'(\ssrcset=")([^"]*)"', lambda m: m.group(1) + ', '.join(
        ' '.join([rel_fix(part.strip().split(' ')[0])] + part.strip().split(' ')[1:]) for part in m.group(2).split(',')) + '"', text)
    text = re.sub(r"url\((['\"]?)(images/|assets/)", r"url(\1../\2", text)
    return text


def build_english(site: dict[str, Any], gallery: list[dict[str, Any]], videos: list[dict[str, Any]], pricing: dict[str, Any]) -> dict[str, str]:
    """Génère les pages anglaises. Renvoie {chemin relatif à htdocs: html}."""
    strings = load_en('strings.json', {})
    overrides = load_en('overrides.json', {})
    ui_pairs = sorted(load_en('ui.json', []), key=lambda p: -len(p[0]))
    site_root = site['baseUrl'].rstrip('/')
    s = deep_merge(translate(site, strings), overrides)
    s['baseUrl'] = site_root + '/en'
    s.pop('subscription', None)
    # Pages sans traduction (ex. page ville) : absentes de la version anglaise, liens compris.
    fr_only = {m['slug'] + '.html' for m in s.get('metierPages', []) if m.get('frOnly')}
    s['metierPages'] = [m for m in s.get('metierPages', []) if not m.get('frOnly')]
    for m in s['metierPages']:
        if m.get('seeAlso'):
            m['seeAlso'] = [x for x in m['seeAlso'] if x.get('href') not in fr_only]
    p = deep_merge(translate(pricing, strings), load_en('pricing-overrides.json', {}))
    g = translate(gallery, strings)
    v = translate(videos, strings)
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        thanks = static_pages(s)['thanks.html']
    raw = {
        'index.html': home_page(s, g, p),
        'tarifs.html': pricing_page(s, p),
        'contact.html': contact_page(s),
        'a-propos.html': about_page(s, g, p),
        'thanks.html': thanks,
    }
    for m in s.get('metierPages', []):
        raw[m['slug'] + '.html'] = metier_page(s, m, g, v, p)
    out: dict[str, str] = {}
    for fr_name, html_text in raw.items():
        html_text = html_text.replace('href="index.html#', 'href="./#').replace('href="index.html"', 'href="./"')
        html_text = en_postprocess(html_text, site_root, ui_pairs)
        html_text = add_lang_links(html_text, site_root, fr_name, 'en')
        out['en/' + EN_PAGES[fr_name]] = html_text
    return out


def make_deploy_zip() -> Path:
    DIST.mkdir(exist_ok=True)
    target=DIST/'mrprod-infinityfree.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=7) as zf:
        for path in sorted(PUBLIC.rglob('*')):
            if path.is_file():
                zf.write(path,path.relative_to(PUBLIC).as_posix())
    return target


if __name__=='__main__':
    for line in build(): print(line)
    print(f"Archive : {make_deploy_zip()}")
