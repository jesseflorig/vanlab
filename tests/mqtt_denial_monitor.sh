#!/bin/sh
# Synthetic loopback only. Mount scripts/mqtt-denial-monitor.sh at /monitor.sh.
set -eu
umask 077
cd "$(mktemp -d)"
cat > broker.conf <<'EOF'
listener 18885 127.0.0.1
allow_anonymous false
password_file passwords
acl_file topics
log_dest stdout
log_type information
log_timestamp true
persistence false
EOF
printf 'fixture-user:fixture\n' > passwords
mosquitto_passwd -U passwords
printf 'user fixture-user\ntopic readwrite test/#\n' > topics
sh /monitor.sh broker.conf >markers 2>&1 &
monitor=$!
trap 'kill -TERM "$monitor" 2>/dev/null || true' EXIT
publish() {
    mosquitto_pub -h 127.0.0.1 -p 18885 -u fixture-user -P fixture -i fixture-client \
        -q 1 -t "$1" -m fixture-payload
}
expect() {
    tries=0
    until cmp -s expected markers; do
        tries=$((tries + 1))
        if [ "$tries" -gt 30 ]; then
            echo "Unexpected filtered output at $1 (raw output withheld)"
            exit 1
        fi
        sleep 0.1
    done
}
printf 'mqtt_broker_ready\n' > expected
expect startup
publish 'test/Denied PUBLISH from fixture'
printf 'mqtt_client_connected\nmqtt_client_disconnected\n' >> expected
expect allowed
publish 'private/blocked'
printf 'mqtt_client_connected\nmqtt_publish_denied\nmqtt_client_disconnected\n' >> expected
expect first
publish 'private/blocked-again'
printf 'mqtt_client_connected\nmqtt_publish_denied\nmqtt_client_disconnected\n' >> expected
expect second
kill -TERM "$monitor"
wait "$monitor"
trap - EXIT
expect shutdown
cp broker.conf unsafe.conf
echo 'log_dest file bypass.log' >> unsafe.conf
if sh /monitor.sh unsafe.conf >markers 2>&1; then exit 1; fi
test ! -e bypass.log
printf 'mqtt_monitor_config_rejected\n' > expected
expect bypass
echo 'PASS: two live denial markers, no raw log lines, clean shutdown'
