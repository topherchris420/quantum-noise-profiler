<h1 align="center">Quantum Noise Profiler</h1>

<p align="center"><strong>Every warning needs evidence.</strong></p>

<p align="center">An open research instrument for tracking qubit noise, inspecting uncertainty,<br>
and knowing when the data cannot support an answer.</p>

<p align="center">
  <a href="#explore-the-real-hardware-data"><strong>Explore the evidence (no install)</strong></a> ·
  <a href="#install-the-v030-release">Install v0.3.0</a> ·
  <a href="#use-the-monitor">Use the Python API</a> ·
  <a href="#what-the-evidence-says">Results and limits</a> ·
  <a href="#reproduce-and-verify">Reproduce</a>
</p>

Quantum Noise Profiler (`qnp`) separates vendor calibration records, estimates
from ordinary workloads, and dedicated measurements. Its monitoring engine
reports the evidence behind each warning. Its offline explorer lets you inspect
the first physical-QPU experiment, down to the recorded shot counts.

> **v0.3 research prototype · hardware warning accuracy is not established.**
> The simulation study passed 40/40 preregistered criteria. The first real-device
> pilot challenged the constant-rate assumption in 6/10 readout series.
> Both findings are part of the result.

<p align="center">
  <a href="#explore-the-real-hardware-data"><img src="docs/assets/evidence-explorer.png" alt="The offline evidence explorer showing the recorded IBM Fez pilot, selectable qubits, readout traces and original assumption checks" width="1000"></a><br>
  <sub>The recorded IBM Fez pilot in the offline explorer. Historical warnings are not ground-truth labels.</sub>
</p>

## Explore the real hardware data

