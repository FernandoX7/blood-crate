#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Ephemeral macOS keychain management, credential decoding, CA pinning, and secret shredding."""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import types
from typing import Callable, Mapping

sys.dont_write_bytecode = True

APPLE_G2_CA_URL = "https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer"
APPLE_G2_CA_SHA256 = "f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a"

ENV_P12_B64 = "BLOODCRATE_SIGNING_P12_BASE64"
ENV_P12_PASS = "BLOODCRATE_SIGNING_P12_PASSWORD"
ENV_NOTARY_KEY_B64 = "BLOODCRATE_NOTARY_KEY_BASE64"
ENV_NOTARY_KEY_ID = "BLOODCRATE_NOTARY_KEY_ID"
ENV_NOTARY_ISSUER_ID = "BLOODCRATE_NOTARY_ISSUER_ID"

SHA1_RE = re.compile(r"^[0-9A-Fa-f]{40}$")
TEAM_ID_RE = re.compile(r"^[A-Z0-9]{10}$")
VERSION_RE = re.compile(r"^[0-9A-Za-z._+-]+$")
PEM_MARKER = "-----" + "BEGIN " + "PRIVATE KEY-----"
PEM_END_MARKER = "-----" + "END " + "PRIVATE KEY-----"

DIAGNOSTIC_CODES = frozenset(
    {
        "OK",
        "ERR_INVALID_ARGS",
        "ERR_MISSING_CREDENTIALS",
        "ERR_INVALID_CREDENTIALS",
        "ERR_CA_SHA256_MISMATCH",
        "ERR_KEYCHAIN_SETUP",
        "ERR_IDENTITY_MISMATCH",
        "ERR_UNEXPECTED_MACHO",
        "ERR_CODESIGN_FAILED",
        "ERR_CODESIGN_VERIFY_FAILED",
        "ERR_ENTITLEMENT_VIOLATION",
        "ERR_NOTARY_APP_FAILED",
        "ERR_NOTARY_APP_LOG_REJECTED",
        "ERR_STAPLE_APP_FAILED",
        "ERR_DMG_BUILD_FAILED",
        "ERR_NOTARY_DMG_FAILED",
        "ERR_NOTARY_DMG_LOG_REJECTED",
        "ERR_STAPLE_DMG_FAILED",
        "ERR_MOUNTED_DMG_VERIFY_FAILED",
        "ERR_BYTE_EQUALITY_MISMATCH",
        "ERR_APPCAST_FAILED",
        "ERR_INTERRUPTED",
        "ERR_INTERNAL",
    }
)

RunnerFn = Callable[[list[str]], subprocess.CompletedProcess[str]]


class SigningError(RuntimeError):
    """Fail-closed signing error carrying an allowlisted sanitized diagnostic code."""

    def __init__(self, code: str, stage: str = "") -> None:
        safe_code = code if code in DIAGNOSTIC_CODES else "ERR_INTERNAL"
        super().__init__(safe_code)
        self.code = safe_code
        self.stage = stage


@dataclass
class DecodedCredentials:
    p12_path: Path
    p12_password: str
    notary_key_path: Path
    notary_key_id: str
    notary_issuer_id: str


def default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_secret_file(path: Path, data: bytes) -> Path:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(data)
        written = 0
        while written < len(view):
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("short write to secret file")
            written += n
        os.fsync(fd)
    finally:
        os.close(fd)
    return path


def shred_file(path: Path) -> None:
    """Overwrites secret file with zeros + random bytes, fsyncs, truncates, and unlinks."""
    try:
        if not path.exists() or path.is_symlink():
            return
        size = path.stat().st_size
        with path.open("r+b", buffering=0) as fh:
            if size > 0:
                fh.seek(0)
                fh.write(b"\x00" * size)
                fh.flush()
                os.fsync(fh.fileno())
                fh.seek(0)
                fh.write(os.urandom(size))
                fh.flush()
                os.fsync(fh.fileno())
            fh.seek(0)
            fh.truncate(0)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        pass
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _decode_b64_secret(raw: str) -> bytes:
    compact = "".join(raw.split())
    if not compact:
        raise SigningError("ERR_INVALID_CREDENTIALS", "base64_empty")
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SigningError("ERR_INVALID_CREDENTIALS", "base64_decode") from exc
    if not decoded:
        raise SigningError("ERR_INVALID_CREDENTIALS", "base64_empty")
    return decoded


