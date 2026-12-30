#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Inside-out Developer ID codesigning, Sparkle 2.10.1 checks, entitlements, and byte-equality."""

from __future__ import annotations

import os
from pathlib import Path
import plistlib
import re
import stat
import sys

sys.dont_write_bytecode = True

from macos_security import RunnerFn, SHA1_RE, SigningError, sha256_file  # noqa: E402
from macos_sparkle import (  # noqa: E402
    APP_ID,
    EXPECTED_MACHO_RELS,
    SPARKLE_AUTOUPDATE,
    SPARKLE_BIN,
    SPARKLE_ROOT,
    SPARKLE_SIGN_STEPS,
    SPARKLE_UPDATER_APP,
    SPARKLE_UPDATER_BIN,
    validate_info_plist,
    verify_sparkle_bundle_layout,
)

MACHO_MAGICS = frozenset(
    {
        b"\xfe\xed\xfa\xce",
        b"\xce\xfa\xed\xfe",
        b"\xfe\xed\xfa\xcf",
        b"\xcf\xfa\xed\xfe",
        b"\xca\xfe\xba\xbe",
        b"\xbe\xba\xfe\xca",
    }
)

VMM_REL = "Contents/MacOS/bloodcrate-vmm"
VMM_REQUIRED_ENTITLEMENTS: dict[str, object] = {
    "com.apple.security.virtualization": True,
}

# Expected codesign Identifiers on nested bundles and main Mach-O targets.
EXPECTED_SIGN_IDENTIFIERS: dict[str, str] = {
    SPARKLE_AUTOUPDATE: "org.sparkle-project.Sparkle.Autoupdate",
    SPARKLE_UPDATER_BIN: "org.sparkle-project.Sparkle.Updater",
    SPARKLE_UPDATER_APP: "org.sparkle-project.Sparkle.Updater",
    SPARKLE_BIN: "org.sparkle-project.Sparkle",
    SPARKLE_ROOT: "org.sparkle-project.Sparkle",
    "Contents/MacOS/bloodcrate-gui": APP_ID,
    ".": APP_ID,
}

RUNTIME_FLAG_RE = re.compile(r"flags=.*runtime")


def is_macho_file(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            magic = fh.read(4)
        return magic in MACHO_MAGICS
    except OSError:
        return False


def discover_macho_binaries(app_path: Path) -> set[str]:
    found: set[str] = set()
    for dirpath, _, filenames in os.walk(app_path, followlinks=False):
        dp = Path(dirpath)
        for fname in filenames:
            p = dp / fname
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode):
                continue
            if is_macho_file(p):
                found.add(p.relative_to(app_path).as_posix())
    return found


def verify_macho_inventory(app_path: Path, *, allow_loopback_feed: bool = False) -> None:
    found = discover_macho_binaries(app_path)
    if found != EXPECTED_MACHO_RELS:
        raise SigningError("ERR_UNEXPECTED_MACHO", "macho_inventory")
    try:
        verify_sparkle_bundle_layout(app_path, check_arm64=True)
        info = plistlib.loads((app_path / "Contents" / "Info.plist").read_bytes())
        validate_info_plist(info, allow_loopback_feed=allow_loopback_feed)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        raise SigningError("ERR_UNEXPECTED_MACHO", "sparkle_layout_or_plist") from exc


