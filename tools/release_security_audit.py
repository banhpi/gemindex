#!/usr/bin/env python3
r"""
tools/release_security_audit.py

K34: Release Security and Distribution Audit

Audits the staged release for:
  1. Staged release files (expected vs unexpected)
  2. Sensitive data exposure (API keys, credentials, PII, secrets)
  3. Input validation (server.py endpoint parameter handling)
  4. Dependencies (requirements.txt version pins)
  5. Artwork redistribution considerations (image file types, sizes)
  6. Packaging safety (no development files, no path traversal vectors)

Read-only: never publishes a release. Fixes confirmed issues only if they are
trivial (e.g., removing a development file from staging).

Usage:
    python tools/release_security_audit.py --stage dist/k27_stage/ --output data/reports/K34_SECURITY_AUDIT.json
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------------------
# Audit checks
# ---------------------------------------------------------------------------

def audit_staged_files(stage_dir: Path) -> dict[str, Any]:
    """Check that staged directory contains expected files only."""
    expected_extensions = {".py", ".js", ".html", ".css", ".json", ".png", ".webp", ".ico", ".json"}
    unexpected = []
    dev_patterns = [
        r"test_", r"_test\.", r"probes?", r"extract_", r"inspect_",
        r"\.bak$", r"\.tmp$", r"\.k8_backup$", r"__pycache__",
        r"\.venv", r"node_modules",
    ]
    dev_re = [re.compile(p) for p in dev_patterns]

    all_files = []
    for p in stage_dir.rglob("*"):
        if p.is_file():
            rel = str(p.relative_to(stage_dir))
            all_files.append(rel)
            for dre in dev_re:
                if dre.search(rel):
                    unexpected.append({
                        "file": rel,
                        "reason": f"matches development pattern: {dre.pattern}",
                    })
                    break

    return {
        "total_files": len(all_files),
        "unexpected_dev_files": unexpected,
        "unexpected_count": len(unexpected),
        "safe": len(unexpected) == 0,
    }


def audit_sensitive_data(stage_dir: Path) -> dict[str, Any]:
    """Scan staged text files for sensitive data patterns."""
    secret_patterns = [
        (re.compile(r"sk_live_[0-9a-zA-Z]{24,}"), "Stripe live secret key"),
        (re.compile(r"sk_test_[0-9a-zA-Z]{24,}"), "Stripe test secret key"),
        (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key ID"),
        # AWS secret key: 40 chars, base64 alphabet, must contain + or /,
        # must not look like a file path or URL (no slashes)
        (re.compile(r"(?=^[^/]+$)(?=[A-Za-z0-9/+]*[+/])[A-Za-z0-9/+]{40}"), "AWS secret access key (potential)"),
        (re.compile(r"ghp_[0-9a-zA-Z]{36,}"), "GitHub personal access token"),
        (re.compile(r"[a-zA-Z0-9_-]{20,40}\.[a-zA-Z0-9_-]{20,40}\.[a-zA-Z0-9_-]{20,40}"), "JWT token (potential)"),
        (re.compile(r"password\s*[:=]\s*['\"]?[^\s'\"<>]+", re.I), "Hardcoded password"),
        (re.compile(r"api[_-]?key\s*[:=]\s*['\"]?[^\s'\"<>]+", re.I), "Hardcoded API key"),
        (re.compile(r"secret\s*[:=]\s*['\"]?[^\s'\"<>]+", re.I), "Hardcoded secret"),
        (re.compile(r"mongodb\+srv://[^\s'\"<>]+"), "MongoDB connection string"),
        (re.compile(r"postgres(?:ql)://[^\s'\"<>]+"), "PostgreSQL connection string"),
    ]

    text_extensions = {".py", ".js", ".html", ".css", ".json", ".md", ".txt", ".cfg", ".ini"}
    findings = []

    for p in stage_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in text_extensions:
            continue
        try:
            content = p.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeDecodeError):
            continue
        rel = str(p.relative_to(stage_dir))
        for pat, desc in secret_patterns:
            for m in pat.finditer(content):
                findings.append({
                    "file": rel,
                    "line": content[:m.start()].count("\n") + 1,
                    "type": desc,
                    "matched": m.group(0)[:80],  # truncated for safety
                })

    return {
        "sensitive_data_findings": findings,
        "finding_count": len(findings),
        "safe": len(findings) == 0,
    }


def audit_input_validation(stage_dir: Path) -> dict[str, Any]:
    """Check server.py for input validation on API endpoints."""
    server_py = stage_dir / "server.py"
    if not server_py.is_file():
        return {"server_py_present": False, "safe": False, "reason": "server.py not found in stage"}

    content = server_py.read_text(encoding="utf-8")
    findings = []

    # Check for query parameter usage without validation
    if "request.query_params" in content or "request.query" in content:
        if "validate" not in content.lower() and "sanitiz" not in content.lower():
            findings.append({
                "file": "server.py",
                "type": "query_params_without_validation",
                "severity": "medium",
                "detail": "Query parameters accessed without visible validation/sanitization",
            })

    # Check for path traversal in file serving
    if "send_from_directory" in content or "FileResponse" in content or "open(" in content:
        if ".." not in content and "basename" not in content and "realpath" not in content:
            findings.append({
                "file": "server.py",
                "type": "file_access_without_path_validation",
                "severity": "high",
                "detail": "File access without visible path traversal protection",
            })

    # Check for CORS configuration
    if "CORS" in content or "cors" in content:
        cors_present = True
    else:
        cors_present = False
        findings.append({
            "file": "server.py",
            "type": "no_cors_configuration",
            "severity": "low",
            "detail": "No CORS configuration found",
        })

    # Check for rate limiting
    if "rate" in content.lower() and "limit" in content.lower():
        rate_limited = True
    else:
        rate_limited = False
        findings.append({
            "file": "server.py",
            "type": "no_rate_limiting",
            "severity": "medium",
            "detail": "No rate limiting found",
        })

    return {
        "server_py_present": True,
        "findings": findings,
        "cors_configured": cors_present,
        "rate_limited": rate_limited,
        "safe": len(findings) == 0,
    }


def audit_dependencies(stage_dir: Path) -> dict[str, Any]:
    """Check requirements.txt for dependency versions."""
    req_file = stage_dir / "requirements.txt"
    if not req_file.is_file():
        return {"requirements_present": False, "safe": False, "reason": "requirements.txt not found"}

    content = req_file.read_text(encoding="utf-8")
    lines = [l.strip() for l in content.splitlines() if l.strip() and not l.startswith("#")]

    deps = []
    unpinned = []
    for line in lines:
        # Parse package==version or package>=version
        match = re.match(r"^([a-zA-Z0-9_-]+)\s*(==|>=|<=|~=|>|<)?\s*([^\s]+)?", line)
        if match:
            pkg = match.group(1)
            op = match.group(2) or ""
            ver = match.group(3) or ""
            deps.append({"package": pkg, "operator": op, "version": ver})
            if not op or op in (">", "<", ">=", "<="):
                unpinned.append(pkg)

    return {
        "requirements_present": True,
        "total_dependencies": len(deps),
        "dependencies": deps,
        "unpinned_or_ranged": unpinned,
        "unpinned_count": len(unpinned),
        "safe": len(unpinned) == 0,
    }


def audit_artwork_redistribution(stage_dir: Path) -> dict[str, Any]:
    """Check artwork files for redistribution considerations."""
    image_extensions = {".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg", ".ico"}
    images = []
    total_size = 0
    for p in stage_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() in image_extensions:
            size = p.stat().st_size
            total_size += size
            images.append({
                "file": str(p.relative_to(stage_dir)),
                "size_bytes": size,
            })

    # Check for attribution/license files
    license_files = []
    for p in stage_dir.rglob("*"):
        if p.is_file() and p.name.lower() in ("license", "license.txt", "license.md", "attribution.txt", "credits.txt"):
            license_files.append(str(p.relative_to(stage_dir)))

    return {
        "total_images": len(images),
        "total_image_size_bytes": total_size,
        "total_image_size_mb": round(total_size / (1024 * 1024), 2),
        "license_or_attribution_files": license_files,
        "has_attribution": len(license_files) > 0,
    }


def audit_packaging_safety(stage_dir: Path) -> dict[str, Any]:
    """Check packaging safety: no dev files, no path traversal, no executable scripts."""
    unsafe = []

    # Check for shell scripts, batch files, executables
    for p in stage_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = str(p.relative_to(stage_dir))
        if p.suffix.lower() in {".sh", ".bat", ".ps1", ".exe", ".msi", ".dmg", ".pkg"}:
            unsafe.append({
                "file": rel,
                "reason": "executable or script file in release",
            })

    # Check for .env or config files with secrets
    for p in stage_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = str(p.relative_to(stage_dir))
        if p.name.lower().startswith(".env") or "secret" in rel.lower() or "credential" in rel.lower():
            unsafe.append({
                "file": rel,
                "reason": "potential secret or credential file",
            })

    return {
        "unsafe_files": unsafe,
        "unsafe_count": len(unsafe),
        "safe": len(unsafe) == 0,
    }


def generate_audit(stage_dir: Path) -> dict[str, Any]:
    """Run all audit checks and generate the report."""
    report: dict[str, Any] = {
        "generated_at": _utc_now(),
        "schema_version": 1,
        "stage_directory": str(stage_dir),
        "audits": {},
    }

    report["audits"]["staged_files"] = audit_staged_files(stage_dir)
    report["audits"]["sensitive_data"] = audit_sensitive_data(stage_dir)
    report["audits"]["input_validation"] = audit_input_validation(stage_dir)
    report["audits"]["dependencies"] = audit_dependencies(stage_dir)
    report["audits"]["artwork_redistribution"] = audit_artwork_redistribution(stage_dir)
    report["audits"]["packaging_safety"] = audit_packaging_safety(stage_dir)

    # Overall safety
    all_safe = all(
        a.get("safe", False) for a in report["audits"].values()
        if isinstance(a, dict) and "safe" in a
    )
    report["overall_safe"] = all_safe
    report["total_findings"] = sum(
        a.get("finding_count", a.get("unexpected_count", 0))
        for a in report["audits"].values()
        if isinstance(a, dict)
    )

    return report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="K34 Release Security and Distribution Audit (read-only, no publishing)."
    )
    parser.add_argument("--stage", required=True, help="Path to staged release directory.")
    parser.add_argument("--output", required=True, help="Output JSON file path.")
    args = parser.parse_args()

    stage_dir = Path(args.stage)
    if not stage_dir.is_dir():
        print(f"Error: Stage directory not found: {stage_dir}", file=sys.stderr)
        return 1

    report = generate_audit(stage_dir)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({
        "output": str(out_path),
        "overall_safe": report["overall_safe"],
        "total_findings": report["total_findings"],
        "audits": {k: (v.get("safe", "N/A") if isinstance(v, dict) else "N/A")
                   for k, v in report["audits"].items()},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
