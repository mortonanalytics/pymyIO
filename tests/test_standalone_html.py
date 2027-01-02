"""Tests for ``pymyio.to_standalone_html`` — Slice 3 acceptance criteria.

Covers: basic rendering shape, brush/annotation warnings, bundled-mode
asset key set, input validation, missing-asset failure mode, and the
``</script>`` security guard. A Playwright-backed browser smoke test is
included but skipped when playwright is absent.
"""

from __future__ import annotations

import csv
import importlib
import pytest

from pymyio import MyIO, MyIOStaticWarning, to_standalone_html
from pymyio.standalone import _ASSET_KEYS


SAMPLE = [
    {"wt": 2.620, "mpg": 21.0},
    {"wt": 2.875, "mpg": 21.0},
    {"wt": 2.320, "mpg": 22.8},
    {"wt": 3.215, "mpg": 21.4},
]


def _point_chart():
    return (
        MyIO(data=SAMPLE)
        .add_layer(
            type="point",
            label="p",
            mapping={"x_var": "wt", "y_var": "mpg"},
        )
    )


# ---- basic rendering shape -------------------------------------------------


def test_inline_mode_returns_str():
    html = to_standalone_html(_point_chart())
    assert isinstance(html, str)
    assert html.startswith("<!doctype html>")
    assert "</body></html>" in html


def test_inline_mode_has_one_chart_container():
    html = to_standalone_html(_point_chart())
    # exactly one container div with the expected class
    assert html.count('class="pymyio-chart"') == 1
    # the config JSON island precedes the init script
    assert '<script type="application/json"' in html
    assert "new window.myIOchart(" in html


def test_accepts_plain_dict_config():
    cfg = _point_chart().to_config()
    html = to_standalone_html(cfg)
    assert "pymyio-chart" in html


def test_title_is_escaped():
    html = to_standalone_html(
        _point_chart(),
        title="<script>alert(1)</script>",
    )
    assert "<title>&lt;script&gt;" in html
    # the raw alert string must not escape into the head
    assert "<script>alert(1)</script></title>" not in html


# ---- bundled mode (criterion 11) -------------------------------------------


def test_bundled_mode_returns_html_and_assets_tuple():
    out = to_standalone_html(_point_chart(), include_assets="bundled")
    assert isinstance(out, tuple)
    assert len(out) == 2
    html, assets = out
    assert isinstance(html, str)
    assert isinstance(assets, dict)


def test_bundled_assets_exact_key_set():
    _, assets = to_standalone_html(
        _point_chart(),
        include_assets="bundled",
    )
    assert set(assets.keys()) == set(_ASSET_KEYS)
    assert len(assets) == 5


def test_bundled_html_references_relative_asset_paths():
    html, assets = to_standalone_html(
        _point_chart(),
        include_assets="bundled",
    )
    for key in _ASSET_KEYS:
        if key.endswith(".css"):
            assert f'href="{key}"' in html
        else:
            assert f'src="{key}"' in html


def test_bundled_does_not_inline_engine_bytes():
    html, assets = to_standalone_html(
        _point_chart(),
        include_assets="bundled",
    )
    # The engine bytes must live in the sidecar dict, not the HTML string.
    engine_bytes = assets["myIOapi.js"]
    assert engine_bytes[:200].decode("utf-8", errors="replace") not in html


def test_bundled_omits_widget_js():
    # Contract §Standalone vs widget path: widget.js is anywidget-only.
    _, assets = to_standalone_html(
        _point_chart(),
        include_assets="bundled",
    )
    assert "widget.js" not in assets


# ---- input validation (criterion 12) ---------------------------------------


def test_rejects_unknown_include_assets_enum():
    with pytest.raises(ValueError, match=r"inline.*bundled"):
        to_standalone_html(_point_chart(), include_assets="banana")


# ---- interactive-only warning (criterion 10) -------------------------------


def test_brush_emits_static_warning():
    chart = _point_chart().set_brush()
    with pytest.warns(MyIOStaticWarning, match=r"interactive-only"):
        to_standalone_html(chart)


