import math
import re
from typing import List, Optional, Tuple


MODERN_FONT_STACK = (
    "Inter, 'Plus Jakarta Sans', 'Noto Sans SC', 'PingFang SC', "
    "'Hiragino Sans GB', 'Microsoft YaHei UI', system-ui, -apple-system, sans-serif"
)

_VIEWBOX_RE = re.compile(
    r'viewBox="(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)"'
)
_STYLE_BG_RE = re.compile(r"background\s*:\s*(#[0-9a-fA-F]{6})\b")
_FIRST_BG_RECT_RE = re.compile(
    r'<rect\s+fill="(#[0-9a-fA-F]{6})"\s+height="(\d+(?:\.\d+)?)"\s+style="stroke:none;[^"]*"\s+width="(\d+(?:\.\d+)?)"\s+x="0"\s+y="0"\s*/>'
)
_CLUSTER_RECT_RE = re.compile(
    r'(<g\s+id="cluster_[^"]*">\s*)<rect\s+fill="[^"]*"([^>]*?)rx="\d+(?:\.\d+)?"\s+ry="\d+(?:\.\d+)?"([^>]*?)/>'
)
_LEGEND_RECT_RE = re.compile(
    r'<rect\s+fill="none"([^>]*?\bid="_legend"[^>]*?)rx="\d+(?:\.\d+)?"\s+ry="\d+(?:\.\d+)?"([^>]*?)/>'
)
_CARD_RECT_RE = re.compile(r"<rect\b([^>]*?)/>")
_LINK_GROUP_RE = re.compile(r'(<g\s+id="link_[^"]*">)(.*?)(</g>)', re.DOTALL)
_ELEM_GROUP_RE = re.compile(r'<g\s+id="elem_[^"]*">(.*?)</g>', re.DOTALL)
_PATH_TAG_RE = re.compile(r'<path\s+d="([^"]+)"([^>]*?)/>')
_PATH_TOKEN_RE = re.compile(r"([MLC])|(-?\d+(?:\.\d+)?)")
_TEXT_TAG_RE = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.DOTALL)


