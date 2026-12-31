# Identity and access checks

## Authentik

The [pinned chart values](../manifests/authentik/authentik-values.yaml)
use PostgreSQL for application state and caching. The chart injects the
existing Secret through the environment, so use `global.env` for remaining
non-secret settings. Traefik owns ingress. Keep the identity provider's
own login route outside its forward-auth chain to avoid a redirect loop.
Vaultwarden retains its own authentication for native clients and recovery.

Before changing login, verify a separate native administrator session and
a current database backup. Keep the session open until a fresh browser
passes authorized and denied login checks. Export blueprints with the
worker's `ak export_blueprint` facility only to protected private storage.
Verify the export parses and contains entries. Historical blueprint snapshots
are reference material, not a current database backup.

## OIDC and proxy authentication

For Grafana, Gitea and Argo CD, check the provider, exact callback URI,
issuer and groups claim against the corresponding Ansible role. Use a
separate provider and credentials per application. Check a permitted account,
a restricted account and native recovery before closing the original session.
If access fails, restore the previous provider settings and matching role
configuration rather than disabling authentication globally.

For proxy-protected routes check the [shared middleware](../manifests/traefik/forward-auth-middleware.yaml)
and the actual IngressRoute matchers. An unauthenticated request to a
protected UI must challenge or redirect. Verify an authorized session can
load the UI, and check that internal scrapes and expected API clients
still work. Keep outpost traffic on the internal service address.

When Argo CD shows a healthy route but Traefik omits it, check the controller
logs for missing references. For device mTLS, keep the TLSOption and public
CA Secret in the route's namespace. Check the client certificate separately
from the application login.
