"""Installs (or removes) the tiny synthetic map pack on the e2e site (child process, like `tweaks.py`).

`python -m tests.e2e.mappack_setup install` builds the pack of `tests.mappack_fixture` (made-up data, never a real map;
no raster tiles, so the browser asks for nothing the pack lacks) and installs it into `IL2KS_DATA_DIR`; `remove` takes
it
out again. The running server notices through the mtime of `active.json` (no restart)."""

import sys
import tempfile
from pathlib import Path


def main() -> None:
    import django

    django.setup()
    from django.conf import settings

    from il2ks.db.site import bump_data_version
    from il2ks.ops import mappack
    from tests.mappack_fixture import build_pack_zip, make_manifest

    data_dir = Path(settings.DATA_DIR)
    if sys.argv[1] == "install":
        manifest = make_manifest()
        manifest["rasters"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            mappack.install(build_pack_zip(Path(tmp) / "pack.zip", manifest=manifest), data_dir)
    else:
        mappack.remove(data_dir)
    bump_data_version()  # cached pages learn that the sortie page now has (or no longer has) a map


if __name__ == "__main__":
    main()
