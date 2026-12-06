"""Vercel serverless entry point: exposes the Flask WSGI app as `app`.

vercel.json rewrites /api/* here; Flask still sees the original path
(/api/customers, ...). Static files in client/ are served by Vercel's CDN.
Local development keeps using `python run.py`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server.app import create_app  # noqa: E402

app = create_app()
