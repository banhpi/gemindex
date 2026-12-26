"""Command line entry point: ``python -m updater <check|update|apply|restore|restore-patchfile|rollbacks|status|serve>``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .engine import Updater, UpdaterError


def _emit_json(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _print_check(report: dict[str, Any]) -> None:
    status = report.get("status")
    source = report.get("source") or {}
    print(f"GemMiner content updater {__version__} — check: {status.upper()}")
    print(f"plan: {report.get('plan_id')}")
    if source:
        print(
            f"source: {source.get('method')} {source.get('label')}\n"
            f"  sha256: {source.get('sha256')} ({source.get('bytes')} bytes)\n"
            f"  reference match: {source.get('source_matches_reference')}"
        )
        root_patch = source.get("root_patchfile") or {}
        if source.get("root_patchfile_overwritten"):
            state = "updated" if root_patch.get("changed") else "same bytes as before"
            print(f"project patchfile: {root_patch.get('path')} overwritten ({state})")
            if root_patch.get("backup_path"):
                print(f"  old patchfile backup: {root_patch.get('backup_path')}")
                print(f"  restore: {root_patch.get('restore_command')}")
    if report.get("errors"):
        print("BLOCKED:")
        for err in report["errors"]:
            print("  " + str(err).replace("\n", "\n  "))
    if report.get("status") in ("update_available", "up_to_date"):
        print(f"managed files: {report.get('managed_files')}  changed: {report.get('changed_file_count')}")
        for d in (report.get("domains") or {}).values():
            mark = "*" if d.get("changed") else "-"
            print(f"  [{mark}] {d.get('label')}: {d.get('headline')}")
        if report.get("changed_file_count"):
            print("files to change:")
            for change in report.get("file_changes") or []:
                print(f"  {change.get('change')}: {change.get('path')}")
        for warning in report.get("warnings") or []:
            print("warning: " + warning)
        if status == "update_available":
            print("Run `python -m updater apply` to write only these files. A rollback snapshot is created first.")
        else:
            print("No differences. Nothing to apply.")


def _source_args(parser: argparse.ArgumentParser) -> None:
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--patchtable", help="Path to a new PatchTable_latest.bin file (read-only, does not replace the project patchfile)")
    group.add_argument("--bundle", help="Path to a Unity __data bundle that contains the PatchTable")
    group.add_argument("--client", help="DownloadDatas folder (scans bundles with extract_patch_table.py)")
    group.add_argument("--source", help="Auto-detect file type: PatchTable file, __data bundle, or client folder")


def _make_updater(args: argparse.Namespace) -> Updater:
    return Updater(root=args.root, state_dir=args.state_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m updater",
        description="Standalone GemMiner content updater: pull PatchTable, compare all domains, apply only changed files, rollback.",
    )
    parser.add_argument("--root", type=Path, default=None, help="Project root (default: repository root)")
    parser.add_argument("--state-dir", type=Path, default=None, help="Plan/staging folder (default: system temp)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Pull PatchTable, build a candidate in staging and compare with live files")
    _source_args(p_check)
    p_check.add_argument("--json", action="store_true", help="Print the full JSON report")

    p_update = sub.add_parser("update", help="Check and apply in one step when differences exist")
    _source_args(p_update)
    p_update.add_argument("--json", action="store_true", help="Print the full JSON check/apply result")

    p_apply = sub.add_parser("apply", help="Apply the latest checked plan, or a specific plan id")
    p_apply.add_argument("--plan", default=None, help="Plan id from check (default: latest)")
    p_apply.add_argument("--json", action="store_true")

    p_restore = sub.add_parser("restore", help="Restore a rollback snapshot")
    p_restore.add_argument("run_id", help="Rollback id from apply or `rollbacks`")
    p_restore.add_argument("--json", action="store_true")

    p_restore_patch = sub.add_parser(
        "restore-patchfile",
        help="Restore the project PatchTable_latest.bin from a default-mode backup",
    )
    p_restore_patch.add_argument("backup", help="Backup path from the check report (under updater/patchfile_backups/)")
    p_restore_patch.add_argument("--json", action="store_true")

    p_rollbacks = sub.add_parser("rollbacks", help="List rollback snapshots")
    p_rollbacks.add_argument("--json", action="store_true")

    p_status = sub.add_parser("status", help="Show updater manifest and latest plan status")
    p_status.add_argument("--json", action="store_true")

    p_serve = sub.add_parser("serve", help="Start the standalone updater web app")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8016)

    args = parser.parse_args(argv)
    if args.command == "serve":
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print("Refusing to bind the local updater outside loopback without an explicit code change.", file=sys.stderr)
            return 1
        import uvicorn
        from .server import create_app
        uvicorn.run(create_app(updater=_make_updater(args)), host=args.host, port=args.port, log_level="info")
        return 0

    try:
        updater = _make_updater(args)
        if args.command == "check":
            report = updater.check(
                patchtable=args.patchtable, bundle=args.bundle,
                client=args.client, source_path=args.source,
            )
            if args.json:
                _emit_json(report)
            else:
                _print_check(report)
            return 1 if report.get("status") == "blocked" else 0
        if args.command == "update":
            report = updater.check(
                patchtable=args.patchtable, bundle=args.bundle,
                client=args.client, source_path=args.source,
            )
            if report.get("status") == "blocked":
                if args.json:
                    _emit_json({"check": report})
                else:
                    _print_check(report)
                return 1
            applied = updater.apply(report["plan_id"])
            if args.json:
                _emit_json({"check": report, "apply": applied})
            else:
                _print_check(report)
                print(applied.get("message"))
            return 0
        if args.command == "apply":
            result = updater.apply(args.plan)
            if args.json:
                _emit_json(result)
            else:
                print(result.get("message"))
            return 0
        if args.command == "restore":
            result = updater.restore(args.run_id)
            if args.json:
                _emit_json(result)
            else:
                print(result.get("message"))
            return 0
        if args.command == "restore-patchfile":
            result = updater.restore_patchfile(args.backup)
            if args.json:
                _emit_json(result)
            else:
                print(result.get("message"))
            return 0
        if args.command == "rollbacks":
            rollbacks = updater.list_rollbacks()
            if args.json:
                _emit_json({"rollbacks": rollbacks})
            elif not rollbacks:
                print("No rollback snapshots.")
            else:
                for item in rollbacks:
                    restored = " (restored)" if item.get("restored_at") else ""
                    print(
                        f"{item['run_id']}  {item.get('created_at')}{restored}  "
                        f"{item.get('file_count')} file(s)  source={str(item.get('source_sha256'))[:12]}"
                    )
            return 0
        if args.command == "status":
            info = updater.status()
            if args.json:
                _emit_json(info)
            else:
                m = info["manifest"]
                print(f"GemMiner Content Updater {info['version']}")
                print(f"root: {info['root']}")
                print(f"manifest v{m['version']}: {len(m['steps'])} steps, {m['managed_outputs']} managed outputs")
                print(f"reference PatchTable sha256: {m['reference_sha256']} ({m['reference_bytes']} bytes)")
                print(f"default client: {m['default_client']}")
                latest = info.get("latest_plan")
                print(f"latest plan: {latest['plan_id']} ({latest['status']})" if latest else "latest plan: none")
                print(f"rollback snapshots: {info['rollback_count']}")
            return 0
    except UpdaterError as exc:
        if getattr(args, "json", False):
            _emit_json({"error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
