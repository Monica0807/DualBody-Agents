# Contributing

Start with `./team demo` to see the workflow. Keep examples deterministic, replace provider calls with mocks in tests, and explain any changes to a data boundary.

Before opening a pull request, run the following checks in a clean checkout.

```sh
python3 -B -m unittest discover -s tests
./team demo --json
git diff --check
```

For dashboard changes, test replay on desktop and at a narrow viewport. Verify that ordinary task responses remain hidden until explicitly enabled. For a change to memory, cover a failed review and confirm that it cannot publish a handoff. The optional QR feature can be tested with Segno installed in a virtual environment.

Describe the user-visible behavior, verification performed and any limitations. Never attach live task logs, private prompts, credentials or screenshots containing pairing codes.
