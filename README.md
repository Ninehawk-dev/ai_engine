# ai_engine

The copy-detection pattern (CDP) engine. It makes the printed pattern and codes for a label,
reads them back from a phone photo, and scores the photo against the original pattern.

It has no server, no database and no keys of its own. The `backend` repo installs it as a
package and gives it what it needs at startup.

## Layout

| Folder | What it is |
|---|---|
| `algorithm/` | The engine modules. `cdp_engine.py` (pattern generation, DataMatrix seed codes, alignment, the four scoring tests, verdict), `matrix_core.py`, `matrix_code.py`, `matrix_label.py`, `matrix_reader.py` (colour-matrix labels, format NH-C1), `calibration.py` (fits a decision rule from labelled scans), `seam_band.py` (seal band), `cdp_analytics.py` (plots and PDF report), `dm_color_config.py`. |
| `tests/` | Tests that need only the engine. Tests of the engine working inside the server are in the `backend` repo. |
| `research/notes/` | Research write-ups and test reports. |
| `research/experiments/` | Diagnostic and batch-test scripts. Not part of the package. |
| `research/architecture/` | The research report and notes behind the system architecture. |
| `docs/ENGINE_FLOW.md` | How the engine works: features, how a label is made, and each step of a photo check. |
| `docs/colour-matrix-flow.html` | Open in a browser: the colour-matrix steps run live, with a demo key and a simulated photo. |
| `docs/ENGINE_MAP.md` | An older map of the first version of the engine code, kept for history. |

## Install and test

Python 3.10 or newer (the server image runs 3.11).

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                 # installs the engine in editable mode, plus pytest
pytest
```

The modules are imported by plain name: `import cdp_engine`, `import matrix_code`, and so on.

Real DataMatrix codes need the native `libdmtx` library (`libdmtx0t64` on Debian). Without it,
classic DataMatrix print files can't be built or checked on that machine.

## What the caller must provide

The engine never opens a database or reads a key store. Before checking a label, set these on
`cdp_engine`:

| Name | What it is |
|---|---|
| `PATTERN_LOOKUP` | Function: seed or label ID → the pattern's record, or `None`. Required: the default raises an error. |
| `MATRIX_KEY_LOOKUP` | Function: key version → key bytes, or `None`. Needed for colour-matrix labels. |
| `MATRIX_SEED_CHECK` | Function: (pattern record, 32-byte seed) → `True` when the record's stored seed hash matches. Optional. |

One environment variable is read by the engine itself: `CDP_FEISTEL_KEY` (16 hex characters).
Changing it makes every classic label already printed unreadable.

## Releasing a version

The server pins the engine to a tag, so a change here reaches the server only when a new
version is released and the server's pin is updated.

1. Change `version` in `pyproject.toml`. If pattern generation or reading changed, also change
   `ENGINE_VERSION` in `algorithm/cdp_engine.py`: it is stored on every new code.
2. Commit, then tag the commit `v<version>` (for example `v0.1.1`) and push the tag.
3. In the `backend` repo, change the tag in the `ai-engine` line of `requirements.txt`, run its
   tests, and deploy.

## Research scripts

Run them from anywhere, for example `python research/experiments/batch_test_runner.py`. They add
`algorithm/` to their own path. Those that read the database also need the server code: set
`BACKEND_DIR` to a checkout of the `backend` repo.
