"""Python builder for myIO chart specifications.

Mirrors the JSON config produced by the R package's ``myIO()``,
``addIoLayer()``, and the ``set*`` family so that the same vendored
``myIOapi.js`` engine renders identically in Jupyter / VSCode / Marimo via
:class:`MyIOWidget`.
"""

from __future__ import annotations

import base64
import copy
import math
import numbers
import time
from typing import Any, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np

from .transforms import get_transform, group_key, group_labels, order_group_values

OKABE_ITO_PALETTE: List[str] = [
    "#E69F00", "#56B4E9", "#009E73", "#F0E442",
    "#0072B2", "#D55E00", "#CC79A7", "#999999",
]

# Types that take the whole palette when color is omitted (R addIoLayer()).
_PALETTE_TYPES = ("donut", "treemap", "sankey", "waffle", "funnel", "radar", "parallel")

# Full canonical type list (matches R/util.R::ALLOWED_TYPES).
ALLOWED_TYPES: List[str] = [
    "field",
    "line", "point", "bar", "hexbin", "treemap", "gauge",
    "donut", "area", "groupedBar", "histogram", "heatmap",
    "candlestick", "waterfall", "sankey", "boxplot", "violin",
    "ridgeline", "rangeBar", "text", "regression", "bracket",
    "comparison", "qq",
    "lollipop", "dumbbell",
    "waffle", "beeswarm", "bump",
    "radar", "funnel", "parallel",
    "survfit", "histogram_fit",
    "calendarHeatmap", "quantile_dots", "fan",
    "raster", "image", "pointcloud",
]

# Allowed (type, transform) combinations (matches R/util.R::VALID_COMBINATIONS).
VALID_COMBINATIONS: dict = {
    "field":           ("identity",),
    "line":            ("identity", "lm", "loess", "polynomial", "smooth", "lttb"),
    "point":           ("identity", "mean", "summary", "residuals"),
    "area":            ("identity", "ci"),
    "bar":             ("identity", "mean", "summary"),
    "groupedBar":      ("identity",),
    "histogram":       ("identity",),
    "heatmap":         ("identity",),
    "candlestick":     ("identity",),
    "waterfall":       ("identity", "cumulative"),
    "sankey":          ("identity",),
    "boxplot":         ("identity",),
    "violin":          ("identity",),
    "ridgeline":       ("identity",),
    "rangeBar":        ("identity", "mean_ci"),
    "hexbin":          ("identity",),
    "treemap":         ("identity",),
    "donut":           ("identity",),
    "gauge":           ("identity",),
    "text":            ("identity",),
    "bracket":         ("identity", "pairwise_test"),
    "lollipop":        ("identity", "mean", "summary"),
    "dumbbell":        ("identity",),
    "waffle":          ("identity",),
    "beeswarm":        ("identity",),
    "bump":            ("identity",),
    "radar":           ("identity",),
    "funnel":          ("identity",),
    "parallel":        ("identity",),
    "survfit":         ("identity",),
    "histogram_fit":   ("identity",),
    "calendarHeatmap": ("identity",),
    "quantile_dots":   ("identity", "quantile_dots"),
    "fan":             ("identity",),
    "raster":          ("identity",),
    "image":           ("identity",),
    "pointcloud":      ("identity",),
}

# Compatibility groups for layer co-existence (matches R/util.R::COMPATIBILITY_GROUPS
# and ::GROUP_MATRIX).
COMPATIBILITY_GROUPS: dict = {
    "field": "standalone-field",
    "line": "axes-continuous", "point": "axes-continuous", "area": "axes-continuous",
    "bar": "axes-categorical", "groupedBar": "axes-categorical",
    "histogram": "axes-binned", "heatmap": "axes-matrix",
    "candlestick": "axes-continuous", "waterfall": "axes-categorical",
    "sankey": "standalone-flow",
    "boxplot": "axes-categorical", "violin": "axes-categorical",
    "ridgeline": "axes-binned", "rangeBar": "axes-continuous",
    "hexbin": "axes-hex", "treemap": "standalone-treemap",
    "donut": "standalone-donut", "gauge": "standalone-gauge",
    "text": "axes-continuous",
    "regression": "axes-continuous", "bracket": "axes-continuous",
    "comparison": "axes-categorical", "qq": "axes-continuous",
    "lollipop": "axes-categorical", "dumbbell": "axes-categorical",
    "waffle": "standalone-waffle", "beeswarm": "axes-continuous",
    "bump": "axes-continuous", "radar": "standalone-radar",
    "funnel": "standalone-funnel", "parallel": "standalone-parallel",
    "survfit": "axes-continuous", "histogram_fit": "axes-binned",
    "calendarHeatmap": "standalone-calendar",
    "quantile_dots": "axes-categorical", "fan": "axes-continuous",
    "raster": "axes-continuous", "image": "axes-continuous",
    "pointcloud": "standalone-pointcloud",
}

GROUP_MATRIX: dict = {
    "standalone-field": (),
    "axes-continuous":  ("axes-continuous", "axes-categorical", "axes-binned"),
    "axes-categorical": ("axes-continuous", "axes-categorical"),
    "axes-binned":      ("axes-continuous", "axes-binned"),
    "axes-matrix":      ("axes-matrix",),
    "axes-hex":         ("axes-hex",),
    "standalone-flow":  ("standalone-flow",),
    "standalone-treemap": ("standalone-treemap",),
    "standalone-donut": ("standalone-donut",),
    "standalone-gauge": ("standalone-gauge",),
    "standalone-waffle": ("standalone-waffle",),
    "standalone-radar": ("standalone-radar",),
    "standalone-funnel": ("standalone-funnel",),
    "standalone-parallel": ("standalone-parallel",),
    "standalone-calendar": ("standalone-calendar",),
    "standalone-pointcloud": (),
}

_REQUIRED_MAPPING: dict = {
    "field":           ("x_var", "y_var", "time", "entity"),
    "point":           ("x_var", "y_var"),
    "line":            ("x_var", "y_var"),
    "bar":             ("x_var", "y_var"),
    "groupedBar":      ("x_var", "y_var"),
    "area":            ("x_var", "low_y", "high_y"),
    "histogram":       ("value",),
    "heatmap":         ("x_var", "y_var", "value"),
    "candlestick":     ("x_var", "open", "high", "low", "close"),
    "waterfall":       ("x_var", "y_var"),
    "sankey":          ("source", "target", "value"),
    "boxplot":         ("x_var", "y_var"),
    "violin":          ("x_var", "y_var"),
    "ridgeline":       ("x_var", "y_var", "group"),
    "donut":           ("x_var", "y_var"),
    "gauge":           ("value",),
    "hexbin":          ("x_var", "y_var", "radius"),
    "treemap":         ("level_1", "level_2"),
    "rangeBar":        ("x_var", "low_y", "high_y"),
    "text":            ("x_var", "y_var", "label"),
    "regression":      ("x_var", "y_var"),
    "bracket":         ("x_var", "y_var"),
    "comparison":      ("x_var", "y_var"),
    "qq":              ("y_var",),
    "lollipop":        ("x_var", "y_var"),
    "dumbbell":        ("x_var", "low_y", "high_y"),
    "waffle":          ("category", "value"),
    "beeswarm":        ("x_var", "y_var"),
    "bump":            ("x_var", "y_var", "group"),
    "radar":           ("axis", "value"),
    "funnel":          ("stage", "value"),
    "parallel":        ("dimensions",),
    "survfit":         ("time", "status"),
    "histogram_fit":   ("value",),
    "calendarHeatmap": ("date", "value"),
    "quantile_dots":   ("x_var", "y_var"),
    "fan":             ("x_var", "y_var"),
    "raster":          ("x_var", "y_var", "value"),
    "image":           ("x_var", "y_var"),
    "pointcloud":      ("x_var", "y_var", "z_var"),
}

# Composite layer types — each expands into multiple primitive layers.
COMPOSITE_TYPES: Tuple[str, ...] = (
    "boxplot", "violin", "ridgeline", "regression",
    "comparison", "qq", "survfit", "histogram_fit", "fan",
)

POSITIONAL_CATEGORY_COMPOSITES = {"boxplot", "violin", "comparison"}

TRANSFORM_AUTO_MAPPING: dict = {
    "ci": {"low_y": "low_y", "high_y": "high_y"},
    "mean_ci": {"low_y": "low_y", "high_y": "high_y"},
    "pairwise_test": {
        "x1": "x1", "x2": "x2", "y": "y",
        "label": "label", "p_value": "p_value",
    },
    "survfit": {
        "x_var": "time", "y_var": "surv",
        "low_y": "ci_lower", "high_y": "ci_upper",
    },
    "quantile_dots": {
        "quantile_rank": "quantile_rank",
        "threshold_relationship": "threshold_relationship",
    },
}

DataFrameLike = Any


# ---- validators ------------------------------------------------------------

def _validate_title(title: Any, caller: str) -> None:
    """Match R upstream: title must be None or a single character string.

    R raises a single ``stop()``; here ``TypeError`` is raised for non-string
    non-None values. The error message mirrors R for cross-language parity.
    """
    if title is None or isinstance(title, str):
        return
    raise TypeError(
        f"{caller}(): `title` must be NULL or a single character string."
    )


