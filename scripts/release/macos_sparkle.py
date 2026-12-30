#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Closed BloodCrate.app Sparkle 2.10.1 bundle policy, thinning, plist, and symlink checks."""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
from typing import Any
import urllib.parse

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import _ed25519  # noqa: E402

APP_ID = "com.bloodcrate.BloodCrate"
MIN_MACOS_VERSION = "15.0"
DEFAULT_FEED_URL = "https://bloodcrate.com/updates/macos/appcast.xml"
DEFAULT_NOTES_BASE_URL = "https://bloodcrate.com/updates/macos/notes/"
DEFAULT_DOWNLOAD_BASE_URL = "https://github.com/FernandoX7/blood-crate/releases/download/"

SPARKLE_VERSION = "2.10.1"
SPARKLE_BUNDLE_VERSION = "2065"
SPARKLE_ARCHIVE_URL = (
    "https://github.com/sparkle-project/Sparkle/releases/download/"
    "2.10.1/Sparkle-2.10.1.tar.xz"
)
SPARKLE_ARCHIVE_BYTES = 16_346_336
SPARKLE_ARCHIVE_SHA256 = "1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27"
SPARKLE_LICENSE_SHA256 = "389a4e4e9a32f059775b13a06e25a591445ba229d2838d26dd3e7c0c45127cfe"
SPARKLE_THIN_ARCH = "arm64"
SPARKLE_ARM64_SIZES: dict[str, int] = {
    "Sparkle": 468_336,
    "Autoupdate": 331_456,
    "Updater": 159_504,
}
SPARKLE_STRIP_NAMES = frozenset({"XPCServices", "Headers", "Modules", "PrivateHeaders"})
_SPARKLE_STRIP_FOLDED = frozenset(n.casefold() for n in SPARKLE_STRIP_NAMES)

SPARKLE_ROOT = "Contents/Frameworks/Sparkle.framework"
SPARKLE_BIN = f"{SPARKLE_ROOT}/Versions/B/Sparkle"
SPARKLE_AUTOUPDATE = f"{SPARKLE_ROOT}/Versions/B/Autoupdate"
SPARKLE_UPDATER_APP = f"{SPARKLE_ROOT}/Versions/B/Updater.app"
SPARKLE_UPDATER_BIN = f"{SPARKLE_UPDATER_APP}/Contents/MacOS/Updater"

SPARKLE_MACHO_RELS = frozenset({SPARKLE_BIN, SPARKLE_AUTOUPDATE, SPARKLE_UPDATER_BIN})
BLOODCRATE_MACHO_RELS = frozenset(
    {
        "Contents/MacOS/bloodcrate-vmm",
        "Contents/MacOS/bloodcrate-daemon",
        "Contents/MacOS/bcrate",
        "Contents/MacOS/bloodcrate-gui",
    }
)
EXPECTED_MACHO_RELS = BLOODCRATE_MACHO_RELS | SPARKLE_MACHO_RELS
ALLOWED_NESTED_BUNDLES = frozenset({SPARKLE_ROOT, SPARKLE_UPDATER_APP})
NESTED_BUNDLE_SUFFIXES = frozenset({".app", ".framework", ".appex", ".xpc", ".bundle"})
FORBIDDEN_BINARY_SUFFIXES = frozenset({".dylib", ".so", ".a"})

SPARKLE_SYMLINKS: dict[str, str] = {
    f"{SPARKLE_ROOT}/Versions/Current": "B",
    f"{SPARKLE_ROOT}/Sparkle": "Versions/Current/Sparkle",
    f"{SPARKLE_ROOT}/Resources": "Versions/Current/Resources",
    f"{SPARKLE_ROOT}/Autoupdate": "Versions/Current/Autoupdate",
    f"{SPARKLE_ROOT}/Updater.app": "Versions/Current/Updater.app",
}
ALLOWED_APP_SYMLINKS: dict[str, str] = {
    "Contents/MacOS/bcr": "bcrate",
    **SPARKLE_SYMLINKS,
}

