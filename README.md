# DualBody Agents

**Run one task through Codex and Claude Code, then inspect where they agreed, what they challenged, and what changed.**

DualBody is a local Python coordinator for two command-line agents. Codex plans, writes and revises. Claude can solve the same problem independently or challenge the draft before reviewing it. Each run leaves a timeline you can replay in a browser.

[Try the demo](#try-the-demo) · [Run a live task](#run-a-live-task) · [Configuration](docs/configuration.md) · [Privacy](SECURITY.md) · [How it works](docs/workflow.md)

## Try the demo

You need Python 3.10 or later on macOS or Linux. The offline demo needs no packages, accounts, SSH host or model calls.

```sh
git clone https://github.com/Monica0807/DualBody-Agents.git
cd DualBody-Agents
./team demo
```

Open [the local demo](http://127.0.0.1:8787/) and select **Replay**. Press Ctrl+C in the terminal to stop it. For a terminal-only preview, run `./team demo --json`.

**Should the longest batch run first?** The demo runs a deterministic scheduling simulation locally. At 12 GiB, longest-first scheduling takes 32 minutes and FIFO takes 25. A long job can block the queue while a worker sits idle. Follow the two independent answers to see why 17 minutes of blocking adds only 7 minutes to the finishing time. The agent responses and timestamps are scripted. You can [inspect the calculation](examples/queue_study.py) and [check it minute by minute](tests/test_queue_study.py).

## Choose a workflow

| Mode | Best for | Review path |
| --- | --- | --- |
| `duo` (default) | Everyday work | Codex drafts, Claude checks and Codex summarizes. |
| `parallel` | Independent calculations | Both agents answer before seeing the other draft. Codex compares them and Claude reviews the result. |
| `debate` | Testing assumptions | Claude challenges a draft. Codex responds and Claude reviews the revision. |
| `solo` | A single Codex pass | No Claude review or shared handoff. |

```mermaid
flowchart LR
    U[Task] --> P[Codex plan]
    P --> A[Codex draft]
    P -->|Parallel mode| B[Claude draft]
    A --> M[Codex comparison]
    B --> M
    M --> R{Claude review}
    R -->|Revise| C[Codex revision]
    C --> R
    R -->|Pass| F[Summary and eligible notes]
    R -->|Retries exhausted| D[Unresolved review]
```

## Run a live task

Install the official [Codex CLI](https://developers.openai.com/codex/cli/) and [Claude Code](https://code.claude.com/docs/en/overview). Sign in to each CLI with an account that supports your selected model. DualBody launches the CLIs as separate processes. Live runs send task material to the providers and consume your account limits. See [model selection](docs/configuration.md#select-models) if a pinned model is unavailable.

```sh
./team status
./team run --mode parallel --no-memory - <<'TASK'
Four identical workers process 19 batches. Each batch takes six minutes
and cannot be split. Find the earliest finish and count idle worker
slots in the last round. Give a bound and a schedule that attains it.
TASK
```

The answer is 30 minutes with one idle slot in the last round. Check what each agent used as evidence in the local report. Try `--mode debate` to test a proposed answer or `--claude-model fable` to select Fable for one run. The next run defaults to Opus.

### Watch the handoffs

Run `./team serve` in a second terminal and open [the live dashboard](http://127.0.0.1:8786/). You can start it before or after a task. The desktop dashboard shows the latest 24 runs, recorded model IDs, verdicts and available subscription windows. Use `--show-details` on a non-sensitive task to make stage responses visible on the desktop dashboard.

- **Memory** selects short, scoped notes and saves eligible handoffs after a passing review. Use `--no-memory` to skip shared memory. Full local reports still exist.
- **Files** stay outside the task by default. For a local project, use `--workspace` with `duo` or `solo`. Add `--write` only for authorized edits. The review step does not roll back changes.
- **Optional SSH** runs one trusted script on a host you configure. The bundled [example](docs/configuration.md#use-an-ssh-worker) checks the remote schedule against a local calculation.
- **Optional phone view** on macOS pairs a browser on the same trusted Wi-Fi for a limited time. It hides titles and responses. [Review the network boundaries](SECURITY.md) before enabling it.

A `PASS` applies to the candidate Claude reviewed. Codex writes the final summary afterward. For high-impact work, check the evidence and the summary yourself.

## Development

```sh
python3 -B -m unittest discover -s tests
```

Tests use local fixtures, mock model calls and loopback connections. See [Contributing](CONTRIBUTING.md) for the verification checklist.

## Acknowledgments and license

DualBody adapts parts of [AFangTeam/TriBody-Agents](https://github.com/AFangTeam/TriBody-Agents), including its approach to role-based coordination. This independent two-agent version uses Codex and Claude Code. It retains the upstream copyright and [MIT license](LICENSE). The project is independent of OpenAI and Anthropic.
