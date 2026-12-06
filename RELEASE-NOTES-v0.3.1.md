# Omabench 0.3.1

Two fixes from the Omarchy marketplace's review of 0.3.0.

- **`omabench tailscale off` could remove unrelated Tailscale routes.** If
  removing the Omabench path failed, it fell back to `tailscale serve reset`,
  which clears every Serve route on the machine, and reported success either
  way. It now touches only its own path, never resets, exits non-zero with the
  reason when the path cannot be removed, and reports success only once the
  mount is confirmed gone. If you ran `tailscale off` on 0.3.0 and other
  Serve routes disappeared, this was why; re-create them with `tailscale serve`.
- The manifest description is within the marketplace's 500-character limit and
  says plainly that connecting coding agents is a one-time step you run
  yourself (`omabench skill install`).

Nothing else changed. The database is untouched.
