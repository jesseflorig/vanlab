#!/bin/sh
# Local prototype for Mosquitto 2.0.22. Use a foreground, stdout-only config.
# Never forward a broker line, including unrecognized lines or startup failures.
set -eu
umask 077
# Extra destinations and included files could bypass the filter.
awk '
    $1 == "include_dir" || $1 == "log_timestamp_format" { unsafe = 1 }
    $1 == "log_dest" { if ($2 != "stdout") unsafe = 1; count++ }
    $1 == "log_timestamp" && $2 != "true" { unsafe = 1 }
    END { exit (unsafe || count != 1) }
' "$1" || { echo "mqtt_monitor_config_rejected"; exit 1; }
work=$(mktemp -d)
mkfifo "$work/log"
trap 'rm -f "$work/log"; rmdir "$work"' EXIT

# Keep raw debug output inside a private pipe.
awk '
    /^[0-9]+: (Received|Sending) / { next }
    /^[0-9]+: Denied PUBLISH from / { print "mqtt_publish_denied"; fflush(); next }
    /^[0-9]+: New client connected from / { print "mqtt_client_connected"; fflush(); next }
    /^[0-9]+: Client .* disconnected/ { print "mqtt_client_disconnected"; fflush(); next }
    /^[0-9]+: Error: / { print "mqtt_broker_error"; fflush(); next }
    /^[0-9]+: Warning: / { print "mqtt_broker_warning"; fflush(); next }
    /^[0-9]+: mosquitto version [^ ]+ running$/ { print "mqtt_broker_ready"; fflush() }
' < "$work/log" &
filter=$!
mosquitto -c "$1" -v > "$work/log" 2>&1 &
broker=$!

# BusyBox ash reaps children asynchronously. Detect dead or suspended readers
# even when the broker is idle. A suspended reader can block the broker.
healthy_filter() {
    [ -r "/proc/$filter/stat" ] || return 1
    read -r pid name state rest < "/proc/$filter/stat" || return 1
    case "$state" in T|t|Z|X) return 1 ;; esac
}
shutdown() {
    trap '' TERM INT
    if ! healthy_filter; then
        echo mqtt_monitor_failed
        kill -CONT "$filter" 2>/dev/null || true
        status=1
    fi
    kill -TERM "$broker" 2>/dev/null || true
    finish
}
finish() {
    wait "$broker" || status=$?
    wait "$filter" || status=1
    exit "$status"
}
status=0
trap shutdown TERM INT
while kill -0 "$broker" 2>/dev/null; do
    healthy_filter || shutdown
    sleep 0.25
done
finish
