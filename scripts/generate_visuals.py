#!/usr/bin/env python3
"""Renders flat, Material-inspired profile visuals: a channel header, status
chip, section tabs, GitHub stats card and footer.

Commit numbers come from the GitHub API, so the panels show real data.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TEXT = "#f1f1f1"
MUTED = "#aaaaaa"
LINE = "#303030"
BAR = "#3f3f3f"
ACCENT = "#ff0000"

LOGIN = os.environ.get("GITHUB_LOGIN") or "cikeZ00"
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

# Material easing curves: standard, decelerate and linear holds.
EASE = ".4 0 .2 1"
EASE_OUT = "0 0 .2 1"
LINEAR = "0 0 1 1"


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def tween(attr, values, times, splines, dur, begin=0.0, transform=None) -> str:
    """Builds one seamlessly looping animation element."""
    phase = f' begin="-{begin}s"' if begin else ""
    kind = "animateTransform" if transform else "animate"
    type_attr = f' type="{transform}"' if transform else ""
    vals = ";".join(str(value) for value in values)
    tms = ";".join(f"{time:g}" for time in times)
    body = (
        f'<{kind} attributeName="{attr}"{type_attr} values="{vals}" '
        f'keyTimes="{tms}"'
    )
    if splines:
        body += f' calcMode="spline" keySplines="{";".join(splines)}"'
    return f'{body} dur="{dur}s"{phase} repeatCount="indefinite"/>'


# ---------------------------------------------------------------- GitHub data


def api(path: str, tries: int = 4):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": f"{LOGIN}-profile"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    request = urllib.request.Request("https://api.github.com" + path, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (403, 429) or attempt == tries - 1:
                raise SystemExit(f"GitHub API {error.code} for {path}")
            reset = int(error.headers.get("X-RateLimit-Reset") or 0) - int(time.time())
            time.sleep(max(5, min(reset + 2, 65)))
    raise SystemExit(f"GitHub API gave up on {path}")


def fetch_stats(login: str) -> dict:
    user = api(f"/users/{login}")
    repos, page = [], 1
    while True:
        chunk = api(f"/users/{login}/repos?per_page=100&page={page}&type=owner")
        repos += chunk
        if len(chunk) < 100:
            break
        page += 1

    owned = [repo for repo in repos if not repo["fork"]]
    # shortcut: search caps total_count at 1000, split by year once it is hit
    total = api(f"/search/commits?q=author:{login}&per_page=1")["total_count"]

    this_year = datetime.now(timezone.utc).year
    years = {}
    for year in range(int(user["created_at"][:4]), this_year + 1):
        query = f"author:{login}+author-date:{year}-01-01..{year}-12-31"
        years[year] = api(f"/search/commits?q={query}&per_page=1")["total_count"]

    return {
        "login": user["login"],
        "commits": total,
        "year": this_year,
        "year_commits": years[this_year],
        "years": years,
        "stars": sum(repo["stargazers_count"] for repo in owned),
        "repos": user["public_repos"],
        "followers": user["followers"],
    }


# ------------------------------------------------------------------ SVG shell

# Flat line-oriented theme tokens, with transparent backgrounds.
THEME = """<style>
:root{--text:#0f0f0f;--muted:#606060;--line:#e0e0e0;--bar:#cccccc;
--accent:#ff0000}
@media (prefers-color-scheme:dark){:root{--text:#f1f1f1;--muted:#aaaaaa;
--line:#303030;--bar:#3f3f3f;--accent:#ff0000}}
text{font-family:Roboto,"Segoe UI",Arial,Helvetica,sans-serif}
</style>"""

VARS = {
    TEXT: "text",
    MUTED: "muted",
    LINE: "line",
    BAR: "bar",
    ACCENT: "accent",
}


def themed(body: str) -> str:
    """Swap palette literals for CSS variables; one style attribute per tag."""
    for hex_value, name in VARS.items():
        for prop in ("fill", "stroke"):
            body = body.replace(f'{prop}="{hex_value}"', f'style="{prop}:var(--{name})"')
    for tag in re.findall(r"<[^>]+>", body):
        if tag.count('style="') > 1:
            raise SystemExit(f"conflicting theme attributes: {tag[:120]}")
    return body


def svg(body: str, width: int, height: int, title: str, extra: str = "") -> str:
    defs = f"<defs>{extra}</defs>" if extra else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="{esc(title)}"><title>{esc(title)}</title>'
        f"{THEME}{defs}{themed(body)}</svg>"
    )


# ------------------------------------------------------------------- header


def terminal_header(hero: str, stats: dict, width: int = 1200) -> str:
    """Flat profile header with name, stack line and an accent progress rail."""
    h = 164
    login = stats["login"]
    body = [
        f'<rect x="40" y="30" width="5" height="76" rx="2" fill="{ACCENT}"/>',
        f'<text x="62" y="72" font-size="42" font-weight="700" fill="{TEXT}">{esc(login)}</text>',
        f'<text x="64" y="103" font-size="15" fill="{MUTED}">'
        "Rust · C · C++ · Python · Postgres</text>",
        f'<path d="M0 {h - 4}H{width}" stroke="{LINE}"/>',
        f'<clipPath id="heroTrack"><rect x="0" y="{h - 5}" width="{width}" height="3"/></clipPath>',
        '<g clip-path="url(#heroTrack)">'
        f'<rect x="-200" y="{h - 5}" width="200" height="3" fill="{ACCENT}">'
        f'<animate attributeName="x" values="-200;{width}" dur="4s" repeatCount="indefinite"/>'
        "</rect></g>",
    ]
    return svg("".join(body), width, h, f"{login} profile header")


# --------------------------------------------------------------- status chip

# Two short lines crossfade on a loop, closing on the same state each cycle.
STATUS = (
    ("Hey, I'm cikeZ00", ["1", "1", "0", "0", "1", "1"]),
    ("I build things with code", ["0", "0", "1", "1", "0", "0"]),
)


def status_header(width: int = 640) -> str:
    """Small flat status chip with a Material-style crossfade."""
    h, dur = 56, 8.0
    cx = width / 2
    times = [0, 0.42, 0.46, 0.92, 0.96, 1]
    splines = [LINEAR, EASE, LINEAR, EASE, LINEAR]
    body = [
        f'<rect x="{cx - 160}" y="12" width="320" height="32" rx="4" fill="none" stroke="{LINE}"/>',
        f'<circle cx="{cx - 142}" cy="28" r="4" fill="{ACCENT}">'
        + tween("opacity", ["1", ".5", "1"], [0, 0.5, 1], [EASE, EASE], 2.4)
        + "</circle>",
    ]
    for index, (text, values) in enumerate(STATUS):
        body.append(
            f'<g opacity="{1 if index == 0 else 0}">'
            + tween("opacity", values, times, splines, dur)
            + f'<text x="{cx + 8}" y="33" text-anchor="middle" font-size="13" '
            f'font-weight="500" fill="{TEXT}">{esc(text)}</text></g>'
        )
    return svg("".join(body), width, h, f"{LOGIN} status chip")


# -------------------------------------------------------------------- tabs


def separator(number: str, label: str, width: int = 1200) -> str:
    """Flat tab-style section label with a softly animated red indicator."""
    h = 56
    cx = width / 2
    times = [0, 0.5, 1]
    body = [
        f'<path d="M0 55H{width}" stroke="{LINE}"/>',
        f'<text x="{cx}" y="27" text-anchor="middle" font-size="14" font-weight="600" '
        f'fill="{TEXT}">{esc(label)}</text>',
        f'<rect x="{cx - 24}" y="39" width="48" height="3" fill="{ACCENT}">'
        + tween("width", ["48", "64", "48"], times, [EASE, EASE], 3.6)
        + tween("x", [cx - 24, cx - 32, cx - 24], times, [EASE, EASE], 3.6)
        + "</rect>",
    ]
    return svg("".join(body), width, h, f"{label} section")


# ------------------------------------------------------------- stats card


def commit_panel(stats: dict, unit: str = "", width: int = 1200) -> str:
    """Flat Material-style stats card with summary tiles and a bar chart."""
    height = 372
    cycle = 12.0
    years = sorted(stats["years"].items())
    peak = max(value for _, value in years) or 1
    body = [
        # Material fade hides the one-time entrances when the loop restarts.
        '<g opacity="0">',
        tween(
            "opacity",
            ["0", "1", "1", "0", "0"],
            [0, 0.025, 0.92, 0.97, 1],
            [EASE, LINEAR, EASE, LINEAR],
            cycle,
        ),
        f'<text x="40" y="44" font-size="20" font-weight="700" fill="{TEXT}">GitHub stats</text>',
        f'<text x="{width - 40}" y="42" text-anchor="end" font-size="12" fill="{MUTED}">'
        f'Updated {datetime.now(timezone.utc):%Y-%m-%d}</text>',
        f'<path d="M40 64H{width - 40}" stroke="{LINE}"/>',
    ]

    cells = [
        ("Commits", f"{stats['commits']:,}"),
        ("This year", f"{stats['year_commits']:,}"),
        ("Stars", f"{stats['stars']:,}"),
        ("Repos", f"{stats['repos']:,}"),
        ("Followers", f"{stats['followers']:,}"),
    ]
    for index, (label, value) in enumerate(cells):
        x = 40 + index * 227
        start = round(0.03 + index * 0.008, 3)
        end = round(start + 0.045, 3)
        times = [0, start, end, 1]
        splines = [LINEAR, EASE, LINEAR]
        body.append(
            f'<g transform="translate({x} 84)">'
            f'<rect width="212" height="82" rx="4" fill="none" stroke="{LINE}"/>'
            "<g>"
            + tween("opacity", ["0", "0", "1", "1"], times, splines, cycle)
            + tween(
                "transform",
                ["0 6", "0 6", "0 0", "0 0"],
                times,
                splines,
                cycle,
                transform="translate",
            )
            + f'<text x="16" y="29" font-size="12" fill="{MUTED}">{esc(label)}</text>'
            f'<text x="16" y="66" font-size="30" font-weight="600" fill="{TEXT}">{esc(value)}</text>'
            "</g></g>"
        )

    body.extend([
        f'<text x="40" y="199" font-size="13" font-weight="600" fill="{TEXT}">Commits per year</text>',
        f'<rect x="40" y="212" width="1120" height="132" rx="4" fill="none" stroke="{LINE}"/>',
        f'<path d="M64 320H1136" stroke="{LINE}"/>',
    ])

    base, max_h = 320, 84
    left, inner_w = 64, 1072
    slot = inner_w / max(len(years), 1)
    bar_w = min(40, slot * 0.5)
    stagger = min(0.012, 0.25 / max(len(years), 1))
    for index, (year, value) in enumerate(years):
        bar_h = round(value / peak * max_h)
        x = left + index * slot + (slot - bar_w) / 2
        top = base - bar_h
        start = round(0.05 + index * stagger, 3)
        end = min(round(start + 0.055, 3), 0.85)
        times = [0, start, end, 1]
        splines = [LINEAR, EASE_OUT, LINEAR]
        fill = ACCENT if value == peak and value > 0 else BAR
        body.append(
            f'<rect x="{x:.1f}" y="{top}" width="{bar_w:.1f}" height="{bar_h}" '
            f'rx="2" fill="{fill}">'
            + tween("height", ["0", "0", bar_h, bar_h], times, splines, cycle)
            + tween("y", [base, base, top, top], times, splines, cycle)
            + "</rect>"
        )
        if index == 0 or index == len(years) - 1 or index % 2 == 0:
            body.append(
                f'<text x="{x + bar_w / 2:.1f}" y="337" text-anchor="middle" '
                f'font-size="11" fill="{MUTED}">{year}</text>'
            )
    body.append("</g>")
    return svg("".join(body), width, height, f"{stats['login']} GitHub stats")


# ------------------------------------------------------------------ footer


def terminal_footer(stats: dict, width: int = 1200) -> str:
    """Minimal transparent footer with a pulse dot and name."""
    h = 64
    login = stats["login"]
    body = [
        f'<path d="M0 1H{width}" stroke="{LINE}"/>',
        f'<circle cx="46" cy="34" r="3" fill="{ACCENT}">'
        + tween("opacity", ["1", ".5", "1"], [0, 0.5, 1], [EASE, EASE], 4)
        + "</circle>",
        f'<text x="60" y="39" font-size="14" font-weight="600" fill="{TEXT}">{esc(login)}</text>',
    ]
    return svg("".join(body), width, h, f"{login} footer")


# --------------------------------------------------------------- counter rails


def counter_rail(side: str, width: int = 504) -> str:
    """Flat rail stacked around the visitor counter image."""
    h = 36
    top = side == "top"
    edge = h - 1 if top else 1
    sweep_y = h - 2 if top else 0
    body = [
        f'<path d="M0 {edge}H{width}" stroke="{LINE}"/>',
        f'<clipPath id="railTrack"><rect x="0" y="{sweep_y}" width="{width}" height="2"/></clipPath>',
        '<g clip-path="url(#railTrack)">'
        f'<rect x="-80" y="{sweep_y}" width="80" height="2" fill="{ACCENT}">'
        f'<animate attributeName="x" values="-80;{width}" dur="3.2s" repeatCount="indefinite"/>'
        "</rect></g>",
    ]
    if top:
        body.extend([
            f'<circle cx="16" cy="18" r="4" fill="{ACCENT}">'
            + tween("opacity", ["1", ".5", "1"], [0, 0.5, 1], [EASE, EASE], 2.4)
            + "</circle>",
            f'<text x="28" y="22" font-size="12" font-weight="500" fill="{TEXT}">Visitor counter</text>',
        ])
    return svg("".join(body), width, h, f"Visitor counter {side} rail")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="dist")
    out = Path(parser.parse_args().output)
    out.mkdir(parents=True, exist_ok=True)

    stats = fetch_stats(LOGIN)
    print("Stats:", json.dumps(stats))

    visuals = {
        "terminal-header.svg": terminal_header("", stats),
        "status-glitch.svg": status_header(),
        "sep-systems.svg": separator("01", "Systems"),
        "sep-archive.svg": separator("02", "Archive"),
        "sep-comms.svg": separator("03", "Comms"),
        "commit-stats.svg": commit_panel(stats),
        "counter-top.svg": counter_rail("top"),
        "counter-bottom.svg": counter_rail("bottom"),
        "terminal-footer.svg": terminal_footer(stats),
    }
    for name, data in visuals.items():
        (out / name).write_text(data, encoding="utf-8")
        print(f"Generated {name} ({len(data) // 1024} KiB)")


if __name__ == "__main__":
    main()