def _hex_to_rgb(h: str) -> Tuple[int, int, int]:
    s = h.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def _mix_hex(c1: str, c2: str, w: float) -> str:
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    r = max(0, min(255, int(round(r1 * (1.0 - w) + r2 * w))))
    g = max(0, min(255, int(round(g1 * (1.0 - w) + g2 * w))))
    b = max(0, min(255, int(round(b1 * (1.0 - w) + b2 * w))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _rel_lum(h: str) -> float:
    r, g, b = _hex_to_rgb(h)
    vals = []
    for ch in (r, g, b):
        v = ch / 255.0
        vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def _detect_canvas_palette(svg: str) -> Tuple[str, bool, str, str, str, str]:
    """Return (canvas_bg, is_dark, zone_fill, zone_stroke, pill_fill, pill_stroke)."""
    bg = "#FFFFFF"
    defs_end = svg.find("</defs>")
    body_head = svg[defs_end : defs_end + 3600] if defs_end >= 0 else svg[:3600]
    m_style = _STYLE_BG_RE.search(svg[:600])
    if m_style:
        bg = m_style.group(1).upper()
    else:
        m_rect = _FIRST_BG_RECT_RE.search(body_head)
        if m_rect:
            bg = m_rect.group(1).upper()

    # Sub-diagrams like @startebnf emit background:#FFFFFF on root <svg> even when dark/custom theme styles cards
    head_early = svg[:900] + body_head
    if bg == "#FFFFFF":
        m_first_rect = _FIRST_BG_RECT_RE.search(body_head)
        if m_first_rect and m_first_rect.group(1).upper() != "#FFFFFF":
            bg = m_first_rect.group(1).upper()
        elif 'fill="#0D1117"' in head_early or 'fill="#172130"' in head_early:
            bg = "#0D1117"
        elif 'fill="#0F0E17"' in head_early or 'fill="#1D1A2E"' in head_early:
            bg = "#0F0E17"
        elif 'fill="#16161E"' in head_early or 'fill="#1F2335"' in head_early:
            bg = "#16161E"
        elif 'fill="#FCFBF8"' in head_early:
            bg = "#FCFBF8"
        elif 'fill="#FAF8F3"' in head_early:
            bg = "#FAF8F3"
        elif 'fill="#FAF8F5"' in head_early:
            bg = "#FAF8F5"

    if bg in ("#0D1117", "#11161E", "#131A24", "#172130", "#17202B"):
        return "#0D1117", True, "#121A24", "#2D3F56", "#141D29", "#2D3F56"
    if bg in ("#0F0E17", "#161422", "#181626", "#1D1A2E"):
        return "#0F0E17", True, "#161424", "#3E3763", "#19162B", "#3E3763"
    if bg in ("#16161E", "#1A1B26", "#1F2335"):
        return "#16161E", True, "#1A1B26", "#3B4261", "#1F2335", "#414868"
    if bg == "#FCFBF8":
        return "#FCFBF8", False, "#F3EFE6", "#C8BFAE", "#FFFFFF", "#DFD9CA"
    if bg == "#FAF8F3":
        return "#FAF8F3", False, "#F4F1E9", "#CFC9B8", "#FFFFFF", "#DFD9CA"
    if bg in ("#FAF8F5", "#FDFBF4", "#F6F3EC"):
        return "#FAF8F5", False, "#F3EFE8", "#D6D0C4", "#FCFBF9", "#E5E0D5"

    # Generic dark/light custom theme support by luminance so user-uploaded .puml themes never lose their canvas!
    if _rel_lum(bg) < 0.22:
        return (
            bg,
            True,
            _mix_hex(bg, "#FFFFFF", 0.045),
            _mix_hex(bg, "#FFFFFF", 0.22),
            _mix_hex(bg, "#FFFFFF", 0.075),
            _mix_hex(bg, "#FFFFFF", 0.22),
        )
    if bg != "#FFFFFF":
        return (
            bg,
            False,
            _mix_hex(bg, "#0F172A", 0.035),
            _mix_hex(bg, "#0F172A", 0.16),
            _mix_hex(bg, "#FFFFFF", 0.65),
            _mix_hex(bg, "#0F172A", 0.12),
        )

    # Light #FFFFFF variants: detect boutique accent tint
    head_sample = svg[:12000]
    if "#4F46E5" in head_sample or "#6366F1" in head_sample or "#C7D2FE" in head_sample:
        return "#FFFFFF", False, "#F6F8FF", "#C7D2FE", "#FFFFFF", "#E0E7FF"
    if "#047857" in head_sample or "#10B981" in head_sample or "#A7F3D0" in head_sample:
        return "#FFFFFF", False, "#F3FBF7", "#A7F3D0", "#FFFFFF", "#D1FAE5"
    return "#FFFFFF", False, "#F8FAFC", "#CBD5E1", "#FFFFFF", "#E2E8F0"


def _harmonize_legacy_colors(svg: str, is_dark: bool, canvas_bg: str = "#0D1117") -> str:
    """Remap harsh 1990s HTML inline colors to modern high-contrast semantic tokens."""
    if is_dark:
        if canvas_bg == "#0D1117":
            card_dark, alt_dark, bg_dark = "#172130", "#1E2B3E", "#0D1117"
        elif canvas_bg == "#0F0E17":
            card_dark, alt_dark, bg_dark = "#1D1A2E", "#27233F", "#0F0E17"
        elif canvas_bg == "#16161E":
            card_dark, alt_dark, bg_dark = "#1F2335", "#292E42", "#16161E"
        else:
            bg_dark = canvas_bg
            card_dark = _mix_hex(canvas_bg, "#FFFFFF", 0.075)
            alt_dark = _mix_hex(canvas_bg, "#FFFFFF", 0.12)
        svg = re.sub(r'fill="#(?:FFFFFF|ffffff)"', f'fill="{card_dark}"', svg)
        svg = re.sub(
            r'fill="#(?:F1F1F1|f1f1f1|EEEEEE|eeeeee|FEFECE|fefece)"',
            f'fill="{alt_dark}"',
            svg,
        )
        svg = re.sub(r'fill="#000000"', 'fill="#EEF2F6"', svg)
        svg = re.sub(r'fill="#222222"', f'fill="{bg_dark}"', svg)
        svg = svg.replace("stroke:#000000;", "stroke:#475569;")
        svg = svg.replace("stroke:#181818;", "stroke:#475569;")
        svg = svg.replace("stroke:#222222;", "stroke:#64748B;")
        return svg

    # Light / Ivory legacy inline color harmonization
    replacements = [
        ('fill="#DC143C"', 'fill="#FFE4E6"'),
        ('fill="#dc143c"', 'fill="#FFE4E6"'),
        ('fill="#FAFAD2"', 'fill="#FEF3C7"'),
        ('fill="#fafad2"', 'fill="#FEF3C7"'),
        ('fill="#F0FFFF"', 'fill="#EFF6FF"'),
        ('fill="#f0ffff"', 'fill="#EFF6FF"'),
        ('fill="#FEFECE"', 'fill="#FFFFFF"'),
        ('fill="#fefece"', 'fill="#FFFFFF"'),
        ('fill="#FF0000"', 'fill="#BE123C"'),
        ('fill="#ff0000"', 'fill="#BE123C"'),
        ('fill="#0000FF"', 'fill="#2563EB"'),
        ('fill="#0000ff"', 'fill="#2563EB"'),
        ("stroke:#0000FF;", "stroke:#2563EB;"),
        ("stroke:#0000ff;", "stroke:#2563EB;"),
        ('fill="#4B0082"', 'fill="#3730A3"'),
        ('fill="#4b0082"', 'fill="#3730A3"'),
    ]
    for old, new in replacements:
        svg = svg.replace(old, new)
    return svg


def _parse_orthogonal_vertices(d_attr: str, tol: float = 0.9) -> Optional[List[Tuple[float, float]]]:
    """If SVG path `d` represents an axis-aligned orthogonal polyline (emitted via L or collinear C),
    return its simplified corner vertices; otherwise return None so true Bezier curves stay untouched.
    """
    if any(ch in d_attr for ch in ("A", "a", "Q", "q", "S", "s", "Z", "z")):
        return None

    tokens = _PATH_TOKEN_RE.findall(d_attr)
    if not tokens:
        return None

    pts: List[Tuple[float, float]] = []
    cmd = ""
    nums: List[float] = []

    def _flush() -> bool:
        nonlocal nums
        if not cmd:
            return True
        if cmd == "M":
            if len(nums) < 2 or len(nums) % 2 != 0:
                return False
            for i in range(0, len(nums), 2):
                pts.append((nums[i], nums[i + 1]))
        elif cmd == "L":
            if len(nums) < 2 or len(nums) % 2 != 0 or not pts:
                return False
            for i in range(0, len(nums), 2):
                px, py = pts[-1]
                nx, ny = nums[i], nums[i + 1]
                if abs(nx - px) > tol and abs(ny - py) > tol:
                    return False
                pts.append((nx, ny))
        elif cmd == "C":
            if len(nums) < 6 or len(nums) % 6 != 0 or not pts:
                return False
            for i in range(0, len(nums), 6):
                px, py = pts[-1]
                c1x, c1y, c2x, c2y, ex, ey = nums[i : i + 6]
                same_x = max(px, c1x, c2x, ex) - min(px, c1x, c2x, ex) <= tol
                same_y = max(py, c1y, c2y, ey) - min(py, c1y, c2y, ey) <= tol
                if not (same_x or same_y):
                    return False
                pts.append((ex, ey))
        nums = []
        return True

    for c_tok, n_tok in tokens:
        if c_tok:
            if not _flush():
                return None
            cmd = c_tok
        elif n_tok:
            nums.append(float(n_tok))

    if not _flush() or len(pts) < 2:
        return None

    # 1. Deduplicate coincident consecutive vertices
    dedup: List[Tuple[float, float]] = [pts[0]]
    for x, y in pts[1:]:
        if math.hypot(x - dedup[-1][0], y - dedup[-1][1]) >= 0.5:
            dedup.append((x, y))

    if len(dedup) < 2:
        return None

    # 2. Collapse collinear intermediate points
    simplified: List[Tuple[float, float]] = [dedup[0]]
    for idx in range(1, len(dedup) - 1):
        ax, ay = simplified[-1]
        bx, by = dedup[idx]
        cx, cy = dedup[idx + 1]
        same_x = abs(ax - bx) <= tol and abs(bx - cx) <= tol and (bx - ax) * (cx - bx) >= -0.01
        same_y = abs(ay - by) <= tol and abs(by - cy) <= tol and (by - ay) * (cy - by) >= -0.01
        if same_x or same_y:
            continue
        simplified.append((bx, by))
    simplified.append(dedup[-1])
    return simplified


def _build_rounded_ortho_d(pts: List[Tuple[float, float]], corner_radius: float = 9.0) -> str:
    """Convert orthogonal corner vertices into a smooth quadratic-filleted SVG path (`L` + `Q`)."""
    if len(pts) == 2:
        return f"M{pts[0][0]:.2f},{pts[0][1]:.2f} L{pts[1][0]:.2f},{pts[1][1]:.2f}"

    parts: List[str] = [f"M{pts[0][0]:.2f},{pts[0][1]:.2f}"]
    for i in range(1, len(pts) - 1):
        ax, ay = pts[i - 1]
        bx, by = pts[i]
        cx, cy = pts[i + 1]

        ux, uy = bx - ax, by - ay
        vx, vy = cx - bx, cy - by
        len_in = math.hypot(ux, uy)
        len_out = math.hypot(vx, vy)
        if len_in < 1e-3 or len_out < 1e-3:
            continue

        # Skip 180-degree spike reversals
        dot = (ux * vx + uy * vy) / (len_in * len_out)
        if dot < -0.85:
            parts.append(f"L{bx:.2f},{by:.2f}")
            continue

        r = min(corner_radius, 0.42 * len_in, 0.42 * len_out)
        if r < 1.8:
            parts.append(f"L{bx:.2f},{by:.2f}")
            continue

        ein_x = bx - (ux / len_in) * r
        ein_y = by - (uy / len_in) * r
        eout_x = bx + (vx / len_out) * r
        eout_y = by + (vy / len_out) * r
        parts.append(f"L{ein_x:.2f},{ein_y:.2f} Q{bx:.2f},{by:.2f} {eout_x:.2f},{eout_y:.2f}")

    parts.append(f"L{pts[-1][0]:.2f},{pts[-1][1]:.2f}")
    return " ".join(parts)


def _extract_elem_boxes(svg: str) -> List[Tuple[float, float, float, float]]:
    """Collect obstacle boxes (x1, y1, x2, y2) for ALL foreground node cards and composite state borders,
    covering component/class (<g id='elem_...'>) as well as state/activity bare <rect> cards."""
    boxes: List[Tuple[float, float, float, float]] = []
    # Collect horizontal divider lines so composite state header bands (top..divider) are protected too
    h_lines: List[Tuple[float, float, float]] = []
    for lm in re.finditer(
        r'<line\b[^>]*?\bx1="(-?\d+(?:\.\d+)?)"[^>]*?\bx2="(-?\d+(?:\.\d+)?)"[^>]*?\by1="(-?\d+(?:\.\d+)?)"[^>]*?\by2="(-?\d+(?:\.\d+)?)"',
        svg,
    ):
        lx1, lx2, ly1, ly2 = float(lm.group(1)), float(lm.group(2)), float(lm.group(3)), float(lm.group(4))
        if abs(ly1 - ly2) <= 0.5 and abs(lx2 - lx1) > 40.0:
            h_lines.append((min(lx1, lx2), max(lx1, lx2), ly1))

    defs_end = svg.find("</defs>")
    scan_body = svg[defs_end:] if defs_end >= 0 else svg
    for rm in _CARD_RECT_RE.finditer(scan_body):
        attrs = rm.group(1)
        if (
            "ap-canvas-bg" in attrs
            or "ap-zone-box" in attrs
            or "ap-edge-pill" in attrs
            or "ap-legend-box" in attrs
            or 'id="_legend"' in attrs
            or "stroke:none" in attrs
            or "fill-opacity=" in attrs
        ):
            continue
        xm = re.search(r'\bx="(-?\d+(?:\.\d+)?)"', attrs)
        ym = re.search(r'\by="(-?\d+(?:\.\d+)?)"', attrs)
        wm = re.search(r'\bwidth="(\d+(?:\.\d+)?)"', attrs)
        hm = re.search(r'\bheight="(\d+(?:\.\d+)?)"', attrs)
        if not (xm and ym and wm and hm):
            continue
        x = float(xm.group(1))
        y = float(ym.group(1))
        w = float(wm.group(1))
        h = float(hm.group(1))
        if w <= 18.0 or h <= 18.0:
            continue
        if 'fill="none"' in attrs:
            # Composite state / group frame: protect its header band & 4 border lines while allowing inner child pills
            header_y2 = y + 2.0
            for lx1, lx2, ly in h_lines:
                if abs(lx1 - x) <= 2.0 and abs(lx2 - (x + w)) <= 2.0 and 14.0 <= (ly - y) <= 42.0:
                    header_y2 = ly
                    break
            boxes.append((x, y, x + w, header_y2))
            boxes.append((x, y + h - 2.0, x + w, y + h))
            boxes.append((x, y, x + 2.0, y + h))
            boxes.append((x + w - 2.0, y, x + w, y + h))
        elif w <= 520.0 and h <= 240.0:
            boxes.append((x, y, x + w, y + h))
    return boxes


def _box_overlap_area(
    a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]
) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    if ix2 > ix1 and iy2 > iy1:
        return (ix2 - ix1) * (iy2 - iy1)
    return 0.0


def _solve_pill_decollision(
    pill: Tuple[float, float, float, float],
    elem_boxes: List[Tuple[float, float, float, float]],
    margin: float = 3.5,
) -> Tuple[float, float]:
    """Return minimal (dx, dy) displacement so edge label pill clears all node cards & composite borders."""
    if not elem_boxes:
        return 0.0, 0.0
    pad_guard = 1.5
    padded_boxes = [(b[0] - pad_guard, b[1] - pad_guard, b[2] + pad_guard, b[3] + pad_guard) for b in elem_boxes]
    total_ov = sum(_box_overlap_area(pill, pb) for pb in padded_boxes)
    if total_ov <= 0.5:
        return 0.0, 0.0

    px1, py1, px2, py2 = pill
    ph = py2 - py1
    candidates: List[Tuple[float, float]] = [(0.0, 0.0)]
    nearby_boxes: List[Tuple[float, float, float, float]] = []
    for ex1, ey1, ex2, ey2 in elem_boxes:
        if max(px1, ex1) - min(px2, ex2) <= 24.0 and abs(((ey1 + ey2) - (py1 + py2)) * 0.5) <= 140.0:
            nearby_boxes.append((ex1, ey1, ex2, ey2))
        if _box_overlap_area(pill, (ex1 - pad_guard, ey1 - pad_guard, ex2 + pad_guard, ey2 + pad_guard)) > 0.5:
            for m_step in (margin, 2.2):
                candidates.append((0.0, (ey1 - m_step) - py2))  # nudge above card
                candidates.append((0.0, (ey2 + m_step) - py1))  # nudge below card
                candidates.append(((ex1 - m_step) - px2, 0.0))  # nudge left of card
                candidates.append(((ex2 + m_step) - px1, 0.0))  # nudge right of card

    # Also test vertical midpoints between stacked neighbor boxes so tight rank gaps center cleanly
    for i in range(len(nearby_boxes)):
        for j in range(i + 1, len(nearby_boxes)):
            b1, b2 = nearby_boxes[i], nearby_boxes[j]
            upper, lower = (b1, b2) if b1[3] <= b2[1] else ((b2, b1) if b2[3] <= b1[1] else (None, None))
            if upper and lower and (lower[1] - upper[3]) >= ph + 1.0:
                mid_y1 = 0.5 * (upper[3] + lower[1] - ph)
                candidates.append((0.0, mid_y1 - py1))

    best_dx, best_dy = 0.0, 0.0
    best_score = (round(sum(_box_overlap_area(pill, eb) for eb in elem_boxes), 1), round(total_ov, 1), 0.0)
    for dx, dy in candidates[1:]:
        if math.hypot(dx, dy) > 110.0:
            continue
        shifted = (px1 + dx, py1 + dy, px2 + dx, py2 + dy)
        hard_ov = sum(_box_overlap_area(shifted, eb) for eb in elem_boxes)
        guard_ov = sum(_box_overlap_area(shifted, pb) for pb in padded_boxes)
        # Prefer vertical clearance so horizontal rank order stays clean
        dist_cost = math.hypot(dx * 1.25, dy)
        score = (round(hard_ov, 1), round(guard_ov, 1), dist_cost)
        if score < best_score:
            best_score = score
            best_dx, best_dy = dx, dy
    return best_dx, best_dy


def _beautify_link_groups(svg: str, pill_fill: str, pill_stroke: str) -> str:
    """Upgrade `<g id="link_...">` groups with:
    1. Smooth rounded 9px corners on orthogonal wires (`Q` fillets)
    2. Refined dashed feedback cadence (`5,4` instead of chunky `7.0,7.0`)
    3. Crisp rounded pill backdrops behind edge labels with automatic node-card de-collision
    """
    obstacle_boxes = list(_extract_elem_boxes(svg))

    def _process_group(m: re.Match) -> str:
        open_tag, body, close_tag = m.group(1), m.group(2), m.group(3)

        # 1. Refine clunky Graphviz dashed stroke pattern
        body = body.replace("stroke-dasharray:7.0,7.0;", "stroke-dasharray:5,4;")

        # 2. Fillet orthogonal wire paths
        def _fillet_path(pm: re.Match) -> str:
            d_raw, rest = pm.group(1), pm.group(2)
            if 'fill="none"' not in rest:
                return pm.group(0)
            ortho_pts = _parse_orthogonal_vertices(d_raw)
            if ortho_pts is None:
                return pm.group(0)
            new_d = _build_rounded_ortho_d(ortho_pts, corner_radius=9.0)
            return f'<path d="{new_d}"{rest}/>'

        body = _PATH_TAG_RE.sub(_fillet_path, body)

        # 3. Cluster edge <text> spans, de-collide against node cards, and inject pill badges
        text_spans: List[Tuple[int, int, float, float, float, float]] = []
        for tm in _TEXT_TAG_RE.finditer(body):
            t_attrs = tm.group(1)
            t_inner = tm.group(2).strip()
            if not t_inner or t_inner == "&#160;":
                continue
            xm = re.search(r'\bx="(-?\d+(?:\.\d+)?)"', t_attrs)
            ym = re.search(r'\by="(-?\d+(?:\.\d+)?)"', t_attrs)
            wm = re.search(r'\btextLength="(\d+(?:\.\d+)?)"', t_attrs)
            fsm = re.search(r'\bfont-size="(\d+(?:\.\d+)?)"', t_attrs)
            if not (xm and ym and wm):
                continue
            tx = float(xm.group(1))
            ty = float(ym.group(1))
            tw = float(wm.group(1))
            fs = float(fsm.group(1)) if fsm else 11.0
            if tw <= 0.5:
                continue
            top = ty - fs * 0.88
            bot = ty + fs * 0.28
            text_spans.append((tm.start(), tm.end(), tx, top, tx + tw, bot))

        if text_spans:
            # Cluster adjacent/multi-line label spans: [min_start, min_x, min_y, max_x, max_y, member_indices]
            clusters: List[List[object]] = []
            for s_idx, (st, _en, x1, y1, x2, y2) in enumerate(text_spans):
                merged = False
                for cl in clusters:
                    cx1, cy1, cx2, cy2 = float(cl[1]), float(cl[2]), float(cl[3]), float(cl[4])
                    horiz_gap = max(0.0, max(cx1, x1) - min(cx2, x2))
                    vert_gap = max(0.0, max(cy1, y1) - min(cy2, y2))
                    if horiz_gap <= 42.0 and vert_gap <= 14.0:
                        cl[0] = min(int(cl[0]), st)
                        cl[1] = min(cx1, x1)
                        cl[2] = min(cy1, y1)
                        cl[3] = max(cx2, x2)
                        cl[4] = max(cy2, y2)
                        cl[5].append(s_idx)  # type: ignore[union-attr]
                        merged = True
                        break
                if not merged:
                    clusters.append([st, x1, y1, x2, y2, [s_idx]])

            # Collect atomic string edits (start, end, replacement) and apply in reverse offset order
            edits: List[Tuple[int, int, str]] = []
            for cl in clusters:
                ins_pos = int(cl[0])
                cx1, cy1, cx2, cy2 = float(cl[1]), float(cl[2]), float(cl[3]), float(cl[4])
                members: List[int] = cl[5]  # type: ignore[assignment]
                bw = cx2 - cx1
                bh = cy2 - cy1
                if 6.0 <= bw <= 360.0 and 8.0 <= bh <= 76.0:
                    px = cx1 - 5.5
                    py = cy1 - 2.5
                    pw = bw + 11.0
                    ph = bh + 5.0
                    dx, dy = _solve_pill_decollision((px, py, px + pw, py + ph), obstacle_boxes)
                    px += dx
                    py += dy
                    obstacle_boxes.append((px, py, px + pw, py + ph))
                    if abs(dx) > 0.2 or abs(dy) > 0.2:
                        for m_idx in members:
                            t_st, t_en, _x1, _y1, _x2, _y2 = text_spans[m_idx]
                            orig_tag = body[t_st:t_en]
                            shifted_tag = re.sub(
                                r'\bx="(-?\d+(?:\.\d+)?)"',
                                lambda xm_sub: f'x="{float(xm_sub.group(1)) + dx:.2f}"',
                                orig_tag,
                                count=1,
                            )
                            shifted_tag = re.sub(
                                r'\by="(-?\d+(?:\.\d+)?)"',
                                lambda ym_sub: f'y="{float(ym_sub.group(1)) + dy:.2f}"',
                                shifted_tag,
                                count=1,
                            )
                            edits.append((t_st, t_en, shifted_tag))
                    pill_tag = (
                        f'<rect class="ap-edge-pill" x="{px:.2f}" y="{py:.2f}" '
                        f'width="{pw:.2f}" height="{ph:.2f}" rx="5.5" ry="5.5" '
                        f'fill="{pill_fill}" fill-opacity="0.94" '
                        f'style="stroke:{pill_stroke};stroke-width:0.9;"/>'
                    )
                    edits.append((ins_pos, ins_pos, pill_tag))

            for e_st, e_en, rep in sorted(edits, key=lambda item: (item[0], item[1]), reverse=True):
                body = body[:e_st] + rep + body[e_en:]

        return f"{open_tag}{body}{close_tag}"

    return _LINK_GROUP_RE.sub(_process_group, svg)


def _upgrade_card_rects(svg: str) -> str:
    """Selectively elevate foreground card <rect> elements with modern rx=10 and soft shadow class."""

    def _transform_rect(match: re.Match) -> str:
        attrs = match.group(1)
        if (
            "ap-zone-box" in attrs
            or "ap-canvas-bg" in attrs
            or "ap-edge-pill" in attrs
            or "ap-legend-box" in attrs
            or 'fill="none"' in attrs
            or "fill-opacity=" in attrs
            or "stroke:none" in attrs
        ):
            return match.group(0)

        w_m = re.search(r'\bwidth="(\d+(?:\.\d+)?)"', attrs)
        h_m = re.search(r'\bheight="(\d+(?:\.\d+)?)"', attrs)
        if not w_m or not h_m:
            return match.group(0)
        w = float(w_m.group(1))
        h = float(h_m.group(1))

        # Skip tiny icons, sequence activation bars (width <= 16), or large outer composite containers
        if w <= 18 or h <= 18:
            return match.group(0)

        rx_m = re.search(r'\brx="(\d+(?:\.\d+)?)"', attrs)
        if rx_m:
            rx_val = float(rx_m.group(1))
            if 1.5 <= rx_val < 10.0:
                target_r = "10" if h >= 32 else "7"
                attrs = re.sub(
                    r'\brx="\d+(?:\.\d+)?"\s+ry="\d+(?:\.\d+)?"',
                    f'rx="{target_r}" ry="{target_r}"',
                    attrs,
                    count=1,
                )

        if not (w > 520 and h > 240) and "class=" not in attrs:
            attrs += ' class="ap-card"'
        return f"<rect{attrs}/>"

    return _CARD_RECT_RE.sub(_transform_rect, svg)


def beautify_plantuml_svg(svg: str) -> str:
    """Post-process raw PlantUML SVG into a Linear / Vercel-grade architectural vector diagram."""
    if not svg or not svg.lstrip().startswith("<svg") or 'data-ap-beautified="1"' in svg:
        return svg
    if ">Syntax Error" in svg or "Cannot include " in svg:
        return svg

    # 0. Strip interactive SVG <script> tags, external CDN script refs, and 0.3 ghost opacity styles
    svg = re.sub(r"(?is)<script\b[^>]*>.*?</script>", "", svg)
    svg = re.sub(r"(?is)<script\b[^>]*/>", "", svg)
    svg = re.sub(
        r"(?is)<style\b[^>]*>[^<]*(?:\.elem,\s*\.link\s*\{\s*opacity:\s*0\.3|data-mouse-over-selected|path:hover\s*\{).*?</style>",
        "",
        svg,
    )

    # 1. Normalize CJK + Latin modern font stack
    svg = re.sub(
        r'font-family="[^"]*"',
        f'font-family="{MODERN_FONT_STACK}"',
        svg,
    )

    # 2. Detect theme palette & scrub legacy/dark residual colors
    canvas_bg, is_dark, zone_fill, zone_stroke, pill_fill, pill_stroke = _detect_canvas_palette(svg)
    svg = _harmonize_legacy_colors(svg, is_dark, canvas_bg=canvas_bg)

    # 3. Style architectural package/cluster containers & bottom legends for figure-ground separation
    def _style_cluster(m: re.Match) -> str:
        prefix = m.group(1)
        pre_attrs = re.sub(r"stroke:#[0-9a-fA-F]{6};", f"stroke:{zone_stroke};", m.group(2))
        post_attrs = re.sub(r"stroke:#[0-9a-fA-F]{6};", f"stroke:{zone_stroke};", m.group(3))
        return (
            f'{prefix}<rect fill="{zone_fill}" class="ap-zone-box"'
            f'{pre_attrs}rx="14" ry="14"{post_attrs}/>'
        )

    svg = _CLUSTER_RECT_RE.sub(_style_cluster, svg)
    svg = _LEGEND_RECT_RE.sub(
        lambda m: f'<rect fill="{zone_fill}" class="ap-legend-box"{m.group(1)}rx="10" ry="10"{m.group(2)}/>',
        svg,
    )

    # 4. Upgrade orthogonal edge routing with 9px rounded elbows & label pill badges
    svg = _beautify_link_groups(svg, pill_fill=pill_fill, pill_stroke=pill_stroke)

    # 5. Expand viewBox for balanced gallery & PNG export breathing room, and ensure solid backdrop rect
    pad_x, pad_y = 24, 20
    vb_match = _VIEWBOX_RE.search(svg[:600])
    backdrop_rect_tag = ""
    if vb_match:
        min_x = float(vb_match.group(1))
        min_y = float(vb_match.group(2))
        orig_w = float(vb_match.group(3))
        orig_h = float(vb_match.group(4))

        new_x = int(round(min_x - pad_x))
        new_y = int(round(min_y - pad_y))
        new_w = int(round(orig_w + pad_x * 2))
        new_h = int(round(orig_h + pad_y * 2))

        svg = _VIEWBOX_RE.sub(f'viewBox="{new_x} {new_y} {new_w} {new_h}"', svg, count=1)
        open_svg_end = svg.find(">")
        open_svg_tag = svg[:open_svg_end] if open_svg_end > 0 else svg[:400]
        if 'width="' in open_svg_tag:
            svg = re.sub(r'\bwidth="\d+(?:\.\d+)?px"', f'width="{new_w}px"', svg, count=1)
            svg = re.sub(r'\bheight="\d+(?:\.\d+)?px"', f'height="{new_h}px"', svg, count=1)
        else:
            svg = svg.replace(
                'viewBox="',
                f'width="{new_w}px" height="{new_h}px" viewBox="',
                1,
            )
        if 'style="width:' in open_svg_tag:
            svg = re.sub(
                r"style=\"width:\d+(?:\.\d+)?px;height:\d+(?:\.\d+)?px;([^\"]*)\"",
                f'style="width:{new_w}px;height:{new_h}px;background:{canvas_bg};"',
                svg,
                count=1,
            )
        elif "style=" not in open_svg_tag:
            svg = svg.replace(
                'viewBox="',
                f'style="width:{new_w}px;height:{new_h}px;background:{canvas_bg};" viewBox="',
                1,
            )

        defs_pos = svg.find("</defs>")
        search_from = defs_pos if defs_pos >= 0 else 0
        m_bg_rect = _FIRST_BG_RECT_RE.search(svg, pos=search_from, endpos=search_from + 1600)
        if m_bg_rect:
            svg = (
                svg[: m_bg_rect.start()]
                + f'<rect class="ap-canvas-bg" fill="{canvas_bg}" height="{new_h}" '
                f'style="stroke:none;stroke-width:1.0;" width="{new_w}" x="{new_x}" y="{new_y}"/>'
                + svg[m_bg_rect.end() :]
            )
        else:
            backdrop_rect_tag = (
                f'<rect class="ap-canvas-bg" fill="{canvas_bg}" height="{new_h}" '
                f'style="stroke:none;" width="{new_w}" x="{new_x}" y="{new_y}"/>'
            )

    # 6. Upgrade foreground cards with modern corner radii & shadow class
    svg = _upgrade_card_rects(svg)

    # 7. Pure SVG 1.1 multi-layer Figma-grade soft shadow filter (universal browser & Office/Figma compatibility)
    if is_dark:
        shadow_filter = (
            '<filter id="ap-card-shadow" x="-15%" y="-15%" width="130%" height="136%">'
            '<feGaussianBlur in="SourceAlpha" stdDeviation="3.2" result="blur1"/>'
            '<feOffset in="blur1" dx="0" dy="2.5" result="off1"/>'
            '<feColorMatrix in="off1" type="matrix" '
            'values="0 0 0 0 0.008  0 0 0 0 0.024  0 0 0 0 0.09  0 0 0 0.44 0" result="sh1"/>'
            '<feMerge><feMergeNode in="sh1"/><feMergeNode in="SourceGraphic"/></feMerge>'
            "</filter>"
        )
    else:
        shadow_filter = (
            '<filter id="ap-card-shadow" x="-15%" y="-15%" width="130%" height="136%">'
            '<feGaussianBlur in="SourceAlpha" stdDeviation="1.4" result="b1"/>'
            '<feOffset in="b1" dx="0" dy="1" result="o1"/>'
            '<feColorMatrix in="o1" type="matrix" '
            'values="0 0 0 0 0.059  0 0 0 0 0.09  0 0 0 0 0.165  0 0 0 0.045 0" result="s1"/>'
            '<feGaussianBlur in="SourceAlpha" stdDeviation="4.8" result="b2"/>'
            '<feOffset in="b2" dx="0" dy="3.5" result="o2"/>'
            '<feColorMatrix in="o2" type="matrix" '
            'values="0 0 0 0 0.059  0 0 0 0 0.09  0 0 0 0 0.165  0 0 0 0.055 0" result="s2"/>'
            '<feMerge><feMergeNode in="s2"/><feMergeNode in="s1"/><feMergeNode in="SourceGraphic"/></feMerge>'
            "</filter>"
        )

    css_rules = (
        "<style type=\"text/css\"><![CDATA["
        "svg{text-rendering:geometricPrecision;shape-rendering:geometricPrecision;-webkit-font-smoothing:antialiased;}"
        ".ap-card{filter:url(#ap-card-shadow);}"
        ".ap-zone-box{stroke-dasharray:5 4;}"
        "path[fill=\"none\"],g[id^=\"link_\"] path,g[id^=\"link_\"] line,line{stroke-linecap:round;stroke-linejoin:round;}"
        "polygon{stroke-linejoin:round;}"
        f"g[id^=\"link_\"] text{{paint-order:stroke fill;stroke:{pill_fill};stroke-width:3px;stroke-linecap:round;stroke-linejoin:round;}}"
        "text{letter-spacing:0.01em;}"
        "]]></style>"
    )

    injected_defs = f"<defs>{shadow_filter}{css_rules}</defs>"
    if "<defs/>" in svg:
        svg = svg.replace("<defs/>", injected_defs, 1)
    elif "<defs>" in svg:
        svg = svg.replace("<defs>", f"<defs>{shadow_filter}{css_rules}", 1)

    if backdrop_rect_tag:
        svg = svg.replace("<g>", f"<g>{backdrop_rect_tag}", 1)

    svg = svg.replace('preserveAspectRatio="none"', 'preserveAspectRatio="xMidYMid meet"', 1)
    svg = svg.replace("<svg ", '<svg data-ap-beautified="1" ', 1)
    return svg
