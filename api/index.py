"""Vercel entry point: serves the FastAPI app from backend/ as one Python function."""

import os
import sys

# Only /tmp is writable on Vercel; yfinance keeps its timezone cache under XDG_CACHE_HOME.
os.environ.setdefault("XDG_CACHE_HOME", "/tmp")  # noqa: S108
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.main import app  # noqa: E402

__all__ = ["app"]
