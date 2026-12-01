"""Build the KOSIS icon set (T3-75) from geometry: solid bodies with knocked-out detail, like the logo's calculator,
and a 2px monoline for line glyphs, like the logo's outline.

Each icon is shapely geometry on a 24px grid, unioned and differenced, then written as one evenodd path.
Usage (from the repo root): uv run --with shapely python scripts/icons/build_icons.py
Writes frontend/assets/icons/<kebab>.svg (the asset files) and frontend/components/icons/index.ts (the React exports).
"""

import math
from pathlib import Path

from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import unary_union

Q = 6  # quad segments per quarter circle
W = 2.0  # line weight
GAP = 1.25  # knockout gap between two solid parts


def D(cx, cy, r):
    return Point(cx, cy).buffer(r, quad_segs=Q)


def R(x, y, w, h, r=2.5):
    r = min(r, w / 2, h / 2)
    if r <= 0:
        return box(x, y, x + w, y + h)
    return box(x + r, y + r, x + w - r, y + h - r).buffer(r, quad_segs=Q)


def L(*pts, w=W):
    return LineString(pts).buffer(w / 2, quad_segs=Q, cap_style="round", join_style="round")


def P(*pts, r=0.0):
    poly = Polygon(pts)
    return poly.buffer(-r, join_style="mitre").buffer(r, quad_segs=Q) if r else poly


def arc_pts(cx, cy, r, a0, a1, n=32):
    """Points on a circle; angles in degrees, 0 = right, 90 = up (screen y grows down)."""
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy - r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def A(cx, cy, r, a0, a1, w=W):
    return L(*arc_pts(cx, cy, r, a0, a1), w=w)


def ring(cx, cy, r, w=W):
    return D(cx, cy, r) - D(cx, cy, r - w)


def outline(x, y, w, h, r=3, t=W):
    return R(x, y, w, h, r) - R(x + t, y + t, w - 2 * t, h - 2 * t, max(r - t, 0.6))


def gap(shape, g=GAP):
    return shape.buffer(g, quad_segs=Q)


def flip_y(g):
    return affinity.scale(g, 1, -1, origin=(12, 12))


def flip_x(g):
    return affinity.scale(g, -1, 1, origin=(12, 12))


def rot(g, deg):
    return affinity.rotate(g, -deg, origin=(12, 12))


# ── shared parts ─────────────────────────────────────────────────────────────
def bubble():
    return R(3, 3.5, 18, 13.5, 3.5) | P((6.5, 16), (6.5, 21), (12.5, 16))


def user(dx=0.0):
    head = D(10 + dx, 7.5, 4.2)
    body = R(2.5 + dx, 13.5, 15, 12, 5.5) & box(0, 0, 24, 21)
    return head | body


def shield():
    return P((12, 2.2), (20.2, 5.2), (20.2, 11), (19.2, 15), (16.2, 18.7), (12, 21.8), (7.8, 18.7), (4.8, 15), (3.8, 11), (3.8, 5.2), r=1.2)


def check(a, b, c, w=W):
    return L(a, b, c, w=w)


def cross(cx, cy, s, w=W):
    return L((cx - s, cy - s), (cx + s, cy + s), w=w) | L((cx + s, cy - s), (cx - s, cy + s), w=w)


def gear(cx, cy, r_body, r_tooth, n=8, tw=3.4, hole=2.6):
    g = D(cx, cy, r_body)
    for i in range(n):
        tooth = R(cx - tw / 2, cy - r_tooth, tw, r_tooth, 1.0)
        g = g | affinity.rotate(tooth, 360 * i / n, origin=(cx, cy))
    return g - D(cx, cy, hole)


def arrow_head(tip, direction_deg, size=4.5, w=W):
    tx, ty = tip
    a = math.radians(direction_deg)
    pts = []
    for s in (+1, -1):
        b = a + math.pi + s * math.radians(45)
        pts.append((tx + size * math.cos(b), ty - size * math.sin(b)))
    return L(pts[0], tip, pts[1], w=w)