def _is_missing(value: Any) -> bool:
    """None, NaN, or a pandas NA/NaT scalar."""
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value)
    return type(value).__name__ in ("NAType", "NaTType")


def _is_number(value: Any) -> bool:
    return isinstance(value, numbers.Real) and not isinstance(value, (bool, np.bool_))


def _validate_field_options(options: Optional[Mapping[str, Any]],
                            caller: str = "addIoLayer") -> Optional[dict]:
    """Port of R ``validate_field_options()``: field overlay options (myIO #169)
    with JSON-stable shapes, and data-frame ``events`` coerced to records."""
    if options is None:
        return None
    options = dict(options)

    overlays = options.get("overlays")
    if overlays is not None:
        if (not isinstance(overlays, Mapping) or not overlays
                or not all(k in ("shape", "separation") for k in overlays)
                or not all(isinstance(v, (bool, np.bool_)) for v in overlays.values())):
            raise ValueError(
                f"{caller}(): field option overlays must be a named list of "
                "TRUE/FALSE values for shape and separation."
            )
        options["overlays"] = {k: bool(v) for k, v in overlays.items()}

    min_players = options.get("minPlayers")
    if min_players is not None:
        if (not _is_number(min_players) or not math.isfinite(min_players)
                or min_players < 2 or min_players != round(min_players)):
            raise ValueError(
                f"{caller}(): field option minPlayers must be a whole number of at least 2."
            )
        options["minPlayers"] = int(min_players)

    exclude = options.get("excludeEntities")
    if exclude is not None:
        ids = [exclude] if isinstance(exclude, (str, numbers.Real)) else list(exclude)
        if not all(isinstance(v, str) or _is_number(v) for v in ids) or any(
                _is_missing(v) for v in ids):
            raise ValueError(
                f"{caller}(): field option excludeEntities must be a vector of entity ids."
            )
        # R's as.character(): whole numbers lose the trailing ".0".
        options["excludeEntities"] = [
            str(int(v)) if isinstance(v, float) and v.is_integer() else str(v) for v in ids
        ]

    window = options.get("metricWindow")
    if window is not None:
        bounds = None if isinstance(window, (str, numbers.Real)) else list(window)
        if (bounds is None or len(bounds) != 2 or not all(_is_number(v) for v in bounds)
                or not all(math.isfinite(v) for v in bounds) or bounds[0] > bounds[1]):
            raise ValueError(
                f"{caller}(): field option metricWindow must be c(start, end) in "
                "seconds with start <= end."
            )
        options["metricWindow"] = [float(v) for v in bounds]

    events = options.get("events")
    if events is not None and not isinstance(events, (list, tuple)):
        # One record per row; missing cells are dropped so optional fields stay absent.
        options["events"] = [
            {k: v for k, v in row.items() if not _is_missing(v)}
            for row in _to_records(events)
        ]
    return options


# ---- data coercion ---------------------------------------------------------

def _to_records(data: DataFrameLike) -> List[dict]:
    """Coerce supported containers (pandas/polars/list-of-dicts) to row dicts."""
    if data is None:
        return []
    if isinstance(data, list):
        return [dict(row) for row in data]
    to_dict = getattr(data, "to_dict", None)
    if callable(to_dict):
        try:
            return to_dict(orient="records")
        except TypeError:
            return to_dict("records")
    to_dicts = getattr(data, "to_dicts", None)
    if callable(to_dicts):
        return to_dicts()
    raise TypeError(
        f"Unsupported data type {type(data).__name__}; pass a pandas/polars "
        "DataFrame or a list of dicts."
    )


def _columns(data: DataFrameLike) -> List[str]:
    cols = getattr(data, "columns", None)
    if cols is not None:
        return list(cols)
    records = _to_records(data)
    return list(records[0].keys()) if records else []


# Mapping keys that must name numeric columns, per type (R validate_layer_inputs).
_NUMERIC_MAPPING_KEYS: dict = {
    "raster": ("x_var", "y_var", "value", "shade"),
    "image": ("x_var", "y_var"),
    "pointcloud": ("x_var", "y_var", "z_var", "red", "green", "blue", "class", "sigma"),
}


def _numeric_column(data: DataFrameLike, col: str, type: str) -> np.ndarray:
    """Return column ``col`` as float64, raising like R when it is missing or not numeric."""
    cols = _columns(data)
    if col not in cols:
        raise ValueError(
            f"Column '{col}' not found in data. Available columns: {', '.join(cols)}."
        )
    if hasattr(data, "columns"):
        values = np.asarray(data[col])
        numeric = values.dtype.kind in "biuf"
    else:
        raw = [row.get(col) for row in _to_records(data)]
        numeric = all(_is_missing(v) or _is_number(v) for v in raw)
        values = np.asarray([np.nan if _is_missing(v) else v for v in raw]) if numeric else None
    if not numeric:
        raise ValueError(f"Mapped field '{col}' must be numeric for type '{type}'.")
    return values.astype(np.float64)


def _pointcloud_payload(data: DataFrameLike, mapping: Mapping[str, str]) -> dict:
    """Pack a point cloud as base64 typed arrays (R ``pointcloud_payload()``).

    positions: Uint16 x, y, z interleaved, scaled to bbox
    rgb:       Uint8 r, g, b interleaved (mapping red/green/blue, 0-255)
    cls:       Uint8 class code (mapping class)
    sigma:     Uint8, (log10(sigma_m) + 3) / 4 * 255, i.e. 1 mm to 10 m
    """
    def col(key: str) -> Optional[np.ndarray]:
        name = mapping.get(key)
        return None if name is None else _numeric_column(data, name, "pointcloud")

    x, y, z = col("x_var"), col("y_var"), col("z_var")
    keep = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if not keep.any():
        raise ValueError(
            "type 'pointcloud' needs at least one point with finite x, y and z."
        )
    x, y, z = x[keep], y[keep], z[keep]
    bbox = [float(x.min()), float(x.max()), float(y.min()), float(y.max()),
            float(z.min()), float(z.max())]

    def quantize(v: np.ndarray, lo: float, hi: float) -> np.ndarray:
        span = hi - lo if hi > lo else 1.0
        return np.round((v - lo) / span * 65535)

    def b64(v: np.ndarray, dtype: str) -> str:
        return base64.b64encode(np.ascontiguousarray(v).astype(dtype).tobytes()).decode("ascii")

    def byte(v: np.ndarray) -> np.ndarray:
        return np.clip(np.round(np.nan_to_num(v)), 0, 255)

    positions = np.column_stack([
        quantize(x, bbox[0], bbox[1]), quantize(y, bbox[2], bbox[3]),
        quantize(z, bbox[4], bbox[5]),
    ]).ravel()
    out: dict = {"n": int(keep.sum()), "bbox": bbox, "positions": b64(positions, "<u2")}
    rgb = [col(k) for k in ("red", "green", "blue")]
    if all(v is not None for v in rgb):
        out["rgb"] = b64(np.column_stack([byte(v[keep]) for v in rgb]).ravel(), "u1")
    cls = col("class")
    if cls is not None:
        out["cls"] = b64(byte(cls[keep]), "u1")
    if mapping.get("source") is not None:
        # "camera" or 1 is camera; anything else is LiDAR.
        if hasattr(data, "columns"):
            raw = list(data[mapping["source"]])
        else:
            raw = [row.get(mapping["source"]) for row in _to_records(data)]
        camera = np.array([v == "camera" or (_is_number(v) and v == 1) for v in raw])
        out["src"] = b64(camera[keep], "u1")
    sigma = col("sigma")
    if sigma is not None:
        s = np.maximum(sigma[keep], 1e-3)
        out["sigma"] = b64(byte((np.log10(s) + 3) / 4 * 255), "u1")
    return out


def pointcloud_terrain(terrain: DataFrameLike,
                       cell_size: Optional[Sequence[float]] = None) -> dict:
    """Pack a regular grid of cell centers as the ``pointcloud`` ``terrain`` option.

    ``terrain`` has columns ``x``, ``y`` (cell centers) and ``z``. Returns
    ``{cols, rows, x0, y0, dx, dy, z}`` with ``z`` as base64 Float32 heights
    in row-major order from the first cell center, y increasing, NaN where
    empty. ``cell_size`` defaults to ``terrain.attrs["cell_size"]``, else the
    data's spacing. The viewer drapes the orthophoto on it in 3D.
    """
    if cell_size is None:
        cell_size = getattr(terrain, "attrs", {}).get("cell_size")
    x = _numeric_column(terrain, "x", "pointcloud")
    y = _numeric_column(terrain, "y", "pointcloud")
    z = _numeric_column(terrain, "z", "pointcloud")
    if cell_size is None or len(cell_size) != 2:
        cell_size = [float(np.min(np.diff(np.unique(x)))), float(np.min(np.diff(np.unique(y))))]
    x0, y0 = float(x.min()), float(y.min())
    col = np.round((x - x0) / cell_size[0]).astype(np.int64)
    row = np.round((y - y0) / cell_size[1]).astype(np.int64)
    cols, rows = int(col.max()) + 1, int(row.max()) + 1
    grid = np.full(cols * rows, np.nan)
    grid[row * cols + col] = z
    return {
        "cols": cols, "rows": rows, "x0": x0, "y0": y0,
        "dx": float(cell_size[0]), "dy": float(cell_size[1]),
        "z": base64.b64encode(grid.astype("<f4").tobytes()).decode("ascii"),
    }


