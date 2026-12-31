#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Sparkle 2.10.1 signed appcast.xml generator & independent Ed25519 verifier."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from email.utils import format_datetime
import hashlib
import os
from pathlib import Path
import plistlib
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import Any
import urllib.parse
import zipfile

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import _ed25519  # noqa: E402
from appcast_xml import (  # noqa: E402
    AppcastError,
    AppcastItem,
    MAX_ARCHIVE_BYTES,
    decode_canonical_b64,
    extract_sparkle_feed_signature,
    parse_appcast_items,
    parse_semver,
    render_appcast_xml,
    render_release_notes_html,
    validate_release_notes_html,
)
from macos_sparkle import (  # noqa: E402
    DEFAULT_DOWNLOAD_BASE_URL,
    DEFAULT_NOTES_BASE_URL,
    MIN_MACOS_VERSION,
    read_updater_config,
    validate_build_number,
    validate_feed_url,
    validate_info_plist,
    validate_public_ed_key,
)

MAX_TOOL_OUTPUT = 256 * 1024
DEFAULT_TOOL_TIMEOUT = 120
RFC3339_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


def _validate_private_key_seed(raw: str) -> bytes:
    s = raw.strip()
    if not s or "\n" in s or "\r" in s or "\x00" in s:
        raise AppcastError("Sparkle EdDSA private key must be a single canonical base64 line")
    decode_canonical_b64(s, 32, "Sparkle private key seed")
    return (s + "\n").encode("ascii")


def _run_sign_update(
    sign_update_bin: Path,
    target: Path,
    *,
    key_stdin: bytes | None,
    keychain_account: str | None,
    is_feed: bool,
    cwd: Path,
) -> str:
    argv = [str(sign_update_bin), "--disable-signing-warning"]
    if key_stdin is not None:
        argv.extend(["--ed-key-file", "-"])
    elif keychain_account:
        argv.extend(["--account", keychain_account])
    else:
        raise AppcastError("Provide either private key env var or keychain account for sign_update")
    if not is_feed:
        argv.append("-p")
    argv.append(str(target))

    env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}
    if keychain_account:
        for k in ("HOME", "USER", "LOGNAME", "TMPDIR"):
            if k in os.environ:
                env[k] = os.environ[k]
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(cwd),
        env=env,
        start_new_session=True,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        if key_stdin:
            try:
                proc.stdin.write(key_stdin)
                proc.stdin.flush()
            except BrokenPipeError:
                pass
        proc.stdin.close()
        out_buf = bytearray()
        started = time.monotonic()
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ)
            sel.register(proc.stderr, selectors.EVENT_READ)
            while sel.get_map():
                if time.monotonic() - started > DEFAULT_TOOL_TIMEOUT:
                    raise AppcastError("sign_update timed out")
                for key, _ in sel.select(timeout=0.1):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        sel.unregister(key.fileobj)
                    elif key.fileobj is proc.stdout:
                        out_buf.extend(chunk)
                        if len(out_buf) > MAX_TOOL_OUTPUT:
                            raise AppcastError("sign_update output exceeded cap")
        rc = proc.wait(timeout=5)
        if rc != 0:
            raise AppcastError(f"sign_update failed (exit {rc})")
        if is_feed:
            return ""
        lines = [ln.strip() for ln in out_buf.decode("ascii", errors="strict").splitlines() if ln.strip()]
        if len(lines) != 1:
            raise AppcastError("sign_update did not emit a single signature line")
        decode_canonical_b64(lines[0], 64, "sign_update signature")
        return lines[0]
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass


