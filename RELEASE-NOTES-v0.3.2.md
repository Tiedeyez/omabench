# Omabench 0.3.2

"It could not check" is no longer reported as "it is fine". From the Omarchy
marketplace's second review, plus the same mistake found elsewhere by reading.

- **`omabench tailscale off`** treated a missing `tailscale` CLI or a failed
  `tailscale serve status` as "no routes", so it could say a route was absent
  or removed without having verified either. An unreadable status is now an
  error: nothing is changed, and success is reported only when the status was
  read and the route is not in it.
- **`omabench tailscale serve`** reports success only when the Serve status
  shows the route serving the right target.
- **`omabench service uninstall`** printed "service removed" whatever happened.
  It now reports each failure and exits non-zero; `service install` reports a
  failed `daemon-reload` or `enable`. Neither touches an `omabench.service`
  unit file that Omabench did not write.
- Every `tailscale` and `systemctl` call has a timeout.

Nothing else changed. The database is untouched.