# ── the icons (lucide names, so call sites keep their names) ────────────────
def icons():
    I = {}
    # line glyphs
    I["Check"] = check((4.5, 12.5), (9.5, 17.5), (19.5, 7), w=2.5)
    I["X"] = cross(12, 12, 6, w=2.25)
    I["ChevronRight"] = L((9, 5.5), (15.5, 12), (9, 18.5), w=2.25)
    I["ChevronLeft"] = flip_x(I["ChevronRight"])
    I["ChevronDown"] = rot(I["ChevronRight"], -90)
    I["ArrowRight"] = L((4, 12), (19.5, 12)) | arrow_head((19.5, 12), 0, 6.5)
    I["ArrowLeft"] = flip_x(I["ArrowRight"])
    I["ArrowUp"] = rot(I["ArrowRight"], 90)
    I["ArrowUpRight"] = L((6.5, 17.5), (17.5, 6.5)) | L((8, 6.5), (17.5, 6.5), (17.5, 16))
    I["Menu"] = L((4, 6.5), (20, 6.5), w=2.25) | L((4, 12), (20, 12), w=2.25) | L((4, 17.5), (14, 17.5), w=2.25)
    I["MoreHorizontal"] = D(5, 12, 2) | D(12, 12, 2) | D(19, 12, 2)
    I["Activity"] = L((2.5, 12.5), (6.5, 12.5), (9.5, 5), (14.5, 19), (17.5, 12.5), (21.5, 12.5))
    I["TrendingUp"] = L((2.5, 17.5), (9, 11), (13, 15), (20.5, 7.5)) | L((14.5, 7), (21, 7), (21, 13.5))
    I["TrendingDown"] = flip_y(I["TrendingUp"])
    I["Loader2"] = A(12, 12, 8.5, 90, -180, w=2.5)
    end = arc_pts(12, 12, 8.4, 100, 100, 1)[0]
    I["RotateCw"] = A(12, 12, 8.4, 40, -260) | arrow_head(end, 10, 4.2)  # travels clockwise, head at the end points along it
    I["RotateCcw"] = flip_x(I["RotateCw"])
    I["Sigma"] = L((17.5, 4.5), (6, 4.5), (12.5, 12), (6, 19.5), (17.5, 19.5), w=2.4)
    I["Cloud"] = (D(8, 14.5, 5) | D(13.5, 10.5, 6.3) | D(18, 15, 4.2) | R(3, 14.5, 19.2, 5.5, 2.75)) & box(0, 0, 24, 20)

    # solid bodies with knockouts
    lens = D(10.5, 10.5, 7.5)
    handle = L((16, 16), (20.5, 20.5), w=3.2)
    I["Search"] = (lens - D(10.5, 10.5, 4.6)) | handle
    I["SearchX"] = (lens - cross(10.5, 10.5, 2.6, w=1.9)) | handle
    clock = D(13, 13, 8)
    sweep = A(12, 12, 9.4, 155, -200)  # clockwise from upper left, open over the top-left
    I["History"] = (D(12, 12, 6.3) - L((12, 8.6), (12, 12), (14.4, 13.4), w=1.7)) | sweep | arrow_head(tuple(arc_pts(12, 12, 9.4, 155, 155, 1)[0]), 155 + 90, 3.6)
    b = bubble()
    I["MessageSquare"] = b - R(7, 7.2, 10, 1.9, 0.95) - R(7, 11, 6, 1.9, 0.95)
    I["MessageSquarePlus"] = b - L((12, 6.8), (12, 13.6), w=1.9) - L((8.6, 10.2), (15.4, 10.2), w=1.9)
    I["MessageSquareOff"] = (b - gap(L((3, 3), (21, 21)), 1.4)) | L((3, 3), (21, 21))
    I["Settings"] = gear(12, 12, 7, 10.2)
    door = R(3, 3, 10, 18, 2.5) - D(10, 12.5, 1.2)
    I["LogOut"] = door | L((15.5, 12), (21, 12)) | arrow_head((21, 12), 0, 4)
    box_out = outline(3, 5.5, 15.5, 15.5, 3) - R(11, 2, 12, 11.5, 0)
    I["ExternalLink"] = box_out | L((10.5, 13.5), (20, 4)) | L((13.5, 4), (20, 4), (20, 10.5))
    front = R(8.5, 8.5, 12.5, 12.5, 2.5)
    back = outline(3, 3, 12.5, 12.5, 2.5) - gap(front, 1.3)
    I["Copy"] = front | back
    body = P((5.5, 8.5), (18.5, 8.5), (17.4, 20.5), (6.6, 20.5), r=1.2)
    I["Trash2"] = (body - R(9.2, 11.2, 1.8, 6.5, 0.9) - R(13, 11.2, 1.8, 6.5, 0.9)) | L((3.5, 6), (20.5, 6)) | L((9, 5.5), (9, 3.2), (15, 3.2), (15, 5.5), w=1.8)
    disk = D(12, 12, 9.75)
    I["CircleAlert"] = disk - L((12, 6.8), (12, 12.6), w=2.2) - D(12, 16.6, 1.35)
    I["Info"] = disk - L((12, 11.2), (12, 17), w=2.2) - D(12, 7.6, 1.35)
    q = arc_pts(12, 9.6, 2.9, 165, -55, 20)
    I["HelpCircle"] = disk - L(*q, (12, 13.6), w=2.1) - D(12, 17.1, 1.3)
    I["CircleCheck"] = disk - check((7.3, 12.2), (10.6, 15.4), (16.6, 9.2), w=2.2)
    I["CircleSlash"] = ring(12, 12, 9.5, 2.2) | L((5.8, 18.2), (18.2, 5.8), w=2.2)
    I["Ban"] = ring(12, 12, 9.5, 2.2) | L((5.8, 5.8), (18.2, 18.2), w=2.2)
    tri = P((12, 2.2), (22.3, 20.8), (1.7, 20.8), r=2.2)
    I["TriangleAlert"] = tri - L((12, 9), (12, 13.6), w=2.1) - D(12, 17, 1.3)
    I["AlertTriangle"] = I["TriangleAlert"]
    palm = P((8.5, 10), (11.4, 3.6), (13.2, 3.2), (14.7, 4.6), (14.2, 9.4), (19.6, 9.4), (21.3, 11.4), (19.7, 19.7), (17.8, 21), (8.5, 21), r=1.0)
    I["ThumbsUp"] = R(2.5, 10, 4.6, 11, 1.4) | palm
    I["ThumbsDown"] = flip_y(I["ThumbsUp"])
    u = user()
    xm = cross(18.6, 11.2, 2.5)
    I["User"] = u
    I["UserX"] = (user(-1) - gap(xm, 1.3)) | xm
    cog = gear(18, 17, 2.8, 4.6, n=6, tw=2.4, hole=1.2)
    I["UserCog"] = (user(-1) - gap(D(18, 17, 4.6), 1.1)) | cog
    I["Lock"] = (R(4, 10.5, 16, 11, 3) - D(12, 15, 1.7) - R(11.15, 15.3, 1.7, 3.2, 0.85)) | L((7.5, 10.8), *arc_pts(12, 7.5, 4.5, 180, 0, 16), (16.5, 10.8), w=2.2)
    sh = shield()
    I["ShieldCheck"] = sh - check((8.2, 12), (11, 14.8), (16, 9.4), w=2.1)
    I["ShieldX"] = sh - cross(12, 11.8, 3, w=2.1)
    I["Target"] = ring(12, 12, 9.8, 2.1) | ring(12, 12, 5.9, 2.1) | D(12, 12, 1.9)
    t = R(3, 3.5, 18, 17, 3)
    for cx in (5, 12.75):
        for cy in (9.3, 14.7):
            t = t - R(cx, cy, 6.25, 3.9, 1)
    I["Table2"] = t
    I["Square"] = R(5, 5, 14, 14, 3)
    frame = outline(3, 3, 18, 18, 3) | R(3, 3, 7.5, 18, 3)
    I["PanelLeftClose"] = frame | L((16.3, 8.6), (13, 12), (16.3, 15.4))
    I["PanelLeftOpen"] = frame | L((13.5, 8.6), (16.8, 12), (13.5, 15.4))
    I["LayoutDashboard"] = R(3, 3, 8, 10, 2.2) | R(13, 3, 8, 6, 2.2) | R(13, 11, 8, 10, 2.2) | R(3, 15, 8, 6, 2.2)
    I["ListChecks"] = check((3, 6.2), (5, 8.2), (8.6, 4.6)) | check((3, 13.2), (5, 15.2), (8.6, 11.6)) | L((12, 6.4), (21, 6.4)) | L((12, 13.4), (21, 13.4)) | L((4, 19.5), (21, 19.5))
    I["ListX"] = L((3, 5.5), (21, 5.5)) | L((3, 11.5), (13, 11.5)) | L((3, 17.5), (11, 17.5)) | cross(18, 16, 2.6)
    tray = P((6.2, 3.5), (17.8, 3.5), (21.5, 12), (21.5, 18.5), (19, 21), (5, 21), (2.5, 18.5), (2.5, 12), r=1.5)
    opening = P((7.6, 5.6), (16.4, 5.6), (19.2, 11.2), (15.6, 11.2), (14.2, 13.8), (9.8, 13.8), (8.4, 11.2), (4.8, 11.2), r=0.6)
    I["Inbox"] = tray - opening
    I["House"] = P((12, 2.6), (21.2, 10.2), (21.2, 21), (2.8, 21), (2.8, 10.2), r=1.6) - R(9.8, 14, 4.4, 9, 1.4)
    I["WifiOff"] = (A(12, 20, 15, 58, 122, 2.2) | A(12, 20, 10, 52, 128, 2.2) | A(12, 20, 5, 45, 135, 2.2) | D(12, 19.2, 1.5)) - gap(L((3.5, 2.5), (20.5, 21)), 1.3) | L((3.5, 2.5), (20.5, 21))
    phone = R(15, 8.5, 7, 13, 2)
    monitor = (R(2, 3.5, 16, 11, 2.2) | L((10, 14), (10, 18)) | L((6.5, 18.6), (13, 18.6))) - gap(phone, 1.3)
    I["MonitorSmartphone"] = monitor | (phone - R(17.2, 18, 2.6, 1.3, 0.65))
    pan_l = D(5.5, 12.5, 3.6) & box(0, 12.5, 24, 24)
    pan_r = D(18.5, 12.5, 3.6) & box(0, 12.5, 24, 24)
    I["Scale"] = L((12, 3.5), (12, 20)) | L((7.5, 20.5), (16.5, 20.5)) | L((4, 6.8), (20, 6.8)) | pan_l | pan_r | L((5.5, 7), (2.6, 12.4), w=1.6) | L((5.5, 7), (8.4, 12.4), w=1.6) | L((18.5, 7), (15.6, 12.4), w=1.6) | L((18.5, 7), (21.4, 12.4), w=1.6)
    rings = L((8, 2.3), (8, 6.3), w=2.2) | L((16, 2.3), (16, 6.3), w=2.2)
    I["CalendarX2"] = ((R(3, 4.5, 18, 16.5, 3) - cross(12, 14.3, 2.6, w=1.9)) - gap(rings, 1.2)) | rings
    I["ChartNoAxesColumn"] = R(3.5, 12, 4.4, 9, 1.6) | R(9.8, 3.5, 4.4, 17.5, 1.6) | R(16.1, 8.5, 4.4, 12.5, 1.6)
    k1 = R(12.2, 3.4, 4.6, 7.2, 2.3)
    k2 = R(6.2, 13.4, 4.6, 7.2, 2.3)
    I["SlidersHorizontal"] = ((L((3, 7), (21, 7)) | L((3, 17), (21, 17))) - gap(k1 | k2, 1.2)) | k1 | k2
    return I


