#!/bin/sh
# Remove toganomon as installed by docs/RASPBERRY-PI.md.
#
#   sudo sh /usr/local/src/toganomon/pi/toganomon-uninstall.sh [--erase-records] [--yes]
#
# The records (/var/lib/toganomon: go-around history, movements log, tracks,
# weather archive, routes, maps) and the toganomon user that owns them are
# kept unless --erase-records is given. readsb, tar1090 and lighttpd are left
# alone. Safe to run again: whatever is already gone is skipped.
#
# Every path is written out in full below, on purpose: no rm -r of a path
# built from a variable.
set -eu

usage() {
    sed -n '2,9s/^# \{0,1\}//p' "$0"
}

erase=no
yes=no
for a in "$@"; do
    case $a in
        --erase-records) erase=yes ;;
        --yes) yes=yes ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "toganomon-uninstall: run it as root: sudo sh $0" >&2
    exit 1
fi

# This script may live in /usr/local/src/toganomon, which goes below; sh
# keeps it open, but do not stand in it.
cd /

echo "This removes toganomon:"
echo "  the state unit, the cron jobs, /etc/toganomon.toml (and a drafted"
echo "  /etc/toganomon-airports.json), the tmpfiles entry,"
echo "  the lighttpd module, the programs in /usr/local/bin,"
echo "  /usr/local/share/toganomon, /usr/local/src/toganomon (the clone),"
echo "  /run/toganomon, /var/log/toganomon"
if [ "$erase" = yes ]; then
    echo "  and the records, /var/lib/toganomon, and the toganomon user"
else
    echo "It keeps the records (/var/lib/toganomon) and the toganomon user;"
    echo "--erase-records removes them too."
fi
echo "readsb, tar1090 and lighttpd stay."
if [ "$yes" != yes ]; then
    printf 'Go on? [y/N] '
    read -r ans || ans=
    case $ans in
        y|Y|yes) ;;
        *) echo "Nothing removed."; exit 1 ;;
    esac
fi

# A single file or symlink (never a directory: rm -f, no -r).
rm_file() {
    if [ -e "$1" ] || [ -L "$1" ]; then
        rm -f -- "$1"
        echo "removed  $1"
    else
        echo "skip     $1 (not there)"
    fi
}

skip_dir() {
    echo "skip     $1 (not there)"
}

have_systemd() {
    [ -d /run/systemd/system ]
}

# 1. The unit first: stopping it writes the state onto the card, removed below.
if [ -f /etc/systemd/system/toganomon-state.service ]; then
    if have_systemd; then
        systemctl disable --now toganomon-state.service
    fi
fi
rm_file /etc/systemd/system/toganomon-state.service
if have_systemd; then
    systemctl daemon-reload
fi

# 2. Nothing runs from here on.
rm_file /etc/cron.d/toganomon
rm_file /etc/tmpfiles.d/toganomon.conf
rm_file /etc/toganomon.toml
rm_file /etc/toganomon-airports.json

# 3. The console off the web server (what lighty-disable-mod does), then restart it.
rm_file /etc/lighttpd/conf-enabled/89-toganomon.conf
rm_file /etc/lighttpd/conf-available/89-toganomon.conf
if have_systemd; then
    systemctl try-restart lighttpd.service
    echo "lighttpd restarted (if it was running)"
fi

# 4. The programs.
rm_file /usr/local/bin/toganomon.py
rm_file /usr/local/bin/fetch_wx.py
rm_file /usr/local/bin/make_routes.py

# 5. Directories, each written out.
if [ -d /usr/local/share/toganomon ]; then
    rm -r /usr/local/share/toganomon && echo "removed  /usr/local/share/toganomon"
else
    skip_dir /usr/local/share/toganomon
fi
if [ -d /usr/local/src/toganomon ]; then
    rm -r /usr/local/src/toganomon && echo "removed  /usr/local/src/toganomon"
else
    skip_dir /usr/local/src/toganomon
fi
if [ -d /run/toganomon ]; then
    rm -r /run/toganomon && echo "removed  /run/toganomon"
else
    skip_dir /run/toganomon
fi
if [ -d /var/log/toganomon ]; then
    rm -r /var/log/toganomon && echo "removed  /var/log/toganomon"
else
    skip_dir /var/log/toganomon
fi

# 6. The records and their owner.
if [ "$erase" = yes ]; then
    if [ -d /var/lib/toganomon ]; then
        rm -r /var/lib/toganomon && echo "removed  /var/lib/toganomon (the records)"
    else
        skip_dir /var/lib/toganomon
    fi
    if id toganomon >/dev/null 2>&1; then
        userdel toganomon && echo "removed  user toganomon"
    else
        echo "skip     user toganomon (not there)"
    fi
else
    # The state is not a record; an old one brought back by a new install
    # would be wrong.
    rm_file /var/lib/toganomon/state.json
    echo "kept     /var/lib/toganomon (the records) and user toganomon"
fi

# 7. What is left.
left=$(find / -xdev \( -path /proc -o -path /sys \) -prune -o -name '*toganomon*' -print 2>/dev/null \
       | grep -v '^/var/lib/toganomon' || true)
if [ -n "$left" ]; then
    echo "Still there (look at these by hand):"
    echo "$left" | sed 's/^/  /'
else
    echo "Done: nothing else named toganomon is left."
fi
