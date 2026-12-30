#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Offline unit tests for scripts/release/build-dmg.py."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent


def load_build_dmg():
    spec = importlib.util.spec_from_file_location("bloodcrate_build_dmg_test", RELEASE_DIR / "build-dmg.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BD = load_build_dmg()


class FakeDSStore:
    records: dict[tuple[str, str], object] = {}

    class _Partial:
        def __init__(self, parent: FakeDSStore, name: str) -> None:
            self._parent = parent
            self._name = name

        def __setitem__(self, code: str, value: object) -> None:
            self._parent._data[(self._name, code)] = value

    def __init__(self, path: str) -> None:
        self._path = Path(path)
        self._data: dict[tuple[str, str], object] = {}

    @classmethod
    def open(cls, path: str, mode: str = "w+") -> FakeDSStore:
        assert mode == "w+"
        return cls(path)

    def __enter__(self) -> FakeDSStore:
        return self

    def __exit__(self, *_args: object) -> None:
        self._path.write_bytes(b"Bud1FAKE_DS_STORE")
        FakeDSStore.records = dict(self._data)

    def __getitem__(self, name: str) -> FakeDSStore._Partial:
        return self._Partial(self, name)


class FakeAliasObj:
    def __init__(self, path: str) -> None:
        self._path = path

    def to_bytes(self) -> bytes:
        return b"ALIAS:" + self._path.encode("utf-8")


class FakeDSMod:
    DSStore = FakeDSStore


class FakeAliasMod:
    class Alias:
        @staticmethod
        def for_file(path: str) -> FakeAliasObj:
            return FakeAliasObj(path)

    class Bookmark:
        @staticmethod
        def for_file(path: str) -> FakeAliasObj:
            return FakeAliasObj(path)


def make_fake_app(parent: Path) -> Path:
    app = parent / "BloodCrate.app"
    macos = app / "Contents" / "MacOS"
    res = app / "Contents" / "Resources"
    guest = res / "guest"
    vm_scripts = res / "scripts" / "vm"
    macos.mkdir(parents=True)
    guest.mkdir(parents=True)
    vm_scripts.mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_text("<plist/>", encoding="utf-8")
    arm64_hdr = b"\xcf\xfa\xed\xfe" + (0x0100000C).to_bytes(4, "little") + b"\x00" * 56
    for name in ("bloodcrate-gui", "bloodcrate-daemon", "bloodcrate-vmm", "bcrate"):
        p = macos / name
        p.write_bytes(arm64_hdr)
        os.chmod(p, 0o700)  # Intentionally restrictive to prove normalization to 0755.
    os.symlink("bcrate", macos / "bcr")
    (res / "Assets.car").write_bytes(b"CTAR_ASSETS_CAR")
    os.chmod(res / "Assets.car", 0o600)
    (res / "AppIcon.icns").write_bytes(b"icnsDATA")
    os.chmod(res / "AppIcon.icns", 0o600)
    (res / "MenuBarTemplate.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    os.chmod(res / "MenuBarTemplate.pdf", 0o600)
    (res / "LICENSE-SPARKLE").write_text("MIT License (Sparkle)\n", encoding="utf-8")
    os.chmod(res / "LICENSE-SPARKLE", 0o600)
    (guest / "guest_init").write_bytes(b"\x7fELF\x02\x01\x01\x00GUEST")
    os.chmod(guest / "guest_init", 0o700)
    for sc in ("fetch-kernel.sh", "pack-initramfs.sh", "build-rootfs.sh", "fetch-distro-rootfs.sh"):
        sp = vm_scripts / sc
        sp.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        os.chmod(sp, 0o700)
    # Minimal closed Sparkle 2.10.1 framework fixture (3 arm64 Mach-Os + 5 symlinks).
    sp_root = app / "Contents" / "Frameworks" / "Sparkle.framework"
    sp_ver = sp_root / "Versions" / "B"
    sp_upd = sp_ver / "Updater.app" / "Contents" / "MacOS"
    (sp_ver / "Resources").mkdir(parents=True)
    sp_upd.mkdir(parents=True)
    for sp_bin in (sp_ver / "Sparkle", sp_ver / "Autoupdate", sp_upd / "Updater"):
        sp_bin.write_bytes(arm64_hdr)
        os.chmod(sp_bin, 0o700)
    os.symlink("B", sp_root / "Versions" / "Current")
    os.symlink("Versions/Current/Sparkle", sp_root / "Sparkle")
    os.symlink("Versions/Current/Resources", sp_root / "Resources")
    os.symlink("Versions/Current/Autoupdate", sp_root / "Autoupdate")
    os.symlink("Versions/Current/Updater.app", sp_root / "Updater.app")
    return app


class SimulatedDmgRunner:
    def __init__(self, fail_step: str = "", force_detach_needed: bool = False) -> None:
        self.calls: list[list[str]] = []
        self.fail_step = fail_step
        self.force_detach_needed = force_detach_needed
        self.images: dict[str, Path] = {}
        self.mounted: dict[str, str] = {}
        self._backing_root = Path(tempfile.mkdtemp(prefix="sim-dmg-backing-"))

    def cleanup(self) -> None:
        shutil.rmtree(self._backing_root, ignore_errors=True)

    def __call__(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(cmd))
        exe = Path(cmd[0]).name
        if exe == "hdiutil":
            sub = cmd[1]
            if self.fail_step == f"hdiutil_{sub}":
                return subprocess.CompletedProcess(cmd, 1, "", f"simulated {sub} error")
            if sub == "create":
                dmg_p = Path(cmd[-1])
                dmg_p.write_bytes(b"UDRW_SIM")
                store = self._backing_root / f"img-{len(self.images)}"
                store.mkdir(parents=True, exist_ok=True)
                self.images[str(dmg_p)] = store
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "attach":
                dmg_p = cmd[2]
                mnt = Path(cmd[cmd.index("-mountpoint") + 1])
                store = self.images[dmg_p]
                shutil.copytree(store, mnt, symlinks=True, dirs_exist_ok=True)
                self.mounted[str(mnt)] = dmg_p
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "detach":
                mnt_str = cmd[2]
                is_force = "-force" in cmd
                if self.force_detach_needed and not is_force:
                    return subprocess.CompletedProcess(cmd, 1, "", "resource busy")
                dmg_p = self.mounted.pop(mnt_str, None)
                mnt = Path(mnt_str)
                if dmg_p is not None and dmg_p in self.images and mnt.exists():
                    store = self.images[dmg_p]
                    shutil.rmtree(store, ignore_errors=True)
                    shutil.copytree(mnt, store, symlinks=True)
                shutil.rmtree(mnt, ignore_errors=True)
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if sub == "convert":
                src = cmd[2]
                dst = Path(cmd[cmd.index("-o") + 1])
                dst.write_bytes(b"ULFO_SIM")
                store = self._backing_root / f"img-{len(self.images)}"
                shutil.copytree(self.images[src], store, symlinks=True)
                self.images[str(dst)] = store
                return subprocess.CompletedProcess(cmd, 0, "", "")
        elif exe == "ditto":
            if self.fail_step == "ditto":
                return subprocess.CompletedProcess(cmd, 1, "", "ditto failed")
            src, dst = Path(cmd[-2]), Path(cmd[-1])
            shutil.copytree(src, dst, symlinks=True)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        elif exe == "xattr":
            if self.fail_step == "xattr":
                return subprocess.CompletedProcess(cmd, 1, "", "xattr failed")
            if self.fail_step == "xattr_interrupt":
                raise KeyboardInterrupt("simulated SIGINT during build")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")


class BuildDmgTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test-build-dmg-"))
        self.app = make_fake_app(self.tmp)
        self.icon = self.tmp / "AppIcon.icns"
        self.icon.write_bytes(b"FAKE_ICNS_PAYLOAD")
        self.bg = self.tmp / "dmg-background.tiff"
        self.bg.write_bytes(b"FAKE_RETINA_TIFF")
        self.out = self.tmp / "out" / "BloodCrate-0.1.0-arm64.dmg"
        self.sim = SimulatedDmgRunner()
        FakeDSStore.records = {}

    def tearDown(self) -> None:
        self.sim.cleanup()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_headless_ulfo_build_normalizes_modes_and_writes_ds_store(self) -> None:
        before_umask = os.umask(0o022)
        os.umask(before_umask)

        out = BD.build_dmg(
            app_path=self.app,
            output_dmg=self.out,
            icon_path=self.icon,
            bg_path=self.bg,
            allow_no_ds_store=False,
            runner=self.sim,
            ds_loader=lambda: (FakeDSMod, FakeAliasMod),
        )
        self.assertEqual(out, self.out)
        self.assertTrue(out.is_file())
        self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o644)

        after_umask = os.umask(0o022)
        os.umask(after_umask)
        self.assertEqual(before_umask, after_umask)

        # Verify ditto stripped xattrs/quarantine/ACLs and hdiutil converted to ULFO.
        ditto_cmds = [c for c in self.sim.calls if Path(c[0]).name == "ditto"]
        self.assertEqual(len(ditto_cmds), 1)
        for flag in ("--norsrc", "--noextattr", "--noqtn", "--noacl"):
            self.assertIn(flag, ditto_cmds[0])

        create_cmds = [c for c in self.sim.calls if len(c) > 1 and c[1] == "create"]
        self.assertEqual(len(create_cmds), 1)
        self.assertIn("-type", create_cmds[0])
        self.assertIn("UDIF", create_cmds[0])

        conv_cmds = [c for c in self.sim.calls if len(c) > 1 and c[1] == "convert"]
        self.assertEqual(len(conv_cmds), 1)
        self.assertIn("ULFO", conv_cmds[0])

        xattr_cmds = [c for c in self.sim.calls if Path(c[0]).name == "xattr"]
        self.assertEqual(len(xattr_cmds), 1)
        self.assertIn(BD.FINDER_CUSTOM_ICON_HEX, xattr_cmds[0])

        # Verify programmatic .DS_Store geometry records (660x400 Retina canvas + 128pt icons).
        self.assertEqual(BD.WINDOW_BOUNDS, "{{200, 180}, {660, 428}}")
        self.assertEqual(BD.ICON_SIZE_PT, 128.0)
        self.assertEqual(FakeDSStore.records[("BloodCrate.app", "Iloc")], BD.APP_ICON_POS)
        self.assertEqual(FakeDSStore.records[("Applications", "Iloc")], BD.APPS_LINK_POS)
        self.assertEqual(FakeDSStore.records[(".", "vSrn")], ("long", 1))
        self.assertEqual(FakeDSStore.records[(".", "vstl")], ("type", b"icnv"))
        bwsp = FakeDSStore.records[(".", "bwsp")]
        self.assertIsInstance(bwsp, dict)
        self.assertEqual(bwsp["WindowBounds"], "{{200, 180}, {660, 428}}")  # type: ignore[index]
        icvp = FakeDSStore.records[(".", "icvp")]
        self.assertIsInstance(icvp, dict)
        self.assertEqual(icvp["backgroundType"], 2)  # type: ignore[index]
        self.assertEqual(icvp["iconSize"], 128.0)  # type: ignore[index]
        self.assertEqual(self.sim.mounted, {})

    def test_fail_closed_when_ds_store_missing_by_default(self) -> None:
        with self.assertRaises(BD.DmgBuildError):
            BD.build_dmg(
                app_path=self.app,
                output_dmg=self.out,
                icon_path=self.icon,
                bg_path=self.bg,
                allow_no_ds_store=False,
                runner=self.sim,
                ds_loader=lambda: None,
            )
        self.assertFalse(self.out.exists())

    def test_offline_dev_fallback_allows_missing_ds_store(self) -> None:
        out = BD.build_dmg(
            app_path=self.app,
            output_dmg=self.out,
            icon_path=self.icon,
            bg_path=self.bg,
            allow_no_ds_store=True,
            runner=self.sim,
            ds_loader=lambda: None,
        )
        self.assertTrue(out.is_file())
        self.assertEqual(FakeDSStore.records, {})

    def test_detach_and_force_detach_on_failure_and_interrupt(self) -> None:
        for step in ("xattr", "xattr_interrupt"):
            sim = SimulatedDmgRunner(fail_step=step, force_detach_needed=True)
            try:
                with self.assertRaises((BD.DmgBuildError, KeyboardInterrupt)):
                    BD.build_dmg(
                        app_path=self.app,
                        output_dmg=self.out,
                        icon_path=self.icon,
                        bg_path=self.bg,
                        allow_no_ds_store=True,
                        runner=sim,
                        ds_loader=lambda: None,
                    )
                self.assertEqual(sim.mounted, {})
                detaches = [c for c in sim.calls if len(c) > 1 and c[1] == "detach"]
                self.assertGreaterEqual(len(detaches), 2)
                self.assertTrue(any("-force" in c for c in detaches))
                self.assertFalse(self.out.exists())
            finally:
                sim.cleanup()

    def test_verify_mounted_dmg_rejects_bad_permissions_and_missing_items(self) -> None:
        mnt = self.tmp / "mnt-check"
        mnt.mkdir()
        shutil.copytree(self.app, mnt / "BloodCrate.app", symlinks=True)
        BD.normalize_permissions(mnt / "BloodCrate.app")
        os.symlink("/Applications", mnt / "Applications")
        shutil.copyfile(self.icon, mnt / ".VolumeIcon.icns")
        (mnt / ".background").mkdir()
        shutil.copyfile(self.bg, mnt / ".background" / "dmg-background.tiff")
        (mnt / ".DS_Store").write_bytes(b"Bud1")

        # Valid passes.
        BD.verify_mounted_dmg(
            mnt,
            "BloodCrate.app",
            BD.sha256_file(self.icon),
            BD.sha256_file(self.bg),
            require_ds_store=True,
        )

        # Missing Assets.car or MenuBarTemplate.pdf or non-executable VM script must be rejected.
        for rel_check in (
            "Contents/Resources/Assets.car",
            "Contents/Resources/MenuBarTemplate.pdf",
            "Contents/Resources/guest/guest_init",
        ):
            chk_p = mnt / "BloodCrate.app" / rel_check
            chk_bytes = chk_p.read_bytes()
            chk_mode = stat.S_IMODE(os.lstat(chk_p).st_mode)
            chk_p.unlink()
            with self.assertRaises(BD.DmgBuildError):
                BD.verify_mounted_dmg(
                    mnt,
                    "BloodCrate.app",
                    BD.sha256_file(self.icon),
                    BD.sha256_file(self.bg),
                    require_ds_store=True,
                )
            chk_p.write_bytes(chk_bytes)
            os.chmod(chk_p, chk_mode)

        fk_p = mnt / "BloodCrate.app" / "Contents/Resources/scripts/vm/fetch-kernel.sh"
        os.chmod(fk_p, 0o644)
        with self.assertRaises(BD.DmgBuildError):
            BD.verify_mounted_dmg(
                mnt,
                "BloodCrate.app",
                BD.sha256_file(self.icon),
                BD.sha256_file(self.bg),
                require_ds_store=True,
            )
        os.chmod(fk_p, 0o755)

        # Restrictive 0700 mode from umask 077 must be rejected.
        os.chmod(mnt / "BloodCrate.app" / "Contents" / "Resources" / "AppIcon.icns", 0o600)
        with self.assertRaises(BD.DmgBuildError):
            BD.verify_mounted_dmg(
                mnt,
                "BloodCrate.app",
                BD.sha256_file(self.icon),
                BD.sha256_file(self.bg),
                require_ds_store=True,
            )

        # World-writable mode must be rejected.
        os.chmod(mnt / "BloodCrate.app" / "Contents" / "Resources" / "AppIcon.icns", 0o666)
        with self.assertRaises(BD.DmgBuildError):
            BD.verify_mounted_dmg(
                mnt,
                "BloodCrate.app",
                BD.sha256_file(self.icon),
                BD.sha256_file(self.bg),
                require_ds_store=True,
            )

        # Restrictive 0600 on .DS_Store or .VolumeIcon.icns must be rejected.
        os.chmod(mnt / "BloodCrate.app" / "Contents" / "Resources" / "AppIcon.icns", 0o644)
        os.chmod(mnt / ".DS_Store", 0o600)
        with self.assertRaises(BD.DmgBuildError):
            BD.verify_mounted_dmg(
                mnt,
                "BloodCrate.app",
                BD.sha256_file(self.icon),
                BD.sha256_file(self.bg),
                require_ds_store=True,
            )
        os.chmod(mnt / ".DS_Store", 0o644)
        os.chmod(mnt / ".VolumeIcon.icns", 0o600)
        with self.assertRaises(BD.DmgBuildError):
            BD.verify_mounted_dmg(
                mnt,
                "BloodCrate.app",
                BD.sha256_file(self.icon),
                BD.sha256_file(self.bg),
                require_ds_store=True,
            )


if __name__ == "__main__":
    unittest.main()