def verify_appcast(
    appcast_path: Path,
    public_key_b64: str,
    *,
    zip_path: Path | None = None,
    notes_path: Path | None = None,
    expected_version: str | None = None,
    expected_build: int | None = None,
    allow_loopback_urls: bool = False,
    require_stapled_ticket: bool = False,
) -> dict[str, Any]:
    validate_public_ed_key(public_key_b64)
    pub_raw = decode_canonical_b64(public_key_b64, 32, "public Ed25519 key")
    raw = appcast_path.read_bytes()
    content, sig, _ = extract_sparkle_feed_signature(raw)
    if not _ed25519.verify(pub_raw, content, sig):
        raise AppcastError("appcast.xml Ed25519 signature verification failed")
    items = parse_appcast_items(content, allow_loopback_urls=allow_loopback_urls)
    latest = items[0]
    if expected_version is not None and latest.version != expected_version:
        raise AppcastError("appcast.xml latest version mismatch")
    if expected_build is not None and latest.build != validate_build_number(expected_build):
        raise AppcastError("appcast.xml latest build mismatch")

    zip_sha = ""
    if zip_path is not None:
        if not urllib.parse.urlsplit(latest.enclosure_url).path.endswith(f"/{zip_path.name}"):
            raise AppcastError("appcast.xml enclosure URL filename mismatch")
        enc_sig = decode_canonical_b64(latest.enclosure_signature, 64, "enclosure edSignature")
        ok, zsize, zsha = _ed25519.verify_file(
            pub_raw, zip_path, enc_sig, expected_size=latest.enclosure_length, max_size=MAX_ARCHIVE_BYTES
        )
        if not ok or zsize != latest.enclosure_length:
            raise AppcastError("ZIP Ed25519 signature or length verification failed")
        with zipfile.ZipFile(zip_path) as zf:
            names = set(zf.namelist())
            if "BloodCrate.app/Contents/Info.plist" not in names:
                raise AppcastError("ZIP missing BloodCrate.app/Contents/Info.plist")
            if require_stapled_ticket and "BloodCrate.app/Contents/CodeResources" not in names:
                raise AppcastError("ZIP missing stapled BloodCrate.app/Contents/CodeResources")
            info = plistlib.loads(zf.read("BloodCrate.app/Contents/Info.plist"))
            validate_info_plist(
                info,
                version=latest.version,
                build_number=latest.build,
                expected_public_ed_key=public_key_b64,
                allow_loopback_feed=allow_loopback_urls,
            )
        zip_sha = zsha

    if notes_path is not None:
        nb = notes_path.read_bytes()
        validate_release_notes_html(nb)
        rn_sig = decode_canonical_b64(latest.release_notes_signature, 64, "releaseNotesLink edSignature")
        if len(nb) != latest.release_notes_length or not _ed25519.verify(pub_raw, nb, rn_sig):
            raise AppcastError("Release notes HTML Ed25519 signature or length verification failed")

    return {
        "status": "verified",
        "item_count": len(items),
        "latest_version": latest.version,
        "latest_build": latest.build,
        "appcast_sha256": hashlib.sha256(raw).hexdigest(),
        "zip_sha256": zip_sha,
        "items": items,
    }