def load_and_decode_credentials(
    env: Mapping[str, str],
    work_dir: Path,
    secret_paths: list[Path],
) -> DecodedCredentials:
    required = (
        ENV_P12_B64,
        ENV_P12_PASS,
        ENV_NOTARY_KEY_B64,
        ENV_NOTARY_KEY_ID,
        ENV_NOTARY_ISSUER_ID,
    )
    for var in required:
        val = env.get(var, "")
        if not val or not val.strip():
            raise SigningError("ERR_MISSING_CREDENTIALS", var)

    p12_bytes = _decode_b64_secret(env[ENV_P12_B64])
    p8_bytes = _decode_b64_secret(env[ENV_NOTARY_KEY_B64])
    p8_text = p8_bytes.decode("utf-8", errors="replace")
    if PEM_MARKER not in p8_text or PEM_END_MARKER not in p8_text:
        raise SigningError("ERR_INVALID_CREDENTIALS", "notary_key_pem")

    p12_path = work_dir / "signing.p12"
    p8_path = work_dir / "notary.p8"
    secret_paths.extend([p12_path, p8_path])
    write_secret_file(p12_path, p12_bytes)
    write_secret_file(p8_path, p8_bytes)

    return DecodedCredentials(
        p12_path=p12_path,
        p12_password=env[ENV_P12_PASS],
        notary_key_path=p8_path,
        notary_key_id=env[ENV_NOTARY_KEY_ID].strip(),
        notary_issuer_id=env[ENV_NOTARY_ISSUER_ID].strip(),
    )


def acquire_g2_ca_cert(
    work_dir: Path,
    local_cert: Path | None,
    runner: RunnerFn,
) -> Path:
    dst = work_dir / "DeveloperIDG2CA.cer"
    if local_cert is not None:
        if not local_cert.is_file():
            raise SigningError("ERR_CA_SHA256_MISMATCH", "ca_missing")
        dst.write_bytes(local_cert.read_bytes())
    else:
        proc = runner(["/usr/bin/curl", "-fsSL", "--retry", "3", "-o", str(dst), APPLE_G2_CA_URL])
        if proc.returncode != 0 or not dst.is_file():
            dst.unlink(missing_ok=True)
            raise SigningError("ERR_CA_SHA256_MISMATCH", "ca_download")

    got = sha256_file(dst)
    if got != APPLE_G2_CA_SHA256:
        dst.unlink(missing_ok=True)
        raise SigningError("ERR_CA_SHA256_MISMATCH", "ca_digest")
    os.chmod(dst, 0o600)
    return dst


def _parse_keychain_list(stdout: str) -> list[str]:
    out: list[str] = []
    for line in stdout.splitlines():
        item = line.strip().strip('"')
        if item:
            out.append(item)
    return out


