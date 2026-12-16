---
icon: lucide/crosshair
---

# GSPro data quality: calibration + internal cross-validation

Accuracy is the product. A launch monitor that shows a number the rig cannot
stand behind is worse than one that shows no number, so every field that
flows to the simulator is either **measured and verified**, **labeled and
estimated**, or **omitted** — never guessed.

This document covers the phases that make the difference between "the
hardware measures it" and "we can prove it":

1. **Phase 0 — calibration & setup hygiene**: the preconditions for trusting
   any session data.
2. **Phase 1 — internal sensor cross-validation**: proving the IWR6843 and
   the camera agree on the club quantities, which is the evidence gate for
   promoting experimental fields (spin axis, `ClubData.Path`,
   `ClubData.AngleOfAttack`) to simulator-bound measurements.
3. **The permanent-install loop**: with the rig installed in the garage and
   SkyTrak as the play source, every round of golf is also a data-collection
   session — how the logs flow, where they are stored, and how to review.

External accuracy (ball speed, spin, launch vs a commercial reference) is a
separate pipeline: see [SkyTrak / OpenSkyPlus
verification](skytrak-osp-verification.md). This document never replaces
it — two internal sensors agreeing is not the same as being right.

## Phase 0 — calibration & setup checklist

Run through this before any session whose data will be used for validation
or promotion. Every item has a documented procedure; nothing here is
optional, because a cross-check is only as meaningful as its worst
precondition.

- [ ] **OPS243-A rolling-buffer mode persisted to flash.** Firmware bug:
      HOST_INT mode changes at runtime. `uv run python
      scripts/hardware-test/test_rolling_buffer_persist.py --setup`,
      power-cycle, then `--test`. See `AGENTS.md`.
- [ ] **Sound trigger wiring.** SEN-14262 GATE → OPS243 HOST_INT at 3.3 V
      with the R17 resistor. See `docs/build/sound-trigger.md`.
- [ ] **IWR6843 calibration.** Tee slant range measured (LCMF-v1 refuses to
      run without it), azimuth offset and tilt verified. See
      [IWR6843 calibration](../iwr6843/calibration.md) and
      [verification](../iwr6843/verify.md).
- [ ] **Camera mount & lighting.** Capture quality gate (`analysis_eligible`)
      passing on test clips; exposure and lighting per the
      [OV9281 guide](../camera/README.md).
- [ ] **Clock sync.** The camera-capture match windows depend on sensor
      clocks agreeing. Run a short session and confirm the capture-match
      rate is high before interpreting any cross-check numbers.
- [ ] **Session discipline.** One normalized club per pairing window; the
      harness groups by normalized club and a mixed-club session dilutes
      per-club evidence.

## The permanent-install loop (garage rig, SkyTrak as play source)

The rig is installed permanently in the garage simulator: SkyTrak (via
OpenSkyPlus) feeds GSPro while you play, and OpenFlight runs alongside in
**learning mode** — capturing and logging every shot but never forwarding
to the simulator (no sim connector is configured, so nothing is sent and no
shot numbers are allocated). Every round is also a data-collection session.

### What runs where

| Machine | Role | Data it produces |
|---|---|---|
| **Pi (the rig)** | Capture + processing + local session log (the source of truth). NVMe strongly recommended: ~23 MB of camera archive per shot is real, sustained writing | `~/openflight_sessions/session_*.jsonl` |
| **Sim computer** | GSPro + OpenSkyPlus; SkyTrak is the play data source | `osp_shots.csv` (ShotLogFile) |
| **Dev machine (the agent)** | Pulls both logs into one calibration store and runs both harnesses | `~/openflight_calibration/` |

### Install-day additions (beyond the Phase 0 checklist)

- [ ] **Static address for the Pi.** Set a static IP or reserved DHCP lease,
      and verify it resolves from the dev machine (`ssh pi@<address>`).
      Export it as `OPENFLIGHT_PI_HOST` on the dev machine so collection
      needs no flags. mDNS hostnames are not enough — they did not resolve
      across this network.
