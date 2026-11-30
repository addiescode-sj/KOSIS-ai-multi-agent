"""UI color check for T3-71: WCAG contrast of the common text/ground pairs and a count of literal palette classes.

Reads token values from frontend/app/globals.css (the @theme block) so the same pairs can be re-run before and after a
theme change. Usage: python scripts/ui_tokens_check.py [--fail]
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "frontend"
CSS = ROOT / "app" / "globals.css"
SRC_DIRS = ("app", "components", "lib")

# Text/ground pairs that cover most of the screen, named by role. Each role resolves to the first token found.
ROLE = {
    "ink": ["ink"],
    "sub": ["sub"],
    "mute": ["mute"],
    "canvas": ["canvas"],
    "card": ["surface", "white"],
    "card-2": ["surface-2", "gray-100"],
    "link": ["brand-fg", "brand-600"],
    "fill": ["brand-600"],
    "accent": ["brand-50"],
    "accent-fg": ["accent-fg", "brand-700"],
    "ring": ["brand-fg", "brand-500"],
    "danger": ["danger", "red-600"],
}
PAIRS = [  # (text role, ground role, minimum ratio)
    ("ink", "canvas", 4.5), ("ink", "card", 4.5), ("sub", "canvas", 4.5), ("sub", "card", 4.5),
    ("mute", "canvas", 4.5), ("mute", "card", 4.5), ("mute", "card-2", 4.5), ("link", "card", 4.5),
    ("white", "fill", 4.5), ("accent-fg", "accent", 4.5), ("ring", "card", 3.0), ("danger", "card", 4.5),
]
TAILWIND_DEFAULTS = {"white": "#ffffff", "gray-100": "#f3f4f6", "red-600": "#dc2626"}

# Color utilities. Literal = a raw Tailwind palette step or white/black, which only fits one kind of ground.
COLOR_CLASS = re.compile(
    r"\b(?:bg|text|border|ring|from|via|to|fill|stroke|outline|divide|placeholder|shadow|decoration|caret)-"
    r"(white|black|[a-z]+(?:-[a-z0-9]+)*)(?:/\d+)?(?![\w-])"
)
LITERAL = re.compile(r"^(white|black|(?:gray|slate|zinc|emerald|green|amber|yellow|red|rose|blue|sky|orange)-\d+)$")
# Literals that stay correct on a dark ground (white text on fills, translucent overlays on the dark admin sidebar).
ALLOWED = re.compile(r"^(text-white(/\d+)?|bg-white/(5|10)|border-white/10|bg-gray-900/40)$")


def theme_colors(css: str) -> dict[str, str]:
    colors = dict(TAILWIND_DEFAULTS)
    for name, value in re.findall(r"--color-([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\b", css):
        colors[name] = value.lower()
    return colors


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def resolve(role: str, colors: dict[str, str]) -> str:
    for name in ROLE.get(role, [role]):
        if name in colors:
            return colors[name]
    raise KeyError(role)


def literal_classes() -> list[str]:
    found = []
    for d in SRC_DIRS:
        for path in (ROOT / d).rglob("*.ts*"):
            for m in COLOR_CLASS.finditer(path.read_text()):
                cls = m.group(0)
                if LITERAL.match(m.group(1)) and not ALLOWED.match(cls):
                    found.append(f"{path.relative_to(ROOT)}: {cls}")
    return found


def main() -> int:
    colors = theme_colors(CSS.read_text())
    passed = 0
    for text, ground, need in PAIRS:
        ratio = contrast(resolve(text, colors), resolve(ground, colors))
        ok = ratio >= need
        passed += ok
        print(f"{text:>9} on {ground:<7} {ratio:5.2f}  {'ok' if ok else 'FAIL'} (>= {need})")
    literals = literal_classes()
    print(f"AA pairs: {passed}/{len(PAIRS)}")
    print(f"literal palette classes: {len(literals)}")
    for line in literals:
        print("  " + line)
    return 1 if "--fail" in sys.argv and (passed < len(PAIRS) or literals) else 0


if __name__ == "__main__":
    sys.exit(main())