class EphemeralKeychain:
    """Isolated ephemeral macOS keychain with signal-guarded restoration and secret shredding."""

    def __init__(
        self,
        work_dir: Path,
        creds: DecodedCredentials,
        g2_ca_path: Path,
        identity_sha1: str,
        team_id: str,
        secret_paths: list[Path],
        runner: RunnerFn = default_runner,
    ) -> None:
        self._work_dir = work_dir
        self._creds = creds
        self._g2_ca_path = g2_ca_path
        self._identity = identity_sha1.upper()
        self._team_id = team_id
        self._secret_paths = secret_paths
        self._runner = runner
        self.keychain_path = work_dir / "bloodcrate-ephemeral.keychain-db"
        self._orig_search_list: list[str] = []
        self._orig_default: str = ""
        self._created = False
        self._search_modified = False
        self._cleaned = False
        self._prev_sigint: object = None
        self._prev_sigterm: object = None
        self._signals_installed = False

    def _run_sec(self, args: list[str], err_code: str = "ERR_KEYCHAIN_SETUP", stage: str = "") -> subprocess.CompletedProcess[str]:
        proc = self._runner(["/usr/bin/security", *args])
        if proc.returncode != 0:
            raise SigningError(err_code, stage or (args[0] if args else "security"))
        return proc

    def _verify_identity(self) -> None:
        proc = self._run_sec(
            ["find-identity", "-v", "-p", "codesigning", str(self.keychain_path)],
            err_code="ERR_IDENTITY_MISMATCH",
            stage="find_identity",
        )
        matched = False
        team_marker = f"({self._team_id})"
        for line in proc.stdout.splitlines():
            up = line.upper()
            if self._identity in up:
                if (
                    "Developer ID Application:" in line
                    and team_marker in line
                    and "REVOKED" not in up
                    and "EXPIRED" not in up
                    and "CSSMERR_" not in up
                ):
                    matched = True
                    break
        if not matched:
            raise SigningError("ERR_IDENTITY_MISMATCH", "identity_team_pin")

    def setup(self) -> Path:
        list_proc = self._run_sec(["list-keychains", "-d", "user"], stage="list_keychains")
        self._orig_search_list = _parse_keychain_list(list_proc.stdout)
        def_proc = self._runner(["/usr/bin/security", "default-keychain", "-d", "user"])
        if def_proc.returncode == 0:
            defs = _parse_keychain_list(def_proc.stdout)
            if defs:
                self._orig_default = defs[0]

        kc_pw = secrets.token_hex(32)
        self._run_sec(["create-keychain", "-p", kc_pw, str(self.keychain_path)], stage="create_keychain")
        self._created = True
        self._run_sec(["set-keychain-settings", "-lut", "21600", str(self.keychain_path)], stage="keychain_settings")
        self._run_sec(["unlock-keychain", "-p", kc_pw, str(self.keychain_path)], stage="unlock_keychain")
        self._run_sec(
            ["import", str(self._g2_ca_path), "-k", str(self.keychain_path), "-T", "/usr/bin/codesign"],
            stage="import_g2_ca",
        )
        # Ensure Apple's pinned public Developer ID G2 CA is also visible to macOS trustd.agent,
        # which searches persistent keychains (login/System) rather than newly added ephemeral ones.
        if self._orig_default:
            g2_chk = self._runner(["/usr/bin/security", "find-certificate", "-c", "Developer ID Certification Authority"])
            if g2_chk.returncode != 0:
                self._runner(["/usr/bin/security", "add-certificates", "-k", self._orig_default, str(self._g2_ca_path)])
        self._run_sec(
            [
                "import",
                str(self._creds.p12_path),
                "-k",
                str(self.keychain_path),
                "-P",
                self._creds.p12_password,
                "-f",
                "pkcs12",
                "-T",
                "/usr/bin/codesign",
                "-T",
                "/usr/bin/security",
            ],
            stage="import_p12",
        )
        self._run_sec(
            [
                "set-key-partition-list",
                "-S",
                "apple-tool:,apple:,codesign:",
                "-s",
                "-k",
                kc_pw,
                str(self.keychain_path),
            ],
            stage="set_partition_list",
        )
        new_list = [str(self.keychain_path)] + [k for k in self._orig_search_list if k != str(self.keychain_path)]
        self._run_sec(["list-keychains", "-d", "user", "-s", *new_list], stage="prepend_keychain")
        self._search_modified = True
        self._verify_identity()
        return self.keychain_path

    def cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        try:
            if self._search_modified and self._orig_search_list:
                self._runner(["/usr/bin/security", "list-keychains", "-d", "user", "-s", *self._orig_search_list])
            if self._orig_default:
                self._runner(["/usr/bin/security", "default-keychain", "-d", "user", "-s", self._orig_default])
        finally:
            if self._created:
                self._runner(["/usr/bin/security", "delete-keychain", str(self.keychain_path)])
                shred_file(self.keychain_path)
            for sp in self._secret_paths:
                shred_file(sp)

    def _on_signal(self, signum: int, _frame: types.FrameType | None) -> None:
        self.cleanup()
        raise SigningError("ERR_INTERRUPTED", f"signal_{signum}")

    def __enter__(self) -> EphemeralKeychain:
        self._prev_sigint = signal.getsignal(signal.SIGINT)
        self._prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)
        self._signals_installed = True
        try:
            self.setup()
        except BaseException:
            self.cleanup()
            if self._signals_installed:
                signal.signal(signal.SIGINT, self._prev_sigint)  # type: ignore[arg-type]
                signal.signal(signal.SIGTERM, self._prev_sigterm)  # type: ignore[arg-type]
                self._signals_installed = False
            raise
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        try:
            self.cleanup()
        finally:
            if self._signals_installed:
                signal.signal(signal.SIGINT, self._prev_sigint)  # type: ignore[arg-type]
                signal.signal(signal.SIGTERM, self._prev_sigterm)  # type: ignore[arg-type]
                self._signals_installed = False
