"""Several API keys for one provider: `KEY=a,b,c` rotates when one is rate limited."""

import re


def split_keys(value: str) -> list[str]:
    """Keys from a comma/space/newline separated string, without blanks or repeats."""
    return list(dict.fromkeys(k for k in re.split(r"[,\s]+", value or "") if k))


def has_credentials(provider_type: str, settings) -> bool:
    """Whether a provider is configured enough to be created at all."""
    if provider_type == "cloudflare":
        needed = ("cloudflare_api_token", "cloudflare_account_id")
    elif provider_type == "custom":
        needed = ("custom_base_url",)
    elif provider_type == "open_router":
        needed = ("open_router_api_key",)
    elif provider_type in ("lmstudio", "ollama"):
        needed = ()
    else:
        needed = (f"{provider_type}_api_key",)
    return all(str(getattr(settings, name, "-")).strip() for name in needed)


def drop_keyless(models: list[str], requested: int, settings) -> tuple[list[str], int]:
    """Leave out models whose provider has no key, and recount the requested ones.

    If none of the requested models (the first `requested`) can be used, nothing is
    dropped, so the caller still reports the missing key instead of quietly answering
    with a model that was not asked for.
    """
    usable = [has_credentials(m.split("/", 1)[0], settings) for m in models]
    asked = sum(usable[:requested])
    if not asked:
        return models, requested
    return [m for m, ok in zip(models, usable, strict=True) if ok], asked
