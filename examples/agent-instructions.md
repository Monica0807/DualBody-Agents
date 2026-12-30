# Optional DualBody routing

Replace `/absolute/path/to/DualBody-Agents` with your installation directory before using this snippet.

When I explicitly ask to “run DualBody” on a concrete task, call the launcher below. Ignore quoted examples, usage questions and internal messages that start with “Internal DualBody step”. Do not start a nested run. When a job is already running, wait for it.

```sh
DB="/absolute/path/to/DualBody-Agents/team"
"$DB" run --mode duo - <<'TASK'
Replace this line with the minimum approved task text.
TASK
```

Choose `parallel` for independent answers or `debate` for a critique. The default Claude model is Opus. Include `--claude-model fable` only when I request Fable for this task. Send only material I have approved for both model providers. Never include credentials, a whole conversation, or a private project by default. Check the task ID, actual model names and verdict before reporting completion. Report any failure directly.