def sign_app_inside_out(
    app_path: Path,
    identity_sha1: str,
    keychain_path: Path,
    vmm_entitlements: Path,
    runner: RunnerFn,
) -> None:
    if not SHA1_RE.match(identity_sha1):
        raise SigningError("ERR_INVALID_ARGS", "identity_sha1")
    if not vmm_entitlements.is_file():
        raise SigningError("ERR_INVALID_ARGS", "vmm_entitlements")
    verify_macho_inventory(app_path)

    base = [
        "/usr/bin/codesign",
        "--force",
        "--sign",
        identity_sha1.upper(),
        "--keychain",
        str(keychain_path),
        "--options",
        "runtime",
        "--timestamp",
    ]
    targets: list[tuple[str, list[str]]] = []
    for stage, rel, expected_id, explicit_id in SPARKLE_SIGN_STEPS:
        cmd = [*base]
        if explicit_id:
            cmd.extend(["--identifier", expected_id])
        cmd.append(str(app_path / rel))
        targets.append((stage, cmd))

    targets.extend(
        [
            ("sign_vmm", [*base, "--entitlements", str(vmm_entitlements), str(app_path / VMM_REL)]),
            ("sign_daemon", [*base, str(app_path / "Contents/MacOS/bloodcrate-daemon")]),
            ("sign_bcrate", [*base, str(app_path / "Contents/MacOS/bcrate")]),
            ("sign_bundle", [*base, str(app_path)]),
        ]
    )
    for stage, cmd in targets:
        proc = runner(cmd)
        if proc.returncode != 0:
            raise SigningError("ERR_CODESIGN_FAILED", stage)


def parse_entitlements_xml(raw: str) -> dict[str, object]:
    text = raw.strip()
    if not text:
        return {}
    xml_start = text.find("<?xml")
    if xml_start < 0:
        xml_start = text.find("<plist")
    if xml_start < 0:
        raise SigningError("ERR_ENTITLEMENT_VIOLATION", "entitlements_xml_missing")
    payload = text[xml_start:].encode("utf-8")
    try:
        parsed = plistlib.loads(payload)
    except Exception as exc:
        raise SigningError("ERR_ENTITLEMENT_VIOLATION", "entitlements_xml_parse") from exc
    if not isinstance(parsed, dict):
        raise SigningError("ERR_ENTITLEMENT_VIOLATION", "entitlements_not_dict")
    return parsed


def _verify_codesign_metadata(
    target: Path,
    expected_team_id: str,
    require_runtime: bool,
    runner: RunnerFn,
    stage: str,
    expected_identifier: str | None = None,
) -> None:
    disp = runner(["/usr/bin/codesign", "--display", "--verbose=4", str(target)])
    if disp.returncode != 0:
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"{stage}_display")
    info = f"{disp.stdout}\n{disp.stderr}"
    info_lines = set(info.splitlines())
    if "Signature=adhoc" in info_lines:
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"{stage}_adhoc_forbidden")
    if f"TeamIdentifier={expected_team_id}" not in info_lines:
        raise SigningError("ERR_IDENTITY_MISMATCH", f"{stage}_team_id")
    if not any(ln.startswith("Authority=Developer ID Application:") for ln in info_lines):
        raise SigningError("ERR_IDENTITY_MISMATCH", f"{stage}_authority")
    if not any(ln.startswith("Timestamp=") for ln in info_lines):
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"{stage}_timestamp")
    if require_runtime and not RUNTIME_FLAG_RE.search(info):
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"{stage}_hardened_runtime")
    if expected_identifier is not None and f"Identifier={expected_identifier}" not in info_lines:
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"{stage}_identifier")