# Tuple: (stage, rel_path_in_app, expected_identifier, explicit_identifier_flag)
SPARKLE_SIGN_STEPS: tuple[tuple[str, str, str, bool], ...] = (
    ("sign_sparkle_autoupdate", SPARKLE_AUTOUPDATE, "org.sparkle-project.Sparkle.Autoupdate", True),
    ("sign_sparkle_updater_bin", SPARKLE_UPDATER_BIN, "org.sparkle-project.Sparkle.Updater", False),
    ("sign_sparkle_updater_app", SPARKLE_UPDATER_APP, "org.sparkle-project.Sparkle.Updater", False),
    ("sign_sparkle_framework", SPARKLE_ROOT, "org.sparkle-project.Sparkle", False),
)

REQUIRED_UPDATER_PLIST_VALUES: dict[str, Any] = {
    "CFBundleIdentifier": APP_ID,
    "LSMinimumSystemVersion": MIN_MACOS_VERSION,
    "SUPromptUserOnFirstLaunch": False,
    "SUScheduledCheckInterval": 86400,
    "SUAutomaticallyUpdate": False,
    "SUAllowsAutomaticUpdates": True,
    "SUScheduledImpatientCheckInterval": 604800,
    "SUEnableSystemProfiling": False,
    "SUVerifyUpdateBeforeExtraction": True,
    "SURequireSignedFeed": True,
    "SUSignedFeedFailureExpirationInterval": 1728000,
    "SUShowReleaseNotes": True,
    "SUEnableJavaScript": False,
}
FORBIDDEN_PLIST_KEYS = frozenset(
    {
        "SUEnableAutomaticChecks",
        "SUEnableInstallerLauncherService",
        "SUEnableDownloaderService",
        "NSAppTransportSecurity",
    }
)

ARM64_MACHO_PREFIX = b"\xcf\xfa\xed\xfe" + (0x0100000C).to_bytes(4, "little")
BUILD_RE = re.compile(r"^[1-9][0-9]{0,18}$")
MINOS_RE = re.compile(r"cmd LC_BUILD_VERSION[\s\S]*?\bminos\s+([0-9]+(?:\.[0-9]+)*)")


