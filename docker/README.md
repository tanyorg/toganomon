# toganomon with docker: details

Start, configuration and updating are in the [README](../README.md#quick-start-docker).
This page has what you need less often.

| file | what |
|---|---|
| `compose.yaml` | the three services; the project name is fixed to `toganomon` |
| `.env.example` | copy to `.env` (not committed) |
| `Dockerfile`, `entrypoint.sh` | the worker: writes a minimal configuration from `TOGANOMON_ICAO` unless `/etc/toganomon.toml` is mounted, then runs `toganomon.py` every minute, `fetch_wx.py` for the METAR and TAF, and `make_routes.py` once a day |
| `nginx.conf` | one origin for the console (`../console`), the go-around view parts (`../web`), the worker's output and ultrafeeder's tar1090 |

`TOGANOMON_COVERAGE=1` in `.env` turns on TRACK 3D COVERAGE in the
written configuration, and `TAR1090_CONFIGJS_APPEND` adds its layers to
tar1090 (see [Turning on COVERAGE](../docs/INSTALL.md#turning-on-coverage)).
`TOGANOMON_CATCH_IGNORE=JL,OC,JC` in `.env` writes `[catch] ignore` (the
callsign beginnings usual at your airport that CATCH leaves out; see
[`[catch]`](../docs/INSTALL.md#catch-defaults)), and
`TOGANOMON_CATCH_CHIME=MIL,HELI` the reasons a newly caught aircraft
chimes for (default MIL).
`TOGANOMON_ROUTES=0` turns off the flight routes: otherwise the worker
keeps a sparse clone of Virtual Radar Server's standing data (CC0, about
35 MB) in the state volume, pulls it at start and once a day, and writes
the console's routes to `routes/` in the output volume (a few seconds,
about 100 MB of memory).
The worker takes `FETCH_WX=0` to skip NOAA (then there is no wind and no
QNH correction of the gate altitudes) and `AIRCRAFT_DB` for another
tar1090-db directory.

## Starting with an existing history

To fill the go-around list from another toganomon installation, copy its
history (`[paths] history`, a JSON list) into the volume. The `go_arounds`
list of a published `go-arounds.json` works too, put back in time order
(the history is oldest first, the published list newest first) and with
the tracks of older go-arounds put back from the `go-arounds-tracks-*.json`
files next to it (run in that directory):

```sh
python3 -c 'import glob,json; t={}; [t.update(json.load(open(f))["tracks"]) for f in glob.glob("go-arounds-tracks-*.json")]; g=json.load(open("go-arounds.json"))["go_arounds"]; [x.update(track=t.get(x["id"], x["track"])) or x.pop("track_file", None) for x in g]; json.dump(sorted(g, key=lambda x: x["t"]), open("history.json","w"))'
docker compose cp history.json toganomon:/var/lib/toganomon/go_arounds.json
docker compose exec -u root toganomon chown toganomon:toganomon /var/lib/toganomon/go_arounds.json
```

The entries appear at the next run (within a minute).

## MLAT results

ultrafeeder here only reads your receiver's Beast, so aircraft that send
Mode S but no ADS-B position are not on the map. If you have MLAT results
as Beast (e.g. the mlathub of another ultrafeeder that runs mlat-clients,
port 31005 when published), add them as a second input with a
`compose.override.yaml` next to `compose.yaml` (docker compose reads it by
itself; keep it out of git):

```yaml
services:
  ultrafeeder:
    environment:
      ULTRAFEEDER_CONFIG: adsb,${BEAST_HOST},${BEAST_PORT:-30005},beast_in;adsb,192.0.2.10,31005,beast_in
```

then `docker compose up -d ultrafeeder`. readsb marks those aircraft
`mlat`; toganomon lists their arrivals and departures as MLAT (MOVEMENTS,
MLAT ONLY in LAST 24H) but never counts them or makes a go-around from
them (`[candidates] mlat`, see [INSTALL](../docs/INSTALL.md)). Do not feed
MLAT results back to an aggregator: this stack sends nothing out.

MLAT results are the MLAT network's, given to you as a feeder for your own,
non-commercial use; the networks' terms do not allow passing them on.
toganomon keeps them on your screen: COVERAGE and the files Track 3D's
SAVE writes use ADS-B positions only.

## Data

| volume | holds |
|---|---|
| `toganomon-state` | state, the go-around history (keep it), movements and event logs, METAR/TAF archive (`wx/`) |
| `toganomon-web` | what the console reads: `summary.json`, `go-arounds.json`, `metar.txt`, `taf.txt` |
| `globe-history` | ultrafeeder's state, heatmap, tar1090-db and the day traces (`TRACE_HISTORY_DAYS` days) |
| `readsb-run` | readsb's live JSON and traces (tmpfs, lost on restart) |

Remove everything, history included: `docker compose down -v`.
