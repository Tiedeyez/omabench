"""Optional host integrations.

Nothing here is required to run Omabench. Each module detects whether its host
capability is present and no-ops (with a clear message) when it isn't, so the
core stays a clean standalone product.

- omarchy: wear the live theme, and draw Omarchy's own icon as the brand mark.
- tailscale: expose the local server on your tailnet via `tailscale serve`.
- service: a systemd --user unit so it keeps running.
"""
