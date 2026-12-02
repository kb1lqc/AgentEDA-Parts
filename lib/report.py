"""Markdown tables and PNG plots of worst-case results."""

import matplotlib

matplotlib.use("Agg")  # no window; write files only
import matplotlib.pyplot as plt

from .units import eng_scale
from .wca import sweep


def _cells(p):
    """(min, typ, max, unit) strings for one Param, sharing one engineering prefix."""
    values = [p.min, p.typ, p.max]
    divisor, unit = eng_scale(values, p.unit)
    nums = ["-" if v is None else f"{v / divisor:.4g}" for v in values]
    return nums + [unit]


def table(rows):
    """GitHub markdown table. rows = [(name, Param, notes), ...]."""
    lines = ["| Name | Min | Typ | Max | Unit | Notes |", "|---|---|---|---|---|---|"]
    for name, p, notes in rows:
        lo, typ, hi, unit = _cells(p)
        lines.append(f"| {name} | {lo} | {typ} | {hi} | {unit} | {notes} |")
    return "\n".join(lines) + "\n"


def plot_band(fn, name, values, out_png, xlabel="", ylabel="", title="", **kwargs):
    """Sweep input `name` over values and save min/typ/max curves to out_png. Returns out_png."""
    points = sweep(fn, name, values, **kwargs)
    xs = [x for x, _ in points]
    fig, ax = plt.subplots()
    for field, style in (("min", "r--"), ("typ", "k-"), ("max", "b--")):
        ys = [getattr(p, field) for _, p in points]
        if all(y is not None for y in ys):
            ax.plot(xs, ys, style, label=field)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(True)
    ax.legend()
    fig.savefig(out_png, dpi=120)
    plt.close(fig)
    return out_png


def verdict(ok):
    """'PASS' or 'FAIL'. How far the inputs behind a PASS are checked is the report's label (label_section,
    docs/spec/labels.md), not a word in the verdict."""
    return "PASS" if ok else "FAIL"


def label(extra_draft=(), unstamped_formulas=0, **kw):
    """lib.label.composite of every row read so far (call it after the analysis has read every input)."""
    from .component import read_rows
    from .label import composite
    return composite(read_rows(), extra_draft=extra_draft, unstamped_formulas=unstamped_formulas, **kw)


def label_section(extra_draft=(), unstamped_formulas=0, **kw):
    """Markdown lines for the report: the label line (docs/spec/labels.md), why it is not higher, and per-part labels."""
    from .label import line
    lab = label(extra_draft, unstamped_formulas, **kw)
    lines = ["## Label", "", f"**{line(lab)}**", ""]
    if lab["reasons"]:
        lines += [f"Not higher because: {'; '.join(lab['reasons'])}.", ""]
    if lab["parts"]:
        lines += ["| Part | Maturity | Footprint | Why not higher |", "|---|---|---|---|"]
        lines += [f"| {v} | {p['maturity']} | {p['footprint']} | {'; '.join(p['reasons']) or '-'} |"
                  for v, p in sorted(lab["parts"].items())]
        lines.append("")
    return lines


def inputs_section():
    """Markdown lines for the report: how many library rows the analysis read and which have no `verified` stamp."""
    from .component import unverified_inputs, used_inputs
    used, unv = used_inputs(), unverified_inputs()
    lines = ["## Input verification", ""]
    if not unv:
        lines.append(f"{len(used)} library rows read; every one carries a `verified` stamp (an independent check against "
                     "the datasheet page image, or a machine-readable manufacturer export).")
    else:
        lines.append(f"{len(used)} library rows read; {len(unv)} have no `verified` stamp, so the label is below "
                     "REVIEWED:")
        lines += [""] + [f"- `{k}`" for k in unv]
    return lines + [""]