- [ ] **NVMe boot verification** (if the hat is installed): flash the OS to
      the NVMe, pull the SD card, reboot, confirm it still boots.
- [ ] **Clocks.** Both machines NTP-synced. The SkyTrak harness reports the
      median pairing delta, which doubles as the clock-skew estimate — a
      large nonzero value means the clocks disagree, not that shots are
      mispaired.
- [ ] **Garage lighting check.** Play a few shots and confirm the camera
      quality gate passes (`analysis_eligible`, brightness stats in the
      capture summary). A dark garage fails the CV legs honestly, and the
      harness will refuse to promote on data the camera never saw.
- [ ] **Power.** The official 27 W supply — Pi 5 + NVMe + camera + radar
      peripherals is a real budget.

### Learning mode

OpenFlight needs no special flag: simply **do not configure a sim
connector**. The kiosk still shows shots, the session log still records
everything (including the experimental IWR/camera fields), and nothing is
forwarded to GSPro. SkyTrak remains the only data source the simulator
sees, so golf quality never depends on the learning rig.

### The calibration store

```
~/openflight_calibration/
  sessions/
    <epoch>/
      session_*.jsonl   collected from the Pi
      osp_shots.csv     collected from the sim computer
      manifest.json     what was collected, from where, sha256 per file
  reports/
    <epoch>/
      internal_report.json    cross-validation report
      skytrak_report.json     external verification report
      skytrak_pairs.json      paired shots (offset fitting input)
      summary.txt             combined plain-language summary
```

**The epoch is the unit of evidence.** Any physical change to the rig —
remount, recalibration, firmware update — starts a new epoch, and sessions
are never pooled across epochs (a bias fitted to pre-recalibration data
would poison every promotion). Default epoch name: the collection date;
name them descriptively when a change happens (`2027-01-remount`).

Raw logs are kept forever; reports are derived and regenerable.

### Collecting (after a round, or whenever)

```bash
uv run python scripts/analysis/collect_calibration_logs.py --osp /path/to/osp_shots.csv
```

Pulls uncollected session logs from the Pi (ssh, BatchMode, fails fast when
the rig is unreachable) and files the OSP CSV into today's epoch. Add
`--epoch NAME` for a descriptive name, `--list` to see what is available
and what is already collected. The USB-stick route works too:
`--local-dir /mnt/usb/openflight_sessions` collects from a local directory
instead of over ssh — the same path the tests use.

The OSP CSV lives on the Windows sim computer; copy it over (share, USB,
or however the network is set up) and pass it with `--osp`. Collection is
idempotent: re-running skips what is already in the epoch and replaces the
OSP entry (the CSV may have grown since the last collection).

### Reviewing (one command)

```bash
uv run python scripts/analysis/run_calibration_review.py
```

Finds the newest epoch, runs **both** harnesses over its session log, and
prints one combined summary: per-metric internal verdicts with per-club
promotion eligibility, the external SkyTrak verdict with the clock-skew
estimate, and an overall line. Without an OSP CSV it degrades gracefully to
internal-only and says so. Exit codes: 0 no violations, 1 any violation,
2 nothing to review.

The review never modifies collected raw data.

## Phase 1 — the internal cross-validation harness

The rig measures several club quantities twice:

| Quantity | IWR6843 leg (radar) | Camera leg |
|---|---|---|
| Club path | Doppler phase fit (`experimental_club_path_deg`) | Clubhead motion in the image plane, chained with IWR range evidence for depth (`experimental_fused_club_path_deg`) |
| Attack angle | Same fit (`experimental_attack_angle_deg`) | Same chain (`experimental_fused_attack_angle_deg`) |
| Horizontal launch | TX2 proxy (`iwr6843_horizontal_deg`) | Ball-flight track (`experimental_camera_horizontal_deg`) |
| Spin-axis direction | Derived: HLA − club path (the production spin-axis derivation) | Post-launch image-plane curvature proxy (`experimental_camera_spin_axis_direction`) |

All of these are already logged per shot in the session file. The harness
reads them back and measures whether the legs agree:

