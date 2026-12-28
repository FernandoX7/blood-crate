#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Apple notarytool submission/log inspection, stapling, Gatekeeper checks, and sanitized result JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

sys.dont_write_bytecode = True

from macos_security import (  # noqa: E402
    DIAGNOSTIC_CODES,
    PEM_MARKER,
    RunnerFn,
    SigningError,
)

HOME_PREFIXES = (chr(47) + "Users" + chr(47), chr(47) + "home" + chr(47))


def submit_and_inspect_notary(
    artifact: Path,
    notary_key_path: Path,
    key_id: str,
    issuer_id: str,
    work_dir: Path,
    kind: str,
    runner: RunnerFn,
) -> dict[str, Any]:
    """Submits artifact to Apple notarytool, waits, fetches log JSON, and asserts Accepted + 0 errors."""
    fail_code = "ERR_NOTARY_APP_FAILED" if kind == "app" else "ERR_NOTARY_DMG_FAILED"
    log_code = "ERR_NOTARY_APP_LOG_REJECTED" if kind == "app" else "ERR_NOTARY_DMG_LOG_REJECTED"

    submit_proc = runner(
        [
            "/usr/bin/xcrun",
            "notarytool",
            "submit",
            str(artifact),
            "--key",
            str(notary_key_path),
            "--key-id",
            key_id,
            "--issuer",
            issuer_id,
            "--wait",
            "--timeout",
            "30m",
            "--output-format",
            "json",
        ]
    )
    if submit_proc.returncode != 0:
        raise SigningError(fail_code, f"notary_submit_{kind}")

    try:
        submit_data = json.loads(submit_proc.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise SigningError(fail_code, f"notary_submit_json_{kind}") from exc

    sub_id = str(submit_data.get("id", "")).strip()
    sub_status = str(submit_data.get("status", "")).strip()
    if not sub_id:
        raise SigningError(fail_code, f"notary_missing_id_{kind}")

    log_path = work_dir / f"notary-log-{kind}.json"
    log_proc = runner(
        [
            "/usr/bin/xcrun",
            "notarytool",
            "log",
            "--key",
            str(notary_key_path),
            "--key-id",
            key_id,
            "--issuer",
            issuer_id,
            sub_id,
            str(log_path),
        ]
    )
    if log_proc.returncode != 0 or not log_path.is_file():
        raise SigningError(log_code, f"notary_log_fetch_{kind}")

    try:
        log_data = json.loads(log_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SigningError(log_code, f"notary_log_parse_{kind}") from exc

    log_status = str(log_data.get("status", "")).strip()
    issues = log_data.get("issues") or []
    error_count = 0
    warning_count = 0
    if isinstance(issues, list):
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            sev = str(issue.get("severity", "")).lower()
            if sev == "error":
                error_count += 1
            elif sev == "warning":
                warning_count += 1

    if sub_status != "Accepted" or log_status != "Accepted" or error_count > 0:
        raise SigningError(log_code, f"notary_rejected_{kind}")

    return {
        "submission_id": sub_id,
        "status": "Accepted",
        "warning_count": warning_count,
    }


def staple_and_validate(target: Path, kind: str, runner: RunnerFn) -> None:
    err_code = "ERR_STAPLE_APP_FAILED" if kind == "app" else "ERR_STAPLE_DMG_FAILED"
    st = runner(["/usr/bin/xcrun", "stapler", "staple", str(target)])
    if st.returncode != 0:
        raise SigningError(err_code, f"staple_{kind}")
    val = runner(["/usr/bin/xcrun", "stapler", "validate", str(target)])
    if val.returncode != 0:
        raise SigningError(err_code, f"staple_validate_{kind}")


def assess_gatekeeper(
    target: Path,
    kind: str,
    runner: RunnerFn,
    syspolicy_bin: Path = Path("/usr/bin/syspolicy_check"),
) -> bool:
    """Runs spctl assessment and, for .app on macOS 14+, syspolicy_check distribution."""
    err_code = "ERR_STAPLE_APP_FAILED" if kind == "app" else "ERR_STAPLE_DMG_FAILED"
    if kind == "app":
        sp = runner(["/usr/sbin/spctl", "--assess", "--type", "execute", "--verbose=4", str(target)])
        if sp.returncode != 0:
            raise SigningError(err_code, "spctl_app")
        if syspolicy_bin.is_file():
            pol = runner([str(syspolicy_bin), "distribution", str(target)])
            if pol.returncode != 0:
                raise SigningError(err_code, "syspolicy_check_distribution")
            return True
        return False

    sp = runner(
        [
            "/usr/sbin/spctl",
            "--assess",
            "--type",
            "open",
            "--context",
            "context:primary-signature",
            "--verbose=4",
            str(target),
        ]
    )
    if sp.returncode != 0:
        raise SigningError(err_code, "spctl_dmg")
    return False


def build_sanitized_result(
    code: str,
    stage: str,
    version: str,
    team_id: str,
    app_notary: dict[str, Any] | None = None,
    dmg_notary: dict[str, Any] | None = None,
    dmg_name: str = "",
    dmg_sha256: str = "",
    zip_name: str = "",
    zip_sha256: str = "",
    syspolicy_checked: bool = False,
    byte_equality_verified: bool = False,
) -> dict[str, Any]:
    safe_code = code if code in DIAGNOSTIC_CODES else "ERR_INTERNAL"
    safe_stage = "".join(ch for ch in stage if ch.isalnum() or ch in ("_", "-"))[:64]
    payload: dict[str, Any] = {
        "schema_version": 1,
        "status": "ok" if safe_code == "OK" else "error",
        "diagnostic_code": safe_code,
        "stage": safe_stage,
        "version": version,
        "team_id": team_id,
        "syspolicy_distribution_verified": bool(syspolicy_checked),
        "mounted_dmg_app_byte_equal": bool(byte_equality_verified),
        "artifacts": {},
        "notarization": {},
    }
    if dmg_name and dmg_sha256:
        payload["artifacts"]["dmg"] = {"filename": Path(dmg_name).name, "sha256": dmg_sha256}
    if zip_name and zip_sha256:
        payload["artifacts"]["zip"] = {"filename": Path(zip_name).name, "sha256": zip_sha256}
    if app_notary:
        payload["notarization"]["app"] = {
            "submission_id": str(app_notary.get("submission_id", "")),
            "status": str(app_notary.get("status", "")),
            "warning_count": int(app_notary.get("warning_count", 0)),
        }
    if dmg_notary:
        payload["notarization"]["dmg"] = {
            "submission_id": str(dmg_notary.get("submission_id", "")),
            "status": str(dmg_notary.get("status", "")),
            "warning_count": int(dmg_notary.get("warning_count", 0)),
        }
    return payload


def write_sanitized_result(out_path: Path, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if PEM_MARKER in text or any(pfx in text for pfx in HOME_PREFIXES):
        raise SigningError("ERR_INTERNAL", "sanitized_result_leak_guard")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.parent / f".{out_path.name}.tmp.{os.getpid()}"
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, out_path)