def verify_app_signatures_and_entitlements(
    app_path: Path,
    expected_team_id: str,
    runner: RunnerFn,
) -> None:
    verify_macho_inventory(app_path)
    deep = runner(["/usr/bin/codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_path)])
    if deep.returncode != 0:
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", "verify_deep_bundle")

    for bundle_rel in (SPARKLE_UPDATER_APP, SPARKLE_ROOT, "."):
        target = app_path if bundle_rel == "." else (app_path / bundle_rel)
        label = "app_bundle" if bundle_rel == "." else Path(bundle_rel).name
        strict = runner(["/usr/bin/codesign", "--verify", "--strict", "--verbose=2", str(target)])
        if strict.returncode != 0:
            raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"verify_{label}")
        _verify_codesign_metadata(
            target,
            expected_team_id,
            require_runtime=True,
            runner=runner,
            stage=label,
            expected_identifier=EXPECTED_SIGN_IDENTIFIERS.get(bundle_rel),
        )

    for rel in sorted(EXPECTED_MACHO_RELS):
        target = app_path / rel
        label = Path(rel).name
        strict = runner(["/usr/bin/codesign", "--verify", "--strict", "--verbose=2", str(target)])
        if strict.returncode != 0:
            raise SigningError("ERR_CODESIGN_VERIFY_FAILED", f"verify_{label}")
        _verify_codesign_metadata(
            target,
            expected_team_id,
            require_runtime=True,
            runner=runner,
            stage=label,
            expected_identifier=EXPECTED_SIGN_IDENTIFIERS.get(rel),
        )

        ent_proc = runner(["/usr/bin/codesign", "--display", "--entitlements", "-", "--xml", str(target)])
        if ent_proc.returncode != 0:
            raise SigningError("ERR_ENTITLEMENT_VIOLATION", f"entitlements_read_{label}")
        ent_dict = parse_entitlements_xml(ent_proc.stdout)
        if rel == VMM_REL:
            if ent_dict != VMM_REQUIRED_ENTITLEMENTS:
                raise SigningError("ERR_ENTITLEMENT_VIOLATION", "vmm_entitlements_mismatch")
        else:
            if ent_dict != {}:
                raise SigningError("ERR_ENTITLEMENT_VIOLATION", f"unexpected_entitlements_{label}")


def sign_and_verify_dmg(
    dmg_path: Path,
    identity_sha1: str,
    expected_team_id: str,
    keychain_path: Path,
    runner: RunnerFn,
) -> None:
    if not SHA1_RE.match(identity_sha1):
        raise SigningError("ERR_INVALID_ARGS", "dmg_identity")
    sign_proc = runner(
        [
            "/usr/bin/codesign",
            "--force",
            "--sign",
            identity_sha1.upper(),
            "--keychain",
            str(keychain_path),
            "--timestamp",
            str(dmg_path),
        ]
    )
    if sign_proc.returncode != 0:
        raise SigningError("ERR_CODESIGN_FAILED", "sign_dmg")
    ver_proc = runner(["/usr/bin/codesign", "--verify", "--strict", "--verbose=2", str(dmg_path)])
    if ver_proc.returncode != 0:
        raise SigningError("ERR_CODESIGN_VERIFY_FAILED", "verify_dmg")
    _verify_codesign_metadata(dmg_path, expected_team_id, require_runtime=False, runner=runner, stage="dmg")


def _snapshot_tree(root: Path) -> dict[str, tuple[str, str]]:
    entries: dict[str, tuple[str, str]] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for dname in dirnames:
            p = dp / dname
            rel = p.relative_to(root).as_posix()
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o555) != 0o555 or (mode & 0o002) != 0:
                    raise SigningError("ERR_BYTE_EQUALITY_MISMATCH", "app_symlink_mode")
                entries[rel] = (f"symlink:{oct(mode)}", os.readlink(p))
            else:
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o555) != 0o555 or (mode & 0o002) != 0:
                    raise SigningError("ERR_BYTE_EQUALITY_MISMATCH", "app_dir_mode")
                entries[rel] = (f"dir:{oct(mode)}", "")
        for fname in filenames:
            p = dp / fname
            rel = p.relative_to(root).as_posix()
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o555) != 0o555 or (mode & 0o002) != 0:
                    raise SigningError("ERR_BYTE_EQUALITY_MISMATCH", "app_symlink_mode")
                entries[rel] = (f"symlink:{oct(mode)}", os.readlink(p))
            elif stat.S_ISREG(st.st_mode):
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o444) != 0o444 or (mode & 0o002) != 0:
                    raise SigningError("ERR_BYTE_EQUALITY_MISMATCH", "app_file_mode")
                entries[rel] = (f"file:{oct(mode)}", sha256_file(p))
            else:
                entries[rel] = ("other", str(stat.S_IFMT(st.st_mode)))
    return entries


def compare_app_trees_byte_for_byte(app_a: Path, app_b: Path) -> None:
    """Asserts two .app bundles are byte-for-byte identical in paths, symlinks, exec bits, and contents."""
    snap_a = _snapshot_tree(app_a)
    snap_b = _snapshot_tree(app_b)
    if snap_a != snap_b:
        raise SigningError("ERR_BYTE_EQUALITY_MISMATCH", "app_zip_vs_dmg")
