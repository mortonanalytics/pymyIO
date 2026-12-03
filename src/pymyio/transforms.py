"""Layer-data transforms — Python ports of the R package's transform_registry.

Each transform takes ``(records, mapping, options)`` and returns a tuple of
``(records, meta)`` where ``records`` is the post-transform list of row dicts
and ``meta`` is the corresponding ``transformMeta`` block the JS engine reads.

Statistical transforms (loess, smooth, density, survfit, fit_distribution,
pairwise_test) are implemented Python-natively on numpy + scipy; numeric
output is not guaranteed to match R's ``stats`` package. All 20 registry
entries are live — no stubs.
"""

from __future__ import annotations

import itertools
import math
import warnings
from typing import Any, Callable, List, Mapping, Tuple

import numpy as np
from scipy import linalg as slinalg
from scipy import stats as sst

Records = List[dict]
TransformResult = Tuple[Records, dict]


# ---- Enum cheat sheet (contract §"Enum-value cheat sheet") -----------------

SMOOTH_METHODS = ("sma", "ema")
TEST_METHODS = ("t.test", "wilcox.test")
P_ADJUST_METHODS = ("none", "bonferroni", "holm", "bh")  # alias "BH" -> "bh"
DISTRIBUTIONS = ("normal", "gamma", "lognormal", "exponential")
QUANTILE_DOT_SOURCES = ("bootstrap", "posterior", "ensemble", "empirical")


def _meta(name: str, **details: Any) -> dict:
    return {"name": name, "sourceKeys": None, "derivedFrom": None, **details}


# ---- helpers ---------------------------------------------------------------

def _as_floats(records: Records, col: str) -> List[float]:
    out = []
    for row in records:
        v = row.get(col)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        out.append(float(v))
    return out