def pointcloud_mesh(vertices: DataFrameLike, faces: Any) -> dict:
    """Pack a triangle mesh as the ``pointcloud`` ``mesh`` option.

    ``vertices`` has columns ``x``, ``y``, ``z`` and ``r``, ``g``, ``b``
    (0-255); ``faces`` is an (n, 3) array of 0-based vertex indices. Returns
    ``{nv, nf, positions, colors, faces}`` as base64 Float32 xyz, Uint8 rgb
    and Uint32 indices. It turns on the viewer's Points / Mesh switch.
    """
    xyz = np.column_stack([_numeric_column(vertices, c, "pointcloud") for c in ("x", "y", "z")])
    rgb = np.column_stack([_numeric_column(vertices, c, "pointcloud") for c in ("r", "g", "b")])
    f = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    if len(f) and (f.min() < 0 or f.max() >= len(xyz)):
        raise ValueError("pointcloud_mesh(): `faces` must be 0-based indices into `vertices`.")

    def enc(a: np.ndarray, dtype: str) -> str:
        return base64.b64encode(np.ascontiguousarray(a).astype(dtype).tobytes()).decode("ascii")

    return {"nv": len(xyz), "nf": len(f), "positions": enc(xyz.ravel(), "<f4"),
            "colors": enc(rgb.ravel(), "u1"), "faces": enc(f.ravel(), "<u4")}


# ---- composite expansion ---------------------------------------------------

def _base_color(color: Any, fallback_index: int = 0) -> str:
    if isinstance(color, str) and color:
        return color
    if isinstance(color, (list, tuple)) and color:
        return color[0]
    return OKABE_ITO_PALETTE[fallback_index]


def _palette_for_groups(color: Any, n: int) -> List[str]:
    if isinstance(color, str) and color:
        base = [color]
    elif isinstance(color, (list, tuple)) and color:
        base = list(color)
    else:
        base = list(OKABE_ITO_PALETTE)
    return [base[i % len(base)] for i in range(n)]


def _group_y(records: List[dict], x_col: str, y_col: str) -> Tuple[List[Any], dict]:
    """Stable per-x grouping of float y values; returns (order, {key: [floats]})."""
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        groups[key].append(float(v))
    return order, groups


def _expand_boxplot(records, mapping, label, color, options):
    """Port of R/composite_boxplot.R — emits primitive layers the engine knows."""
    from .transforms import _quantile, transform_outliers
    show_outliers = options.get("showOutliers", True) is not False
    whisker_type = options.get("whiskerType", "tukey")
    base_color = _base_color(color)
    x_col, y_col = mapping["x_var"], mapping["y_var"]

    order, groups = _group_y(records, x_col, y_col)
    # Positions follow the shared rule (order_group_values) so boxplot,
    # violin, ridgeline and pairwise_test brackets agree.
    order = order_group_values(order)
    positions = list(range(1, len(order) + 1))
    names = dict(zip(order, group_labels(order)))
    rows = []
    for pos, key in zip(positions, order):
        vals = groups[key]
        if not vals:
            continue
        q1 = _quantile(vals, 0.25)
        med = _quantile(vals, 0.5)
        q3 = _quantile(vals, 0.75)
        if whisker_type == "minmax":
            wlo, whi = min(vals), max(vals)
        else:
            iqr = q3 - q1
            lo_fence, hi_fence = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            in_lo = [v for v in vals if v >= lo_fence]
            in_hi = [v for v in vals if v <= hi_fence]
            wlo = min(in_lo) if in_lo else q1
            whi = max(in_hi) if in_hi else q3
        rows.append((pos, q1, q3, med, wlo, whi, names[key]))

    box_data = [{"x_var": p, "low_y": q1, "high_y": q3, "group": g}
                for (p, q1, q3, _m, _wl, _wh, g) in rows]
    wlow_data = [{"x_var": p, "y_var": wl, "low_y": wl, "high_y": q1, "group": g}
                 for (p, q1, _q3, _m, wl, _wh, g) in rows]
    whigh_data = [{"x_var": p, "y_var": wh, "low_y": q3, "high_y": wh, "group": g}
                  for (p, _q1, q3, _m, _wl, wh, g) in rows]
    med_data = [{"x_var": p, "y_var": m, "low_y": m, "high_y": m, "group": g}
                for (p, _q1, _q3, m, _wl, _wh, g) in rows]

    layers = [
        {"type": "rangeBar", "label": f"{label} - iqr_box", "data": box_data,
         "color": base_color, "transform": "identity", "options": {}, "role": "iqr_box",
         "mapping": {"x_var": "x_var", "low_y": "low_y", "high_y": "high_y", "group": "group"}},
        {"type": "point", "label": f"{label} - whisker_low", "data": wlow_data,
         "color": base_color, "transform": "identity", "options": {}, "role": "whisker_low",
         "mapping": {"x_var": "x_var", "y_var": "y_var", "low_y": "low_y",
                     "high_y": "high_y", "group": "group"}},
        {"type": "point", "label": f"{label} - whisker_high", "data": whigh_data,
         "color": base_color, "transform": "identity", "options": {}, "role": "whisker_high",
         "mapping": {"x_var": "x_var", "y_var": "y_var", "low_y": "low_y",
                     "high_y": "high_y", "group": "group"}},
        {"type": "point", "label": f"{label} - median", "data": med_data,
         "color": base_color, "transform": "identity", "options": {}, "role": "median",
         "mapping": {"x_var": "x_var", "y_var": "y_var", "low_y": "low_y",
                     "high_y": "high_y", "group": "group"}},
    ]

    if show_outliers:
        out_records, _ = transform_outliers(records, mapping, options)
        if out_records:
            pos_lookup = dict(zip(order, positions))
            outlier_rows = []
            for r in out_records:
                g = group_key(r.get(x_col))
                if g not in pos_lookup:
                    continue
                v = r.get(y_col)
                if v is None:
                    continue
                outlier_rows.append({"x_var": pos_lookup[g], "y_var": float(v), "group": names[g]})
            if outlier_rows:
                layers.append({
                    "type": "point", "label": f"{label} - outliers",
                    "data": outlier_rows, "color": base_color,
                    "transform": "identity", "options": {}, "role": "outliers",
                    "mapping": {"x_var": "x_var", "y_var": "y_var", "group": "group"},
                })
    return layers


def _expand_violin(records, mapping, label, color, options):
    """Port of R/composite_violin.R — area + optional rangeBar/point sub-layers."""
    from .transforms import _quantile, transform_density
    show_box = options.get("showBox", True) is not False
    show_median = options.get("showMedian", True) is not False
    show_points = bool(options.get("showPoints", False))
    bandwidth = options.get("bandwidth")
    box_half_width = float(options.get("boxWidth", 0.7)) / 2
    x_col, y_col = mapping["x_var"], mapping["y_var"]

    order, groups = _group_y(records, x_col, y_col)
    order = order_group_values(order)
    positions = list(range(1, len(order) + 1))
    names = dict(zip(order, group_labels(order)))
    palette = _palette_for_groups(color, len(order))

    densities = []
    max_density = 0.0
    for key in order:
        vals = groups[key]
        if not vals:
            densities.append([])
            continue
        sub_records = [{y_col: v} for v in vals]
        d_records, _ = transform_density(sub_records, {"y_var": y_col},
                                          {"mirror": False, "bandwidth": bandwidth})
        if d_records:
            local_max = max(r["high_y"] for r in d_records)
            if local_max > max_density:
                max_density = local_max
        densities.append(d_records)

    scale = (box_half_width / max_density) if max_density > 0 else 1.0

    layers = []
    for pos, key, dens, col in zip(positions, order, densities, palette):
        if not dens:
            continue
        gstr = names[key]
        violin_data = [
            {"x_var": pos, "y_var": d["x_var"],
             "low_x": pos - d["high_y"] * scale,
             "high_x": pos + d["high_y"] * scale,
             "group": gstr}
            for d in dens
        ]
        layers.append({
            "type": "area", "label": f"{label} - {gstr} - density",
            "data": violin_data, "color": col,
            "transform": "identity", "options": {"orientation": "vertical"},
            "role": "density_area",
            "mapping": {"x_var": "x_var", "y_var": "y_var",
                         "low_x": "low_x", "high_x": "high_x", "group": "group"},
        })

    box_color = palette[0] if palette else _base_color(color)
    if show_box:
        box_data = []
        for pos, key in zip(positions, order):
            vals = groups[key]
            if not vals:
                continue
            q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
            box_data.append({"x_var": pos, "low_y": q1, "high_y": q3, "group": names[key]})
        if box_data:
            layers.append({
                "type": "rangeBar", "label": f"{label} - iqr_box",
                "data": box_data, "color": box_color,
                "transform": "identity", "options": {}, "role": "iqr_box",
                "mapping": {"x_var": "x_var", "low_y": "low_y",
                             "high_y": "high_y", "group": "group"},
            })

    if show_median:
        med_data = []
        for pos, key in zip(positions, order):
            vals = groups[key]
            if not vals:
                continue
            med = _quantile(vals, 0.5)
            med_data.append({"x_var": pos, "y_var": med, "low_y": med,
                             "high_y": med, "group": names[key]})
        if med_data:
            layers.append({
                "type": "point", "label": f"{label} - median",
                "data": med_data, "color": box_color,
                "transform": "identity", "options": {}, "role": "median",
                "mapping": {"x_var": "x_var", "y_var": "y_var", "low_y": "low_y",
                             "high_y": "high_y", "group": "group"},
            })

    if show_points:
        pt_data = []
        for pos, key in zip(positions, order):
            vals = groups[key]
            if not vals:
                continue
            n = len(vals)
            offsets = [0.0] if n == 1 else [
                -0.2 + 0.4 * i / (n - 1) for i in range(n)
            ]
            for off, v in zip(offsets, vals):
                pt_data.append({"x_var": pos + off, "y_var": v, "group": names[key]})
        if pt_data:
            layers.append({
                "type": "point", "label": f"{label} - points",
                "data": pt_data, "color": box_color,
                "transform": "identity", "options": {}, "role": "points",
                "mapping": {"x_var": "x_var", "y_var": "y_var", "group": "group"},
            })
    return layers


