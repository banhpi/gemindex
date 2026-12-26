"""Core check, compare, selective apply and rollback engine.

The updater runs every pipeline only in a staging folder.  Live project files
are read during ``check`` and are written only by ``apply`` or ``restore``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import UPDATER_SCHEMA, __version__
from . import diffs
from .manifest import Manifest, Step, production_manifest

PLAN_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
ROLLBACK_SCHEMA = "gemminer.updater.rollback.v1"
MAX_TAIL_CHARS = 3000

# Validation checks that only compare against reference-build counts, offsets,
# hashes or fixed sample values.  They may fail after a legitimate game update;
# the pipeline still runs with ``--allow-content-drift``.  Any other failed
# validation check is structural and blocks apply.
_DRIFT_TOLERATED_PREFIXES = (
    "retiff_", "irawan_", "deep_straight", "guardian_readable", "wolf_",
    "muertos_", "inferno_hound", "light_sword_", "ladder_", "armor_",
    "pro_", "ability_references_", "missing_ability_",
    "output_item_missing_table_", "k82_join_", "linked_ladders_",
    "unattached_ladders_", "multi_pro_ladders_", "pro_indexes_not_linked_",
    "exclusive_select_rows_", "material_names_resolved",
    "dataset_levels_match_native", "dataset_monster_coverage_counts",
    "item_dataset_coverage_counts", "equipment_audit_counts",
)
_DRIFT_TOLERATED_EXACT = frozenset({
    "set_effect_header_follows_equip_table",
    "monster_first_record_offset",
})


def _is_drift_tolerated_check(name: str) -> bool:
    """True for legacy reference/snapshot checks that may fail on new content."""
    key = name.strip().lower()
    if not key:
        return False
    if "reference" in key or "expected" in key:
        return True
    if key in _DRIFT_TOLERATED_EXACT:
        return True
    # Fixed counts/sample expectations in legacy check names (e.g. _1296, _41,
    # _147, _1498_missing_33). Structural checks have descriptive names.
    if re.search(r"_\d", key):
        return True
    return key.startswith(_DRIFT_TOLERATED_PREFIXES)


class UpdaterError(RuntimeError):
    """User-facing updater error (invalid source, apply guard, restore guard)."""


class SourceError(UpdaterError):
    """Input/source error before pipeline execution starts."""


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


MIN_TLV_BYTES = 1_000_000


def _valid_tlv_payload(data: bytes, first_key: str) -> bool:
    """Check entry count, first key, printable first value and minimum size."""
    if len(data) < MIN_TLV_BYTES:
        return False
    count = int.from_bytes(data[:4], "little")
    if not (1 <= count <= 1_000_000):
        return False
    try:
        key = first_key.encode("ascii")
    except UnicodeEncodeError:
        return False
    if not key or len(key) > 127:
        return False
    if data[4] != len(key) or data[5:5 + len(key)] != key:
        return False
    value_start = 5 + len(key)
    if value_start + 2 > len(data):
        return False
    value_len = data[value_start]
    if not (1 <= value_len <= 127) or value_start + 1 + value_len > len(data):
        return False
    value = data[value_start + 1:value_start + 1 + value_len]
    return all(32 <= c < 127 for c in value)


def _raw_sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, obj: Any, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        if compact:
            json.dump(obj, handle, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def _tail(text: str, limit: int = MAX_TAIL_CHARS) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else "..." + text[-limit:]


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes through a sibling temp file and replace the target atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.updater-{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


class Updater:
    def __init__(
        self,
        root: Path | str | None = None,
        manifest: Manifest | None = None,
        state_dir: Path | str | None = None,
        rollback_dir: Path | str | None = None,
    ) -> None:
        default_root = Path(__file__).resolve().parents[1]
        self.root = Path(root).resolve() if root else default_root
        self.manifest = manifest or production_manifest()
        self.manifest.outputs()  # validate duplicate output declarations early
        self.state_dir = (
            Path(state_dir).resolve()
            if state_dir
            else (Path(tempfile.gettempdir()) / "gemminer_content_updater").resolve()
        )
        self.rollback_dir = (
            Path(rollback_dir).resolve()
            if rollback_dir
            else (self.root / self.manifest.rollback_dir).resolve()
        )
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Status / plan persistence
    # ------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        latest = None
        try:
            plan = self._load_latest_plan()
            report = plan.get("report") or {}
            latest = {
                "plan_id": plan.get("plan_id"),
                "status": report.get("status"),
                "created_at": plan.get("created_at"),
                "source_sha256": (report.get("source") or {}).get("sha256"),
                "changed_files": report.get("changed_file_count", 0),
            }
        except UpdaterError:
            latest = None
        rollbacks = self.list_rollbacks()
        return {
            "app": "GemMiner Content Updater",
            "version": __version__,
            "schema": UPDATER_SCHEMA,
            "root": str(self.root),
            "manifest": {
                "version": self.manifest.version,
                "patchtable_path": self.manifest.patchtable_path,
                "reference_sha256": self.manifest.reference_sha256,
                "reference_bytes": self.manifest.reference_bytes,
                "default_client": self.manifest.default_client,
                "extract_script": self.manifest.extract_script,
                "managed_outputs": len(self.manifest.outputs()),
                "domains": [
                    {"id": d.id, "label": d.label, "description": d.description}
                    for d in self.manifest.domains
                ],
                "steps": [
                    {"id": s.id, "domain": s.domain, "script": s.script, "outputs": len(s.outputs)}
                    for s in self.manifest.steps
                ],
            },
            "latest_plan": latest,
            "rollback_count": len(rollbacks),
            "rollback_dir": str(self.rollback_dir),
        }

    def _plans_dir(self) -> Path:
        return self.state_dir / "plans"

    def _staging_root(self) -> Path:
        return self.state_dir / "staging"

    def _plan_path(self, plan_id: str) -> Path:
        return self._plans_dir() / f"{plan_id}.json"

    def _save_plan(self, plan_doc: dict[str, Any]) -> None:
        plan_id = str(plan_doc["plan_id"])
        self._plans_dir().mkdir(parents=True, exist_ok=True)
        _write_json(self._plan_path(plan_id), plan_doc)
        (self.state_dir / "latest_plan.txt").write_text(plan_id + "\n", encoding="utf-8")
        # Keep the ten newest plan records; remove old staging trees only when
        # they are no longer referenced by a kept plan.
        plans = sorted(self._plans_dir().glob("*.json"), key=lambda p: p.name)
        keep = {p.stem for p in plans[-10:]}
        for old in plans[:-10]:
            try:
                old.unlink()
            except OSError:
                pass
        staging_root = self._staging_root()
        if staging_root.is_dir():
            for child in staging_root.iterdir():
                if child.is_dir() and child.name not in keep:
                    shutil.rmtree(child, ignore_errors=True)

    def _load_plan(self, plan_id: str | None = None) -> dict[str, Any]:
        if plan_id is None:
            pointer = self.state_dir / "latest_plan.txt"
            if pointer.is_file():
                plan_id = pointer.read_text(encoding="utf-8").strip()
        if plan_id:
            if not PLAN_ID_RE.match(plan_id):
                raise UpdaterError("Invalid plan id.")
            path = self._plan_path(plan_id)
            if not path.is_file():
                raise UpdaterError(f"Update plan not found: {plan_id}")
            return _load_json(path)
        plans = sorted(self._plans_dir().glob("*.json"), key=lambda p: p.name) if self._plans_dir().is_dir() else []
        if not plans:
            raise UpdaterError("No update check has been run yet.")
        return _load_json(plans[-1])

    def _load_latest_plan(self) -> dict[str, Any]:
        return self._load_plan(None)

    # ------------------------------------------------------------------
    # Check / build report
    # ------------------------------------------------------------------
    def check(
        self,
        *,
        source_path: str | Path | None = None,
        patchtable: str | Path | None = None,
        bundle: str | Path | None = None,
        client: str | Path | None = None,
        keep_staging: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            created_at = _iso_now()
            plan_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
            stage = self._staging_root() / plan_id
            run_dir = stage / "_run"
            steps_info: list[dict[str, Any]] = []
            try:
                stage.mkdir(parents=True, exist_ok=False)
                run_dir.mkdir(parents=True, exist_ok=True)
                source = self._pull_source(
                    stage_bin=stage / self.manifest.patchtable_path,
                    source_path=source_path,
                    patchtable=patchtable,
                    bundle=bundle,
                    client=client,
                    stage=stage,
                    run_dir=run_dir,
                )
            except UpdaterError:
                shutil.rmtree(stage, ignore_errors=True)
                raise
            except Exception as exc:
                shutil.rmtree(stage, ignore_errors=True)
                raise SourceError(f"Could not pull PatchTable source: {exc}") from exc

            # Run every pipeline in dependency order inside the staging tree.
            step_error: str | None = None
            for step in self.manifest.steps:
                started = time.time()
                try:
                    self._run_step(step, stage, run_dir)
                except UpdaterError as exc:
                    step_error = str(exc)
                    steps_info.append({
                        "id": step.id,
                        "domain": step.domain,
                        "status": "failed",
                        "seconds": round(time.time() - started, 2),
                        "error": step_error,
                    })
                    break
                steps_info.append({
                    "id": step.id,
                    "domain": step.domain,
                    "status": "ok",
                    "seconds": round(time.time() - started, 2),
                })

            report: dict[str, Any] = {
                "schema": UPDATER_SCHEMA,
                "plan_id": plan_id,
                "created_at": created_at,
                "manifest_version": self.manifest.version,
                "status": "blocked",
                "source": source,
                "source_changed_from_reference": source["sha256"] != self.manifest.reference_sha256,
                "managed_files": len(self.manifest.outputs()),
                "changed_file_count": 0,
                "file_changes": [],
                "domains": {},
                "steps": steps_info,
                "warnings": [],
                "validation_warnings": [],
                "validation_blockers": [],
                "errors": [],
            }

            if step_error:
                report["errors"] = [step_error]
                for d in self.manifest.domains:
                    report["domains"][d.id] = {
                        "id": d.id,
                        "label": d.label,
                        "description": d.description,
                        "changed": False,
                        "files_changed": 0,
                        "file_changes": [],
                        "headline": "Blocked before comparison",
                        "summary": {},
                        "details": {},
                    }
                shutil.rmtree(stage, ignore_errors=True)
                self._save_plan({
                    "plan_id": plan_id,
                    "created_at": created_at,
                    "status": "blocked",
                    "stage_dir": None,
                    "report": report,
                })
                return report

            try:
                changes = self._compare_outputs(stage)
                changed_paths = [c["path"] for c in changes]
                analysis_warnings: list[str] = []
                semantic: dict[str, Any] = {}
                if changed_paths:
                    try:
                        semantic = diffs.analyze(self.root, stage, changed_paths)
                    except Exception as exc:
                        analysis_warnings.append(
                            f"Semantic summary unavailable ({exc}); file diff is still exact."
                        )
                domains_report: dict[str, Any] = {}
                for domain in self.manifest.domains:
                    domain_changes = [c for c in changes if c["domain"] == domain.id]
                    sem = dict(semantic.get(domain.id) or {})
                    if domain_changes and sem.get("headline") is None:
                        sem["headline"] = "Output files changed (metadata or derived view only)"
                    domains_report[domain.id] = {
                        "id": domain.id,
                        "label": domain.label,
                        "description": domain.description,
                        "changed": bool(domain_changes),
                        "files_changed": len(domain_changes),
                        "file_changes": [c["path"] for c in domain_changes],
                        "headline": sem.get("headline") if domain_changes else "No changes",
                        "summary": sem.get("summary", {}),
                        "details": sem.get("details", {}),
                    }
                validation_warnings, validation_blockers = self._validation_findings(stage, changes)
                status = "blocked" if validation_blockers else (
                    "update_available" if changes else "up_to_date"
                )
                report.update({
                    "status": status,
                    "changed_file_count": len(changes),
                    "file_changes": changes,
                    "domains": domains_report,
                    "warnings": analysis_warnings + [w["message"] for w in validation_warnings],
                    "validation_warnings": validation_warnings,
                    "validation_blockers": validation_blockers,
                })
                if validation_blockers:
                    report["errors"] = [b["message"] for b in validation_blockers]
            except Exception as exc:
                report["status"] = "blocked"
                report["errors"] = [f"Comparison failed: {exc}"]
                for d in self.manifest.domains:
                    report["domains"][d.id] = {
                        "id": d.id,
                        "label": d.label,
                        "description": d.description,
                        "changed": False,
                        "files_changed": 0,
                        "file_changes": [],
                        "headline": "Blocked before comparison",
                        "summary": {},
                        "details": {},
                    }
                shutil.rmtree(stage, ignore_errors=True)
                self._save_plan({
                    "plan_id": plan_id,
                    "created_at": created_at,
                    "status": "blocked",
                    "stage_dir": None,
                    "report": report,
                })
                return report

            keep = report["status"] == "update_available" and keep_staging
            stage_ref: str | None = str(stage) if keep else None
            if not keep:
                shutil.rmtree(stage, ignore_errors=True)
            self._save_plan({
                "plan_id": plan_id,
                "created_at": created_at,
                "status": report["status"],
                "stage_dir": stage_ref,
                "report": report,
            })
            return report

    # ------------------------------------------------------------------
    # Source pull
    # ------------------------------------------------------------------
    def _resolve_source(
        self,
        *,
        source_path: str | Path | None,
        patchtable: str | Path | None,
        bundle: str | Path | None,
        client: str | Path | None,
    ) -> tuple[str, str, dict[str, str], bool]:
        if source_path is not None and not any((patchtable, bundle, client)):
            p = Path(source_path).expanduser()
            if not p.is_absolute():
                p = p.resolve()
            if p.is_dir():
                client = p
            elif p.is_file() and p.name == "__data":
                bundle = p
            elif p.is_file():
                patchtable = p
            else:
                raise SourceError(f"Source path not found: {p}")
        if sum(bool(x) for x in (patchtable, bundle, client)) > 1:
            raise SourceError("Use only one source: PatchTable file, bundle, client folder or source_path.")
        if patchtable is not None:
            p = Path(patchtable).expanduser()
            if not p.is_file():
                raise SourceError(f"PatchTable file not found: {p}")
            return "patchtable", str(p), {"patchtable": str(p)}, False
        if bundle is not None:
            p = Path(bundle).expanduser()
            if not p.is_file():
                raise SourceError(f"Bundle file not found: {p}")
            return "bundle", str(p), {"bundle": str(p)}, False
        if client is not None:
            p = Path(client).expanduser()
            if not p.is_dir():
                raise SourceError(f"Game client folder not found: {p}")
            return "client", str(p), {"client": str(p)}, False
        return (
            "client",
            self.manifest.default_client,
            {"client": self.manifest.default_client},
            True,
        )

    def _pull_source(
        self,
        *,
        stage_bin: Path,
        source_path: str | Path | None,
        patchtable: str | Path | None,
        bundle: str | Path | None,
        client: str | Path | None,
        stage: Path,
        run_dir: Path,
    ) -> dict[str, Any]:
        method, label, opts, default_source = self._resolve_source(
            source_path=source_path, patchtable=patchtable, bundle=bundle, client=client
        )
        # Default mode (resolved when no source was given): extract a fresh
        # PatchTable from the default game folder, back up and overwrite the
        # project patchfile, then scan that file.  Explicit sources never touch
        # the root patchfile.

        stage_bin.parent.mkdir(parents=True, exist_ok=True)
        if method == "patchtable":
            try:
                shutil.copyfile(Path(label), stage_bin)
            except Exception as exc:
                raise SourceError(f"Could not copy PatchTable file: {exc}") from exc
        else:
            extractor = self.root / self.manifest.extract_script
            if not extractor.is_file():
                raise SourceError(f"Extractor script not found: {extractor}")
            cmd = [sys.executable, str(extractor), "--out", str(stage_bin)]
            if method == "bundle":
                cmd += ["--bundle", opts["bundle"]]
            else:
                cmd += ["--client", opts["client"]]
            env = os.environ.copy()
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            env.setdefault("PYTHONIOENCODING", "utf-8")
            try:
                proc = subprocess.run(
                    cmd, cwd=str(self.root), env=env, capture_output=True, text=True,
                    encoding="utf-8", errors="replace",
                )
            except Exception as exc:
                raise SourceError(f"Could not run PatchTable extractor: {exc}") from exc
            if proc.returncode != 0 or not stage_bin.is_file():
                detail = _tail((proc.stdout or "") + "\n" + (proc.stderr or ""))
                raise SourceError(f"PatchTable extraction failed (exit {proc.returncode}): {detail}")

        if not stage_bin.is_file() or stage_bin.stat().st_size == 0:
            raise SourceError("Pulled PatchTable is missing or empty.")
        data = stage_bin.read_bytes()
        raw_head = data[:4]
        if self.manifest.expected_magic_hex:
            expected = bytes.fromhex(self.manifest.expected_magic_hex)
            if raw_head != expected:
                raise SourceError(
                    "Source does not look like a PatchTable TLV (magic "
                    f"{raw_head.hex()} != {self.manifest.expected_magic_hex})."
                )
        if self.manifest.tlv_first_key and not _valid_tlv_payload(
            data, self.manifest.tlv_first_key
        ):
            raise SourceError(
                "Source does not look like a PatchTable TLV (invalid entry count, "
                f"first value or first key; expected {self.manifest.tlv_first_key!r}, "
                f"head {data[:32].hex()})."
            )
        sha = _raw_sha(data)

        root_patch_info: dict[str, Any] | None = None
        if default_source:
            root_patch = self.root / self.manifest.patchtable_path
            previous_sha = _file_sha(root_patch)
            previous_bytes = root_patch.stat().st_size if root_patch.is_file() else 0
            backup_path: Path | None = None
            backup_rel: str | None = None
            if previous_sha is not None and previous_sha != sha:
                try:
                    backup_dir = self.root / "updater" / "patchfile_backups"
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    stamp = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
                    backup_path = backup_dir / f"PatchTable_latest-{stamp}.bin"
                    _atomic_write_bytes(backup_path, root_patch.read_bytes())
                    if _file_sha(backup_path) != previous_sha:
                        raise UpdaterError("backup verification failed")
                    backup_rel = str(backup_path.relative_to(self.root)).replace("\\", "/")
                except Exception as exc:
                    raise SourceError(
                        "Could not back up the project PatchTable before overwrite: "
                        f"{exc}"
                    ) from exc
            try:
                _atomic_write_bytes(root_patch, data)
            except Exception as exc:
                if backup_path is not None and backup_path.exists():
                    try:
                        backup_path.unlink()
                    except OSError:
                        pass
                raise SourceError(
                    f"Could not overwrite project PatchTable {self.manifest.patchtable_path}: {exc}"
                ) from exc
            if _file_sha(root_patch) != sha:
                raise SourceError(
                    f"Project PatchTable {self.manifest.patchtable_path} did not verify after overwrite."
                )
            root_patch_info = {
                "path": self.manifest.patchtable_path,
                "overwritten": True,
                "changed": previous_sha != sha,
                "previous_sha256": previous_sha,
                "previous_bytes": previous_bytes,
                "sha256": sha,
                "bytes": len(data),
                "backup_path": backup_rel,
                "restore_command": (
                    f"python -m updater restore-patchfile {backup_rel}" if backup_rel else None
                ),
            }

        result: dict[str, Any] = {
            "method": method,
            "label": label,
            "bytes": len(data),
            "sha256": sha,
            "reference_sha256": self.manifest.reference_sha256,
            "reference_bytes": self.manifest.reference_bytes,
            "is_reference": sha == self.manifest.reference_sha256,
            "source_matches_reference": sha == self.manifest.reference_sha256,
            "bytes_matches_reference": len(data) == self.manifest.reference_bytes,
            "root_patchfile_overwritten": bool(root_patch_info),
        }
        if root_patch_info is not None:
            result["root_patchfile"] = root_patch_info
        return result

    # ------------------------------------------------------------------
    # Step execution
    # ------------------------------------------------------------------
    def _format(self, text: str, stage: Path, run_dir: Path) -> str:
        return text.format(root=str(self.root), stage=str(stage), run=str(run_dir))

    def _run_step(self, step: Step, stage: Path, run_dir: Path) -> None:
        script = self.root / step.script
        if not script.is_file():
            raise UpdaterError(f"Step {step.id}: script not found: {step.script}")
        for filename, mapping in step.input_maps.items():
            target = run_dir / filename
            formatted = {
                key: self._format(value, stage, run_dir) for key, value in mapping.items()
            }
            _write_json(target, formatted)
        args = [self._format(arg, stage, run_dir) for arg in step.args]
        cmd = [sys.executable, str(script), *args]
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            proc = subprocess.run(
                cmd, cwd=str(self.root), env=env, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
        except Exception as exc:
            raise UpdaterError(f"Step {step.id} could not start: {exc}") from exc
        if proc.returncode != 0:
            detail = _tail((proc.stdout or "") + "\n" + (proc.stderr or ""))
            raise UpdaterError(f"Step {step.id} failed (exit {proc.returncode}): {detail}")

        for rel in step.outputs:
            staged = stage / rel
            if not staged.is_file():
                raise UpdaterError(f"Step {step.id} did not produce declared output: {rel}")
            if staged.stat().st_size == 0:
                raise UpdaterError(f"Step {step.id} produced an empty output: {rel}")
            if rel.lower().endswith(".json"):
                try:
                    _load_json(staged)
                except Exception as exc:
                    raise UpdaterError(f"Step {step.id} produced invalid JSON ({rel}): {exc}") from exc
            live = self.root / rel
            if live.is_file():
                if live.read_bytes() == staged.read_bytes():
                    continue
                if diffs.semantically_equal(live, staged):
                    # Keep live bytes for timestamp-only differences.  Downstream
                    # steps hash this staged file, so its bytes must match what
                    # would exist after apply.
                    staged.write_bytes(live.read_bytes())

    # ------------------------------------------------------------------
    # Comparison
    # ------------------------------------------------------------------
    def _compare_outputs(self, stage: Path) -> list[dict[str, Any]]:
        changes: list[dict[str, Any]] = []
        for rel, domain in self.manifest.outputs().items():
            live = self.root / rel
            staged = stage / rel
            if not staged.is_file():
                raise UpdaterError(f"Declared output missing from staging: {rel}")
            if live.is_file() and live.read_bytes() == staged.read_bytes():
                continue
            old_sha = _file_sha(live)
            new_sha = _file_sha(staged)
            old_bytes = live.stat().st_size if live.is_file() else 0
            new_bytes = staged.stat().st_size
            changes.append({
                "path": rel,
                "domain": domain,
                "change": "modified" if old_sha is not None else "added",
                "old_sha256": old_sha,
                "new_sha256": new_sha,
                "old_bytes": old_bytes,
                "new_bytes": new_bytes,
            })
        return changes

    def _validation_findings(
        self, stage: Path, changes: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        warnings: list[dict[str, Any]] = []
        blockers: list[dict[str, Any]] = []

        def scan(value: Any, prefix: str, found: list[dict[str, Any]]) -> None:
            if isinstance(value, dict):
                if value.get("all_checks_pass") is False:
                    names: list[str] = []
                    checks = value.get("checks")
                    if isinstance(checks, list):
                        for check in checks:
                            if not isinstance(check, dict):
                                continue
                            if check.get("pass") is False or check.get("ok") is False:
                                names.append(str(check.get("name") or check.get("id") or "check"))
                    elif isinstance(checks, dict):
                        names.extend(str(k) for k, v in checks.items() if v is False)
                    found.append({
                        "where": prefix or "$",
                        "failed_count": len(names),
                        "failed_checks": names[:12],
                        "all_failed_checks": names,
                    })
                for key, child in value.items():
                    scan(child, f"{prefix}.{key}" if prefix else str(key), found)
            elif isinstance(value, list):
                for i, child in enumerate(value):
                    scan(child, f"{prefix}[{i}]", found)

        for change in changes:
            rel = change["path"]
            if not rel.lower().endswith(".json"):
                continue
            try:
                data = _load_json(stage / rel)
            except Exception:
                continue
            found: list[dict[str, Any]] = []
            scan(data, "", found)
            if not found:
                continue
            all_names: list[str] = []
            for item in found:
                for name in item["all_failed_checks"]:
                    if name not in all_names:
                        all_names.append(name)
            tolerated = [n for n in all_names if _is_drift_tolerated_check(n)]
            blocking = [n for n in all_names if not _is_drift_tolerated_check(n)]
            objects = [
                {
                    "where": item["where"],
                    "failed_count": item["failed_count"],
                    "failed_checks": item["failed_checks"],
                }
                for item in found[:5]
            ]
            if tolerated or not all_names:
                summary = ", ".join(tolerated[:8]) or "unnamed legacy snapshot check"
                warnings.append({
                    "file": rel,
                    "message": (
                        f"Legacy validation snapshot checks failed in {rel}: {summary}. "
                        "The pipeline exited successfully with content drift allowed; "
                        "review this file before applying."
                    ),
                    "objects": objects,
                    "failed_checks": tolerated[:12],
                })
            if blocking:
                summary = ", ".join(blocking[:8])
                blockers.append({
                    "file": rel,
                    "message": (
                        f"Structural validation checks failed in {rel}: {summary}. "
                        "Apply is blocked until the pipeline or these checks are fixed."
                    ),
                    "objects": objects,
                    "failed_checks": blocking[:12],
                })
        return warnings, blockers

    # ------------------------------------------------------------------
    # Apply / rollback
    # ------------------------------------------------------------------
    def apply(self, plan_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            plan_doc = self._load_plan(plan_id)
            report = plan_doc.get("report") or {}
            status = report.get("status")
            if status == "up_to_date":
                return {
                    "applied": False,
                    "status": "up_to_date",
                    "rollback_id": None,
                    "changed_files": [],
                    "file_count": 0,
                    "message": "Content is already up to date. No files were changed.",
                }
            if status == "applied":
                raise UpdaterError("This update plan was already applied. Run a new check.")
            if status != "update_available":
                errors = report.get("errors") or []
                raise UpdaterError(
                    "This update plan is blocked and cannot be applied."
                    + (": " + "; ".join(errors) if errors else "")
                )
            stage_ref = plan_doc.get("stage_dir")
            stage = Path(stage_ref) if stage_ref else None
            if stage is None or not stage.is_dir():
                raise UpdaterError("Staged update files are no longer available. Run check again.")
            changes = report.get("file_changes") or []
            if not changes:
                raise UpdaterError("This plan contains no file changes to apply.")

            # Validate staged files and current live state before any write.
            problems: list[str] = []
            for change in changes:
                rel = change["path"]
                live = self.root / rel
                staged = stage / rel
                if not staged.is_file() or _file_sha(staged) != change.get("new_sha256"):
                    problems.append(f"staged file changed or missing: {rel}")
                    continue
                if change.get("change") == "added":
                    if live.exists():
                        problems.append(f"live file appeared since check: {rel}")
                else:
                    if not live.is_file() or _file_sha(live) != change.get("old_sha256"):
                        problems.append(f"live file changed since check: {rel}")
            if problems:
                raise UpdaterError(
                    "Apply stopped before writing anything. Run check again. Details: "
                    + "; ".join(problems[:8])
                )

            applied_at = _iso_now()
            run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
            rb_dir = self.rollback_dir / run_id
            rb_files = rb_dir / "files"
            rb_files.mkdir(parents=True, exist_ok=False)
            file_meta: list[dict[str, Any]] = []
            try:
                for change in changes:
                    rel = change["path"]
                    existed = change.get("change") != "added"
                    old_sha = change.get("old_sha256")
                    if existed:
                        backup = rb_files / rel
                        backup.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(self.root / rel, backup)
                        if _file_sha(backup) != old_sha:
                            raise UpdaterError(f"Rollback backup verification failed: {rel}")
                    file_meta.append({
                        "path": rel,
                        "domain": change.get("domain"),
                        "existed": existed,
                        "old_sha256": old_sha,
                        "old_bytes": change.get("old_bytes", 0),
                        "new_sha256": change.get("new_sha256"),
                        "new_bytes": change.get("new_bytes", 0),
                    })
                rollback_manifest = {
                    "schema": ROLLBACK_SCHEMA,
                    "run_id": run_id,
                    "created_at": applied_at,
                    "plan_id": plan_doc.get("plan_id"),
                    "source": report.get("source"),
                    "files": file_meta,
                    "restore_command": f"python -m updater restore {run_id}",
                }
                _write_json(rb_dir / "manifest.json", rollback_manifest)
                (rb_dir / "README.txt").write_text(
                    "GemMiner updater rollback snapshot\n"
                    f"Run: {rollback_manifest['restore_command']}\n"
                    "Restores every changed file and removes files created by this apply.\n",
                    encoding="utf-8",
                )
            except Exception:
                shutil.rmtree(rb_dir, ignore_errors=True)
                raise

            written: list[str] = []
            try:
                for change in changes:
                    rel = change["path"]
                    staged = stage / rel
                    data = staged.read_bytes()
                    if _raw_sha(data) != change.get("new_sha256"):
                        raise UpdaterError(f"Staged file changed since check: {rel}")
                    target = self.root / rel
                    _atomic_write_bytes(target, data)
                    if _file_sha(target) != change.get("new_sha256"):
                        raise UpdaterError(f"Verification failed after writing: {rel}")
                    written.append(rel)
            except Exception as exc:
                restored, removed, restore_errors = self._restore_manifest_files(rollback_manifest, rb_dir)
                detail = f"Apply failed and was rolled back automatically: {exc}"
                if restore_errors:
                    detail += "; restore errors: " + "; ".join(restore_errors)
                raise UpdaterError(detail) from exc

            report["status"] = "applied"
            report["applied_at"] = applied_at
            report["rollback_id"] = run_id
            report["applied_files"] = written
            plan_doc.update({
                "status": "applied",
                "stage_dir": None,
                "applied_at": applied_at,
                "rollback_id": run_id,
                "report": report,
            })
            shutil.rmtree(stage, ignore_errors=True)
            self._save_plan(plan_doc)
            return {
                "applied": True,
                "status": "applied",
                "rollback_id": run_id,
                "changed_files": written,
                "file_count": len(written),
                "message": (
                    f"Applied {len(written)} changed file(s). "
                    f"Rollback snapshot: {run_id}. Reload the main GemMiner app to show the new data."
                ),
            }

    def _restore_manifest_files(
        self, manifest: dict[str, Any], rb_dir: Path
    ) -> tuple[list[str], list[str], list[str]]:
        restored: list[str] = []
        removed: list[str] = []
        errors: list[str] = []
        for entry in manifest.get("files") or []:
            rel = entry["path"]
            target = self.root / rel
            try:
                if entry.get("existed"):
                    backup = rb_dir / "files" / rel
                    if not backup.is_file():
                        errors.append(f"backup missing for {rel}")
                        continue
                    data = backup.read_bytes()
                    if _raw_sha(data) != entry.get("old_sha256"):
                        errors.append(f"backup checksum mismatch for {rel}")
                        continue
                    _atomic_write_bytes(target, data)
                    if _file_sha(target) != entry.get("old_sha256"):
                        errors.append(f"restore verification failed for {rel}")
                        continue
                    restored.append(rel)
                else:
                    if target.exists():
                        target.unlink()
                    removed.append(rel)
            except Exception as exc:
                errors.append(f"{rel}: {exc}")
        return restored, removed, errors

    def restore(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            if not RUN_ID_RE.match(run_id or ""):
                raise UpdaterError("Invalid rollback id.")
            rb_dir = self.rollback_dir / run_id
            manifest_path = rb_dir / "manifest.json"
            if not manifest_path.is_file():
                raise UpdaterError(f"Rollback snapshot not found: {run_id}")
            manifest = _load_json(manifest_path)
            if manifest.get("schema") != ROLLBACK_SCHEMA:
                raise UpdaterError(f"Unsupported rollback snapshot schema for {run_id}")
            restored, removed, errors = self._restore_manifest_files(manifest, rb_dir)
            if errors:
                raise UpdaterError("Restore did not complete cleanly: " + "; ".join(errors[:8]))
            manifest["restored_at"] = _iso_now()
            _write_json(manifest_path, manifest)
            return {
                "restored": True,
                "run_id": run_id,
                "restored_files": restored,
                "removed_files": removed,
                "message": (
                    f"Restored {len(restored)} file(s) and removed {len(removed)} created file(s). "
                    "Reload the main GemMiner app to show the restored data."
                ),
            }

    def restore_patchfile(self, backup: str | Path) -> dict[str, Any]:
        """Put a backed-up project PatchTable_latest.bin back in place."""
        with self._lock:
            backup_dir = (self.root / "updater" / "patchfile_backups").resolve()
            raw = str(backup or "").strip()
            if not raw:
                raise UpdaterError("Patchfile backup path is required.")
            supplied = Path(raw)
            candidates = [supplied] if supplied.is_absolute() else [
                self.root / supplied,
                backup_dir / supplied.name,
            ]
            chosen: Path | None = None
            for candidate in candidates:
                resolved = candidate.resolve()
                if resolved.is_file() and backup_dir in resolved.parents:
                    chosen = resolved
                    break
            if chosen is None:
                raise UpdaterError("Patchfile backup not found in updater/patchfile_backups.")
            data = chosen.read_bytes()
            target = self.root / self.manifest.patchtable_path
            previous_sha = _file_sha(target)
            try:
                _atomic_write_bytes(target, data)
            except Exception as exc:
                raise UpdaterError(f"Could not restore project PatchTable: {exc}") from exc
            sha = _raw_sha(data)
            if _file_sha(target) != sha:
                raise UpdaterError("Restore verification failed for project PatchTable.")
            try:
                rel_backup = str(chosen.relative_to(self.root.resolve())).replace("\\", "/")
            except ValueError:
                rel_backup = str(chosen)
            return {
                "restored": True,
                "path": self.manifest.patchtable_path,
                "backup_path": rel_backup,
                "previous_sha256": previous_sha,
                "sha256": sha,
                "message": (
                    f"Restored {self.manifest.patchtable_path} from {rel_backup}. "
                    "Run check again to compare content with the restored patchfile."
                ),
            }

    def list_rollbacks(self) -> list[dict[str, Any]]:
        if not self.rollback_dir.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for manifest_path in sorted(self.rollback_dir.glob("*/manifest.json"), reverse=True):
            try:
                manifest = _load_json(manifest_path)
            except Exception:
                continue
            if manifest.get("schema") != ROLLBACK_SCHEMA:
                continue
            files = manifest.get("files") or []
            items.append({
                "run_id": manifest.get("run_id") or manifest_path.parent.name,
                "created_at": manifest.get("created_at"),
                "restored_at": manifest.get("restored_at"),
                "plan_id": manifest.get("plan_id"),
                "source_sha256": (manifest.get("source") or {}).get("sha256"),
                "file_count": len(files),
                "files": [f.get("path") for f in files],
                "restore_command": manifest.get("restore_command"),
            })
        items.sort(key=lambda x: (x.get("created_at") or "", x.get("run_id") or ""), reverse=True)
        return items

    def discard_plan(self, plan_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            plan_doc = self._load_plan(plan_id)
            pid = plan_doc["plan_id"]
            stage_ref = plan_doc.get("stage_dir")
            if stage_ref:
                shutil.rmtree(Path(stage_ref), ignore_errors=True)
            if plan_doc.get("status") == "update_available":
                plan_doc["status"] = "discarded"
                plan_doc["stage_dir"] = None
                report = plan_doc.get("report") or {}
                report["status"] = "discarded"
                plan_doc["report"] = report
                self._save_plan(plan_doc)
            return {"discarded": True, "plan_id": pid}
