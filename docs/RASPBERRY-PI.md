# Running toganomon on a Raspberry Pi

A step-by-step install on Raspberry Pi OS Lite, without Docker: readsb,
toganomon and the console, laid out so that what changes every minute
stays in RAM and the SD card only gets the records.

<!-- DRAFT: sections marked TODO are not yet checked on the Pi. -->

> [!WARNING]
> **Do not expose the Pi to the internet.** The console has no login, and
> tar1090 gives away roughly where your receiver is. Keep it on your LAN,
> or reach it over a VPN.

Checked on:

| | |
|---|---|
| Hardware | Raspberry Pi 3 Model B (1 GB), 16 GB SD card |
| OS | Raspberry Pi OS Lite (64-bit), Debian 13 trixie |
| ADS-B | net-only: Beast from another receiver on the LAN |
| Versions | readsb 3.16.22, tar1090 3.14.1827, lighttpd 1.4.79 |

A newer Pi will do at least as well; a Pi with an SDR attached is covered
in short, not checked here (see [With an SDR on the Pi](#with-an-sdr-on-the-pi)).

How it runs on a Pi 3B (measured): a normal run every minute takes 0.5–2 s
and the worker peaks at about 110 MB; rebuilding the last 24 hours from
traces (the first run with 24 hours of traces) took 46 s.

## Before you start

You need:

- Raspberry Pi OS Lite (64-bit), up to date
  (`sudo apt-get update && sudo apt-get full-upgrade`), booted and on the
  network with internet access (wired or Wi-Fi, as you like).
- SSH login from another computer as a user that can `sudo`. Key
  authentication is recommended.
- The clock set (Raspberry Pi OS keeps it with NTP): toganomon compares
  times in the traces.
- ADS-B data: another receiver's Beast output (TCP 30005) on your LAN, or
  an SDR on the Pi.

Check:

```sh
uname -m                                   # aarch64
grep PRETTY /etc/os-release                # Debian GNU/Linux 13 (trixie)
timedatectl | grep synchronized            # System clock synchronized: yes
```

The examples use the airport RJFF and a receiver at `192.0.2.10`: use your
own.

## 1. readsb and tar1090

wiedehopf's install script builds readsb and installs tar1090 (the map)
and lighttpd (the web server). On a Pi 3B it took under 5 minutes.

```sh
wget -O /tmp/readsb-install.sh https://github.com/wiedehopf/adsb-scripts/raw/master/readsb-install.sh
less /tmp/readsb-install.sh                # read it first
sudo bash /tmp/readsb-install.sh
```

Without an SDR the script ends with `ERROR: readsb service didn't start.`
and `FATAL: rtlsdr: no supported devices found.` in the log. That is
expected: the next step fixes it.

### Reading another receiver (net-only)

Edit `/etc/default/readsb` (`sudo vi /etc/default/readsb`). Put `#` before
the four option lines the script wrote, so they stay for reference, and add:

```sh
RECEIVER_OPTIONS="--device-type none --net-connector=192.0.2.10,30005,beast_in"
DECODER_OPTIONS="--max-range 450 --write-json-every 1"
NET_OPTIONS="--net --net-ri-port 0 --net-ro-port 30002 --net-sbs-port 30003 --net-bi-port 30004,30104 --net-bo-port 30005"
JSON_OPTIONS="--json-location-accuracy 2 --range-outline-hours 24 --write-json-globe-index"
```

`--write-json-globe-index` is the one toganomon needs: it makes readsb
write the per-aircraft traces. Net-only needs no receiver position.

```sh
sudo systemctl restart readsb
```

### With an SDR on the Pi

Not checked here. The install script sets readsb up for an RTL-SDR as it
is; see [readsb](https://github.com/wiedehopf/readsb) for the position and
the gain. For toganomon add only `--write-json-globe-index` to
`JSON_OPTIONS` in `/etc/default/readsb`, then
`sudo systemctl restart readsb`.

### Check

```sh
systemctl is-active readsb                       # active
sudo journalctl -u readsb -n 5 --no-pager        # net-only: "Connection established: 192.0.2.10 port 30005"
ls -l /run/readsb/aircraft.json                  # rewritten every second
ls /run/readsb/traces | head -3                  # 00 01 02
```

After 5 minutes `find /run/readsb/traces -name 'trace_full_*' | wc -l` is
more than 0, and `http://<pi>/tar1090/` shows the aircraft.

## 2. toganomon

```sh
sudo git clone https://github.com/tanyorg/toganomon.git /usr/local/src/toganomon
cd /usr/local/src/toganomon
sudo install -m 0755 toganomon.py fetch_wx.py /usr/local/bin/
sudo install -D -m 0644 airports.json /usr/local/share/toganomon/airports.json

sudo useradd --system --no-create-home --shell /usr/sbin/nologin toganomon
sudo install -d -o toganomon -g toganomon -m 0755 /var/lib/toganomon
```

What is rewritten every minute goes to `/run/toganomon`, in RAM; `/run`
is emptied at every boot, so systemd makes the directory again:

```sh
printf '%s\n' 'd /run/toganomon 0755 toganomon toganomon -' 'd /var/log/toganomon 0755 toganomon toganomon -' \
  | sudo tee /etc/tmpfiles.d/toganomon.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/toganomon.conf
```

The configuration (the airport must be in
[`airports.json`](../airports.json); for another, see
[AIRPORTS.md](AIRPORTS.md)):

```sh
sudo tee /etc/toganomon.toml > /dev/null <<'EOF'
[airport]
icao = "RJFF"

[paths]
aircraft = "/run/readsb/aircraft.json"
traces = "/run/readsb/traces"
state = "/run/toganomon/state.json"
summary = "/run/toganomon/summary.json"
go_arounds = "/run/toganomon/go-arounds.json"
movements = "/run/toganomon/movements.json"
metar = "/run/toganomon/metar.txt"
history = "/var/lib/toganomon/go_arounds.json"
log = "/var/lib/toganomon/events.log"
movements_log = "/var/lib/toganomon/movements.log"
tracks = "/var/lib/toganomon/tracks"
aircraft_db = "/usr/local/share/tar1090/git-db/db"
EOF
```

The first run by hand, with the weather (from NOAA):

```sh
sudo -u toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx RJFF metar /run/toganomon/metar.txt
sudo -u toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx RJFF taf /run/toganomon/taf.txt
sudo -u toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml
python3 -m json.tool /run/toganomon/summary.json
```

Then every minute, the METAR every 10 and the TAF every 30 minutes:

```sh
sudo tee /etc/cron.d/toganomon > /dev/null <<'EOF'
* * * * * toganomon /usr/local/bin/toganomon.py -c /etc/toganomon.toml >> /var/log/toganomon/toganomon.log 2>&1
*/10 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx RJFF metar /run/toganomon/metar.txt >> /var/log/toganomon/wx.log 2>&1
*/30 * * * * toganomon /usr/local/bin/fetch_wx.py --archive /var/lib/toganomon/wx RJFF taf /run/toganomon/taf.txt >> /var/log/toganomon/wx.log 2>&1
EOF
```

### Check

```sh
ls -l --time-style=+%T /run/toganomon/summary.json   # the time moves on every minute
cat /var/log/toganomon/toganomon.log                 # empty: errors only
```

Saved tracks (`/var/lib/toganomon/tracks/`) appear a few minutes after the
first arrival or departure, once readsb's `trace_full` covers it.

## 3. The console

lighttpd, installed with tar1090, serves the console straight from the
clone and the output directories, at the same URLs as the Docker setup:

```sh
sudo tee /etc/lighttpd/conf-available/89-toganomon.conf > /dev/null <<'EOF'
# toganomon console: the same URLs as docker/nginx.conf
server.document-root := "/usr/local/src/toganomon/console"

alias.url += (
  "/toganomon/tracks/" => "/var/lib/toganomon/tracks/",
  "/toganomon/" => "/run/toganomon/",
  "/web/" => "/usr/local/src/toganomon/web/"
)

$HTTP["url"] =~ "^/(index\.html)?$" {
  setenv.add-response-header += ( "Cache-Control" => "no-cache" )
}
$HTTP["url"] =~ "^/toganomon/" {
  setenv.add-response-header += ( "Cache-Control" => "no-store" )
}
EOF
sudo lighty-enable-mod toganomon
sudo lighttpd -tt -f /etc/lighttpd/lighttpd.conf && sudo systemctl restart lighttpd
```

tar1090 stays at `/tar1090/`. To undo:
`sudo lighty-disable-mod toganomon && sudo systemctl restart lighttpd`.

### Check

```sh
curl -sI http://localhost/ | head -1                              # 200 OK
curl -s http://localhost/toganomon/summary.json | head -c 80; echo
curl -sI http://localhost/toganomon/state.json | head -1          # 403: the state is not served
```

Open `http://<pi>/` in a browser: the header with the airport, the clocks
and the METAR, LAST 24H and MOVEMENTS filling up, tar1090's map under the
windows. **tar1090 | 3D** in the header switches the ground to TRACK 3D's
live sky. The full tour: [CONSOLE.md](CONSOLE.md).

## 4. Flight routes (optional)

<!-- TODO: run on the Pi -->

## 5. Keeping writes off the SD card

<!-- TODO: measure before and after; /var/log on tmpfs, the journal in RAM -->

What the layout above keeps in RAM, and what it costs:

| In RAM (`/run`) | On the SD card (`/var/lib/toganomon`) |
|---|---|
| the state and the console's JSON, rewritten every minute | the go-around history, the movements log, the saved tracks, the weather archive: appended when something happens |

- The state is lost at every boot. readsb's traces are in RAM too, so
  after a boot both start empty: LAST 24H counts from then (it shows
  SINCE), and a go-around still waiting for its outcome when the Pi went
  down keeps the outcome it had.
  <!-- TODO: check what a pending go-around shows after a reboot -->
- [INSTALL.md](INSTALL.md) keeps the state on disk, for a host whose
  traces outlive a restart of toganomon; on this Pi they do not.

## 6. Updating

```sh
cd /usr/local/src/toganomon && sudo git pull
sudo install -m 0755 toganomon.py fetch_wx.py /usr/local/bin/
sudo install -m 0644 airports.json /usr/local/share/toganomon/airports.json
```

The console is served from the clone, so `git pull` is all it needs;
reload the page. The releases say what changed:
[releases](https://github.com/tanyorg/toganomon/releases).

## 7. Switching off

Shut the Pi down before you cut the power (`sudo shutdown -h now`, wait
for the green LED to stop): a card being written to when the power goes
is how SD cards get corrupted.
