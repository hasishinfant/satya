"""Per-process caches. Nothing here is required for correctness: on serverless each instance has its
own copy, and the browser carries the feed and run history (see pipeline.sign_memo)."""
DEBATE_CACHE: dict[str, dict] = {}       # ticker -> last debate/judgement keyed by evidence fingerprint
