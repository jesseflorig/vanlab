"""Emit a synthetic test for sh inside a disposable Mosquitto container only."""
from unittest.mock import patch

from scripts.mqtt_acl import SERVICES, render_devices
from scripts.mqtt_lifecycle import password_hash, transition


def scenario():
    acl = render_devices({}).rstrip()
    baseline = "\n".join(name + ":" + password_hash("fixture") for name in SERVICES)
    profile = {"account": "bench", "read": ["lab/a/rgb/set"],
               "write_retained": ["lab/a/availability", "lab/a/rgb/state",
                                  "homeassistant/light/a/rgb/config"]}
    with patch("scripts.mqtt_lifecycle.secrets.token_urlsafe", return_value="fixture"):
        added = transition({}, "a", "planned", profile, "onboard", baseline, baseline, acl)
    rows = added["passwordfile"]
    removed = transition({"a": profile}, "a", "deployed", profile, "retire",
                         rows, rows, added["topics"])
    print("""set -eu
umask 077
cd "$(mktemp -d)"
cat > broker.conf <<'CONF'
listener 18884 127.0.0.1
allow_anonymous false
password_file passwords
acl_file topics
persistence false
CONF
publish() {
    mosquitto_pub -h 127.0.0.1 -p 18884 -u "$1" -P fixture -t lab/a/rgb/state -q 1 -r -m ok
}
check() {
    test "$(mosquitto_sub -h 127.0.0.1 -p 18884 -u homeassistant -P fixture -C 1 -W 3 -t lab/a/rgb/state)" = ok
}
""")
    for change in (added, removed):
        for key, dest in (("passwordfile", "passwords"), ("topics", "topics")):
            print(f"cat > {dest} <<'EOF'\n{change[key]}\nEOF")
        print("""mosquitto -c broker.conf >broker.log 2>&1 &
broker=$!
trap 'kill "$broker" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$broker" """)
        if change is added:
            print("publish bench\ncheck")
        else:
            print("""if publish bench 2>error; then exit 1; fi
grep -Ei 'not authori[sz]ed|bad user name or password' error >/dev/null
publish nodered
check""")
        print('kill "$broker"\nwait "$broker"\ntrap - EXIT')
    print("echo 'PASS: generated login, retirement refusal and service continuity'")


if __name__ == "__main__":
    scenario()
