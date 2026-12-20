/* il2ks-template: static/il2ks/map.js v3.0 - copy this line along when you override */
/* Maps (doc 18, TD-29): turns every `.map` placeholder into a MapLibre map when it nears the viewport.
 * Plain JS, no build step. MapLibre itself is vendored (static/il2ks/vendor/maplibre/) and loaded once, lazily.
 * Sortie maps: when the overlay has >= 2 events with `s`, setupReplay() runs the replay controls that follow the map (FR-WEB-35).
 * Placeholder data attributes (map.html): data-map-mode (front | sortie | hotspots), data-map-pack (pack URL prefix),
 * data-map-overlay (the page's overlay GeoJSON), data-map-lib-js/-css and data-map-glyphs-regular/-bold (static URLs).
 * Every visible text comes from the placeholder's <template class="map__i18n"> (translated by the server).
 * Colours come from the --map-* / --il2-* CSS variables, resolved through getComputedStyle, and follow the theme. */
(function () {
  "use strict";

  var EMPTY = { type: "FeatureCollection", features: [] };
  var GLYPH_SCHEME = "il2ks-glyphs://";
  var maps = []; // every started map, for the theme switch
  var libPromise = null;

  // ---------------------------------------------------------------- helpers

  function isDark() {
    var explicit = document.documentElement.getAttribute("data-theme");
    if (explicit) { return explicit === "dark"; }
    return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function absUrl(path) { return new URL(path, window.location.href).href; }

  /** "rgb(1, 2, 3)" -> "rgba(1, 2, 3, a)" (MapLibre has no alpha-override shortcut for a plain colour string). */
  function withAlpha(css, a) {
    var n = String(css).match(/[\d.]+/g) || [0, 0, 0];
    return "rgba(" + Math.round(n[0]) + ", " + Math.round(n[1]) + ", " + Math.round(n[2]) + ", " + a + ")";
  }

  function loadLib(el) {
    if (libPromise) { return libPromise; }
    libPromise = new Promise(function (resolve, reject) {
      var css = document.createElement("link");
      css.rel = "stylesheet";
      css.href = el.getAttribute("data-map-lib-css");
      document.head.appendChild(css);
      var js = document.createElement("script");
      js.src = el.getAttribute("data-map-lib-js");
      js.onload = function () { resolve(window.maplibregl); };
      js.onerror = function () { libPromise = null; reject(new Error("maplibre")); };
      document.head.appendChild(js);
    });
    return libPromise;
  }

  function fetchJson(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok) { throw new Error(url + ": " + r.status); }
      return r.json();
    });
  }

  /** Resolves the theme colours: custom properties holding light-dark() are not resolved by getPropertyValue, so each is
   * assigned to `color` of a probe element and read back as a plain rgb() string. */
  function readColors(el) {
    var probe = document.createElement("span");
    probe.style.display = "none";
    el.appendChild(probe);
    var names = {
      sea: "--map-sea", land: "--map-land", coast: "--map-coast", water: "--map-water", urban: "--map-urban",
      industrial: "--map-industrial", road: "--map-road", rail: "--map-rail", paved: "--map-paved", earth: "--map-earth",
      grid: "--map-grid", gridText: "--map-grid-text", place: "--map-place", halo: "--map-halo",
      redfor: "--il2-redfor", blufor: "--il2-blufor", none: "--il2-muted", text: "--il2-text", surface: "--il2-surface",
      amber: "--il2-amber", orange: "--il2-orange", red: "--il2-red", green: "--il2-green", blue: "--il2-blue",
      teal: "--il2-teal", purple: "--il2-purple", grey: "--il2-grey"
    };
    var out = {};
    Object.keys(names).forEach(function (k) {
      probe.style.color = "";
      probe.style.color = "var(" + names[k] + ")";
      out[k] = getComputedStyle(probe).color;
    });
    el.removeChild(probe);
    return out;
  }

  function readI18n(el) {
    var t = el.querySelector("template.map__i18n");
    var out = {};
    if (t) {
      t.content.querySelectorAll("[data-k]").forEach(function (s) { out[s.getAttribute("data-k")] = s.textContent.trim(); });
      t.remove();
    }
    return out;
  }

  // ------------------------------------------------------------------ icons

  /** Marker shapes are drawn on a canvas (shape + colour tell the kinds apart, so colour is never the only cue). */
  var EVENT_ICONS = {
    start: ["circle", "green"], land: ["tridown", "green"], air_kill: ["star", "amber"], ground_kill: ["square", "orange"],
    assist: ["ring", "teal"], hit_given: ["diamond", "blue"], hit_taken: ["diamondhollow", "red"], loss: ["x", "red"],
    bailout: ["triup", "purple"], end: ["squarehollow", "grey"]
  };

  function shapePath(ctx, shape, cx, cy, r) {
    ctx.beginPath();
    if (shape === "circle" || shape === "ring") {
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
    } else if (shape === "square" || shape === "squarehollow") {
      ctx.rect(cx - r * 0.85, cy - r * 0.85, r * 1.7, r * 1.7);
    } else if (shape === "diamond" || shape === "diamondhollow") {
      ctx.moveTo(cx, cy - r * 1.15); ctx.lineTo(cx + r * 1.15, cy); ctx.lineTo(cx, cy + r * 1.15); ctx.lineTo(cx - r * 1.15, cy); ctx.closePath();
    } else if (shape === "triup") {
      ctx.moveTo(cx, cy - r * 1.1); ctx.lineTo(cx + r * 1.05, cy + r * 0.85); ctx.lineTo(cx - r * 1.05, cy + r * 0.85); ctx.closePath();
    } else if (shape === "tridown") {
      ctx.moveTo(cx, cy + r * 1.1); ctx.lineTo(cx + r * 1.05, cy - r * 0.85); ctx.lineTo(cx - r * 1.05, cy - r * 0.85); ctx.closePath();
    } else if (shape === "star") {
      for (var i = 0; i < 10; i++) {
        var a = -Math.PI / 2 + i * Math.PI / 5, rr = i % 2 ? r * 0.5 : r * 1.25;
        ctx[i ? "lineTo" : "moveTo"](cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
      }
      ctx.closePath();
    } else if (shape === "x") {
      var d = r * 0.95;
      ctx.moveTo(cx - d, cy - d); ctx.lineTo(cx + d, cy + d); ctx.moveTo(cx + d, cy - d); ctx.lineTo(cx - d, cy + d);
    }
  }

  /** A `px` x `px` (device pixels) canvas with the shape in `color`, outlined in `halo` so it reads on any background. */
  function drawIcon(shape, color, halo, px) {
    var cv = document.createElement("canvas");
    cv.width = cv.height = px;
    var ctx = cv.getContext("2d");
    var c = px / 2, r = px * 0.3;
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    var hollow = shape === "ring" || shape === "x" || shape === "diamondhollow" || shape === "squarehollow";
    var lw = px * 0.13;
    shapePath(ctx, shape, c, c, r);
    ctx.strokeStyle = halo; ctx.lineWidth = hollow ? lw * 2.6 : lw * 2; ctx.stroke();
    if (hollow) {
      ctx.strokeStyle = color; ctx.lineWidth = lw * 1.3; ctx.stroke();
    } else {
      ctx.fillStyle = color; ctx.fill();
    }
    return cv;
  }

  function squareIcon(color, halo, px) {
    var cv = document.createElement("canvas");
    cv.width = cv.height = px;
    var ctx = cv.getContext("2d");
    var m = px * 0.14;
    ctx.fillStyle = halo; ctx.fillRect(m, m, px - 2 * m, px - 2 * m);
    var b = px * 0.14;
    ctx.fillStyle = color; ctx.fillRect(m + b, m + b, px - 2 * (m + b), px - 2 * (m + b));
    return cv;
  }

  function arrowIcon(color, halo, px) { // a chevron pointing along +x: MapLibre turns it to the line's direction
    var cv = document.createElement("canvas");
    cv.width = cv.height = px;
    var ctx = cv.getContext("2d");
    var c = px / 2, h = px * 0.24;
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(c - h * 0.7, c - h); ctx.lineTo(c + h * 0.7, c); ctx.lineTo(c - h * 0.7, c + h);
    ctx.strokeStyle = halo; ctx.lineWidth = px * 0.26; ctx.stroke();
    ctx.strokeStyle = color; ctx.lineWidth = px * 0.12; ctx.stroke();
    return cv;
  }

  /** The replay's plane: a top view with the nose up (rotation 0 = north), in the side's colour with a halo. */
  function planeIcon(color, halo, px) {
    var cv = document.createElement("canvas");
    cv.width = cv.height = px;
    var ctx = cv.getContext("2d");
    var c = px / 2, r = px * 0.42;
    var half = [[0, -1], [0.13, -0.6], [0.13, -0.22], [0.95, 0.22], [0.95, 0.4], [0.13, 0.18], [0.11, 0.6], [0.42, 0.84], [0.42, 0.98], [0, 0.86]];
    var pts = half.concat(half.slice(1, -1).reverse().map(function (p) { return [-p[0], p[1]]; }));
    ctx.beginPath();
    pts.forEach(function (p, i) { ctx[i ? "lineTo" : "moveTo"](c + p[0] * r, c + p[1] * r); });
    ctx.closePath();
    ctx.lineJoin = "round";
    ctx.strokeStyle = halo; ctx.lineWidth = px * 0.14; ctx.stroke();
    ctx.fillStyle = color; ctx.fill();
    return cv;
  }

  function imageData(cv) { return cv.getContext("2d").getImageData(0, 0, cv.width, cv.height); }

  // ------------------------------------------------------------------ style

  // Zoom at which each (possibly large) vector file is fetched; below it the source stays empty.
  var LOAD_AT = {
    coastline: 0, rivers_lite: 0, city_labels: 0, grid_major: 0, urban: 6, roads: 6, railroads: 6, grid_labels: 7,
    airfield_labels: 7, airfield_areas: 7, rivers: 9, airfield_surfaces: 9, grid_minor: 9, grid_minor_labels: 10
  };
  var WATER_TIER_MINZOOM = [0, 6, 7, 8, 9];
  var FONT = ["Open Sans Regular"], FONT_BOLD = ["Open Sans Bold"];

  function z(pairs) { // interpolate on zoom: [z0, v0, z1, v1, ...]
    var e = ["interpolate", ["linear"], ["zoom"]];
    return e.concat(pairs);
  }

  /** Every layer: {id, type, source, ..., paint: function (colors, dark) -> paint object}. Theme changes re-run `paint`. */
  function baseLayers(manifest, sources) {
    var layers = [];
    var has = function (key) { return !!sources["v_" + key]; };
    var add = function (l) { layers.push(l); };

    add({ id: "bg", type: "background", paint: function (c) { return { "background-color": c.sea }; } });
    if (has("coastline")) {
      add({ id: "land", type: "fill", source: "v_coastline", paint: function (c) { return { "fill-color": c.land }; } });
      add({ id: "coast", type: "line", source: "v_coastline", layout: { "line-join": "round" },
        paint: function (c) { return { "line-color": c.coast, "line-width": z([5, 0.8, 11, 1.6]) }; } });
    }
    if (sources.r_hillshade) {
      add({ id: "hillshade", type: "raster", source: "r_hillshade",
        paint: function (c, dark) { return { "raster-opacity": dark ? 0.5 : 0.6, "raster-brightness-max": dark ? 0.45 : 1, "raster-fade-duration": 0 }; } });
    }
    if (sources.r_forest) {
      add({ id: "forest", type: "raster", source: "r_forest",
        paint: function (c, dark) { return { "raster-opacity": dark ? 0.35 : 0.5, "raster-brightness-max": dark ? 0.5 : 1, "raster-fade-duration": 0 }; } });
    }
    // Water: the lite file below zoom 10, the full one from 10 (it loads from zoom 9, hidden until 10); tier 1 always,
    // finer tiers fade in with zoom.
    [["rivers_lite", 0, 10], ["rivers", 10, 24]].forEach(function (f) {
      var key = f[0], source = "v_" + key;
      if (!has(key)) { return; }
      for (var t = 1; t <= 5; t++) {
        add({ id: "water-" + key + "-" + t, type: "fill", source: source, minzoom: Math.max(f[1], WATER_TIER_MINZOOM[t - 1]), maxzoom: f[2],
          filter: ["all", ["==", ["get", "kind"], "poly"], ["==", ["to-number", ["get", "tier"]], t]],
          paint: function (c) { return { "fill-color": c.water }; } });
      }
      add({ id: "stream-" + key, type: "line", source: source, minzoom: Math.max(f[1], 9), maxzoom: f[2], filter: ["==", ["get", "kind"], "line"],
        layout: { "line-cap": "round" }, paint: function (c) { return { "line-color": c.water, "line-width": z([9, 0.6, 13, 1.8]) }; } });
    });
    if (has("urban")) {
      add({ id: "urban", type: "fill", source: "v_urban", minzoom: 7,
        paint: function (c) {
          return { "fill-color": ["match", ["get", "landuse"], "industrial", c.industrial, c.urban], "fill-opacity": z([7, 0.55, 11, 0.95]) };
        } });
    }
    if (has("roads")) {
      add({ id: "roads", type: "line", source: "v_roads", minzoom: 7, layout: { "line-cap": "round", "line-join": "round" },
        paint: function (c) { return { "line-color": c.road, "line-width": z([7, 0.6, 12, 2.2]) }; } });
    }
    if (has("railroads")) {
      add({ id: "rails", type: "line", source: "v_railroads", minzoom: 7,
        paint: function (c) { return { "line-color": c.rail, "line-width": z([7, 0.7, 12, 1.8]), "line-dasharray": [3, 2] }; } });
    }
    if (has("airfield_areas")) {
      add({ id: "af-areas", type: "line", source: "v_airfield_areas", minzoom: 8, layout: { "line-join": "round" },
        paint: function (c) { return { "line-color": c.coast, "line-width": 1, "line-dasharray": [2, 2], "line-opacity": 0.8 }; } });
    }
    if (has("airfield_surfaces")) {
      add({ id: "af-surfaces", type: "fill", source: "v_airfield_surfaces", minzoom: 10,
        paint: function (c) {
          return { "fill-color": ["match", ["get", "kind"], "paved", c.paved, c.earth], "fill-opacity": ["match", ["get", "kind"], "other", 0.55, 0.95] };
        } });
    }
    if (has("grid_minor")) {
      add({ id: "grid-minor", type: "line", source: "v_grid_minor", minzoom: 10,
        paint: function (c) { return { "line-color": c.grid, "line-width": 0.6, "line-opacity": 0.3 }; } });
    }
    if (has("grid_major")) {
      add({ id: "grid-major", type: "line", source: "v_grid_major",
        paint: function (c) { return { "line-color": c.grid, "line-width": z([5, 0.5, 10, 1]), "line-opacity": z([5, 0.12, 8, 0.45]) }; } });
    }
    if (has("grid_labels")) {
      add({ id: "grid-labels", type: "symbol", source: "v_grid_labels", minzoom: 8.5,
        layout: { "text-field": ["get", "label"], "text-font": FONT, "text-size": z([8.5, 11, 12, 22]), "text-allow-overlap": false },
        paint: function (c) { return { "text-color": c.gridText, "text-opacity": 0.6 }; } });
    }
    if (has("grid_minor_labels")) {
      add({ id: "grid-minor-labels", type: "symbol", source: "v_grid_minor_labels", minzoom: 11,
        layout: { "text-field": ["get", "label"], "text-font": FONT, "text-size": 10 },
        paint: function (c) { return { "text-color": c.gridText, "text-opacity": 0.55 }; } });
    }
    if (has("city_labels")) {
      [["Medium", 5, 14, true], ["Small", 7, 12, true], ["Town", 9, 11, false]].forEach(function (cat) {
        add({ id: "places-" + cat[0].toLowerCase(), type: "symbol", source: "v_city_labels", minzoom: cat[1],
          filter: ["==", ["get", "category"], cat[0]],
          layout: { "text-field": ["get", "name"], "text-font": cat[3] ? FONT_BOLD : FONT, "text-size": cat[2], "text-max-width": 8 },
          paint: function (c) { return { "text-color": c.place, "text-halo-color": c.halo, "text-halo-width": 1.6 }; } });
      });
    }
    if (has("airfield_labels")) {
      add({ id: "af-labels", type: "symbol", source: "v_airfield_labels", minzoom: 8,
        layout: { "text-field": ["get", "name"], "text-font": FONT, "text-size": z([8, 10, 12, 12]), "text-offset": [0, 1.1], "text-anchor": "top", "text-max-width": 9 },
        paint: function (c) { return { "text-color": c.place, "text-halo-color": c.halo, "text-halo-width": 1.5 }; } });
    }
    return layers;
  }

  function overlayLayers(mode) {
    var layers = [];
    var sideColor = function (c, fallback) { return ["match", ["get", "side"], "redfor", c.redfor, "blufor", c.blufor, fallback || c.none]; };
    var front = mode === "front";
    layers.push({ id: "ov-area-fill", type: "fill", source: "overlay", filter: ["==", ["get", "layer"], "area"],
      paint: function (c) { return { "fill-color": sideColor(c), "fill-opacity": front ? 0.2 : 0.1 }; } });
    layers.push({ id: "ov-area-line", type: "line", source: "overlay", filter: ["==", ["get", "layer"], "area"], layout: { "line-join": "round" },
      paint: function (c) { return { "line-color": sideColor(c), "line-width": front ? 2 : 1.2, "line-opacity": front ? 0.85 : 0.5 }; } });
    if (mode === "sortie") {
      layers.push({ id: "ov-track-halo", type: "line", source: "overlay", filter: ["==", ["get", "layer"], "track"],
        layout: { "line-join": "round", "line-cap": "round" },
        paint: function (c) { return { "line-color": c.halo, "line-width": 5, "line-opacity": 0.7 }; } });
      layers.push({ id: "ov-track", type: "line", source: "overlay", filter: ["==", ["get", "layer"], "track"],
        layout: { "line-join": "round", "line-cap": "butt" },
        paint: function (c) { return { "line-color": sideColor(c), "line-width": 2.5, "line-dasharray": [2, 1.6] }; } });
      // Which way the sortie went: chevrons along the line, pointing from one event to the next.
      layers.push({ id: "ov-track-arrows", type: "symbol", source: "overlay", filter: ["==", ["get", "layer"], "track"],
        layout: {
          "symbol-placement": "line", "symbol-spacing": 90,
          "icon-image": ["match", ["get", "side"], "redfor", "arrow-redfor", "blufor", "arrow-blufor", "arrow-none"],
          "icon-rotation-alignment": "map", "icon-keep-upright": false,
          "icon-allow-overlap": true, "icon-ignore-placement": true
        },
        paint: {} });
    }
    if (mode === "hotspots") {
      layers.push({ id: "ov-heat", type: "heatmap", source: "overlay", maxzoom: 10.6, filter: ["==", ["get", "layer"], "kill"],
        paint: function (c) {
          return {
            "heatmap-weight": 1,
            "heatmap-intensity": z([5, 0.7, 9, 1.4, 11, 2]),
            "heatmap-radius": z([5, 9, 8, 18, 10, 30]),
            "heatmap-opacity": z([9, 0.9, 10.6, 0]),
            "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
              0, withAlpha(c.amber, 0), 0.15, withAlpha(c.amber, 0.45), 0.45, withAlpha(c.orange, 0.8), 0.75, withAlpha(c.red, 0.9), 1, withAlpha(c.red, 1)]
          };
        } });
      layers.push({ id: "ov-kill-dots", type: "circle", source: "overlay", minzoom: 9.5, filter: ["==", ["get", "layer"], "kill"],
        paint: function (c) {
          return {
            "circle-radius": z([9, 3.5, 13, 8]),
            "circle-color": ["match", ["get", "kind"], "air", c.purple, c.orange],
            "circle-opacity": z([9.5, 0, 10.6, 0.95]),
            "circle-stroke-color": sideColor(c, c.halo), "circle-stroke-width": 1.5, "circle-stroke-opacity": z([9.5, 0, 10.6, 1])
          };
        } });
    }
    layers.push({ id: "ov-airfields", type: "symbol", source: "overlay", filter: ["==", ["get", "layer"], "airfield"],
      layout: { "icon-image": ["match", ["get", "side"], "redfor", "af-redfor", "blufor", "af-blufor", "af-none"],
        "icon-size": z([5, 0.9, 10, 1.3]), "icon-allow-overlap": true },
      paint: {} });
    if (mode === "sortie") {
      var groups = Object.keys(EVENT_ICONS);
      layers.push({ id: "ov-events", type: "symbol", source: "overlay", filter: ["==", ["get", "layer"], "event"],
        layout: {
          "icon-image": ["match", ["get", "group"], groups, ["concat", "ev-", ["get", "group"]], "ev-assist"],
          "icon-allow-overlap": true,
          "symbol-sort-key": ["match", ["get", "group"], "loss", 9, "end", 8, "bailout", 7, "air_kill", 6, "ground_kill", 6, "start", 5, "land", 5, 1],
          "text-field": ["coalesce", ["get", "t"], ""], "text-font": FONT, "text-size": 11, "text-offset": [0, 1.2], "text-anchor": "top", "text-optional": true
        },
        paint: function (c) { return { "text-color": c.text, "text-halo-color": c.halo, "text-halo-width": 1.6 }; } });
    }
    return layers;
  }

  function paintOf(def, c, dark) { return typeof def.paint === "function" ? def.paint(c, dark) : (def.paint || {}); }

  function toSpec(def, c, dark) {
    var spec = {};
    Object.keys(def).forEach(function (k) { if (k !== "paint") { spec[k] = def[k]; } });
    spec.paint = paintOf(def, c, dark);
    return spec;
  }

  // -------------------------------------------------------------- the map

  function legendControl(i18n, mode, colorsRef) {
    var swatches = []; // [{canvas, shape, key}] redrawn on a theme change
    var el = document.createElement("details");
    el.className = "maplibregl-ctrl map-legend";
    if (window.matchMedia && !window.matchMedia("(max-width: 640px)").matches) { el.open = true; }
    var sum = document.createElement("summary");
    sum.textContent = i18n.legend || "";
    el.appendChild(sum);
    var ul = document.createElement("ul");
    var item = function (swatch, text) {
      var li = document.createElement("li");
      li.appendChild(swatch);
      var s = document.createElement("span");
      s.textContent = text;
      li.appendChild(s);
      ul.appendChild(li);
    };
    var box = function (cls) { var s = document.createElement("span"); s.className = "map-legend__swatch " + cls; return s; };
    var icon = function (shape, key) {
      var cv = document.createElement("canvas");
      cv.width = cv.height = 28;
      cv.className = "map-legend__swatch";
      swatches.push({ canvas: cv, shape: shape, key: key });
      return cv;
    };
    var square = function (key) {
      var cv = document.createElement("canvas");
      cv.width = cv.height = 28;
      cv.className = "map-legend__swatch";
      swatches.push({ canvas: cv, shape: "af", key: key });
      return cv;
    };
    var any = function (key) { return i18n[key] !== undefined; };
    if (any("redfor")) { item(box("map-legend__swatch--area map-legend__swatch--redfor"), i18n.redfor); }
    if (any("blufor")) { item(box("map-legend__swatch--area map-legend__swatch--blufor"), i18n.blufor); }
    if (any("airfield")) { item(square("none"), i18n.airfield); }
    if (mode === "sortie") {
      Object.keys(EVENT_ICONS).forEach(function (g) { if (any(g)) { item(icon(EVENT_ICONS[g][0], EVENT_ICONS[g][1]), i18n[g]); } });
    } else if (mode === "hotspots") {
      if (any("heat")) { item(box("map-legend__swatch--heat"), i18n.heat); }
      if (any("dot_air")) { item(icon("circle", "purple"), i18n.dot_air); }
      if (any("dot_ground")) { item(icon("circle", "orange"), i18n.dot_ground); }
    }
    if (ul.children.length > 8) { ul.className = "map-legend__list--wide"; }
    el.appendChild(ul);
    var note = i18n.track && mode === "sortie" ? i18n.track : (mode === "hotspots" ? i18n.zoom_hint : "");
    if (note) {
      var p = document.createElement("p");
      p.textContent = note;
      el.appendChild(p);
    }
    var control = {
      onAdd: function () { control.redraw(colorsRef()); return el; },
      onRemove: function () { el.remove(); },
      redraw: function (c) {
        swatches.forEach(function (s) {
          var ctx = s.canvas.getContext("2d");
          ctx.clearRect(0, 0, 28, 28);
          ctx.drawImage(s.shape === "af" ? squareIcon(c[s.key], c.halo, 28) : drawIcon(s.shape, c[s.key], c.halo, 28), 0, 0);
        });
      }
    };
    return control;
  }

  function popupFor(maplibregl, map, feature) {
    var p = feature.properties || {};
    if (!p.title) { return; }
    var box = document.createElement("div");
    box.className = "map-popup";
    var strong = document.createElement("strong");
    strong.textContent = p.title;
    box.appendChild(strong);
    if (p.t) {
      var t = document.createElement("span");
      t.className = "map-popup__time";
      t.textContent = p.t;
      box.appendChild(t);
    }
    new maplibregl.Popup({ maxWidth: "260px", offset: 10 }).setLngLat(feature.geometry.coordinates).setDOMContent(box).addTo(map);
  }

  function start(el) {
    var i18n = readI18n(el);
    var mode = el.getAttribute("data-map-mode") || "front";
    var pack = el.getAttribute("data-map-pack") || "";
    if (pack.slice(-1) !== "/") { pack += "/"; }
    var status = document.createElement("p");
    status.className = "map__status";
    status.setAttribute("role", "status");
    status.textContent = i18n.loading || "";
    el.appendChild(status);
    el.setAttribute("aria-busy", "true");
    var fail = function (err) {
      if (window.console) { console.error("il2ks map:", err); }
      status.textContent = i18n.error || "";
      status.hidden = false;
      el.removeAttribute("aria-busy");
    };
    var overlayUrl = el.getAttribute("data-map-overlay");
    var wanted = [
      loadLib(el),
      fetchJson(pack + "manifest.json"),
      overlayUrl ? fetchJson(overlayUrl).catch(function () { return EMPTY; }) : Promise.resolve(EMPTY)
    ];
    Promise.all(wanted).then(function (r) { build(el, r[0], r[1], r[2], { i18n: i18n, mode: mode, pack: pack, status: status }); }).catch(fail);
  }

  function build(el, maplibregl, manifest, overlay, o) {
    var i18n = o.i18n, mode = o.mode, pack = o.pack;
    var colors = readColors(el);
    var dark = isDark();

    // sources: every vector file the manifest names (large ones empty until their zoom), both raster tile sets
    var sources = {}, lazy = [];
    var vectors = manifest.vectors || {};
    Object.keys(LOAD_AT).forEach(function (key) {
      if (!vectors[key]) { return; }
      var url = absUrl(pack + vectors[key]);
      if (LOAD_AT[key] === 0) { sources["v_" + key] = { type: "geojson", data: url }; }
      else { sources["v_" + key] = { type: "geojson", data: EMPTY }; lazy.push({ id: "v_" + key, url: url, at: LOAD_AT[key], done: false }); }
    });
    var rasters = manifest.rasters || {};
    Object.keys(rasters).forEach(function (key) {
      var r = rasters[key];
      if (key !== "hillshade" && key !== "forest") { return; }
      sources["r_" + key] = { type: "raster", tiles: [absUrl(pack) + r.tiles] /* not new URL(): it would escape the {z}/{x}/{y} braces */, tileSize: r.tile_size || 512,
        minzoom: r.minzoom, maxzoom: r.maxzoom, bounds: manifest.bounds };
    });
    var defs = baseLayers(manifest, sources);
    var themed = defs.slice();

    var b = manifest.bounds || [123.9, 36.8, 129.3, 40.9];
    var margin = 1;
    var fit = overlay && overlay.il2ks && overlay.il2ks.fit;
    var box = fit && fit.length === 4 ? fit : b;
    var maxZoomFit = fit ? 12 : 9;

    var style = {
      version: 8, sources: sources, glyphs: GLYPH_SCHEME + "{fontstack}/{range}.pbf",
      layers: defs.map(function (d) { return toSpec(d, colors, dark); })
    };

    var gesture = {
      "CooperativeGesturesHandler.WindowsHelpText": i18n.gesture_desktop,
      "CooperativeGesturesHandler.MacHelpText": i18n.gesture_mac,
      "CooperativeGesturesHandler.MobileHelpText": i18n.gesture_mobile,
      "NavigationControl.ZoomIn": i18n.zoom_in,
      "NavigationControl.ZoomOut": i18n.zoom_out
    };
    Object.keys(gesture).forEach(function (k) { if (!gesture[k]) { delete gesture[k]; } });

    var map = new maplibregl.Map({
      container: el,
      style: style,
      bounds: [[box[0], box[1]], [box[2], box[3]]],
      fitBoundsOptions: { padding: 24, maxZoom: maxZoomFit },
      maxBounds: [[b[0] - margin, b[1] - margin], [b[2] + margin, b[3] + margin]],
      minZoom: 5, maxZoom: 13,
      dragRotate: false, pitchWithRotate: false, touchPitch: false,
      cooperativeGestures: true, locale: gesture,
      attributionControl: false,
      transformRequest: function (url, type) {
        if (type === "Glyphs" && url.indexOf(GLYPH_SCHEME) === 0) {
          // The glyph files are two concrete static files (production names carry a content hash, which a
          // {fontstack}/{range} template cannot express); every range maps to the 0-255 file (all names are ASCII).
          var stack = decodeURIComponent(url.slice(GLYPH_SCHEME.length).split("/")[0]);
          return { url: absUrl(el.getAttribute(/Bold/.test(stack) ? "data-map-glyphs-bold" : "data-map-glyphs-regular")) };
        }
        return undefined;
      }
    });
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false, visualizePitch: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric", maxWidth: 110 }), "bottom-left");
    map.addControl(new maplibregl.AttributionControl({ compact: false, customAttribution: escapeHtml(i18n.credit || "") }), "bottom-right");

    var replayEl = mode === "sortie" && el.nextElementSibling && el.nextElementSibling.classList.contains("map-replay") ? el.nextElementSibling : null;
    var state = { map: map, el: el, colors: colors, dark: dark, themed: themed, images: [], replayEl: replayEl };
    var legend = legendControl(i18n, mode, function () { return state.colors; });
    map.addControl(legend, "top-left");
    state.legend = legend;
    maps.push(state);

    function loadLazy() {
      var zoom = map.getZoom();
      lazy.forEach(function (l) {
        if (!l.done && zoom >= l.at) {
          l.done = true;
          var src = map.getSource(l.id);
          if (src) { src.setData(l.url); }
        }
      });
    }

    function registerImages() {
      var c = state.colors;
      var put = function (id, cv) {
        var data = imageData(cv);
        if (map.hasImage(id)) { map.updateImage(id, data); } else { map.addImage(id, data, { pixelRatio: 2 }); }
      };
      ["redfor", "blufor", "none"].forEach(function (s) {
        put("af-" + s, squareIcon(c[s], c.halo, 24));
        put("arrow-" + s, arrowIcon(c[s], c.halo, 40));
        put("plane-" + s, planeIcon(c[s], c.halo, 56));
      });
      Object.keys(EVENT_ICONS).forEach(function (g) { put("ev-" + g, drawIcon(EVENT_ICONS[g][0], c[EVENT_ICONS[g][1]], c.halo, 28)); });
    }
    state.registerImages = registerImages;

    map.on("styleimagemissing", function () { /* an unknown event group falls back through the icon-image expression */ });
    map.on("error", function (e) { if (window.console) { console.warn("il2ks map:", e && e.error ? e.error.message : e); } });

    map.on("load", function () {
      registerImages();
      map.addSource("overlay", { type: "geojson", data: overlay && overlay.type ? overlay : EMPTY });
      overlayLayers(mode).forEach(function (d) {
        themed.push(d);
        map.addLayer(toSpec(d, state.colors, state.dark));
      });
      var clickable = ["ov-events", "ov-kill-dots", "ov-airfields"].filter(function (id) { return !!map.getLayer(id); });
      clickable.forEach(function (id) {
        map.on("click", id, function (e) { if (e.features && e.features.length) { popupFor(maplibregl, map, e.features[0]); } });
        map.on("mouseenter", id, function () { map.getCanvas().style.cursor = "pointer"; });
        map.on("mouseleave", id, function () { map.getCanvas().style.cursor = ""; });
      });
      if (replayEl) { state.stopReplay = setupReplay(map, replayEl, overlay); }
      loadLazy();
      o.status.hidden = true;
      el.removeAttribute("aria-busy");
      var note = overlay && overlay.il2ks && overlay.il2ks.note;
      if (note) {
        var p = document.createElement("p");
        p.className = "map__note";
        p.textContent = note;
        (replayEl || el).insertAdjacentElement("afterend", p);
        state.note = p;
      }
      el.setAttribute("data-map-ready", "true");
    });
    map.on("zoom", loadLazy);
    map.on("moveend", loadLazy);
  }

  // ----------------------------------------------------------------- replay (FR-WEB-35)

  var SPEED_KEY = "il2ks.replay.speed", SPEED_DEFAULT = 100, SPEED_MIN = 1, SPEED_MAX = 2000;
  var SPEED_PRESETS = [30, 100, 500];

  function readSpeed() {
    try {
      var v = Math.round(Number(window.localStorage.getItem(SPEED_KEY)));
      if (v >= SPEED_MIN && v <= SPEED_MAX) { return v; }
    } catch (e) { /* storage blocked: the default */ }
    return SPEED_DEFAULT;
  }

  function saveSpeed(v) {
    try { window.localStorage.setItem(SPEED_KEY, String(v)); } catch (e) { /* not remembered */ }
  }

  function clock(sec) {
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), r = sec % 60;
    var two = function (n) { return (n < 10 ? "0" : "") + n; };
    return h ? h + ":" + two(m) + ":" + two(r) : m + ":" + two(r);
  }

  /** The plane flies a straight line (in lon/lat) from each logged event to the next: positions exist only at key events.
   * Returns a function that stops the animation (for a map that left the page). Hidden controls stay hidden below 2 events. */
  function setupReplay(map, root, overlay) {
    var evs = [];
    ((overlay && overlay.features) || []).forEach(function (f, i) {
      var p = f.properties || {};
      if (p.layer === "event" && typeof p.s === "number" && f.geometry && f.geometry.type === "Point") {
        evs.push({ s: p.s, i: i, lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1], t: p.t || clock(p.s), title: p.title || "", side: p.side || "none" });
      }
    });
    evs.sort(function (a, b) { return a.s - b.s || a.i - b.i; });
    if (evs.length < 2) { return function () {}; }
    var total = evs[evs.length - 1].s;
    var side = evs[0].side;
    var q = function (cls) { return root.querySelector(cls); };
    var playBtn = q(".map-replay__play"), slider = q(".map-replay__slider"), clockEl = q(".map-replay__clock");
    var caption = q(".map-replay__caption"), custom = q(".map-replay__custom");
    var presets = Array.prototype.slice.call(root.querySelectorAll(".map-replay__preset"));
    var playLabel = playBtn.getAttribute("data-play"), pauseLabel = playBtn.getAttribute("data-pause");

    map.addSource("replay-plane", { type: "geojson", data: EMPTY });
    map.addLayer({ id: "ov-plane", type: "symbol", source: "replay-plane", layout: {
      "icon-image": ["concat", "plane-", ["get", "side"]], "icon-rotate": ["get", "bearing"], "icon-rotation-alignment": "map",
      "icon-pitch-alignment": "map", "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-size": 0.9 } });

    var t = 0, playing = false, last = 0, raf = 0, bearing = 0, speed = readSpeed(), shown = -1, stopped = false;
    slider.min = "0"; slider.max = String(total); slider.step = "1"; slider.value = "0";

    function bearingOf(a, b) { // degrees clockwise from north; lon is shortened by the latitude so it matches the screen
      var dx = (b.lon - a.lon) * Math.cos(((a.lat + b.lat) / 2) * Math.PI / 180), dy = b.lat - a.lat;
      return dx === 0 && dy === 0 ? null : Math.atan2(dx, dy) * 180 / Math.PI;
    }

    function render() {
      var k = 0;
      while (k + 1 < evs.length && evs[k + 1].s <= t) { k++; } // the last event passed
      var a = evs[k], lon = a.lon, lat = a.lat;
      if (k + 1 < evs.length) {
        var b = evs[k + 1], f = (t - a.s) / (b.s - a.s); // b.s > t >= a.s: never zero
        lon = a.lon + (b.lon - a.lon) * f; lat = a.lat + (b.lat - a.lat) * f;
        var br = bearingOf(a, b);
        if (br !== null) { bearing = br; }
      }
      var src = map.getSource("replay-plane");
      if (src) {
        src.setData({ type: "FeatureCollection", features: [{ type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] },
          properties: { side: side, bearing: bearing } }] });
      }
      var text = clock(t);
      clockEl.textContent = text;
      slider.value = String(Math.floor(t));
      slider.setAttribute("aria-valuetext", text);
      if (k !== shown) { shown = k; caption.textContent = a.t + " \u00b7 " + a.title; }
      root.setAttribute("data-replay-t", String(Math.floor(t)));
      root.setAttribute("data-replay-lon", lon.toFixed(6));
      root.setAttribute("data-replay-lat", lat.toFixed(6));
      root.setAttribute("data-replay-bearing", String(Math.round(bearing)));
    }

    function setPlaying(on) {
      playing = on;
      playBtn.textContent = on ? pauseLabel : playLabel;
      playBtn.setAttribute("aria-pressed", on ? "true" : "false");
      root.setAttribute("data-replay-playing", on ? "true" : "false");
      if (on) { last = performance.now(); raf = requestAnimationFrame(frame); } else { cancelAnimationFrame(raf); }
    }

    function frame(now) {
      if (stopped || !root.isConnected) { return; }
      t = Math.min(total, t + (now - last) / 1000 * speed);
      last = now;
      render();
      if (t >= total) { setPlaying(false); } else { raf = requestAnimationFrame(frame); }
    }

    function showSpeed() {
      presets.forEach(function (b) { b.setAttribute("aria-pressed", Number(b.getAttribute("data-speed")) === speed ? "true" : "false"); });
      if (SPEED_PRESETS.indexOf(speed) >= 0) { custom.value = ""; } else { custom.value = String(speed); }
    }

    function setSpeed(v) { speed = v; saveSpeed(v); showSpeed(); }

    playBtn.addEventListener("click", function () {
      if (playing) { setPlaying(false); return; }
      if (t >= total) { t = 0; render(); } // at the end: again from the beginning
      setPlaying(true);
    });
    slider.addEventListener("input", function () { t = Math.min(total, Number(slider.value) || 0); last = performance.now(); render(); });
    presets.forEach(function (b) { b.addEventListener("click", function () { setSpeed(Number(b.getAttribute("data-speed"))); }); });
    custom.addEventListener("input", function () {
      var v = Math.round(Number(custom.value));
      if (custom.value !== "" && v >= SPEED_MIN && v <= SPEED_MAX) {
        speed = v; saveSpeed(v);
        presets.forEach(function (b) { b.setAttribute("aria-pressed", Number(b.getAttribute("data-speed")) === v ? "true" : "false"); });
      }
    });
    custom.addEventListener("change", function () { // leaving the field: clamp what was typed
      var v = Math.round(Number(custom.value));
      setSpeed(custom.value === "" || isNaN(v) ? speed : Math.min(SPEED_MAX, Math.max(SPEED_MIN, v)));
    });

    showSpeed();
    setPlaying(false);
    render();
    root.hidden = false;
    return function () { stopped = true; cancelAnimationFrame(raf); };
  }

  /** A placeholder replaced by htmx (the hot spots range picker swaps a new one in) leaves a map behind: remove it, so the
   * WebGL context is released (browsers allow only a handful), together with the note it put under the map. */
  function pruneMaps() {
    maps = maps.filter(function (s) {
      if (s.el.isConnected) { return true; }
      if (s.stopReplay) { s.stopReplay(); }
      s.map.remove();
      if (s.note) { s.note.remove(); }
      if (s.replayEl) { s.replayEl.remove(); }
      return false;
    });
  }

  function applyTheme() {
    maps.forEach(function (s) {
      s.colors = readColors(s.el);
      s.dark = isDark();
      s.themed.forEach(function (d) {
        if (typeof d.paint !== "function" || !s.map.getLayer(d.id)) { return; }
        var paint = d.paint(s.colors, s.dark);
        Object.keys(paint).forEach(function (k) { s.map.setPaintProperty(d.id, k, paint[k]); });
      });
      if (s.map.isStyleLoaded() || s.map.getLayer("bg")) { s.registerImages(); }
      s.legend.redraw(s.colors);
    });
  }

  // ------------------------------------------------------------------ boot

  function watchTheme() {
    if (watchTheme.done) { return; }
    watchTheme.done = true;
    new MutationObserver(applyTheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    if (window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) { mq.addEventListener("change", applyTheme); }
    }
  }

  function scan(root) {
    pruneMaps();
    var found = (root || document).querySelectorAll(".map[data-map-pack]:not([data-map-started])");
    if (!found.length) { return; }
    watchTheme();
    var io = "IntersectionObserver" in window ? new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (en.isIntersecting) { io.unobserve(en.target); start(en.target); }
      });
    }, { rootMargin: "200px" }) : null;
    found.forEach(function (el) {
      el.setAttribute("data-map-started", "true");
      if (io) { io.observe(el); } else { start(el); }
    });
  }

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", function () { scan(); }); } else { scan(); }
  document.addEventListener("htmx:load", function (e) { scan(e.target instanceof Element ? e.target : document); });
})();