def _expand_ridgeline(records, mapping, label, color, options):
    """Port of R/composite_ridgeline.R — stacked density areas keyed by group."""
    from .transforms import transform_density
    overlap = float(options.get("overlap", 0.4))
    bandwidth = options.get("bandwidth")
    group_col = mapping["group"]
    x_col = mapping["x_var"]

    seen, group_order = set(), []
    for r in records:
        g = group_key(r.get(group_col))
        if g not in seen:
            seen.add(g)
            group_order.append(g)
    # Ridges stack upward from baseline 1, so the first group renders at the
    # bottom; order_group_values defines the shared ordering rule.
    group_order = order_group_values(group_order)
    names = dict(zip(group_order, group_labels(group_order)))
    palette = _palette_for_groups(color, len(group_order))

    density_per_group = []
    max_density = 0.0
    for g in group_order:
        sub = [{x_col: r.get(x_col)} for r in records if group_key(r.get(group_col)) == g
               and r.get(x_col) is not None]
        if not sub:
            density_per_group.append([])
            continue
        d_records, _ = transform_density(sub, {"y_var": x_col},
                                          {"mirror": False, "bandwidth": bandwidth})
        if d_records:
            local_max = max(r["high_y"] for r in d_records)
            if local_max > max_density:
                max_density = local_max
        density_per_group.append(d_records)

    if max_density <= 0:
        return []
    ridge_height = 1 + overlap
    scale = ridge_height / max_density

    layers = []
    for i, (g, dens, col) in enumerate(zip(group_order, density_per_group, palette), start=1):
        if not dens:
            continue
        gstr = names[g]
        ridge_data = [
            {"x_var": d["x_var"], "low_y": float(i),
             "high_y": float(i) + d["high_y"] * scale, "group": gstr}
            for d in dens
        ]
        layers.append({
            "type": "area", "label": f"{label} - {gstr} - density",
            "data": ridge_data, "color": col,
            "transform": "identity", "options": {}, "role": "density_area",
            "mapping": {"x_var": "x_var", "low_y": "low_y",
                         "high_y": "high_y", "group": "group"},
        })
    return layers


def _expand_qq(records, mapping, label, color, options):
    """Port of R/composite_qq.R — point + reference line (envelope deferred).

    Per-group expansion if mapping['group'] is set; otherwise single Q-Q.
    """
    from .transforms import _normal_quantile, _quantile

    base_color = _base_color(color, fallback_index=4)  # blue-ish default like R
    group_col = mapping.get("group")

    def _qq_for(subset, slabel, scolor):
        y_col = mapping["y_var"]
        ys = sorted([float(r[y_col]) for r in subset
                     if r.get(y_col) is not None
                     and not (isinstance(r[y_col], float) and math.isnan(r[y_col]))])
        n = len(ys)
        if n == 0:
            return []
        pts = [{"x_var": _normal_quantile((i + 0.5) / n), "y_var": y}
               for i, y in enumerate(ys)]
        # Henry reference line: through (Φ⁻¹(0.25), q1) and (Φ⁻¹(0.75), q3)
        q1y, q3y = _quantile(ys, 0.25), _quantile(ys, 0.75)
        x1, x3 = _normal_quantile(0.25), _normal_quantile(0.75)
        slope = (q3y - q1y) / (x3 - x1) if x3 != x1 else 0.0
        intercept = q1y - slope * x1
        x_lo, x_hi = pts[0]["x_var"], pts[-1]["x_var"]
        line_data = [
            {"x_var": x_lo, "y_var": intercept + slope * x_lo},
            {"x_var": x_hi, "y_var": intercept + slope * x_hi},
        ]
        return [
            {"type": "line", "label": f"{slabel} - reference",
             "data": line_data, "color": scolor,
             "transform": "identity", "options": {}, "role": "reference",
             "mapping": {"x_var": "x_var", "y_var": "y_var"}},
            {"type": "point", "label": f"{slabel} - points",
             "data": pts, "color": scolor,
             "transform": "identity", "options": {}, "role": "scatter",
             "mapping": {"x_var": "x_var", "y_var": "y_var"}},
        ]

    if group_col and any(r.get(group_col) is not None for r in records):
        seen, gorder = set(), []
        for r in records:
            g = group_key(r.get(group_col))
            if g not in seen:
                seen.add(g)
                gorder.append(g)
        palette = _palette_for_groups(color, len(gorder))
        layers = []
        for g, gname, col in zip(gorder, group_labels(gorder), palette):
            subset = [r for r in records if group_key(r.get(group_col)) == g]
            layers.extend(_qq_for(subset, gname, col))
        return layers

    return _qq_for(records, label, base_color)


def _format_level_suffix(level: float) -> str:
    return ("%s" % level).rstrip("0").rstrip(".")


def _expand_fan(records, mapping, label, color, options):
    """Port of R/composite_fan.R - interval bands as primitive area layers."""
    from .transforms import _quantile

    raw_levels = options.get("levels", [50, 80, 95])
    if not isinstance(raw_levels, (list, tuple)) or not raw_levels:
        raise ValueError("composite_fan(): `levels` must be numeric percentages between 0 and 100.")
    levels = sorted({float(v) for v in raw_levels}, reverse=True)
    if any(math.isnan(v) or v <= 0 or v >= 100 for v in levels):
        raise ValueError("composite_fan(): `levels` must be numeric percentages between 0 and 100.")

    interval = options.get("interval", "prediction")
    if interval not in {"prediction", "confidence"}:
        raise ValueError("composite_fan(): `interval` must be 'prediction' or 'confidence'.")

    min_obs = int(options.get("min_obs", 10))
    if min_obs < 1:
        raise ValueError("composite_fan(): `min_obs` must be a positive integer.")

    x_col, y_col = mapping["x_var"], mapping["y_var"]
    base_color = _base_color(color)

    if options.get("precomputed") is True:
        layers_data = []
        for level in levels:
            suffix = _format_level_suffix(level)
            low_col = f"low_{suffix}"
            high_col = f"high_{suffix}"
            missing = [col for col in (low_col, high_col) if col not in records[0]]
            if missing:
                raise ValueError(
                    "composite_fan(): precomputed input is missing columns: "
                    f"{', '.join(missing)}."
                )
            layers_data.append([
                {"x_var": row.get(x_col), "low_y": row.get(low_col), "high_y": row.get(high_col)}
                for row in records
            ])
    else:
        groups: dict = {}
        order: list = []
        for row in records:
            key = group_key(row.get(x_col))
            if key not in groups:
                groups[key] = []
                order.append(key)
            value = row.get(y_col)
            if value is None or (isinstance(value, float) and math.isnan(value)):
                continue
            groups[key].append(float(value))

        insufficient = [key for key in order if len(groups[key]) < min_obs]
        if insufficient:
            raise ValueError(
                "composite_fan(): each x_var group must have at least "
                f"min_obs={min_obs} observations; insufficient groups: "
                f"{', '.join(str(v) for v in insufficient)}."
            )

        layers_data = []
        for level in levels:
            alpha = (1 - level / 100) / 2
            layers_data.append([
                {
                    "x_var": key,
                    "low_y": _quantile(groups[key], alpha),
                    "high_y": _quantile(groups[key], 1 - alpha),
                }
                for key in order
            ])

    layers = []
    level_count = len(levels)
    for index, (level, rows) in enumerate(zip(levels, layers_data), start=1):
        suffix = _format_level_suffix(level)
        interval_label = f"{suffix}% interval"
        band_rows = []
        for row_index, row in enumerate(rows, start=1):
            band_rows.append({
                **row,
                "density_label": interval_label,
                "interval_pct": level,
                "intervalType": interval,
                "_source_key": f"fan_{suffix}_{row_index}",
            })
        opacity = 0.35 if level_count == 1 else 0.18 + (level_count - index) * (
            0.22 / max(level_count - 1, 1)
        )
        layers.append({
            "type": "area",
            "label": f"{label} - {interval_label}",
            "data": band_rows,
            "color": base_color,
            "transform": "identity",
            "options": {
                "interval_pct": level,
                "density_label": interval_label,
                "intervalType": interval,
                "areaOpacity": opacity,
                "boundaryStroke": True,
            },
            "role": f"fan_{suffix}",
            "mapping": {"x_var": "x_var", "low_y": "low_y", "high_y": "high_y"},
        })
    return layers