def _reject_dups(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON key: {k}")
        out[k] = v
    return out


def validate_build_number(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("build_number must be a positive integer")
    if isinstance(value, int):
        if 1 <= value <= 9_999_999_999_999_999_999:
            return value
        raise ValueError("build_number out of range")
    if isinstance(value, str) and BUILD_RE.fullmatch(value):
        return int(value)
    raise ValueError("build_number must be a positive decimal integer without leading zeros")


def validate_public_ed_key(value: Any) -> str:
    if not isinstance(value, str) or not value or not value.isascii() or any(ch.isspace() for ch in value):
        raise ValueError("SUPublicEDKey must be a non-empty canonical base64 string")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("SUPublicEDKey is not valid base64") from None
    if len(raw) != 32 or base64.b64encode(raw).decode("ascii") != value:
        raise ValueError("SUPublicEDKey must be canonical base64 encoding of exactly 32 bytes")
    if not _ed25519.is_valid_public_key(raw):
        raise ValueError("SUPublicEDKey is not a valid prime-order Ed25519 public key")
    return value


def validate_feed_url(url: Any, *, allow_loopback: bool = False) -> str:
    if not isinstance(url, str) or not url or not url.isascii() or "\\" in url or any(ord(c) <= 0x20 for c in url):
        raise ValueError("SUFeedURL must be a non-empty ASCII URL")
    parsed = urllib.parse.urlsplit(url)
    try:
        _ = parsed.port
    except ValueError:
        raise ValueError("SUFeedURL has an invalid port") from None
    if parsed.query or parsed.fragment or "@" in parsed.netloc:
        raise ValueError("SUFeedURL must not contain query, fragment, or userinfo")
    if parsed.scheme == "https" and parsed.hostname and parsed.path.startswith("/"):
        return url
    if allow_loopback and parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost") and parsed.path.startswith("/"):
        return url
    raise ValueError(f"SUFeedURL must use https:// (got {url!r})")


def read_updater_config(config_path: Path) -> dict[str, Any]:
    st = config_path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_size > 64 * 1024:
        raise ValueError(f"Invalid updater-config.json: {config_path}")
    data = json.loads(config_path.read_text(encoding="utf-8"), object_pairs_hook=_reject_dups)
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("updater-config.json must use schema_version 1")
    if data.get("application") != APP_ID:
        raise ValueError("updater-config.json application mismatch")
    validate_build_number(data.get("build_number"))
    mac = data.get("macos")
    if not isinstance(mac, dict):
        raise ValueError("updater-config.json missing macos section")
    if mac.get("minimum_system_version") != MIN_MACOS_VERSION:
        raise ValueError("updater-config.json minimum_system_version mismatch")
    validate_feed_url(mac.get("feed_url"), allow_loopback=False)
    for base_key in ("release_notes_base_url", "download_base_url"):
        base_url = validate_feed_url(mac.get(base_key), allow_loopback=False)
        if not base_url.endswith("/"):
            raise ValueError(f"updater-config.json {base_key} must end with '/'")
    validate_public_ed_key(mac.get("sparkle_public_ed_key"))
    for key, expected in (
        ("sparkle_version", SPARKLE_VERSION),
        ("sparkle_bundle_version", SPARKLE_BUNDLE_VERSION),
        ("sparkle_archive_url", SPARKLE_ARCHIVE_URL),
        ("sparkle_archive_bytes", SPARKLE_ARCHIVE_BYTES),
        ("sparkle_archive_sha256", SPARKLE_ARCHIVE_SHA256),
        ("sparkle_license_sha256", SPARKLE_LICENSE_SHA256),
        ("sparkle_thin_arch", SPARKLE_THIN_ARCH),
    ):
        if mac.get(key) != expected:
            raise ValueError(f"updater-config.json {key} mismatch")
    if mac.get("sparkle_arm64_sizes") != SPARKLE_ARM64_SIZES:
        raise ValueError("updater-config.json sparkle_arm64_sizes mismatch")
    return data


def normalize_symlink_mode(path: Path, mode: int = 0o755) -> None:
    st = path.lstat()
    if stat.S_ISLNK(st.st_mode) and os.chmod in os.supports_follow_symlinks:
        os.chmod(path, mode, follow_symlinks=False)


def _is_forbidden_sparkle_rel(rel: str) -> bool:
    parts = [p.casefold() for p in rel.split("/")]
    if len(parts) >= 4 and parts[:3] == ["contents", "frameworks", "sparkle.framework"]:
        if parts[3] in _SPARKLE_STRIP_FOLDED:
            return True
        if len(parts) >= 6 and parts[3] == "versions" and parts[4] == "b" and parts[5] in _SPARKLE_STRIP_FOLDED:
            return True
        if parts[3] == "versions" and len(parts) >= 5 and parts[4] not in ("b", "current"):
            return True
    return False


def verify_sparkle_bundle_layout(
    app_path: Path,
    *,
    check_arm64: bool = False,
    check_arm64_sizes: bool = False,
) -> None:
    """Enforce closed Sparkle 2.10.1 layout, 5 Sparkle symlinks + bcr, and zero stripped dirs."""
    seen_symlinks: dict[str, str] = {}
    seen_bundles: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(app_path, followlinks=False):
        dp = Path(dirpath)
        for name in sorted(dirnames) + sorted(filenames):
            if name.startswith("._") or name == "__MACOSX":
                raise ValueError(f"Forbidden AppleDouble sidecar: {name}")
            p = dp / name
            rel = p.relative_to(app_path).as_posix()
            if _is_forbidden_sparkle_rel(rel):
                raise ValueError(f"Forbidden stripped Sparkle path: {rel}")
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                target = os.readlink(p)
                expected = ALLOWED_APP_SYMLINKS.get(rel)
                if expected is None or target != expected or target.startswith("/") or ".." in target.split("/"):
                    raise ValueError(f"Disallowed symlink {rel} -> {target}")
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o555) != 0o555 or (mode & 0o002) != 0:
                    raise ValueError(f"Bad symlink mode on {rel}: {oct(mode)}")
                seen_symlinks[rel] = target
            elif stat.S_ISDIR(st.st_mode):
                if p.suffix.lower() in NESTED_BUNDLE_SUFFIXES:
                    if rel not in ALLOWED_NESTED_BUNDLES:
                        raise ValueError(f"Disallowed nested bundle: {rel}")
                    seen_bundles.add(rel)
            elif stat.S_ISREG(st.st_mode):
                if p.suffix.lower() in FORBIDDEN_BINARY_SUFFIXES:
                    raise ValueError(f"Forbidden library file in bundle: {rel}")
            else:
                raise ValueError(f"Special file forbidden in bundle: {rel}")

    if seen_symlinks != ALLOWED_APP_SYMLINKS:
        raise ValueError(f"Bundle symlink set mismatch: {sorted(seen_symlinks)}")
    if seen_bundles != ALLOWED_NESTED_BUNDLES:
        raise ValueError(f"Nested bundle set mismatch: {sorted(seen_bundles)}")
    for rel in sorted(EXPECTED_MACHO_RELS if check_arm64 else SPARKLE_MACHO_RELS):
        bp = app_path / rel
        if not bp.is_file() or bp.is_symlink():
            raise ValueError(f"Missing required Mach-O binary: {rel}")
        if (check_arm64 or check_arm64_sizes) and bp.read_bytes()[:8] != ARM64_MACHO_PREFIX:
            raise ValueError(f"Binary is not pure arm64 Mach-O: {rel}")
        if check_arm64_sizes and rel in SPARKLE_MACHO_RELS:
            expected_sz = SPARKLE_ARM64_SIZES[bp.name]
            if bp.lstat().st_size != expected_sz:
                raise ValueError(f"Sparkle arm64 size mismatch for {bp.name}: {bp.lstat().st_size} != {expected_sz}")
    lic_p = app_path / "Contents" / "Resources" / "LICENSE-SPARKLE"
    if not lic_p.is_file() or lic_p.is_symlink() or lic_p.lstat().st_size == 0:
        raise ValueError("Missing required Sparkle license: Contents/Resources/LICENSE-SPARKLE")


def _parse_ver_tuple(ver: str) -> tuple[int, ...]:
    return tuple(int(p) for p in ver.strip().split("."))


def verify_macho_minos(binary: Path, max_minos: str = MIN_MACOS_VERSION) -> str:
    out = subprocess.check_output(["/usr/bin/otool", "-l", str(binary)], text=True)
    m = MINOS_RE.search(out)
    if not m:
        raise ValueError(f"Missing LC_BUILD_VERSION minos on {binary}")
    if _parse_ver_tuple(m.group(1)) > _parse_ver_tuple(max_minos):
        raise ValueError(f"{binary} minos {m.group(1)} exceeds {max_minos}")
    return m.group(1)


def embed_sparkle_framework(extracted_dir: Path, app_path: Path) -> None:
    """Copy Sparkle.framework into BloodCrate.app, strip unused dirs, thin to arm64, normalize modes."""
    src_fw = extracted_dir / "Sparkle.framework"
    if not src_fw.is_dir():
        raise ValueError(f"Missing Sparkle.framework in {extracted_dir}")
    dest_fw = app_path / SPARKLE_ROOT
    dest_fw.parent.mkdir(parents=True, exist_ok=True)
    if dest_fw.exists() or dest_fw.is_symlink():
        shutil.rmtree(dest_fw)
    subprocess.run(
        ["/usr/bin/ditto", "--norsrc", "--noextattr", "--noqtn", "--noacl", str(src_fw), str(dest_fw)],
        check=True,
    )
    for base in (dest_fw, dest_fw / "Versions" / "B"):
        for strip_name in SPARKLE_STRIP_NAMES:
            target = base / strip_name
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)

    for rel in sorted(SPARKLE_MACHO_RELS):
        bp = app_path / rel
        if not bp.is_file() or bp.is_symlink():
            raise ValueError(f"Missing Sparkle Mach-O: {rel}")
        thinned = bp.with_name(f".{bp.name}.arm64.{os.getpid()}")
        try:
            subprocess.run(["/usr/bin/lipo", "-thin", SPARKLE_THIN_ARCH, str(bp), "-output", str(thinned)], check=True)
            os.chmod(thinned, 0o755)
            os.replace(thinned, bp)
        finally:
            if thinned.exists():
                thinned.unlink(missing_ok=True)
        verify_macho_minos(bp, MIN_MACOS_VERSION)

    # Normalize permissions and symlink inode modes (0o755) under umask 077.
    for dirpath, dirnames, filenames in os.walk(dest_fw, followlinks=False):
        dp = Path(dirpath)
        os.chmod(dp, 0o755)
        for name in dirnames + filenames:
            p = dp / name
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                normalize_symlink_mode(p, 0o755)
            elif stat.S_ISDIR(st.st_mode):
                os.chmod(p, 0o755)
            elif stat.S_ISREG(st.st_mode):
                rel = p.relative_to(app_path).as_posix()
                os.chmod(p, 0o755 if rel in SPARKLE_MACHO_RELS else 0o644)

    bcr_link = app_path / "Contents" / "MacOS" / "bcr"
    if bcr_link.is_symlink():
        normalize_symlink_mode(bcr_link, 0o755)
    src_lic = extracted_dir / "LICENSE"
    res_dir = app_path / "Contents" / "Resources"
    if not src_lic.is_file() or src_lic.is_symlink():
        raise ValueError(f"Missing Sparkle LICENSE in {extracted_dir}")
    res_dir.mkdir(parents=True, exist_ok=True)
    dst_lic = res_dir / "LICENSE-SPARKLE"
    shutil.copyfile(src_lic, dst_lic)
    os.chmod(dst_lic, 0o644)


