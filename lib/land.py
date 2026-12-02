"""Land-pattern check v1: a part's footprint pads against its datasheet land rows (docs/spec/labels.md "Footprint state").

The datasheet numbers stay where they are: ordinary [param.<key>] rows (kind "mechanical", unit "mm"), read from the
recommended land pattern drawing and cited like any row, so they enter the review ledger and get stamps. A [land] table
maps each measured quantity to the row that gives it (the drawing's letter labels need a meaning; the map records it):

  [land]
  pad_w = "land_b"    # quantity = "<param key>"
  pad_l = "land_c"
  pad_gap = "land_a"

Quantities (mm, measured from the footprint; "row" = a line of signal pads at one pitch):
  pad_count   numbered copper pads, the exposed pad included (a unitless row)
  pitch       centre-to-centre of adjacent pads in a row (a 2-pad part: its two pads)
  pad_gap     edge-to-edge of adjacent pads in a row (pitch - pad_w)
  pad_w       signal pad size along the row (the short side)
  pad_l       signal pad size across the row (the long side)
  row_span    centre-to-centre of opposite rows
  row_gap     inner edge-to-edge of opposite rows (row_span - pad_l)
  row_outer   outer edge-to-edge of opposite rows (row_span + pad_l)
  ep_w, ep_l  exposed pad size along x and y of the footprint
A row with min and max passes when the measured value is inside [min, max]; a typ-only row when it is within the
tolerance ([land] tol, default DEFAULT_TOL_MM). VERIFIED needs pad_w, pad_l, pitch or pad_gap, and (with two or more
rows) one of row_span, row_gap or row_outer, plus ep_w and ep_l when the footprint has an exposed pad.

Footprint measurement (deterministic): pads from the .kicad_mod (rotation 90/270 swaps the size); the exposed pad is a
single pad whose area is at least EP_AREA_RATIO times the median pad area; signal pads are the rest. A signal pad's long
side points across its row. v1 supports footprints whose signal pads share one non-square size, one pitch and one row
span; anything else is reported as not supported by v1 and leaves the state UNCHECKED.
Stdlib only.
"""

import statistics
from pathlib import Path

from . import kicad

QUANTITIES = ("pad_count", "pitch", "pad_gap", "pad_w", "pad_l", "row_span", "row_gap", "row_outer", "ep_w", "ep_l")
# DESIGN CHOICE: 0.01 mm, the resolution a datasheet land drawing prints and vendor files round to.
DEFAULT_TOL_MM = 0.01
# DESIGN CHOICE: a pad 4x the median area is an exposed/thermal pad, not a signal pad (QFN/SON/PowerPAK EPs are >10x).
EP_AREA_RATIO = 4.0
_EPS = 1e-6

VERIFIED, DIFF, PLACEHOLDER, UNCHECKED = "VERIFIED", "DIFF", "PLACEHOLDER", "UNCHECKED"


def pads(path):
    """[(number, x, y, w, h)] for every numbered pad (w along x and h along y after rotation), in file order."""
    out = []
    for pad in kicad.find_all(kicad.read(path), "pad"):
        if len(pad) < 2 or pad[1] == "":
            continue
        at = next((c for c in pad if isinstance(c, list) and c and c[0] == "at"), None)
        size = next((c for c in pad if isinstance(c, list) and c and c[0] == "size"), None)
        if not at or not size or len(at) < 3 or len(size) < 3:
            continue
        x, y = float(at[1]), float(at[2])
        rot = float(at[3]) % 180 if len(at) > 3 else 0.0
        w, h = float(size[1]), float(size[2])
        if abs(rot - 90) < 1:
            w, h = h, w
        out.append((pad[1], x, y, w, h))
    return out


def _rows(sig):
    """[(direction, coordinate, pads)]: a pad longer in y than in x sits in a horizontal row (grouped by y), one longer in
    x in a vertical row (grouped by x). Square pads cannot be placed (v1)."""
    rows = {}
    for p in sig:
        _, x, y, w, h = p
        if abs(w - h) < _EPS:
            return None
        key = ("h", round(y, 4)) if h > w else ("v", round(x, 4))
        rows.setdefault(key, []).append(p)
    return [(d, k, v) for (d, k), v in sorted(rows.items())]