def _build_tree(records: List[dict], name: str, level_1: str, level_2: str) -> dict:
    """Nest treemap rows as {name, children} by level_1 then level_2, each level
    sorted the way R's split() sorts its factor levels. Port of R build_tree()."""
    def split(rows: List[dict], col: str) -> List[Tuple[str, List[dict]]]:
        keys = sorted({r[col] for r in rows if not _is_missing(r.get(col))})
        return [(str(k), [r for r in rows if r.get(col) == k]) for k in keys]

    return {"name": name, "children": [
        {"name": n1, "children": [{"name": n2, "children": leaf}
                                  for n2, leaf in split(rows1, level_2)]}
        for n1, rows1 in split(records, level_1)
    ]}


def _expand_survfit(records: List[dict], mapping: Mapping[str, str], label: str,
                    color: Any, options: Mapping[str, Any]) -> List[dict]:
    """Per group: step curve, CI band and censor marks. Port of R composite_survfit()."""
    level = options.get("level", 0.95)
    show_ci = options.get("showCI", True) is not False
    show_censor = options.get("showCensor", True) is not False
    group_col = mapping.get("group")
    if group_col is not None and any(group_col in r for r in records):
        values = list(dict.fromkeys(group_key(r.get(group_col)) for r in records))
        groups = [([r for r in records if group_key(r.get(group_col)) == v], name)
                  for v, name in zip(values, group_labels(values))]
    else:
        groups = [(records, label)]

    curve_mapping = {"x_var": "time", "y_var": "surv"}
    specs: List[dict] = []
    for index, (rows, name) in enumerate(groups):
        # The engine colors a line or area from one color; a color vector gives
        # each group its own (R passes the whole vector and draws it grey).
        if isinstance(color, (list, tuple)) and color:
            color_i = color[index % len(color)]
        else:
            color_i = color
        km, _ = get_transform("survfit")(rows, mapping, {"level": level})
        curve = [r for r in km if r["censored"] == 0]
        censor = [r for r in km if r["censored"] == 1]
        specs.append({"type": "line", "label": f"{name} (curve)", "data": curve,
                      "mapping": curve_mapping, "color": color_i, "transform": "identity",
                      "options": {"curveType": "stepAfter"}, "role": "step_curve"})
        if show_ci and curve:
            specs.append({"type": "area", "label": f"{name} (CI)", "data": curve,
                          "mapping": {"x_var": "time", "low_y": "ci_lower", "high_y": "ci_upper"},
                          "color": color_i, "transform": "identity",
                          "options": {"curveType": "stepAfter"}, "role": "ci_band"})
        if show_censor and censor:
            specs.append({"type": "point", "label": f"{name} (censored)", "data": censor,
                          "mapping": curve_mapping, "color": color_i, "transform": "identity",
                          "options": {"shape": "tickUp", "radius": 4}, "role": "censor_marks"})
    return specs


def _expand_composite(type: str, records: List[dict], mapping: Mapping[str, str],
                      label: str, color: Any, options: Mapping[str, Any]) -> List[dict]:
    """Expand a composite layer type into a list of primitive sub-layer specs."""
    if type == "regression":
        # Raw data and fitted model take distinct hues so the scatter and the
        # fit line are visually separable; a second element in `color` is the
        # explicit model color. Mirrors R/composite_regression.R.
        if color is None:
            data_color = OKABE_ITO_PALETTE[0]
        elif isinstance(color, str):
            data_color = color
        else:
            data_color = str(list(color)[0])
        if not isinstance(color, str) and isinstance(color, (list, tuple)) and len(color) >= 2:
            model_color = str(list(color)[1])
        elif data_color.lower() == OKABE_ITO_PALETTE[4].lower():
            model_color = OKABE_ITO_PALETTE[5]
        else:
            model_color = OKABE_ITO_PALETTE[4]
        return [
            {"type": "point", "label": f"{label}::points",
             "data": records, "mapping": mapping, "color": data_color,
             "transform": "identity", "options": options, "role": "raw"},
            {"type": "line", "label": f"{label}::fit",
             "data": records, "mapping": mapping, "color": model_color,
             "transform": "lm", "options": options, "role": "fit"},
        ]
    if type == "boxplot":
        return _expand_boxplot(records, mapping, label, color, options)
    if type == "violin":
        return _expand_violin(records, mapping, label, color, options)
    if type == "ridgeline":
        return _expand_ridgeline(records, mapping, label, color, options)
    if type == "qq":
        return _expand_qq(records, mapping, label, color, options)
    if type == "comparison":
        return _expand_boxplot(records, mapping, label, color, options) + [
            {"type": "bracket", "label": f"{label}::brackets",
             "data": records, "mapping": mapping, "color": color,
             "transform": "pairwise_test", "options": options, "role": "test"},
        ]
    if type == "survfit":
        return _expand_survfit(records, mapping, label, color, options)
    if type == "histogram_fit":
        return [
            {"type": "histogram", "label": label,
             "data": records, "mapping": mapping, "color": color,
             "transform": "identity", "options": options, "role": "hist"},
            {"type": "line", "label": f"{label}::fit",
             "data": records, "mapping": mapping, "color": color,
             "transform": "fit_distribution", "options": options, "role": "fit"},
        ]
    if type == "fan":
        return _expand_fan(records, mapping, label, color, options)
    raise ValueError(f"Unknown composite type '{type}'.")


def _inject_transform_mapping(transform: str, mapping: Mapping[str, str]) -> dict:
    out = dict(mapping)
    for key, value in TRANSFORM_AUTO_MAPPING.get(transform, {}).items():
        out.setdefault(key, value)
    return out


def _derive_positional_x_tick_labels(type: str, sub_specs: List[dict]) -> Optional[dict]:
    if type not in POSITIONAL_CATEGORY_COMPOSITES:
        return None

    labels: dict = {}
    numeric_positions = []
    for spec in sub_specs:
        mapping = spec.get("mapping", {})
        x_col = mapping.get("x_var")
        group_col = mapping.get("group")
        if not x_col or not group_col:
            continue
        for row in spec.get("data", []):
            if x_col not in row or group_col not in row:
                continue
            position = row[x_col]
            label = row[group_col]
            if position is None or label is None:
                continue
            try:
                numeric_position = float(position)
            except (TypeError, ValueError):
                continue
            if abs(numeric_position - round(numeric_position)) >= 1e-9:
                continue
            key = str(int(round(numeric_position)))
            if key not in labels:
                labels[key] = str(label)
                numeric_positions.append((numeric_position, key))

    if not labels:
        return None
    ordered = {}
    for _, key in sorted(numeric_positions, key=lambda item: item[0]):
        ordered[key] = labels[key]
    return ordered


def _derive_positional_y_tick_labels(type: str, sub_specs: List[dict]) -> Optional[dict]:
    """Port of R's derive_positional_y_tick_labels — ridgeline group names on y."""
    if type != "ridgeline":
        return None

    labels: dict = {}
    numeric_positions = []
    for spec in sub_specs:
        mapping = spec.get("mapping", {})
        y_col = mapping.get("low_y")
        group_col = mapping.get("group")
        if not y_col or not group_col:
            continue
        for row in spec.get("data", []):
            if y_col not in row or group_col not in row:
                continue
            position = row[y_col]
            label = row[group_col]
            if position is None or label is None:
                continue
            try:
                numeric_position = float(position)
            except (TypeError, ValueError):
                continue
            if abs(numeric_position - round(numeric_position)) >= 1e-9:
                continue
            key = str(int(round(numeric_position)))
            if key not in labels:
                labels[key] = str(label)
                numeric_positions.append((numeric_position, key))

    if not labels:
        return None
    ordered = {}
    for _, key in sorted(numeric_positions, key=lambda item: item[0]):
        ordered[key] = labels[key]
    return ordered


# ---- chart -----------------------------------------------------------------