```bash
uv run python scripts/analysis/validate_internal_sensors.py \
    --session session_logs/session_A.jsonl [session_B.jsonl ...] \
    [--spin-axis-sign {1.0,-1.0}] [--json report.json] \
    [--export-pairs pairs.json]
```

Unlike the SkyTrak harness there is no cross-machine pairing: both sensors'
estimates for the same physical shot are merged onto the same Shot and
logged in one `shot_detected` entry, so the harness compares them directly.

Exit code: `0` when no metric violates a criterion (including "no data" and
"insufficient data"); `1` when any metric violates one; `2` for a missing
session file.

### Pre-registered acceptance criteria

These are **frozen constants in the script, not CLI flags** — the harness
must never be tunable into a pass. They were agreed on 2026-12-16, *before
any real paired data existed*, precisely so the bar cannot move after the
fact. Changing them requires a documented reason and a new decision.

- **n ≥ 30** paired shots **per club** before that club's field is
  promotable.
- Pooled **|median bias| ≤ 0.5°** and **RMSE ≤ 1.5°** for angle fields.
- **Direction agreement ≥ 95%** for the spin-axis proxy (shots with
  |IWR HLA − IWR path| < 0.5° are coin flips and are excluded from the
  statistic, counted as `excluded_straight`).
- **Confidence tiers must correlate with error**: the "high" tier's mean
  absolute error must be smaller than the "experimental" tier's. A tier
  that doesn't predict error is theater, and the metric fails on it.

### Reading the report

Each metric gets a verdict:

- **PASS** — pooled criteria met. Per-club eligibility is listed
  separately; a club promotes only when it has ≥ 30 pairs of its own.
- **INSUFFICIENT** — fewer than 30 pairs. Nothing can be concluded;
  promotion stays blocked. This is the normal state until you've had real
  bay sessions.
- **FAIL** — a criterion is violated. No club may promote; the estimator
  disagreement must be understood first (a systematic bias points at Phase
  2 offset fitting; a large RMSE points at the estimator or its quality
  gates).
- **NO DATA** — no shot had both legs. Usually a setup problem: check the
  Phase 0 checklist.

Two honesty features are printed with the report and are not optional
reading:

- The **chained-dependency caveat**: the camera club-path/attack-angle
  legs use IWR range evidence for depth, so those two legs are not fully
  independent. Agreement between them is *necessary, not sufficient*
  evidence — which is why external SkyTrak verification still governs
  absolute accuracy.
- The **logged-delta integrity audit**: the harness recomputes the
  camera−IWR horizontal delta and compares it with the value the live
  fusion logged. Mismatches are reported (never gating) and point at
  drift between the live path and the log.

The `--spin-axis-sign` flag exists for the first recorded session: if the
camera's image-space sign convention turns out inverted, the report shows
the inverted-convention agreement either way. The flag is a diagnostic —
the harness never auto-flips a convention.

### From agreement to promotion (Phase 2 preview)

Promotion is evidence-gated and reversible:

1. **Systematic bias** (per-club, consistent sign) → a fitted offset:
   a versioned constant plus a regression test built from the captured
   pairs (`--export-pairs` writes them).
2. **Spread** → a tolerance band; shots outside the band are *withheld*,
   never sent.
3. **Promotion** = flipping the experimental gate behind a config flag,
   with regression tests. Experimental fields stay logged for A/B and
   instant revert.

Nothing promotes on vibes. No evidence → no change.

### What this harness does NOT validate

- **Absolute accuracy** of any field — that's the SkyTrak pipeline's job.
  Internal agreement can be perfect while both legs are wrong.
- **Face angle / lie** — no sensor measures them; they stay omitted from
  simulator output by design.
- **Ball-flight carry/apex physics** — verified against the ballistics
  suite and the SkyTrak reference, not by sensor cross-check.

## See also

- [SkyTrak / OpenSkyPlus verification](skytrak-osp-verification.md) —
  external reference pipeline.
- [IWR6843 club path](../iwr6843/club-path.md) — the radar leg's design.
- [Camera & YOLO](camera-yolo.md) — the camera leg's experimental home.
- `docs/using/simulator/gspro.md` — what the simulator actually receives.