**Start here, with no installation.** Open the
[generated HTML snapshot from the v0.3.0 tag](https://github.com/topherchris420/quantum-noise-profiler/blob/v0.3.0/docs/evidence-explorer.html),
choose **Download raw file**, then open the saved HTML in your browser.
GitHub’s file viewer shows source rather than running the report. The downloaded
file is self-contained and works offline; no Python, IBM account, API key, quantum
SDK or server is needed.

Under **Signals**, choose qubit 108 and **Prepared 1 → measured 0** to inspect
the recorded excursion, including its recovery and the underlying counts.
The historical warnings are not ground-truth labels for hardware degradation.

**v0.3.0 limitation:** The Direction menu omits “Prepared 0 → measured 1” as a separate choice. Choose **Both** to see that trace alongside the other direction. Table links select the qubit but not the requested direction; check Direction after following one.

The explorer lets you:

- **Inspect a qubit:** compare both readout directions, step through 12 recorded
  batches, and see the underlying errors and shots. A shared vertical scale
  makes comparisons between qubits honest.
- **Interpret a warning:** locate recorded alerts without treating them as
  verified hardware failures. Historical vendor values are optional references.
- **See where the model abstained:** inspect every T1 fit, conditional interval,
  withheld estimate and reason code.
- **Audit the evidence:** review the original assumption checks, expand every
  simulation criterion, and export the plotted traces as CSV or the evidence
  bundle as JSON.

Before rendering, the exporter checks the displayed run entries and raw files
against `MANIFEST.sha256`, then reproduces probe rates and homogeneity statistics
from raw counts. It refuses missing or mismatched evidence and excludes fake,
rehearsal and smoke runs from hardware results. T1, alert and simulation summaries
are shown as recorded; the separate verifier recomputes those too.

## Install the v0.3.0 release

**Optional:** the explorer above does not require an installation. For the
Python API and the synthetic demo, use the
[December 25, 2026 research pre-release](https://github.com/topherchris420/quantum-noise-profiler/releases/tag/v0.3.0).
CI tested Python 3.10–3.13 on Linux, Windows and macOS (package metadata requires
Python 3.10 or newer). The core dependencies are NumPy ≥ 1.24 and SciPy ≥ 1.11;
quantum-provider SDKs are optional.

Download all three release assets into the same new directory:

- [Wheel (recommended)](https://github.com/topherchris420/quantum-noise-profiler/releases/download/v0.3.0/quantum_noise_profiler-0.3.0-py3-none-any.whl)
- [Source distribution](https://github.com/topherchris420/quantum-noise-profiler/releases/download/v0.3.0/quantum_noise_profiler-0.3.0.tar.gz)
- [SHA256SUMS.txt](https://github.com/topherchris420/quantum-noise-profiler/releases/download/v0.3.0/SHA256SUMS.txt)

The wheel contains the Python package and report template; the source
distribution contains the package source and tests. Neither contains the
recorded research dataset or the generated, populated evidence explorer.
Use the tagged HTML above for inspection, or the full tagged repository for
regeneration.

### 1. Verify the downloads before installing

Run the commands from the directory containing the three files. The checksum
manifest's own SHA-256 is taken from the release asset digest. Stop if a
digest differs or any file is missing.

**Windows (PowerShell)**

```powershell
$expectedManifest = 'e52e80e8376893dd6cb351c9fe3b165e299ce183313df1c78debcf45ea7eda7d'
if ((Get-FileHash -LiteralPath SHA256SUMS.txt -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expectedManifest) {
    throw 'Checksum manifest mismatch'
}
Get-Content -LiteralPath SHA256SUMS.txt -ErrorAction Stop | ForEach-Object {
    $expected, $name = $_ -split '\s+', 2
    if ((Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) {
        throw "Checksum mismatch: $name"
    }
    Write-Output "Verified: $name"
}
```

**POSIX shell (Linux / macOS)**

```sh
expected=e52e80e8376893dd6cb351c9fe3b165e299ce183313df1c78debcf45ea7eda7d
if command -v sha256sum >/dev/null 2>&1; then
    printf '%s  SHA256SUMS.txt\n' "$expected" | sha256sum -c - &&
        sha256sum -c SHA256SUMS.txt
else
    printf '%s  SHA256SUMS.txt\n' "$expected" | shasum -a 256 -c - &&
        shasum -a 256 -c SHA256SUMS.txt
fi
```

Both package archives must report success. These checks verify byte equality
with the recorded release, not independent publisher authentication or scientific
validity.

### 2. Install the verified wheel in an isolated environment

**Windows (PowerShell)**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\quantum_noise_profiler-0.3.0-py3-none-any.whl
.\.venv\Scripts\python.exe -m qnp --version
.\.venv\Scripts\python.exe -m qnp demo
```

**POSIX shell (Linux / macOS)**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ./quantum_noise_profiler-0.3.0-py3-none-any.whl
.venv/bin/python -m qnp --version
.venv/bin/python -m qnp demo
```

Use a Python interpreter in the tested range (the Windows example uses 3.12;
substitute another installed, tested version if needed). The commands call the virtual
environment's own interpreter, so activation and system-wide installation are
unnecessary. Dependency installation may need network access to your configured
package index (or a locally prepared dependency cache). To build instead from
the verified source distribution, substitute
`quantum_noise_profiler-0.3.0.tar.gz` for the wheel filename; this also requires
the build dependencies declared by the package.

The version command should print `qnp 0.3.0`. **The demo is synthetic:** it
prints strict JSON with `"evidence_kind": "synthetic_demonstration"` using
deterministic invented counts. It is not a device measurement, a validation
experiment, or evidence of hardware warning accuracy. No provider account,
quantum SDK or hardware job is needed.

### 3. Optional: regenerate the recorded evidence explorer

Unlike the two distribution assets, the [full v0.3.0 tagged repository](https://github.com/topherchris420/quantum-noise-profiler/tree/v0.3.0)
includes the recorded results. For example, clone the exact tag
(`git clone --branch v0.3.0 --depth 1 https://github.com/topherchris420/quantum-noise-profiler.git`),
then run from inside that checkout using the installed `qnp` environment
(activate it or substitute its absolute Python path):

```sh
python -m qnp report --results-dir results --output qnp-evidence.html
```

Open the HTML locally. Reports never overwrite `results/`; use `--force` only
to replace an existing HTML export.
[Explorer guide and verification scope →](docs/EVIDENCE_EXPLORER.md)

## What the evidence says

### A physical device challenged the model

**IBM `ibm_fez` · October 13–14, 2026 UTC · 5 qubits · 14 jobs · 296,000 shots.**
Experiment P was a preregistered two-hour assumption check, not a test of whether
alerts predict real hardware failures.

| Registered check | Recorded result | Interpretation |
|---|---|---|
| **P.C1:** a constant binomial error rate across 12 probe batches | 6/10 series reject; criterion failed | The constant-rate model did not describe these series adequately |
| **P.C2:** interleaved references detect readout drift within T1 sweeps | 0/10 sweeps reject; criterion passed | No within-job drift detected by this check; stability is not proved |
| T1 model checks | 7 estimates reported; 3 withheld | A number is withheld when coverage or fit diagnostics cannot support it |
| Recorded drift alerts | Five, on qubit 108 | Their true/false status is unknown without independent reference data |

On qubit 108, `p(0|1)` rose from about 1% to nearly 3%, then partially recovered.
The explorer makes that excursion visible without assigning it an unverified
physical cause. Batch independence, generality across devices, and operational
value on hardware remain untested.

[Hardware addendum](docs/report/HARDWARE_ADDENDUM.md) · [Complete v0.3 results](results/V03_SUMMARY.md) · [Proposed independent follow-up](experiments/P04_FOLLOWUP_PLAN.md)

### Two simulation studies, including their failures

| Study | Result | What it establishes |
|---|---|---|
| **v0.3 follow-up** | 40/40 preregistered criteria passed | Improvements under the specified simulated conditions |
| **v0.2 study** | 53/62 preregistered checks passed | Useful improvements and explicit remaining failure modes |
| **Physical pilot** | P.C1 failed; P.C2 passed | Evidence about assumptions on one device over two hours |

Selected v0.3 simulation results:

| Question | v0.2 design | v0.3 design |
|---|---:|---:|
| Runs with a false alert after adding a 2 µs idle to an unchanged device | 1.00 | 0.02 |
| Runs with a false alert after adding two-qubit gates | 0.43 | 0.05 |
| T1 reported confidently wrong under slow readout drift (D11 conditions) | 0.255 | 0.005 |
| T1 reported confidently wrong under linear readout drift of ±1.5% | 0.370 | 0.000 |

The false-alert rows use the **empirically calibrated** configuration, with 100
simulated runs per scenario. T1 rows use 200 fits per scenario and design.
These are observed simulation outcomes, not hardware guarantees.

In the closed-loop simulation, warnings plus daily calibration reduced jobs
run above 5% readout error from 13–20% to at most 0.31%. This uses illustrative
degradation rates and assumes recalibration on demand. Warnings did not
consistently reduce calibration overhead, and a calibrated CUSUM baseline
performed comparably. Cloud-user interventions such as remapping qubits have
not been validated.

![Simulation: failed jobs against calibrations per qubit-day](paper/figures/fig10_operational_frontier.png)

<details>
<summary>Earlier results and unresolved limitations</summary>

The v0.2 anytime-valid configuration raised an alert in at most 1% of stable
sessions across five simulated conditions. That is an observed rate, **not a
universal 1% guarantee**. The declared session budget is `alpha_session = 0.10`,
and each channel has its own null assumptions.

The 253-minute median warning lead came from a separate **calibrated**
configuration with empirical error control. At matched false-alert rates, it
outperformed a Shewhart baseline (223 minutes) and CUSUM (213 minutes) in that
scenario. Forecast coverage was measured across correlated forecasts within
runs, not independent hardware trials.

Failures remain instructive:

- A 10% step was detected within five batches in only 0.09 of runs, below the
  original 0.80 target. CUSUM remained better at detecting the smallest steps
  within 24 batches (0.64 versus 0.52).
- Stationary 10% fluctuations triggered alerts in about half of runs in an
  exploratory condition. The hardware pilot reinforces the need to model
  excess variation before deployment.
- Simulations omit leakage, coherent errors, crosstalk, 1/f dephasing and
  correlated multi-qubit errors. The tested monitoring families were small;
  the union-bound budget becomes conservative at scale.
- The original v0.1 engine raised false alarms in 62% of stable simulated
  sessions and reported confident but wrong T1 values under misspecification.
  It remains available as a frozen comparator.

[Full v0.2 results](results/V02_SUMMARY.md) · [v0.1 audit](docs/V01_AUDIT.md) · [E2 correction](results/E2_CORRECTION.md)

</details>

## Use the monitor

The core install requires Python 3.10+, NumPy and SciPy. Quantum providers are
optional extras: `.[qiskit]`, `.[cirq]`, `.[ibm]`, or `.[dev]` for the complete
development environment.

```python
import json
from datetime import datetime, timezone

from qnp import DriftConfig, ErrorBudget, Profiler
from qnp.measured import estimate_readout

# Declare the monitoring family before inspecting data.
profiler = Profiler(config=DriftConfig(
    budget=ErrorBudget(n_qubits=5, n_metrics=1, n_provenances=1)
))

# Illustrative input: replace with counts and acquisition timestamps from your probes.
profiler.add(estimate_readout(
    qubit=0, prepared=0, errors=42, shots=4000,
    timestamp=datetime(2026, 10, 1, tzinfo=timezone.utc),
    source="illustrative-counts",
))

# Includes evidence, withheld forecasts, notices, latest estimates and budget status.
session = profiler.session_report()
print(json.dumps(session, indent=2, allow_nan=False))
```

A single batch is not enough to establish a drift trend. Missing evidence is
reported explicitly. `profiler.check()` returns alerts, `profiler.report()`
returns per-group diagnostics, and `profiler.snapshot()` includes withheld
estimates as well as successful ones.

| Capability | Behavior |
|---|---|
| **Provenance** | Keeps OBSERVED vendor values, INFERRED workload estimates and MEASURED probes in separate series |
| **Sequential monitoring** | Reports channel-specific evidence, thresholds and guarantee types under an explicit session budget |
| **Meaningful change** | Drift warnings require evidence, an effect-size gate and persistence |
| **Workload-aware thresholds** | Absolute readout thresholds apply to readout probes; workload-dependent effective flip rates get relative-change monitoring by default |
| **Model checks** | T1/T2 estimates are withheld when delay coverage or fit diagnostics fail |
| **Forecast abstention** | Gives machine-readable reasons for insufficient history, unsupported trends, misspecification and unsupported horizons |
| **Session export** | `session_report()` produces strict JSON, preserves missing evidence and exposes budget validity |

**Budget status is not hardware validation.** If the observed monitoring family
exceeds its declared size, reports and every alert carry
`unavailable:family_exceeded`; nominal guarantees remain separately available
for inspection. Empty or entirely withheld data do not freeze the inferred
family. Within-budget status says only that the allocation was respected.

<details>
<summary>Qiskit, Cirq and drift-robust measurements</summary>

```bash
python -m pip install -e ".[qiskit]"
python examples/demo_qiskit_sim.py
```

- `profiler.ingest_qiskit(isa_circuits, sampler_job.result(), timestamp=ts)`
  routes structurally recognized readout probes to MEASURED `readout_error`
  and ordinary workload results to INFERRED effective flip rates.
- Pass the **executed ISA circuits** so indices are physical qubits.
- `qnp.measured.readout_probe_circuits(...)` prepares the two readout directions.
  When monitoring probes and workload rates together, declare `n_metrics=2`.
- `profiler.ingest_cirq(...)` provides the corresponding Cirq path.
- T1/T2 sweeps use randomized delay order and interleaved ground references.
  `READOUT_DRIFT` causes model rejection instead of silently bending the estimate.
- `readout_probes="off", context_mode="bucket"` restores v0.2 ingestion;
  `DriftConfig(thresholds=dict(V02_THRESHOLDS))` restores its threshold choices.
- `DriftConfig(log_e_offset=2.0)` is the study's calibrated configuration.
  Its `+calibrated` guarantees are empirical, not anytime-valid.
- `LegacyDriftConfig()` retains the frozen v0.1 rules.

</details>

## What the guarantee means

The default session error budget, `alpha_session = 0.10`, is allocated across
channels, qubits, metrics and provenances. Under the appropriate e-process null
assumptions, Ville's inequality bounds the probability of crossing the
threshold at any monitoring time.

That statement is conditional. The binomial threshold channel has an exact
frequentist guarantee under its model; the binomial drift channel has a
**Bayesian-marginal** guarantee. Gaussian approximations and plug-in uncertainty
have separate limits. The faster empirically calibrated configuration does
not retain the anytime-valid guarantee. Experiment P did not validate those
guarantees on hardware.

[Channel-by-channel derivation and assumptions →](docs/SEQUENTIAL_METHODS.md)

## Reproduce and verify

```bash
python -m pip install -e ".[dev]"
python tools/verify_results.py       # hashes + all summaries recomputed from raw data
python tools/check_provenance.py     # schema, source record and preregistered seed blocks
python tools/pilot_diagnostics.py    # exploratory description of the recorded pilot
python tools/changepoint_reanalysis.py --check  # exploratory: steady, jittery or changed?
pytest -q
```

Re-running studies appends new entries; it never rewrites old outcomes.
`python experiments/run_v03.py pilot` is a **dry run**. Hardware submission is
an explicit separate workflow; the explorer never invokes it. See the
[hardware guide](docs/HARDWARE_VALIDATION.md) for authorization, budgets and
private per-job checkpoints.

[Reproduction guide](docs/REPRODUCIBILITY.md) · [v0.3 preregistration](experiments/V03_PREREGISTRATION.md) · [v0.2 preregistration](experiments/V02_PREREGISTRATION.md)

## Research record

| Read | Purpose |
|---|---|
| [Hardware addendum](docs/report/HARDWARE_ADDENDUM.md) | Accessible account of Experiment P and its failed assumption check |
| [Technical report · PDF](docs/report/qnp-technical-report.pdf) | Original ten-page **simulation-only** report, preserved as written before Experiment P |
| [Research paper](paper/paper.md) | Definitions, hypotheses, methods, results and limitations |
| [v0.3 tables](results/V03_TABLES.md) / [v0.2 tables](results/V02_TABLES.md) | Detailed recorded outcomes |
| [Evidence explorer guide](docs/EVIDENCE_EXPLORER.md) | Offline workflow, exports, verification scope and troubleshooting |
| [Change-point reanalysis](docs/CHANGEPOINT_REANALYSIS.md) | Exploratory: which pilot series jitter and which change, and a forecast check handed to TRIAD |
| [Independent follow-up plan](experiments/P04_FOLLOWUP_PLAN.md) | Proposed development/holdout separation and conventional baselines; unexecuted |
| [Framework investigation](docs/INVESTIGATION_V02.md) | Qiskit, Aer, Cirq, Stim and Runtime behavior, with REA evidence |
| [Release notes](RELEASE_NOTES.md) | Method and tooling changes |

Independent replication is welcome. A proposed 30-day read-only observation
study would use authorized calibration records or exports to assess data
quality and repeatability. Detection-accuracy claims require a separately
defined independent reference. Neither proposed longer-term phase has started;
no institutional partnership or endorsement is implied.

[Collaboration scope](docs/HARDWARE_VALIDATION.md) · [Open a discussion through an issue](https://github.com/topherchris420/quantum-noise-profiler/issues/new)

Built by **Christopher Woodyard · Vers3Dynamics**. MIT licensed.
See [CITATION.cff](CITATION.cff); please also credit the relevant Qiskit, Qiskit
Aer, Qiskit Experiments and Cirq projects. Native-artifact inspection used
[REA](https://github.com/morluto/rea).