class MyIO:
    """A myIO chart specification built incrementally.

    Methods that begin with ``add_``, ``set_``, ``suppress_``, ``flip_``,
    ``define_``, or ``drag_`` mutate the chart in place and return ``self`` so
    callers can chain. Use :meth:`to_config` to obtain the JSON-serializable
    config dict, or :meth:`render` to produce an :class:`MyIOWidget`.
    """

    def __init__(
        self,
        data: Optional[DataFrameLike] = None,
        width: Union[int, str] = "100%",
        height: Union[int, str] = "400px",
        element_id: Optional[str] = None,
        sparkline: bool = False,
        title: Optional[str] = None,
    ):
        self._data = data
        self.width = width
        self.height = height
        self.element_id = element_id

        if sparkline and height == "400px":
            self.height = 20

        _validate_title(title, caller="myIO")

        self.config: dict = {
            "specVersion": 2,
            "title": title,
            "layers": [],
            "layout": {
                "margin": {"top": 30, "bottom": 60, "left": 50, "right": 5},
                "suppressLegend": False,
                "suppressAxis": {"xAxis": False, "yAxis": False},
            },
            "scales": {
                "xlim": {"min": None, "max": None},
                "ylim": {"min": None, "max": None},
                "categoricalScale": {"xAxis": False, "yAxis": False},
                "flipAxis": False,
                "colorScheme": {
                    "colors": list(OKABE_ITO_PALETTE),
                    "domain": ["none"],
                    "enabled": False,
                },
            },
            "axes": {
                "xAxisFormat": "",
                "yAxisFormat": "",
                "xAxisLabel": None,
                "yAxisLabel": None,
                "toolTipFormat": "",
                "xTickLabels": None,
                "yTickLabels": None,
            },
            "interactions": {
                "dragPoints": False,
                "toggleY": {"variable": None, "format": None},
                "toolTipOptions": {"suppressY": False},
            },
            "theme": {},
            "transitions": {"speed": 1000},
            "referenceLines": {"x": None, "y": None},
        }
        if sparkline:
            self.config["sparkline"] = True

    # ----- layer construction ----------------------------------------------

    def add_layer(
        self,
        type: str,
        label: str,
        mapping: Mapping[str, str],
        data: Optional[DataFrameLike] = None,
        color: Union[str, Sequence[str], None] = None,
        transform: str = "identity",
        options: Optional[Mapping[str, Any]] = None,
    ) -> "MyIO":
        if type not in ALLOWED_TYPES:
            raise ValueError(
                f"Unknown layer type '{type}'. Must be one of: "
                f"{', '.join(ALLOWED_TYPES)}"
            )
        if not isinstance(label, str) or not label:
            raise ValueError("`label` must be a non-empty string.")
        if not isinstance(mapping, Mapping):
            raise TypeError("`mapping` must be a dict-like, e.g. {'x_var': 'wt'}.")

        if self.config.get("sparkline") and type not in {"line", "bar", "area"}:
            raise ValueError(
                f"Sparkline mode only supports types: line, bar, area. Got: '{type}'"
            )

        layer_data = data if data is not None else self._data
        if layer_data is None:
            raise ValueError(
                "`data` must be provided to either MyIO(...) or add_layer(...)."
            )

        existing_labels = {layer["label"] for layer in self.config["layers"]}
        if "group" not in mapping and label in existing_labels:
            raise ValueError(
                f"Layer label '{label}' already exists. Each layer must have a "
                "unique label."
            )
        if type == "quantile_dots" and "group" in mapping:
            raise ValueError(
                "type 'quantile_dots' uses `x_var` as the distribution group; "
                "do not supply a separate `group` mapping."
            )
        if type == "quantile_dots" and transform == "identity":
            transform = "quantile_dots"
        if type == "waterfall" and transform == "identity":
            transform = "cumulative"

        # Inject transform-supplied mappings (e.g. mean_ci -> low_y/high_y)
        # before validating, so transform-derived fields satisfy the contract.
        # Mirrors R addIoLayer()'s inject_transform_mapping ordering.
        mapping = _inject_transform_mapping(transform, mapping)

        required = _REQUIRED_MAPPING.get(type, ("x_var", "y_var"))
        missing = [k for k in required if k not in mapping]
        if missing:
            raise ValueError(
                f"Missing required mapping for type '{type}': {', '.join(missing)}."
            )

        cols = _columns(layer_data)
        if type == "field":
            if "group" in mapping:
                raise ValueError("field uses team, not group, mapping.")
            field_keys = [k for k in ("x_var", "y_var", "time", "entity", "team", "label", "kind")
                          if k in mapping]
            for key in field_keys:
                col = mapping[key]
                if not isinstance(col, str) or not col or (cols and col not in cols):
                    raise ValueError(f"field mapping must name an existing column: {key}")
            field_records = _to_records(layer_data)
            for key in ("x_var", "y_var", "time"):
                col = mapping[key]
                if not all(_is_missing(row.get(col)) or _is_number(row.get(col))
                           for row in field_records):
                    raise ValueError("field coordinates and time must be numeric.")
            options = _validate_field_options(options)

        for field in ("x_var", "y_var", "group", "value", "level_1", "level_2",
                      "open", "high", "low", "close", "source", "target", "date",
                      "time", "status", "category", "stage", "axis"):
            col = mapping.get(field)
            if col is not None and cols and col not in cols:
                raise ValueError(
                    f"Column '{col}' not found in data. Available columns: "
                    f"{', '.join(cols)}."
                )

        if type in _NUMERIC_MAPPING_KEYS:
            for key in _NUMERIC_MAPPING_KEYS[type]:
                if key in mapping:
                    _numeric_column(layer_data, mapping[key], type)

        self._check_layer_compatibility(type)

        if type not in COMPOSITE_TYPES:
            allowed = VALID_COMBINATIONS.get(type, ("identity",))
            if transform not in allowed:
                raise ValueError(
                    f"Transform '{transform}' is not valid for layer type "
                    f"'{type}'. Allowed: {', '.join(allowed)}."
                )

        # Port of R addIoLayer()'s color default: an omitted color is the full
        # Okabe-Ito palette for types that color by category inside one layer,
        # and its first color for other ungrouped layers (#42).
        groups_in_renderer = type in ("radar", "parallel")
        if (color is None and ("group" not in mapping or groups_in_renderer)
                and type != "gauge"):
            # Each separately added layer takes the next palette colour, so
            # layers are distinct and adding one never recolours earlier ones.
            n_existing = len(self.config["layers"])
            color = (list(OKABE_ITO_PALETTE) if type in _PALETTE_TYPES
                     else OKABE_ITO_PALETTE[n_existing % len(OKABE_ITO_PALETTE)])

        layer_id = f"layer_{len(self.config['layers']) + 1:03d}"

        # A point cloud ships its points packed in options, not as JSON rows.
        if type == "pointcloud":
            packed = dict(options or {})
            packed.update(_pointcloud_payload(layer_data, mapping))
            self.config["layers"].append(self._build_layer(
                layer_type=type, label=label, data=[], mapping=mapping,
                color=color, transform=transform, options=packed,
                layer_id=layer_id, order=1, transform_meta={},
            ))
            return self

        records = _to_records(layer_data)
        for i, row in enumerate(records, start=1):
            row.setdefault("_source_key", f"row_{i}")
            if type == "field":
                # Missing observations stay in place as null: dropping the row
                # would let the engine interpolate across it, which fills it.
                for key, value in row.items():
                    if _is_missing(value):
                        row[key] = None

        if type in COMPOSITE_TYPES:
            sub_specs = _expand_composite(type, records, mapping, label, color,
                                          dict(options or {}))
            tick_labels = _derive_positional_x_tick_labels(type, sub_specs)
            if tick_labels:
                self.config["axes"]["xTickLabels"] = tick_labels
            y_tick_labels = _derive_positional_y_tick_labels(type, sub_specs)
            if y_tick_labels:
                self.config["axes"]["yTickLabels"] = y_tick_labels
                if self.config["axes"]["yAxisLabel"] is None and mapping.get("group"):
                    self.config["axes"]["yAxisLabel"] = mapping["group"]
            for order, spec in enumerate(sub_specs, start=1):
                spec_mapping = _inject_transform_mapping(
                    spec["transform"], spec["mapping"],
                )
                tx_records, tx_meta = get_transform(spec["transform"])(
                    spec["data"], spec_mapping, spec.get("options"),
                )
                self.config["layers"].append(self._build_layer(
                    layer_type=spec["type"], label=spec["label"],
                    data=tx_records, mapping=spec_mapping,
                    color=spec["color"], transform=spec["transform"],
                    options=spec.get("options"),
                    layer_id=layer_id, order=order,
                    transform_meta=tx_meta,
                    composite=type, composite_role=spec["role"],
                ))
            return self

        # Radar and parallel are standalone types whose renderers draw every
        # group from mapping["group"] inside one layer; splitting them breaks
        # the standalone rule and renders the empty state (myIO #167).
        if "group" in mapping and type not in ("radar", "parallel"):
            self._append_grouped_layers(
                records, mapping, type, label, color, transform, options, layer_id,
            )
        else:
            layer_mapping = _inject_transform_mapping(transform, mapping)
            transform_mapping = dict(layer_mapping)
            if transform == "quantile_dots":
                layer_mapping = dict(layer_mapping)
                layer_mapping["y_var"] = "value"
            tx_records, tx_meta = get_transform(transform)(records, transform_mapping, options)
            if type == "treemap":
                tx_records = _build_tree(tx_records, label, mapping["level_1"], mapping["level_2"])
            self.config["layers"].append(self._build_layer(
                layer_type=type, label=label, data=tx_records, mapping=layer_mapping,
                color=color, transform=transform, options=options,
                layer_id=layer_id, order=1, transform_meta=tx_meta,
            ))
        return self

    def _build_layer(
        self,
        *,
        layer_type: str,
        label: str,
        data: List[dict],
        mapping: Mapping[str, str],
        color: Union[str, Sequence[str], None],
        transform: str,
        options: Optional[Mapping[str, Any]],
        layer_id: str,
        order: int,
        transform_meta: Optional[dict] = None,
        derived_from: Optional[str] = None,
        composite: Optional[str] = None,
        composite_role: Optional[str] = None,
        group_var: Optional[str] = None,
    ) -> dict:
        opts = {"barSize": "large", "toolTipOptions": {"suppressY": False}}
        if options:
            opts.update(dict(options))
        layer = {
            "id": layer_id if order == 1 else f"{layer_id}_sub_{order:02d}",
            "type": layer_type,
            "color": color,
            "label": label,
            "data": data,
            "mapping": dict(mapping),
            "options": opts,
            "transform": transform,
            "transformMeta": transform_meta,
            "encoding": {},
            "sourceKey": "_source_key",
            "derivedFrom": derived_from,
            "order": order,
            "visibility": True,
        }
        if composite is not None:
            layer["_composite"] = composite
            layer["_compositeRole"] = composite_role
        # Marks a layer whose label IS a value of `group_var`. Composite
        # sub-layers carry mapping group too but their labels are not bare
        # group values, so they deliberately never get this field.
        if group_var is not None:
            layer["groupVar"] = group_var
        return layer

    def _append_grouped_layers(
        self,
        records: List[dict],
        mapping: Mapping[str, str],
        type: str,
        label: str,
        color: Union[str, Sequence[str], None],
        transform: str,
        options: Optional[Mapping[str, Any]],
        layer_id: str,
    ) -> None:
        group_col = mapping["group"]
        seen, groups = set(), []
        for row in records:
            value = group_key(row.get(group_col))
            if value not in seen:
                seen.add(value)
                groups.append(value)

        if color is None:
            palette = OKABE_ITO_PALETTE
        elif isinstance(color, str):
            palette = [color]
        else:
            palette = list(color)

        existing_labels = {layer["label"] for layer in self.config["layers"]}
        for index, (value, name) in enumerate(zip(groups, group_labels(groups)), start=1):
            sub_label = name
            if sub_label in existing_labels:
                # Fall back to the legacy "<label> \u2014 <group>" form when the
                # bare group value would collide with an existing layer.
                sub_label = f"{label} \u2014 {name}"
            if sub_label in existing_labels:
                raise ValueError(f"Layer label '{sub_label}' already exists.")
            existing_labels.add(sub_label)
            subset = [r for r in records if group_key(r.get(group_col)) == value]
            tx_records, tx_meta = get_transform(transform)(subset, mapping, options)
            self.config["layers"].append(self._build_layer(
                layer_type=type, label=sub_label, data=tx_records, mapping=mapping,
                color=palette[(index - 1) % len(palette)],
                transform=transform, options=options,
                layer_id=layer_id, order=index, derived_from=layer_id,
                transform_meta=tx_meta, group_var=group_col,
            ))

    def add_keyframe(
        self,
        data: Union[DataFrameLike, Mapping[str, DataFrameLike]],
        label: str,
    ) -> "MyIO":
        """Register a named data state for sequential chart storytelling.

        Mirrors R's ``addKeyframe()``. A chart with one layer accepts a data
        frame directly; multi-layer charts use a dict of data frames keyed by
        existing layer labels — omitted layers retain their data from the
        previous keyframe. Each snapshot is serialized through the layer's
        own transform.
        """
        layers = self.config["layers"]
        if not layers:
            raise ValueError("addKeyframe(): the chart must have at least one layer.")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("addKeyframe(): label must be a single non-empty string.")

        keyframes = self.config.get("keyframes") or []
        if label in {frame["label"] for frame in keyframes}:
            raise ValueError(
                f"addKeyframe(): label must be unique; '{label}' already exists."
            )

        layer_labels = [layer["label"] for layer in layers]
        if isinstance(data, Mapping):
            if not data or not all(isinstance(k, str) and k for k in data):
                raise ValueError(
                    "addKeyframe(): data must be a non-empty named list keyed "
                    "by layer label."
                )
            unknown = [k for k in data if k not in layer_labels]
            if unknown:
                raise ValueError(
                    f"addKeyframe(): unknown layer label(s): {', '.join(unknown)}."
                )
            updates = dict(data)
        else:
            if len(layers) != 1:
                raise ValueError(
                    "addKeyframe(): multi-layer charts require a named list of "
                    "data frames."
                )
            updates = {layer_labels[0]: data}

        if keyframes:
            prior_by_label = {
                snap["label"]: snap for snap in keyframes[-1]["layers"]
            }
        else:
            prior_by_label = {
                layer["label"]: {"label": layer["label"], "data": layer["data"]}
                for layer in layers
            }

        snapshot = []
        for layer in layers:
            layer_label = layer["label"]
            if layer_label in updates:
                try:
                    records = _to_records(updates[layer_label])
                except TypeError:
                    raise ValueError(
                        f"addKeyframe(): data for layer '{layer_label}' must "
                        "be a data frame."
                    ) from None
                for i, row in enumerate(records, start=1):
                    row.setdefault("_source_key", f"row_{i}")
                tx_records, _ = get_transform(layer["transform"] or "identity")(
                    records, layer["mapping"], layer["options"],
                )
                if layer["type"] == "treemap":
                    tx_records = _build_tree(tx_records, layer_label, layer["mapping"]["level_1"],
                                             layer["mapping"]["level_2"])
                snapshot.append({"label": layer_label, "data": tx_records})
            else:
                snapshot.append(
                    {"label": layer_label, "data": prior_by_label[layer_label]["data"]}
                )

        self.config["keyframes"] = keyframes + [{"label": label, "layers": snapshot}]
        return self

    def _check_layer_compatibility(self, type: str) -> None:
        new_group = COMPATIBILITY_GROUPS.get(type)
        if new_group is None:
            return
        current_groups = []
        for layer in self.config["layers"]:
            g = COMPATIBILITY_GROUPS.get(layer["type"])
            if g is not None and g not in current_groups:
                current_groups.append(g)
        for g in current_groups:
            if new_group not in GROUP_MATRIX.get(g, ()):
                allowed = sorted({
                    name for name, grp in COMPATIBILITY_GROUPS.items()
                    if grp in GROUP_MATRIX.get(g, ())
                })
                raise ValueError(
                    f"Cannot add layer type '{type}' because it is incompatible "
                    f"with existing group '{g}'. Compatible types here: "
                    f"{', '.join(allowed)}."
                )

    # ----- chart-level setters ---------------------------------------------

    def set_title(self, title: Optional[str]) -> "MyIO":
        """Set or clear the chart title rendered inside the SVG.

        Mirrors R's ``setTitle()``. Pass a string to set, ``None`` to clear.
        Raises ``TypeError`` for non-string non-None values.

        Examples
        --------
        >>> MyIO().set_title("Miles per gallon")  # doctest: +ELLIPSIS
        <pymyio.chart.MyIO object at ...>
        >>> MyIO(title="hi").set_title(None).to_config()["title"] is None
        True
        """
        _validate_title(title, caller="setTitle")
        self.config["title"] = title
        return self

    def set_margin(self, top: int = 30, bottom: int = 60, left: int = 50, right: int = 5) -> "MyIO":
        self.config["layout"]["margin"] = {
            "top": top, "bottom": bottom, "left": left, "right": right,
        }
        # Explicit margins opt the chart out of the engine's left-margin auto-fit.
        self.config["layout"]["marginSet"] = True
        return self

    def set_axis_format(
        self,
        x_format: Optional[str] = None,
        y_format: Optional[str] = None,
        x_label: Optional[str] = None,
        y_label: Optional[str] = None,
        tooltip_format: Optional[str] = None,
    ) -> "MyIO":
        axes = self.config["axes"]
        if x_format is not None:        axes["xAxisFormat"] = x_format
        if y_format is not None:        axes["yAxisFormat"] = y_format
        if x_label is not None:         axes["xAxisLabel"] = x_label
        if y_label is not None:         axes["yAxisLabel"] = y_label
        if tooltip_format is not None:  axes["toolTipFormat"] = tooltip_format
        return self

    def set_axis_limits(
        self,
        xlim: Optional[Sequence[float]] = None,
        ylim: Optional[Sequence[float]] = None,
    ) -> "MyIO":
        if xlim is not None:
            self.config["scales"]["xlim"] = {"min": xlim[0], "max": xlim[1]}
        if ylim is not None:
            self.config["scales"]["ylim"] = {"min": ylim[0], "max": ylim[1]}
        return self

    def define_categorical_axis(self, x_axis: bool = False, y_axis: bool = False) -> "MyIO":
        self.config["scales"]["categoricalScale"] = {"xAxis": x_axis, "yAxis": y_axis}
        return self

    def flip_axis(self, flip: bool = True) -> "MyIO":
        self.config["scales"]["flipAxis"] = flip
        return self

    def set_equal_aspect(self, enabled: bool = True) -> "MyIO":
        """Equal units per pixel on x and y, for maps, plans and images.

        Mirrors R's ``setEqualAspect()``: the tighter axis is widened about
        its center; limits from :meth:`set_axis_limits` still set where the
        view starts.
        """
        if not isinstance(enabled, bool):
            raise ValueError("set_equal_aspect(): `enabled` must be True or False.")
        self.config["scales"]["equalAspect"] = enabled
        return self

    def set_color_scheme(
        self,
        colors: Iterable[str],
        domain: Optional[Iterable[str]] = None,
    ) -> "MyIO":
        self.config["scales"]["colorScheme"] = {
            "colors": list(colors),
            "domain": list(domain) if domain is not None else ["none"],
            "enabled": True,
        }
        return self

    def set_theme(
        self,
        text_color: Optional[str] = None,
        grid_color: Optional[str] = None,
        bg: Optional[str] = None,
        font: Optional[str] = None,
        mode: Optional[str] = None,
        preset: Optional[str] = None,
        overrides: Optional[Mapping[str, str]] = None,
        **css_vars: str,
    ) -> "MyIO":
        if mode is not None and mode not in {"light", "dark", "auto"}:
            raise ValueError("mode must be 'light', 'dark', 'auto', or None.")
        values: dict = {}
        if text_color is not None: values["--chart-text-color"] = text_color
        if grid_color is not None: values["--chart-grid-color"] = grid_color
        if bg is not None:         values["--chart-bg"] = bg
        if font is not None:       values["--chart-font"] = font
        for name, val in css_vars.items():
            if name.startswith("--"):
                values[name] = val
        if overrides:
            values.update(overrides)
        self.config["theme"] = {
            "mode": mode,
            "preset": preset,
            "values": values,
        }
        return self

    def set_transition_speed(self, ms: int) -> "MyIO":
        self.config["transitions"]["speed"] = int(ms)
        return self

    def set_tooltip_options(self, suppress_y: bool = False) -> "MyIO":
        self.config["interactions"]["toolTipOptions"]["suppressY"] = suppress_y
        return self

    def set_reference_lines(
        self,
        x: Optional[Sequence[float]] = None,
        y: Optional[Sequence[float]] = None,
    ) -> "MyIO":
        self.config["referenceLines"] = {
            "x": list(x) if x is not None else None,
            "y": list(y) if y is not None else None,
        }
        return self

    def suppress_legend(self, suppress: bool = True) -> "MyIO":
        self.config["layout"]["suppressLegend"] = suppress
        return self

    def set_legend_title(self, title: Union[str, bool, None] = None) -> "MyIO":
        """Set, derive, or clear the legend title.

        Mirrors R's ``setLegendTitle()``: a string sets a literal title,
        ``True`` derives it from the grouping column, ``None``/``False``
        clears it (the default for every chart).
        """
        if title is None or title is False:
            self.config["layout"].pop("legendTitle", None)
            return self
        if title is True:
            self.config["layout"]["legendTitle"] = True
            return self
        if not isinstance(title, str):
            raise ValueError(
                "setLegendTitle(): `title` must be a single character string, "
                "TRUE, or NULL."
            )
        self.config["layout"]["legendTitle"] = title
        return self

    def suppress_axis(
        self,
        x_axis: Optional[bool] = None,
        y_axis: Optional[bool] = None,
    ) -> "MyIO":
        self.config["layout"]["suppressAxis"] = {"xAxis": x_axis, "yAxis": y_axis}
        return self

    def set_brush(self, direction: str = "xy", on_select: str = "highlight") -> "MyIO":
        if direction not in {"xy", "x", "y"}:
            raise ValueError("direction must be 'xy', 'x', or 'y'.")
        if on_select not in {"highlight", "export"}:
            raise ValueError("on_select must be 'highlight' or 'export'.")
        self.config["interactions"]["brush"] = {
            "enabled": True, "direction": direction, "onSelect": on_select,
        }
        return self

    def set_annotation(
        self,
        labels: Optional[Sequence[str]] = None,
        colors: Optional[Mapping[str, str]] = None,
        mode: str = "click",
    ) -> "MyIO":
        if mode != "click":
            raise ValueError("mode must be 'click'.")
        if labels is not None:
            if not labels or not all(isinstance(s, str) for s in labels):
                raise ValueError("`labels` must be a non-empty sequence of strings.")
        if colors is not None and not isinstance(colors, Mapping):
            raise TypeError("`colors` must be a dict like {'outlier': '#E63946'}.")
        self.config["interactions"]["annotation"] = {
            "enabled": True,
            "presetLabels": list(labels) if labels else None,
            "categoryColors": dict(colors) if colors else None,
            "mode": mode,
        }
        return self

    def set_export_options(
        self,
        png: bool = True,
        svg: bool = True,
        pdf: bool = True,
        clipboard: bool = True,
        csv: bool = True,
        title: Optional[str] = None,
    ) -> "MyIO":
        self.config["export"] = {
            "png": png, "svg": svg, "pdf": pdf,
            "clipboard": clipboard, "csv": csv, "title": title,
        }
        return self

    def set_facet(
        self,
        var: str,
        ncol: Optional[int] = None,
        min_width: int = 200,
        scales: str = "fixed",
        label_position: str = "top",
    ) -> "MyIO":
        if scales not in {"fixed", "free_x", "free_y", "free"}:
            raise ValueError("scales must be one of fixed/free_x/free_y/free.")
        if label_position not in {"top", "bottom"}:
            raise ValueError("label_position must be 'top' or 'bottom'.")
        if ncol is not None and ncol < 1:
            raise ValueError("ncol must be >= 1.")
        if min_width <= 0:
            raise ValueError("min_width must be positive.")
        self.config["facet"] = {
            "enabled": True, "var": var,
            "ncol": int(ncol) if ncol is not None else None,
            "minWidth": int(min_width),
            "scales": scales, "labelPosition": label_position,
        }
        return self

    def set_layer_opacity(self, label: str, opacity: float) -> "MyIO":
        if not 0.0 <= opacity <= 1.0:
            raise ValueError("opacity must be between 0 and 1.")
        for layer in self.config["layers"]:
            if layer["label"] == label:
                layer["options"]["opacity"] = opacity
                return self
        raise ValueError(f"Layer '{label}' not found.")

    def set_slider(
        self,
        param: str,
        label: str,
        min: float,
        max: float,
        value: float,
        step: Optional[float] = None,
        debounce: int = 200,
    ) -> "MyIO":
        if min >= max:
            raise ValueError(f"`min` must be less than `max` (got min={min}, max={max}).")
        if not (min <= value <= max):
            raise ValueError(
                f"`value` must be in [{min}, {max}] (got value={value})."
            )
        if debounce <= 0:
            raise ValueError("`debounce` must be positive.")
        sliders = self.config["interactions"].setdefault("sliders", [])
        sliders.append({
            "param": param, "label": label,
            "min": float(min), "max": float(max), "value": float(value),
            "step": float(step) if step is not None else None,
            "debounce": int(debounce),
        })
        return self

    def set_toggle(self, variable: str, format: Optional[str] = None) -> "MyIO":
        self.config["interactions"]["toggleY"] = {"variable": variable, "format": format}
        return self

    def set_linked_cursor(self, enabled: bool = True, axis: str = "x") -> "MyIO":
        if axis not in {"x", "y", "xy"}:
            raise ValueError("axis must be 'x', 'y', or 'xy'.")
        existing = self.config["interactions"].get("linked") or {}
        existing["cursor"] = bool(enabled)
        existing["cursorAxis"] = axis
        self.config["interactions"]["linked"] = existing
        return self

    def drag_points(self, enabled: bool = True) -> "MyIO":
        self.config["interactions"]["dragPoints"] = bool(enabled)
        return self

    # ----- output ----------------------------------------------------------

    def to_config(self) -> dict:
        return copy.deepcopy(self.config)

    def render(self) -> "MyIOWidget":
        from .widget import MyIOWidget
        return MyIOWidget(
            config=self.to_config(),
            width=self.width,
            height=self.height,
        )

    def _repr_mimebundle_(self, **kwargs):
        return self.render()._repr_mimebundle_(**kwargs)


