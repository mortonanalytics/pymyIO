# Changelog

All notable changes to pymyIO are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- "Download data" writes a valid CSV: fields with a comma, quote or line break
  are quoted, a missing value is an empty field instead of `null`, and layers
  with different columns line up under one header. Engine fix in myIO #262;
  `vendor/myIO` bumped to `a037a9c` (closes #70).

## [0.7.0] — 2026-12-02

### Added

- **Slider along the walk in `mydar_cloud_view()`** (parity with myIO #206):
  the myDAR app's slider under the map viewer when the walk has a track. In
  3D it turns the view about that point of the walk and cuts away what lies
  nearer than half the view's height in front of it, so a wall does not hide
  the room behind; Whole walk returns to the full scan. In 2D it centers the
  plan on the point and marks it. `slider=False` hides it; on a raw
  `pointcloud` layer the option is `slider`. `vendor/myIO` bumped to
  `8602d95` (also picks up the funnel label fix, myIO #205).
- **`MyIOWidget.update_options()`** (#45, parity with myIO's
  `updateMyIOOptions()`, myIO #193). Merges new options into layers of a
  drawn chart by label and updates it in place, without a redraw: a field
  chart keeps playback time, selection and metric window across overlay
  changes, and a point cloud keeps its camera. Works in notebooks and in
  Shiny for Python (`chart.widget.update_options(...)`). Field options are
  validated the same way `add_layer()` validates them.
- The gallery's Sports overlay controls and the myDAR profile line now
  update their charts in place.

### Fixed

- Hovering a chart in a notebook or standalone page no longer throws
  `HTMLWidgets is not defined`, and donut and treemap tooltips show again
  (#41). Engine fix in myIO #204; `vendor/myIO` bumped to `eb637cd`.

- An omitted `color` now defaults the way R `addIoLayer()` does (#42): the
  Okabe-Ito palette for donut, treemap, sankey, waffle, funnel, radar and
  parallel, and its first color for other ungrouped layers. A donut with no
  color used to draw nothing and throw in the engine.
- `to_standalone_html()` with the default `width="100%"` (or any CSS size)
  measures the container before drawing, as the widget does, instead of
  passing the string to the engine and getting an SVG `width="NaN"` (#43).
- Engine sync to myIO 1.5.0 (`vendor/myIO` bumped to `74295aa`;
  closes #63, #64, #65):
  - In the `pointcloud` 2D plan, the scale bar, the phone's path and the
    slider's focus ring take whichever of dark or light ink contrasts with
    `--chart-bg`, so they stay visible on a dark theme (myIO #212, #215).
  - Hovering a `raster` cell sends the Shiny rollover input, and touch shows
    the cell's tooltip (myIO #214).
  - The engine is rebuilt against alasql 4.23.1 (myIO #210).
- `read_mydar_points()` and `read_mydar_walk()` return points sorted by x, y
  and z, as myIO 1.5.0 does, so the rows, the `max_points` thinning and
  `point_id` no longer depend on the order the writer stored them in (COPC
  files are in octree order). `point_id` is the row in that sorted cloud, and
  the bundled `mydar_iphone_walk()` points are in the same order (myIO #219).
- Charts draw in JupyterLab, Notebook and Shiny for Python without a host
  workaround. Those hosts load `widget.js` from a `blob:` URL, where it could
  not find the engine files beside it and threw `Invalid URL`. It now asks
  the kernel for them over the widget's comm, once per page. Both
  `shinywidgets.render_widget` and `pymyio.shiny.render_myio` work in a plain
  Shiny app, and the gallery drops its `_base_url` patch and static mount.
- Waterfall: the `cumulative` transform is ported from R. Rows carry
  `_base_y`, `_cumulative_y` and `_is_total`, `y_var` stays the step's own
  value, and a total row (an `NA` value is fine) spans 0 to the final running
  total. It used to drop the total row and draw NaN bars.
- Treemap data is nested as `{name, children}` by `level_1` then `level_2`,
  as R's `build_tree()` does, in `add_layer()` and in keyframes. Flat rows
  drew nothing and threw in the engine.
- `survfit` is ported from R: per group, a step curve, its CI band and
  censor marks, with R's Greenwood interval (`options={"level": 0.95}`,
  `showCI`, `showCensor`). The transform now returns R's columns (`surv`,
  `ci_lower`, `ci_upper`, `n_risk`, `n_event`, `censored`); the old
  `survival`/`low_y`/`high_y` rows did not match the layer mapping and drew
  NaN paths. A color vector gives each group its own color.
- `area` requires `low_y` and `high_y`, as in R. The engine draws a
  horizontal area only as a band, so the `y_var` form drew NaN paths; it now
  raises. The gallery's Area tab shows forecast bands, as myIO's does.
- `requires-python` is `>=3.10`. anywidget 0.10, which pymyIO pins, needs
  3.10, so 0.6.1 could not be installed on 3.9 anyway.
- A `NOTICE` file, shipped in the wheel and sdist, credits the bundled
  third-party JavaScript: D3, d3-hexbin, d3-sankey and AlaSQL 4.23.1 (MIT,
  Andrey Gershun), as myIO's `inst/COPYRIGHTS` does (myIO #221).

## [0.6.1] — 2026-11-16

### Added

- **One map viewer for myDAR walks** (parity with myIO #202, #203).
  `mydar_cloud_view()` is now the walk's 2D and 3D map:
  - 2D shows the plan over the orthophoto. 3D shows the cloud with the
    orthophoto draped on the DEM, on the app's dark background.
  - A Points / Mesh switch shows the phone's scene mesh.
  - The LiDAR, Camera, Classes and Ortho chips work independently.
  - The track is drawn as its uncertainty band.
  - The new `profile` argument draws the profile line, and a 2D Select tool
    sends `point_id`s to linked charts (`selectable`). `surface` sets the
    starting 3D surface.
- **Dashboard:** `mydar_dashboard()` leads with that one viewer, linked to the
  profile, and drops the separate plan panel and its `plan_points` argument,
  as R does. The gallery's myDAR tab does the same.
- **`read_mydar_mesh()`** reads `walk.mesh.usdz`, and `read_mydar_walk()`
  reads it as `walk.mesh` (`max_triangles`).
  - With a CRS, the phone's east-north-up vertices are converted through
    WGS84 into the walk's CRS. This needs pyproj, which is now in the
    `mydar` extra.
  - Larger meshes are simplified by vertex clustering.
- **Data:** `mydar_iphone_walk()` now holds the walk's mesh (11,219
  triangles), converted from myIO's rebuilt dataset (autodar `5f3aeb4`) in
  local coordinates only. The other tables are unchanged.
- **New `pointcloud` options:**
  - mapping `source` packs a per-point source array (`src`);
  - `pymyio.chart.pointcloud_terrain()` and `pointcloud_mesh()` pack the
    `terrain` and `mesh` options;
  - `trackBand`, `surface`, `profile`, `selectable` and `caption.cameraNote`
    are passed through.

### Changed

- **Engine bump** (`6021ed7` → `0111d11`): the single myDAR viewer with
  draped orthophoto, mesh, track band and Select (myIO #202). The 3D
  background is dark, the profile line is clipped to the data, and the
  phone's path is drawn only in 2D when the band is shown (myIO #203).
- **Accuracy card wording follows the app:** map position keeps one decimal
  below 100 m ("±16.8 m"), and a withheld camera band reads "past 5 m
  withheld, over 15 cm".

## [0.6.0] — 2026-11-15

### Added

- **myDAR walks** (parity with myIO #201). New `pymyio.mydar` module:
  - Readers: `read_mydar_walk()` returns a `MydarWalk`; the single-file
    readers are `read_mydar_points()`, `read_mydar_terrain()`,
    `read_mydar_orthophoto()`, `read_mydar_gpkg()` and
    `read_mydar_trajectory()`. They need the new `pymyio[mydar]` extra
    (pandas, laspy[lazrs], rasterio, pyogrio, shapely) and name it when a
    package is missing. `local=True` moves every table to walk-local
    coordinates by subtraction only. The orthophoto comes back as a PNG
    holding only its pixels (IHDR, IDAT, IEND), with its extent.
  - Views: `mydar_cloud_view()`, `mydar_plan_view()`,
    `mydar_orthophoto_view()`, `mydar_terrain_view()`, `mydar_profile()` /
    `mydar_profile_view()`, `mydar_trajectory_view()`, `mydar_gps_view()`,
    `mydar_sigma_view()` and `mydar_accuracy_view()`. They build the same
    layers and options as R, and need only pandas. R's `from` argument is
    `from_`.
  - `mydar_dashboard()` returns a `MydarDashboard`. It lays out the 3D cloud
    and the plan view over the orthophoto first, then the profile, then the
    quality charts, with the same plan-to-profile brushing and time cursor
    as R. `.to_html()` and `.save()` write one self-contained page, and it
    displays in a notebook.
  - Data: `mydar_iphone_walk()` and `mydar_iphone_cloud()` return the real
    iPhone walk myIO ships, in local coordinates only (no origin, no CRS, no
    feature layers). The tables are converted from myIO's `.rda` by
    `data-raw/mydar_iphone_walk.R` and read back bit for bit. The
    500,000-point cloud is myIO's own `inst/extdata` file, which the wheel
    includes from the submodule.
  - The gallery has a "myDAR walk" tab, and there is a guide at
    `docs/mydar.md` and an example at `examples/mydar_walk.py`.
- **`raster`, `image` and `pointcloud` chart types** (myIO #201).
  `pointcloud` packs its points into the layer options as base64 typed
  arrays, byte for byte as R does, and stands alone. Mapped `raster`,
  `image` and `pointcloud` columns must exist and be numeric, as in R.
- **`MyIO.set_equal_aspect()`** (R `setEqualAspect()`): equal units per pixel
  on x and y.
- Line layers take `options={"curveType": "linear", "showPoints": False}`,
  and point layers take `options={"pointRadius": ...}`. These are documented
  in `docs/charts.md`.

- **Field tracking chart** (parity with myIO #178). `add_layer(type="field")`
  plays back player and ball positions on a pitch, with a trail for the
  selected player, event seek buttons, and tactical overlays. Mapping needs
  `x_var`, `y_var`, `time` (numeric seconds) and `entity`; `team`, `label` and
  `kind` are optional. Options carry R's names: `pitchLength`, `pitchWidth`,
  `maxGap`, `events` (a list of dicts or a data frame, coerced to records with
  missing cells dropped), `overlays={"shape": bool, "separation": bool}`,
  `minPlayers`, `excludeEntities` and `metricWindow=(start, end)`, validated as
  in R's `validate_field_options()`. Missing positions serialize as `null` and
  stay in place, so the engine never interpolates across them. The gallery has
  a Sports tab on the Metrica Sports Sample Game 1 clip myIO uses.

### Changed

- **Engine bump** (`e05755f` → `6021ed7`): the `raster`, `image` and
  `pointcloud` renderers, with regl loaded lazily; `setEqualAspect`; line
  `curveType` / `showPoints` and point `pointRadius`. Continuous x axes now
  keep tick labels level at every width, with about one tick per 70 px
  instead of rotated labels below 550 px. This changes how numeric x axes
  look on narrow charts. The inline legend wraps instead of drawing over the
  x-axis title, and it leaves out image and text layers (myIO #201). The
  range also includes `updateMyIOOptions()` (myIO #195); Python does not
  expose it yet (#45).
- **Engine bump** (`2ada461` → `e05755f`): the `field` renderer and its
  overlay metrics (myIO #169, #178); Shiny rollover input from donut and
  treemap hover (myIO #187); alasql 4.22.0.
- **Engine bump** (`b023b64` → `2ada461`): hovering lollipop, dumbbell, range
  bar, candlestick, heatmap, waffle, beeswarm, quantile dots, bump, radar,
  funnel, parallel, waterfall and sankey charts now shows a tooltip; regression
  stats text and comparison brackets follow the theme's text colour and font;
  whiskers, error bars, candlestick wicks and waterfall connectors follow the
  theme's stroke colour; parallel dimension labels draw inside their axis
  groups; alasql 4.20.0. No Python API change.

### Fixed

- **Grouped radar and parallel charts render** (parity with myIO #167).
  `add_layer(type="radar" | "parallel", mapping={..., "group": ...})` split the
  data into one layer per group, which the engine rejects for standalone types,
  so the chart showed "No data to display". Both now stay one layer with
  `group` in the mapping, which their renderers already draw per group.

## [0.5.0] — 2026-10-03

### Changed

- **Engine bump to myIO v1.4.0** (`1a6fde1` → `b023b64`): linked cursor
  now renders `cursor_axis="y"` and `"xy"`; `set_tooltip_options(suppress_y=True)`
  and `set_layer_opacity()` on donut/gauge/grouped bar take effect; radar
  follows the theme; `set_transition()` easing applies to every chart type;
  bump charts draw rank 1 first with whole-number ticks; funnel drops its
  non-functional legend; widget lifecycle and rendering stability fixes.

### Fixed

- **Missing group values form one group labeled `"NA"`** (parity with
  myIO 1.4.0 `group_matches`/`group_labels`). Previously a NaN group produced
  a layer labeled `"nan"` with no rows. Applies to grouped layers and the
  boxplot, violin, ridgeline, qq and fan composites and the per-x
  transforms. When a present value already reads as `"NA"`, the missing group
  becomes `"NA (missing)"`.
- **`transform_lm`** drops non-finite x/y and returns an empty result with a
  warning when fewer than two points remain, instead of passing the raw rows
  through as the fitted line.
- **`validate_spec`** reports `INVALID_MAPPING` for null, numeric, empty, or
  list-valued mappings, and validates every column in a `parallel`
  `dimensions` list. The code is not yet in the shared schema's
  `error_codes`, so `ERROR_CODES` is unchanged.

## [0.4.0] — 2026-07-29

### Added

- **`add_keyframe()`** (parity with myIO v1.3.0's `addKeyframe`,
  [myIO#101](https://github.com/mortonanalytics/myIO/pull/101)): register
  named data states for sequential chart storytelling. A single-layer chart
  accepts a data frame directly; multi-layer charts take a dict keyed by
  layer label, with omitted layers carrying forward from the previous
  keyframe. Snapshots are serialized through each layer's own transform.
  R's Shiny proxy helpers `setKeyframe()`/`stepKeyframe()` are not ported —
  there is no Python proxy surface (same precedent as
  `myIOProxy`/`setTransition`).
- **`set_legend_title()`** (parity with `setLegendTitle`): a string sets a
  literal legend title, `True` derives it from the grouping column,
  `None`/`False` clears it.
- **Ridgeline y-axis group labels**: ridgeline composites now emit
  `axes.yTickLabels` mapping baseline positions to group names, and default
  `yAxisLabel` to the grouping column.
- **`order_group_values`**: shared deterministic ordering rule (ascending,
  missing last) for positional-axis groups — boxplot/violin/ridgeline
  positions and `pairwise_test` bracket endpoints now agree on it instead
  of data-encounter order.

### Changed

- **Engine bump to myIO v1.3.0** (`1dbc008` → `423d6da`, 61 upstream
  commits — the 1.3.0 stabilization pass, #101/#102): data keyframes,
  legend titles, y-domain zero-baseline scale hints for
  bar/groupedBar/lollipop, left-margin auto-fit, treemap FAB gutter,
  Crosstalk keyspace guard for `setLinked`, and visual-review defect fixes.
- **Grouped layers are labeled with the bare group value** (`"Core"`, not
  `"Rankings — Core"`), falling back to the qualified `"label — group"`
  form only when the bare value would collide with an existing layer.
  Grouped layers also carry a `groupVar` field naming the grouping column
  (feeds `set_legend_title(True)` derivation engine-side). Grouped `qq`
  sub-layer labels follow the same rule.
- **`regression` composite separates data and model colors**: the scatter
  keeps the first supplied color (or palette hue 1); the fitted line takes
  an explicit second color, or palette hue 5 (hue 6 if the data already
  uses hue 5).
- **Violin median points** now carry `low_y`/`high_y` alongside `y_var`,
  matching the boxplot median contract.
- **`link_charts()` writes `mode: "both"`** (was `"bidirectional"`, a token
  the engine's `linked.js` never bound).
- **`set_margin()` sets `layout.marginSet`**, opting the chart out of the
  engine's left-margin auto-fit.

### Not ported (documented divergence)

- R's `transform_cumulative` total-row NA materialization: the Python
  cumulative transform has no waterfall total-row support to begin with.
- Treemap keyframes stay flat rows — the Python builder ships flat treemap
  data and the engine builds the tree client-side, unlike R's server-side
  `{name, children}` serialization.

## [0.3.0] — 2026-07-17

### Added

- **`lttb` transform for line layers** (parity with
  [myIO#80](https://github.com/mortonanalytics/myIO/pull/80)):
  Largest-Triangle-Three-Buckets downsampling reduces large line series to at
  most `options={"threshold": N}` points (default 2000, minimum 3), always
  keeping the first and last point. Opt-in via
  `add_layer(type="line", transform="lttb")`; requires non-missing numeric
  x/y. Registry is now 20 transforms.

### Changed

- **Engine bump to myIO 1.2.0-dev** (`647062f` → `1dbc008`, 64 upstream
  commits): minified production bundle (#73), single legend surface with
  container-driven adaptive layout (#86), `myIOProxy()` partial-update API for
  Shiny (#82), public `setTransition()` easing/stagger API (#76), export
  double-legend fix (#64), and native base64 Arrow IPC decode (#75). All
  changes are engine-additive; the only schema delta is `lttb` in
  `line.valid_transforms`, matched by the Python transform above.

## [0.2.0] — 2026-05-28

### Changed

- **Engine bump to myIO 1.1.0** (mirrors
  [myIO#53](https://github.com/mortonanalytics/myIO/pull/53)): the vendored d3
  engine is re-pinned to the #53 merge commit, bringing the bundled engine
  current (accessibility work, latest renderers) alongside the validator fix
  below. pymyIO ships the engine and the generated `myio-schema.json`
  byte-exact from this pin.

### Fixed

- **Schema #52 fix** — every single-element list field in `myio-schema.json`
  (`required_mappings`, `numeric_fields`, `valid_transforms`, and
  `function_signatures` values) is now a JSON array instead of a scalar string.
  Previously a single-mapping chart type (e.g. `histogram` → `"value"`) could
  cause a schema-reading validator to iterate the string character-by-character
  and emit one bogus `MISSING_MAPPING` per letter. pymyIO's validators were
  already defended via `_as_list`; the array-normalized schema removes the
  hazard at the source.

### Internal

- New parity tests mirroring upstream: a per-type minimal-spec regression
  (every chart type validates `valid=true` from its schema `required_mappings`),
  an array-normalization lock, and a schema-drift gate asserting the loaded
  schema byte-matches the canonical upstream `inst`/`mcp` contract.
- Added a `tests` GitHub Actions workflow that runs the pytest suite (with the
  myIO engine submodule checked out) on pull requests and `main` — the repo
  previously had no test-running CI.

## [0.1.2] — 2026-05-21

### Added

- **Uncertainty visualizations** (mirrors [myIO#50](https://github.com/mortonanalytics/myIO/pull/50)):
  `quantile_dots` — dotplot of a predictive distribution
  (`transform="quantile_dots"`, `source` one of
  `bootstrap`/`posterior`/`ensemble`/`empirical`) — and `fan`, a composite
  forecast fan of nested prediction-interval bands.
- **LLM tool-calling surface** in `pymyio.tools` (mirrors myIO `R/llm_tools.R`):
  `load_schema`, `list_chart_types`, `get_chart_schema`, `validate_spec`,
  `list_functions`, `get_function_signature`, `validate_call` — plus the
  `myio_*` R-parity aliases and `ERROR_CODES`. Backed by the generated
  `myio-schema.json` (force-included into the wheel at
  `pymyio/myio-schema.json`); the validators are checked against myIO's
  shared cross-language conformance corpus.

### Fixed

- **PYMYIO-C05** — the required-mapping check now runs against the
  transform-injected mapping, so `rangeBar` + `mean_ci` builds without
  pre-aggregation. `area` also accepts an explicit band (`low_y`/`high_y`)
  with no center `y_var`; simple `area` (`x_var`/`y_var`) is unchanged.

### Engine (vendored bundle bump to myIO `d54d6c5` on `main`)

- [myIO#49](https://github.com/mortonanalytics/myIO/pull/49)
  (`[engine-additive]`): distribution charts (boxplot/violin/comparison)
  render categorical group labels via the new `config.axes.xTickLabels`
  map, axis tick formats default to the engine default (empty) instead of
  SI (`"s"`), and comparison significance brackets are no longer dropped.
  `set_axis_format` arguments default to `None` so a label-only call
  preserves previously set formats.
- [myIO#50](https://github.com/mortonanalytics/myIO/pull/50)
  (`[engine-additive]`): uncertainty-visualization renderers
  (`quantile_dots`, `fan`), the LLM tool-calling JSON schema
  (`myio-schema.json`), and an `AreaRenderer` `boundaryStroke` default fix.
  Config `specVersion` is now `2`, matching R `myIO()`.

### CI

- Bumped GitHub Actions off the deprecated Node 20 runtime ahead of the
  2026-06-02 cutover: `checkout@v6`, `setup-python@v6`,
  `upload-artifact@v7`, `download-artifact@v8`, `upload-pages-artifact@v5`,
  `deploy-pages@v5`; dropped the now-redundant `FORCE_JAVASCRIPT_ACTIONS_TO_NODE24`
  stopgap in the Pages workflow.

## [0.1.1] — 2026-05-16

### Added

- `MyIO(title=...)` constructor kwarg and `MyIO.set_title(title)` builder for
  the new in-SVG chart title surface. `set_title(None)` clears. Mirrors R
  `myIO(title=...)` / `setTitle()` from upstream
  [myIO#48](https://github.com/mortonanalytics/myIO/pull/48). Payload writes
  `config.title` (string or `None`).

### Engine (vendored bundle bump to myIO PR #48 tip @ e2fd534)

PR #48 (`[engine-additive]` — additive payload, no breaking changes):

- **Title / axis label / legend rendering.** Titles, `xAxisLabel`,
  `yAxisLabel`, and a compact inline legend now render inside the SVG.
  `set_axis_format(x_label=..., y_label=...)` already passed labels through;
  no Python change required for axis labels.
- **rangeBar errorbar style.** New `options.style = "errorbar"` mode renders
  mean ± CI charts. Layer config:
  `type="rangeBar"`, `options={"style": "errorbar"}`,
  `mapping={"x_var", "low_y", "high_y", "y_var"}`. `y_var` (the mean
  position) is **required** when `style="errorbar"`; omitting it warns to
  the console and skips render. Default style (no `options.style`) keeps
  the existing filled-bar behavior.
- **Horizontal bar charts** render correctly (previously empty + ~186
  console errors).
- **Gauge** charts get traffic-light threshold zones by default.
- **Treemap** labels show full words instead of first-letter abbreviations.
- **Waterfall** draws connector lines between bars.
- **Candlestick / moving-average** x-axis can format as dates via
  `xAxisFormat = "yearMon"` (accepts R-style days-since-1970 or JS
  milliseconds-since-epoch).
- **Multi-series** charts render a compact inline legend in addition to the
  action-sheet legend.

### Fixed

- **flipAxis behavior when `categorical_x=True`.** When a chart had
  `categoricalScale.xAxis = True` AND `flipAxis(True)` with no explicit
  scale hints, the band scale previously stayed on x (the flip was silently
  cancelled). It now correctly moves to y as the flip intends. Users who
  relied on the broken behavior for horizontal categorical charts will see
  their charts render differently. No pymyIO API change.
- `OKABE_ITO_PALETTE[7]` corrected from `#000000` to `#999999` to match R
  upstream and the original Okabe-Ito colorblind-safe palette.
- `to_standalone_html()` inline-asset escape no longer corrupts JS regex
  literals containing `</`. The previous blanket `</` → `<\/` rewrite broke
  patterns like `/</g` (introduced into the engine bundle by PR #48). The
  escape is now narrowed to `</script` and `</style` (the only sequences
  the HTML spec treats as terminators).

### Changed

- `to_standalone_html()` inline-HTML soft-ceiling warning raised from 2 MB
  to 4 MB to absorb the larger engine bundle (now ~2.26 MB) without warning
  on the empty-chart baseline. Oversized-payload warnings still fire as
  intended.

## [0.1.0] — 2026-05-04

First public release. Python bindings for the
[myIO](https://github.com/mortonanalytics/myIO) d3.js chart library, with
feature parity to the R package's 1.2.0 surface.

### Chart types (34)

`line`, `point`, `bar`, `groupedBar`, `area`, `histogram`, `hexbin`,
`heatmap`, `candlestick`, `waterfall`, `sankey`, `donut`, `gauge`, `treemap`,
`boxplot`, `violin`, `ridgeline`, `regression`, `qq`, `comparison`,
`rangeBar`, `bracket`, `text`, `lollipop`, `dumbbell`, `waffle`, `beeswarm`,
`bump`, `radar`, `funnel`, `parallel`, `survfit`, `histogram_fit`,
`calendarHeatmap`.

### Statistical transforms (19)

`identity`, `lm`, `polynomial`, `loess`, `smooth`, `density`, `mean`,
`mean_ci`, `summary`, `quantiles`, `outliers`, `residuals`, `cumulative`,
`ci`, `pairwise_test`, `qq`, `survfit`, `fit_distribution`, `median`.
All scipy-backed where applicable.

### Composite expansions

`boxplot`, `violin`, `ridgeline`, `qq`, `regression`, `comparison`,
`survfit`, `histogram_fit` — composite chart types decompose into primitive
layers the engine renders directly.

### Interactivity

- `set_brush()` — rectangle selection with reactive output
- `set_annotation()` — click-to-label data points with category colors
- `set_slider()` — parameter sliders with debounced re-render
- `link_charts()` / `set_linked_cursor()` — cross-chart brushing and synced
  crosshair without crosstalk
- `drag_points()` — drag-to-edit point coordinates

### Theming and layout

- `set_theme()` with 12 named presets (`midnight`, `ocean`, `forest`,
  `sunset`, `monochrome`, `neon`, `corporate`, `academic`, `nature`,
  `minimal`, `retro`, `warm`) plus light/dark/auto modes
- `set_facet()` — small-multiples faceting with fixed/free scale modes
- `set_layer_opacity()` — per-layer opacity control
- `set_export_options()` — toggle PNG / SVG / PDF / clipboard / CSV export
  buttons
- Sparkline mode via `MyIO(sparkline=True)`

### Hosts

Tier-1 (CI-tested): JupyterLab, VSCode notebooks, Shiny for Python.
Tier-2 (manual smoke): Colab, marimo, Panel, Solara, Quarto, classic
Notebook.
Static HTML export via `pymyio.to_standalone_html()`.

### Engine

Vendored myIO 1.2.0 (`vendor/myIO` git submodule, materialized into the
wheel via hatchling `force-include`). Single canonical source of truth
shared with the R package.

### Known issues

- `mean_ci` transform on `rangeBar` fails the required-mapping check.
  Workaround: pre-aggregate and pass `low_y`/`high_y` directly. Tracked
  as PYMYIO-C05.

[0.1.2]: https://github.com/mortonanalytics/pymyIO/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/mortonanalytics/pymyIO/releases/tag/v0.1.1
[0.1.0]: https://github.com/mortonanalytics/pymyIO/releases/tag/v0.1.0
