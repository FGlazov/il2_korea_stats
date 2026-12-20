# Installing the map pack

il2ks can draw maps (the front page, sorties, kill hot spots). The map data is **not part of il2ks**: it is based on work
by the Combat Box team, used with their permission, and the il2ks maintainer hands it out as a **map pack**, one zip file
(`il2ks-map-korea-<date>.zip`, about 90 MB). Ask the maintainer for it. Without a pack installed, the pages simply show no
map and everything else works as before. Please do not pass the zip on.

Installing works while the site is running, and there is nothing to configure.

## Install

Copy the zip anywhere on the machine, then run the command **where you run `il2ks backup`**:

- **pip / uv install** (Windows or Linux): in a terminal, in the folder with your `il2ks.toml`:

  ```bash
  il2ks map install il2ks-map-korea-2026.12.20.zip
  ```

- **Windows installer**: open **il2ks command prompt** from the Start menu (it runs as administrator) and give the full path
  of the zip:

  ```bat
  il2ks map install C:\Users\you\Downloads\il2ks-map-korea-2026.12.20.zip
  ```

- **Docker**: copy the zip into the container, then install it from there:

  ```bash
  docker compose -f docker/compose.yaml cp il2ks-map-korea-2026.12.20.zip il2ks:/data/
  docker compose -f docker/compose.yaml exec il2ks il2ks map install /data/il2ks-map-korea-2026.12.20.zip
  ```

  (The zip in `/data` can be deleted afterwards.)

The command checks the zip first and refuses anything that is not a valid pack (it names the problem and changes nothing).
The next page request already shows the map; no restart is needed. A new pack **replaces** the old one, the old files are
deleted, and installing the same version again is fine.

## What it changes

- Creates `map/` in the **data folder**: the unpacked pack in `map/<name>-<version>/` and `map/active.json`, which says
  which pack is in use. A bit more than the zip itself (the vector files are stored twice, plain and gzipped).
- Nothing else: no database change, no configuration change, nothing outside the data folder. The map files are served by
  il2ks itself under `/map-data/...`, so no web server or proxy setting is needed.
- `il2ks backup` does **not** include the pack (it is large and you can always install the zip again): keep the zip.

## Check and remove

```bash
il2ks map status     # name, version, folder, size and how many files; or "No map pack installed"
il2ks map remove     # deletes the pack; the pages show no map again
```

If a file of an old pack is still in use (Windows can hold files open for a moment), the command says which folder it could
not delete: delete that folder by hand later, il2ks does not use it.
