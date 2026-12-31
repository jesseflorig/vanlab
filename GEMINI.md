# Vanlab

Follow the shared [project instructions](AGENTS.md), including the Vault planning workflow and publication approvals.

## Traefik Conventions

- **Namespace Scoping**: Traefik `IngressRoute` resources MUST reference `TLSOption` resources within the same namespace. Cross-namespace references (e.g., `device-mtls@traefik`) are rejected by Traefik with an error like `ERR TLSOption traefik/device-mtls is not in the IngressRoute namespace`.
- **mTLS Localization**: For any service requiring mTLS via `device-mtls`, the following resources MUST be duplicated into the service's namespace:
  - `Secret`: `device-ca-public` (containing the CA public cert).
  - `TLSOption`: `device-mtls` (referencing the local secret).
- **Silent Failures**: If an `IngressRoute` is missing from the Traefik dashboard despite being synced by ArgoCD, check the Traefik logs for namespace mismatch or missing resource errors.