def to_path(geom) -> str:
    geom = geom.simplify(0.03)
    polys = geom.geoms if isinstance(geom, MultiPolygon) else [geom] if isinstance(geom, Polygon) else [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    parts = []
    for p in polys:
        for ring_ in [p.exterior, *p.interiors]:
            c = list(ring_.coords)[:-1]
            parts.append("M" + "L".join(f"{x:.2f} {y:.2f}".replace(".00", "") for x, y in c) + "Z")
    return "".join(parts)


def kebab(name):
    return "".join("-" + ch.lower() if ch.isupper() and i else ch.lower() for i, ch in enumerate(name)).replace("2", "-2").replace("--", "-")


ROOT = Path(__file__).resolve().parents[2] / "frontend"


def main():
    svg_dir, ts_file = ROOT / "assets" / "icons", ROOT / "components" / "icons" / "index.ts"
    svg_dir.mkdir(parents=True, exist_ok=True)
    paths = {n: to_path(g) for n, g in icons().items()}
    for n, d in paths.items():
        (svg_dir / f"{kebab(n)}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="{d}"/></svg>\n'
        )
    lines = [
        "// GENERATED by scripts/icons/build_icons.py — do not edit by hand. KOSIS icon set (T3-75): solid bodies with",
        "// knocked-out detail and a 2px monoline, drawn to sit with the logo symbol. Names match lucide-react's so call",
        "// sites only change their import.",
        'import { createIcon } from "./create-icon";',
        "",
        'export type { IconProps, KosisIcon } from "./create-icon";',
        "",
    ]
    for n in sorted(paths):
        lines.append(f'export const {n} = createIcon("{kebab(n)}", "{paths[n]}");')
    lines += ["export const XIcon = X;", ""]
    ts_file.write_text("\n".join(lines))
    print(len(paths), "icons")


if __name__ == "__main__":
    main()
