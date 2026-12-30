# Configuration

Use Python 3.10+ on macOS or Linux. Run commands in the repository root or call the absolute path to `team`. The launcher uses `.venv/bin/python` when present and otherwise uses `python3` on the current PATH. It sets a private file creation mask. An unpacked archive without executable permissions also works with `sh team demo`.

## Select models

The default pair is GPT-6.3 Astra with Opus 5.6. Use `./team run --claude-model fable 'Your question'` to select Fable 5.2 for the Claude steps of a single run. Availability depends on client version and account access.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `DUALBODY_CODEX_BIN` | `codex` | Codex executable |
| `DUALBODY_CLAUDE_BIN` | `claude` | Claude Code executable |
| `DUALBODY_CODEX_MODEL` | `gpt-6.3-astra` | Codex model ID |
| `DUALBODY_OPUS_MODEL` | `claude-opus-5-6` | Default Claude model ID |
| `DUALBODY_FABLE_MODEL` | `claude-fable-5-2` | Opt-in Claude model ID |

Use the exact model IDs reported by your CLIs. An alias can resolve to a different ID. DualBody stops if the requested model cannot be verified. The launcher does not read a .env file. Use your shell to set overrides before starting the program.

`./team status` checks CLI sign-in and the optional SSH connection. A successful sign-in does not guarantee that every model is available. A missing account usage window is displayed as unavailable. A model-specific window may count toward the same overall limit. Never add those percentages together.

## Use memory

```sh
./team memory status
./team memory remember --scope release 'Report elapsed times in seconds.'
./team memory context --scope release
./team run --memory-scope release 'Compare the elapsed times of 1 minute and 95 seconds.'
./team memory history --scope release
```

Use `./team memory forget ID` to remove a note or handoff from future prompts. This leaves the original private report in place. To continue a run, include its actual task ID in the next prompt. For reliable separation between projects, name each scope explicitly.

## Inspect a workspace

```sh
./team run --workspace /path/to/a/project-copy --no-memory - <<'TASK'
Review the error handling in the import command. Cite the relevant files.
TASK
```

By default the Codex worker receives a read-only sandbox. Add `--write` to allow edits. The CLI and operating system determine sandbox enforcement. Keep secrets outside the selected project and work on a disposable copy when possible. Claude reviews text supplied by the coordinator. It has no direct access to that project.

## Use an SSH worker

SSH is optional. Select a host you control with Python 3 installed. Install Rscript there if you plan to run R. Verify the server's host key independently and configure working key-based login in advance. Create the configuration locally.

```sh
mkdir -p data
chmod 700 data
cp examples/remote.example.json data/remote.json
chmod 600 data/remote.json
```

Replace every placeholder in `data/remote.json`. Set `expected_hostname` to the lower-case first component of the machine's hostname. Run `./team status` to verify the host and two short calculations. The example below performs real SSH work and calls both models.

```sh
./team example --mode parallel
```

For a custom job, inspect the full script and make sure its output is suitable for both providers.

```sh
./team run --remote-script ./examples/queue_study.py --share-output \
  'Explain why memory pressure changes the finish time.'
```

The helper transfers a single UTF-8 Python or R source file of up to 256 KiB. It runs under the remote account with a default timeout of 60 seconds. The coordinator stops when standard output is empty or exceeds 4 KiB. A temporary working directory does not restrict the script's access to the rest of the remote machine.

## Use the dashboard

`./team serve` serves the desktop dashboard on loopback port 8786. Pass `--port 8890` to choose a different port. Use `--no-quotas` to disable provider usage checks when starting a new server. A live page requests fresh data approximately every five minutes while it is open. The desktop refresh button is rate limited. The underlying CLIs report percentages and reset times where available. They do not provide an exact number of tokens left in a subscription.

`./team dashboard` starts or reuses a background server. The PID and port are in `data/server.json` for a server it starts. For control over server lifetime, use the foreground command and stop it with Ctrl+C. The offline demo has a separate port, 8787, and reads no live state.

### Pair a phone on macOS

On a trusted private Wi-Fi network, choose **Pair phone** on the live dashboard. Enable the view and open the displayed address in the phone browser. Enter the eight-digit code. Pairing expires after ten minutes, and the resulting session lasts up to twelve hours. Pairing again revokes the previous session. Turn off sharing before changing networks.

To enable local QR generation, install the optional dependency in a virtual environment before starting the server.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./team serve
```

The phone endpoint uses unencrypted HTTP on the Mac's private Wi-Fi address, port 8767. Do not forward this port or use it on untrusted networks.
