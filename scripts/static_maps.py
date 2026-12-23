"""Maps as image files (/maps/places/<slug>.svg, /maps/journeys/<id>.svg),
drawn the way web/map.js draws them in the reader, so that a place's page
and a journey's page have a map a search engine can see and index as an
image, and that shows before any script runs.

The projection, framing and marks follow web/map.js (frame, path, xy,
draw, drawJourney); the colours are web/style.css's .pmap-* rules at the
light theme, with a dark set for readers whose system is dark. Land, lakes
and rivers are data/basemap.json (Natural Earth, public domain); places
are OpenBible.info's (CC BY 4.0), credited in the image's <desc>.
"""
import math
from html import escape

W, H = 400, 280

ACCENT, PAPER = "#3f3d9a", "#f4eee3"
FONT = 'font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif"'
# Each mark's look as SVG attributes, not a <style> element, which the
# site's Content-Security-Policy (style-src-elem) would block where the
# file is opened on its own.
LOOK = {
    "sea": 'fill="#d5e0e2"',
    "land": 'fill="#f4eee3" stroke="#c2b597" stroke-width=".6"',
    "lake": 'fill="#d5e0e2" stroke="#a9c3d1" stroke-width=".6"',
    "river": 'fill="none" stroke="#8fb0c3" stroke-width="1.4"',
    "other": 'fill="#6e6358" opacity=".55"',
    "site": f'fill="{ACCENT}"',
    "unsure": f'fill="{ACCENT}" fill-opacity=".14" stroke="{ACCENT}" stroke-width="1.6" stroke-dasharray="3 2"',
    "route": f'fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round" opacity=".8"',
    "route-unsure": f'fill="none" stroke="{ACCENT}" stroke-width="2" stroke-linejoin="round" opacity=".8" '
                    'stroke-dasharray="6 4"',
    "stop": f'fill="{ACCENT}" stroke="{PAPER}" stroke-width="1.5"',
    "stop-unsure": f'fill="{PAPER}" stroke="{ACCENT}" stroke-dasharray="3 2"',
    "num": f'font-size="9.5" font-weight="700" fill="{PAPER}" text-anchor="middle" {FONT}',
    "num-unsure": f'font-size="9.5" font-weight="700" fill="{ACCENT}" text-anchor="middle" {FONT}',
    "name": f'font-size="13" font-weight="700" fill="{ACCENT}" {FONT}',
    "jname": f'font-size="11" font-weight="700" fill="{ACCENT}" {FONT}',
    "other-name": f'font-size="10.5" fill="#6e6358" {FONT}',
}
# Names sit on a halo of the land's colour, so a coast or river under them
# doesn't hide them.
HALO = f'stroke="{PAPER}" stroke-width="3" stroke-linejoin="round" paint-order="stroke"'


def frame(points):
    """The area to show around points ((lon, lat) pairs): at least about 145
    km across, padded, in the map's proportions (map.js frame)."""
    w = min(p[0] for p in points)
    e = max(p[0] for p in points)
    s = min(p[1] for p in points)
    n = max(p[1] for p in points)
    mid = (s + n) / 2
    k = math.cos(mid * math.pi / 180)
    cx = (w + e) / 2
    span_y = max((n - s) * 1.5, ((e - w) * k * 1.5) * H / W, 1.3)
    span_x = span_y * W / H / k
    return {"w": cx - span_x / 2, "e": cx + span_x / 2, "s": mid - span_y / 2, "n": mid + span_y / 2}


def xy(at, f):
    return ((at[0] - f["w"]) * W / (f["e"] - f["w"]), (f["n"] - at[1]) * H / (f["n"] - f["s"]))


def _box(flat):
    xs, ys = flat[0::2], flat[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def _overlaps(b, f):
    return b[0] <= f["e"] and b[2] >= f["w"] and b[1] <= f["n"] and b[3] >= f["s"]


def _path(flat, f, close):
    sx, sy = W / (f["e"] - f["w"]), H / (f["n"] - f["s"])
    d = "".join(f'{"L" if i else "M"}{(flat[i] - f["w"]) * sx:.1f},{(f["n"] - flat[i + 1]) * sy:.1f}'
                for i in range(0, len(flat), 2))
    return d + "Z" if close else d


def _clip_polygon(flat, box):
    """flat cut to box (west, south, east, north), Sutherland-Hodgman: a
    coastline that runs far beyond the map need not be in the file."""
    pts = list(zip(flat[0::2], flat[1::2]))
    for axis, limit, keep_less in ((0, box[0], False), (0, box[2], True), (1, box[1], False), (1, box[3], True)):
        if not pts:
            break

        def inside(p, axis=axis, limit=limit, keep_less=keep_less):
            return p[axis] <= limit if keep_less else p[axis] >= limit

        def cross(a, b, axis=axis, limit=limit):
            t = (limit - a[axis]) / (b[axis] - a[axis])
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))

        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cross(prev, cur))
        pts = out
    return [c for p in pts for c in p]


def _clip_line(flat, box):
    """A river's runs that come into box, each with a point either side."""
    pts = list(zip(flat[0::2], flat[1::2]))
    near = [box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in pts]
    keep = [near[i] or (i and near[i - 1]) or (i + 1 < len(pts) and near[i + 1]) for i in range(len(pts))]
    runs, run = [], []
    for p, k in zip(pts, keep):
        if k:
            run.append(p)
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    return [[c for p in r for c in p] for r in runs if len(r) > 1]


