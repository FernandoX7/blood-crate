#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Offline unit tests for Sparkle 2.10.1 config, plist, CSP notes, and Ed25519 appcast verification."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
from pathlib import Path
import plistlib
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import _ed25519  # noqa: E402
import appcast_xml as ax  # noqa: E402
import macos_sparkle as msp  # noqa: E402


def _load_gen_appcast():
    spec = importlib.util.spec_from_file_location("bloodcrate_gen_appcast_test", RELEASE_DIR / "generate-appcast.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GA = _load_gen_appcast()


def _ed25519_encode_point(pt: tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, _ed25519.P - 2, _ed25519.P)
    ax_c = (x * zi) % _ed25519.P
    ay_c = (y * zi) % _ed25519.P
    raw = bytearray(ay_c.to_bytes(32, "little"))
    if ax_c & 1:
        raw[31] |= 0x80
    return bytes(raw)


def _test_keypair_from_seed(seed: bytes) -> tuple[str, str, bytes]:
    """Derive RFC 8032 Ed25519 public key for a disposable test seed (zero Keychain usage)."""
    h = hashlib.sha512(seed).digest()
    a_bytes = bytearray(h[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 127
    a_bytes[31] |= 64
    a = int.from_bytes(a_bytes, "little")
    pub = _ed25519_encode_point(_ed25519._scalar_mul(_ed25519.BASE, a))
    return base64.b64encode(seed).decode("ascii"), base64.b64encode(pub).decode("ascii"), pub


def _test_rfc8032_sign(seed: bytes, msg: bytes) -> bytes:
    """RFC 8032 pure Ed25519 signing helper strictly for offline mock sign_update unit tests."""
    h = hashlib.sha512(seed).digest()
    a_bytes = bytearray(h[:32])
    a_bytes[0] &= 248
    a_bytes[31] &= 127
    a_bytes[31] |= 64
    a = int.from_bytes(a_bytes, "little")
    prefix = h[32:]
    pub = _ed25519_encode_point(_ed25519._scalar_mul(_ed25519.BASE, a))
    r = int.from_bytes(hashlib.sha512(prefix + msg).digest(), "little") % _ed25519.L
    r_enc = _ed25519_encode_point(_ed25519._scalar_mul(_ed25519.BASE, r))
    k = int.from_bytes(hashlib.sha512(r_enc + pub + msg).digest(), "little") % _ed25519.L
    s = (r + k * a) % _ed25519.L
    return r_enc + s.to_bytes(32, "little")


def _write_fake_sign_update(path: Path) -> Path:
    script = '''#!/usr/bin/env python3
import base64, hashlib, sys
from pathlib import Path
sys.path.insert(0, %r)
import test_sparkle_appcast as tsa

args = sys.argv[1:]
print_only = "-p" in args
target = Path(args[-1])
seed_b64 = sys.stdin.read().strip()
seed = base64.b64decode(seed_b64, validate=True)
data = target.read_bytes()
sig = tsa._test_rfc8032_sign(seed, data)
sig_b64 = base64.b64encode(sig).decode("ascii")
if print_only:
    print(sig_b64)
else:
    trailer = f"<!-- sparkle-signatures:\\nedSignature: {sig_b64}\\nlength: {len(data)}\\n-->\\n".encode("ascii")
    target.write_bytes(data + trailer)
''' % str(RELEASE_DIR)
    path.write_text(script, encoding="utf-8")
    os.chmod(path, 0o755)
    return path


def _make_sample_zip(path: Path, version: str, build: int, pub_b64: str, feed_url: str) -> None:
    plist = plistlib.dumps(
        {
            "CFBundleIdentifier": msp.APP_ID,
            "CFBundleShortVersionString": version,
            "CFBundleVersion": str(build),
            "SUFeedURL": feed_url,
            "SUPublicEDKey": pub_b64,
            **msp.REQUIRED_UPDATER_PLIST_VALUES,
        }
    )
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("BloodCrate.app/Contents/Info.plist", plist)
        zf.writestr("BloodCrate.app/Contents/CodeResources", b"STAPLED_TICKET")


class SparkleAppcastTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test-sparkle-appcast-"))
        self.seed = hashlib.sha256(b"bloodcrate-unit-test-ephemeral-seed-v1").digest()
        self.seed_b64, self.pub_b64, self.pub_raw = _test_keypair_from_seed(self.seed)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_committed_updater_config_is_valid_and_prime_order(self) -> None:
        cfg = msp.read_updater_config(RELEASE_DIR / "updater-config.json")
        self.assertEqual(cfg["schema_version"], 1)
        self.assertEqual(cfg["application"], "com.bloodcrate.BloodCrate")
        self.assertGreaterEqual(cfg["build_number"], 1)
        self.assertEqual(cfg["macos"]["feed_url"], "https://bloodcrate.com/updates/macos/appcast.xml")
        msp.validate_public_ed_key(cfg["macos"]["sparkle_public_ed_key"])

    def test_plist_contract_enforces_required_and_forbids_unsafe_keys(self) -> None:
        valid = {
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "1",
            "SUFeedURL": msp.DEFAULT_FEED_URL,
            "SUPublicEDKey": self.pub_b64,
            **msp.REQUIRED_UPDATER_PLIST_VALUES,
        }
        msp.validate_info_plist(valid, version="0.1.0", build_number=1, expected_public_ed_key=self.pub_b64)
        for bad_key in msp.FORBIDDEN_PLIST_KEYS:
            mutated = dict(valid)
            mutated[bad_key] = True
            with self.assertRaises(ValueError):
                msp.validate_info_plist(mutated)
        # Disallow insecure HTTP feed without loopback opt-in.
        bad_feed = dict(valid, SUFeedURL="http://bloodcrate.com/appcast.xml")
        with self.assertRaises(ValueError):
            msp.validate_info_plist(bad_feed)

    def test_csp_release_notes_blocks_scripts_comments_and_css_urls(self) -> None:
        html = ax.render_release_notes_html("0.1.0", "Initial release", ["Fast Apple Silicon VM"])
        ax.validate_release_notes_html(html)
        for bad in (
            html.replace(b"</body>", b"<script>alert(1)</script></body>"),
            html.replace(b"</body>", b"<!-- comment --></body>"),
            html.replace(b"margin: 16px;", b"background: url(https://evil.test/x);"),
            html.replace(b"default-src 'none'; style-src 'unsafe-inline'", b"default-src *"),
        ):
            with self.assertRaises(ax.AppcastError):
                ax.validate_release_notes_html(bad)

    def test_generate_and_verify_signed_appcast_with_mock_and_real_sign_update(self) -> None:
        zip_v1 = self.tmp / "BloodCrate-0.1.0-arm64.zip"
        _make_sample_zip(zip_v1, "0.1.0", 1, self.pub_b64, msp.DEFAULT_FEED_URL)
        out_v1 = self.tmp / "out-v1"

        # Use real cached Sparkle 2.10.1 sign_update if present, else deterministic mock sign_update.
        cached_sign = Path.home() / ".cache/bloodcrate/sparkle/2.10.1/extracted/bin/sign_update"
        sign_bin = cached_sign if (cached_sign.is_file() and os.access(cached_sign, os.X_OK)) else _write_fake_sign_update(self.tmp / "sign_update")

        res1 = GA.generate_signed_appcast(
            version="0.1.0",
            build=1,
            zip_path=zip_v1,
            output_dir=out_v1,
            sign_update_bin=sign_bin,
            public_key_b64=self.pub_b64,
            summary="BloodCrate 0.1.0 release.",
            highlights=["Pinned Sparkle 2.10.1 updater"],
            private_key_seed=self.seed_b64,
            published_at="2026-12-29T12:00:00Z",
            require_stapled_ticket=True,
        )
        self.assertEqual(res1["build"], 1)

        # Verify independently with public key ONLY.
        ver = GA.verify_appcast(
            out_v1 / "appcast.xml",
            self.pub_b64,
            zip_path=zip_v1,
            notes_path=out_v1 / "notes/0.1.0.html",
            expected_version="0.1.0",
            expected_build=1,
            require_stapled_ticket=True,
        )
        self.assertEqual(ver["item_count"], 1)

        # Tampering even 1 byte of appcast.xml must fail Ed25519 verification.
        tampered = self.tmp / "tampered.xml"
        tampered.write_bytes((out_v1 / "appcast.xml").read_bytes().replace(b"BloodCrate 0.1.0", b"BloodCrate 0.1.9"))
        with self.assertRaises(ax.AppcastError):
            GA.verify_appcast(tampered, self.pub_b64)

        # Upgrading 0.1.0 (build 1) -> 0.1.1 (build 2) preserves prior item in descending order.
        zip_v2 = self.tmp / "BloodCrate-0.1.1-arm64.zip"
        _make_sample_zip(zip_v2, "0.1.1", 2, self.pub_b64, msp.DEFAULT_FEED_URL)
        out_v2 = self.tmp / "out-v2"
        GA.generate_signed_appcast(
            version="0.1.1",
            build=2,
            zip_path=zip_v2,
            output_dir=out_v2,
            sign_update_bin=sign_bin,
            public_key_b64=self.pub_b64,
            summary="BloodCrate 0.1.1 update.",
            private_key_seed=self.seed_b64,
            existing_appcast=out_v1 / "appcast.xml",
            require_stapled_ticket=True,
        )
        ver2 = GA.verify_appcast(out_v2 / "appcast.xml", self.pub_b64, zip_path=zip_v2, expected_version="0.1.1", expected_build=2)
        self.assertEqual(ver2["item_count"], 2)

        # Downgrade/replay with build 2 against existing build 2 must be refused.
        with self.assertRaises(ax.AppcastError):
            GA.generate_signed_appcast(
                version="0.1.1",
                build=2,
                zip_path=zip_v2,
                output_dir=self.tmp / "out-downgrade",
                sign_update_bin=sign_bin,
                public_key_b64=self.pub_b64,
                summary="Replay test.",
                private_key_seed=self.seed_b64,
                existing_appcast=out_v2 / "appcast.xml",
            )


if __name__ == "__main__":
    unittest.main()
