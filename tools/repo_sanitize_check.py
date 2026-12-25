#!/usr/bin/env python3
"""Zero-dependency sanitization scanner for the animation-test repository.

The default root is the repository containing this tools directory. The scan
is read-only, skips binary files and symbolic links, and never prints matched
secret values. Exit 0 means clean; exit 1 means a finding or a read error.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
from pathlib import Path

SKIP_DIRECTORIES = {".git"}
SAMPLE_BYTES = 8192


def _build_rules():
    # Signatures are assembled from fragments so this scanner does not match
    # its own source while still scanning every repository text file.
    unix_roots = tuple("/" + part + "/" for part in ("Users", "home", "root"))
    unix_path = (
        r"(?:" + "|".join(re.escape(root) for root in unix_roots) + r")"
        r"[^\s\"'<>`]+"
    )
    windows_path = (
        r"(?i:\b[A-Za-z]:[\\/]" + re.escape("Users") + r"[\\/])"
        r"[^\s\"'<>`]+"
    )

    octet = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])"
    ipv4 = r"(?<![\w.])" + octet + r"(?:\." + octet + r"){3}(?![\w.])"

    ssh_uri = r"(?i:\bssh" + re.escape("://") + r"[^\s/]+)"
    ssh_config = r"^\s*(?:HostName|HostKeyAlias|Host|Port)\s+\S+"
    ssh_command = (
        r"\bssh\s+(?:-[A-Za-z]+\s+)*"
        r"(?:[^\s@]+@)?[A-Za-z0-9][A-Za-z0-9.-]*"
    )

    private_key = (
        re.escape("-" * 5 + "BEGIN ")
        + r"(?:[A-Z0-9]+ )?PRIVATE KEY(?: BLOCK)?"
        + re.escape("-" * 5)
    )
    prefixed_api_key = (
        r"(?<![A-Za-z0-9])" + re.escape("sk" + "-")
        + r"[A-Za-z0-9_-]{8,}"
    )
    bearer_token = r"(?i:\bBearer\s+)[A-Za-z0-9._~+/=-]{8,}"

    secret_assignment = (
        r"(?i:\b[A-Za-z0-9_]*(?:password|passwd|pwd)[A-Za-z0-9_]*"
        r"\s*[:=]\s*)"
        r"(?:\"[^\"\r\n]+\"|'[^'\r\n]+'"
        r"|(?![\"'])(?![A-Za-z_][A-Za-z0-9_.]*\s*\()(?![$<{])[^\s#,;]{4,})"
    )
    secret_uri = r"\b[a-z][a-z0-9+.-]*://[^\s/:@]+:[^\s/@]+@"

    return (
        ("local absolute path", re.compile(unix_path + "|" + windows_path)),
        ("IPv4 address", re.compile(ipv4)),
        ("SSH host or port", re.compile(ssh_uri + "|" + ssh_config + "|" + ssh_command)),
        ("private key header", re.compile(private_key)),
        ("API credential", re.compile(prefixed_api_key + "|" + bearer_token)),
        ("password literal", re.compile(secret_assignment + "|" + secret_uri)),
    )


RULES = _build_rules()


def _looks_like_text(sample: bytes) -> bool:
    if not sample:
        return True
    if b"\x00" in sample:
        return False
    controls = sum(byte < 32 and byte not in (9, 10, 12, 13) for byte in sample)
    return controls <= max(1, len(sample) // 100)


def _iter_repo_files(root: Path):
    for directory, subdirectories, filenames in os.walk(root, followlinks=False):
        current = Path(directory)
        subdirectories[:] = sorted(
            name for name in subdirectories
            if name not in SKIP_DIRECTORIES and not (current / name).is_symlink()
        )
        for name in sorted(filenames):
            path = current / name
            if not path.is_symlink():
                yield path


def _scan_file(path: Path):
    with path.open("rb") as raw:
        sample = raw.read(SAMPLE_BYTES)
        if not _looks_like_text(sample):
            return False, []
        raw.seek(0)
        findings = []
        with io.TextIOWrapper(
            raw, encoding="utf-8", errors="surrogateescape", newline=None
        ) as text:
            for line_number, line in enumerate(text, 1):
                for label, pattern in RULES:
                    if pattern.search(line):
                        findings.append((line_number, label))
        return True, findings


def scan_repository(root: Path):
    findings = []
    errors = []
    scanned_text_files = 0

    for path in _iter_repo_files(root):
        relative = path.relative_to(root).as_posix()
        try:
            is_text, file_findings = _scan_file(path)
        except OSError as exc:
            errors.append((relative, exc.strerror or type(exc).__name__))
            continue
        if not is_text:
            continue
        scanned_text_files += 1
        for line_number, label in file_findings:
            findings.append((relative, line_number, label))

    return scanned_text_files, findings, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan animation-test text files for machine paths and credentials."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="repository root (default: the animation-test repository containing this script)",
    )
    args = parser.parse_args(argv)
    root = args.root.expanduser().resolve()
    if not root.is_dir():
        parser.error("repository root is not a directory: %s" % root)

    scanned, findings, errors = scan_repository(root)
    for relative, line_number, label in findings:
        print("%s:%d: %s (value redacted)" % (relative, line_number, label))
    for relative, reason in errors:
        print("%s: scan error: %s" % (relative, reason))

    if findings or errors:
        print(
            "Sanitize check FAILED: %d finding(s), %d error(s), %d text file(s) scanned."
            % (len(findings), len(errors), scanned),
            file=sys.stderr,
        )
        return 1

    print("Sanitize check clean: %d text file(s) scanned, 0 findings." % scanned)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