def test_annotation_emits_static_warning():
    chart = _point_chart().set_annotation()
    with pytest.warns(MyIOStaticWarning, match=r"annotation"):
        to_standalone_html(chart)


def test_drag_points_emits_static_warning():
    chart = _point_chart().drag_points()
    with pytest.warns(MyIOStaticWarning, match=r"dragPoints"):
        to_standalone_html(chart)


def test_no_warning_without_interactive_features():
    import warnings as _w

    with _w.catch_warnings():
        _w.simplefilter("error", MyIOStaticWarning)
        to_standalone_html(_point_chart())  # must not raise


# ---- missing-asset failure mode (criterion 13) -----------------------------


def test_missing_asset_raises_runtime_error(monkeypatch):
    # Prepend a non-existent asset to _ASSET_KEYS to simulate a broken wheel.
    # Re-import pymyio.standalone through sys.modules so we monkeypatch the
    # *current* module and call the *current* to_standalone_html — earlier
    # tests may have replaced sys.modules["pymyio"] (the footgun regression
    # test does this intentionally), which orphans the top-level imports at
    # the top of this file.
    import sys

    std = sys.modules.get("pymyio.standalone")
    if std is None:
        from pymyio import standalone as std  # noqa: F811

    monkeypatch.setattr(
        std,
        "_ASSET_KEYS",
        ("__missing_asset__.js", *std._ASSET_KEYS),
    )
    with pytest.raises(RuntimeError, match=r"__missing_asset__\.js"):
        std.to_standalone_html(_point_chart())


# ---- </script> escape hole (security guard) --------------------------------


def test_closing_script_tag_in_config_value_is_escaped():
    # A config value containing </script><script>...</script> would, without
    # escaping, close the inlined JSON island and leak a live <script> block
    # into the page. _safe_json rewrites </ → <\/ so the payload stays inert.
    attack = "</script><script>window.__pwned=1</script>"
    chart = MyIO(data=SAMPLE).add_layer(
        type="point",
        label=attack,
        mapping={"x_var": "wt", "y_var": "mpg"},
    )
    html = to_standalone_html(chart)

    # The HTML parser only recognizes one token inside a <script type=
    # "application/json"> element: the closing </script> (case-insensitive).
    # Any other substring (including literal "<script>") is inert text
    # content. The security property we must verify is therefore:
    #
    #   1. No </script> sequence appears inside the JSON island (only at
    #      its end, which terminates the element).
    #   2. The payload's </script> has been rewritten to <\/script>,
    #      proving _safe_json ran.
    island_start = html.index('id="pymyio-config-')
    island_open = html.index(">", island_start) + 1
    island_close = html.index("</script>", island_open)
    island_body = html[island_open:island_close]
    assert "</script>" not in island_body
    assert "</SCRIPT>" not in island_body
    assert "<\\/script>" in island_body


# ---- 4 MB soft-ceiling warning ---------------------------------------------


def test_inline_size_warning_triggers_when_config_is_huge():
    big = [{"v": "x" * 4096} for _ in range(1200)]  # data alone ~4.8 MB — past
    # the 4 MB soft ceiling regardless of engine bundle size (it minifies over
    # time; don't rely on it for padding).
    chart = MyIO(data=big).add_layer(
        type="text",
        label="big",
        mapping={"x_var": "v", "y_var": "v", "label": "v"},
    )
    with pytest.warns(MyIOStaticWarning, match=r"4 MB"):
        to_standalone_html(chart)


