# toganomon worker: go-around detection once a minute, the airport's
# METAR/TAF from NOAA and once a day the flight routes (VRS standing data,
# git; TOGANOMON_ROUTES=0 turns it off). Build context is the repository root:
#   docker build -f docker/Dockerfile .
FROM python:3.15-alpine

RUN apk add --no-cache git \
 && addgroup -S toganomon && adduser -S -G toganomon -H -h /var/lib/toganomon toganomon \
 && install -d -o toganomon -g toganomon -m 0755 /var/lib/toganomon /srv/toganomon

COPY toganomon.py finals.py fetch_wx.py airports.json /app/
COPY tools/make_routes.py /app/make_routes.py
COPY maps/ /app/maps/
COPY docker/entrypoint.sh /app/entrypoint.sh

USER toganomon
# state + history (keep on a volume), and what the web server serves
VOLUME ["/var/lib/toganomon", "/srv/toganomon"]
CMD ["/bin/sh", "/app/entrypoint.sh"]
