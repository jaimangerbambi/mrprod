#!/bin/sh
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  python3 admin_server.py
elif command -v python >/dev/null 2>&1; then
  python admin_server.py
else
  echo "Python 3 n'est pas installé. Installez-le depuis python.org puis relancez ce fichier."
  read -r -p "Appuyez sur Entrée pour fermer."
fi
