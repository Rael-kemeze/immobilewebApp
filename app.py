"""Point d'entree Vercel : expose l'objet Flask `app`."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("FLET_APP_STORAGE_DATA", "/tmp")      # seul dossier inscriptible sur Vercel

from webapp.app import app  # noqa: E402,F401
