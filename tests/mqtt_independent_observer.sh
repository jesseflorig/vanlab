#!/bin/sh
# Run only in network-isolated Mosquitto 2.0.22. All credentials are fixtures.
set -eu
umask 077
cd "$(mktemp -d)"
cat > broker.conf <<'EOF'
listener 18887 127.0.0.1
allow_anonymous false
password_file passwords
acl_file topics
persistence false
sys_interval 1
log_dest stdout
log_dest topic
log_type all
EOF
printf 'probe:fixture\nobserver:fixture\n' > passwords
mosquitto_passwd -U passwords
cat > topics <<'EOF'
user probe
topic write test/health/allowed
user observer
topic read test/health/#
topic read $SYS/#
EOF
# Use debug as ground truth only on this disposable broker.
mosquitto -c broker.conf >truth 2>&1 &
broker=$!
trap 'kill "$broker" 2>/dev/null || true' EXIT
sleep 1
sub() { mosquitto_sub -h 127.0.0.1 -p 18887 -u observer -P fixture -W 4 "$@"; }
pub() { mosquitto_pub -h 127.0.0.1 -p 18887 -u probe -P fixture -t "test/health/$1" -m synthetic -V "$2" -q "$3" -d; }
dropped() { sub -C 1 -t '$SYS/broker/publish/messages/dropped'; }

mosquitto_sub -h 127.0.0.1 -p 18887 -u observer -P fixture \
    -t 'test/health/#' -t '$SYS/broker/log/#' -v >observed &
observer=$!
sleep 2
before=$(dropped)
pub allowed mqttv5 1 >allowed 2>&1
pub blocked mqttv5 1 >v5 2>&1 || true
pub blocked mqttv311 1 >v311 2>&1
pub blocked mqttv311 0 >q0 2>&1
sleep 3
after=$(dropped)
grep -q 'test/health/allowed synthetic' observed
grep -q '^\$SYS/broker/log/' observed
test "$(grep -c 'Denied PUBLISH from' truth)" = 3
if grep -Eq 'Denied PUBLISH|^test/health/blocked ' observed; then exit 1; fi
test "$before" = "$after"
grep -q 'RC:135)' v5
grep -q 'RC:0)' v311
grep -q 'RC:0)' allowed
echo "PASS: three denials, none in subscriber or topic logs, drops $before -> $after"
echo 'PASS: v5 QoS 1 returned 135, v3.1.1 QoS 1 returned 0'
kill -STOP "$observer"
pub allowed mqttv5 1 >paused 2>&1
grep -q 'RC:0)' paused
kill -KILL "$observer"
wait "$observer" 2>/dev/null || true
pub allowed mqttv5 1 >absent 2>&1
grep -Eq 'RC:(0|16)\)' absent
kill -0 "$broker"
echo 'PASS: broker acknowledged allowed probes with observer suspended and absent'
# Negative control: allow the forbidden probe on this disposable broker only.
sed -i 's|topic write test/health/allowed|topic write test/health/#|' topics
kill -HUP "$broker"
sleep 1
pub blocked mqttv5 1 >drift 2>&1
grep -Eq 'RC:(0|16)\)' drift
echo 'PASS: MQTT 5 probe detected an overbroad grant after reload'
