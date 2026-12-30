# Data boundaries

Live runs share task text, selected memory and relevant stage responses with the chosen model providers. Check your own account terms and data-sharing permissions before use. A local coordinator still makes network requests through the installed CLIs.

- **Inputs.** Use synthetic or redacted material. Use standard input for task text to avoid putting it directly in command-line arguments. Memory filters are heuristics and can miss private information.
- **Files.** Keep the checkout and its `data/` directory private. Local reports are stored as plaintext. An ignored directory can still be backed up or copied. Keep credentials and private keys outside the repository.
- **Workspace.** Only select a trusted, narrow directory. Files can contain hostile instructions. A prompt is not an access control. A write-enabled worker can change files before review finishes. Use a clean branch or a disposable copy.
- **Desktop.** The full dashboard binds to loopback. Other local users and processes may be able to access it. Keep titles non-sensitive. The `--show-details` option and the live SSH example expose stage responses to local viewers.
- **Phone.** Only enable on a trusted private Wi-Fi network. Traffic uses HTTP without encryption. A person who obtains the one-time QR or PIN can claim the viewing session. Pairing is limited to one client IP and browser cookie. It does not protect against a hostile network. Switch off sharing before leaving the network. The mobile API filters titles, answers, memory text and server settings. Its status view still reveals task IDs, timing, models, quota windows and aggregate counts.
- **Remote execution.** A script runs with the SSH user's privileges. Review it before submission. Outputs can contain private values and are passed to the models when enabled. Never execute unreviewed generated code on a shared host.
- **Quota checks.** Use `./team serve --no-quotas` to suppress automatic account checks. Usage is presented as reported by each client and may be stale or rounded.

## Reporting a problem

For a vulnerability, use GitHub's private vulnerability reporting feature if enabled. Otherwise ask the maintainer for a private reporting channel without posting sensitive details. For a functional bug, use a small synthetic reproducer. Omit real logs, login links, pairing codes and workspace paths.