def validate_info_plist(
    info: dict[str, Any],
    *,
    version: str | None = None,
    build_number: int | None = None,
    expected_feed_url: str | None = None,
    expected_public_ed_key: str | None = None,
    allow_loopback_feed: bool = False,
) -> None:
    if not isinstance(info, dict):
        raise ValueError("Info.plist root must be a dictionary")
    for forbidden in sorted(FORBIDDEN_PLIST_KEYS):
        if forbidden in info:
            raise ValueError(f"Info.plist contains forbidden key: {forbidden}")
    for key, expected in REQUIRED_UPDATER_PLIST_VALUES.items():
        if info.get(key) is not expected and info.get(key) != expected:
            raise ValueError(f"Info.plist {key} mismatch (expected {expected!r}, got {info.get(key)!r})")
        if type(info.get(key)) is not type(expected):
            raise ValueError(f"Info.plist {key} type mismatch")
    bnum = validate_build_number(info.get("CFBundleVersion"))
    if build_number is not None and bnum != validate_build_number(build_number):
        raise ValueError(f"Info.plist CFBundleVersion mismatch: {bnum} != {build_number}")
    if version is not None and info.get("CFBundleShortVersionString") != version:
        raise ValueError("Info.plist CFBundleShortVersionString mismatch")
    feed_url = validate_feed_url(info.get("SUFeedURL"), allow_loopback=allow_loopback_feed)
    if expected_feed_url is not None and feed_url != expected_feed_url:
        raise ValueError(f"Info.plist SUFeedURL mismatch: {feed_url!r} != {expected_feed_url!r}")
    pub_key = validate_public_ed_key(info.get("SUPublicEDKey"))
    if expected_public_ed_key is not None and pub_key != expected_public_ed_key:
        raise ValueError("Info.plist SUPublicEDKey mismatch")