def _base(basemap, f):
    out = [f'<rect {LOOK["sea"]} width="{W}" height="{H}"/>']
    # A little beyond the frame, so no cut edge shows.
    padx, pady = (f["e"] - f["w"]) * .05, (f["n"] - f["s"]) * .05
    box = (f["w"] - padx, f["s"] - pady, f["e"] + padx, f["n"] + pady)
    for kind, cls in (("land", "land"), ("lakes", "lake")):
        for shape in basemap[kind]:
            if _overlaps(_box(shape), f):
                cut = _clip_polygon(shape, box)
                if len(cut) >= 6:
                    out.append(f'<path {LOOK[cls]} d="{_path(cut, f, True)}"/>')
    for shape in basemap["rivers"]:
        if _overlaps(_box(shape), f):
            out += [f'<path {LOOK["river"]} d="{_path(run, f, False)}"/>' for run in _clip_line(shape, box)]
    return out


def _label(x, y, text, cls, gap):
    """A name beside its point, or on its left where it would run off."""
    right = gap and x + gap + len(text) * 7 > W
    tx = (x - gap if right else x + gap) if gap else x
    anchor = ' text-anchor="end"' if right else ""
    return f'<text {LOOK[cls]} {HALO} x="{tx:.1f}" y="{y:.1f}"{anchor}>{escape(text)}</text>'


def _svg(title, desc, parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<title>{escape(title)}</title><desc>{escape(desc)}</desc>'
            + "".join(parts) + "</svg>\n")


def _hits(box, taken):
    return any(box[0] < b[2] and box[2] > b[0] and box[1] < b[3] and box[3] > b[1] for b in taken)


def place_svg(basemap, place, others, title, credit):
    """A place's map: its site (a dot, or a dashed ring where OpenBible.info
    is unsure) and, faintly, the known sites around it, nearest first,
    leaving out any whose name would run into one already placed. place
    and others: {"title", "at", "sure"}."""
    f = frame([place["at"]])
    parts = _base(basemap, f)
    x0, y0 = xy(place["at"], f)
    gap = 9 if place["sure"] else 14
    taken = [(x0 - 12, y0 - 12, x0 + gap + len(place["title"]) * 8.5, y0 + 12)]
    marks = []
    seen = {place["title"]}
    for p in sorted(others, key=lambda p: (xy(p["at"], f)[0] - x0) ** 2 + (xy(p["at"], f)[1] - y0) ** 2):
        x, y = xy(p["at"], f)
        if p["title"] in seen or not (8 < x < W - 8 and 8 < y < H - 8):
            continue
        seen.add(p["title"])
        width = len(p["title"]) * 6.2
        right = x + 5 + width > W
        box = (x - width - 8 if right else x - 4, y - 7, x + 4 if right else x + 8 + width, y + 8)
        if _hits(box, taken):
            continue
        taken.append(box)
        marks += [f'<circle {LOOK["other"]} cx="{x:.1f}" cy="{y:.1f}" r="2.5"/>',
                  _label(x, y + 4, p["title"], "other-name", 5)]
    parts += marks
    if place["sure"]:
        parts.append(f'<circle {LOOK["site"]} cx="{x0:.1f}" cy="{y0:.1f}" r="5"/>')
    else:
        parts += [f'<circle {LOOK["unsure"]} cx="{x0:.1f}" cy="{y0:.1f}" r="10"/>',
                  f'<circle {LOOK["site"]} cx="{x0:.1f}" cy="{y0:.1f}" r="2.5"/>']
    parts.append(_label(x0, y0 + 4, place["title"], "name", gap))
    return _svg(title, credit, parts)


def journey_svg(basemap, stops, uncertain, title, credit):
    """A journey's map: its stops joined in order and numbered; a place
    visited twice has one mark, with the later numbers by its name
    (map.js drawJourney)."""
    f = frame([s["at"] for s in stops])
    parts = _base(basemap, f)
    d = "".join(f'{"L" if i else "M"}{x:.1f},{y:.1f}' for i, (x, y) in enumerate(xy(s["at"], f) for s in stops))
    parts.append(f'<path {LOOK["route-unsure" if uncertain else "route"]} d="{d}"/>')
    marks = {}
    for i, s in enumerate(stops, 1):
        marks.setdefault(tuple(s["at"]), (s, []))[1].append(i)
    for s, numbers in marks.values():
        x, y = xy(s["at"], f)
        mark, num = (LOOK["stop"], LOOK["num"]) if s["sure"] else (LOOK["stop-unsure"], LOOK["num-unsure"])
        parts += [f'<circle {mark} cx="{x:.1f}" cy="{y:.1f}" r="8"/>',
                  f'<text {num} x="{x:.1f}" y="{y + 3.5:.1f}">{numbers[0]}</text>']
        name = s["title"] + (f' ({", ".join(map(str, numbers[1:]))})' if len(numbers) > 1 else "")
        parts.append(_label(x, y + 4, name, "jname", 11))
    return _svg(title, credit, parts)