def measure(path):
    """(dims, problems): dims has the QUANTITIES measured from the footprint; problems lists why v1 cannot measure."""
    ps = pads(path)
    if not ps:
        return {}, ["no numbered pads"]
    areas = [w * h for _, _, _, w, h in ps]
    med = statistics.median(areas)
    big = [p for p, a in zip(ps, areas) if a >= EP_AREA_RATIO * med]
    if len(big) > 1:
        return {"pad_count": len(ps)}, [f"{len(big)} large pads; v1 knows one exposed pad at most"]
    ep = big[0] if big else None
    sig = [p for p in ps if p is not ep]
    dims = {"pad_count": len(ps)}
    if ep:
        dims["ep_w"], dims["ep_l"] = ep[3], ep[4]
    rows = _rows(sig)
    if rows is None:
        return dims, ["square signal pads; v1 cannot tell the row direction"]
    sizes = {(round(min(w, h), 4), round(max(w, h), 4)) for _, _, _, w, h in sig}
    if len(sizes) != 1:
        return dims, [f"{len(sizes)} signal pad sizes; v1 needs one"]
    dims["pad_w"], dims["pad_l"] = next(iter(sizes))
    pitches = set()
    for d, _, members in rows:
        coords = sorted(m[1] if d == "h" else m[2] for m in members)
        pitches |= {round(b - a, 4) for a, b in zip(coords, coords[1:])}
    if len(pitches) > 1:
        return dims, [f"signal pad pitch not uniform: {sorted(pitches)}"]
    if pitches:
        dims["pitch"] = pitches.pop()
        dims["pad_gap"] = round(dims["pitch"] - dims["pad_w"], 4)
    spans = {}
    for d, k, _ in rows:
        spans.setdefault(d, []).append(k)
    span = {round(max(v) - min(v), 4) for v in spans.values() if len(v) > 1}
    if len(span) > 1:
        return dims, [f"row spans differ by side: {sorted(span)}"]
    if span:
        dims["row_span"] = span.pop()
        dims["row_gap"] = round(dims["row_span"] - dims["pad_l"], 4)
        dims["row_outer"] = round(dims["row_span"] + dims["pad_l"], 4)
    return dims, []


def land_map(data):
    """{quantity: param key} from component.toml's [land] table (tol is not a quantity)."""
    return {q: k for q, k in (data.get("land") or {}).items() if q in QUANTITIES}


def _passes(t, got, tol):
    """(ok, wanted text) for one param row against a measured value."""
    if "min" in t and "max" in t:
        lo, hi = float(t["min"]), float(t["max"])
        return lo - _EPS <= got <= hi + _EPS, f"{lo:g} to {hi:g}"
    want = float(t["typ"])
    return abs(want - got) <= tol + _EPS, f"{want:g} +/- {tol:g}"


def check(folder, data):
    """(state, findings) for one part directory; data is the parsed component.toml.
    UNCHECKED: no [land] map (or it is incomplete, or v1 cannot measure); PLACEHOLDER: a stock KiCad footprint and no
    [land] map; DIFF: a mapped row and the footprint differ (findings list each); VERIFIED: every mapped row passes."""
    folder = Path(folder)
    part, params = data.get("part") or {}, data.get("param") or {}
    fp = folder / part.get("kicad_footprint", "")
    stock = str(part.get("footprint_source", "")).startswith("kicad-stock:")
    if not part.get("kicad_footprint") or not fp.is_file():
        return UNCHECKED, ["no footprint file"]
    mapping = land_map(data)
    if not mapping:
        return (PLACEHOLDER, [f"stock footprint {part['footprint_source'][len('kicad-stock:'):]}, no [land] map"]) if stock \
            else (UNCHECKED, ["no [land] map to datasheet land rows"])
    bad = sorted(q for q, k in mapping.items() if not isinstance(params.get(k), dict))
    if bad:
        return UNCHECKED, ["[land] names a missing row: " + ", ".join(f"{q} = {mapping[q]}" for q in bad)]
    dims, problems = measure(fp)
    if problems:
        return UNCHECKED, ["land check v1: " + p for p in problems]
    need = [("pad_w",), ("pad_l",), ("pitch", "pad_gap")]
    if "row_span" in dims:
        need.append(("row_span", "row_gap", "row_outer"))
    if "ep_w" in dims:
        need += [("ep_w",), ("ep_l",)]
    missing = [" or ".join(n) for n in need if not any(q in mapping for q in n)]
    if missing:
        return UNCHECKED, ["[land] map incomplete: " + ", ".join(missing)]
    tol = float((data.get("land") or {}).get("tol", DEFAULT_TOL_MM))
    diffs = []
    for q, k in sorted(mapping.items()):
        got = dims.get(q)
        if got is None:
            diffs.append(f"{q} ({k}): the footprint has none")
            continue
        ok, want = _passes(params[k], got, 0 if q == "pad_count" else tol)
        if not ok:
            diffs.append(f"{q} ({k}): datasheet {want}, footprint {got:g}")
    return (DIFF, diffs) if diffs else (VERIFIED, [])
