#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Fail-closed, zero-AppleScript headless ULFO macOS DMG builder for BloodCrate."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import types
from typing import Callable
from urllib.parse import quote as url_quote

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent.parent
RELEASE_DIR = Path(__file__).resolve().parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

from macos_sparkle import (  # noqa: E402
    SPARKLE_AUTOUPDATE,
    SPARKLE_BIN,
    SPARKLE_UPDATER_BIN,
    normalize_symlink_mode,
    verify_sparkle_bundle_layout,
)

DEFAULT_ICON = ROOT / "packaging" / "macos" / "AppIcon.icns"
DEFAULT_BG = ROOT / "packaging" / "macos" / "dmg-background.tiff"
REQUIREMENTS_TXT = ROOT / "scripts" / "release" / "requirements-dmg.txt"

# 32-byte FinderInfo with kHasCustomIcon (0x0400) at offset 8.
FINDER_CUSTOM_ICON_HEX = (
    "0000000000000000"
    "0400000000000000"
    "0000000000000000"
    "0000000000000000"
)

WINDOW_BOUNDS = "{{200, 180}, {660, 428}}"
APP_ICON_POS = (180, 192)
APPS_LINK_POS = (480, 192)
ICON_SIZE_PT = 128.0


class DmgBuildError(RuntimeError):
    """Raised when DMG assembly or verification fails."""


RunnerFn = Callable[[list[str]], subprocess.CompletedProcess[str]]


def default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def run_checked(runner: RunnerFn, cmd: list[str], step: str) -> subprocess.CompletedProcess[str]:
    proc = runner(cmd)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        msg = detail[-1] if detail else f"exit {proc.returncode}"
        raise DmgBuildError(f"{step} failed: {msg}")
    return proc


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_permissions(root_path: Path) -> None:
    """Normalizes directory/file modes to 0755/0644 and symlink inode modes to 0755 without following targets."""
    st_root = os.lstat(root_path)
    if stat.S_ISLNK(st_root.st_mode):
        normalize_symlink_mode(root_path, 0o755)
        return
    if stat.S_ISDIR(st_root.st_mode):
        os.chmod(root_path, 0o755)
        for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
            dp = Path(dirpath)
            for dname in dirnames:
                cand = dp / dname
                st = os.lstat(cand)
                if stat.S_ISLNK(st.st_mode):
                    normalize_symlink_mode(cand, 0o755)
                else:
                    os.chmod(cand, 0o755)
            for fname in filenames:
                cand = dp / fname
                st = os.lstat(cand)
                if stat.S_ISLNK(st.st_mode):
                    normalize_symlink_mode(cand, 0o755)
                    continue
                target_mode = 0o755 if (st.st_mode & 0o111) else 0o644
                os.chmod(cand, target_mode)
    else:
        target_mode = 0o755 if (st_root.st_mode & 0o111) else 0o644
        os.chmod(root_path, target_mode)


