#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Offline unit tests for scripts/release/sign-macos.py and Sparkle 2.10.1 signing invariants."""

from __future__ import annotations

import base64
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

import macos_codesign as mc  # noqa: E402
import macos_security as ms  # noqa: E402
import macos_sparkle as msp  # noqa: E402


def load_sign_macos():
    spec = importlib.util.spec_from_file_location("bloodcrate_sign_macos_test", RELEASE_DIR / "sign-macos.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SM = load_sign_macos()

FAKE_SHA1 = "A1B2C3D4E5F60718293A4B5C6D7E8F9011223344"
FAKE_TEAM = "AB12CD34EF"
FAKE_P12 = b"FAKE_PKCS12_BYTES_FOR_UNIT_TEST"
FAKE_PEM = (
    ms.PEM_MARKER + "\n"
    + "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgFAKEUNITTESTKEY\n"
    + ms.PEM_END_MARKER + "\n"
).encode("utf-8")
TEST_PUB_KEY = "VEQpGs/ubvnkiShAx3XGBngcLjrVEoR1W3pCIa1psCA="

VMM_ENT_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "https://www.apple.com/DTDs/PropertyList-1.0.dtd">'
    '<plist version="1.0"><dict><key>com.apple.security.virtualization</key><true/></dict></plist>\n'
)


def make_env() -> dict[str, str]:
    return {
        ms.ENV_P12_B64: base64.b64encode(FAKE_P12).decode("ascii"),
        ms.ENV_P12_PASS: "SuperSecretP12Pass!99",
        ms.ENV_NOTARY_KEY_B64: base64.b64encode(FAKE_PEM).decode("ascii"),
        ms.ENV_NOTARY_KEY_ID: "KEYID12345",
        ms.ENV_NOTARY_ISSUER_ID: "00000000-1111-2222-3333-444444444444",
    }


def make_valid_plist_bytes(version: str = "0.1.0", build: str = "1") -> bytes:
    payload = {
        "CFBundleIdentifier": msp.APP_ID,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": build,
        "SUFeedURL": msp.DEFAULT_FEED_URL,
        "SUPublicEDKey": TEST_PUB_KEY,
        **msp.REQUIRED_UPDATER_PLIST_VALUES,
    }
    return plistlib.dumps(payload)


