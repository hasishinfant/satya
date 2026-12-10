"""In-memory state for one server process (resets on restart; paper trading only)."""
FEED: list[dict] = []                    # judge/user-submitted feed items
RUNS: dict[str, list[dict]] = {}         # ticker -> history of runs (latest last)
PORTFOLIO_INPUTS: dict[str, dict] = {}   # ticker -> inputs for the risk manager
DEBATE_CACHE: dict[str, dict] = {}       # ticker -> last debate/judgement keyed by evidence fingerprint

MAX_FEED_ITEMS = 200
MAX_HISTORY_PER_TICKER = 50
