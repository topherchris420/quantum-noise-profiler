"""Exploratory reanalysis of the IBM Fez pilot: steady, jittery, or changed? And can the forecasts be trusted?

Reads the recorded Experiment P entry from ``results/runs.jsonl`` (after checking it against
``results/MANIFEST.sha256``), rebuilds each readout series' error counts, and writes:

* ``docs/evidence/changepoint-fez.json``: constant / jitter / change model probabilities per series, located
  changes, a sensitivity check over the change prior, and every one-step-ahead forecast with its score.
* ``docs/evidence/triad-request-fez.json``: the same forecasts as a TRIAD ``certify-abstention`` request.

EXPLORATORY: the pilot's batches have been seen and analysed before, so nothing here is a confirmatory test.
No quantum jobs are submitted and ``results/`` is never written.

    python tools/changepoint_reanalysis.py           # write both files
    python tools/changepoint_reanalysis.py --check   # recompute; the TRIAD request byte-identical, the analysis to 1e-9

Standard library only: the model module is loaded from its source file, so this runs with plain Python.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = ROOT / "docs" / "evidence"
ANALYSIS = OUT / "changepoint-fez.json"
REQUEST = OUT / "triad-request-fez.json"
EXPERIMENT = "V03_P_pilot"
SENSITIVITY = (0.02, 0.1, 0.3)

# Declared for the TRIAD request before any certification was attempted.
TRIAD_SPEC: dict[str, Any] = {
    "method_id": "qnp.changepoint-forecast.v1:h=0.1:interval=0.90:score=instability(3)",
    "maximum_accepted_error_rate": 0.15,
    "minimum_coverage": 0.5,
    "delta": 0.05,
    "candidate_thresholds": [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
}


def _load_module():
    path = ROOT / "src" / "qnp" / "changepoint.py"
    spec = importlib.util.spec_from_file_location("qnp_changepoint_standalone", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_pilot(results: Path = RESULTS) -> tuple[dict, str]:
    """The last completed real-device pilot entry, verified against the append-only manifest."""
    manifest = {}
    for line in (results / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            digest, name = line.split(maxsplit=1)
            manifest[name.strip()] = digest.strip()
    chosen = None
    for raw in (results / "runs.jsonl").read_bytes().splitlines():
        if not raw.strip():
            continue
        entry = json.loads(raw)
        config = entry.get("config", {})
        if (
            entry.get("experiment") == EXPERIMENT
            and entry.get("finished")
            and config.get("local_simulation") is False
            and not config.get("rehearsal")
            and not config.get("smoke")
        ):
            chosen = (entry, raw)
    if chosen is None:
        raise ValueError("no completed real-device pilot in results/runs.jsonl")
    entry, raw = chosen
    digest = hashlib.sha256(raw).hexdigest()
    if manifest.get(f"run:{entry['run_id']}") != digest:
        raise ValueError(f"run entry {entry['run_id']} does not match results/MANIFEST.sha256")
    return entry, digest


def series_counts(entry: dict) -> dict[str, tuple[list[int], list[int]]]:
    shots = entry["config"]["design"]["probe_shots"]
    out = {}
    for key, value in sorted(entry["summary"]["P1_probe_homogeneity"].items()):
        errors = []
        for rate in value["rates"]:
            count = rate * shots
            if abs(count - round(count)) > 1e-6:
                raise ValueError(f"{key}: recorded rate {rate} is not a whole count of {shots} shots")
            errors.append(round(count))
        out[key] = (errors, [shots] * len(errors))
    return out


def build(results: Path = RESULTS) -> tuple[dict, dict]:
    cp = _load_module()
    entry, digest = load_pilot(results)
    config = cp.ChangepointConfig()
    counts = series_counts(entry)
    series: list[dict] = []
    forecasts: dict[str, list[dict]] = {}
    for key, (errors, shots) in counts.items():
        analysis = cp.analyze_series(key, errors, shots, config).to_dict()
        analysis["registered_p_c1_p"] = entry["summary"]["P1_probe_homogeneity"][key]["p"]
        analysis["sensitivity"] = {
            str(h): cp.analyze_series(key, errors, shots, cp.ChangepointConfig(change_prob=h)).model_probabilities
            for h in SENSITIVITY
        }
        analysis["errors"] = errors
        analysis["shots"] = shots
        series.append(analysis)
        forecasts[f"{entry['config']['backend']}:{key}"] = cp.forecast_series(key, errors, shots, config)
    rows = [f for series_rows in forecasts.values() for f in series_rows]
    by_threshold = []
    for threshold in TRIAD_SPEC["candidate_thresholds"]:
        accepted = [f for f in rows if f["instability"] <= threshold]
        by_threshold.append(
            {
                "threshold": threshold,
                "accepted": len(accepted),
                "missed": sum(f["missed"] for f in accepted),
            }
        )
    decisions: dict[str, int] = {}
    for s in series:
        decisions[s["decision"]] = decisions.get(s["decision"], 0) + 1
    analysis_doc = {
        "schema_version": 1,
        "evidence_kind": "exploratory_reanalysis_of_recorded_hardware_pilot",
        "warning": (
            "Exploratory. The same 12 batches were analysed before; these results generate hypotheses for the "
            "independent follow-up (experiments/P04_FOLLOWUP_PLAN.md) and confirm nothing."
        ),
        "source": {
            "run_id": entry["run_id"],
            "run_entry_sha256": digest,
            "backend": entry["config"]["backend"],
        },
        "settings": {
            "change_prob": config.change_prob,
            "decision_level": config.decision_level,
            "locate_level": config.locate_level,
            "phi_log10_range": list(config.phi_log10_range),
            "forecast_level": config.forecast_level,
            "stable_batches": config.stable_batches,
            "sensitivity_change_probs": list(SENSITIVITY),
        },
        "summary": {
            "series": len(series),
            "decisions": dict(sorted(decisions.items())),
            "forecasts": len(rows),
            "forecasts_missed": sum(f["missed"] for f in rows),
            "nominal_miss_rate": round(1 - config.forecast_level, 10),
            "by_instability_threshold": by_threshold,
        },
        "series": series,
        "forecasts": forecasts,
    }
    request = cp.triad_request(forecasts, **TRIAD_SPEC)
    # TRIAD's request format rejects unknown fields, so provenance lives here, beside the request's hash.
    analysis_doc["triad_request"] = {
        "path": REQUEST.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(_dump(request).encode()).hexdigest(),
        "independence_caveat": (
            "The ten series were measured in parallel on one device over the same two hours. TRIAD treats "
            "each as an independent sequence; that assumption is doubtful here, so no certificate from this "
            "request supports a deployment claim."
        ),
    }
    return analysis_doc, request


def _dump(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _same(a: Any, b: Any) -> bool:
    """Equal up to last-digit floating-point differences between platforms' math libraries."""
    if isinstance(a, float) or isinstance(b, float):
        both_numbers = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b))
        return both_numbers and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    return type(a) is type(b) and a == b


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="recompute and compare with the committed files")
    parser.add_argument("--results-dir", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    analysis, request = build(args.results_dir)
    pairs = ((ANALYSIS, _dump(analysis)), (REQUEST, _dump(request)))
    if args.check:
        # The TRIAD request is cited by hash, so it must match byte for byte; its scores are rounded so it
        # does on every platform. The analysis is compared numerically.
        stale = [
            p.relative_to(ROOT).as_posix()
            for p, text in pairs
            if not p.exists()
            or (
                p.read_text(encoding="utf-8") != text
                if p == REQUEST
                else not _same(json.loads(p.read_text(encoding="utf-8")), json.loads(text))
            )
        ]
        if stale:
            print("changepoint reanalysis differs from the committed files: " + ", ".join(stale), file=sys.stderr)
            return 1
        print("changepoint reanalysis reproduces the committed files")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for path, text in pairs:
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {path.relative_to(ROOT).as_posix()}")
    s = analysis["summary"]
    print(f"decisions: {s['decisions']}; forecasts missed {s['forecasts_missed']}/{s['forecasts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