def render_info_plist(
    template_path: Path,
    dest_path: Path,
    *,
    version: str,
    build_number: int,
    feed_url: str,
    public_ed_key: str,
    allow_loopback_feed: bool = False,
) -> None:
    bnum = validate_build_number(build_number)
    validate_feed_url(feed_url, allow_loopback=allow_loopback_feed)
    validate_public_ed_key(public_ed_key)
    raw = template_path.read_text(encoding="utf-8")
    rendered = (
        raw.replace("__VERSION__", version)
        .replace("__BUILD_VERSION__", str(bnum))
        .replace("__FEED_URL__", feed_url)
        .replace("__PUBLIC_ED_KEY__", public_ed_key)
    )
    parsed = plistlib.loads(rendered.encode("utf-8"))
    validate_info_plist(
        parsed,
        version=version,
        build_number=bnum,
        expected_feed_url=feed_url,
        expected_public_ed_key=public_ed_key,
        allow_loopback_feed=allow_loopback_feed,
    )
    dest_path.write_text(rendered, encoding="utf-8")
    os.chmod(dest_path, 0o644)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="BloodCrate Sparkle 2.10.1 bundle helper")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cfg = sub.add_parser("print-config")
    p_cfg.add_argument("--config", type=Path, default=RELEASE_DIR / "updater-config.json")

    p_emb = sub.add_parser("embed")
    p_emb.add_argument("--sparkle-dir", type=Path, required=True)
    p_emb.add_argument("--app", type=Path, required=True)

    p_pl = sub.add_parser("render-plist")
    p_pl.add_argument("--template", type=Path, required=True)
    p_pl.add_argument("--output", type=Path, required=True)
    p_pl.add_argument("--version", required=True)
    p_pl.add_argument("--build-number", required=True)
    p_pl.add_argument("--feed-url", required=True)
    p_pl.add_argument("--public-ed-key", required=True)
    p_pl.add_argument("--allow-loopback-feed", action="store_true")

    p_ver = sub.add_parser("verify-bundle")
    p_ver.add_argument("--app", type=Path, required=True)
    p_ver.add_argument("--version", default=None)
    p_ver.add_argument("--build-number", default=None)
    p_ver.add_argument("--feed-url", default=None)
    p_ver.add_argument("--public-ed-key", default=None)
    p_ver.add_argument("--allow-loopback-feed", action="store_true")
    p_ver.add_argument("--signed", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "print-config":
        cfg = read_updater_config(args.config)
        print(json.dumps({"build_number": cfg["build_number"], "feed_url": cfg["macos"]["feed_url"], "release_notes_base_url": cfg["macos"]["release_notes_base_url"], "sparkle_public_ed_key": cfg["macos"]["sparkle_public_ed_key"]}))
        return 0
    if args.cmd == "embed":
        embed_sparkle_framework(args.sparkle_dir, args.app)
        return 0
    if args.cmd == "render-plist":
        render_info_plist(args.template, args.output, version=args.version, build_number=validate_build_number(args.build_number), feed_url=args.feed_url, public_ed_key=args.public_ed_key, allow_loopback_feed=args.allow_loopback_feed)
        return 0
    if args.cmd == "verify-bundle":
        verify_sparkle_bundle_layout(args.app, check_arm64=True, check_arm64_sizes=(not args.signed))
        info = plistlib.loads((args.app / "Contents" / "Info.plist").read_bytes())
        validate_info_plist(info, version=args.version, build_number=validate_build_number(args.build_number) if args.build_number else None, expected_feed_url=args.feed_url, expected_public_ed_key=args.public_ed_key, allow_loopback_feed=args.allow_loopback_feed)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
