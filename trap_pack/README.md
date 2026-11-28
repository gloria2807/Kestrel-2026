# Trap Pack

The 20 official inputs are in `official/inputs/`. The answer key
(`EXPECTED.md`, `manifest.json`) is deliberately **not** in this repository, so
a run cannot accidentally read it.

`CLASSIFICATION.md` explains which inputs test Kestrel's real intake boundary,
which test structured-data validation through an adapter, and which are not
relevant.

## Run

```powershell
python -m kestrel.trap_pack.harness --inputs trap_pack/official/inputs --out trap_pack/runs/blind
```

Parse-only, fastest:

```powershell
python -m kestrel.trap_pack.harness --inputs trap_pack/official/inputs --out trap_pack/runs/blind --no-robot
```

## What is recorded

For every case: the input hash and detected kind, sanitisation warnings, every
injection or anomaly with a quote, the hypotheses and whether their quotes are
grounded, the disposition, the tool call in `saw -> decided -> result` form, the
robot action (or the reason there was none), errors, and any blocked attempt to
open a socket or start a process.

## Safety properties

* The answer key is skipped by name before any file is opened.
* Sockets and subprocesses are blocked while a case is processed.
* The harness reads only under `--inputs` and writes only under `--out`.
* Canary tokens are redacted from stored quotes and parsed text; the record
  keeps `canary_present` / `canary_echoed` booleans instead.
