# A task from start to finish

The Python coordinator starts local CLI processes and exchanges text through standard input and output. The two clients use their own sign-in sessions. This workflow requires no MCP server or direct API key configuration.

## Follow one independent review

1. The coordinator validates the request, creates a private task record and chooses a small memory snapshot. A file lock permits one live task per checkout.
2. Codex proposes acceptance criteria. If a trusted SSH script was requested, the coordinator runs it and appends its bounded output to the evidence.
3. In parallel mode the coordinator starts two separate processes. Codex receives the plan. Claude receives the task and evidence. Neither receives the other draft during this step.
4. Codex compares both drafts. The coordinator then starts a new Claude review with the candidate and task evidence. Long intermediate texts may be clipped. The reviewer cannot inspect the original project files.
5. A structured verdict of `REVISE` sends the critique to Codex for a new draft. The default allows one revision. Set `--retries 0` to stop after the first review, or choose a value up to 3.
6. Codex summarizes the result and identifies outstanding disagreements. The coordinator checks the review verdict before writing eligible notes. The final wording is a separate, unreviewed generation.

The two judgments may share assumptions or training data. Compare the result with tests and source evidence, especially when both answers agree.

## Read the artifacts

| Relative path | Contents |
| --- | --- |
| `data/runs/<id>/results.json` | Stage responses, times, model IDs, reviewed candidate, verdict and summary when available |
| `data/monitor/<id>.json` | Dashboard projection with responses hidden by default |
| `data/memory/profile.json` | Optional user-supplied project guidance |
| `data/memory/journal.json` | User notes and eligible task handoffs |
| `data/remote.json` | Optional SSH host and path to an existing identity file |

Automatic memory retrieval can select notes by topic, prior run ID or a scope derived from the workspace or script path. Explicit `--memory-scope` takes priority. Use a different named scope per project. Each stage receives the same pre-run snapshot of up to 3,200 UTF-8 bytes. Stage proposals are short and filtered. A successful run may save no notes. The original client chat histories are never imported by the coordinator.

On a fresh installation, you can use the example profile as a starting point. Keep any existing profile intact.

```sh
mkdir -p -m 700 data/memory
test -e data/memory/profile.json || install -m 600 examples/memory-profile.json data/memory/profile.json
./team memory context --scope testing
```

## Interpret the result

| Exit code for a task | Meaning |
| --- | --- |
| 0 | Review passed, or solo execution finished without review |
| 1 | Configuration or execution failed |
| 2 | Review remains unresolved, an example check failed, or CLI argument parsing failed |
| 130 | An interrupt reached the command-line entry point |

Look at `status` and `review_verdict` together. Solo mode records `NOT_REVIEWED`. An exception during a run can also be recorded as an error. Audit a revision by comparing the stage outputs with the reviewed candidate. The dashboard's **Replay** button reads prior events without running any model again.

## Optional natural-language invocation

To invoke the workflow from another Codex project, adapt [the instruction snippet](../examples/agent-instructions.md) to an absolute path on your computer. Add it to the intended project's instructions only if you want that behavior. DualBody does not modify global agent settings.
