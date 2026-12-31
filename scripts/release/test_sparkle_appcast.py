#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Offline unit tests for Sparkle 2.10.1 config, plist, CSP notes, and Ed25519 appcast verification."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import stat
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import _ed25519  # noqa: E402
import appcast_xml as ax  # noqa: E402
import macos_security as ms  # noqa: E402
import macos_sparkle as msp  # noqa: E402
import test_sign_macos as tsm  # noqa: E402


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
    script = f"#!{sys.executable}\n" + '''import base64, hashlib, sys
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
        # Disallow insecure HTTP feed without loopback opt-in, bad ports, backslashes, and missing loopback path.
        bad_feed = dict(valid, SUFeedURL="http://bloodcrate.com/appcast.xml")
        with self.assertRaises(ValueError):
            msp.validate_info_plist(bad_feed)
        for bad_url in (
            "https://bloodcrate.com:99999/appcast.xml",
            "https://bloodcrate.com\\evil.com/appcast.xml",
            "http://127.0.0.1:8080",
        ):
            with self.assertRaises(ValueError):
                msp.validate_feed_url(bad_url, allow_loopback=True)
        msp.validate_feed_url("http://127.0.0.1:8080/appcast.xml", allow_loopback=True)

    def test_csp_release_notes_blocks_scripts_comments_and_css_urls(self) -> None:
        html = ax.render_release_notes_html("0.1.0", "Initial release", ["Fast Apple Silicon VM"])
        ax.validate_release_notes_html(html)
        for bad in (
            html.replace(b"</body>", b"<script>alert(1)</script></body>"),
            html.replace(b"</body>", b"<!-- comment --></body>"),
            html.replace(b"margin: 16px;", b"background: url(https://evil.test/x);"),
            html.replace(b"</style>", b"body{background:url(https://evil.test/x);}"),
            html.replace(b"default-src 'none'; style-src 'unsafe-inline'", b"default-src *"),
        ):
            with self.assertRaises(ax.AppcastError):
                ax.validate_release_notes_html(bad)

    def test_generate_and_verify_signed_appcast_with_mock_and_real_sign_update(self) -> None:
        zip_v1 = self.tmp / "BloodCrate-0.1.0-arm64.zip"
        _make_sample_zip(zip_v1, "0.1.0", 1, self.pub_b64, msp.DEFAULT_FEED_URL)
        out_v1 = self.tmp / "out-v1"

        # Use real cached Sparkle 2.10.1 sign_update if present, else deterministic mock sign_update.
        xdg_c = os.environ.get("XDG_CACHE_HOME", "")
        def_cache = (Path(xdg_c) / "bloodcrate") if xdg_c else (Path.home() / ".cache/bloodcrate")
        cache_root = Path(os.environ.get("BLOODCRATE_CACHE_DIR") or str(def_cache))
        cached_sign = cache_root / "sparkle/2.10.1/extracted/bin/sign_update"
        sign_bin = cached_sign if (cached_sign.is_file() and os.access(cached_sign, os.X_OK)) else _write_fake_sign_update(self.tmp / "sign_update")

        res1 = GA.generate_signed_appcast(
            version="0.1.0",
            build=1,
            zip_path=zip_v1,
            output_dir=out_v1,
            sign_update_bin=sign_bin,
            public_key_b64=self.pub_b64,
            summary="Blood Crate 0.1.0 release.",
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
        tampered.write_bytes((out_v1 / "appcast.xml").read_bytes().replace(b"Blood Crate 0.1.0", b"Blood Crate 0.1.9"))
        with self.assertRaises(ax.AppcastError):
            GA.verify_appcast(tampered, self.pub_b64)

        # Upgrading 0.1.0 (build 1) -> 0.1.1 (build 2) preserves prior item in descending order with two-word prose.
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
            summary="Blood Crate 0.1.1 patch release.",
            highlights=["Per-glyph CJK and emoji terminal grid alignment", "Draggable resizable navigation sidebar"],
            private_key_seed=self.seed_b64,
            existing_appcast=out_v1 / "appcast.xml",
            require_stapled_ticket=True,
        )
        ver2 = GA.verify_appcast(
            out_v2 / "appcast.xml",
            self.pub_b64,
            zip_path=zip_v2,
            notes_path=out_v2 / "notes/0.1.1.html",
            expected_version="0.1.1",
            expected_build=2,
        )
        self.assertEqual(ver2["item_count"], 2)
        xml_v2 = (out_v2 / "appcast.xml").read_text(encoding="utf-8")
        notes_v2 = (out_v2 / "notes/0.1.1.html").read_text(encoding="utf-8")
        self.assertIn("<title>Blood Crate Updates</title>", xml_v2)
        self.assertIn("<title>Blood Crate 0.1.1</title>", xml_v2)
        self.assertIn("BloodCrate-0.1.1-arm64.zip", xml_v2)
        self.assertIn("<h1>Blood Crate 0.1.1</h1>", notes_v2)
        self.assertIn("<li>Per-glyph CJK and emoji terminal grid alignment</li>", notes_v2)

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

        # Invalid published_at, malformed pubDate, umask-077 notes dir mode, and failed-verify temp cleanup.
        with self.assertRaises(ax.AppcastError):
            GA.generate_signed_appcast(
                version="0.1.0", build=1, zip_path=zip_v1, output_dir=self.tmp / "out-bad-ts",
                sign_update_bin=sign_bin, public_key_b64=self.pub_b64, summary="Bad ts.",
                private_key_seed=self.seed_b64, published_at="not-a-timestamp",
            )
        raw_xml = (out_v1 / "appcast.xml").read_bytes()
        xml_body, _, _ = ax.extract_sparkle_feed_signature(raw_xml)
        with self.assertRaises(ax.AppcastError):
            ax.parse_appcast_items(xml_body.replace(b"<pubDate>", b"<pubDate>GARBAGE "))

        out_u = self.tmp / "out-umask"
        prev_u = os.umask(0o077)
        try:
            GA.generate_signed_appcast(
                version="0.1.0", build=1, zip_path=zip_v1, output_dir=out_u,
                sign_update_bin=sign_bin, public_key_b64=self.pub_b64, summary="Umask check.",
                private_key_seed=self.seed_b64, require_stapled_ticket=True,
            )
        finally:
            os.umask(prev_u)
        self.assertEqual(stat.S_IMODE((out_u / "notes").stat().st_mode), 0o755)

        _, wrong_pub_b64, _ = _test_keypair_from_seed(hashlib.sha256(b"wrong-key-seed").digest())
        out_clean = self.tmp / "out-clean"
        with self.assertRaises(ax.AppcastError):
            GA.generate_signed_appcast(
                version="0.1.0", build=1, zip_path=zip_v1, output_dir=out_clean,
                sign_update_bin=sign_bin, public_key_b64=wrong_pub_b64, summary="Verify fail.",
                private_key_seed=self.seed_b64,
            )
        self.assertEqual([p.name for p in out_clean.rglob("*.tmp.*")], [])

    def test_sign_macos_transactional_appcast_integration_and_rollback(self) -> None:
        app = tsm.make_test_app(self.tmp)
        (app / "Contents/Info.plist").write_bytes(
            plistlib.dumps(
                {
                    "CFBundleIdentifier": msp.APP_ID,
                    "CFBundleShortVersionString": "0.1.0",
                    "CFBundleVersion": "1",
                    "SUFeedURL": msp.DEFAULT_FEED_URL,
                    "SUPublicEDKey": self.pub_b64,
                    **msp.REQUIRED_UPDATER_PLIST_VALUES,
                }
            )
        )
        cfg_data = msp.read_updater_config(RELEASE_DIR / "updater-config.json")
        cfg_data["build_number"] = 1
        cfg_data["macos"]["sparkle_public_ed_key"] = self.pub_b64
        cfg_data["macos"]["release_notes_base_url"] = "https://updates.example.test/notes/"
        cfg_data["macos"]["download_base_url"] = "https://downloads.example.test/rel/"
        custom_cfg = self.tmp / "updater-config.json"
        custom_cfg.write_text(json.dumps(cfg_data), encoding="utf-8")

        ent = self.tmp / "vmm.entitlements"
        ent.write_text(tsm.VMM_ENT_XML, encoding="utf-8")
        icon = self.tmp / "AppIcon.icns"
        icon.write_bytes(b"ICNS")
        bg = self.tmp / "bg.tiff"
        bg.write_bytes(b"TIFF")
        ca = self.tmp / "ca.cer"
        ca.write_bytes(b"FAKE_CA")
        ca_sha = ms.sha256_file(ca)
        fake_sp = self.tmp / "syspolicy_check"
        fake_sp.write_text("#!/bin/sh\n", encoding="utf-8")
        fake_sign = _write_fake_sign_update(self.tmp / "sign_update")

        # 1. Appcast failure must NOT publish .dmg or .zip into output_dir (strictly transactional).
        out_fail = self.tmp / "out-sign-fail"
        sim_fail = tsm.SimulatedMacSigningRunner()
        try:
            sc_fail = tsm.SM.SignConfig(
                app_path=app, output_dir=out_fail, version="0.1.0",
                identity_sha1=tsm.FAKE_SHA1, team_id=tsm.FAKE_TEAM,
                entitlements_path=ent, icon_path=icon, bg_path=bg,
                g2_ca_cert=ca, syspolicy_bin=fake_sp,
                generate_appcast=True, updater_config=custom_cfg,
                sign_update_bin=self.tmp / "missing_sign_update",
            )
            with mock.patch.object(ms, "APPLE_G2_CA_SHA256", ca_sha):
                with self.assertRaises(ms.SigningError) as ctx:
                    tsm.SM.run_signing_pipeline(sc_fail, env=tsm.make_env(), runner=sim_fail, dmg_builder=sim_fail.fake_dmg_builder)
            self.assertEqual(ctx.exception.code, "ERR_APPCAST_FAILED")
            self.assertFalse((out_fail / "BloodCrate-0.1.0-arm64.dmg").exists())
            self.assertFalse((out_fail / "BloodCrate-0.1.0-arm64.zip").exists())
            self.assertFalse((out_fail / "appcast.xml").exists())
        finally:
            sim_fail.cleanup()

        # 2. Full success with real ZIP creation emits verified appcast using config URLs and 0755 notes/.
        out_ok = self.tmp / "out-sign-ok"
        sim_ok = tsm.SimulatedMacSigningRunner()
        orig_call = sim_ok.__call__

        def _real_zip_runner(cmd: list[str]):
            if Path(cmd[0]).name == "ditto" and "-c" in cmd:
                src, dst = Path(cmd[-2]), Path(cmd[-1])
                with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for dp, _, fns in os.walk(src):
                        for fn in fns:
                            fp = Path(dp) / fn
                            zf.write(fp, fp.relative_to(src.parent).as_posix())
                snap = sim_ok._backing / f"zip-{len(sim_ok.zip_store)}"
                shutil.copytree(src, snap / src.name, symlinks=True)
                sim_ok.zip_store[str(dst)] = snap
                return tsm.subprocess.CompletedProcess(cmd, 0, "", "")
            return orig_call(cmd)

        try:
            env_ok = {**tsm.make_env(), "BLOODCRATE_SPARKLE_PRIVATE_KEY": self.seed_b64}
            sc_ok = tsm.SM.SignConfig(
                app_path=app, output_dir=out_ok, version="0.1.0",
                identity_sha1=tsm.FAKE_SHA1, team_id=tsm.FAKE_TEAM,
                entitlements_path=ent, icon_path=icon, bg_path=bg,
                g2_ca_cert=ca, syspolicy_bin=fake_sp,
                generate_appcast=True, updater_config=custom_cfg,
                sign_update_bin=fake_sign,
                release_summary="Blood Crate 0.1.0 release.",
                release_highlights=("Per-glyph CJK and emoji alignment", "Draggable resizable sidebar"),
            )
            with mock.patch.object(ms, "APPLE_G2_CA_SHA256", ca_sha):
                res = tsm.SM.run_signing_pipeline(sc_ok, env=env_ok, runner=_real_zip_runner, dmg_builder=sim_ok.fake_dmg_builder)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(stat.S_IMODE((out_ok / "notes").stat().st_mode), 0o755)
            ver = GA.verify_appcast(
                out_ok / "appcast.xml", self.pub_b64,
                zip_path=out_ok / "BloodCrate-0.1.0-arm64.zip",
                notes_path=out_ok / "notes/0.1.0.html",
                expected_version="0.1.0", expected_build=1, require_stapled_ticket=True,
            )
            self.assertEqual(ver["items"][0].enclosure_url, "https://downloads.example.test/rel/v0.1.0/BloodCrate-0.1.0-arm64.zip")
            self.assertEqual(ver["items"][0].release_notes_url, "https://updates.example.test/notes/0.1.0.html")
            notes_ok = (out_ok / "notes/0.1.0.html").read_text(encoding="utf-8")
            self.assertIn("<h1>Blood Crate 0.1.0</h1>", notes_ok)
            self.assertIn("<li>Per-glyph CJK and emoji alignment</li>", notes_ok)
            self.assertIn("<li>Draggable resizable sidebar</li>", notes_ok)
            sums = (out_ok / "SHA256SUMS.txt").read_text(encoding="utf-8")
            self.assertIn("BloodCrate-0.1.0-arm64.dmg", sums)
            self.assertIn("BloodCrate-0.1.0-arm64.zip", sums)
            self.assertNotIn("appcast.xml", sums)
            self.assertEqual(res["artifacts"]["appcast"]["filename"], "appcast.xml")
            self.assertEqual(res["artifacts"]["appcast"]["notes_filename"], "notes/0.1.0.html")
        finally:
            sim_ok.cleanup()


if __name__ == "__main__":
    unittest.main()