def compute_rw_size_mb(app_path: Path, icon_path: Path, bg_path: Path) -> int:
    total = icon_path.stat().st_size + bg_path.stat().st_size
    for dirpath, _, filenames in os.walk(app_path, followlinks=False):
        for fname in filenames:
            p = Path(dirpath) / fname
            st = os.lstat(p)
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
    # Generous headroom for HFS+ catalog, .DS_Store, and block alignment.
    mb = int((total * 1.45) // (1024 * 1024)) + 32
    return max(mb, 48)


def load_ds_store_modules() -> tuple[object, object] | None:
    try:
        import ds_store  # type: ignore[import-not-found]
        import mac_alias  # type: ignore[import-not-found]
        return ds_store, mac_alias
    except ImportError:
        return None


def write_ds_store(
    mountpoint: Path,
    volname: str,
    app_name: str,
    bg_file: Path,
    ds_store_mod: object,
    mac_alias_mod: object,
) -> Path:
    resolved_bg = str(bg_file.resolve())
    alias_obj = mac_alias_mod.Alias.for_file(resolved_bg)
    if hasattr(alias_obj, "volume") and hasattr(alias_obj.volume, "posix_path"):
        alias_obj.volume.posix_path = f"/Volumes/{volname}".encode("utf-8")
    alias_bytes = alias_obj.to_bytes()
    ds_path = mountpoint / ".DS_Store"
    with ds_store_mod.DSStore.open(str(ds_path), "w+") as d:
        d["."]["vSrn"] = ("long", 1)
        d["."]["vstl"] = ("type", b"icnv")
        d["."]["bwsp"] = {
            "ContainerShowSidebar": False,
            "ShowPathbar": False,
            "ShowSidebar": False,
            "ShowStatusBar": False,
            "ShowTabView": False,
            "ShowToolbar": False,
            "WindowBounds": WINDOW_BOUNDS,
        }
        d["."]["icvp"] = {
            "arrangeBy": "none",
            "backgroundColorBlue": 0.969,
            "backgroundColorGreen": 0.961,
            "backgroundColorRed": 0.957,
            "backgroundImageAlias": alias_bytes,
            "backgroundType": 2,
            "gridOffsetX": 0.0,
            "gridOffsetY": 0.0,
            "gridSpacing": 100.0,
            "iconSize": ICON_SIZE_PT,
            "labelOnBottom": True,
            "showIconPreview": True,
            "showItemInfo": False,
            "textSize": 13.0,
            "viewOptionsVersion": 1,
        }
        try:
            bmk = mac_alias_mod.Bookmark.for_file(resolved_bg)
            if hasattr(bmk, "tocs") and bmk.tocs:
                toc = bmk.tocs[0][1]
                if isinstance(toc, dict):
                    vol_mount = f"/Volumes/{volname}"
                    if 0x2002 in toc:
                        toc[0x2002] = vol_mount
                    if 0x2005 in toc and hasattr(mac_alias_mod, "URL"):
                        toc[0x2005] = mac_alias_mod.URL(f"file://{url_quote(vol_mount, safe='/')}")
            d["."]["pBBk"] = bmk
        except OSError:
            pass
        d[app_name]["Iloc"] = APP_ICON_POS
        d["Applications"]["Iloc"] = APPS_LINK_POS
        d[".background"]["Iloc"] = (180, 560)
        d[".VolumeIcon.icns"]["Iloc"] = (330, 560)
        d[".fseventsd"]["Iloc"] = (480, 560)
    os.chmod(ds_path, 0o644)
    return ds_path


class MountGuard:
    """Signal-safe mount tracker ensuring hdiutil detach always executes."""

    def __init__(self, runner: RunnerFn) -> None:
        self._runner = runner
        self._mounts: list[Path] = []
        self._prev_sigint: object = None
        self._prev_sigterm: object = None
        self._installed = False

    def attach(self, dmg_path: Path, mountpoint: Path, readonly: bool) -> None:
        mountpoint.mkdir(parents=True, exist_ok=True)
        cmd = [
            "/usr/bin/hdiutil",
            "attach",
            str(dmg_path),
            "-mountpoint",
            str(mountpoint),
            "-nobrowse",
            "-noverify",
            "-noautoopen",
            "-quiet",
        ]
        cmd.append("-readonly" if readonly else "-readwrite")
        run_checked(self._runner, cmd, f"hdiutil attach ({'ro' if readonly else 'rw'})")
        self._mounts.append(mountpoint)

    def detach(self, mountpoint: Path) -> None:
        if mountpoint not in self._mounts:
            return
        self._mounts.remove(mountpoint)
        res = self._runner(["/usr/bin/hdiutil", "detach", str(mountpoint), "-quiet"])
        if res.returncode != 0:
            self._runner(["/usr/bin/hdiutil", "detach", str(mountpoint), "-force", "-quiet"])

    def detach_all(self) -> None:
        for mnt in list(reversed(self._mounts)):
            self.detach(mnt)

    def _on_signal(self, signum: int, _frame: types.FrameType | None) -> None:
        self.detach_all()
        raise KeyboardInterrupt(f"interrupted by signal {signum}")

    def __enter__(self) -> MountGuard:
        self._prev_sigint = signal.getsignal(signal.SIGINT)
        self._prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, self._on_signal)
        signal.signal(signal.SIGTERM, self._on_signal)
        self._installed = True
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        try:
            self.detach_all()
        finally:
            if self._installed:
                signal.signal(signal.SIGINT, self._prev_sigint)  # type: ignore[arg-type]
                signal.signal(signal.SIGTERM, self._prev_sigterm)  # type: ignore[arg-type]
                self._installed = False


