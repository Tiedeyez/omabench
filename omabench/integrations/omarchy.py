"""Wear the live Omarchy theme.

Omarchy flips the active theme in place at
`~/.local/state/omarchy/current/theme/` every time `omarchy theme set` runs.
Three files there carry everything the UI needs:

    colors.toml    the palette (background / foreground / accent / ANSI ramp)
    shell.toml     design tokens — control-state fill+border alphas, the
                   spacing scale, the type scale's base size
    hyprland.lua   window rounding, which the chrome matches

Reading them (rather than hardcoding a scheme) is the same rule the bar widgets
follow: a theme change repaints this app too (the page re-reads it every few
seconds while it is visible).

Absent Omarchy, `tokens()` returns `{"available": False}` and the UI keeps its
own built-in palette — the standalone product is unaffected. Stdlib only.
"""
from __future__ import annotations

import re
from pathlib import Path

_STATE = Path.home() / ".local" / "state" / "omarchy" / "current"
_THEME = _STATE / "theme"

# Which colors.toml keys become which CSS custom property.
_COLOR_MAP = {
    "background": "--bg",
    "lighter_background": "--surface",
    "selection": "--surface-2",
    "foreground": "--text",
    "muted": "--muted",
    "dark_foreground": "--dim",
    "bright_foreground": "--bright",
    "accent": "--accent",
    "green": "--ok",
    "yellow": "--warn",
    "red": "--danger",
    "blue": "--info",
}


def _flat_toml(text: str) -> dict[str, str]:
    """Flat `section.key -> value` for Omarchy's simple TOML (strings + numbers).

    Comment stripping has to come *after* the quoted value is matched — colour
    values are `"#ffffff"`, and splitting on `#` first eats them.
    """
    out: dict[str, str] = {}
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        m = re.match(r'([A-Za-z0-9_-]+)\s*=\s*"([^"]*)"', line)          # quoted
        if not m:
            m = re.match(r'([A-Za-z0-9_-]+)\s*=\s*([^#\s]+)', line)      # bare
        if m:
            key = m.group(1)
            out[f"{section}.{key}" if section else key] = m.group(2)
    return out


def _hex_to_rgb(h: str) -> str | None:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (h or "").strip())
    if not m:
        return None
    v = m.group(1)
    return f"{int(v[0:2], 16)},{int(v[2:4], 16)},{int(v[4:6], 16)}"


def _num(vals: dict, key: str, default: float) -> float:
    try:
        return float(vals[key])
    except (KeyError, TypeError, ValueError):
        return default


def icon() -> dict:
    """Omarchy's own block-character icon (`$OMARCHY_PATH/icon.txt`), the one
    the About screen and fastfetch print. Read from the installed system at run
    time, never copied into this repository; the page draws it as pixels in the
    theme's accent. Absent Omarchy, there is no icon and the wordmark stands alone."""
    import os
    base = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy")
    try:
        f = base / "icon.txt"
        if f.stat().st_size > 16384:
            return {"available": False}
        text = f.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {"available": False}
    rows = [r.rstrip() for r in text.splitlines()][:80]
    while rows and not rows[-1]:
        rows.pop()
    out = {"available": bool(rows), "rows": [r[:200] for r in rows]}
    # The block-character OMARCHY wordmark (logo.txt), for the page footer.
    try:
        g = base / "logo.txt"
        if g.stat().st_size <= 16384:
            logo = [r.rstrip()[:200] for r in g.read_text(encoding="utf-8").splitlines()][:40]
            while logo and not logo[-1]:
                logo.pop()
            while logo and not logo[0]:
                logo.pop(0)
            if logo:
                out["logo"] = logo
    except (OSError, UnicodeDecodeError):
        pass
    return out


def available() -> bool:
    return (_THEME / "colors.toml").is_file()


def theme_name() -> str | None:
    try:
        return (_STATE / "theme.name").read_text().strip() or None
    except OSError:
        return None


def _rounding() -> int:
    try:
        txt = (_THEME / "hyprland.lua").read_text()
    except OSError:
        return 0
    m = re.search(r"\brounding\s*=\s*(\d+)", txt)
    return int(m.group(1)) if m else 0


def tokens() -> dict:
    """CSS custom properties for the live theme, or {'available': False}."""
    if not available():
        return {"available": False}

    try:
        colors = _flat_toml((_THEME / "colors.toml").read_text())
    except OSError:
        return {"available": False}
    try:
        shell = _flat_toml((_THEME / "shell.toml").read_text())
    except OSError:
        shell = {}

    css: dict[str, str] = {}
    for key, var in _COLOR_MAP.items():
        val = colors.get(key)
        if val:
            css[var] = val

    # Text that sits on top of an accent fill has to read against it.
    if colors.get("background"):
        css["--accent-fg"] = colors["background"]

    # Alpha-composable channels: the chrome is drawn as the foreground colour at
    # low alpha (the same way the shell's controls are), not as separate greys.
    for src, var in (("foreground", "--text-rgb"), ("accent", "--accent-rgb"),
                     ("background", "--bg-rgb")):
        rgb = _hex_to_rgb(colors.get(src, ""))
        if rgb:
            css[var] = rgb

    # Control-state tokens, straight from [controls] in shell.toml.
    css["--fill-normal"] = str(_num(shell, "controls.normal-fill-alpha", 0.04))
    css["--fill-hover"] = str(_num(shell, "controls.hover-cursor-fill-alpha", 0.08))
    css["--fill-selected"] = str(_num(shell, "controls.selected-fill-alpha", 0.18))
    css["--fill-pressed"] = str(_num(shell, "controls.pressed-fill-alpha", 0.22))
    css["--border-normal"] = str(_num(shell, "controls.normal-border-alpha", 0.4))
    css["--border-hover"] = str(_num(shell, "controls.hover-cursor-border-alpha", 0.25))
    css["--border-w"] = f"{int(_num(shell, 'controls.normal-border-width', 1))}px"
    css["--scrim"] = str(_num(shell, "menu.scrim-alpha", 0.5))

    # Chrome geometry + type scale follow the window manager and [font].
    css["--radius"] = f"{_rounding()}px"
    base = _num(shell, "font.base-size", 12)
    css["--font-base"] = f"{base}px"

    return {
        "available": True,
        "name": theme_name(),
        "mode": colors.get("mode", "dark"),
        "css": css,
    }
