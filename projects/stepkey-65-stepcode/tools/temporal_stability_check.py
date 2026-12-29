"""Temporal stability QA for STEP-KEY 65 v3.1.

The temporal check compares Gaussian-high-pass detail on strong edges across
four consecutive frames. Single-frame checks cover exposure and edge detail.
All image values are normalized to [0, 1], and JSON rejects non-finite numbers.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, sobel

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "output" / "qa_v3_temporal"
DEFAULT_OUTPUT = ROOT / "output" / "qa_v3_temporal" / "temporal_stability.json"
DEFAULT_SEQUENCE_FRAMES = (59, 60, 61, 62)
DEFAULT_SINGLE_FRAMES = (60, 390, 560)

METRIC_DEFINITIONS = {
    "luminance": "0.2126*R + 0.7152*G + 0.0722*B, with RGB normalized to [0, 1]",
    "high_pass_detail": "luminance - gaussian_filter(luminance, sigma)",
    "edge_mask": "Sobel gradient magnitude at or above the configured percentile",
    "edge_energy": "RMS high-pass detail on the edge mask",
    "edge_hf_normalized_mse": (
        "mean((HP_a-HP_b)^2) / (0.5*mean(HP_a^2+HP_b^2) + 1e-12), "
        "evaluated on the union of adjacent edge masks"
    ),
    "edge_hf_abs_p99": "99th percentile of abs(HP_a-HP_b) on the union of adjacent edge masks",
}


def parse_frame_list(value: str) -> tuple[int, ...]:
    try:
        frames = tuple(int(part.strip()) for part in value.split(",") if part.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("frames must be comma-separated integers") from exc
    if not frames:
        raise argparse.ArgumentTypeError("at least one frame is required")
    if any(frame < 1 for frame in frames):
        raise argparse.ArgumentTypeError("frame numbers must be positive")
    if len(set(frames)) != len(frames):
        raise argparse.ArgumentTypeError("frame numbers must be unique")
    return frames


def finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise argparse.ArgumentTypeError("value must be finite")
    return parsed


def rounded(value: float) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"non-finite metric: {value}")
    return round(value, 6)


def rms(values: np.ndarray) -> float:
    return float(np.sqrt(np.mean(values * values, dtype=np.float64)))


def frame_path(source: Path, frame: int) -> Path:
    return source / f"f_{frame:04d}.png"


def load_luminance(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0
    luminance = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    if luminance.ndim != 2 or min(luminance.shape) < 2:
        raise ValueError(f"frame is too small or invalid: {path}")
    if not np.isfinite(luminance).all():
        raise ValueError(f"non-finite luminance: {path}")
    return luminance


def analyze_frame(luminance: np.ndarray, sigma: float, edge_percentile: float) -> dict:
    high_pass = luminance - gaussian_filter(luminance, sigma=sigma, mode="reflect")
    gradient = np.hypot(
        sobel(luminance, axis=1, mode="reflect"),
        sobel(luminance, axis=0, mode="reflect"),
    )
    if not np.isfinite(high_pass).all() or not np.isfinite(gradient).all():
        raise ValueError("non-finite high-pass or gradient values")

    edge_threshold = float(np.quantile(gradient, edge_percentile / 100.0, method="linear"))
    edge_mask = gradient >= edge_threshold
    if not edge_mask.any():
        edge_mask.flat[int(np.argmax(gradient))] = True

    return {
        "high_pass": high_pass,
        "edge_mask": edge_mask,
        "edge_energy": rms(high_pass[edge_mask]),
        "high_pass_rms": rms(high_pass),
        "edge_fraction": float(edge_mask.mean(dtype=np.float64)),
    }


def add_check(checks: list[dict], check_id: str, passed: bool, detail: dict) -> None:
    checks.append({"id": check_id, "status": "PASS" if passed else "FAIL", "detail": detail})


def build_report(args: argparse.Namespace) -> dict:
    source = Path(args.input).resolve()
    sequence_paths = [frame_path(source, frame) for frame in args.sequence_frames]
    sequence_luminances = [load_luminance(path) for path in sequence_paths]
    sequence_shape = sequence_luminances[0].shape
    if any(luminance.shape != sequence_shape for luminance in sequence_luminances[1:]):
        raise ValueError("temporal frames must have identical dimensions")

    sequence_analysis = [
        analyze_frame(luminance, args.gaussian_sigma, args.edge_percentile)
        for luminance in sequence_luminances
    ]
    thresholds = {
        "min_mean_luminance": args.min_mean_luminance,
        "max_mean_luminance": args.max_mean_luminance,
        "min_p99_luminance": args.min_p99_luminance,
        "max_near_black_fraction": args.max_near_black_fraction,
        "max_clipped_fraction": args.max_clipped_fraction,
        "min_edge_energy": args.min_edge_energy,
        "max_edge_energy": args.max_edge_energy,
        "max_jitter_normalized_mse": args.max_jitter_normalized_mse,
        "max_jitter_p99": args.max_jitter_p99,
    }
    checks: list[dict] = []
    pairs = []
    raw_pair_metrics = []
    for index in range(len(sequence_luminances) - 1):
        first = args.sequence_frames[index]
        second = args.sequence_frames[index + 1]
        first_analysis = sequence_analysis[index]
        second_analysis = sequence_analysis[index + 1]
        edge_mask = first_analysis["edge_mask"] | second_analysis["edge_mask"]
        first_detail = first_analysis["high_pass"][edge_mask]
        second_detail = second_analysis["high_pass"][edge_mask]
        delta = first_detail - second_detail
        mse = float(np.mean(delta * delta, dtype=np.float64))
        signal_mse = 0.5 * (
            float(np.mean(first_detail * first_detail, dtype=np.float64))
            + float(np.mean(second_detail * second_detail, dtype=np.float64))
        )
        normalized_mse = mse / (signal_mse + 1e-12)
        p99_abs_delta = float(np.quantile(np.abs(delta), 0.99, method="linear"))
        raw_pair_metrics.append((normalized_mse, p99_abs_delta))
        passed = (
            normalized_mse <= args.max_jitter_normalized_mse
            and p99_abs_delta <= args.max_jitter_p99
        )
        pairs.append(
            {
                "from": first,
                "to": second,
                "edge_pixels": int(edge_mask.sum()),
                "edge_hf_mse": rounded(mse),
                "edge_hf_normalized_mse": rounded(normalized_mse),
                "edge_hf_abs_p99": rounded(p99_abs_delta),
                "status": "PASS" if passed else "FAIL",
            }
        )
        add_check(
            checks,
            f"temporal:f{first:04d}-f{second:04d}",
            passed,
            {
                "edge_hf_normalized_mse": rounded(normalized_mse),
                "edge_hf_abs_p99": rounded(p99_abs_delta),
                "max_normalized_mse": args.max_jitter_normalized_mse,
                "max_p99_abs_delta": args.max_jitter_p99,
            },
        )

    single_rows = []
    for frame in args.single_frames:
        path = frame_path(source, frame)
        luminance = load_luminance(path)
        analysis = analyze_frame(luminance, args.gaussian_sigma, args.edge_percentile)
        mean = float(luminance.mean(dtype=np.float64))
        p01 = float(np.quantile(luminance, 0.01, method="linear"))
        p99 = float(np.quantile(luminance, 0.99, method="linear"))
        near_black = float((luminance < args.near_black_threshold).mean(dtype=np.float64))
        clipped = float((luminance > args.clipped_threshold).mean(dtype=np.float64))
        edge_energy = analysis["edge_energy"]

        frame_checks = [
            (
                "mean_luminance",
                args.min_mean_luminance <= mean <= args.max_mean_luminance,
                {"value": rounded(mean), "min": args.min_mean_luminance, "max": args.max_mean_luminance},
            ),
            (
                "p99_luminance",
                p99 >= args.min_p99_luminance,
                {"value": rounded(p99), "min": args.min_p99_luminance},
            ),
            (
                "near_black_fraction",
                near_black <= args.max_near_black_fraction,
                {"value": rounded(near_black), "max": args.max_near_black_fraction},
            ),
            (
                "clipped_fraction",
                clipped <= args.max_clipped_fraction,
                {"value": rounded(clipped), "max": args.max_clipped_fraction},
            ),
            (
                "edge_energy",
                args.min_edge_energy <= edge_energy <= args.max_edge_energy,
                {"value": rounded(edge_energy), "min": args.min_edge_energy, "max": args.max_edge_energy},
            ),
        ]
        for name, passed, detail in frame_checks:
            add_check(checks, f"single:f{frame:04d}:{name}", passed, detail)
        single_rows.append(
            {
                "frame": frame,
                "path": str(path),
                "width": int(luminance.shape[1]),
                "height": int(luminance.shape[0]),
                "mean_luminance": rounded(mean),
                "p01": rounded(p01),
                "p99": rounded(p99),
                "near_black_fraction": rounded(near_black),
                "clipped_fraction": rounded(clipped),
                "edge_energy": rounded(edge_energy),
                "high_pass_rms": rounded(analysis["high_pass_rms"]),
                "edge_fraction": rounded(analysis["edge_fraction"]),
                "status": "PASS" if all(passed for _, passed, _ in frame_checks) else "FAIL",
            }
        )

    max_normalized_mse = rounded(max(value[0] for value in raw_pair_metrics))
    max_p99_delta = rounded(max(value[1] for value in raw_pair_metrics))
    failures = [check["id"] for check in checks if check["status"] == "FAIL"]
    status = "PASS" if not failures else "FAIL"
    return {
        "schema_version": "1.0",
        "tool": "temporal_stability_check",
        "status": status,
        "input": str(source),
        "output": str(Path(args.output).resolve()),
        "config": {
            "frame_naming": "f_{frame:04d}.png",
            "sequence_frames": list(args.sequence_frames),
            "single_frames": list(args.single_frames),
            "gaussian_sigma": args.gaussian_sigma,
            "edge_percentile": args.edge_percentile,
            "near_black_threshold": args.near_black_threshold,
            "clipped_threshold": args.clipped_threshold,
            "thresholds": thresholds,
        },
        "metric_definitions": METRIC_DEFINITIONS,
        "sequence": {
            "frames": list(args.sequence_frames),
            "width": int(sequence_shape[1]),
            "height": int(sequence_shape[0]),
            "pairs": pairs,
            "max_edge_hf_normalized_mse": max_normalized_mse,
            "max_edge_hf_abs_p99": max_p99_delta,
            "status": "PASS" if all(pair["status"] == "PASS" for pair in pairs) else "FAIL",
        },
        "single_frames": single_rows,
        "checks": checks,
        "failures": failures,
        "summary": {
            "total": len(checks),
            "failures": len(failures),
            "max_jitter_normalized_mse": max_normalized_mse,
            "max_jitter_p99": max_p99_delta,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT), help="directory containing f_####.png frames")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT), help="JSON report path")
    parser.add_argument(
        "--sequence-frames",
        type=parse_frame_list,
        default=DEFAULT_SEQUENCE_FRAMES,
        help="four consecutive frame numbers (default: 59,60,61,62)",
    )
    parser.add_argument(
        "--single-frames",
        type=parse_frame_list,
        default=DEFAULT_SINGLE_FRAMES,
        help="single-frame checks (default: 60,390,560)",
    )
    parser.add_argument("--gaussian-sigma", type=finite_float, default=1.2)
    parser.add_argument("--edge-percentile", type=finite_float, default=95.0)
    parser.add_argument("--near-black-threshold", type=finite_float, default=0.015)
    parser.add_argument("--clipped-threshold", type=finite_float, default=0.985)
    parser.add_argument("--min-mean-luminance", type=finite_float, default=0.01)
    parser.add_argument("--max-mean-luminance", type=finite_float, default=0.95)
    parser.add_argument("--min-p99-luminance", type=finite_float, default=0.05)
    parser.add_argument("--max-near-black-fraction", type=finite_float, default=0.65)
    parser.add_argument("--max-clipped-fraction", type=finite_float, default=0.05)
    parser.add_argument("--min-edge-energy", type=finite_float, default=0.002)
    parser.add_argument("--max-edge-energy", type=finite_float, default=0.25)
    parser.add_argument("--max-jitter-normalized-mse", type=finite_float, default=0.30)
    parser.add_argument("--max-jitter-p99", type=finite_float, default=0.15)
    args = parser.parse_args()

    if len(args.sequence_frames) != 4 or any(
        second != first + 1 for first, second in zip(args.sequence_frames, args.sequence_frames[1:])
    ):
        parser.error("--sequence-frames must contain exactly four consecutive frame numbers")
    if args.gaussian_sigma <= 0:
        parser.error("--gaussian-sigma must be positive")
    if not 0 < args.edge_percentile < 100:
        parser.error("--edge-percentile must be between 0 and 100")
    if not 0 <= args.near_black_threshold < args.clipped_threshold <= 1:
        parser.error("thresholds must satisfy 0 <= near-black < clipped <= 1")
    for name in (
        "min_mean_luminance",
        "max_mean_luminance",
        "min_p99_luminance",
        "max_near_black_fraction",
        "max_clipped_fraction",
    ):
        if not 0 <= getattr(args, name) <= 1:
            parser.error(f"--{name.replace('_', '-')} must be between 0 and 1")
    for name in ("min_edge_energy", "max_edge_energy", "max_jitter_normalized_mse", "max_jitter_p99"):
        if getattr(args, name) < 0:
            parser.error(f"--{name.replace('_', '-')} must be non-negative")
    if args.min_mean_luminance > args.max_mean_luminance:
        parser.error("--min-mean-luminance must not exceed --max-mean-luminance")
    if args.min_edge_energy > args.max_edge_energy:
        parser.error("--min-edge-energy must not exceed --max-edge-energy")
    return args


def error_report(args: argparse.Namespace, exc: Exception) -> dict:
    message = f"{type(exc).__name__}: {exc}"
    return {
        "schema_version": "1.0",
        "tool": "temporal_stability_check",
        "status": "FAIL",
        "input": str(Path(args.input).resolve()),
        "output": str(Path(args.output).resolve()),
        "error": message,
        "checks": [{"id": "input", "status": "FAIL", "detail": message}],
        "failures": ["input"],
        "summary": {"total": 1, "failures": 1},
    }


def main() -> int:
    args = parse_args()
    try:
        report = build_report(args)
    except (OSError, ValueError) as exc:
        report = error_report(args, exc)

    output = Path(args.output)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"TEMPORAL_STABILITY ERROR: could not write {output}: {exc}")
        return 2

    summary = report["summary"]
    max_nmse = summary.get("max_jitter_normalized_mse")
    max_p99 = summary.get("max_jitter_p99")
    max_nmse_text = f"{max_nmse:.6f}" if max_nmse is not None else "n/a"
    max_p99_text = f"{max_p99:.6f}" if max_p99 is not None else "n/a"
    print(
        f"TEMPORAL_STABILITY {report['status']}: checks={summary['total']} "
        f"failures={summary['failures']} max_jitter_nmse={max_nmse_text} "
        f"max_jitter_p99={max_p99_text}"
    )
    print(f"REPORT {output.resolve()}")
    if report.get("error"):
        print(f"ERROR {report['error']}")
    elif report["failures"]:
        shown = report["failures"][:8]
        suffix = " ..." if len(report["failures"]) > len(shown) else ""
        print("FAILED " + ",".join(shown) + suffix)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
