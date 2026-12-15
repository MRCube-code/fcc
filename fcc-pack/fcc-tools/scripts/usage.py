#!/usr/bin/env python3
"""Print today's usage from the gateway as a table. Works with Python 3.9 or newer."""

import json
import os
import urllib.request


def short(count):
    if count >= 1_000_000:
        return "%.1fM" % (count / 1_000_000)
    if count >= 1000:
        return "%.1fk" % (count / 1000)
    return str(int(count))


def main():
    base = os.environ.get("ANTHROPIC_BASE_URL", "http://127.0.0.1:8082").rstrip("/")
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "").partition(":")[0]
    request = urllib.request.Request(base + "/fcc/usage")
    request.add_header("x-api-key", token)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            usage = json.load(response)
    except OSError as error:
        print("Gateway not reachable or token refused: {}".format(error))
        return
    print("Usage today (UTC day {}, this gateway only)".format(usage.get("day")))
    models = usage.get("models") or {}
    if not models:
        print("No requests yet.")
        return
    print("%-52s %5s %4s %8s  %s" % ("model", "req", "err", "tokens", "left"))
    for name, row in models.items():
        left = []
        if "requests_left" in row:
            left.append("{} req".format(row["requests_left"]))
        if "tokens_per_minute_left" in row:
            left.append("{} tok/min".format(short(row["tokens_per_minute_left"])))
        print(
            "%-52s %5d %4d %8s  %s"
            % (
                name[:52],
                row["requests"],
                row["errors"],
                short(row["tokens"]),
                ", ".join(left),
            )
        )
    for name, row in (usage.get("providers") or {}).items():
        if "requests_left" in row:
            print(
                "{}: {} requests left today (shared by all its models)".format(
                    name, row["requests_left"]
                )
            )


main()
