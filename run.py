"""Start the Mol Lhanout server: `python run.py` (reads settings from .env).

Uses Waitress, a production WSGI server. Flask's built-in development server
(and its debugger, which allows remote code execution) is never used here.
"""
import logging

from waitress import serve

from server.app import create_app
from server.config import Config

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = Config.from_env()
    app = create_app(config)
    print(f"Mol Lhanout on http://{config.host}:{config.port}")
    serve(app, host=config.host, port=config.port, ident="", threads=4)