# ---- module-level helpers --------------------------------------------------

def link_charts(
    *charts: MyIO,
    on: str,
    group: Optional[str] = None,
    cursor: bool = False,
    cursor_axis: str = "x",
) -> Tuple[MyIO, ...]:
    """Wire two or more :class:`MyIO` charts together for cross-selection.

    Mirrors R's ``linkCharts()``. Sets matching ``interactions.linked`` config
    on every chart so brush selections in one propagate to the others when
    rendered on the same page (no Crosstalk required — uses a shared group
    identifier and key column).
    """
    if len(charts) < 2:
        raise ValueError("link_charts() requires at least 2 charts.")
    if not isinstance(on, str) or not on:
        raise ValueError("`on` must be a non-empty column name.")
    if cursor_axis not in {"x", "y", "xy"}:
        raise ValueError("cursor_axis must be 'x', 'y', or 'xy'.")
    group_name = group or f"link_{int(time.time())}"
    for chart in charts:
        if not isinstance(chart, MyIO):
            raise TypeError("link_charts() only accepts MyIO instances.")
        chart.config["interactions"]["linked"] = {
            "enabled": True,
            "keyColumn": on,
            "group": group_name,
            "mode": "both",
            "cursor": bool(cursor),
            "cursorAxis": cursor_axis,
        }
    return charts
