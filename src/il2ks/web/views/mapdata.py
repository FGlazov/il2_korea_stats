"""Serves the installed map pack's files at `/map-data/<slug>/<path>` (FR-OPS-8, TD-29, NFR-SEC-7).

Narrow on purpose, like `web.media`: only regular files inside the active pack's folder, only the pack's content types,
everything else a bare 404 (no template, so no database query: this view never touches the database). The slug holds
the pack version, so files are cached for a year. A `.geojson` goes out as its pre-made `.gz` copy when the browser
accepts gzip; `Content-Encoding` is then already set, so Caddy's `encode` leaves it alone.
"""

import re
from pathlib import Path

from django.http import FileResponse, HttpRequest, HttpResponse
from django.http.response import HttpResponseBase
from django.views.decorators.http import require_safe

from il2ks.web.mappack import active_pack

CONTENT_TYPES = {
    ".geojson": "application/geo+json",
    ".json": "application/json",
    ".webp": "image/webp",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
}
_GZIP_TOKEN = re.compile(r"(?:^|,)\s*(?:x-)?gzip\s*(?:;\s*q=([0-9.]+))?\s*(?=,|$)", re.IGNORECASE)


def _accepts_gzip(header: str) -> bool:
    match = _GZIP_TOKEN.search(header)
    if match is None:
        return False
    try:
        return match.group(1) is None or float(match.group(1)) > 0
    except ValueError:
        return False


def _not_found() -> HttpResponse:
    response = HttpResponse("Not found", status=404, content_type="text/plain; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_safe
def serve_map_data(request: HttpRequest, slug: str, path: str) -> HttpResponseBase:
    pack = active_pack()
    if pack is None or slug != pack.slug or not path or "\\" in path or "\x00" in path:
        return _not_found()
    suffix = Path(path).suffix.lower()
    if suffix not in CONTENT_TYPES:
        return _not_found()
    root = pack.root.resolve()
    try:
        target = (root / path).resolve()  # follows symlinks: a link pointing out of the pack is refused below
        target.relative_to(root)
    except (ValueError, OSError):
        return _not_found()
    if not target.is_file():
        return _not_found()

    served = target
    encoding = ""
    if suffix == ".geojson" and _accepts_gzip(request.headers.get("Accept-Encoding", "")):
        gz = target.with_name(target.name + ".gz")
        if gz.is_file():
            served, encoding = gz, "gzip"
    size = served.stat().st_size
    response: HttpResponseBase
    if request.method == "HEAD":
        response = HttpResponse(b"", content_type=CONTENT_TYPES[suffix])
    else:
        response = FileResponse(served.open("rb"), content_type=CONTENT_TYPES[suffix])
    response["Content-Length"] = str(size)
    if encoding:
        response["Content-Encoding"] = encoding
    if suffix == ".geojson":
        response["Vary"] = "Accept-Encoding"
    response["Cache-Control"] = "public, max-age=31536000, immutable"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Disposition"] = "inline"
    return response
