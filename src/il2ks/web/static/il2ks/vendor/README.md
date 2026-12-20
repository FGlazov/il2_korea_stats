# Vendored front-end files (NFR-OFF-1: nothing is loaded from a CDN at runtime)

| File | Project | Version | License |
|---|---|---|---|
| `pico.min.css` | Pico CSS (the default build, class-based, not the classless or conditional ones) | 2.1.1 | MIT, `LICENSE-pico.md` |
| `htmx.min.js` | htmx | 2.0.11 | 0BSD, `LICENSE-htmx.txt` |
| `BarlowCondensed-600.woff2`, `BarlowCondensed-700.woff2` | Barlow Condensed, latin subset, via `@fontsource/barlow-condensed` | 5.3.0 | SIL OFL 1.1, `LICENSE-barlow-condensed-OFL.txt` |
| `maplibre/maplibre-gl.js`, `maplibre/maplibre-gl.css` | MapLibre GL JS (the map, doc 18; the trailing `sourceMappingURL` comment is removed: the hashed static storage would look for the `.map` file) | 5.24.2 | 3-Clause BSD, `maplibre/LICENSE-maplibre.txt` |
| `fonts/open-sans/OpenSans-Regular-0-255.pbf`, `OpenSans-Bold-0-255.pbf` | Open Sans map label glyphs (SDF, range 0-255 only: every label in the map pack is ASCII), packaged by the openmaptiles fonts project | gh-pages build of 2026-12-20 | Apache 2.0, `LICENSE-open-sans-Apache-2.0.txt` |

Fetched once, at development time, from the npm CDN:

```
https://cdn.jsdelivr.net/npm/@picocss/pico@2.1.1/css/pico.min.css
https://cdn.jsdelivr.net/npm/htmx.org@2.0.11/dist/htmx.min.js
https://cdn.jsdelivr.net/npm/@fontsource/barlow-condensed@5/files/barlow-condensed-latin-{600,700}-normal.woff2
https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl.js
https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl.css
https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/LICENSE.txt
https://cdn.jsdelivr.net/gh/openmaptiles/fonts@gh-pages/Open%20Sans%20{Regular,Bold}/0-255.pbf
https://raw.githubusercontent.com/openmaptiles/fonts/master/open-sans/Apache%20License.txt
```

To upgrade, replace the file, update the version here, and look at `/_styleguide/` in both themes.
The font is used for headings, the brand and big numbers only; table text uses the system font stack.

MapLibre's glyph requests: map.js sets the style's `glyphs` to a private `il2ks-glyphs://{fontstack}/{range}.pbf` and rewrites every
request (`transformRequest`) to the concrete file URL that `components/map.html` passes in `data-map-glyphs-regular` / `-bold`
(`{% static %}`, so production's hashed names work, which a `{fontstack}/{range}.pbf` template could not).