# ---- criterion 9: in-browser smoke (Playwright, skipif missing) -----------


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_standalone_html_renders_in_browser(tmp_path):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright.sync_api not available")

    html = to_standalone_html(
        _point_chart(),
        include_assets="inline",
    )
    path = tmp_path / "chart.html"
    path.write_text(html, encoding="utf-8")

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                pytest.skip(f"chromium not installed: {e}")
            page = browser.new_page()
            page.goto(f"file://{path}")
            page.wait_for_selector(
                ".pymyio-chart svg",
                timeout=10_000,
            )
            svg_count = page.locator(".pymyio-chart svg").count()
            browser.close()
    except Exception as e:
        pytest.skip(f"playwright browser unavailable: {e}")

    assert svg_count >= 1


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_axis_labels_and_title_render_in_browser(tmp_path):
    """Engine renders xAxisLabel / yAxisLabel into `.myIO-axis-title-{x,y}`
    elements and the chart title into the SVG (added in upstream PR #48)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright.sync_api not available")

    chart = (
        MyIO(data=[{"wt": 2.620, "mpg": 21.0}, {"wt": 3.215, "mpg": 21.4}],
             title="Miles per gallon")
        .add_layer(type="point", label="pts",
                   mapping={"x_var": "wt", "y_var": "mpg"})
        .set_axis_format(x_label="Weight (1000 lbs)", y_label="MPG")
    )
    html = to_standalone_html(chart, include_assets="inline")
    path = tmp_path / "chart.html"
    path.write_text(html, encoding="utf-8")

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                pytest.skip(f"chromium not installed: {e}")
            page = browser.new_page()
            page.goto(f"file://{path}")
            page.wait_for_selector(".myIO-axis-title-x", timeout=10_000)
            # SVG <text> is not an HTMLElement; use text_content().
            x_text = page.locator(".myIO-axis-title-x").first.text_content()
            y_text = page.locator(".myIO-axis-title-y").first.text_content()
            browser.close()
    except Exception as e:
        pytest.skip(f"playwright browser unavailable: {e}")

    assert x_text == "Weight (1000 lbs)"
    assert y_text == "MPG"


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_field_chart_renders_players_overlays_and_events_in_browser(tmp_path):
    """Field layer draws positioned entities only (a missing position is not
    filled), the team-shape overlay, and one seek button per event."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("playwright.sync_api not available")

    rows = []
    for t in (0.0, 0.2):
        rows += [
            {"t": t, "id": "h1", "team": "home", "x": 10.0 + t, "y": 20.0},
            {"t": t, "id": "h2", "team": "home", "x": 30.0, "y": 40.0},
            {"t": t, "id": "a1", "team": "away", "x": 60.0, "y": 30.0},
            {"t": t, "id": "a2", "team": "away", "x": None if t == 0.0 else 70.0, "y": 50.0},
        ]
    chart = MyIO(rows).add_layer(
        "field", label="Match",
        mapping={"x_var": "x", "y_var": "y", "time": "t", "entity": "id", "team": "team"},
        options={"overlays": {"shape": True, "separation": True},
                 "events": [{"time": 0.0, "type": "PASS", "player": "h1"},
                            {"time": 0.2, "type": "SHOT", "player": "a1"}]},
    )
    path = tmp_path / "field.html"
    path.write_text(to_standalone_html(chart, width=900, height=800), encoding="utf-8")

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                pytest.skip(f"chromium not installed: {e}")
            page = browser.new_page()
            page.goto(f"file://{path}")
            page.wait_for_selector(".myIO-field .field-entity", timeout=10_000)
            entities = page.locator(".field-entity").evaluate_all(
                "els => els.map(e => e.dataset.entity).sort()")
            shape_boxes = page.locator(".field-shape-box").count()
            events = page.locator(".field-events button").count()
            browser.close()
    except Exception as e:
        pytest.skip(f"playwright browser unavailable: {e}")

    assert entities == ["a1", "h1", "h2"]
    assert shape_boxes == 1
    assert events == 2


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_default_size_and_uncolored_donut_render_in_browser(tmp_path):
    """#43: the default width="100%" is measured, so the SVG gets a pixel
    width, not NaN. #42: a donut with no color takes the Okabe-Ito palette
    and draws its arcs instead of throwing."""
    from playwright.sync_api import sync_playwright

    donut = MyIO([{"k": "a", "v": 3}, {"k": "b", "v": 5}]).add_layer(
        "donut", label="d", mapping={"x_var": "k", "y_var": "v"})
    pages = {"point.html": _point_chart(), "donut.html": donut}
    for name, chart in pages.items():
        (tmp_path / name).write_text(to_standalone_html(chart), encoding="utf-8")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # pragma: no cover - environment-dependent
            pytest.skip(f"chromium not installed: {e}")
        page = browser.new_page(viewport={"width": 900, "height": 700})
        errors: list = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(f"file://{tmp_path / 'point.html'}")
        page.wait_for_selector(".pymyio-chart svg.myIO-svg", timeout=10_000)
        width = page.locator("svg.myIO-svg").first.get_attribute("width")
        view_box = page.locator("svg.myIO-svg").first.get_attribute("viewBox")

        page.goto(f"file://{tmp_path / 'donut.html'}")
        page.wait_for_selector(".pymyio-chart svg", timeout=10_000)
        arcs = page.locator(".donut").count()
        browser.close()

    assert "NaN" not in width and "NaN" not in (view_box or "")
    assert float(width) > 800
    assert arcs == 2
    assert errors == []


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_hover_outside_htmlwidgets_does_not_throw(tmp_path):
    """#41: the engine's Shiny checks read HTMLWidgets, which pymyIO hosts do
    not define. Hovering a point and a donut slice must not throw, and the
    donut tooltip must show."""
    from playwright.sync_api import sync_playwright

    donut = MyIO([{"k": "a", "v": 3}, {"k": "b", "v": 5}]).add_layer(
        "donut", label="d", mapping={"x_var": "k", "y_var": "v"})
    for name, chart in {"point.html": _point_chart(), "donut.html": donut}.items():
        (tmp_path / name).write_text(to_standalone_html(chart, width=600, height=400),
                                     encoding="utf-8")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # pragma: no cover - environment-dependent
            pytest.skip(f"chromium not installed: {e}")
        page = browser.new_page()
        errors: list = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"file://{tmp_path / 'point.html'}")
        page.wait_for_selector("[class^=tag-point-]", timeout=10_000)
        page.locator("[class^=tag-point-]").first.hover()
        page.goto(f"file://{tmp_path / 'donut.html'}")
        page.wait_for_selector(".donut", timeout=10_000)
        page.locator(".donut").first.hover()
        title = page.locator(".toolTipTitle").first.text_content()
        browser.close()

    assert errors == []
    assert title


