#!/usr/bin/env python3
"""Generate a live-activity card for a GitHub profile README.

Pulls repository, star and contribution data for one user and writes a
self-contained SVG. Intended to run on a schedule from a GitHub Action, so the
card stays current without any third-party image service.

Environment:
    GH_USER       GitHub login to report on (default: oke-c-web)
    GITHUB_TOKEN  Optional. Needed for the contribution calendar; without it the
                  commit section falls back to a clear "unavailable" state.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import urllib.error
import urllib.request

USER = os.environ.get("GH_USER", "oke-c-web")
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
OUT = os.environ.get("OUT", "activity.svg")

API = "https://api.github.com"
ACCENT = "#388bfd"
INK = "#e6edf3"
MUTED = "#8b949e"
DIM = "#6e7681"
RULE = "#21262d"
BG = "#0d1117"

LANG_COLORS = {
    "Python": "#3776AB",
    "JavaScript": "#F7DF1E",
    "TypeScript": "#3178C6",
    "Go": "#00ADD8",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
    "Shell": "#89E051",
    "SQL": "#E38C00",
}

WEEKS = 12


def esc(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def rest(path: str):
    req = urllib.request.Request(API + path)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "activity-card")
    if TOKEN:
        req.add_header("Authorization", "Bearer " + TOKEN)
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def graphql(query: str, variables: dict):
    if not TOKEN:
        return None
    payload = json.dumps({"query": query, "variables": variables}).encode()
    req = urllib.request.Request(API + "/graphql", data=payload, method="POST")
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "activity-card")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        print(f"graphql failed: {error.code}")
        return None


CONTRIBUTIONS = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks {
          contributionDays { date contributionCount }
        }
      }
    }
  }
}
"""


def collect() -> dict:
    user = rest(f"/users/{USER}")
    repos = rest(f"/users/{USER}/repos?per_page=100&sort=pushed")

    owned = [r for r in repos if not r.get("fork")]
    stars = sum(r.get("stargazers_count", 0) for r in owned)

    languages: dict[str, int] = {}
    for repo in owned:
        name = repo.get("language")
        if name:
            languages[name] = languages.get(name, 0) + 1
    top_languages = sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))[:4]

    weekly: list[int] = []
    recent_30 = 0
    if TOKEN:
        data = graphql(CONTRIBUTIONS, {"login": USER})
        try:
            weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        except (TypeError, KeyError):
            weeks = []
        if weeks:
            weekly = [sum(day["contributionCount"] for day in week["contributionDays"]) for week in weeks]
            recent_30 = sum(weekly[-4:])

    return {
        "repos": len(owned),
        "stars": stars,
        "followers": user.get("followers", 0),
        "recent_30": recent_30,
        "weekly": weekly[-WEEKS:],
        "languages": top_languages,
        "has_contributions": bool(weekly),
    }


def build_svg(data: dict) -> str:
    width, height = 900, 300
    parts: list[str] = []

    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Live GitHub activity for {esc(USER)}">'
    )
    parts.append(
        "<defs>"
        f'<linearGradient id="card" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#0d1117"/><stop offset="100%" stop-color="#0d1a2d"/>'
        "</linearGradient>"
        "</defs>"
    )
    parts.append(f'<rect width="{width}" height="{height}" rx="14" fill="url(#card)" stroke="{RULE}"/>')
    parts.append(f'<rect x="0" y="0" width="{width}" height="4" rx="2" fill="{ACCENT}"/>')

    # header
    parts.append(
        f'<text x="40" y="46" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="13" '
        f'font-weight="700" letter-spacing="3" fill="{ACCENT}">LIVE ACTIVITY</text>'
    )
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    parts.append(
        f'<text x="860" y="46" text-anchor="end" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" '
        f'font-size="12" fill="{DIM}">updated {esc(stamp)}</text>'
    )

    # stat blocks
    stats = [
        ("REPOSITORIES", data["repos"]),
        ("STARS EARNED", data["stars"]),
        ("FOLLOWERS", data["followers"]),
        ("CONTRIBUTIONS, 30D", data["recent_30"] if data["has_contributions"] else "n/a"),
    ]
    for index, (label, value) in enumerate(stats):
        x = 40 + index * 210
        parts.append(
            f'<text x="{x}" y="106" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" '
            f'font-size="34" font-weight="800" fill="{INK}">{esc(value)}</text>'
        )
        parts.append(
            f'<text x="{x}" y="130" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" '
            f'font-size="10.5" font-weight="600" letter-spacing="1.6" fill="{MUTED}">{esc(label)}</text>'
        )

    parts.append(f'<line x1="40" y1="156" x2="860" y2="156" stroke="{RULE}"/>')

    # weekly bars
    parts.append(
        f'<text x="40" y="186" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="10.5" '
        f'font-weight="600" letter-spacing="1.6" fill="{MUTED}">CONTRIBUTIONS, LAST {WEEKS} WEEKS</text>'
    )

    bar_top, bar_bottom, bar_width, gap = 200, 258, 24, 13
    weekly = data["weekly"]
    if weekly:
        peak = max(weekly) or 1
        for index, count in enumerate(weekly):
            x = 40 + index * (bar_width + gap)
            height_ratio = count / peak
            bar_height = max(4.0, height_ratio * (bar_bottom - bar_top))
            y = bar_bottom - bar_height
            opacity = 0.45 + 0.55 * height_ratio
            parts.append(
                f'<rect x="{x}" y="{y:.1f}" width="{bar_width}" height="{bar_height:.1f}" rx="3" '
                f'fill="{ACCENT}" fill-opacity="{opacity:.2f}"/>'
            )
        parts.append(
            f'<text x="40" y="282" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="11" '
            f'fill="{DIM}">{esc(sum(weekly))} contributions in this window</text>'
        )
    else:
        parts.append(
            f'<text x="40" y="235" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="12" '
            f'fill="{DIM}">Contribution history needs a token; the daily Action supplies one.</text>'
        )

    # languages
    parts.append(
        f'<text x="520" y="186" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="10.5" '
        f'font-weight="600" letter-spacing="1.6" fill="{MUTED}">REPOS BY LANGUAGE</text>'
    )
    total = sum(count for _, count in data["languages"]) or 1
    for index, (name, count) in enumerate(data["languages"]):
        y = 210 + index * 24
        colour = LANG_COLORS.get(name, MUTED)
        parts.append(f'<circle cx="527" cy="{y - 4}" r="4.5" fill="{colour}"/>')
        parts.append(
            f'<text x="545" y="{y}" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="13" '
            f'fill="{INK}">{esc(name)}</text>'
        )
        parts.append(
            f'<text x="860" y="{y}" text-anchor="end" font-family="\'Segoe UI\',Helvetica,Arial,sans-serif" '
            f'font-size="12" fill="{MUTED}">{count} of {total}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def main() -> None:
    data = collect()
    svg = build_svg(data)
    with open(OUT, "w", encoding="utf-8") as handle:
        handle.write(svg + "\n")
    print(
        f"wrote {OUT}: {data['repos']} repos, {data['stars']} stars, "
        f"{data['followers']} followers, contributions={'yes' if data['has_contributions'] else 'no'}"
    )


if __name__ == "__main__":
    main()
