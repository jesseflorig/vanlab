"""Check the public cert-manager revision and MQTT TLS. No write operations."""
import base64
from datetime import datetime, timezone
import hashlib
import http.client
import json
from pathlib import Path
import socket
import ssl
import sys

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


NAME = "home-automation-ca"
BROKER = "mosquitto.home-automation.svc.cluster.local"
SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
PIN = "b48978ced7aab300fdc382ace62efd1d4763401dde5825271a0e0119e12c48d1"
# HA, Node-RED and Frigate were verified against revision 5 on 2026-12-28.
BASELINE = "d34e4bd2b62e3cd7377f25c0df31aca940912ae35d88cd44a3b955136b674693"
EXPIRES = datetime(2029, 12, 27, 21, 9, 12, tzinfo=timezone.utc)
REVISION_5 = None  # Retire the one-time bridge pin after finalization.


def require(condition, code):
    if not condition:
        raise ValueError(code)


def read(resource):
    client = http.client.HTTPSConnection("kubernetes.default.svc", timeout=8,
                                         context=ssl.create_default_context(cafile=SA / "ca.crt"))
    try:
        client.request("GET", "/apis/cert-manager.io/v1/namespaces/cert-manager/" + resource,
                       headers={"Authorization": "Bearer " + (SA / "token").read_text().strip()})
        response = client.getresponse()
        require(response.status == 200, "api_read")
        return json.loads(response.read(1048576))
    finally:
        client.close()


def conditions(obj):
    return {v["type"] for v in obj["status"]["conditions"] if v["status"] == "True"}


def public_request():
    issuer = read("certificates/" + NAME)
    revision = issuer["status"]["revision"]
    require(type(revision) is int and revision > 0 and "Ready" in conditions(issuer)
            and issuer["spec"]["isCA"] and issuer["metadata"]["name"] == NAME, "issuer")
    request = read(f"certificaterequests/{NAME}-{revision}")
    meta = request["metadata"]
    flags = conditions(request)
    require({"Ready", "Approved"} <= flags and not flags & {"Denied", "InvalidRequest"},
            "approval")
    require(meta["annotations"]["cert-manager.io/certificate-revision"] == str(revision)
            and any(o["kind"] == "Certificate" and o["name"] == NAME
                    and o["uid"] == issuer["metadata"]["uid"] for o in meta["ownerReferences"]),
            "ownership")
    ref = request["spec"]["issuerRef"]
    require(request["spec"]["isCA"] and ref["name"] == "selfsigned-issuer"
            and ref["kind"] == "ClusterIssuer", "issuer_ref")
    return revision, base64.b64decode(request["status"]["certificate"], validate=True)


def validity(cert):
    # Ubuntu 24.04 on the NVR ships cryptography 41.
    if hasattr(cert, "not_valid_after_utc"):
        return cert.not_valid_before_utc, cert.not_valid_after_utc
    return (cert.not_valid_before.replace(tzinfo=timezone.utc),
            cert.not_valid_after.replace(tzinfo=timezone.utc))


def validate(pem, now):
    cert, = x509.load_pem_x509_certificates(pem)
    require(cert.public_bytes(Encoding.PEM).strip() == pem.strip(), "unexpected_content")
    require(cert.subject == x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, NAME)])
            and cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca,
            "ca_identity")
    key = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    require(hashlib.sha256(key).hexdigest() == PIN, "unexpected_key")
    cert.verify_directly_issued_by(cert)
    start, end = validity(cert)
    require(start <= now < end, "validity")
    same = hashlib.sha256(cert.public_bytes(Encoding.DER)).hexdigest() == BASELINE
    require(same or end > EXPIRES, "stale_revision")
    return "baseline" if same else "renewal_pending", end


def bridge_parts(pem, now):
    """Only the ordered, canonical revision 4 + 5 pair is admissible."""
    require(REVISION_5 is not None, "bridge_retired")
    old, new = x509.load_pem_x509_certificates(pem)
    first, second = old.public_bytes(Encoding.PEM), new.public_bytes(Encoding.PEM)
    require(pem == first + second, "unexpected_content")
    require(validate(first, now)[0] == "baseline", "unexpected_predecessor")
    require(validate(second, now)[0] == "renewal_pending" and
            hashlib.sha256(new.public_bytes(Encoding.DER)).hexdigest() == REVISION_5,
            "unexpected_successor")
    return first, second


def check_broker(pem, host=BROKER, port=8883):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=pem.decode("ascii"))
    with socket.create_connection((host, port), timeout=8) as connection:
        with context.wrap_socket(connection, server_hostname=host) as tls:
            return tls.version()


def main():
    stage = "public_request"
    try:
        revision, pem = public_request()
        stage = "certificate_validation"
        state, expiry = validate(pem, datetime.now(timezone.utc))
        stage = "broker_tls"
        tls = check_broker(pem)
    except Exception as exc:
        # API errors can include headers or response bodies. Never log them.
        print(json.dumps(dict(state="failed", stage=stage, error=type(exc).__name__)))
        return 1
    print(json.dumps(dict(state=state, revision=revision, issuer_expires=expiry.isoformat(),
                          baseline_expires=EXPIRES.isoformat(), tls=tls)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