def generate_signed_appcast(
    *,
    version: str,
    build: int,
    zip_path: Path,
    output_dir: Path,
    sign_update_bin: Path,
    public_key_b64: str,
    summary: str,
    highlights: list[str] | tuple[str, ...] = (),
    private_key_seed: str | None = None,
    keychain_account: str | None = None,
    download_url: str | None = None,
    notes_url: str | None = None,
    published_at: str | None = None,
    existing_appcast: Path | None = None,
    allow_loopback_urls: bool = False,
    require_stapled_ticket: bool = False,
) -> dict[str, Any]:
    parse_semver(version)
    build = validate_build_number(build)
    validate_public_ed_key(public_key_b64)
    key_stdin = _validate_private_key_seed(private_key_seed) if private_key_seed is not None else None
    if key_stdin is None and not keychain_account:
        raise AppcastError("Missing Sparkle private key seed or keychain account")
    if not sign_update_bin.is_file() or not os.access(sign_update_bin, os.X_OK):
        raise AppcastError(f"sign_update binary not executable: {sign_update_bin}")
    if not zip_path.is_file():
        raise AppcastError(f"Missing macOS update ZIP: {zip_path}")

    if published_at is not None:
        if not RFC3339_UTC_RE.fullmatch(published_at):
            raise AppcastError("published_at must be an RFC 3339 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)")
        try:
            moment = datetime.strptime(published_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise AppcastError("Invalid published_at calendar date or time") from exc
    else:
        moment = datetime.now(timezone.utc)
    pub_date = format_datetime(moment, usegmt=False).replace("-0000", "+0000")
    enclosure_url = download_url or f"{DEFAULT_DOWNLOAD_BASE_URL}v{version}/{zip_path.name}"
    notes_link = notes_url or f"{DEFAULT_NOTES_BASE_URL}{version}.html"
    validate_feed_url(enclosure_url, allow_loopback=allow_loopback_urls)
    validate_feed_url(notes_link, allow_loopback=allow_loopback_urls)

    prior_items: list[AppcastItem] = []
    if existing_appcast is not None:
        prev = verify_appcast(existing_appcast, public_key_b64, allow_loopback_urls=allow_loopback_urls)
        prior_items = list(prev["items"])
        if prior_items and (build <= prior_items[0].build or parse_semver(version) <= parse_semver(prior_items[0].version)):
            raise AppcastError("Refusing downgrade: new version/build must exceed existing appcast")

    notes_bytes = render_release_notes_html(version, summary, highlights)
    zip_size = zip_path.stat().st_size
    output_dir.mkdir(parents=True, exist_ok=True)
    notes_out = output_dir / "notes" / f"{version}.html"
    notes_out.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(notes_out.parent, 0o755)

    work = Path(tempfile.mkdtemp(prefix="bloodcrate-appcast-"))
    os.chmod(work, 0o700)
    try:
        staged_notes = work / f"{version}.html"
        staged_notes.write_bytes(notes_bytes)
        notes_sig = _run_sign_update(
            sign_update_bin, staged_notes, key_stdin=key_stdin, keychain_account=keychain_account, is_feed=False, cwd=work
        )
        zip_sig = _run_sign_update(
            sign_update_bin, zip_path, key_stdin=key_stdin, keychain_account=keychain_account, is_feed=False, cwd=work
        )
        item = AppcastItem(
            title=f"Blood Crate {version}",
            pub_date=pub_date,
            build=build,
            version=version,
            minimum_system_version=MIN_MACOS_VERSION,
            release_notes_url=notes_link,
            release_notes_signature=notes_sig,
            release_notes_length=len(notes_bytes),
            enclosure_url=enclosure_url,
            enclosure_length=zip_size,
            enclosure_signature=zip_sig,
        )
        unsigned_xml = render_appcast_xml([item, *prior_items])
        staged_xml = work / "appcast.xml"
        staged_xml.write_bytes(unsigned_xml)
        _run_sign_update(
            sign_update_bin, staged_xml, key_stdin=key_stdin, keychain_account=keychain_account, is_feed=True, cwd=work
        )
        signed_xml = staged_xml.read_bytes()
        content_after, _, _ = extract_sparkle_feed_signature(signed_xml)
        if content_after != unsigned_xml:
            raise AppcastError("sign_update altered appcast XML body bytes")

        partial_xml = output_dir / f".appcast.xml.tmp.{os.getpid()}"
        partial_notes = notes_out.with_name(f".{notes_out.name}.tmp.{os.getpid()}")
        try:
            partial_xml.write_bytes(signed_xml)
            partial_notes.write_bytes(notes_bytes)
            os.chmod(partial_xml, 0o644)
            os.chmod(partial_notes, 0o644)
            verified = verify_appcast(
                partial_xml,
                public_key_b64,
                zip_path=zip_path,
                notes_path=partial_notes,
                expected_version=version,
                expected_build=build,
                allow_loopback_urls=allow_loopback_urls,
                require_stapled_ticket=require_stapled_ticket,
            )
            final_xml = output_dir / "appcast.xml"
            os.replace(partial_xml, final_xml)
            os.replace(partial_notes, notes_out)
        except Exception:
            partial_xml.unlink(missing_ok=True)
            partial_notes.unlink(missing_ok=True)
            raise
        return {
            "appcast_path": str(final_xml),
            "notes_path": str(notes_out),
            "appcast_sha256": verified["appcast_sha256"],
            "notes_sha256": hashlib.sha256(notes_bytes).hexdigest(),
            "zip_sha256": verified["zip_sha256"],
            "version": version,
            "build": build,
            "enclosure_ed_signature": zip_sig,
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate and self-verify Sparkle 2.10.1 signed appcast.xml.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sign = sub.add_parser("sign")
    p_sign.add_argument("--config", type=Path, default=RELEASE_DIR / "updater-config.json")
    p_sign.add_argument("--version", required=True)
    p_sign.add_argument("--build", type=int, default=None)
    p_sign.add_argument("--zip", type=Path, required=True)
    p_sign.add_argument("--output-dir", type=Path, required=True)
    p_sign.add_argument("--sign-update", type=Path, required=True)
    p_sign.add_argument("--summary", default="Blood Crate Apple Silicon macOS release.")
    p_sign.add_argument("--highlight", action="append", default=[])
    p_sign.add_argument("--public-key", default=None)
    p_sign.add_argument("--private-key-env", default="BLOODCRATE_SPARKLE_PRIVATE_KEY")
    p_sign.add_argument("--keychain-account", default=None)
    p_sign.add_argument("--download-url", default=None)
    p_sign.add_argument("--notes-url", default=None)
    p_sign.add_argument("--published-at", default=None)
    p_sign.add_argument("--existing-appcast", type=Path, default=None)
    p_sign.add_argument("--allow-loopback-urls", action="store_true")
    p_sign.add_argument("--require-stapled-ticket", action="store_true")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--config", type=Path, default=RELEASE_DIR / "updater-config.json")
    p_ver.add_argument("--appcast", type=Path, required=True)
    p_ver.add_argument("--zip", type=Path, default=None)
    p_ver.add_argument("--notes", type=Path, default=None)
    p_ver.add_argument("--public-key", default=None)
    p_ver.add_argument("--expected-version", default=None)
    p_ver.add_argument("--expected-build", type=int, default=None)
    p_ver.add_argument("--allow-loopback-urls", action="store_true")
    p_ver.add_argument("--require-stapled-ticket", action="store_true")

    args = parser.parse_args(argv)
    try:
        cfg = read_updater_config(args.config)
        pub_key = args.public_key or cfg["macos"]["sparkle_public_ed_key"]
        if args.cmd == "sign":
            build_num = args.build if args.build is not None else int(cfg["build_number"])
            seed = None if args.keychain_account else os.environ.get(args.private_key_env, "")
            dl_base = str(cfg["macos"]["download_base_url"])
            rn_base = str(cfg["macos"]["release_notes_base_url"])
            dl_url = args.download_url or f"{dl_base}v{args.version}/{args.zip.name}"
            rn_url = args.notes_url or f"{rn_base}{args.version}.html"
            res = generate_signed_appcast(
                version=args.version,
                build=build_num,
                zip_path=args.zip.resolve(),
                output_dir=args.output_dir.resolve(),
                sign_update_bin=args.sign_update.resolve(),
                public_key_b64=pub_key,
                summary=args.summary,
                highlights=args.highlight,
                private_key_seed=seed,
                keychain_account=args.keychain_account,
                download_url=dl_url,
                notes_url=rn_url,
                published_at=args.published_at,
                existing_appcast=args.existing_appcast.resolve() if args.existing_appcast else None,
                allow_loopback_urls=args.allow_loopback_urls,
                require_stapled_ticket=args.require_stapled_ticket,
            )
            print(f"[generate-appcast] ok: version={res['version']} build={res['build']} sha256={res['appcast_sha256']}")
            return 0
        res = verify_appcast(
            args.appcast.resolve(),
            pub_key,
            zip_path=args.zip.resolve() if args.zip else None,
            notes_path=args.notes.resolve() if args.notes else None,
            expected_version=args.expected_version,
            expected_build=args.expected_build,
            allow_loopback_urls=args.allow_loopback_urls,
            require_stapled_ticket=args.require_stapled_ticket,
        )
        print(f"[generate-appcast] verified: items={res['item_count']} latest={res['latest_version']} build={res['latest_build']}")
        return 0
    except (AppcastError, ValueError, OSError) as exc:
        print(f"[generate-appcast] error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
