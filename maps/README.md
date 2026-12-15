# Bundled TRACK 3D ground maps

The land/sea maps TRACK 3D draws under the tracks, for the airports in
`airports.json`: `track3d-map-<ICAO>.json` and its two images (600 km and
100 km square around the aerodrome reference point).

- Docker: the container puts the airport's map into its output volume at
  start, unless one is there already (a map you made yourself wins). One
  there that is an earlier bundled map is replaced: `bundled-maps.sha256`
  lists every bundled map `.json` there has been. After changing a map
  here, run `tools/bundled_map_hashes.py` and commit that file too.
- Without Docker: copy them next to `summary.json`
  (`cp -n maps/track3d-map-RJFF* <output directory>/`), or see
  [docs/RASPBERRY-PI.md](../docs/RASPBERRY-PI.md).

Made with `tools/make_track3d_map.py --icao <ICAO> --arp <lat> <lon> --fetch`
(the `arp` of `airports.json`) on 2026-12-07.

Maps for 121 airports in Japan (every one with an ICAO code and a runway
in OurAirports) are in a release, not here, to keep the repository small:
`toganomon-maps-jp-20261215.zip` (about 17 MB, OSM data of 2026-12-06) on
the [releases page](https://github.com/tanyorg/toganomon/releases); its
README lists them and says where to copy one. For another airport, make
one ([docs/INSTALL.md](../docs/INSTALL.md#ground-map-for-track-3d-optional)).

Map data © OpenStreetMap contributors, available under the Open Database
License (ODbL): <https://www.openstreetmap.org/copyright>. TRACK 3D shows
the attribution with the map.
