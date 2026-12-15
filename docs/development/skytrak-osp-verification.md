# SkyTrak / OpenSkyPlus verification

OpenFlight's radar measures ball speed, club speed and spin. The SkyTrak
photometric system (forwarded by the [OpenSkyPlus](https://github.com/OpenSkyPlus/OpenSkyPlus)
fork's `ShotLogFile`) independently measures the same quantities. Running
both devices on the same swings and pairing the two logs gives a real field
comparison — the verification step a saved TrackMan fixture cannot cover.

The harness lives in `scripts/analysis/`:

- `skytrak_osp_source.py` — loads the OpenSkyPlus CSV into the canonical
  shot schema (measured columns only).
- `validate_skytrak_osp.py` — pairs the two logs and reports per-metric
  agreement with tolerances, plus an exit code for automation.

## What it validates — and what it does not

| Metric | SkyTrak reference | Validated |
| --- | --- | --- |
| Ball speed | `ball_mph` | yes |
| Club head speed | `head_mph` | yes |
| Vertical launch (VLA) | `vla` | yes |
| Horizontal launch (HLA) | `hla` | yes |
| Total spin | `total_spin` | yes |
| Spin-axis direction | `spin_axis` sign | experimental, never gates |

**Not validated:**

- **Club path, face-to-target, attack angle.** The SkyTrak side has no
  trusted reference for these (the CSV's `loft`, `lie`, `face_to_target`,
  `path`, `vert_impact` columns are GSPro4OSP *estimates* from constants —
  approximations of the very quantities OpenFlight measures independently,
  so comparing against them would be circular). The loader drops them.
- **Carry / total distance.** Not in the CSV; comparing two ballistic
  models would not compare two measurements.

## Setup

1. **Enable the shot log on the GSPro machine.** The OpenSkyPlus fork's
   `ShotLogFile` setting is disabled by default; point it at a writable
   path (e.g. `C:\GSPro\osp_shots.csv`). Every forwarded shot is then
   appended as one CSV row.
2. **Sync the clocks.** Pairing is nearest-in-time; both machines' clocks
   should agree to within a few seconds (NTP is enough). The report's
   `median_delta_s` is the clock-skew estimate — a large nonzero median
   means the clocks disagree, not that the shots are mispaired.
3. **Select the same club on both sides.** Pairing requires matching
   normalized clubs (GSPro codes like `dr` map to `driver`); an unattributed
   shot is never paired.

## Running a verification session

Hit 20–30 shots per club with both devices live: the SkyTrak/GSPro machine
logging to the CSV, and OpenFlight logging the same swings to its session
file. One club per stretch keeps the pairing unambiguous.

## Collecting the files

- The CSV from the GSPro machine (`osp_shots.csv`).
- The session log from the Pi: `~/openflight_sessions/session_*.jsonl`.

Copy both to any machine with the repository checkout.

## Running the harness

**One command, no arguments** (recommended): `run_verification.py` finds the
newest session and the shot CSV on its own, runs the comparison, and writes
the report and paired-shots export next to the session.

```bash
uv run python scripts/analysis/run_verification.py
```

It looks for the session in `$OPENFLIGHT_SESSIONS` (default
`~/openflight_sessions`), newest `session_*.jsonl` first, and the CSV named
`osp_shots.csv` next to that session, in `~/openflight_sessions`, or in the
current directory. Exit code is 0 on pass / no-data, 1 on any violation, 2 if
the inputs cannot be found.

**Explicit paths** — the underlying harness, when you want to control every
input:

```bash
uv run python scripts/analysis/validate_skytrak_osp.py \
    --session session_logs/session_X.jsonl \
    --osp osp_shots.csv \
    --json report.json \
    --export-pairs pairs.json
```

Useful options: `--window-s` (pairing window, default 5 s), per-metric
tolerances (`--ball-tol`, `--club-tol`, `--vla-tol`, `--hla-tol`,
`--spin-tol`), `--club-map` (JSON club-code overrides), `--spin-axis-sign`
(see below).

## Reading the report

- **Pairing** — how many shots paired, and the median time delta (clock
  skew). If `paired` is far below the number of swings, check the club
  selection and the clocks first.
- **Per metric** — `n`, RMSE, MAE, bias, and the violation list. Bias is
  OpenFlight minus SkyTrak: a consistent nonzero bias is a systematic
  offset worth calibrating; spread around zero is measurement variance.
- **Spin-axis direction (experimental)** — OpenFlight's curvature proxy
  (`left`/`right`) against the SkyTrak spin-axis sign. On the first
  session, confirm the sign convention: if the agreement rate is near
  zero with many comparisons, rerun with `--spin-axis-sign -1`. This
  section never affects the verdict.

The default tolerances are first-session placeholders, not field-validated
numbers. Calibrate them from the observed distributions once you have real
paired data: systematic bias becomes a fitted offset, variance sets the
tolerance, and outliers get rejected rather than averaged away. Re-run the
comparison after any hardware, lighting or ball-lot change — a comparison
is a snapshot, not a permanent truth.

## From pairs to calibration

`--export-pairs` writes every paired shot (both sides, plus OpenFlight's
spin-axis status/direction/curvature and the SkyTrak's axis/back/side
spin) as JSON. That file is the input for the spin-axis degree calibration
(curvature ↔ axis fit) and for fitting the tolerance set above. Each
calibration change should ship as a versioned constant plus a regression
test built from the captured pairs.