def _mean(xs: List[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def _variance(xs: List[float], ddof: int = 1) -> float:
    n = len(xs)
    if n - ddof <= 0:
        return float("nan")
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (n - ddof)


def _quantile(xs: List[float], q: float) -> float:
    """Linear-interpolation quantile (R type 7 default)."""
    if not xs:
        return float("nan")
    s = sorted(xs)
    h = (len(s) - 1) * q
    lo = int(math.floor(h))
    hi = int(math.ceil(h))
    if lo == hi:
        return s[lo]
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def _zip_xy(records: Records, x_col: str, y_col: str) -> Tuple[List[float], List[float]]:
    xs, ys = [], []
    for row in records:
        x, y = row.get(x_col), row.get(y_col)
        if x is None or y is None:
            continue
        if isinstance(x, float) and math.isnan(x):
            continue
        if isinstance(y, float) and math.isnan(y):
            continue
        xs.append(float(x))
        ys.append(float(y))
    return xs, ys


def order_group_values(values: List[Any]) -> List[Any]:
    """Port of R/order_group_values.R — shared positional-axis group order.

    Composites that hand out integer positions to a categorical variable must
    agree on the order: ascending sort, None/NaN last. R's factor-level rule
    has no Python analog (categorical dtype is lost by record coercion), and
    Python's codepoint string sort matches R's forced C-locale radix sort.
    Mixed-type values that cannot be compared keep their encounter order,
    matching R where a vector cannot mix types.
    """
    def _is_na(v: Any) -> bool:
        return v is None or (isinstance(v, float) and math.isnan(v))

    present = [v for v in values if not _is_na(v)]
    missing = [v for v in values if _is_na(v)]
    try:
        return sorted(present) + missing
    except TypeError:
        return list(values)


def group_key(value: Any) -> Any:
    """Collapse None/NaN to None so missing values form one group.

    Port of R's group_matches(): NaN != NaN, so grouping on raw values splits
    every missing row into its own group or drops it from ``==`` subsets.
    """
    if isinstance(value, (float, np.floating)) and math.isnan(value):
        return None
    return value


def group_labels(values: List[Any]) -> List[str]:
    """Port of R's group_labels(): string labels with missing values as "NA".

    When a present value already sanitizes to "NA", the missing group becomes
    "NA (missing)", then "NA (missing 2)", ... so the two never share a label.
    """
    def _tag(s: str) -> str:
        return "".join(c for c in s if c.isascii() and (c.isalnum() or c in "_-"))

    keys = [group_key(v) for v in values]
    existing = {_tag(str(k)) for k in keys if k is not None}
    missing_label, suffix = "NA", 1
    while _tag(missing_label) in existing:
        missing_label = "NA (missing)" if suffix == 1 else f"NA (missing {suffix})"
        suffix += 1
    return [missing_label if k is None else str(k) for k in keys]


# ---- transforms ------------------------------------------------------------

def transform_identity(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    return records, _meta("identity")


def _truthy(v: Any) -> bool:
    """R transform_cumulative()'s as_truthy() for one value: NA is False."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return False
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, float, np.integer, np.floating)):
        return v != 0
    return str(v).strip().lower() in ("true", "t", "1", "yes", "y")


def transform_cumulative(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Waterfall running totals. Port of R myIO's ``transform_cumulative()``.

    Each row gets ``_base_y`` (where its bar starts), ``_cumulative_y`` (where
    it ends) and ``_is_total``. A missing ``y_var`` counts as 0. Rows flagged
    by ``mapping["total"]`` span 0 to the final running total, and their
    ``y_var`` becomes that total, so the payload carries a number, not null.
    """
    y_col = mapping["y_var"]
    total_col = mapping.get("total")
    out, running = [], 0.0
    for row in records:
        v = row.get(y_col)
        delta = 0.0 if v is None or (isinstance(v, float) and math.isnan(v)) else float(v)
        base = running
        running += delta
        out.append({**row, y_col: delta, "_base_y": base, "_cumulative_y": running,
                    "_is_total": False})
    if total_col is not None:
        for row, src in zip(out, records):
            if _truthy(src.get(total_col)):
                row.update({"_base_y": 0.0, "_cumulative_y": running, "_is_total": True,
                            y_col: running})
    return out, _meta("cumulative", derivedFrom="input_rows")


def transform_mean(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Group rows by x_var; emit one row per group with mean(y_var)."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[key].append(float(v))
    out = [{x_col: k, y_col: _mean(groups[k])} for k in order]
    return out, _meta("mean")


def transform_summary(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Per-x summary: mean, sd, n, low_y/high_y as mean +/- sd."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[key].append(float(v))
    out = []
    for k in order:
        vals = groups[k]
        m = _mean(vals)
        sd = math.sqrt(_variance(vals)) if len(vals) > 1 else 0.0
        out.append({
            x_col: k, y_col: m,
            "mean": m, "sd": sd, "n": len(vals),
            "low_y": m - sd, "high_y": m + sd,
        })
    return out, _meta("summary")


def transform_lm(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Ordinary least-squares fit; emits the fitted line over the x range."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    xs, ys = _zip_xy(records, x_col, y_col)
    finite = [(x, y) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y)]
    xs, ys = [x for x, _ in finite], [y for _, y in finite]
    if len(xs) < 2:
        warnings.warn(
            "transform_lm requires at least 2 data points; returning empty.",
            UserWarning, stacklevel=2,
        )
        return [], _meta("lm", sourceKeys=[], derivedFrom="input_rows")
    n = len(xs)
    mean_x, mean_y = _mean(xs), _mean(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    if sxx == 0:
        return records, _meta("lm", note="zero variance in x")
    slope = sxy / sxx
    intercept = mean_y - slope * mean_x
    sorted_xs = sorted(set(xs))
    fitted = [{x_col: x, y_col: intercept + slope * x} for x in sorted_xs]
    return fitted, _meta("lm", slope=slope, intercept=intercept)


def transform_polynomial(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Polynomial least-squares of degree `options['degree']` (default 2)."""
    degree = int((options or {}).get("degree", 2))
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    xs, ys = _zip_xy(records, x_col, y_col)
    if len(xs) <= degree:
        return records, _meta("polynomial", note="insufficient data", degree=degree)
    coeffs = _polyfit(xs, ys, degree)
    sorted_xs = sorted(set(xs))
    fitted = [{x_col: x, y_col: _polyval(coeffs, x)} for x in sorted_xs]
    return fitted, _meta("polynomial", degree=degree, coefficients=list(coeffs))


def transform_residuals(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Subtract the OLS fit from y; emit (x, residual)."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    xs, ys = _zip_xy(records, x_col, y_col)
    if len(xs) < 2:
        return records, _meta("residuals", note="insufficient data")
    mean_x, mean_y = _mean(xs), _mean(ys)
    sxx = sum((x - mean_x) ** 2 for x in xs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    slope = sxy / sxx if sxx else 0.0
    intercept = mean_y - slope * mean_x
    out = [{x_col: x, y_col: y - (intercept + slope * x)} for x, y in zip(xs, ys)]
    return out, _meta("residuals", slope=slope, intercept=intercept)


def transform_quantiles(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Per-x five-number summary (boxplot stats)."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[key].append(float(v))
    out = []
    for k in order:
        vals = groups[k]
        out.append({
            x_col: k,
            "q0": _quantile(vals, 0.0),
            "q1": _quantile(vals, 0.25),
            "median": _quantile(vals, 0.5),
            "q3": _quantile(vals, 0.75),
            "q4": _quantile(vals, 1.0),
            "n": len(vals),
        })
    return out, _meta("quantiles")


def transform_quantile_dots(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Per-x quantile dot summary for uncertainty distributions."""
    opts = options or {}
    source = opts.get("source")
    if source not in QUANTILE_DOT_SOURCES:
        quoted = ", ".join(f"'{value}'" for value in QUANTILE_DOT_SOURCES)
        raise ValueError(
            "transform_quantile_dots(): `source` is required; one of "
            f"{quoted}."
        )

    n = int(opts.get("n", 20))
    if n < 1:
        raise ValueError("transform_quantile_dots(): `n` must be a positive integer.")
    if n > 50:
        warnings.warn(
            "quantile_dots: n > 50 degrades legibility; consider n <= 50.",
            UserWarning, stacklevel=2,
        )

    threshold = opts.get("threshold")
    if threshold is not None:
        threshold = float(threshold)

    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    source_keys: dict = {}
    order: list = []
    for index, row in enumerate(records, start=1):
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            source_keys[key] = []
            order.append(key)
        value = row.get(y_col)
        if value is not None and not (isinstance(value, float) and math.isnan(value)):
            groups[key].append(float(value))
        source_keys[key].append(str(row.get("_source_key", index)))

    probs = [(i + 0.5) / n for i in range(n)]
    out = []
    for key in order:
        values = groups[key]
        for rank, prob in enumerate(probs, start=1):
            value = _quantile(values, prob)
            relationship = None
            if threshold is not None:
                relationship = "below" if value < threshold else "above"
            out.append({
                x_col: key,
                "value": value,
                "quantile_rank": rank,
                "threshold_relationship": relationship,
                "_source_key": f"quantile_dot_{_safe_name(key)}_{rank}",
            })

    return out, _meta(
        "quantile_dots",
        source=source,
        n=n,
        threshold=threshold,
        sourceKeys=[source_keys[key] for key in order],
        derivedFrom="input_rows",
    )


def transform_median(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[key].append(float(v))
    out = [{x_col: k, y_col: _quantile(groups[k], 0.5)} for k in order]
    return out, _meta("median")


def transform_outliers(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Per-x rows flagged as outliers under the 1.5*IQR rule."""
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    for row in records:
        groups.setdefault(group_key(row.get(x_col)), []).append(row)
    out = []
    for key, rows in groups.items():
        ys = [r.get(y_col) for r in rows if isinstance(r.get(y_col), (int, float))]
        if len(ys) < 4:
            continue
        q1, q3 = _quantile(ys, 0.25), _quantile(ys, 0.75)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        for r in rows:
            v = r.get(y_col)
            if isinstance(v, (int, float)) and (v < lo or v > hi):
                out.append(r)
    return out, _meta("outliers")


def transform_ci(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Return a shaded band: per-x mean +/- z*sd/sqrt(n)."""
    level = float((options or {}).get("ci_level", 0.95))
    z = _normal_quantile(0.5 + level / 2)
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    groups: dict = {}
    order: list = []
    for row in records:
        key = group_key(row.get(x_col))
        if key not in groups:
            groups[key] = []
            order.append(key)
        v = row.get(y_col)
        if v is not None and not (isinstance(v, float) and math.isnan(v)):
            groups[key].append(float(v))
    out = []
    for k in order:
        vals = groups[k]
        if not vals:
            continue
        m = _mean(vals)
        se = math.sqrt(_variance(vals) / len(vals)) if len(vals) > 1 else 0.0
        out.append({x_col: k, y_col: m, "low_y": m - z * se, "high_y": m + z * se})
    return out, _meta("ci", level=level)


def transform_mean_ci(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    return transform_ci(records, mapping, options)


def transform_qq(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Sample vs theoretical-normal quantiles."""
    y_col = mapping["y_var"]
    ys = sorted(_as_floats(records, y_col))
    n = len(ys)
    if n == 0:
        return records, _meta("qq", note="empty data")
    pts = []
    for i, y in enumerate(ys, start=1):
        p = (i - 0.5) / n
        pts.append({"x_var": _normal_quantile(p), "y_var": y})
    return pts, _meta("qq")


# ---- not implemented (require scipy / specialized stats) ------------------

def _not_implemented(name: str, hint: str) -> Callable[..., TransformResult]:
    def _fn(records, mapping, options):
        raise NotImplementedError(
            f"transform '{name}' is not yet implemented in pymyIO. {hint}"
        )
    return _fn


def transform_loess(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Tricube-weighted local linear regression on an evenly-spaced grid.

    Python-native smoother (not R-parity). Matches the public shape R's
    ``stats::loess`` → ``predict`` on a ``seq(min, max, length.out=n_grid)``
    grid: returns ``n_grid`` rows keyed by the mapping's column names plus
    a synthetic ``_source_key`` of ``"grid_{i}"`` (1-indexed).
    """
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    xs, ys = _zip_xy(records, x_col, y_col)
    input_keys = [
        r.get("_source_key")
        for r in records
        if r.get(x_col) is not None and r.get(y_col) is not None
        and not (isinstance(r.get(x_col), float) and math.isnan(r.get(x_col)))
        and not (isinstance(r.get(y_col), float) and math.isnan(r.get(y_col)))
    ]
    opts = options or {}
    span = float(opts.get("span", 0.75))
    n_grid = int(opts.get("n_grid", 100))
    if len(xs) < 4:
        warnings.warn(
            "transform_loess requires at least 4 data points; returning empty.",
            UserWarning, stacklevel=2,
        )
        return [], _meta("loess", sourceKeys=[], derivedFrom="input_rows")

    xs_np = np.asarray(xs, dtype=float)
    ys_np = np.asarray(ys, dtype=float)
    grid = np.linspace(float(xs_np.min()), float(xs_np.max()), n_grid)
    k = max(2, int(round(span * len(xs_np))))
    fitted = np.empty(n_grid)
    for i, xq in enumerate(grid):
        dists = np.abs(xs_np - xq)
        bw = float(np.partition(dists, k - 1)[k - 1])  # k-th smallest distance
        if bw == 0.0:
            fitted[i] = float(np.mean(ys_np[dists == 0.0]))
            continue
        u = dists / bw
        w = np.where(u < 1.0, (1.0 - u ** 3) ** 3, 0.0)
        sw = w.sum()
        swx = (w * xs_np).sum()
        swy = (w * ys_np).sum()
        swxx = (w * xs_np * xs_np).sum()
        swxy = (w * xs_np * ys_np).sum()
        det = sw * swxx - swx * swx
        if det == 0.0:
            fitted[i] = float(swy / sw) if sw > 0 else float("nan")
        else:
            a = (swxx * swy - swx * swxy) / det
            b = (sw * swxy - swx * swy) / det
            fitted[i] = float(a + b * xq)

    out = [
        {x_col: float(grid[i]), y_col: float(fitted[i]),
         "_source_key": f"grid_{i + 1}"}
        for i in range(n_grid)
    ]
    return out, _meta(
        "loess",
        sourceKeys=[str(k) for k in input_keys if k is not None],
        derivedFrom="input_rows",
    )
def transform_smooth(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Simple or exponential moving average over x-sorted data.

    SMA: centered moving average via np.convolve (edge rows dropped).
    EMA: recursive alpha-blended update, seeded with the first value.
    """
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    opts = options or {}
    method = opts.get("method", "sma")
    if method not in SMOOTH_METHODS:
        raise ValueError(
            f"transform_smooth: unknown method {method!r}. "
            f"Valid methods: {', '.join(SMOOTH_METHODS)} (sma or ema)."
        )

    triples = []
    for row in records:
        x, y = row.get(x_col), row.get(y_col)
        if x is None or y is None:
            continue
        if isinstance(x, float) and math.isnan(x):
            continue
        if isinstance(y, float) and math.isnan(y):
            continue
        triples.append((float(x), float(y), row.get("_source_key")))
    if not triples:
        return [], _meta("smooth", sourceKeys=[], derivedFrom="input_rows")

    triples.sort(key=lambda t: t[0])
    xs = np.asarray([t[0] for t in triples], dtype=float)
    ys = np.asarray([t[1] for t in triples], dtype=float)
    keys = [t[2] for t in triples]

    if method == "sma":
        window = int(opts.get("window", 7))
        if window > len(ys):
            warnings.warn(
                f"transform_smooth: window={window} exceeds data length "
                f"{len(ys)}; clamping.",
                UserWarning, stacklevel=2,
            )
            window = len(ys)
        if window < 1:
            window = 1
        kernel = np.ones(window, dtype=float) / window
        smoothed = np.convolve(ys, kernel, mode="valid")
        drop = (window - 1) // 2
        drop_right = window - 1 - drop
        x_mid = xs[drop:len(xs) - drop_right] if drop_right else xs[drop:]
        k_mid = keys[drop:len(keys) - drop_right] if drop_right else keys[drop:]
        out = [
            {x_col: float(x_mid[i]), y_col: float(smoothed[i]),
             "_source_key": k_mid[i] if k_mid[i] is not None
                             else f"row_{drop + i + 1}"}
            for i in range(len(smoothed))
        ]
    else:  # ema
        alpha = float(opts.get("alpha", 0.3))
        if not (0.0 < alpha <= 1.0):
            raise ValueError(
                f"transform_smooth: alpha must be in (0, 1]; got {alpha!r}."
            )
        smoothed = np.empty_like(ys)
        smoothed[0] = ys[0]
        for i in range(1, len(ys)):
            smoothed[i] = alpha * ys[i] + (1.0 - alpha) * smoothed[i - 1]
        out = [
            {x_col: float(xs[i]), y_col: float(smoothed[i]),
             "_source_key": keys[i] if keys[i] is not None else f"row_{i + 1}"}
            for i in range(len(ys))
        ]
    return out, _meta(
        "smooth",
        sourceKeys=[r["_source_key"] for r in out],
        derivedFrom="input_rows",
    )
def transform_density(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Gaussian KDE on the ``y_var`` column, evaluated on a 128-point grid.

    Uses ``scipy.stats.gaussian_kde`` with Scott's rule by default (pass a
    numeric ``bandwidth`` option to override). Returns rows keyed by the
    literal strings ``"x_var"``, ``"low_y"``, ``"high_y"`` — these are NOT
    interpolated from the mapping.
    """
    y_col = mapping["y_var"]
    opts = options or {}
    mirror = bool(opts.get("mirror", False))
    n_grid = int(opts.get("n_grid", 128))
    bandwidth = opts.get("bandwidth", None)

    ys = [
        float(r[y_col]) for r in records
        if r.get(y_col) is not None
        and not (isinstance(r[y_col], float) and math.isnan(r[y_col]))
    ]
    if not ys:
        warnings.warn("transform_density: empty input.", UserWarning, stacklevel=2)
        return [], _meta("density", sourceKeys=None, derivedFrom="input_rows")

    y_np = np.asarray(ys, dtype=float)
    # Zero-variance pre-check: scipy silently succeeds on constant non-zero
    # input but the resulting density is meaningless. Use np.ptp (peak-to-
    # peak) rather than np.std — float-arithmetic noise leaves std slightly
    # above zero on constant arrays (e.g. std([3.14]*50) ~ 8.9e-16).
    if float(np.ptp(y_np)) == 0.0:
        warnings.warn(
            "transform_density: zero-variance input; density is undefined.",
            UserWarning, stacklevel=2,
        )
        return [], _meta("density", sourceKeys=None, derivedFrom="input_rows")

    try:
        if bandwidth is None:
            kde = sst.gaussian_kde(y_np)
        else:
            kde = sst.gaussian_kde(y_np, bw_method=float(bandwidth))
    except (np.linalg.LinAlgError, slinalg.LinAlgError):
        warnings.warn(
            "transform_density: scipy gaussian_kde failed (singular covariance).",
            UserWarning, stacklevel=2,
        )
        return [], _meta("density", sourceKeys=None, derivedFrom="input_rows")

    bw = float(kde.factor) * float(np.std(y_np))
    lo = float(y_np.min()) - 3.0 * bw
    hi = float(y_np.max()) + 3.0 * bw
    grid = np.linspace(lo, hi, n_grid)
    high = kde(grid)
    out = []
    for i in range(n_grid):
        h = float(high[i])
        low = -h if mirror else 0.0
        out.append({"x_var": float(grid[i]), "low_y": float(low), "high_y": h})
    return out, _meta("density", sourceKeys=None, derivedFrom="input_rows")
def transform_survfit(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Kaplan-Meier estimator with a Greenwood confidence interval.

    Port of R myIO's ``transform_survfit()``. Returns the step curve (a
    ``time = 0`` anchor, one row per event time, and a row at the last
    observed time when it follows the last event) with ``time``, ``surv``,
    ``ci_lower``, ``ci_upper`` (``S(t) +/- z * S(t) * sqrt(Greenwood sum)``,
    clipped to [0, 1]), ``n_risk``, ``n_event`` and ``censored = 0``, then
    one row per censored subject (``censored = 1``) at the curve's value at
    its time. ``options["level"]`` sets the CI level (default 0.95).
    """
    t_col, s_col = mapping["time"], mapping["status"]
    level = float((options or {}).get("level", 0.95))

    times, statuses, source_keys = [], [], []
    for row in records:
        t, s = row.get(t_col), row.get(s_col)
        key = row.get("_source_key")
        if t is None or s is None:
            warnings.warn(
                "survfit: dropping row with missing time or status.",
                UserWarning, stacklevel=2,
            )
            continue
        try:
            tv = float(t)
        except (TypeError, ValueError):
            warnings.warn(
                "survfit: dropping row with non-numeric time.",
                UserWarning, stacklevel=2,
            )
            continue
        if math.isnan(tv) or tv < 0:
            warnings.warn(
                "survfit: dropping row with NaN or negative time.",
                UserWarning, stacklevel=2,
            )
            continue
        if isinstance(s, bool):
            sv = int(s)
        elif isinstance(s, (int, np.integer)) and int(s) in (0, 1):
            sv = int(s)
        elif (isinstance(s, float) and not math.isnan(s)
              and float(s) == int(s) and int(s) in (0, 1)):
            sv = int(s)
        else:
            raise ValueError(
                f"survfit: status value {s!r} is not coercible to 0/1 or bool. "
                "Pass 0 = censored, 1 = event."
            )
        times.append(tv)
        statuses.append(sv)
        source_keys.append(key)

    if not times:
        return [], _meta("survfit", sourceKeys=[], derivedFrom="input_rows")

    # Sort by time, events before censorings at the same time (R: order(t, -s)).
    order = sorted(range(len(times)), key=lambda i: (times[i], -statuses[i]))
    ts = np.asarray([times[i] for i in order], dtype=float)
    ss = np.asarray([statuses[i] for i in order], dtype=int)
    keys = [source_keys[i] for i in order]

    out_time, out_surv, out_var = [0.0], [1.0], [0.0]
    out_risk, out_event = [len(ts)], [0]
    surv, var_sum = 1.0, 0.0
    for t in np.unique(ts[ss == 1]):
        n_i = int((ts >= t).sum())
        d_i = int(((ts == t) & (ss == 1)).sum())
        surv *= 1.0 - d_i / n_i
        if n_i * (n_i - d_i) > 0:
            var_sum += d_i / (n_i * (n_i - d_i))
        out_time.append(float(t)); out_surv.append(surv); out_var.append(var_sum)
        out_risk.append(n_i); out_event.append(d_i)
    t_max = float(ts.max())
    if t_max > out_time[-1]:
        out_time.append(t_max); out_surv.append(surv); out_var.append(var_sum)
        out_risk.append(int((ts == t_max).sum())); out_event.append(0)

    z = float(sst.norm.ppf(1 - (1 - level) / 2))
    lower = [max(0.0, s_ - z * s_ * math.sqrt(v)) for s_, v in zip(out_surv, out_var)]
    upper = [min(1.0, s_ + z * s_ * math.sqrt(v)) for s_, v in zip(out_surv, out_var)]
    rows = [
        {"time": out_time[i], "surv": float(out_surv[i]), "ci_lower": float(lower[i]),
         "ci_upper": float(upper[i]), "n_risk": out_risk[i], "n_event": out_event[i],
         "censored": 0, "_source_key": f"km_{i + 1}"}
        for i in range(len(out_time))
    ]
    for t, s_, key in zip(ts, ss, keys):
        if s_ != 0:
            continue
        # The curve's value at the censor time: the last step at or before it.
        j = max(i for i, step in enumerate(out_time) if step <= t)
        rows.append({"time": float(t), "surv": float(out_surv[j]), "ci_lower": float(lower[j]),
                     "ci_upper": float(upper[j]), "n_risk": 0, "n_event": 0,
                     "censored": 1, "_source_key": key})
    return rows, _meta(
        "survfit",
        sourceKeys=[str(k) for k in keys if k is not None],
        derivedFrom="input_rows",
    )


def transform_fit_distribution(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """MLE fit of a named distribution, evaluated as a PDF on a grid.

    Supported distributions: ``normal``, ``gamma``, ``lognormal``,
    ``exponential``. ``scipy.stats`` provides the fits; positive-support
    distributions pin ``floc=0`` to drop the nuisance location. Output
    rows use LITERAL keys ``"x_var"``/``"y_var"`` (not interpolated).
    """
    v_col = mapping["value"]
    opts = options or {}
    dist_name = opts.get("distribution", "normal")
    n_grid = int(opts.get("n_grid", 128))
    if dist_name not in DISTRIBUTIONS:
        raise ValueError(
            f"transform_fit_distribution: unknown distribution {dist_name!r}. "
            f"Valid: {', '.join(DISTRIBUTIONS)}."
        )
    values = []
    for r in records:
        v = r.get(v_col)
        if v is None:
            continue
        if isinstance(v, float) and math.isnan(v):
            continue
        values.append(float(v))
    if not values:
        raise ValueError("transform_fit_distribution: no data.")
    arr = np.asarray(values, dtype=float)

    if dist_name in ("gamma", "lognormal") and np.any(arr <= 0):
        raise ValueError(
            f"transform_fit_distribution: {dist_name} requires "
            "strictly positive values."
        )
    if dist_name == "exponential" and np.any(arr < 0):
        raise ValueError(
            "transform_fit_distribution: exponential requires "
            "non-negative values."
        )

    # scipy's FitDataError is a ValueError subclass (verified in 1.17).
    # Catch ValueError broadly to avoid a private scipy import path. The
    # post-fit degeneracy check for normal (scale==0 silently returned)
    # happens AFTER the try so it is not re-wrapped with positivity text.
    try:
        if dist_name == "normal":
            loc, scale = sst.norm.fit(arr)
        elif dist_name == "gamma":
            shape, loc, scale = sst.gamma.fit(arr, floc=0)
        elif dist_name == "lognormal":
            shape, loc, scale = sst.lognorm.fit(arr, floc=0)
        else:  # exponential
            loc, scale = sst.expon.fit(arr, floc=0)
    except ValueError as e:
        raise ValueError(
            f"transform_fit_distribution: {dist_name} fit failed — "
            f"positivity / data-domain violation: {e}"
        ) from e

    if dist_name == "normal":
        if float(scale) == 0.0:
            raise ValueError(
                "transform_fit_distribution: normal fit degenerate "
                "(scale==0); zero-variance input."
            )
        params = [float(loc), float(scale)]
        pdf = sst.norm.pdf
        pdf_args = (float(loc), float(scale))
    elif dist_name == "gamma":
        params = [float(shape), float(loc), float(scale)]
        pdf = sst.gamma.pdf
        pdf_args = (float(shape), float(loc), float(scale))
    elif dist_name == "lognormal":
        params = [float(shape), float(loc), float(scale)]
        pdf = sst.lognorm.pdf
        pdf_args = (float(shape), float(loc), float(scale))
    else:  # exponential
        params = [float(loc), float(scale)]
        pdf = sst.expon.pdf
        pdf_args = (float(loc), float(scale))

    grid = np.linspace(float(arr.min()), float(arr.max()), n_grid)
    ys = pdf(grid, *pdf_args)
    out = [
        {"x_var": float(grid[i]), "y_var": float(ys[i])}
        for i in range(n_grid)
    ]
    return out, _meta(
        "fit_distribution",
        sourceKeys=None,
        derivedFrom="input_rows",
        distribution=str(dist_name),
        params=params,
    )
def _adjust_p(raw_p, method):
    """Multiple-testing correction for a list of raw p-values.

    Supports ``"none"`` / ``None``, ``"bonferroni"``, ``"holm"`` (step-down),
    and ``"bh"`` (Benjamini-Hochberg step-up). ``None``/NaN p-values pass
    through unchanged — they never reach the adjustment frontier.
    """
    if method in ("none", None):
        return list(raw_p)
    n = sum(1 for p in raw_p if p is not None and not math.isnan(p))
    if n == 0:
        return list(raw_p)
    if method == "bonferroni":
        return [
            None if p is None else (None if math.isnan(p) else min(1.0, float(p) * n))
            for p in raw_p
        ]
    if method == "holm":
        idx = sorted(
            [i for i, p in enumerate(raw_p) if p is not None and not math.isnan(p)],
            key=lambda i: raw_p[i],
        )
        adj = list(raw_p)
        cur_max = 0.0
        for rank, i in enumerate(idx):
            v = min(1.0, float(raw_p[i]) * (n - rank))
            cur_max = max(cur_max, v)
            adj[i] = float(cur_max)
        return adj
    if method == "bh":
        idx = sorted(
            [i for i, p in enumerate(raw_p) if p is not None and not math.isnan(p)],
            key=lambda i: raw_p[i],
        )
        adj = list(raw_p)
        running_min = 1.0
        for rank in range(len(idx) - 1, -1, -1):
            i = idx[rank]
            v = min(1.0, float(raw_p[i]) * n / (rank + 1))
            running_min = min(running_min, v)
            adj[i] = float(running_min)
        return adj
    raise ValueError(
        f"Unknown p_adjust method {method!r}. "
        "Valid: none, bonferroni, holm, bh (alias BH)."
    )


def _pairwise_label(p):
    """R-style significance label matching stars on the p-value."""
    if p is None:
        return "p = NA"
    if p < 0.001:
        return "p < 0.001 ***"
    if p < 0.01:
        return f"p = {p:.3f} **"
    if p < 0.05:
        return f"p = {p:.3f} *"
    return f"p = {p:.2f} ns"


def transform_pairwise_test(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Pairwise hypothesis test with optional multiple-testing correction.

    Returns bracket rows with literal string keys (``x1``, ``x2``, ``y``,
    ``group1``, ``group2``, ``p_value``, ``label``, ``method``, ``statistic``)
    stacked vertically over the y_var range.
    """
    x_col, y_col = mapping["x_var"], mapping["y_var"]
    opts = options or {}
    method = opts.get("method", "t.test")
    if method not in TEST_METHODS:
        raise ValueError(
            f"transform_pairwise_test: unknown method {method!r}. "
            f"Valid: {', '.join(TEST_METHODS)}."
        )
    p_adjust_raw = opts.get("p_adjust", "none")
    p_adjust = "bh" if p_adjust_raw == "BH" else p_adjust_raw
    if p_adjust not in ("none", None) and p_adjust not in P_ADJUST_METHODS:
        raise ValueError(
            f"transform_pairwise_test: unknown p_adjust {p_adjust_raw!r}. "
            f"Valid: {', '.join(P_ADJUST_METHODS)} (plus alias BH)."
        )
    paired = bool(opts.get("paired", False))
    step_fraction = float(opts.get("step_fraction", 0.08))
    comparisons = opts.get("comparisons", None)

    # Group rows; coerce label to str; fail-fast on non-numeric y.
    groups = {}
    order = []
    raw_first = {}
    for row in records:
        raw_g = group_key(row.get(x_col))
        if raw_g is None:
            continue
        g = str(raw_g)
        y = row.get(y_col)
        if y is None:
            continue
        if not isinstance(y, (int, float)) or isinstance(y, bool):
            raise TypeError(
                f"transform_pairwise_test: y_var must be numeric; "
                f"got {type(y).__name__} for group {g!r}."
            )
        if isinstance(y, float) and math.isnan(y):
            continue
        if g not in groups:
            groups[g] = []
            order.append(g)
            raw_first[g] = raw_g
        groups[g].append(float(y))
    # Positions must match the ones composite_boxplot hands out, or the
    # significance brackets span the wrong pair of boxes.
    order = [str(v) for v in order_group_values([raw_first[g] for g in order])]
    if len(order) < 2:
        raise ValueError(
            f"transform_pairwise_test: need at least 2 groups; got {len(order)}."
        )
    pairs = list(comparisons) if comparisons else list(itertools.combinations(order, 2))
    if len(pairs) > 15:
        warnings.warn(
            f"transform_pairwise_test: {len(pairs)} comparisons exceeds 15; "
            "correction loses power and brackets will overlap.",
            UserWarning, stacklevel=2,
        )
    raw_stats = []
    raw_ps = []
    for g1, g2 in pairs:
        a = np.asarray(groups.get(g1, []), dtype=float)
        b = np.asarray(groups.get(g2, []), dtype=float)
        if len(a) < 2 or len(b) < 2 or (paired and len(a) != len(b)):
            raw_stats.append(None)
            raw_ps.append(None)
            continue
        if method == "t.test":
            if paired:
                res = sst.ttest_rel(a, b)
            else:
                res = sst.ttest_ind(a, b, equal_var=False)
        else:  # wilcox.test
            if paired:
                res = sst.wilcoxon(a, b)
            else:
                res = sst.mannwhitneyu(a, b, alternative="two-sided")
        stat = float(res.statistic)
        p = float(res.pvalue)
        # DA §2 finding 4: scipy may return nan p-value silently.
        if math.isnan(p):
            raw_stats.append(None)
            raw_ps.append(None)
        else:
            raw_stats.append(stat)
            raw_ps.append(p)
    adj_ps = _adjust_p(raw_ps, p_adjust)

    all_y = [y for g in order for y in groups[g]]
    y_min = float(min(all_y))
    y_max = float(max(all_y))
    y_range = (y_max - y_min) or 1.0
    step = step_fraction * y_range

    pos = {g: i + 1 for i, g in enumerate(order)}
    order_idx = sorted(
        range(len(pairs)),
        key=lambda i: abs(pos[pairs[i][1]] - pos[pairs[i][0]]),
    )
    level_for = [0] * len(pairs)
    for k, i in enumerate(order_idx):
        level_for[i] = k
    out = []
    for i, (g1, g2) in enumerate(pairs):
        p = adj_ps[i]
        out.append({
            "x1": int(pos[g1]), "x2": int(pos[g2]),
            "y": float(y_max + step * (level_for[i] + 1)),
            "group1": str(g1), "group2": str(g2),
            "p_value": (None if p is None else float(p)),
            "label": _pairwise_label(None if p is None else float(p)),
            "method": str(method),
            "statistic": (None if raw_stats[i] is None else float(raw_stats[i])),
        })
    return out, _meta("pairwise_test", sourceKeys=None, derivedFrom="input_rows")


def transform_lttb(records: Records, mapping: Mapping[str, str], options) -> TransformResult:
    """Largest-Triangle-Three-Buckets downsampling for line layers.

    Reduces the series to at most ``options['threshold']`` rows (default 2000),
    always keeping the first and last point. Mirrors R's transform_lttb: runs
    on the in-memory path, independent of any SQL-side LTTB.
    """
    opts = options or {}
    threshold = opts.get("threshold", 2000)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) \
            or math.isnan(threshold) or threshold < 3:
        raise ValueError(
            "transform_lttb(): `threshold` must be a single number >= 3."
        )
    threshold = int(math.floor(threshold))

    x_col, y_col = mapping["x_var"], mapping["y_var"]
    xs: List[float] = []
    ys: List[float] = []
    for row in records:
        for col, acc in ((x_col, xs), (y_col, ys)):
            v = row.get(col)
            try:
                fv = float(v)
            except (TypeError, ValueError):
                fv = math.nan
            if math.isnan(fv):
                raise ValueError(
                    "transform_lttb(): requires non-NA numeric x and y values. "
                    "Remove or impute missing values before downsampling."
                )
            acc.append(fv)

    keep = _lttb_select(xs, ys, threshold)
    return [records[i] for i in keep], _meta("lttb", derivedFrom="input_rows")


def _lttb_select(xs: List[float], ys: List[float], threshold: int) -> List[int]:
    """Indices (sorted, first/last always included) selected by LTTB."""
    n = len(xs)
    if n == 0:
        return []
    if threshold >= n or threshold < 3:
        return list(range(n))

    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=float)
    sampled = [0]
    a = 0
    bucket_size = (n - 2) / (threshold - 2)

    for i in range(1, threshold - 1):
        avg_start = int(math.floor(i * bucket_size)) + 1
        avg_end = min(int(math.floor((i + 1) * bucket_size)) + 1, n - 1)
        avg_x = float(x[avg_start:avg_end + 1].mean())
        avg_y = float(y[avg_start:avg_end + 1].mean())

        # Half-open candidate range: adjacent buckets share an endpoint, so an
        # inclusive upper bound could select the same point twice on flat or
        # collinear geometry. bucket_size > 1 whenever threshold < n, so the
        # range is never empty.
        range_start = int(math.floor((i - 1) * bucket_size)) + 1
        range_end = min(int(math.floor(i * bucket_size)) + 1, n - 1)
        idxs = np.arange(range_start, range_end)

        ax, ay = x[a], y[a]
        areas = np.abs((ax - avg_x) * (y[idxs] - ay) - (ax - x[idxs]) * (avg_y - ay))
        chosen = int(idxs[int(np.argmax(areas))])
        sampled.append(chosen)
        a = chosen

    sampled.append(n - 1)
    return sampled


# ---- registry --------------------------------------------------------------

REGISTRY: dict = {
    "identity": transform_identity,
    "cumulative": transform_cumulative,
    "mean": transform_mean,
    "summary": transform_summary,
    "lm": transform_lm,
    "polynomial": transform_polynomial,
    "residuals": transform_residuals,
    "quantiles": transform_quantiles,
    "quantile_dots": transform_quantile_dots,
    "median": transform_median,
    "outliers": transform_outliers,
    "ci": transform_ci,
    "mean_ci": transform_mean_ci,
    "qq": transform_qq,
    "loess": transform_loess,
    "smooth": transform_smooth,
    "density": transform_density,
    "survfit": transform_survfit,
    "fit_distribution": transform_fit_distribution,
    "pairwise_test": transform_pairwise_test,
    "lttb": transform_lttb,
}


def get_transform(name: str) -> Callable[..., TransformResult]:
    if name not in REGISTRY:
        raise ValueError(
            f"Unknown transform '{name}'. Available transforms: "
            f"{', '.join(REGISTRY)}."
        )
    return REGISTRY[name]


# ---- numeric helpers -------------------------------------------------------

def _polyfit(xs: List[float], ys: List[float], degree: int) -> List[float]:
    """Solve Vandermonde least squares without numpy: returns highest-degree-first."""
    n = degree + 1
    # Build normal equations A^T A c = A^T y where A_{ij} = xs[i]^j
    ata = [[0.0] * n for _ in range(n)]
    aty = [0.0] * n
    for x, y in zip(xs, ys):
        powers = [x ** j for j in range(n)]
        for i in range(n):
            aty[i] += powers[i] * y
            for j in range(n):
                ata[i][j] += powers[i] * powers[j]
    coeffs_low_first = _solve(ata, aty)
    return list(reversed(coeffs_low_first))


def _polyval(coeffs_high_first: List[float], x: float) -> float:
    """Horner-rule evaluation; coeffs are highest-degree first."""
    out = 0.0
    for c in coeffs_high_first:
        out = out * x + c
    return out


def _solve(a: List[List[float]], b: List[float]) -> List[float]:
    """Gauss-Jordan elimination on a small dense system."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[pivot] = m[pivot], m[i]
        if m[i][i] == 0:
            raise ValueError("Singular matrix in least-squares solve.")
        for r in range(n):
            if r == i:
                continue
            factor = m[r][i] / m[i][i]
            for c in range(i, n + 1):
                m[r][c] -= factor * m[i][c]
    return [m[i][n] / m[i][i] for i in range(n)]


def _normal_quantile(p: float) -> float:
    """Inverse standard-normal CDF."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    return float(sst.norm.ppf(p))


def _safe_name(value: Any) -> str:
    out = []
    for char in str(value):
        out.append(char if char.isalnum() or char in "._" else ".")
    result = "".join(out).strip(".")
    return result or "X"
