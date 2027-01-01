"""Private helper for the MQTT lifecycle playbook. Input and output are sensitive."""
from base64 import b64encode
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

import yaml

from scripts.mqtt_acl import SERVICES, inventory, render_devices


def require(condition):
    if not condition:
        raise ValueError("Unsafe MQTT transition")


def password_hash(password):
    # Mosquitto format 7, PBKDF2-SHA512.
    salt = secrets.token_bytes(12)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 100000)
    return "$7$100000$" + b64encode(salt).decode() + "$" + b64encode(digest).decode()


def target(root, asset):
    require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", asset))
    record, config = (yaml.safe_load((root / folder / (asset + ".yml")).read_text())
                      for folder in ("inventory", "devices"))
    account = record["mqtt_account"]
    device = config["device"]["id"]
    module, = config["standalone_modules"]
    light = module["id"]
    base = config["mqtt"]["topic_root"]
    for value in [asset, account, device, config["mqtt"]["client_id"], light,
                  *base.split("/"), record["credential_ref"]]:
        require(isinstance(value, str) and value.strip() and not re.search(
            r"(?i)(placeholder|change.?me|replace.?me|your[_-]|<|>|^tbd$|^todo$)", value))
    return record["status"], {
        "account": account, "read": [f"{base}/{light}/set"],
        "write_retained": [f"{base}/availability", f"{base}/{light}/state",
                           f"homeassistant/light/{device}/{light}/config"]}


def transition(policies, asset, status, profile, action, private, live, acl):
    require(action in ("onboard", "retire") and status in ("planned", "deployed", "retired"))
    require(action == "retire" or status != "retired")
    require((policies.get(asset) == profile) if status == "deployed" else asset not in policies)
    require(private.rstrip("\n") == live.rstrip("\n"))
    rows = live.splitlines()
    accounts = set()
    for row in rows:
        name, hashed = row.split(":")
        require(name not in accounts and hashed.startswith("$"))
        accounts.add(name)
    account = profile["account"]
    others = {key: value for key, value in policies.items() if key != asset}
    full = render_devices({**others, asset: profile}).rstrip()
    empty = render_devices(others).rstrip()
    present = account in accounts
    require(accounts - {account} == set(SERVICES) | {p["account"] for p in others.values()})
    require(acl.rstrip() == (full if present else empty))
    if present == (action == "onboard"):
        return None
    if present:
        rows = [line for line in rows if not line.startswith(account + ":")]
        login = None
    else:
        password = secrets.token_urlsafe(32)
        rows.append(account + ":" + password_hash(password))
        login = {"mqtt_username": account, "mqtt_password": password}
    return {"passwordfile": "\n".join(rows), "topics": empty if present else full,
            "login": login}


def encrypt(value):
    result = subprocess.run(["ansible-vault", "encrypt", "--output", "-", "-"],
                            input=value.encode(), capture_output=True, check=True)
    ciphertext = result.stdout.decode().strip()
    require(re.fullmatch(r"\$ANSIBLE_VAULT;1\.[12];AES256(?:;[\w.-]+)?(?:\n[0-9a-f]+)+", ciphertext))
    return ciphertext


def plan(data):
    root = Path(data["root"])
    asset = data["asset"]
    policies = inventory(root)
    change = transition(policies, asset, *target(root, asset), data["action"],
                        data["private"], data["live"], data["acl"])
    if not change or not data["stage"]:
        return {"changed": bool(change)}
    login = change.pop("login")
    if login:
        ca = data["ca"]
        require("PRIVATE KEY" not in ca and "BEGIN CERTIFICATE" in ca)
        subprocess.run(["openssl", "x509", "-checkend", "0", "-noout"],
                       input=ca.encode(), capture_output=True, check=True)
        change["handoff"] = encrypt(json.dumps({"runtime": login, "ca.crt": ca, "asset": asset}))
    change["vault"] = encrypt(change["passwordfile"])
    return {"changed": True, **change}


def stage(data, root, output):
    """Save encrypted artifacts only. Refuse to overwrite an outstanding handoff."""
    private = root / "group_vars/all.yml"
    directory = root / "manifests/home-automation/prereqs"
    bundle = directory / "sealed-secrets.yaml"
    acl = directory / "mosquitto-acl.yaml"
    original = private.read_text()
    old = re.compile(r"(?m)^mosquitto_password_entry: !vault \|[^\n]*\n"
                     r" +\$ANSIBLE_VAULT;[^\n]+\n(?: +[a-f0-9]+\n)+")
    require(len(old.findall(original)) == 1)
    encrypted = "\n".join(line.strip() for line in old.search(original).group().splitlines()[1:])
    baseline = subprocess.run(["ansible-vault", "decrypt", "--output", "-", "-"],
                              input=encrypted.encode(), capture_output=True, check=True)
    require(baseline.stdout.decode().rstrip("\n") == data["baseline"].rstrip("\n"))
    vault = data["vault"]
    require(vault.startswith("$ANSIBLE_VAULT;"))
    replacement = "mosquitto_password_entry: !vault |\n  " + vault.replace("\n", "\n  ") + "\n"
    updated = old.sub(lambda _: replacement, original)
    files = {}
    for path, name, key, result in (
            (bundle, "mosquitto-passwords", "passwordfile", data["passwords"]),
            (acl, "mosquitto-acl", "topics", data["permissions"])):
        text = path.read_text()
        documents = list(yaml.safe_load_all(text))
        current, = [doc for doc in documents if doc["metadata"]["name"] == name]
        for item in (current, result):
            require(item["kind"] == "SealedSecret" and item["metadata"]["name"] == name
                    and item["metadata"]["namespace"] == "home-automation"
                    and list(item["spec"]["encryptedData"]) == [key])
        before, after = (item["spec"]["encryptedData"][key] for item in (current, result))
        require(text.count(before) == 1 and re.fullmatch(r"[A-Za-z0-9+/]{100,}={0,2}", after))
        files[path] = text.replace(before, after)
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    if data.get("handoff"):
        require(data["handoff"].startswith("$ANSIBLE_VAULT;"))
        (output / "device.vault").write_text(data["handoff"] + "\n")
    (output / "previous-entry.yml").write_text(old.search(original).group())
    files[private] = updated
    for path, contents in files.items():
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temp:
            temp.write(contents)
        os.replace(temp.name, path)


if __name__ == "__main__":
    if sys.stdout.isatty():
        sys.exit("Use the lifecycle playbook")
    try:
        data = json.load(sys.stdin)
        if sys.argv[1:] == ["stage"]:
            os.umask(0o077)
            require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", data["asset"]))
            branch = subprocess.check_output(["git", "branch", "--show-current"]).decode().strip()
            require(re.fullmatch(r"\d{3}-[\w-]+", branch))
            subprocess.run(["git", "diff", "--quiet", "HEAD", "--",
                            "manifests/home-automation/prereqs"], check=True)
            stage(data, Path.cwd(), Path.home() / ".vanlab/mqtt" / data["asset"])
        else:
            print(json.dumps(plan(data)))
    except Exception:
        sys.exit("MQTT lifecycle validation failed")
