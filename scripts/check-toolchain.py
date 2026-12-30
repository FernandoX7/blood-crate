#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""BloodCrate toolchain pin, deployment target, and version-parametric prompt sensor."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.parse

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent

SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
SEMVER_INLINE_RE = re.compile(r"\b(\d+\.\d+\.\d+)\b")
TOOLCHAIN_PIN_RE = re.compile(r'\btoolchain\s*:\s*"(\d+\.\d+\.\d+)"')
BLOOD_DOC_VER_RE = re.compile(r"\bBlood\s+`?(\d+\.\d+\.\d+)`?")
HARDCODED_BLOOD_VER_RE = re.compile(r"(?<![0-9A-Za-z_])v?0\.0\.\d+\b")
PLIST_MINOS_RE = re.compile(
    r"<key>\s*LSMinimumSystemVersion\s*</key>\s*<string>\s*([0-9]+(?:\.[0-9]+)*)\s*</string>"
)
CASK_MACOS_RE = re.compile(r"depends_on\s+macos:\s*:([a-z0-9_]+)")
CASK_VER_RE = re.compile(r'^\s*version\s+"([^"]+)"\s*$', re.MULTILINE)
CORE_VERSION_RE = re.compile(r'^pub\s+const\s+VERSION\s*:\s*str\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
PKG_VERSION_RE = re.compile(r'^\s*version\s*:\s*"([^"]+)"\s*$', re.MULTILINE)
CLI_VERSION_RE = re.compile(r'@cli\.Command\([^\n]*\bversion\s*:\s*"([^"]+)"')
CLI_RUN_AS_CORE_VER_RE = re.compile(r'\bcli\.run_as\b[^\n]*bloodcrate_core\.VERSION\b')
LOCK_URL_RE = re.compile(r'^\s*url\s*:\s*"([^"]+)"\s*$', re.MULTILINE)
LOCK_COMMIT_RE = re.compile(r'^\s*commit\s*:\s*"([0-9a-f]{7,64})"\s*$', re.MULTILINE)
LOCK_VER_RE = re.compile(r'^\s*version\s*:\s*"([^"]+)"\s*$', re.MULTILINE)
L10N_I18N_TAG_RE = re.compile(r'\bname\s*:\s*"i18n"[^}]*\btag\s*:\s*"v(\d+\.\d+\.\d+)"', re.DOTALL)
WORKSPACE_MEMBERS_RE = re.compile(r'\bmembers\s*:\s*\[([^\]]*)\]', re.DOTALL)
WORKFLOW_BLOOD_VER_RE = re.compile(r'^\s*BLOOD_VERSION\s*:\s*["\']?(\d+\.\d+\.\d+)["\']?\s*$', re.MULTILINE)
BLOOD_CLI_VER_RE = re.compile(r"\bblood\s+(\d+\.\d+\.\d+)\b")
DEFAULT_TC_RE = re.compile(r"^\s*\*?\s*(\d+\.\d+\.\d+)\s+\(default\)\s*$", re.MULTILINE)

MACOS_CODENAMES: dict[int, tuple[str, str]] = {
    13: ("ventura", "Ventura"),
    14: ("sonoma", "Sonoma"),
    15: ("sequoia", "Sequoia"),
    26: ("tahoe", "Tahoe"),
}
MIN_REQUIRED_MACOS_MAJOR = 15


def parse_semver(ver: str) -> tuple[int, int, int] | None:
    m = SEMVER_RE.match(ver.strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def read_workspace_pin(root: Path, errors: list[str]) -> str | None:
    ws = root / "workspace.blood"
    if not ws.is_file():
        errors.append("workspace.blood: missing workspace manifest")
        return None
    m = TOOLCHAIN_PIN_RE.search(ws.read_text(encoding="utf-8"))
    if not m:
        errors.append("workspace.blood: missing valid `toolchain: \"X.Y.Z\"` pin")
        return None
    return m.group(1)


def _is_github_repo_url(raw_url: str, owner: str, repo: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(raw_url.strip())
    except ValueError:
        return False
    return (
        parsed.scheme.lower() == "https"
        and parsed.hostname == "github.com"
        and parsed.username is None
        and parsed.password is None
        and parsed.port is None
        and parsed.path in (f"/{owner}/{repo}.git", f"/{owner}/{repo}")
        and not parsed.query
        and not parsed.fragment
    )


def check_package_lock(root: Path, pin: str, errors: list[str]) -> None:
    lock_path = root / "package.lock"
    if not lock_path.is_file():
        errors.append("package.lock: missing lockfile")
        return
    text = lock_path.read_text(encoding="utf-8")
    blocks = text.split("LockedDep {")[1:]
    expected_ref = f"refs/tags/v{pin}"
    blood_ref_count = 0
    blood_commits: dict[str, str] = {}
    i18n_lock: tuple[str | None, str | None] | None = None
    for block in blocks:
        body = block.split("}", 1)[0]
        m_url = LOCK_URL_RE.search(body)
        if not m_url:
            continue
        dep_url = m_url.group(1)
        m_name = re.search(r'^\s*name\s*:\s*"([^"]+)"\s*$', body, re.MULTILINE)
        dep_name = m_name.group(1) if m_name else "<unknown>"
        m_ref = re.search(r'^\s*ref\s*:\s*"([^"]+)"\s*$', body, re.MULTILINE)
        m_commit = LOCK_COMMIT_RE.search(body)
        m_ver = LOCK_VER_RE.search(body)
        if _is_github_repo_url(dep_url, "anomalyco", "blood"):
            if m_commit:
                blood_commits[dep_name] = m_commit.group(1)
            if m_ref:
                blood_ref_count += 1
                if m_ref.group(1) != expected_ref:
                    errors.append(
                        f"package.lock: Blood dep `{dep_name}` ref `{m_ref.group(1)}` != `{expected_ref}`"
                    )
        elif dep_name == "i18n" and _is_github_repo_url(dep_url, "FernandoX7", "blood-i18n"):
            i18n_lock = (m_ver.group(1) if m_ver else None, m_ref.group(1) if m_ref else None)
    if blood_ref_count == 0:
        errors.append("package.lock: found zero pinned Blood dependency `ref:` entries")
    unique_commits = set(blood_commits.values())
    if len(unique_commits) > 1:
        summary = ", ".join(f"{k}={v[:12]}" for k, v in sorted(blood_commits.items()))
        errors.append(f"package.lock: Blood dependency commit drift detected ({summary})")

    l10n_pkg = root / "pkg" / "l10n" / "package.blood"
    if l10n_pkg.is_file():
        m_tag = L10N_I18N_TAG_RE.search(l10n_pkg.read_text(encoding="utf-8"))
        if not m_tag:
            errors.append("pkg/l10n/package.blood: missing `i18n` git tag pin `vX.Y.Z`")
        else:
            want_ver = m_tag.group(1)
            want_ref = f"refs/tags/v{want_ver}"
            if i18n_lock is None:
                errors.append("package.lock: missing locked `i18n` entry from FernandoX7/blood-i18n")
            else:
                lock_ver, lock_ref = i18n_lock
                if lock_ver != want_ver:
                    errors.append(
                        f"package.lock: `i18n` version `{lock_ver}` != pkg/l10n/package.blood tag `v{want_ver}`"
                    )
                if lock_ref != want_ref:
                    errors.append(
                        f"package.lock: `i18n` ref `{lock_ref}` != `{want_ref}`"
                    )


def check_workflows(root: Path, pin: str, errors: list[str]) -> None:
    for rel in (".github/workflows/ci.yml", ".github/workflows/release.yml"):
        p = root / rel
        if not p.is_file():
            errors.append(f"{rel}: missing workflow file")
            continue
        m = WORKFLOW_BLOOD_VER_RE.search(p.read_text(encoding="utf-8"))
        if not m:
            errors.append(f"{rel}: missing `BLOOD_VERSION` env pin")
        elif m.group(1) != pin:
            errors.append(f"{rel}: BLOOD_VERSION `{m.group(1)}` != workspace.blood `{pin}`")


def check_versioned_docs(root: Path, pin: str, errors: list[str]) -> None:
    for rel in ("README.md", "docs/release.md"):
        p = root / rel
        if not p.is_file():
            errors.append(f"{rel}: missing documentation file")
            continue
        matches = BLOOD_DOC_VER_RE.findall(p.read_text(encoding="utf-8"))
        if not matches:
            errors.append(f"{rel}: missing Blood toolchain version reference matching `{pin}`")
            continue
        for found in matches:
            if found != pin:
                errors.append(f"{rel}: Blood version `{found}` != workspace.blood `{pin}`")


def check_parametric_prompts(root: Path, errors: list[str]) -> None:
    prompt_files: list[Path] = []
    for p in sorted(root.rglob("AGENTS.md")):
        if ".blood" in p.parts or "dist" in p.parts or ".git" in p.parts:
            continue
        prompt_files.append(p)
    roles_dir = root / ".agents" / "roles"
    if roles_dir.is_dir():
        prompt_files.extend(sorted(roles_dir.glob("*.md")))
    skills_dir = root / ".agents" / "skills"
    if skills_dir.is_dir():
        prompt_files.extend(sorted(skills_dir.glob("*/SKILL.md")))

    seen: set[Path] = set()
    for path in prompt_files:
        res = path.resolve()
        if res in seen or not path.is_file():
            continue
        seen.add(res)
        rel = path.relative_to(root)
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = HARDCODED_BLOOD_VER_RE.search(line)
            if m:
                errors.append(
                    f"{rel}:{lineno}: hardcoded Blood version `{m.group(0)}` forbidden in AI prompt/skill (keep version-parametric)"
                )


def check_macos_deployment_target(root: Path, errors: list[str]) -> str | None:
    plist_path = root / "packaging" / "macos" / "Info.plist.in"
    cask_path = root / "packaging" / "homebrew" / "bloodcrate.rb"
    release_doc = root / "docs" / "release.md"
    if not plist_path.is_file():
        errors.append("packaging/macos/Info.plist.in: missing Info.plist template")
        return None
    m_plist = PLIST_MINOS_RE.search(plist_path.read_text(encoding="utf-8"))
    if not m_plist:
        errors.append("packaging/macos/Info.plist.in: missing LSMinimumSystemVersion")
        return None
    minos = m_plist.group(1)
    major = int(minos.split(".")[0])
    if major < MIN_REQUIRED_MACOS_MAJOR:
        errors.append(
            f"packaging/macos/Info.plist.in: LSMinimumSystemVersion `{minos}` < required `{MIN_REQUIRED_MACOS_MAJOR}.0`"
        )
    codename_pair = MACOS_CODENAMES.get(major)
    if not codename_pair:
        errors.append(f"packaging/macos/Info.plist.in: unrecognized macOS major `{major}` for LSMinimumSystemVersion `{minos}`")
        return minos
    cask_sym, display_name = codename_pair

    if not cask_path.is_file():
        errors.append("packaging/homebrew/bloodcrate.rb: missing Homebrew Cask")
    else:
        m_cask = CASK_MACOS_RE.search(cask_path.read_text(encoding="utf-8"))
        if not m_cask:
            errors.append("packaging/homebrew/bloodcrate.rb: missing `depends_on macos:` declaration")
        elif m_cask.group(1) != cask_sym:
            errors.append(
                f"packaging/homebrew/bloodcrate.rb: `depends_on macos: :{m_cask.group(1)}` != `:{cask_sym}` (Info.plist {minos})"
            )

    if release_doc.is_file():
        expected_phrase = f"macOS {major} ({display_name})"
        rel_text = release_doc.read_text(encoding="utf-8")
        if expected_phrase not in rel_text:
            errors.append(
                f"docs/release.md: expected `{expected_phrase}` matching Info.plist LSMinimumSystemVersion `{minos}`"
            )
    upd_cfg = root / "scripts" / "release" / "updater-config.json"
    if upd_cfg.is_file():
        try:
            cfg_data = json.loads(upd_cfg.read_text(encoding="utf-8"))
            upd_minos = cfg_data.get("macos", {}).get("minimum_system_version")
        except (OSError, ValueError, AttributeError):
            upd_minos = None
        if upd_minos != minos:
            errors.append(
                f"scripts/release/updater-config.json: macos.minimum_system_version `{upd_minos}` != Info.plist `{minos}`"
            )
    return minos


def check_app_version_parity(root: Path, errors: list[str]) -> str | None:
    core_path = root / "pkg" / "core" / "src" / "core.blood"
    if not core_path.is_file():
        errors.append("pkg/core/src/core.blood: missing core version source")
        return None
    m_core = CORE_VERSION_RE.search(core_path.read_text(encoding="utf-8"))
    if not m_core:
        errors.append("pkg/core/src/core.blood: missing `pub const VERSION: str = \"...\"`")
        return None
    ver = m_core.group(1)

    ws_path = root / "workspace.blood"
    members: list[str] = []
    if ws_path.is_file():
        m_mem = WORKSPACE_MEMBERS_RE.search(ws_path.read_text(encoding="utf-8"))
        if m_mem:
            members = re.findall(r'"([^"]+)"', m_mem.group(1))
    if not members:
        errors.append("workspace.blood: missing `members: [...]` list for VERSION parity check")
    for member in members:
        pkg_path = root / member / "package.blood"
        if not pkg_path.is_file():
            errors.append(f"{member}/package.blood: missing package manifest")
            continue
        m_pkg = PKG_VERSION_RE.search(pkg_path.read_text(encoding="utf-8"))
        if not m_pkg:
            errors.append(f"{member}/package.blood: missing `version: \"...\"` field")
        elif m_pkg.group(1) != ver:
            errors.append(f"{member}/package.blood: version `{m_pkg.group(1)}` != pkg/core VERSION `{ver}`")

    cli_main = root / "app" / "cli" / "src" / "main.blood"
    if not cli_main.is_file():
        errors.append("app/cli/src/main.blood: missing CLI entrypoint")
    else:
        cli_text = cli_main.read_text(encoding="utf-8")
        m_cli = CLI_VERSION_RE.search(cli_text)
        uses_core_ver = CLI_RUN_AS_CORE_VER_RE.search(cli_text) is not None
        if m_cli:
            if m_cli.group(1) != ver:
                errors.append(f"app/cli/src/main.blood: @cli.Command version `{m_cli.group(1)}` != pkg/core VERSION `{ver}`")
        elif not uses_core_ver:
            errors.append("app/cli/src/main.blood: missing `@cli.Command(..., version: \"...\")` or `cli.run_as(..., bloodcrate_core.VERSION, ...)`")

    cask_path = root / "packaging" / "homebrew" / "bloodcrate.rb"
    if cask_path.is_file():
        m_cask = CASK_VER_RE.search(cask_path.read_text(encoding="utf-8"))
        if not m_cask:
            errors.append("packaging/homebrew/bloodcrate.rb: missing `version \"...\"` declaration")
        elif m_cask.group(1) != ver:
            errors.append(f"packaging/homebrew/bloodcrate.rb: version `{m_cask.group(1)}` != pkg/core VERSION `{ver}`")
    return ver


def run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=False)


def check_host_and_upstream(
    root: Path,
    pin: str,
    check_upstream: bool,
    offline: bool,
    warnings: list[str],
    errors: list[str],
    runner=run_cmd,
) -> tuple[str | None, str | None]:
    pin_tuple = parse_semver(pin)
    if pin_tuple is None:
        return None, None
    if runner is run_cmd and not shutil.which("blood"):
        warnings.append("host `blood` binary not found in PATH; skipped local toolchain drift check")
        return None, None

    host_ver: str | None = None
    default_ver: str | None = None

    ver_res = runner(["blood", "--version"], root)
    ver_out = (ver_res.stdout or "") + "\n" + (ver_res.stderr or "")
    m_ver = BLOOD_CLI_VER_RE.search(ver_out)
    if ver_res.returncode == 0 and m_ver:
        host_ver = m_ver.group(1)
        hv_tuple = parse_semver(host_ver)
        if hv_tuple and hv_tuple > pin_tuple:
            warnings.append(
                f"host active `blood` ({host_ver}) is newer than workspace.blood pin ({pin})"
            )
        elif hv_tuple and hv_tuple < pin_tuple:
            errors.append(
                f"host active `blood` ({host_ver}) is older than workspace.blood pin ({pin})"
            )
    else:
        warnings.append(f"could not determine host `blood --version` (exit {ver_res.returncode})")

    tc_res = runner(["blood", "toolchain", "list", "--json"], root)
    if tc_res.returncode == 0:
        tc_text = tc_res.stdout or ""
        try:
            payload = json.loads(tc_text)
            if isinstance(payload, dict) and isinstance(payload.get("output"), str):
                tc_text = payload["output"]
        except json.JSONDecodeError:
            pass
        m_def = DEFAULT_TC_RE.search(tc_text)
        if m_def:
            default_ver = m_def.group(1)
            dv_tuple = parse_semver(default_ver)
            if dv_tuple and dv_tuple > pin_tuple:
                warnings.append(
                    f"host default Blood toolchain ({default_ver}) is newer than workspace.blood pin ({pin}); "
                    "note: `blood update --check` inspects host default, not workspace.blood"
                )
            elif dv_tuple and dv_tuple < pin_tuple:
                warnings.append(
                    f"host default Blood toolchain ({default_ver}) is older than workspace.blood pin ({pin}); "
                    "note: `blood update --check` inspects host default, not workspace.blood"
                )

    if check_upstream and not offline:
        up_res = runner(["blood", "update", "--check", "--json"], root)
        up_code = up_res.returncode
        up_msg = ((up_res.stdout or "") + " " + (up_res.stderr or "")).strip()
        try:
            up_json = json.loads(up_res.stdout or "")
            if isinstance(up_json, dict):
                if isinstance(up_json.get("code"), int):
                    up_code = up_json["code"]
                if isinstance(up_json.get("output"), str) and up_json["output"].strip():
                    up_msg = up_json["output"].strip()
        except json.JSONDecodeError:
            pass
        if up_code == 1:
            parsed_vers = [t for v in SEMVER_INLINE_RE.findall(up_msg) if (t := parse_semver(v)) is not None]
            if not parsed_vers or any(v > pin_tuple for v in parsed_vers):
                warnings.append(
                    f"upstream Blood update available ({up_msg or 'exit 1'}); inspect UPGRADE.md and api-diff.txt before bumping workspace.blood"
                )
        elif up_code != 0:
            warnings.append(f"upstream `blood update --check` unavailable (exit {up_code}): {up_msg}")

    return host_ver, default_ver


def run_checks(
    root: Path = ROOT,
    check_upstream: bool = False,
    offline: bool = False,
    strict: bool = False,
    runner=run_cmd,
) -> tuple[list[str], list[str], str | None, str | None]:
    errors: list[str] = []
    warnings: list[str] = []
    pin = read_workspace_pin(root, errors)
    minos = check_macos_deployment_target(root, errors)
    check_app_version_parity(root, errors)
    check_parametric_prompts(root, errors)
    if pin is not None:
        check_package_lock(root, pin, errors)
        check_workflows(root, pin, errors)
        check_versioned_docs(root, pin, errors)
        check_host_and_upstream(root, pin, check_upstream, offline, warnings, errors, runner=runner)
    if strict and warnings:
        errors.extend(f"(strict) {w}" for w in warnings)
        warnings = []
    return errors, warnings, pin, minos


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify BloodCrate toolchain pin parity, macOS minos parity, and version-parametric AI prompts."
    )
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root directory")
    parser.add_argument("--check-upstream", action="store_true", help="Run `blood update --check --json` when online")
    parser.add_argument("--offline", action="store_true", help="Skip upstream network checks")
    parser.add_argument("--strict", action="store_true", help="Fail on host/upstream drift warnings")
    args = parser.parse_args(argv)

    offline = args.offline or os.environ.get("BLOOD_OFFLINE") == "1"
    errors, warnings, pin, minos = run_checks(
        root=args.root,
        check_upstream=args.check_upstream,
        offline=offline,
        strict=args.strict,
    )
    for w in warnings:
        print(f"[check-toolchain] warn: {w}")
    if errors:
        for e in errors:
            print(f"[check-toolchain] error: {e}", file=sys.stderr)
        return 1
    mode = "upstream" if (args.check_upstream and not offline) else "offline"
    print(
        f"[check-toolchain] ok (pin={pin}, minos={minos}, mode={mode}, "
        "workspace/lock/CI/docs parity, 0 hardcoded versions in prompts/skills)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
