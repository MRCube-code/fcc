#!/usr/bin/env python3
"""Build a deliberate colour palette and type scale, with WCAG contrast checked.

    python3 palette.py --seed "#2f6fed" [--mode dark|light] [--json]
    python3 palette.py --hue 28 --mode light
    python3 palette.py --check "#222" "#f5f5f5"          # contrast ratio of two colours
    python3 palette.py --scale 1.25 --base 16            # modular type scale

Neutrals are tinted with the accent hue (a flat grey next to a saturated accent looks generic),
text/background contrast is at least 7:1, muted text at least 4.5:1, accent at least 3:1 on the
background, and the text colour on top of the accent is picked by contrast.
Python 3.9 or newer, standard library only.
"""

import colorsys
import json
import math
import re
import sys


def parse_hex(value):
    text = value.strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", text):
        text = "".join(c * 2 for c in text)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", text):
        raise ValueError("not a hex colour: {!r}".format(value))
    return tuple(int(text[i : i + 2], 16) / 255 for i in (0, 2, 4))


def to_hex(rgb):
    return "#" + "".join("{:02x}".format(round(max(0, min(1, c)) * 255)) for c in rgb)


def luminance(rgb):
    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def hsl(h, s, l):  # noqa: E741
    return colorsys.hls_to_rgb(h % 1.0, max(0, min(1, l)), max(0, min(1, s)))


def push_until(h, s, l, background, minimum, direction):  # noqa: E741
    """Move lightness in `direction` (+1 lighter, -1 darker) until the contrast is enough."""
    for _ in range(100):
        rgb = hsl(h, s, l)
        if contrast(rgb, background) >= minimum:
            return rgb
        l += 0.01 * direction  # noqa: E741
        if not 0 <= l <= 1:
            break
    return (1.0, 1.0, 1.0) if direction > 0 else (0.0, 0.0, 0.0)


def build(seed_rgb, mode):
    h, l, s = colorsys.rgb_to_hls(*seed_rgb)
    dark = mode == "dark"
    tint = 0.06
    bg = hsl(h, tint, 0.08 if dark else 0.975)
    surface = hsl(h, tint, 0.12 if dark else 0.94)
    border = hsl(h, tint * 1.2, 0.22 if dark else 0.84)
    direction = 1 if dark else -1
    text = push_until(h, 0.10, 0.9 if dark else 0.12, bg, 7.0, direction)
    muted = push_until(h, 0.08, 0.62 if dark else 0.40, bg, 4.5, direction)
    accent = push_until(h, max(s, 0.45), l if 0.25 < l < 0.75 else 0.5, bg, 3.0, direction)
    on_accent = max(
        ((1.0, 1.0, 1.0), (0.04, 0.04, 0.06)), key=lambda color: contrast(color, accent)
    )
    tokens = {
        "bg": bg,
        "surface": surface,
        "border": border,
        "text": text,
        "muted": muted,
        "accent": accent,
        "on-accent": on_accent,
    }
    notes = []
    if dark and s > 0.9 and l > 0.5:
        notes.append(
            "neon accent on near-black is a very common default; consider a calmer accent or a light theme"
        )
    return {
        "mode": mode,
        "tokens": {name: to_hex(value) for name, value in tokens.items()},
        "contrast": {
            "text/bg": round(contrast(text, bg), 2),
            "muted/bg": round(contrast(muted, bg), 2),
            "accent/bg": round(contrast(accent, bg), 2),
            "on-accent/accent": round(contrast(on_accent, accent), 2),
        },
        "notes": notes,
    }


def type_scale(base, ratio, steps=(-2, -1, 0, 1, 2, 3, 4, 5)):
    names = {-2: "xs", -1: "sm", 0: "base", 1: "lg", 2: "xl", 3: "2xl", 4: "3xl", 5: "4xl"}
    return {names[i]: round(base * ratio**i, 2) for i in steps}


def css(result, scale=None):
    lines = [":root {"]
    for name, value in result["tokens"].items():
        lines.append("  --{}: {};".format(name, value))
    for name, size in (scale or {}).items():
        lines.append("  --text-{}: {}rem;".format(name, round(size / 16, 3)))
    lines.append("}")
    return "\n".join(lines)


def number(text, name, low, high=None):
    """A finite float strictly above `low` (and below `high`, if given), else ValueError."""
    value = float(text)
    if not math.isfinite(value) or value <= low or (high is not None and value >= high):
        raise ValueError("{} is out of range: {}".format(name, text))
    return value


def option(args, name, default=None):
    if name in args:
        index = args.index(name)
        if index + 1 >= len(args):
            raise ValueError("{} needs a value".format(name))
        return args[index + 1]
    return default


def main(argv):
    args = list(argv)
    try:
        if "--check" in args:
            index = args.index("--check")
            if index + 2 >= len(args):
                raise ValueError("--check needs two colours")
            ratio = contrast(parse_hex(args[index + 1]), parse_hex(args[index + 2]))
            verdict = "AAA" if ratio >= 7 else "AA" if ratio >= 4.5 else "AA large only" if ratio >= 3 else "FAIL"
            print("{:.2f}:1  {}".format(ratio, verdict))
            return 0 if ratio >= 4.5 else 1
        mode = option(args, "--mode", "light")
        if mode not in ("light", "dark"):
            raise ValueError("--mode must be light or dark")
        ratio_text = option(args, "--scale")
        scale = None
        if ratio_text:
            scale = type_scale(
                number(option(args, "--base", "16"), "--base", 0),
                number(ratio_text, "--scale", 1, 4),
            )
            if "--seed" not in args and "--hue" not in args:
                print(json.dumps(scale) if "--json" in args else "\n".join(
                    "{:>5}  {}px".format(k, v) for k, v in scale.items()))
                return 0
        if "--seed" in args:
            seed = parse_hex(option(args, "--seed"))
        elif "--hue" in args:
            seed = hsl(number(option(args, "--hue"), "--hue", -1, 361) / 360, 0.62, 0.5)
        else:
            raise ValueError("give --seed HEX or --hue DEGREES (or --check, or --scale)")
    except ValueError as error:
        print("palette.py: {}".format(error), file=sys.stderr)
        return 2
    result = build(seed, mode)
    if scale:
        result["type_scale_px"] = scale
    if "--json" in args:
        print(json.dumps(result, indent=2))
    else:
        print(css(result, scale))
        for key, value in result["contrast"].items():
            print("/* contrast {} {}:1 */".format(key, value))
        for note in result["notes"]:
            print("/* note: {} */".format(note))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
