"""The real app with fake market data and no LLM, for the browser end-to-end tests.

Run from the repo root after `npm run build`:  python backend/tests/e2e_server.py 8020
"""

import os
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
os.environ.pop("GROQ_API_KEY", None)
os.environ.setdefault("ANALYZE_PER_MINUTE", "1000")
os.environ.setdefault("WRITES_PER_MINUTE", "1000")

import uvicorn  # noqa: E402
from conftest import PAGES, fake_research  # noqa: E402

from app import data, llm, main  # noqa: E402

data.research = fake_research
data.search_news = lambda *a, **k: []
data.page_text = lambda url: (200, PAGES[url]) if url in PAGES else (404, "")
llm.available = lambda: False

if __name__ == "__main__":
    uvicorn.run(main.app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8020, log_level="warning")
