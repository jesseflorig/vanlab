"""Provision only the OPNsense node exporter through the management API."""
import argparse
import base64
import json
import subprocess
import time


ADDRESS = "10.1.20.1"
PACKAGE = "os-node_exporter"
SETTINGS = dict(listenaddress=ADDRESS, listenport="9100", enabled="1", cpu="1",
                exec="0", filesystem="1", loadavg="1", meminfo="1", netdev="1",
                time="1", devstat="0", ntp="0", zfs="0")
COMMON = dict(enabled="1", quick="1", direction="in", ipprotocol="inet",
              protocol="TCP", destination_net=ADDRESS, destination_port="9100",
              destination_not="0", interfacenot="0", source_net="10.1.20.0/24")
RULES = [
    dict(COMMON, description="Vanlab block non-cluster exporter access",
         sequence="190", interface="", action="block", source_not="1"),
    dict(COMMON, description="Vanlab cluster to OPNsense exporter",
         sequence="191", interface="opt2", action="pass", source_not="0"),
]


def inventory_value(value):
    if isinstance(value, str):
        return value
    return subprocess.check_output(
        ["ansible-vault", "decrypt", "--output", "-"],
        input=value["__ansible_vault"], text=True).strip()


def client():
    inventory = json.loads(subprocess.check_output(
        ["ansible-inventory", "-i", "hosts.ini", "--host", "opnsense"]))
    pair = ":".join(inventory_value(inventory["opnsense_api_" + field])
                    for field in ("key", "secret"))
    auth = base64.b64encode(pair.encode()).decode()

    def request(path, data=None):
        cmd = ["curl", "-q", "-sS", "--max-time", "20", "--config", "-",
               "--resolve", "opnsense.fleet1.lan:443:10.1.1.1", "--noproxy", "*",
               "-w", "\\n%{http_code}", "https://opnsense.fleet1.lan/api/" + path]
        if data is not None:
            cmd += ["-H", "Content-Type: application/json", "--data", json.dumps(data)]
        response = subprocess.run(cmd, text=True, capture_output=True,
                                  input=f'header = "Authorization: Basic {auth}"\n')
        if response.returncode:
            raise SystemExit(f"{path} failed (curl {response.returncode})")
        body, status = response.stdout.rsplit("\n", 1)
        if status != "200":
            raise SystemExit(f"{path} failed (HTTP {status})")
        return json.loads(body)
    return request


def installed(api):
    plugins = [p for p in api("core/firmware/info")["plugin"] if p["name"] == PACKAGE]
    if len(plugins) != 1 or str(plugins[0]["installed"]) not in ("0", "1"):
        raise SystemExit("Cannot verify the exporter package")
    return str(plugins[0]["installed"]) == "1"


def selected(value):
    if isinstance(value, dict):
        return ",".join(k for k, v in value.items() if str(v["selected"]) == "1")
    return value


def pending(api):
    rules = list(api("firewall/filter/get")["filter"]["rules"]["rule"].values())
    missing = []
    for expected in RULES:
        found = [r for r in rules if r["description"] == expected["description"]]
        if not found:
            if any(r["sequence"] == expected["sequence"] for r in rules):
                raise SystemExit("Rule sequence in use. Review before applying")
            missing.append(expected)
        elif len(found) != 1 or any(selected(found[0].get(k)) != v for k, v in expected.items()):
            raise SystemExit("Existing exporter rule differs. Review before applying")
    return missing


def configure(api, apply=False):
    interfaces = api("diagnostics/interface/get_interface_statistics")["statistics"]
    if not any(r.get("name") == "vlan02" and r.get("address") == ADDRESS for r in interfaces.values()):
        raise SystemExit("Cluster interface address mismatch")
    missing = pending(api)
    if not installed(api):
        if not apply:
            print("Would install os-node_exporter, restrict port 9100 and enable cluster metrics")
            return
        if api("core/firmware/install/" + PACKAGE, {}).get("status") != "ok":
            raise SystemExit("Plugin install rejected")
        for _ in range(12):
            time.sleep(5)
            if installed(api):
                break
            activity = api("core/firmware/upgradestatus")
            if "Installation out of date" in str(activity.get("log", "")):
                raise SystemExit("OPNsense requires a separately approved firmware update")
        else:
            raise SystemExit("Installation unconfirmed. Check firmware activity before retrying")
    current = api("nodeexporter/general/get")["general"]
    if current["enabled"] == "1" and current["listenaddress"] != ADDRESS:
        raise SystemExit("Existing listener on another address. Review before applying")
    changed = any(current.get(k) != v for k, v in SETTINGS.items())
    print(f"Missing filter rules: {len(missing)}. Exporter settings change: {changed}")
    if not apply:
        return
    for rule in missing:
        if api("firewall/filter/add_rule", {"rule": rule}).get("result") != "saved":
            raise SystemExit("Filter update rejected")
    if pending(api):
        raise SystemExit("Filter verification failed")
    if missing or changed:
        result = api("firewall/filter/apply", {})
        if result.get("status", "").strip().lower() != "ok":
            raise SystemExit("Filter reload unconfirmed")
    if changed:
        if api("nodeexporter/general/set", {"general": SETTINGS}).get("result") != "saved":
            raise SystemExit("Exporter configuration rejected")
        saved = api("nodeexporter/general/get")["general"]
        if any(saved.get(k) != v for k, v in SETTINGS.items()):
            raise SystemExit("Exporter configuration mismatch")
    if changed or api("nodeexporter/service/status").get("status") != "running":
        api("nodeexporter/service/reconfigure", {})
    for _ in range(10):
        if api("nodeexporter/service/status").get("status") == "running":
            print("OPNsense exporter running")
            return
        time.sleep(2)
    raise SystemExit("Exporter start unconfirmed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    configure(client(), parser.parse_args().apply)
