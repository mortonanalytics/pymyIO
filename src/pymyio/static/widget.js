// pymyIO anywidget entry point.
// Loads the vendored d3 bundle + myIOapi engine via <script> tags, then
// re-renders whenever the `config` traitlet changes.

function injectScript(url, role) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-pymyio="${url}"]`);
    if (existing) {
      if (existing.dataset.loaded === "true") { resolve(); return; }
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () => reject(new Error(`Failed to load ${url}`)));
      return;
    }
    const tag = document.createElement("script");
    tag.src = url;
    tag.async = false;
    tag.dataset.pymyio = url;
    tag.dataset.pymyioRole = role;
    tag.addEventListener("load", () => { tag.dataset.loaded = "true"; resolve(); });
    tag.addEventListener("error", () => reject(new Error(`Failed to load ${url}`)));
    document.head.appendChild(tag);
  });
}

// The engine files, in load order, relative to pymyio/static/.
const ENGINE_FILES = ["lib/d3.min.js", "lib/d3-hexbin.js", "lib/d3-sankey.min.js", "myIOapi.js"];

// anywidget hosts (JupyterLab, Notebook, VS Code, Colab, Shiny) import this
// module from a blob: URL, which has no directory to find the engine in. Then
// the kernel sends the engine over the widget's comm, once per page.
function moduleBaseUrl() {
  try {
    const here = import.meta.url;
    if (here && !/^(blob|data):/.test(here)) return new URL(".", here).href;
  } catch (_) { /* no usable module URL */ }
  return null;
}

function kernelEngineUrls(model) {
  return new Promise((resolve, reject) => {
    const onMessage = (msg, buffers) => {
      if (!msg || msg.type !== "pymyio:engine") return;
      model.off("msg:custom", onMessage);
      if (!Array.isArray(msg.files) || !buffers || buffers.length !== msg.files.length) {
        reject(new Error("pymyio: the kernel sent an incomplete engine."));
        return;
      }
      const urls = {};
      msg.files.forEach((file, i) => {
        urls[file] = URL.createObjectURL(new Blob([buffers[i]], { type: "text/javascript" }));
      });
      resolve(urls);
    };
    model.on("msg:custom", onMessage);
    model.send({ type: "pymyio:engine" });
  });
}

async function loadEngine(baseUrl, model) {
  if (typeof window.myIOchart === "function") {
    window.__pymyioEngineVersion ||= "unknown";
    return;
  }
  // Shared on window: each widget may evaluate its own copy of this module.
  window.__pymyioEnginePromise ||= (async () => {
    const url = baseUrl
      ? Object.fromEntries(ENGINE_FILES.map((file) => [file, baseUrl + file]))
      : await kernelEngineUrls(model);
    await injectScript(url["lib/d3.min.js"], "d3-core");
    await injectScript(url["lib/d3-hexbin.js"], "d3-hexbin");
    await injectScript(url["lib/d3-sankey.min.js"], "d3-sankey");
    await injectScript(url["myIOapi.js"], "engine");
    window.__pymyioEngineVersion = (window.myIOchart?.version) || "unknown";
  })();
  try {
    await window.__pymyioEnginePromise;
  } catch (err) {
    window.__pymyioEnginePromise = null;
    throw err;
  }
}

function applySize(el, width, height) {
  el.style.width = typeof width === "number" ? `${width}px` : String(width);
  el.style.height = typeof height === "number" ? `${height}px` : String(height);
}

function render({ model, el }) {
  const container = document.createElement("div");
  container.className = "pymyio-chart";
  applySize(container, model.get("width"), model.get("height"));
  el.appendChild(container);

  // Where the engine files come from: the _base_url traitlet when a host sets
  // it, else the directory of this module, else the kernel (see loadEngine).
  const override = model.get("_base_url");
  const baseUrl = (typeof override === "string" && override.length > 0)
    ? (override.endsWith("/") ? override : override + "/")
    : moduleBaseUrl();

  let chart = null;

  async function draw() {
    try {
      await loadEngine(baseUrl, model);
    } catch (err) {
      model.set("last_error", { message: String(err), at: new Date().toISOString() });
      model.save_changes();
      return;
    }
    if (typeof window.myIOchart !== "function") {
      model.set("last_error", {
        message: "myIOchart constructor not found on window — engine bundle did not initialize.",
        at: new Date().toISOString(),
      });
      model.save_changes();
      return;
    }
    if (chart) {
      try { chart.destroy(); } catch (_) { /* noop */ }
      while (container.firstChild) container.removeChild(container.firstChild);
      chart = null;
    }
    const config = model.get("config") || {};
    const rect = container.getBoundingClientRect();
    chart = new window.myIOchart({
      element: container,
      config,
      width: rect.width || 600,
      height: rect.height || 400,
    });
    chart.on?.("error", (e) => {
      model.set("last_error", {
        message: e.message,
        layer: e.layer ? e.layer.label : null,
        at: new Date().toISOString(),
      });
      model.save_changes();
    });
    chart.on?.("brushed", (e) => { model.set("brushed", e); model.save_changes(); });
    chart.on?.("annotated", (e) => { model.set("annotated", e); model.save_changes(); });
    chart.on?.("rollover", (e) => { model.set("rollover", e); model.save_changes(); });
  }

  // update_options(): merge new options into layers by label. The drawn chart
  // updates in place (chart.updateOptions), and the merged options are written
  // back to `config` without a redraw, so a later redraw (resize) keeps them.
  let syncingOptions = false;
  function applyOptions(updates) {
    if (!Array.isArray(updates) || updates.length === 0) return;
    // Set the model before the chart: the engine may hold the same config
    // object and merge into it, and Backbone would then see no change to sync.
    const config = model.get("config") || {};
    if (Array.isArray(config.layers)) syncConfig(config, updates);
    if (chart && typeof chart.updateOptions === "function") chart.updateOptions(updates);
  }

  function syncConfig(config, updates) {
    const byLabel = new Map(updates
      .filter((u) => u && u.options && typeof u.options === "object" && !Array.isArray(u.options))
      .map((u) => [u.label, u.options]));
    const layers = config.layers.map((layer) => byLabel.has(layer.label)
      ? { ...layer, options: { ...(layer.options || {}), ...byLabel.get(layer.label) } }
      : layer);
    syncingOptions = true;
    try {
      model.set("config", { ...config, layers });
      model.save_changes();
    } finally {
      syncingOptions = false;
    }
  }

  model.on("msg:custom", (msg) => {
    if (msg && msg.type === "myio:proxy-options") applyOptions(msg.layers);
  });
  model.on("change:config", () => { if (!syncingOptions) draw(); });
  model.on("change:width change:height", () => {
    applySize(container, model.get("width"), model.get("height"));
    draw();
  });

  draw();

  return () => {
    if (chart) { try { chart.destroy(); } catch (_) {} }
  };
}

export default { render };
