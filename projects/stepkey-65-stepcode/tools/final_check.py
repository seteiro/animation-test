"""Final non-render delivery gate for STEP-KEY 65."""
from __future__ import annotations

import json
from pathlib import Path

from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "src/film_spec.py",
    "src/mod_chassis_pcb.py",
    "src/mod_pcb_smd_components.py",
    "src/mod_lighting_cinema.py",
    "src/mod_switches_keycaps.py",
    "src/build_film.py",
    "src/make_soundtrack.py",
    "tools/contact_audit.py",
    "tools/render_gpu.py",
    "tools/render_qa.py",
    "output/stepkey65.blend",
    "output/stepkey65_24s.wav",
    "output/audit_report.json",
    "output/audio_report.json",
    "output/qa_v1/v1_sheet.jpg",
    "output/qa_v2/v2_sheet.jpg",
    "output/qa_v2/v1_vs_v2.jpg",
    "output/qa_v3/v3_sheet.jpg",
    "output/qa_v3/v2_vs_v3.jpg",
    "site/index.html",
    "site/assets/hero_f560.jpg",
    "site/assets/exploded_f60.jpg",
    "site/assets/v2_sheet.jpg",
    "site/assets/v1_vs_v2.jpg",
    "site/assets/v3_sheet.jpg",
    "site/assets/v2_vs_v3.jpg",
    "site/assets/stepkey65_24s.wav",
    "site/assets/stepkey65_24s.mp4",
    "site/assets/audit_report.json",
)


def main() -> None:
    checks = []

    def check(check_id: str, condition: bool, detail):
        checks.append({"id": check_id, "status": "PASS" if condition else "FAIL", "detail": detail})

    for relative in REQUIRED:
        path = ROOT / relative
        check(f"exists:{relative}", path.is_file() and path.stat().st_size > 0, path.stat().st_size if path.exists() else 0)

    audit_path = ROOT / "output" / "audit_report.json"
    if audit_path.exists():
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        summary = audit.get("summary", {})
        check("audit:zero_fail", summary.get("FAIL", -1) == 0, summary)
        check("audit:zero_warn", summary.get("WARN", -1) == 0, summary)
        check("audit:status_pass", audit.get("status") == "PASS", audit.get("status"))

    audio_path = ROOT / "output" / "audio_report.json"
    if audio_path.exists():
        audio = json.loads(audio_path.read_text(encoding="utf-8"))
        check(
            "audio:self_check",
            audio.get("status") == "PASS" or audio.get("fail_count") == 0 or audio.get("failures") == 0,
            audio.get("status", audio.get("fail_count", audio.get("failures"))),
        )

    wav_path = ROOT / "output" / "stepkey65_24s.wav"
    if wav_path.exists():
        rate, data = wavfile.read(wav_path)
        check("wav:48k", rate == 48000, rate)
        check("wav:stereo", data.ndim == 2 and data.shape[1] == 2, list(data.shape))
        check("wav:24s", data.shape[0] == 24 * 48000, data.shape[0])
        check("wav:int16", data.dtype.name == "int16", str(data.dtype))

    site_path = ROOT / "site" / "index.html"
    if site_path.exists():
        html = site_path.read_text(encoding="utf-8")
        check("site:no_remote_assets", "https://" not in html and "http://" not in html, "inline/local only")
        for token in ("Exploded", "Assembled", "audit_report.json", "stepkey65_24s.wav", "stepkey65_24s.mp4", "v3_sheet.jpg", "v2_vs_v3.jpg", "67"):
            check(f"site:contains:{token}", token in html, token)

    failures = [item for item in checks if item["status"] == "FAIL"]
    report = {"status": "PASS" if not failures else "FAIL", "checks": checks, "summary": {"total": len(checks), "FAIL": len(failures)}}
    (ROOT / "output" / "final_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], sort_keys=True))
    if failures:
        for item in failures:
            print("FINAL_FAIL", item["id"], item["detail"])
        raise SystemExit(1)


if __name__ == "__main__":
    main()