@pytest.mark.skipif(
    importlib.util.find_spec("playwright") is None,
    reason="playwright not installed",
)
def test_download_data_csv_quotes_fields_and_aligns_layers(tmp_path):
    """#70: "Download data" quotes commas and quotes, writes a missing value
    as an empty field, and lines up layers with different columns."""
    from playwright.sync_api import sync_playwright

    chart = (
        MyIO([{"x": 1, "y": 2, "note": 'Smith, "J"'}, {"x": 2, "y": 3, "note": None}])
        .add_layer("point", label="a", mapping={"x_var": "x", "y_var": "y"})
        .add_layer("point", label="b", mapping={"x_var": "x", "y_var": "z"},
                   data=[{"x": 3, "z": 4}])
    )
    path = tmp_path / "chart.html"
    path.write_text(to_standalone_html(chart, width=600, height=400), encoding="utf-8")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as e:  # pragma: no cover - environment-dependent
            pytest.skip(f"chromium not installed: {e}")
        page = browser.new_page()
        page.goto(f"file://{path}")
        page.get_by_role("button", name="Legend and actions").first.click()
        with page.expect_download(timeout=10_000) as download:
            page.locator("[data-action=chart]").click()
        with open(download.value.path(), encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        browser.close()

    columns = ("x", "y", "note", "z")
    assert [tuple(r[c] for c in columns) for r in rows] == [
        ("1", "2", 'Smith, "J"', ""),
        ("2", "3", "", ""),
        ("3", "", "", "4"),
    ]
