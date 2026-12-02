#!/usr/bin/env python3
"""Back-office local MR Prod.

Le serveur écoute uniquement sur 127.0.0.1. Il ne doit pas être envoyé sur
InfinityFree : seul le contenu de htdocs/ est destiné à l'hébergement.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import threading
import time
import urllib.parse

# Le module mimetypes de Python ne connaît pas toujours .webp/.avif selon la
# version installée : sans ça, ces fichiers étaient servis en
# "application/octet-stream" et certains navigateurs refusaient de les
# afficher comme des images (page blanche/noire dans la prévisualisation).
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("image/svg+xml", ".svg")
import webbrowser
import zipfile
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import build_site

ROOT = Path(__file__).resolve().parent
ADMIN = ROOT / "admin"
CONTENT = ROOT / "content"
PUBLIC = ROOT / "htdocs"
BACKUPS = ROOT / "backups"
TOKEN = secrets.token_urlsafe(24)
MAX_BODY = 50 * 1024 * 1024

try:
    from PIL import Image, ImageOps
except Exception:
    Image = None
    ImageOps = None


def atomic_json(path: Path, value: Any) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def backup_content(reason: str = "auto") -> Path:
    BACKUPS.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUPS / f"contenu-{stamp}-{reason}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in CONTENT.glob("*.json"):
            zf.write(path, path.name)
    # Garde les 30 sauvegardes les plus récentes.
    old = sorted(BACKUPS.glob("contenu-*.zip"), reverse=True)[30:]
    for path in old:
        path.unlink(missing_ok=True)
    return target


def slug_filename(filename: str) -> str:
    stem = Path(filename).stem.lower()
    stem = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "photo"
    stem = stem[:70]
    candidate = stem
    i = 2
    while any((PUBLIC / "images" / f"{candidate}{ext}").exists() for ext in (".jpg", ".png", ".webp")):
        candidate = f"{stem}-{i}"
        i += 1
    return candidate


def save_uploaded_image(filename: str, encoded: str) -> dict[str, Any]:
    if Image is None:
        raise RuntimeError("Pillow n'est pas installée. Lancez : python -m pip install Pillow")
    if "," in encoded and encoded.startswith("data:"):
        encoded = encoded.split(",", 1)[1]
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Fichier image invalide") from exc
    if len(raw) > 30 * 1024 * 1024:
        raise ValueError("L'image dépasse 30 Mo")

    from io import BytesIO
    with Image.open(BytesIO(raw)) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
        image.thumbnail((2600, 2600), Image.Resampling.LANCZOS)
        stem = slug_filename(filename)
        image_dir = PUBLIC / "images"
        image_dir.mkdir(exist_ok=True)
        jpg = image_dir / f"{stem}.jpg"
        image.save(jpg, "JPEG", quality=86, optimize=True, progressive=True)
        width, height = image.size
        for suffix, max_width, quality in (("-640.webp", 640, 78), ("-1280.webp", 1280, 80), (".webp", 2000, 82)):
            variant = image.copy()
            if variant.width > max_width:
                variant.thumbnail((max_width, 10000), Image.Resampling.LANCZOS)
            variant.save(image_dir / f"{stem}{suffix}", "WEBP", quality=quality, method=3)
    return {"id": stem, "src": f"images/{stem}.jpg", "width": width, "height": height}


def remove_image_files(src: str) -> None:
    path = (PUBLIC / src).resolve()
    image_root = (PUBLIC / "images").resolve()
    if image_root not in path.parents:
        raise ValueError("Chemin d'image refusé")
    stem = path.with_suffix("")
    for candidate in (path, stem.with_name(stem.name + "-640.webp"), stem.with_name(stem.name + "-1280.webp"), stem.with_suffix(".webp")):
        candidate.unlink(missing_ok=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "MRProdAdmin/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def send_json(self, value: Any, status: int = 200) -> None:
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_file(self, path: Path, *, download_name: str | None = None) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200)
        self.security_headers()
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        if download_name:
            self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
        self.end_headers()
        self.wfile.write(data)

    def valid_token(self) -> bool:
        supplied = self.headers.get("X-MRPROD-Token", "")
        return secrets.compare_digest(supplied, TOKEN)

    def parse_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            raise ValueError("Taille de requête invalide")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/":
            text = (ADMIN / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
            data = text.encode("utf-8")
            self.send_response(200); self.security_headers(); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            return
        if path in {"/admin.css", "/admin.js"}:
            self.send_file(ADMIN / path.lstrip("/")); return
        if path == "/api/data":
            self.send_json({
                "site": json.loads((CONTENT / "site.json").read_text(encoding="utf-8")),
                "gallery": json.loads((CONTENT / "gallery.json").read_text(encoding="utf-8")),
                "videos": json.loads((CONTENT / "videos.json").read_text(encoding="utf-8")),
                "pricing": json.loads((CONTENT / "pricing.json").read_text(encoding="utf-8")),
                "pillow": Image is not None,
            }); return
        if path == "/api/status":
            self.send_json({"ok": True, "pillow": Image is not None, "root": str(ROOT)}); return
        if path == "/api/download":
            token = query.get("token", [""])[0]
            if not secrets.compare_digest(token, TOKEN): self.send_error(403); return
            build_site.build(optimize=False)
            target = build_site.make_deploy_zip()
            self.send_file(target, download_name="mrprod-infinityfree.zip"); return
        if path.startswith("/preview/"):
            rel = urllib.parse.unquote(path[len("/preview/"):]) or "index.html"
            target = (PUBLIC / rel).resolve()
            if PUBLIC.resolve() not in target.parents and target != PUBLIC.resolve(): self.send_error(403); return
            if target.is_dir(): target = target / "index.html"
            self.send_file(target); return
        self.send_error(404)

    def do_POST(self) -> None:
        if not self.valid_token():
            self.send_json({"ok": False, "error": "Jeton de sécurité invalide"}, 403); return
        try:
            payload = self.parse_json_body()
            if self.path == "/api/save":
                required = {"site": dict, "gallery": list, "videos": list, "pricing": dict}
                for key, kind in required.items():
                    if key not in payload or not isinstance(payload[key], kind):
                        raise ValueError(f"Données invalides : {key}")
                backup = backup_content("save")
                for key in required:
                    atomic_json(CONTENT / ({"site":"site.json","gallery":"gallery.json","videos":"videos.json","pricing":"pricing.json"}[key]), payload[key])
                self.send_json({"ok": True, "message": "Contenu enregistré", "backup": backup.name}); return
            if self.path == "/api/build":
                messages = build_site.build(optimize=True)
                self.send_json({"ok": True, "message": "Site généré", "details": messages}); return
            if self.path == "/api/upload":
                info = save_uploaded_image(str(payload.get("filename", "photo.jpg")), str(payload.get("data", "")))
                self.send_json({"ok": True, "image": info}); return
            if self.path == "/api/delete-image":
                src = str(payload.get("src", ""))
                remove_image_files(src)
                self.send_json({"ok": True, "message": "Fichier supprimé"}); return
            if self.path == "/api/backup":
                backup = backup_content("manual")
                self.send_json({"ok": True, "message": "Sauvegarde créée", "backup": backup.name}); return
            self.send_json({"ok": False, "error": "Route inconnue"}, 404)
        except Exception as exc:
            self.send_json({"ok": False, "error": str(exc)}, 400)


def free_port(start: int = 8765) -> int:
    for port in range(start, start + 50):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("Aucun port local disponible")


def main() -> None:
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print("\nMR Prod — éditeur local")
    print(f"Ouverture : {url}")
    print("Laissez cette fenêtre ouverte. Ctrl+C pour arrêter.\n")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt de l'éditeur.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
