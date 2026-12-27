# Camera map tiles: required Siraj service

**العربية:** [توثيق بلاطات الخريطة باللغة العربية](ar/map-tile-cache.md)

Camera Archive Management 3.0 delegates geography and raster tiles to **Siraj Research `v2.14.0` or newer**. Camera checks Camera read permission and XYZ/layer validity, then calls Siraj. It never defines providers, directly fetches tiles, reads the former `private/cam_tiles` folder, or owns a tile cache.

## Siraj owns policy and storage

- **Geo Settings** in Siraj controls enabled layers, the default layer, provider fetching, keys and caching. Camera's historical tile settings are read-only and no longer control fetching.
- Siraj returns its enabled catalog in default-first order and always offers `local`, a map drawn from boundaries held on the Bench. It needs no provider; *Blank grid* remains available as a browser-only fallback in the Camera map.
- Siraj serves installed map packs, shared cached tiles, then an allowed provider. When a full tile is unavailable it can return an enlarged tile or draw a local boundary map; an unavailable overlay can return a transparent tile. It owns provider connectivity and retry/backoff policy.
- Siraj supplies attribution (including a map pack's attribution when present). Camera never guesses or replaces it. Provider URLs and keys are not exposed by the Camera API.
- The shared Siraj cache is `sites/<site>/private/siraj_tile_cache`. It is not in `bench backup --with-files`; back it up separately only if preserving cached provider tiles matters. Siraj's map packs are managed separately by Siraj.

## Camera facade

| Endpoint | Behavior |
|---|---|
| `camera_archive_management.api.tiles.config` | Returns Siraj's enabled layers, default layer, attribution and zoom limits, plus `local`. Optional `layer` requests that layer's provider state without changing the default. Camera read required. |
| `camera_archive_management.api.tiles.tile` | Accepts `layer`, `variant=base\|overlay`, `z`, `x`, `y`. Coordinates are integers, `0 <= z <= 22`, `0 <= x,y < 2^z`. Siraj controls native zoom and the image response. Camera read required. |
| `camera_archive_management.api.tiles.provider` | Returns Siraj's per-layer `state` (`ready`, `disabled`, `paused`, `trying`) and, when relevant, `text`/`retry_in`. Camera read required. |
| `camera_archive_management.api.tiles.companion_status` | Server-only diagnostics: installation, version, contract and settings state plus layer names; never exposes provider secrets. |

The browser calls only the Bench. The Camera map retries Siraj substitutes only when Siraj's provider state permits recovery; it does not fetch an outside address or retry indefinitely while disabled. The `local` layer is never polled as a provider. Camera preserves Siraj's HTTP status and headers and sets `Cache-Control: private, max-age=3600`.

## Site verification

From the Bench root:

```bash
bench --site <site> execute camera_archive_management.api.tiles.companion_status
```

Expect `installed`, `importable`, `version_ok`, `contract_ok` and `settings_ok` to be true; `minimum_version` is `2.14.0` and `layers` includes `local`.

From a logged-in Desk browser:

```js
fetch('/api/method/camera_archive_management.api.tiles.config')
  .then(async response => console.log(response.status, await response.json()));
fetch('/api/method/camera_archive_management.api.tiles.tile?layer=local&variant=base&z=9&x=305&y=208')
  .then(response => console.log(response.status, response.headers.get('content-type')));
```

A locally drawn substitute from Siraj has width `510`; enlarged tiles are `508`; a transparent overlay is `1`. Those widths are not failures and are not mistaken for normal provider tiles. Review provider terms and attribution in Siraj before enabling fetching. Browser disconnection from Bench is not covered by the server cache; Camera does not install a service worker for raster tiles.
