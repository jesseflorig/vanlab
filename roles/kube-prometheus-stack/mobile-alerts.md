# K3s mobile notifications

The two mobile files are opt-in fixtures. The ordinary monitoring role applies only the memory rules. The operator scopes AlertmanagerConfig routes to their namespace, so the three rules carry the monitoring namespace label.

1. Connect the Companion app and verify the intended notify.mobile_app service in Home Assistant.
2. Generate a random webhook ID in memory. Substitute it and the selected service in files/k3s-mobile-automation.yaml. Install the automation through the authenticated Home Assistant API. Keep local-only POST enabled and verify the cluster source is local.
3. Store the matching internal Home Assistant webhook URL in the url key of the vanlab-k3s-webhook Secret in monitoring. Never commit the URL or print the rendered automation.
4. Apply files/k3s-memory.yaml and files/k3s-mobile-route.yaml. Verify the generated receiver and both routes. Keep the existing default receiver for unmatched alerts.
5. Send a short-lived VanlabMobileTest with namespace monitoring, severity critical, and a clearly marked test summary. Confirm receipt and recovery on the phone. Check webhook success and failure counters separately. HTTP acceptance alone does not prove push delivery.
6. To disable only this route, remove the vanlab-k3s-mobile AlertmanagerConfig after approval. Leave memory detection enabled.
