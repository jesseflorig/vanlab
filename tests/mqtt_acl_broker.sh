#!/bin/sh
# Run only in an isolated Mosquitto container. Pass the synthetic ACL on stdin.
set -eu
umask 077
cd "$(mktemp -d)"
cat > topics
cat >> topics <<'EOF'

user peer
topic read fixture/peer/rgb/set
topic write fixture/peer/availability
topic write fixture/peer/rgb/state
topic write homeassistant/light/peer/rgb/config
EOF
for tool in mosquitto mosquitto_passwd mosquitto_pub mosquitto_sub; do
    command -v "$tool" >/dev/null
done
for u in homeassistant nodered frigate-nvr feather-test peer; do
    printf '%s:fixture\n' "$u" >> passwords
done
mosquitto_passwd -U passwords
cat > broker.conf <<'EOF'
listener 18883 127.0.0.1
allow_anonymous false
password_file passwords
acl_file topics
persistence false
EOF
mosquitto -c broker.conf >broker.log 2>&1 &
broker=$!
trap 'kill "$broker" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$broker"
publish() {
    mosquitto_pub -h 127.0.0.1 -p 18883 -u "$1" -P fixture -q 1 -r -t "$2" -m "$3"
}
read_one() {
    mosquitto_sub -h 127.0.0.1 -p 18883 -u "$1" -P fixture -q 1 -C 1 -W 3 -t "$2"
}
check() {
    [ "$(read_one "$1" "$2")" = "$3" ] || { echo "unexpected payload for $2"; exit 1; }
}
deny_read() {
    rc=0
    read_one "$1" "$2" >/dev/null || rc=$?
    [ "$rc" = 27 ] || { echo "expected read timeout for $2, got $rc"; exit 1; }
}
device=feather-test
for asset in light peer; do
    if [ "$asset" = light ]; then
        user=$device other=peer id=example
    else
        user=peer other=$device id=peer
    fi
    base=fixture/$asset
    for t in "$base/availability" "$base/rgb/state" "homeassistant/light/$id/rgb/config"; do
        publish "$user" "$t" original
        check homeassistant "$t" original
        publish "$other" "$t" forbidden
        check homeassistant "$t" original
    done
    publish homeassistant "$base/rgb/set" command
    check "$user" "$base/rgb/set" command
    publish "$other" "$base/rgb/set" forbidden
    publish "$user" "$base/rgb/set" forbidden
    check "$user" "$base/rgb/set" command
    deny_read "$other" "$base/rgb/#"
done
for service in homeassistant nodered; do
    publish "$service" test/service/roundtrip "$service"
    check "$service" test/service/roundtrip "$service"
done
for path in available events reviews stats cam/recordings/state cam/person/snapshot; do
    publish frigate-nvr "frigate/$path" telemetry
    check homeassistant "frigate/$path" telemetry
done
deny_read frigate-nvr 'frigate/#'
publish homeassistant frigate/cam/recordings/set ON
check frigate-nvr 'frigate/#' ON
for path in onConnect restart notifications/set cam/ptz cam/detect/set; do
    publish homeassistant "frigate/$path" command
    check frigate-nvr "frigate/$path" command
done
publish frigate-nvr fixture/light/rgb/set forbidden
check "$device" fixture/light/rgb/set command
deny_read frigate-nvr fixture/light/rgb/set
for path in homeassistant/light/example/rgb/config frigate-other/events; do
    publish homeassistant "$path" protected
    publish frigate-nvr "$path" forbidden
    check homeassistant "$path" protected
    deny_read frigate-nvr "$path"
done
deny_read "$device" test/service/roundtrip
mosquitto_sub -h 127.0.0.1 -p 18883 -u "$device" -P fixture -t fixture/light/rgb/set \
    --will-topic fixture/light/availability --will-payload offline --will-retain >command &
sub=$!
sleep 1
kill -9 "$sub"
wait "$sub" 2>/dev/null || true
sleep 1
check homeassistant fixture/light/availability offline
publish "$device" fixture/light/availability online
check homeassistant fixture/light/availability online
check "$device" fixture/light/rgb/set command
echo 'PASS: retained discovery, commands, state, peer isolation, service access, Last Will and reconnect'
