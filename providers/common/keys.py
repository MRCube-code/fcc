"""Several API keys for one provider: `KEY=a,b,c` rotates when one is rate limited."""

import re


def split_keys(value: str) -> list[str]:
    """Keys from a comma/space/newline separated string, without blanks or repeats."""
    return list(dict.fromkeys(k for k in re.split(r"[,\s]+", value or "") if k))
