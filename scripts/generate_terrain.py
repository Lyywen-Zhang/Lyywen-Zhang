#!/usr/bin/env python3
"""Generate a borderless, gallery-grade 3D liquid-silk topographic wave sculpture SVG
(light & dark) driven by real GitHub contribution activity.

Design principles:
- Pure sculptural tension through silky Catmull-Rom Bezier curves, 24 dense depth ribbons,
  sweeping diagonal 3D perspective, and fluid rolling wave energy.
- Unified cohesive ink/silver atmospheric depth with peak-localized icy-blue crest highlights
  (zero jarring split color blocks, zero vertical grid clutter, zero floating pins).
- Pure SVG + SMIL <animate> (zero JavaScript), natively 60fps in GitHub READMEs.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass

# Sculptural Resolution & Animation
ROWS = 20          # 20 dense flowing aerodynamic ribbon layers (back -> front)
COLS = 20          # Smooth Bezier anchor points per ribbon (rendered as silky cubic C curves!)
FRAMES = 16        # Seamless periodic SMIL keyframes (~420KB lightweight for fast GitHub load)
LOOP_DUR = "4.8s"  # Fluid, energetic, continuous ocean momentum
W_SVG = 880
H_SVG = 380
WINDOW_WEEKS = 24


@dataclass
class ContributionGrid:
    weeks: list[list[float]]
    total_recent: int | None
    source: str


def fetch_via_graphql(username: str, token: str) -> ContributionGrid | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                contributionCount
                contributionLevel
              }
            }
          }
        }
      }
    }
    """
    level_map = {
        "NONE": 0.0,
        "FIRST_QUARTILE": 0.28,
        "SECOND_QUARTILE": 0.55,
        "THIRD_QUARTILE": 0.80,
        "FOURTH_QUARTILE": 1.0,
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
        cal_weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    except Exception:
        return None

    recent = cal_weeks[-WINDOW_WEEKS:]
    max_count = max(
        (d["contributionCount"] for w in recent for d in w["contributionDays"]),
        default=1,
    )
    max_count = max(max_count, 1)

    matrix: list[list[float]] = []
    total_recent = 0
    for w in recent:
        col: list[float] = []
        for d in w["contributionDays"]:
            cnt = int(d["contributionCount"])
            total_recent += cnt
            lvl = level_map.get(d["contributionLevel"], 0.0)
            norm_cnt = math.sqrt(cnt / max_count) if cnt > 0 else 0.0
            val = 0.55 * lvl + 0.45 * norm_cnt if cnt > 0 else 0.0
            col.append(min(1.0, val))
        while len(col) < 7:
            col.append(0.0)
        matrix.append(col[:7])

    return ContributionGrid(weeks=matrix, total_recent=total_recent, source="graphql")


def fetch_via_public_html(username: str) -> ContributionGrid | None:
    url = f"https://github.com/users/{username}/contributions"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None

    pairs = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', html)
    if not pairs:
        rev = re.findall(r'data-level="(\d)"[^>]*data-date="(\d{4}-\d{2}-\d{2})"', html)
        pairs = [(d, l) for l, d in rev]
    if not pairs:
        return None

    pairs.sort(key=lambda x: x[0])
    level_scale = {0: 0.0, 1: 0.30, 2: 0.58, 3: 0.82, 4: 1.0}
    days = [level_scale.get(int(l), 0.0) for _, l in pairs]

    tail_days = days[max(0, len(days) - WINDOW_WEEKS * 7):]
    matrix: list[list[float]] = []
    for i in range(0, len(tail_days), 7):
        chunk = tail_days[i:i + 7]
        while len(chunk) < 7:
            chunk.append(0.0)
        matrix.append(chunk)
    matrix = matrix[-WINDOW_WEEKS:]

    active_days = sum(1 for w in matrix for v in w if v > 0)
    return ContributionGrid(weeks=matrix, total_recent=active_days, source="public_html")


def fallback_grid() -> ContributionGrid:
    matrix: list[list[float]] = []
    for w in range(WINDOW_WEEKS):
        u = w / max(1, WINDOW_WEEKS - 1)
        col: list[float] = []
        for d in range(7):
            v = d / 6.0
            p1 = math.exp(-((u - 0.80) ** 2 / 0.018 + (v - 0.45) ** 2 / 0.16))
            p2 = math.exp(-((u - 0.52) ** 2 / 0.016 + (v - 0.58) ** 2 / 0.15)) * 0.88
            p3 = math.exp(-((u - 0.25) ** 2 / 0.022 + (v - 0.38) ** 2 / 0.16)) * 0.65
            val = min(1.0, p1 + p2 + p3)
            col.append(val if val > 0.12 else 0.0)
        matrix.append(col)
    return ContributionGrid(weeks=matrix, total_recent=None, source="fallback")


def load_contribution_grid(username: str) -> ContributionGrid:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        grid = fetch_via_graphql(username, token)
        if grid:
            return grid
    grid = fetch_via_public_html(username)
    if grid:
        return grid
    return fallback_grid()


def build_elevation_field(grid: ContributionGrid) -> list[list[float]]:
    """Sculpt a silky, fluid continuous topographic field from real commit clusters."""
    n_weeks = len(grid.weeks)
    field = [[0.0 for _ in range(COLS + 1)] for _ in range(ROWS)]

    sources: list[tuple[float, float, float]] = []
    for wi, week in enumerate(grid.weeks):
        u_s = (wi + 0.5) / max(1, n_weeks)
        for di, val in enumerate(week):
            if val > 0.0:
                v_s = (di + 0.5) / 7.0
                sources.append((u_s, v_s, val))

    # Broader, smoother sculptural Gaussian kernels -> liquid-silk dunes, NEVER jagged stock-chart spikes!
    sigma_u = 0.062
    sigma_v = 0.20
    inv_2su2 = 1.0 / (2.0 * sigma_u * sigma_u)
    inv_2sv2 = 1.0 / (2.0 * sigma_v * sigma_v)

    max_val = 0.001
    for r in range(ROWS):
        v = r / (ROWS - 1)
        for c in range(COLS + 1):
            u = c / COLS
            acc = 0.0
            for u_s, v_s, w_val in sources:
                du = u - u_s
                dv = v - v_s
                acc += w_val * math.exp(-(du * du * inv_2su2 + dv * dv * inv_2sv2))
            # Graceful cosine-bell edge fade so ends flow effortlessly into open gallery space
            edge = math.sin(u * math.pi) ** 0.85
            val = acc * edge
            field[r][c] = val
            if val > max_val:
                max_val = val

    for r in range(ROWS):
        for c in range(COLS + 1):
            field[r][c] = (field[r][c] / max_val) ** 1.08
    return field


def rot3d(x: float, y: float, z: float, rx: float, ry: float, rz: float) -> tuple[float, float, float]:
    cx, sx = math.cos(rx), math.sin(rx)
    y1 = y * cx - z * sx
    z1 = y * sx + z * cx
    cy, sy = math.cos(ry), math.sin(ry)
    x2 = x * cy + z1 * sy
    z2 = -x * sy + z1 * cy
    cz, sz = math.cos(rz), math.sin(rz)
    x3 = x2 * cz - y1 * sz
    y3 = x2 * sz + y1 * cz
    return x3, y3, z2


def project(x: float, y: float, z: float, cx: float, cy: float, fov: float = 560.0) -> tuple[float, float]:
    s = fov / (fov + z)
    return cx + x * s, cy + y * s


def catmull_rom_path(pts: list[tuple[float, float]], close_y_offset: float | None = None) -> str:
    """Convert ordered 2D points into a razor-smooth cubic Bezier SVG path (Catmull-Rom spline)."""
    n = len(pts)
    out = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    tension = 6.0  # Classic smooth Catmull-Rom
    for i in range(n - 1):
        p0 = pts[max(0, i - 1)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(n - 1, i + 2)]
        c1x = p1[0] + (p2[0] - p0[0]) / tension
        c1y = p1[1] + (p2[1] - p0[1]) / tension
        c2x = p2[0] - (p3[0] - p1[0]) / tension
        c2y = p2[1] - (p3[1] - p1[1]) / tension
        out.append(f"C{c1x:.1f} {c1y:.1f} {c2x:.1f} {c2y:.1f} {p2[0]:.1f} {p2[1]:.1f}")

    if close_y_offset is not None:
        lx, ly = pts[-1]
        fx, fy = pts[0]
        out.append(f"L{lx:.1f} {ly + close_y_offset:.1f}")
        out.append(f"L{fx:.1f} {fy + close_y_offset:.1f}Z")
    return "".join(out)


def lerp_hex(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = round(r1 + (r2 - r1) * t)
    g = round(g1 + (g2 - g1) * t)
    b = round(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def render_terrain_svg(grid: ContributionGrid, *, is_dark: bool) -> str:
    field = build_elevation_field(grid)

    # Cohesive, atmospheric monochrome-ink + peak-localized icy-cyan/cobalt crest lighting!
    if is_dark:
        canvas_bg = "#0d1117"
        far_col = "#1e293b"      # Deep mist slate in far distance
        near_col = "#e2e8f0"     # Crisp liquid silver in foreground
        peak_col = "#38bdf8"     # Icy electric blue ONLY on true elevated crests
        summit_col = "#f8fafc"   # Pure white highlight on highest front crests
        drop_mid = "#38bdf8"     # Luminous hopping water-light bead
        drop_hot = "#f59e0b"     # Warm amber-gold spark bead on highest summits
        shadow_col = "#000000"
        shadow_op = "0.42"
        skirt_tint = "#38bdf8"
        skirt_tint_op = "0.10"
    else:
        canvas_bg = "#ffffff"
        far_col = "#cbd5e1"      # Airy silver-mist in far distance
        near_col = "#0f172a"     # Deep architectural ink in foreground
        peak_col = "#0284c7"     # Clean deep cobalt ONLY on true elevated crests
        summit_col = "#0369a1"
        drop_mid = "#0284c7"
        drop_hot = "#c26a1b"
        shadow_col = "#64748b"
        shadow_op = "0.11"
        skirt_tint = "#0284c7"
        skirt_tint_op = "0.07"

    # Select 9 spatially-distributed active crest anchors for playful bouncing light droplets
    cand: list[tuple[float, int, int]] = []
    for r in range(3, ROWS - 1):
        for c in range(2, COLS - 1):
            val = field[r][c]
            if val > 0.28:
                cand.append((val, r, c))
    cand.sort(reverse=True)
    droplets: list[tuple[int, int, float, float]] = []
    for val, r, c in cand:
        if all((abs(c - dc) >= 2 or abs(r - dr) >= 4) and (abs(c - dc) + abs(r - dr) >= 4) for dr, dc, _, _ in droplets):
            # Staggered hop phase offset so droplets dance across the wave like music notes
            hop_offset = len(droplets) * 0.78
            droplets.append((r, c, val, hop_offset))
            if len(droplets) >= 9:
                break

    # Sweeping Diagonal 3D Perspective (cinematic tension & spatial momentum!)
    cx_cam, cy_cam = 476.0, 212.0
    world_w = 620.0
    world_d = 290.0
    peak_amp = 112.0

    # Precompute all FRAMES + 1
    mesh_frames: list[list[list[tuple[float, float]]]] = []
    # Per droplet: list of (bx, by, hx, hy, bounce_norm) per frame
    drop_frames: list[list[tuple[float, float, float, float, float]]] = [[] for _ in droplets]

    for f in range(FRAMES + 1):
        phase = (2.0 * math.pi * f) / FRAMES
        # Expressive diagonal sweep with subtle living camera breath
        rx = 0.44 + 0.014 * math.sin(phase)
        ry = -0.26 + 0.022 * math.sin(phase)
        rz = -0.055  # Subtle sweeping diagonal tilt gives effortless kinetic tension!

        frame_rows: list[list[tuple[float, float]]] = []
        frame_wy: list[list[float]] = []
        for r in range(ROWS):
            v = r / (ROWS - 1)
            # True Painter's Order: r=0 is FARTHEST BACK (+z), r=ROWS-1 is CLOSEST FRONT (-z)
            z_w = (0.5 - v) * world_d
            row_pts: list[tuple[float, float]] = []
            row_wy: list[float] = []
            for c in range(COLS + 1):
                u = c / COLS
                x_w = (u - 0.5) * world_w
                env = math.sin(u * math.pi) ** 0.78

                # Deep, silky, continuous traveling liquid wave with lively elastic cadence
                wave = (
                    math.sin(u * 2.0 * math.pi * 1.35 - phase + v * 3.1) * 20.0
                    + math.cos(u * 2.0 * math.pi * 0.75 + phase - v * 2.0) * 10.5
                ) * env

                # Real commit topography riding fluidly on the surging swell
                elev_raw = field[r][c]
                peak_surge = 0.86 + 0.18 * math.sin(phase - u * 4.2 + v * 2.2)
                peak = elev_raw * peak_amp * peak_surge

                y_w = -(wave + peak)
                row_wy.append(y_w)
                x3, y3, z3 = rot3d(x_w, y_w, z_w, rx, ry, rz)
                row_pts.append(project(x3, y3, z3, cx_cam, cy_cam))
            frame_rows.append(row_pts)
            frame_wy.append(row_wy)
        mesh_frames.append(frame_rows)

        # Ballistic gravity hop in 3D space above each droplet's moving crest!
        for d_idx, (dr, dc, dval, hop_off) in enumerate(droplets):
            u = dc / COLS
            v = dr / (ROWS - 1)
            x_w = (u - 0.5) * world_w
            z_w = (0.5 - v) * world_d
            y_base = frame_wy[dr][dc]
            bx, by = frame_rows[dr][dc]
            # |sin(phase + offset)|^0.72 -> crisp spring off crest, airy float at apex, 2 smooth hops/cycle!
            bounce = abs(math.sin(phase + hop_off)) ** 0.72
            max_hop = 22.0 + dval * 26.0
            hx, hy = project(*rot3d(x_w, y_base - bounce * max_hop - 3.0, z_w, rx, ry, rz), cx_cam, cy_cam)
            drop_frames[d_idx].append((bx, by, hx, hy, bounce))

    svg_parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_SVG} {H_SVG}" '
        f'width="{W_SVG}" height="{H_SVG}" role="img" aria-labelledby="tTitle tDesc">',
        '  <title id="tTitle">3D Topographic Wave Sculpture</title>',
        '  <desc id="tDesc">Fluid 3D topographic wave sculpture with bouncing kinetic light droplets sculpted by Archer\'s GitHub activity.</desc>',
        "  <defs>",
        '    <filter id="floorBlur" x="-20%" y="-40%" width="140%" height="180%">',
        '      <feGaussianBlur stdDeviation="8" />',
        "    </filter>",
        '    <filter id="dropGlow" x="-80%" y="-80%" width="260%" height="260%">',
        '      <feGaussianBlur stdDeviation="2.2" result="b" />',
        '      <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>',
        "    </filter>",
        f'    <linearGradient id="skirtClean" x1="0%" y1="0%" x2="0%" y2="100%">',
        f'      <stop offset="0%" stop-color="{canvas_bg}" stop-opacity="0.88" />',
        f'      <stop offset="35%" stop-color="{canvas_bg}" stop-opacity="0.97" />',
        f'      <stop offset="100%" stop-color="{canvas_bg}" stop-opacity="1" />',
        "    </linearGradient>",
        f'    <linearGradient id="skirtPeakTint" x1="0%" y1="0%" x2="0%" y2="100%">',
        f'      <stop offset="0%" stop-color="{skirt_tint}" stop-opacity="{skirt_tint_op}" />',
        f'      <stop offset="28%" stop-color="{canvas_bg}" stop-opacity="0.92" />',
        f'      <stop offset="100%" stop-color="{canvas_bg}" stop-opacity="1" />',
        "    </linearGradient>",
    ]

    # Build a bespoke horizontal gradient for EVERY row so ONLY the actual elevated mountain
    # crests along that ribbon catch the luminous cobalt/ice highlight — keeping the rest of
    # the wave unified, seamless, atmospheric ink/silver!
    row_grad_ids: list[str] = []
    for r in range(ROWS):
        v = r / (ROWS - 1)
        depth_t = v ** 1.25  # smooth atmospheric perspective ramp from far -> near
        base_col = lerp_hex(far_col, near_col, depth_t)
        grad_id = f"rg{r}"
        row_grad_ids.append(grad_id)

        # Sample 9 horizontal stops along this row's real elevation profile
        stops: list[str] = []
        for si in range(9):
            frac = si / 8.0
            ci = min(COLS, round(frac * COLS))
            h = field[r][ci]
            # Edge fade at far left/right tips (0% and 100%) so ribbons dissolve gracefully into canvas
            edge_op = 0.08 if si in (0, 8) else (0.55 if si in (1, 7) else 1.0)
            if h > 0.34:
                mix = min(1.0, (h - 0.34) / 0.56)
                target = summit_col if (h > 0.78 and v > 0.55) else peak_col
                col = lerp_hex(base_col, target, mix * (0.55 + 0.45 * v))
            else:
                col = base_col
            stops.append(f'<stop offset="{int(frac * 100)}%" stop-color="{col}" stop-opacity="{edge_op:.2f}" />')

        svg_parts.append(
            f'    <linearGradient id="{grad_id}" x1="0%" y1="0%" x2="100%" y2="0%">{"".join(stops)}</linearGradient>'
        )

    svg_parts.append("  </defs>")

    # Subtle ambient gallery shadow beneath the floating wave slab
    svg_parts.append(
        f'  <ellipse cx="445" cy="342" rx="320" ry="20" fill="{shadow_col}" '
        f'fill-opacity="{shadow_op}" filter="url(#floorBlur)" />'
    )

    # Render all 24 silky Catmull-Rom 3D ribbons in true back-to-front Painter's Order
    for r in range(ROWS):
        v = r / (ROWS - 1)
        row_max = max(field[r])
        skirt_fill = "url(#skirtPeakTint)" if row_max > 0.50 else "url(#skirtClean)"

        # Atmospheric stroke weight & opacity ramp (whisper-thin in back -> sharp sculptural blade in front!)
        stroke_w = 0.75 + 1.25 * (v ** 1.35)
        stroke_op = 0.24 + 0.74 * (v ** 1.05)

        skirt_vals = [catmull_rom_path(mesh_frames[f][r], close_y_offset=34.0) for f in range(FRAMES + 1)]
        line_vals = [catmull_rom_path(mesh_frames[f][r]) for f in range(FRAMES + 1)]

        svg_parts.append(
            f'  <path d="{skirt_vals[0]}" fill="{skirt_fill}">'
            f'<animate attributeName="d" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(skirt_vals)}" />'
            f"</path>"
        )
        svg_parts.append(
            f'  <path d="{line_vals[0]}" fill="none" stroke="url(#{row_grad_ids[r]})" '
            f'stroke-opacity="{stroke_op:.2f}" stroke-width="{stroke_w:.2f}" stroke-linecap="round">'
            f'<animate attributeName="d" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(line_vals)}" />'
            f"</path>"
        )

    # Playful Bouncing Light Droplets + Touchdown Micro-Ripples dancing across active crests!
    glow_attr = ' filter="url(#dropGlow)"' if is_dark else ""
    svg_parts.append(f"  <g{glow_attr}>")
    for d_idx, (dr, dc, dval, _) in enumerate(droplets):
        is_hot = d_idx < 3  # Top 3 real peaks bounce in warm amber-copper, others in icy cyan/cobalt
        col = drop_hot if is_hot else drop_mid
        base_r = 2.6 + dval * (1.5 if is_hot else 1.0)

        hxs, hys, hrs, hops = [], [], [], []
        rxs, rys, rcxs, rcys, rops = [], [], [], [], []
        for bx, by, hx, hy, bounce in drop_frames[d_idx]:
            hxs.append(f"{hx:.1f}")
            hys.append(f"{hy:.1f}")
            # Slight elastic stretch/glow near apex, crisp bright bead
            hrs.append(f"{base_r * (0.88 + 0.24 * bounce):.2f}")
            hops.append(f"{0.65 + 0.35 * bounce:.2f}")

            # Touchdown micro-ripple expands right on the wave crest as droplet lands (low bounce)
            rcxs.append(f"{bx:.1f}")
            rcys.append(f"{by:.1f}")
            rip_prog = max(0.0, 1.0 - bounce * 1.45)  # blooms when bounce is near 0
            rxs.append(f"{2.5 + (1.0 - rip_prog) * 12.0:.1f}")
            rys.append(f"{1.0 + (1.0 - rip_prog) * 4.4:.1f}")
            rops.append(f"{(rip_prog ** 1.3) * 0.72:.2f}")

        # Surface touchdown ripple ring
        svg_parts.append(
            f'    <ellipse cx="{rcxs[0]}" cy="{rcys[0]}" rx="{rxs[0]}" ry="{rys[0]}" '
            f'fill="none" stroke="{col}" stroke-width="1.05" opacity="{rops[0]}">'
            f'<animate attributeName="cx" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(rcxs)}" />'
            f'<animate attributeName="cy" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(rcys)}" />'
            f'<animate attributeName="rx" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(rxs)}" />'
            f'<animate attributeName="ry" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(rys)}" />'
            f'<animate attributeName="opacity" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(rops)}" />'
            f"</ellipse>"
        )
        # Bouncing luminous kinetic droplet
        svg_parts.append(
            f'    <circle cx="{hxs[0]}" cy="{hys[0]}" r="{hrs[0]}" fill="{col}" opacity="{hops[0]}">'
            f'<animate attributeName="cx" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hxs)}" />'
            f'<animate attributeName="cy" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hys)}" />'
            f'<animate attributeName="r" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hrs)}" />'
            f'<animate attributeName="opacity" dur="{LOOP_DUR}" repeatCount="indefinite" values="{";".join(hops)}" />'
            f"</circle>"
        )
    svg_parts.append("  </g>")

    svg_parts.append("</svg>\n")
    svg_text = "\n".join(svg_parts)
    ET.fromstring(svg_text)
    return svg_text


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate silky 3D topographic wave sculpture SVGs.")
    parser.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "archerzlw"))
    parser.add_argument("--out-dir", default="dist")
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    grid = load_contribution_grid(args.user)
    print(f"Loaded contribution grid for '{args.user}' via {grid.source} (weeks={len(grid.weeks)}, recent={grid.total_recent})")

    for fname, is_dark in (("terrain-light.svg", False), ("terrain-dark.svg", True)):
        svg = render_terrain_svg(grid, is_dark=is_dark)
        out_path = out_dir / fname
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
