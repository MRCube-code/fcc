#!/usr/bin/env python3
"""Read a web page as plain text through Jina Reader (https://r.jina.ai/<url>).

Usage: read.py URL [max_chars]
Optional: JINA_API_KEY in the environment raises Jina's rate limit (keyless is 20/min).
The URL is sent to Jina, so private, local and credential-carrying URLs are refused.
"""

import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from webtools import BANNER, MAX_CHARS, check_url, clip  # noqa: E402


def fetch(url, key=None, timeout=45):
    request = urllib.request.Request(
        "https://r.jina.ai/" + url,
        headers={"Accept": "text/plain", "User-Agent": "fcc-tools/1"},
    )
    if key:
        request.add_header("Authorization", "Bearer " + key)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    url = argv[1]
    limit = int(argv[2]) if len(argv) > 2 and argv[2].isdigit() else MAX_CHARS
    problem = check_url(url)
    if problem:
        print("refused: " + problem)
        return 1
    try:
        text = fetch(url, os.environ.get("JINA_API_KEY"))
    except urllib.error.HTTPError as exc:
        print(
            "read failed: HTTP {} (429 means the rate limit was hit; wait a minute)".format(
                exc.code
            )
        )
        return 1
    except (urllib.error.URLError, OSError) as exc:
        print("read failed: {}".format(exc))
        return 1
    print(BANNER)
    print(clip(text, limit))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
