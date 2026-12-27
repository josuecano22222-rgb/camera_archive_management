# Built-in data packs

**العربية:** [توثيق حزم البيانات باللغة العربية](README.ar.md)

## Core application references

- `core_reference_data.json` seeds additive Camera Type and Vehicle Type classifications. Existing records are not modified.
- `natural_earth_admin0_countries.geojson` is a 177-country Natural Earth 1:110m Admin 0 geometry test fixture, retained to validate label-point and point-in-polygon behavior. It is not a runtime data source or migration seed. It comes from [nvkelso/natural-earth-vector](https://github.com/nvkelso/natural-earth-vector) revision `ca96624a56bd078437bca8184e78163e5039ad19`; Natural Earth describes the data as public domain in its [project README](https://github.com/nvkelso/natural-earth-vector/blob/ca96624a56bd078437bca8184e78163e5039ad19/README.md).

## Natural Earth vector geography

Siraj Research owns the runtime catalog, geometry, integrity checks and geographic data. Camera's **Geography layers** panel calls the required Siraj integration through its Camera-authorized facade; Camera does not bundle or refresh a duplicate vector pack. Provision and update data in Siraj. The polygons are generalized for global/continental/national context, not cadastral, municipal, operational, legal, or authoritative sovereignty boundaries. See [the Natural Earth integration guide](../../docs/natural-earth-vector.md).

## Synthetic demo scenario

Demo records are not included in either core data file. They are generated separately by the guarded helper documented in the project README, carry a `CAM-MAP-V1-DEMO` scenario tag, and are excluded from map results unless a user explicitly enables the synthetic-data toggle. The 12 small PNGs in `demo_camera_images/` are original, programmatically drawn illustrations; the generator attaches two distinct views to each synthetic camera. Four tiny PNGs in `demo_vehicle_images/` are original vehicle illustrations used for both per-vehicle images and demo vehicle-type fallback images. None are photographs, camera captures, real vehicle imagery, or operational seed data. Trial records include seven-decimal camera coordinates, four tagged areas, eight vehicles, and 72 Entry/Exit event snapshots with track and nearby-camera context. The generator only runs after explicit site opt-in and operator invocation; its cleanup removes the tagged trial records and their owned attachments.
