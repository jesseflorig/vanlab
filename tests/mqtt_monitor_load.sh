#!/bin/sh
# Only inside the disposable, network-disabled Mosquitto container.
set -eu
umask 077
cd "$(mktemp -d)"
cat > broker.conf <<'EOF'
listener 18886 127.0.0.1
allow_anonymous false
password_file passwords
acl_file topics
log_dest stdout
log_type error
log_type warning
log_type notice
log_type information
persistence true
persistence_location ./
EOF
printf 'bench:fixture\n' > passwords
mosquitto_passwd -U passwords
printf 'user bench\ntopic readwrite frigate/#\n' > topics
pub() { mosquitto_pub -h 127.0.0.1 -p 18886 -u bench -P fixture -q 1 "$@"; }
sub() { mosquitto_sub -h 127.0.0.1 -p 18886 -u bench -P fixture -q 1 "$@"; }

start() {
    mode=$1
    if [ "$mode" = baseline ]; then
        mosquitto -c broker.conf >/dev/null 2>&1 &
        supervisor=$!
        broker=$supervisor
    else
        sh /monitor.sh broker.conf >markers 2>&1 &
        supervisor=$!
    fi
    sleep 0.2
    if [ "$mode" = filtered ]; then
        broker=$(pgrep -P "$supervisor" -x mosquitto)
        filter=$(pgrep -P "$supervisor" -x awk)
        grep -qx mqtt_broker_ready markers
    fi
    kill -0 "$broker"
}
stop() {
    kill -TERM "$supervisor"
    wait "$supervisor"
    test -s mosquitto.db
}
failure() {
    start filtered
    pub -r -t frigate/persistent -m "saved-$1"
    kill "-$1" "$filter"
    for i in $(seq 1 40); do
        if ! kill -0 "$supervisor" 2>/dev/null; then break; fi
        sleep 0.1
    done
    if kill -0 "$supervisor" 2>/dev/null; then
        echo "FAIL: supervisor still running after filter $1"
        exit 1
    fi
    if wait "$supervisor"; then exit 1; fi
    if kill -0 "$broker" 2>/dev/null; then exit 1; fi
    grep -qx mqtt_monitor_failed markers
    start filtered
    test "$(sub -C 1 -W 3 -t frigate/persistent)" = "saved-$1"
    stop
    echo "PASS: $1 detected, broker stopped and retained state recovered"
}
ticks() {
    set -- "/proc/$broker/stat"
    if [ "$mode" = filtered ]; then
        set -- "$@" "/proc/$filter/stat" "/proc/$supervisor/stat"
    fi
    awk '{sum += $14 + $15} END {print sum}' "$@"
}
bench() {
    start "$1"
    sub -C 20256 -W 25 -F '%l' -t 'frigate/bench/#' >received &
    reader=$!
    sleep 0.2
    before=$(ticks)
    read -r began rest < /proc/uptime
    for camera in 1 2 3 4; do
        pub -t "frigate/bench/$camera/state" -f state --repeat 5000
        pub -t "frigate/bench/$camera/snapshot" -f snapshot --repeat 64
    done
    wait "$reader"
    read -r ended rest < /proc/uptime
    after=$(ticks)
    awk '$1==1024 {s++} $1==131072 {p++} END {exit !(s==20000 && p==256)}' received
    awk -v m="$mode" -v t="$began" -v u="$ended" -v c="$((after-before))" \
        'BEGIN {printf "%s seconds=%.2f cpu_ticks=%d delivered=20256\n",m,u-t,c}'
    if [ "$mode" = filtered ]; then
        pub -t blocked/fixture -m denied
    fi
    stop
    if [ "$mode" = filtered ]; then
        test "$(grep -cx mqtt_publish_denied markers)" = 1
        if grep -Evq '^mqtt_(broker_ready|publish_denied|client_connected|client_disconnected)$' markers; then
            echo 'Unexpected marker or unfiltered output'
            exit 1
        fi
    fi
}
case "$1" in
    failure)
        start filtered
        pub -t frigate/restart-test -r -m original
        stop
        start filtered
        test "$(sub -C 1 -W 3 -t frigate/restart-test)" = original
        stop
        echo 'PASS: graceful restart recovered retained state'
        failure KILL
        failure STOP
        start filtered
        kill -KILL "$broker"
        if wait "$supervisor"; then exit 1; fi
        if kill -0 "$filter" 2>/dev/null; then exit 1; fi
        echo 'PASS: broker crash returned nonzero and terminated filter'
        ;;
    load)
        dd if=/dev/zero of=state bs=1024 count=1 2>/dev/null
        dd if=/dev/zero of=snapshot bs=131072 count=1 2>/dev/null
        for mode in baseline filtered filtered baseline baseline filtered; do bench "$mode"; done
        ;;
    *) exit 2 ;;
esac