def verify_mounted_dmg(
    mountpoint: Path,
    app_name: str,
    expected_icon_sha: str,
    expected_bg_sha: str,
    require_ds_store: bool,
) -> None:
    app_dir = mountpoint / app_name
    if not app_dir.is_dir():
        raise DmgBuildError(f"mounted DMG missing {app_name}")
    apps_link = mountpoint / "Applications"
    if not apps_link.is_symlink() or os.readlink(apps_link) != "/Applications":
        raise DmgBuildError("mounted DMG missing valid Applications -> /Applications symlink")
    apps_m = stat.S_IMODE(os.lstat(apps_link).st_mode)
    if (apps_m & 0o555) != 0o555 or (apps_m & 0o002) != 0:
        raise DmgBuildError(f"mounted DMG Applications symlink bad mode: {oct(apps_m)}")

    vol_icon = mountpoint / ".VolumeIcon.icns"
    if not vol_icon.is_file() or sha256_file(vol_icon) != expected_icon_sha:
        raise DmgBuildError("mounted DMG .VolumeIcon.icns missing or checksum mismatch")

    bg_file = mountpoint / ".background" / "dmg-background.tiff"
    if not bg_file.is_file() or sha256_file(bg_file) != expected_bg_sha:
        raise DmgBuildError("mounted DMG .background/dmg-background.tiff missing or checksum mismatch")

    ds_file = mountpoint / ".DS_Store"
    if require_ds_store and (not ds_file.is_file() or ds_file.stat().st_size == 0):
        raise DmgBuildError("mounted DMG missing required .DS_Store")

    for meta_p in (vol_icon, ds_file) if require_ds_store else (vol_icon,):
        m = stat.S_IMODE(os.lstat(meta_p).st_mode)
        if (m & 0o444) != 0o444 or (m & 0o002) != 0:
            raise DmgBuildError(f"mounted DMG metadata bad mode: {meta_p.name} ({oct(m)})")

    # Verify permissions inside BloodCrate.app and DMG metadata have zero umask-077 leakage.
    for rel_exec in (
        "Contents/MacOS/bloodcrate-gui",
        "Contents/MacOS/bloodcrate-daemon",
        "Contents/MacOS/bloodcrate-vmm",
        "Contents/MacOS/bcrate",
        SPARKLE_BIN,
        SPARKLE_AUTOUPDATE,
        SPARKLE_UPDATER_BIN,
        "Contents/Resources/guest/guest_init",
        "Contents/Resources/scripts/vm/fetch-kernel.sh",
        "Contents/Resources/scripts/vm/pack-initramfs.sh",
        "Contents/Resources/scripts/vm/build-rootfs.sh",
        "Contents/Resources/scripts/vm/fetch-distro-rootfs.sh",
    ):
        bin_p = app_dir / rel_exec
        if not bin_p.is_file() or bin_p.stat().st_size == 0:
            raise DmgBuildError(f"mounted DMG missing executable {rel_exec}")
        mode = stat.S_IMODE(os.lstat(bin_p).st_mode)
        if (mode & 0o555) != 0o555:
            raise DmgBuildError(f"mounted DMG executable {rel_exec} not world-executable ({oct(mode)})")

    try:
        verify_sparkle_bundle_layout(app_dir, check_arm64=True)
    except ValueError as exc:
        raise DmgBuildError(f"mounted DMG Sparkle layout check failed: {exc}") from exc

    for rel_res in (
        "Contents/Resources/Assets.car",
        "Contents/Resources/AppIcon.icns",
        "Contents/Resources/MenuBarTemplate.pdf",
    ):
        res_p = app_dir / rel_res
        if not res_p.is_file() or res_p.stat().st_size == 0:
            raise DmgBuildError(f"mounted DMG missing required icon resource {rel_res}")

    for check_root in (app_dir, mountpoint / ".background"):
        for dirpath, dirnames, filenames in os.walk(check_root, followlinks=False):
            dp = Path(dirpath)
            for name in list(dirnames) + list(filenames):
                p = dp / name
                st = os.lstat(p)
                if stat.S_ISLNK(st.st_mode):
                    continue
                mode = stat.S_IMODE(st.st_mode)
                if (mode & 0o444) != 0o444:
                    raise DmgBuildError(f"mounted DMG path not world-readable: {p.relative_to(mountpoint)} ({oct(mode)})")
                if (mode & 0o002) != 0:
                    raise DmgBuildError(f"mounted DMG path is world-writable: {p.relative_to(mountpoint)} ({oct(mode)})")


