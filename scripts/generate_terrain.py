#!/usr/bin/env python3
"""Generate borderless, gallery-grade 3D silky wave + floating translucent light-pillar
GitHub contribution calendar SVGs (light & dark).

- Pure zero-JS SVG + SMIL <animate>, natively 60fps inside GitHub Profile READMEs.
- Prioritizes GitHub's public profile contributions calendar (which includes anonymized
  private contributions when enabled in Contribution settings) with GraphQL API fallback.
- Renders a 7-day x 26-week 3D perspective silk wave bed with translucent vertical light
  pillars rising from every active day, elastic wave rhythm, bouncing amber droplets on
  Level 4 peaks, 3D month/weekday axes, and a minimalist 4-level legend.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import pathlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

W_SVG = 880
H_SVG = 392
WINDOW_WEEKS = 26
N_DAYS = 7
FRAMES = 16
LOOP_DUR = "4.8s"


@dataclass
class ContributionCalendar:
    weeks: list[list[int]]            # shape [WINDOW_WEEKS][7], integer levels 0..4
    months: list[tuple[int, str]]     # [(week_idx, "Sep"), ...]
    total_year: int | None
    source: str


def _pack_days_into_weeks(dated_levels: list[tuple[str, int]]) -> tuple[list[list[int]], list[tuple[int, str]]]:
    dated_levels.sort(key=lambda x: x[0])
    raw_weeks: list[list[tuple[str, int, int]]] = []
    cur: list[tuple[str, int, int]] = []
    for d_str, lvl in dated_levels:
        dt = datetime.date.fromisoformat(d_str)
        gh_day = (dt.weekday() + 1) % 7  # Sun=0, Mon=1..Sat=6
        if gh_day == 0 and cur:
            raw_weeks.append(cur)
            cur = []
        cur.append((d_str, gh_day, max(0, min(4, int(lvl)))))
    if cur:
        raw_weeks.append(cur)

    tail = raw_weeks[-WINDOW_WEEKS:]
    # Pad front if fewer than WINDOW_WEEKS
    while len(tail) < WINDOW_WEEKS:
        tail.insert(0, [])

    weeks: list[list[int]] = []
    months: list[tuple[int, str]] = []
    prev_m = ""
    last_m_idx = -10
    for wi, w in enumerate(tail):
        col = [0] * N_DAYS
        for _, gd, lv in w:
            col[gd] = lv
        weeks.append(col)
        if w:
            m_name = datetime.date.fromisoformat(w[0][0]).strftime("%b")
            if m_name != prev_m:
                if wi - last_m_idx >= 3:
                    months.append((wi, m_name))
                    last_m_idx = wi
                prev_m = m_name
    return weeks, months


def fetch_via_public_html(username: str) -> ContributionCalendar | None:
    """Fetch public profile calendar (automatically includes private contributions if enabled!)."""
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None

    m_tot = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year", html, re.I)
    total_year = int(m_tot.group(1).replace(",", "")) if m_tot else None

    pairs = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
    if not pairs:
        rev = re.findall(r'data-level="(\d)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', html)
        pairs = [(d, l) for l, d in rev]
    if not pairs:
        return None

    dated_levels = [(d, int(l)) for d, l in pairs]
    weeks, months = _pack_days_into_weeks(dated_levels)
    return ContributionCalendar(weeks=weeks, months=months, total_year=total_year, source="public_html")


def fetch_via_graphql(username: str, token: str) -> ContributionCalendar | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    level_map = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "archer-terrain-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    except Exception:
        return None

    dated_levels: list[tuple[str, int]] = []
    for w in cal["weeks"]:
        for d in w["contributionDays"]:
            dated_levels.append((d["date"], level_map.get(d["contributionLevel"], 0)))
    if not dated_levels:
        return None

    weeks, months = _pack_days_into_weeks(dated_levels)
    return ContributionCalendar(
        weeks=weeks,
        months=months,
        total_year=int(cal.get("totalContributions", 0)) or None,
        source="graphql",
    )


def fallback_calendar() -> ContributionCalendar:
    weeks = [[0] * N_DAYS for _ in range(WINDOW_WEEKS)]
    for w in range(WINDOW_WEEKS):
        for d in range(N_DAYS):
            s = math.sin(w * 0.45 + d * 0.9) + (w / WINDOW_WEEKS) * 0.9
            if s > 1.3:
                weeks[w][d] = 4
            elif s > 0.95:
                weeks[w][d] = 3
            elif s > 0.65:
                weeks[w][d] = 2
            elif s > 0.35:
                weeks[w][d] = 1
    months = [(0, "Jul"), (4, "Aug"), (9, "Sep"), (13, "Oct"), (17, "Nov"), (22, "Dec")]
    return ContributionCalendar(weeks=weeks, months=months, total_year=None, source="fallback")


def load_calendar(username: str) -> ContributionCalendar:
    # Prefer public HTML calendar first so enabled private contributions are faithfully included;
    # if a custom PROFILE_TOKEN is provided, prefer GraphQL with that token.
    custom_pat = os.environ.get("PROFILE_TOKEN", "").strip()
    if custom_pat:
        cal = fetch_via_graphql(username, custom_pat)
        if cal:
            return cal
    cal = fetch_via_public_html(username)
    if cal:
        return cal
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if gh_token:
        cal = fetch_via_graphql(username, gh_token)
        if cal:
            return cal
    return fallback_calendar()


def rot3d(x: float, y: float, z: float, rx: float, ry: float, rz: float) -> tuple[float, float, float]:
    cx, sx = math.cos(rx), math.sin(rx)
    y1 = y * cx - z * sx
    z1 = y * sx + z * cx
    cy, sy = math.cos(ry), math.sin(ry)
    x2 = x * cy + z1 * sy
    z2 = -x * sy + z1 * cy
    cz, sz = math.cos(rz), math.sin(rz)
    return x2 * cz - y1 * sz, x2 * sz + y1 * cz, z2


def project(x: float, y: float, z: float, cx: float, cy: float, fov: float = 620.0) -> tuple[float, float, float]:
    s = fov / (fov + z)
    return cx + x * s, cy + y * s, s


def catmull_rom(pts: list[tuple[float, float, float]]) -> str:
    n = len(pts)
    out = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = p1[1] + (p2[1] - p0[1]) / 6.0
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = p2[1] - (p3[1] - p1[1]) / 6.0
        out.append(f"C{c1x:.1f} {c1y:.1f} {c2x:.1f} {c2y:.1f} {p2[0]:.1f} {p2[1]:.1f}")
    return "".join(out)


def render_pillars_svg(cal: ContributionCalendar, *, is_dark: bool) -> str:
    n_weeks = len(cal.weeks)

    if is_dark:
        level_cols = ["#243447", "#0369a1", "#0ea5e9", "#38bdf8", "#f59e0b"]
        wave_stroke = "#38bdf8"
        zero_dot_col = "#334155"
        lbl_col = "#64748b"
        shadow_col = "#000000"
        shadow_op = "0.42"
        pil_mid_stops = (
            ('<stop offset="0%" stop-color="#7dd3fc" stop-opacity="0.95" />'
             '<stop offset="60%" stop-color="#0284c7" stop-opacity="0.55" />'
             '<stop offset="100%" stop-color="#0284c7" stop-opacity="0.06" />')
        )
        pil_hot_stops = (
            ('<stop offset="0%" stop-color="#fbbf24" stop-opacity="1" />'
             '<stop offset="55%" stop-color="#f59e0b" stop-opacity="0.62" />'
             '<stop offset="100%" stop-color="#f59e0b" stop-opacity="0.08" />')
        )
    else:
        level_cols = ["#cbd5e1", "#7dd3fc", "#0ea5e9", "#0284c7", "#c26a1b"]
        wave_stroke = "#64748b"
        zero_dot_col = "#cbd5e1"
        lbl_col = "#94a3b8"
        shadow_col = "#64748b"
        shadow_op = "0.10"
        pil_mid_stops = (
            ('<stop offset="0%" stop-color="#0284c7" stop-opacity="0.92" />'
             '<stop offset="65%" stop-color="#38bdf8" stop-opacity="0.42" />'
             '<stop offset="100%" stop-color="#38bdf8" stop-opacity="0.05" />')
        )
        pil_hot_stops = (
            ('<stop offset="0%" stop-color="#c26a1b" stop-opacity="0.95" />'
             '<stop offset="60%" stop-color="#f59e0b" stop-opacity="0.48" />'
             '<stop offset="100%" stop-color="#f59e0b" stop-opacity="0.06" />')
        )

    # 3D Perspective Stage Dimensions (dead-centered with zero clipping)
    cx_cam, cy_cam = 462.0, 224.0
    world_w = 626.0
    world_d = 208.0
    heights_3d = [0.0, 18.0, 36.0, 58.0, 86.0]

    # Precompute all FRAMES + 1 (last == first for seamless SMIL loop)
    bed_pts_frames: list[list[list[tuple[float, float, float]]]] = []
    bed_wy_frames: list[list[list[float]]] = []
    cam_angles: list[tuple[float, float, float]] = []

    for f in range(FRAMES + 1):
        phase = (2.0 * math.pi * f) / FRAMES
        rx = 0.52
        ry = -0.23 + 0.015 * math.sin(phase)
        rz = -0.04
        cam_angles.append((rx, ry, rz))

        f_pts: list[list[tuple[float, float, float]]] = []
        f_wy: list[list[float]] = []
        for d in range(N_DAYS):
            v = d / (N_DAYS - 1)
            z_w = (0.5 - v) * world_d
            r_pts: list[tuple[float, float, float]] = []
            r_wy: list[float] = []
            for w in range(n_weeks):
                u = w / max(1, n_weeks - 1)
                x_w = (u - 0.5) * world_w
                wave = (
                    math.sin(u * 2.0 * math.pi * 1.25 - phase + v * 2.2) * 10.0
                    + math.cos(u * 2.0 * math.pi * 0.70 + phase) * 4.5
                )
                y_w = -wave
                r_wy.append(y_w)
                x3, y3, z3 = rot3d(x_w, y_w, z_w, rx, ry, rz)
                r_pts.append(project(x3, y3, z3, cx_cam, cy_cam))
            f_pts.append(r_pts)
            f_wy.append(r_wy)
        bed_pts_frames.append(f_pts)
        bed_wy_frames.append(f_wy)

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_SVG} {H_SVG}" '
        f'width="{W_SVG}" height="{H_SVG}" role="img" aria-labelledby="cTitle cDesc">',
        '  <title id="cTitle">3D Contribution Wave &amp; Light Pillars</title>',
        '  <desc id="cDesc">Interactive 3D silky wave surface with translucent vertical light pillars representing Archer\'s real GitHub contributions.</desc>',
        f"""  <defs>
    <filter id="floorBlur" x="-25%" y="-50%" width="150%" height="200%">
      <feGaussianBlur stdDeviation="8" />
    </filter>
    <filter id="glowSoft" x="-80%" y="-80%" width="260%" height="260%">
      <feGaussianBlur stdDeviation="2.2" result="b" />
      <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
    </filter>
    <linearGradient id="pilMid" x1="0%" y1="0%" x2="0%" y2="100%">{pil_mid_stops}</linearGradient>
    <linearGradient id="pilHot" x1="0%" y1="0%" x2="0%" y2="100%">{pil_hot_stops}</linearGradient>
  </defs>""",
        f"""  <style>
    .ax {{
      font-family: ui-monospace, 'SFMono-Regular', 'Cascadia Mono', Consolas, monospace;
      fill: {lbl_col};
    }}
  </style>""",
    ]

    # 1. Soft Gallery Ambient Shadow below floating wave bed
    svg.append(
        f'  <ellipse cx="448" cy="316" rx="310" ry="20" fill="{shadow_col}" '
        f'fill-opacity="{shadow_op}" filter="url(#floorBlur)" />'
    )

    # 2. Painter's Algorithm (Sun=back -> Sat=front): Silk Wave Line + Zero-Day Dots + 3D Crystal Pillars
    for d in range(N_DAYS):
        v = d / (N_DAYS - 1)
        z_w = (0.5 - v) * world_d

        # 2a. Silky Catmull-Rom Bezier wave ribbon for weekday row d
        ribbon_vals = [catmull_rom(bed_pts_frames[f][d]) for f in range(FRAMES + 1)]
        svg.append(
            f'  <path d="{ribbon_vals[0]}" fill="none" stroke="{wave_stroke}" '
            f'stroke-opacity="{0.14 + v * 0.24:.2f}" stroke-width="{0.85 + v * 0.45:.2f}" stroke-linecap="round">'
            f'<animate attributeName="d" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(ribbon_vals)}" />'
            f"</path>"
        )

        # 2b. Batch all zero-contribution micro-dots on row d into ONE animated path (ultra-lightweight!)
        zero_weeks = [w for w in range(n_weeks) if cal.weeks[w][d] == 0]
        if zero_weeks:
            dot_paths: list[str] = []
            for f in range(FRAMES + 1):
                segs = []
                for w in zero_weeks:
                    bx, by, _ = bed_pts_frames[f][d][w]
                    segs.append(f"M{bx:.1f} {by:.1f}h0.1")
                dot_paths.append("".join(segs))
            svg.append(
                f'  <path d="{dot_paths[0]}" fill="none" stroke="{zero_dot_col}" '
                f'stroke-opacity="{0.40 + v * 0.35:.2f}" stroke-width="2.5" stroke-linecap="round">'
                f'<animate attributeName="d" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(dot_paths)}" />'
                f"</path>"
            )

        # 2c. Translucent 3D Vertical Crystal Light Pillars for every active day on row d
        for w in range(n_weeks):
            lv = cal.weeks[w][d]
            if lv <= 0:
                continue

            u = w / max(1, n_weeks - 1)
            x_w = (u - 0.5) * world_w
            is_hot = (lv == 4)
            col = level_cols[lv]
            grad_ref = "url(#pilHot)" if is_hot else "url(#pilMid)"
            cap_glow = ' filter="url(#glowSoft)"' if (is_dark and lv >= 3) else ""

            poly_vals: list[str] = []
            spine_vals: list[str] = []
            cap_xs: list[str] = []
            cap_ys: list[str] = []
            hop_xs: list[str] = []
            hop_ys: list[str] = []
            hop_rs: list[str] = []
            hop_ops: list[str] = []

            for f in range(FRAMES + 1):
                phase = (2.0 * math.pi * f) / FRAMES
                rx, ry, rz = cam_angles[f]
                bx, by, sc = bed_pts_frames[f][d][w]
                base_y = bed_wy_frames[f][d][w]

                beat = 1.0 + 0.14 * math.sin(phase - u * 5.2 + v * 2.0)
                h3d = heights_3d[lv] * beat

                tx, ty, _ = project(*rot3d(x_w, base_y - h3d, z_w, rx, ry, rz), cx_cam, cy_cam)
                half_w = (2.6 + lv * 0.48) * sc

                poly_vals.append(
                    f"{tx - half_w:.1f},{ty:.1f} {tx + half_w:.1f},{ty:.1f} "
                    f"{bx + half_w:.1f},{by:.1f} {bx - half_w:.1f},{by:.1f}"
                )
                spine_vals.append(f"M{bx:.1f} {by:.1f}L{tx:.1f} {ty:.1f}")
                cap_xs.append(f"{tx:.1f}")
                cap_ys.append(f"{ty:.1f}")

                if is_hot:
                    hop = abs(math.sin(phase + w * 0.65)) ** 0.72
                    hx, hy, _ = project(
                        *rot3d(x_w, base_y - h3d - 6.0 - hop * 22.0, z_w, rx, ry, rz),
                        cx_cam, cy_cam
                    )
                    hop_xs.append(f"{hx:.1f}")
                    hop_ys.append(f"{hy:.1f}")
                    hop_rs.append(f"{2.3 + hop * 0.85:.2f}")
                    hop_ops.append(f"{0.65 + hop * 0.35:.2f}")

            cap_r = f"{1.8 + lv * 0.50:.2f}"
            spine_w = f"{1.1 + lv * 0.25:.2f}"

            svg.append(
                f'  <polygon points="{poly_vals[0]}" fill="{grad_ref}">'
                f'<animate attributeName="points" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(poly_vals)}" />'
                f"</polygon>"
            )
            svg.append(
                f'  <path d="{spine_vals[0]}" fill="none" stroke="{col}" stroke-width="{spine_w}" '
                f'stroke-opacity="0.85" stroke-linecap="round">'
                f'<animate attributeName="d" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(spine_vals)}" />'
                f"</path>"
            )
            svg.append(
                f'  <circle cx="{cap_xs[0]}" cy="{cap_ys[0]}" r="{cap_r}" fill="{col}"{cap_glow}>'
                f'<animate attributeName="cx" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(cap_xs)}" />'
                f'<animate attributeName="cy" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(cap_ys)}" />'
                f"</circle>"
            )
            if is_hot:
                hop_glow = ' filter="url(#glowSoft)"' if is_dark else ""
                svg.append(
                    f'  <circle cx="{hop_xs[0]}" cy="{hop_ys[0]}" r="{hop_rs[0]}" fill="{col}" opacity="{hop_ops[0]}"{hop_glow}>'
                    f'<animate attributeName="cx" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hop_xs)}" />'
                    f'<animate attributeName="cy" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hop_ys)}" />'
                    f'<animate attributeName="r" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hop_rs)}" />'
                    f'<animate attributeName="opacity" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hop_ops)}" />'
                    f"</circle>"
                )

    # 3. 3D Perspective Month & Weekday Axes (using neutral center camera angle)
    rx0, ry0, rz0 = 0.52, -0.23, -0.04
    svg.append('  <g class="ax">')
    for wi, m_name in cal.months:
        u = wi / max(1, n_weeks - 1)
        x_w = (u - 0.5) * world_w
        px, py, _ = project(*rot3d(x_w, 16.0, -world_d * 0.5 - 22.0, rx0, ry0, rz0), cx_cam, cy_cam)
        svg.append(f'    <text x="{px:.1f}" y="{py:.1f}" text-anchor="middle" font-size="10" letter-spacing="0.8">{m_name}</text>')

    for di, d_name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        v = di / (N_DAYS - 1)
        z_w = (0.5 - v) * world_d
        px, py, _ = project(*rot3d(-world_w * 0.5 - 26.0, 6.0, z_w, rx0, ry0, rz0), cx_cam, cy_cam)
        svg.append(f'    <text x="{px:.1f}" y="{py:.1f}" text-anchor="end" font-size="9.5">{d_name}</text>')

    # 4. Quiet Minimalist Footer & 4-Level Color Legend
    left_label = (
        f"{cal.total_year:,} CONTRIBUTIONS · 26W VIEW"
        if cal.total_year is not None
        else "CONTRIBUTIONS // 26W LIVE"
    )
    svg.append(f'    <text x="92" y="370" font-size="10" letter-spacing="1.2">{left_label}</text>')
    svg.append('    <g transform="translate(682, 360)">')
    svg.append('      <text x="0" y="9" font-size="9.5">Less</text>')
    for lv in range(5):
        op = "0.45" if lv == 0 else "0.95"
        svg.append(f'      <rect x="{32 + lv * 12}" y="1" width="8.5" height="8.5" rx="2" fill="{level_cols[lv]}" opacity="{op}" />')
    svg.append('      <text x="97" y="9" font-size="9.5">More</text>')
    svg.append("    </g>")
    svg.append("  </g>")
    svg.append("</svg>\n")

    svg_text = "\n".join(svg)
    ET.fromstring(svg_text)
    return svg_text


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate 3D silky wave + light pillar contribution SVGs.")
    parser.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "archerzlw"))
    parser.add_argument("--out-dir", default="dist")
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cal = load_calendar(args.user)
    active_days = sum(1 for w in cal.weeks for lv in w if lv > 0)
    print(
        f"Loaded calendar for '{args.user}' via {cal.source} "
        f"(weeks={len(cal.weeks)}, active_26w={active_days}, year_total={cal.total_year})"
    )

    for fname, is_dark in (("terrain-light.svg", False), ("terrain-dark.svg", True)):
        svg = render_pillars_svg(cal, is_dark=is_dark)
        out_path = out_dir / fname
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
