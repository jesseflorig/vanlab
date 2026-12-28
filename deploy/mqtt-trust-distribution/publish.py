"""Publish only verified public trust material. No Secret or workload access."""
from datetime import datetime, timezone
import http.client
import json
import ssl
import sys

sys.path.insert(0, "/observer")
import observe

RESOURCE = "/api/v1/namespaces/home-automation/configmaps/mqtt-trust-public"


def request(patch=None):
    api = http.client.HTTPSConnection("kubernetes.default.svc", timeout=8,
                                     context=ssl.create_default_context(cafile=observe.SA / "ca.crt"))
    try:
        headers = {"Authorization": "Bearer " + (observe.SA / "token").read_text().strip()}
        if patch is None:
            api.request("GET", RESOURCE, headers=headers)
        else:
            headers["Content-Type"] = "application/merge-patch+json"
            api.request("PATCH", RESOURCE, body=json.dumps(patch), headers=headers)
        response = api.getresponse()
        observe.require(response.status == 200, "configmap")
        return json.loads(response.read(65536))
    finally:
        api.close()


def publish(apply=False, mode="normal"):
    revision, pem = observe.public_request()
    now = datetime.now(timezone.utc)
    state, expiry = observe.validate(pem, now)
    observe.require(mode in ("normal", "bridge", "finalize"), "unknown_mode")
    if mode != "bridge":
        observe.check_broker(pem)
    stored = request()
    current = stored.get("data", {}).get("ca.crt", "")
    if mode == "bridge":
        observe.require(revision == 5 and stored["data"]["revision"] == "4", "wrong_revision")
        pem = current.encode() + pem
        observe.bridge_parts(pem, now)
        observe.check_broker(pem)
    elif current and len(observe.x509.load_pem_x509_certificates(current.encode())) > 1:
        _, second = observe.bridge_parts(current.encode(), now)
        observe.require(revision == 5 and pem == second, "unexpected_final_certificate")
        if mode == "normal":
            return "awaiting_finalization"
    elif mode == "finalize":
        raise ValueError("missing_bridge")
    elif current.strip() == pem.decode("ascii").strip():
        return "unchanged"
    elif current:
        previous = observe.x509.load_pem_x509_certificate(current.encode())
        observe.require(expiry > observe.validity(previous)[1], "downgrade")
    else:
        observe.require(state == "baseline", "unverified_bootstrap")
    if not apply:
        return "would_publish"
    data = {"ca.crt": pem.decode("ascii"), "revision": str(revision)}
    if current:
        data["previous.crt"] = current
    version = stored["metadata"]["resourceVersion"]
    result = request({"metadata": {"resourceVersion": version}, "data": data})
    observe.require(result["data"]["ca.crt"] == data["ca.crt"], "write_check")
    return "published"


if __name__ == "__main__":
    try:
        modes = {(): (False, "normal"), ("--apply",): (True, "normal"),
                 ("--bridge",): (True, "bridge"), ("--finalize",): (True, "finalize")}
        print(publish(*modes[tuple(sys.argv[1:])]))
    except Exception as error:
        print("publication failed", type(error).__name__)
        sys.exit(1)