def build_dmg(
    app_path: Path,
    output_dmg: Path,
    volname: str = "BloodCrate",
    icon_path: Path = DEFAULT_ICON,
    bg_path: Path = DEFAULT_BG,
    allow_no_ds_store: bool = False,
    runner: RunnerFn = default_runner,
    ds_loader: Callable[[], tuple[object, object] | None] = load_ds_store_modules,
) -> Path:
    if not app_path.is_dir() or not (app_path / "Contents" / "Info.plist").is_file():
        raise DmgBuildError(f"invalid .app bundle: {app_path}")
    if not icon_path.is_file():
        raise DmgBuildError(f"missing volume icon: {icon_path}")
    if not bg_path.is_file():
        raise DmgBuildError(f"missing DMG background TIFF: {bg_path}")

    ds_mods = ds_loader()
    if ds_mods is None and not allow_no_ds_store:
        raise DmgBuildError(
            "ds_store/mac_alias not installed; install with: "
            f"pip install --require-hashes --no-deps -r {REQUIREMENTS_TXT}"
        )

    app_name = app_path.name
    icon_sha = sha256_file(icon_path)
    bg_sha = sha256_file(bg_path)
    size_mb = compute_rw_size_mb(app_path, icon_path, bg_path)

    output_dmg.parent.mkdir(parents=True, exist_ok=True)
    old_umask = os.umask(0o077)
    work_dir = Path(tempfile.mkdtemp(prefix="bloodcrate-dmg-"))
    os.chmod(work_dir, 0o700)
    tmp_out = output_dmg.parent / f".{output_dmg.stem}.tmp.{os.getpid()}.dmg"
    try:
        rw_dmg = work_dir / "rw.dmg"
        rw_mnt = work_dir / "mnt-rw"
        ro_mnt = work_dir / "mnt-ro"

        run_checked(
            runner,
            ["/usr/bin/hdiutil", "create", "-fs", "HFS+", "-volname", volname, "-size", f"{size_mb}m", "-type", "UDIF", "-ov", str(rw_dmg)],
            "hdiutil create UDIF",
        )

        with MountGuard(runner) as guard:
            guard.attach(rw_dmg, rw_mnt, readonly=False)

            dst_app = rw_mnt / app_name
            run_checked(
                runner,
                ["/usr/bin/ditto", "--norsrc", "--noextattr", "--noqtn", "--noacl", str(app_path), str(dst_app)],
                "ditto copy app bundle",
            )
            normalize_permissions(dst_app)

            apps_link = rw_mnt / "Applications"
            if apps_link.exists() or apps_link.is_symlink():
                apps_link.unlink()
            os.symlink("/Applications", apps_link)
            normalize_symlink_mode(apps_link, 0o755)

            vol_icon = rw_mnt / ".VolumeIcon.icns"
            shutil.copyfile(icon_path, vol_icon)
            os.chmod(vol_icon, 0o644)
            run_checked(
                runner,
                ["/usr/bin/xattr", "-wx", "com.apple.FinderInfo", FINDER_CUSTOM_ICON_HEX, str(rw_mnt)],
                "set volume custom icon FinderInfo",
            )

            bg_dir = rw_mnt / ".background"
            bg_dir.mkdir(exist_ok=True)
            os.chmod(bg_dir, 0o755)
            dst_bg = bg_dir / "dmg-background.tiff"
            shutil.copyfile(bg_path, dst_bg)
            os.chmod(dst_bg, 0o644)

            if ds_mods is not None:
                write_ds_store(rw_mnt, volname, app_name, dst_bg, ds_mods[0], ds_mods[1])
            else:
                print(
                    "[build-dmg] warning: ds_store/mac_alias unavailable (--allow-no-ds-store); "
                    "building ULFO DMG without .DS_Store layout",
                    file=sys.stderr,
                )

            if hasattr(os, "sync"):
                os.sync()
            guard.detach(rw_mnt)

            if tmp_out.exists():
                tmp_out.unlink()
            run_checked(
                runner,
                ["/usr/bin/hdiutil", "convert", str(rw_dmg), "-format", "ULFO", "-ov", "-o", str(tmp_out)],
                "hdiutil convert ULFO",
            )
            os.chmod(tmp_out, 0o644)

            guard.attach(tmp_out, ro_mnt, readonly=True)
            verify_mounted_dmg(ro_mnt, app_name, icon_sha, bg_sha, require_ds_store=(ds_mods is not None))
            guard.detach(ro_mnt)

        os.replace(tmp_out, output_dmg)
        return output_dmg
    finally:
        os.umask(old_umask)
        if tmp_out.exists():
            try:
                tmp_out.unlink()
            except OSError:
                pass
        shutil.rmtree(work_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a headless branded ULFO macOS DMG for BloodCrate.")
    parser.add_argument("--app", type=Path, required=True, help="Path to signed/stapled BloodCrate.app")
    parser.add_argument("--output", type=Path, required=True, help="Destination ULFO .dmg path")
    parser.add_argument("--volname", default="BloodCrate", help="Mounted volume name (default: BloodCrate)")
    parser.add_argument("--icon", type=Path, default=DEFAULT_ICON, help="Path to AppIcon.icns")
    parser.add_argument("--background", type=Path, default=DEFAULT_BG, help="Path to Retina dmg-background.tiff")
    parser.add_argument(
        "--allow-no-ds-store",
        action="store_true",
        help="Allow offline dev smoke build without ds-store/mac-alias wheels (forbidden for release signing)",
    )
    args = parser.parse_args(argv)

    try:
        out = build_dmg(
            app_path=args.app.resolve(),
            output_dmg=args.output.resolve(),
            volname=args.volname,
            icon_path=args.icon.resolve(),
            bg_path=args.background.resolve(),
            allow_no_ds_store=args.allow_no_ds_store,
        )
    except (DmgBuildError, OSError, KeyboardInterrupt) as exc:
        print(f"[build-dmg] error: {exc}", file=sys.stderr)
        return 1

    print(f"[build-dmg] verified ULFO DMG: {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