def make_test_app(parent: Path) -> Path:
    app = parent / "BloodCrate.app"
    macos = app / "Contents" / "MacOS"
    guest = app / "Contents" / "Resources" / "guest"
    vm_scripts = app / "Contents" / "Resources" / "scripts" / "vm"
    sp_root = app / "Contents" / "Frameworks" / "Sparkle.framework"
    sp_ver = sp_root / "Versions" / "B"
    sp_upd = sp_ver / "Updater.app" / "Contents" / "MacOS"
    for d in (macos, guest, vm_scripts, sp_ver / "Resources", sp_upd):
        d.mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(make_valid_plist_bytes())
    arm64_hdr = msp.ARM64_MACHO_PREFIX
    for name in ("bloodcrate-vmm", "bloodcrate-daemon", "bcrate", "bloodcrate-gui"):
        p = macos / name
        p.write_bytes(arm64_hdr + name.encode("utf-8"))
        os.chmod(p, 0o755)
    os.symlink("bcrate", macos / "bcr")
    for sp_bin in (sp_ver / "Sparkle", sp_ver / "Autoupdate", sp_upd / "Updater"):
        sp_bin.write_bytes(arm64_hdr + sp_bin.name.encode("utf-8"))
        os.chmod(sp_bin, 0o755)
    os.symlink("B", sp_root / "Versions" / "Current")
    os.symlink("Versions/Current/Sparkle", sp_root / "Sparkle")
    os.symlink("Versions/Current/Resources", sp_root / "Resources")
    os.symlink("Versions/Current/Autoupdate", sp_root / "Autoupdate")
    os.symlink("Versions/Current/Updater.app", sp_root / "Updater.app")
    # Static Linux ARM64 ELF binary must NOT be classified as Mach-O.
    (guest / "guest_init").write_bytes(b"\x7fELF\x02\x01\x01\x00GUEST_INIT")
    (app / "Contents" / "Resources" / "Assets.car").write_bytes(b"CTAR_ASSETS_CAR")
    (app / "Contents" / "Resources" / "AppIcon.icns").write_bytes(b"ICNS")
    (app / "Contents" / "Resources" / "MenuBarTemplate.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    (app / "Contents" / "Resources" / "LICENSE-SPARKLE").write_text("MIT License (Sparkle)\n", encoding="utf-8")
    (vm_scripts / "pack-initramfs.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    os.chmod(vm_scripts / "pack-initramfs.sh", 0o755)
    return app


def _identifier_for_target(target_path: str) -> str:
    name = Path(target_path).name
    mapping = {
        "Autoupdate": "org.sparkle-project.Sparkle.Autoupdate",
        "Updater": "org.sparkle-project.Sparkle.Updater",
        "Updater.app": "org.sparkle-project.Sparkle.Updater",
        "Sparkle": "org.sparkle-project.Sparkle",
        "Sparkle.framework": "org.sparkle-project.Sparkle",
        "bloodcrate-gui": msp.APP_ID,
        "BloodCrate.app": msp.APP_ID,
    }
    return mapping.get(name, f"com.bloodcrate.{name}")


class SimulatedMacSigningRunner:
    def __init__(
        self,
        *,
        identity_sha1: str = FAKE_SHA1,
        team_id: str = FAKE_TEAM,
        bad_entitlement_target: str = "",
        reject_notary_log: str = "",
        corrupt_mounted_dmg_app: bool = False,
        interrupt_on_stage: str = "",
        revoked_identity: bool = False,
    ) -> None:
        self.calls: list[list[str]] = []
        self.signed_targets: list[str] = []
        self.signed_cmds: list[list[str]] = []
        self.identity_sha1 = identity_sha1
        self.team_id = team_id
        self.bad_entitlement_target = bad_entitlement_target
        self.reject_notary_log = reject_notary_log
        self.corrupt_mounted_dmg_app = corrupt_mounted_dmg_app
        self.interrupt_on_stage = interrupt_on_stage
        self.revoked_identity = revoked_identity
        self.spoof_identifier = False
        self.zip_store: dict[str, Path] = {}
        self.dmg_store: dict[str, Path] = {}
        self.keychain_deleted = False
        self.keychain_restored = False
        self.orig_keychains = ['"/tmp/login.keychain-db"', '"/tmp/other.keychain-db"']
        self.secret_files_seen: list[Path] = []
        self._backing = Path(tempfile.mkdtemp(prefix="sim-sign-backing-"))

    def cleanup(self) -> None:
        shutil.rmtree(self._backing, ignore_errors=True)

    def fake_dmg_builder(self, app_path: Path, output_dmg: Path, **_kwargs: object) -> Path:
        if self.interrupt_on_stage == "build_dmg":
            raise KeyboardInterrupt("interrupted during DMG build")
        output_dmg.write_bytes(b"ULFO_SIGNED_DMG")
        snap = self._backing / f"dmg-{len(self.dmg_store)}"
        shutil.copytree(app_path, snap / "BloodCrate.app", symlinks=True)
        if self.corrupt_mounted_dmg_app:
            (snap / "BloodCrate.app" / "Contents" / "PkgInfo").write_text("TAMPERED", encoding="utf-8")
        self.dmg_store[str(output_dmg)] = snap
        return output_dmg

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(cmd))
        exe = Path(cmd[0]).name

        if exe == "security":
            sub = cmd[1]
            if sub == "list-keychains" and "-s" not in cmd:
                return subprocess.CompletedProcess(cmd, 0, "\n".join(self.orig_keychains) + "\n", "")
            if sub == "list-keychains" and "-s" in cmd:
                if cmd[cmd.index("-s") + 1 :] == ["/tmp/login.keychain-db", "/tmp/other.keychain-db"]:
                    self.keychain_restored = True
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "default-keychain":
                return subprocess.CompletedProcess(cmd, 0, '"/tmp/login.keychain-db"\n', "")
            if sub == "create-keychain":
                Path(cmd[-1]).write_bytes(b"KEYCHAIN")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "import":
                p = Path(cmd[2])
                if p.suffix == ".p12":
                    self.secret_files_seen.append(p)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "find-identity":
                suffix = " (CSSMERR_TP_CERT_REVOKED)" if self.revoked_identity else ""
                out = f'  1) {self.identity_sha1} "Developer ID Application: BloodCrate ({self.team_id})"{suffix}\n'
                return subprocess.CompletedProcess(cmd, 0, out, "")
            if sub == "delete-keychain":
                self.keychain_deleted = True
                Path(cmd[-1]).unlink(missing_ok=True)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        if exe == "ditto":
            if "-c" in cmd:
                src, dst = Path(cmd[-2]), Path(cmd[-1])
                dst.write_bytes(b"ZIP_ARCHIVE")
                snap = self._backing / f"zip-{len(self.zip_store)}"
                shutil.copytree(src, snap / src.name, symlinks=True)
                self.zip_store[str(dst)] = snap
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "-x" in cmd:
                # Mirror real macOS ditto: symlinks extracted under active process umask.
                cur_umask = os.umask(0o022)
                os.umask(cur_umask)
                src_zip, dst_dir = Path(cmd[-2]), Path(cmd[-1])
                shutil.copytree(self.zip_store[str(src_zip)], dst_dir, symlinks=True, dirs_exist_ok=True)
                if os.chmod in os.supports_follow_symlinks:
                    for dp, dns, fns in os.walk(dst_dir, followlinks=False):
                        for nm in dns + fns:
                            if (cand := Path(dp) / nm).is_symlink():
                                os.chmod(cand, 0o777 & ~cur_umask, follow_symlinks=False)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            shutil.copytree(Path(cmd[-2]), Path(cmd[-1]), symlinks=True)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        if exe == "codesign":
            if "--sign" in cmd:
                target_p = Path(cmd[-1])
                self.signed_targets.append(target_p.name)
                self.signed_cmds.append(list(cmd))
                if target_p.is_dir() and target_p.name == "BloodCrate.app":
                    cs_dir = target_p / "Contents" / "_CodeSignature"
                    cs_dir.mkdir(parents=True, exist_ok=True)
                    cr = cs_dir / "CodeResources"
                    cr.write_bytes(b"<plist>CODERESOURCES</plist>")
                    os.chmod(cr, 0o600)
                if self.interrupt_on_stage == "codesign_dmg" and cmd[-1].endswith(".dmg"):
                    raise KeyboardInterrupt("interrupted during codesign")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "--verify" in cmd:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if "--entitlements" in cmd:
                name = Path(cmd[-1]).name
                if self.bad_entitlement_target == name:
                    return subprocess.CompletedProcess(cmd, 0, "" if name == "bloodcrate-vmm" else VMM_ENT_XML, "")
                return subprocess.CompletedProcess(cmd, 0, VMM_ENT_XML if name == "bloodcrate-vmm" else "", "")
            if "--display" in cmd:
                ident = _identifier_for_target(cmd[-1])
                if self.spoof_identifier and ident == "org.sparkle-project.Sparkle":
                    ident = "org.sparkle-project.Sparkle.Evil"
                stderr = (
                    f"Executable={cmd[-1]}\n"
                    f"Identifier={ident}\n"
                    "CodeDirectory v=20500 flags=0x10000(runtime)\n"
                    "Authority=Developer ID Application: BloodCrate\n"
                    "Timestamp=2026-12-28 12:00:00 +0000\n"
                    f"TeamIdentifier={self.team_id}\n"
                )
                return subprocess.CompletedProcess(cmd, 0, "", stderr)

        if exe == "xcrun":
            tool, sub = cmd[1], cmd[2]
            if tool == "notarytool" and sub == "submit":
                kp = Path(cmd[cmd.index("--key") + 1])
                self.secret_files_seen.append(kp)
                kind = "dmg" if cmd[3].endswith(".dmg") else "app"
                if self.interrupt_on_stage == f"notary_{kind}":
                    raise KeyboardInterrupt("interrupted during notary")
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"id": f"sub-{kind}-001", "status": "Accepted"}), "")
            if tool == "notarytool" and sub == "log":
                kind = "dmg" if "dmg" in cmd[-2] else "app"
                data = {"status": "Invalid", "issues": [{"severity": "error"}]} if self.reject_notary_log == kind else {"status": "Accepted", "issues": []}
                Path(cmd[-1]).write_text(json.dumps(data), encoding="utf-8")
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if tool == "stapler" and sub == "staple":
                target = Path(cmd[3])
                if target.is_dir():
                    ticket = target / "Contents" / "CodeResources"
                    ticket.write_bytes(b"STAPLED_TICKET")
                    os.chmod(ticket, 0o600)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if tool == "stapler" and sub == "validate":
                return subprocess.CompletedProcess(cmd, 0, "", "")

        if exe == "hdiutil":
            if cmd[1] == "attach":
                shutil.copytree(self.dmg_store[cmd[2]], Path(cmd[cmd.index("-mountpoint") + 1]), symlinks=True, dirs_exist_ok=True)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[1] == "detach":
                shutil.rmtree(Path(cmd[2]), ignore_errors=True)
                return subprocess.CompletedProcess(cmd, 0, "", "")

        return subprocess.CompletedProcess(cmd, 0, "", "")


class SignMacOSTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test-sign-macos-"))
        self.app = make_test_app(self.tmp)
        self.out_dir = self.tmp / "out"
        self.ent = self.tmp / "vmm.entitlements"; self.ent.write_text(VMM_ENT_XML, encoding="utf-8")
        self.icon = self.tmp / "AppIcon.icns"; self.icon.write_bytes(b"ICNS")
        self.bg = self.tmp / "dmg-background.tiff"; self.bg.write_bytes(b"TIFF")
        self.ca_cer = self.tmp / "DeveloperIDG2CA.cer"; self.ca_cer.write_bytes(b"FAKE_G2_CA_CERT")
        self.ca_sha = ms.sha256_file(self.ca_cer)
        self.fake_syspolicy = self.tmp / "syspolicy_check"; self.fake_syspolicy.write_text("#!/bin/sh\n", encoding="utf-8")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cfg(self, identity: str = FAKE_SHA1, team_id: str = FAKE_TEAM) -> SM.SignConfig:
        return SM.SignConfig(
            app_path=self.app, output_dir=self.out_dir, version="0.1.0",
            identity_sha1=identity, team_id=team_id, entitlements_path=self.ent,
            icon_path=self.icon, bg_path=self.bg, g2_ca_cert=self.ca_cer, syspolicy_bin=self.fake_syspolicy,
        )

    def test_full_inside_out_sparkle_signing_and_dual_notary(self) -> None:
        sim = SimulatedMacSigningRunner()
        try:
            with mock.patch.object(ms, "APPLE_G2_CA_SHA256", self.ca_sha):
                res = SM.run_signing_pipeline(self._cfg(), env=make_env(), runner=sim, dmg_builder=sim.fake_dmg_builder)
            self.assertEqual(res["status"], "ok")
            self.assertEqual(res["diagnostic_code"], "OK")
            self.assertTrue(res["syspolicy_distribution_verified"])
            self.assertTrue(res["mounted_dmg_app_byte_equal"])

            # Strict 8-step inside-out order + DMG (zero --deep when signing).
            self.assertEqual(sim.signed_targets, [
                "Autoupdate", "Updater", "Updater.app", "Sparkle.framework",
                "bloodcrate-vmm", "bloodcrate-daemon", "bcrate", "BloodCrate.app", "BloodCrate-0.1.0-arm64.dmg",
            ])
            for sc in sim.signed_cmds:
                self.assertNotIn("--deep", sc)
            autoupdate_cmd = sim.signed_cmds[0]
            self.assertIn("--identifier", autoupdate_cmd)
            self.assertIn("org.sparkle-project.Sparkle.Autoupdate", autoupdate_cmd)

            self.assertTrue(sim.keychain_restored and sim.keychain_deleted)
            self.assertGreaterEqual(len(sim.secret_files_seen), 2)
            for sp in sim.secret_files_seen:
                self.assertFalse(sp.exists())
            part_cmds = [c for c in sim.calls if len(c) > 1 and c[1] == "set-key-partition-list"]
            self.assertEqual(len(part_cmds), 1)
            self.assertIn("apple-tool:,apple:,codesign:", part_cmds[0])
            submits = [c for c in sim.calls if len(c) > 2 and c[1] == "notarytool" and c[2] == "submit"]
            logs = [c for c in sim.calls if len(c) > 2 and c[1] == "notarytool" and c[2] == "log"]
            self.assertEqual(len(submits), 2)
            self.assertEqual(len(logs), 2)
            pre_cr = sim.zip_store[submits[0][3]] / "BloodCrate.app/Contents/_CodeSignature/CodeResources"
            self.assertEqual(os.stat(pre_cr).st_mode & 0o777, 0o644)
            sums = (self.out_dir / "SHA256SUMS.txt").read_text(encoding="utf-8")
            self.assertIn("BloodCrate-0.1.0-arm64.dmg", sums)
            self.assertIn("BloodCrate-0.1.0-arm64.zip", sums)
            res_text = (self.out_dir / "signing-result.json").read_text(encoding="utf-8")
            self.assertNotIn("SuperSecretP12Pass!99", res_text)
            self.assertNotIn(ms.PEM_MARKER, res_text)
            self.assertNotIn(chr(47) + "Users" + chr(47), res_text)
        finally:
            sim.cleanup()

    def test_refuses_sparkle_entitlements_stripped_xpc_and_forbidden_plist_keys(self) -> None:
        # Unexpected rogue Mach-O inside Resources must fail closed.
        rogue = self.app / "Contents/Resources/rogue_macho"
        rogue.write_bytes(msp.ARM64_MACHO_PREFIX + b"ROGUE")
        try:
            with self.assertRaises(ms.SigningError) as ctx:
                mc.verify_macho_inventory(self.app)
            self.assertEqual(ctx.exception.code, "ERR_UNEXPECTED_MACHO")
        finally:
            rogue.unlink(missing_ok=True)

        # Unthinned universal (fat) Sparkle Mach-O and umask-077 0o700 symlink must fail closed.
        sp_bin = self.app / msp.SPARKLE_BIN
        orig_sp = sp_bin.read_bytes()
        sp_bin.write_bytes(b"\xca\xfe\xba\xbe" + b"\x00" * 60)
        try:
            with self.assertRaises(ms.SigningError) as ctx:
                mc.verify_macho_inventory(self.app)
            self.assertEqual(ctx.exception.code, "ERR_UNEXPECTED_MACHO")
        finally:
            sp_bin.write_bytes(orig_sp)

        bcr = self.app / "Contents/MacOS/bcr"
        if os.chmod in os.supports_follow_symlinks:
            os.chmod(bcr, 0o700, follow_symlinks=False)
            try:
                with self.assertRaises(ms.SigningError) as ctx:
                    mc.verify_macho_inventory(self.app)
                self.assertEqual(ctx.exception.code, "ERR_UNEXPECTED_MACHO")
            finally:
                os.chmod(bcr, 0o755, follow_symlinks=False)

        for bad_target in ("Autoupdate", "Updater", "Sparkle", "bloodcrate-vmm", "bloodcrate-daemon", "bcrate", "bloodcrate-gui"):
            sim = SimulatedMacSigningRunner(bad_entitlement_target=bad_target)
            try:
                with mock.patch.object(ms, "APPLE_G2_CA_SHA256", self.ca_sha), self.assertRaises(ms.SigningError) as ctx:
                    SM.run_signing_pipeline(self._cfg(), env=make_env(), runner=sim, dmg_builder=sim.fake_dmg_builder)
                self.assertEqual(ctx.exception.code, "ERR_ENTITLEMENT_VIOLATION")
                self.assertTrue(sim.keychain_restored and sim.keychain_deleted)
            finally:
                sim.cleanup()

        sim_id = SimulatedMacSigningRunner()
        sim_id.spoof_identifier = True
        try:
            with mock.patch.object(ms, "APPLE_G2_CA_SHA256", self.ca_sha), self.assertRaises(ms.SigningError) as ctx:
                SM.run_signing_pipeline(self._cfg(), env=make_env(), runner=sim_id, dmg_builder=sim_id.fake_dmg_builder)
            self.assertEqual(ctx.exception.code, "ERR_CODESIGN_VERIFY_FAILED")
        finally:
            sim_id.cleanup()

        # Leftover XPCServices inside Sparkle.framework must be rejected.
        xpc_dir = self.app / "Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices"
        xpc_dir.mkdir()
        with self.assertRaises(ms.SigningError) as ctx:
            mc.verify_macho_inventory(self.app)
        self.assertEqual(ctx.exception.code, "ERR_UNEXPECTED_MACHO")
        shutil.rmtree(xpc_dir)

        # Forbidden Info.plist keys must be rejected.
        for forbidden in ("SUEnableAutomaticChecks", "SUEnableInstallerLauncherService", "SUEnableDownloaderService", "NSAppTransportSecurity"):
            pl = plistlib.loads((self.app / "Contents/Info.plist").read_bytes())
            pl[forbidden] = True
            (self.app / "Contents/Info.plist").write_bytes(plistlib.dumps(pl))
            with self.assertRaises(ms.SigningError) as ctx:
                mc.verify_macho_inventory(self.app)
            self.assertEqual(ctx.exception.code, "ERR_UNEXPECTED_MACHO")
        (self.app / "Contents/Info.plist").write_bytes(make_valid_plist_bytes())

    def test_notary_log_rejection_byte_mismatch_revoked_and_interrupt_cleanup(self) -> None:
        cases = [
            ({"reject_notary_log": "app"}, "ERR_NOTARY_APP_LOG_REJECTED"),
            ({"reject_notary_log": "dmg"}, "ERR_NOTARY_DMG_LOG_REJECTED"),
            ({"corrupt_mounted_dmg_app": True}, "ERR_BYTE_EQUALITY_MISMATCH"),
            ({"revoked_identity": True}, "ERR_IDENTITY_MISMATCH"),
            ({"interrupt_on_stage": "notary_dmg"}, "ERR_INTERRUPTED"),
        ]
        for kwargs, expected_code in cases:
            out_sub = self.tmp / f"case-{expected_code}"
            cfg = self._cfg()
            cfg.output_dir = out_sub
            sim = SimulatedMacSigningRunner(**kwargs)  # type: ignore[arg-type]
            try:
                with mock.patch.object(ms, "APPLE_G2_CA_SHA256", self.ca_sha):
                    with self.assertRaises(ms.SigningError) as ctx:
                        SM.run_signing_pipeline(cfg, env=make_env(), runner=sim, dmg_builder=sim.fake_dmg_builder)
                self.assertEqual(ctx.exception.code, expected_code)
                self.assertTrue(sim.keychain_restored and sim.keychain_deleted)
                for sp in sim.secret_files_seen:
                    self.assertFalse(sp.exists())
                self.assertFalse((out_sub / "BloodCrate-0.1.0-arm64.dmg").exists())
                self.assertFalse((out_sub / "BloodCrate-0.1.0-arm64.zip").exists())
                res_json = json.loads((out_sub / "signing-result.json").read_text(encoding="utf-8"))
                self.assertEqual(res_json["diagnostic_code"], expected_code)
            finally:
                sim.cleanup()

    def test_discover_macho_closed_7_binaries_excludes_guest_init(self) -> None:
        found = mc.discover_macho_binaries(self.app)
        self.assertEqual(found, msp.EXPECTED_MACHO_RELS)
        self.assertEqual(len(found), 7)
        self.assertNotIn("Contents/Resources/guest/guest_init", found)

    def test_pinned_ca_adhoc_creds_shred_and_umask_077_rejection(self) -> None:
        self.assertEqual(ms.APPLE_G2_CA_SHA256, "f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a")
        with self.assertRaises(ms.SigningError) as ctx:
            SM.run_signing_pipeline(self._cfg(identity="-"), env=make_env())
        self.assertEqual(ctx.exception.code, "ERR_INVALID_ARGS")
        with self.assertRaises(ms.SigningError) as ctx2:
            SM.run_signing_pipeline(self._cfg(), env={})
        self.assertEqual(ctx2.exception.code, "ERR_MISSING_CREDENTIALS")
        sim = SimulatedMacSigningRunner()
        try:
            with self.assertRaises(ms.SigningError) as ctx3:
                SM.run_signing_pipeline(self._cfg(), env=make_env(), runner=sim)
            self.assertEqual(ctx3.exception.code, "ERR_CA_SHA256_MISMATCH")
        finally:
            sim.cleanup()
        secret = self.tmp / "secret.p8"
        ms.write_secret_file(secret, b"SENSITIVE_MATERIAL_1234567890")
        self.assertEqual(os.stat(secret).st_mode & 0o777, 0o600)
        ms.shred_file(secret)
        self.assertFalse(secret.exists())
        copy_app = self.tmp / "copy" / "BloodCrate.app"
        shutil.copytree(self.app, copy_app, symlinks=True)
        mc.compare_app_trees_byte_for_byte(self.app, copy_app)
        cr = copy_app / "Contents" / "CodeResources"
        cr.write_bytes(b"TICKET"); os.chmod(cr, 0o600)
        with self.assertRaises(ms.SigningError) as ctx4:
            mc.compare_app_trees_byte_for_byte(copy_app, copy_app)
        self.assertEqual(ctx4.exception.code, "ERR_BYTE_EQUALITY_MISMATCH")


if __name__ == "__main__":
    unittest.main()
