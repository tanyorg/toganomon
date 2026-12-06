# Airport data

An airport in [`airports.json`](../airports.json) needs only its ICAO code
(`TOGANOMON_ICAO`): the reference point, the elevation and the runway gates
come from there. It holds Fukuoka (RJFF), checked with a receiver there, and
Kansai (RJBB), Haneda (RJTT), Los Angeles (KLAX) and New York JFK (KJFK),
tuned on four days of adsb.lol traces each (not run live yet). More
airports are welcome as pull requests:

1. Draft the entry from [OurAirports](https://ourairports.com/data/)
   (public domain) with `tools/make_airports.py airports.csv runways.csv
   <ICAO>`. It takes the true track from the threshold positions and puts
   parallel runways less than 1 km apart into one gate.
2. Check it against real traffic: run `toganomon.py --check-runways` on a
   receiver that sees the airport's approaches (in Docker:
   `docker compose exec toganomon python3 /app/toganomon.py -c /var/lib/toganomon/toganomon.toml --check-runways`).
   It measures the passes through each gate (low, straight, along the
   runway) and prints the measured true track and centreline offset with
   OK or CHECK.
3. Put the result of the check in the entry's `checked`.

With recorded traces (a day of readsb's traces or globe history),
[`tools/tune/tune_airport.py`](../tools/tune/README.md) replays them with
toganomon's detection and recommends the entry: track, centre and gate
width, with the arrivals, departures and go-arounds it then finds.
**It is experimental** (tried on RJFF, RJBB, RJTT, KLAX and KJFK only; it may change at any time):
check what it recommends by hand.

For an airport not in the file, write a configuration with its reference
point, elevation and runways as in [`examples/rjff.toml`](../examples/rjff.toml)
and mount it at `/etc/toganomon.toml` (the commented line in
`docker/compose.yaml`).

To check a change to the detection against known go-arounds (and false
ones) on recorded days, see `regress.py` in
[tools/tune/README.md](../tools/tune/README.md#checking-the-detection-against-known-cases).
