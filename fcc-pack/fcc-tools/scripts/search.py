#!/usr/bin/env python3
"""Search the web with DuckDuckGo through the `ddgs` package (no key, no account).

Usage: search.py "query" [max_results]
Install once: pip install -U ddgs   (inside Debian: pip install --break-system-packages ddgs)
"""

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from webtools import BANNER  # noqa: E402


def format_results(results):
    lines = []
    for number, item in enumerate(results, 1):
        title = (item.get("title") or "").strip()
        link = item.get("href") or item.get("url") or ""
        body = (item.get("body") or "").strip()
        lines.append("{}. {}\n   {}\n   {}".format(number, title, link, body))
    return "\n".join(lines)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    query = argv[1]
    count = int(argv[2]) if len(argv) > 2 and argv[2].isdigit() else 5
    try:
        ddgs = importlib.import_module("ddgs")
    except ImportError:
        print("ddgs is not installed. Run: pip install --break-system-packages ddgs")
        return 1
    try:
        results = list(ddgs.DDGS().text(query, max_results=min(count, 10)))
    except Exception as exc:  # the library raises its own error types
        print(
            "search failed: {} (rate limits are common; wait a minute or use read.py on a known URL)".format(
                exc
            )
        )
        return 1
    if not results:
        print("no results")
        return 0
    print(BANNER)
    print(format_results(results))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
