#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Fail-closed ephemeral-keychain macOS Developer ID signing & dual-notarization pipeline."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Callable, Mapping

sys.dont_write_bytecode = True

RELEASE_DIR = Path(__file__).resolve().parent
ROOT = RELEASE_DIR.parent.parent
if str(RELEASE_DIR) not in sys.path:
    sys.path.insert(0, str(RELEASE_DIR))

from macos_codesign import (  # noqa: E402
    compare_app_trees_byte_for_byte,
    sign_and_verify_dmg,
    sign_app_inside_out,
    verify_app_signatures_and_entitlements,
)
from macos_notary import (  # noqa: E402
    assess_gatekeeper,
    build_sanitized_result,
    staple_and_validate,
    submit_and_inspect_notary,
    write_sanitized_result,
)
from macos_security import (  # noqa: E402
    EphemeralKeychain,
    RunnerFn,
    SHA1_RE,
    SigningError,
    TEAM_ID_RE,
    VERSION_RE,
    acquire_g2_ca_cert,
    default_runner,
    load_and_decode_credentials,
    sha256_file,
    shred_file,
)


def _load_build_dmg_module() -> object:
    spec = importlib.util.spec_from_file_location("bloodcrate_build_dmg", RELEASE_DIR / "build-dmg.py")
    if spec is None or spec.loader is None:
        raise SigningError("ERR_DMG_BUILD_FAILED", "load_build_dmg")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _load_appcast_module() -> object:
    spec = importlib.util.spec_from_file_location("bloodcrate_generate_appcast", RELEASE_DIR / "generate-appcast.py")
    if spec is None or spec.loader is None:
        raise SigningError("ERR_INTERNAL", "load_generate_appcast")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@dataclass
class SignConfig:
    app_path: Path
    output_dir: Path
    version: str
    identity_sha1: str
    team_id: str
    entitlements_path: Path
    icon_path: Path
    bg_path: Path
    g2_ca_cert: Path | None = None
    result_json: Path | None = None
    syspolicy_bin: Path = Path("/usr/bin/syspolicy_check")
    generate_appcast: bool = False
    updater_config: Path = RELEASE_DIR / "updater-config.json"
    sign_update_bin: Path | None = None
    sparkle_key_env: str = "BLOODCRATE_SPARKLE_PRIVATE_KEY"
    sparkle_keychain_account: str | None = None
    release_summary: str = "Blood Crate Apple Silicon macOS release."
    release_highlights: tuple[str, ...] = ()
    existing_appcast: Path | None = None


def _zip_app(app_path: Path, zip_path: Path, runner: RunnerFn, stage: str) -> None:
    if zip_path.exists():
        zip_path.unlink()
    proc = runner(["/usr/bin/ditto", "-c", "-k", "--keepParent", str(app_path), str(zip_path)])
    if proc.returncode != 0 or not zip_path.is_file():
        raise SigningError("ERR_NOTARY_APP_FAILED", stage)
    os.chmod(zip_path, 0o644)


def _verify_mounted_dmg_and_equality(
    dmg_path: Path,
    zip_path: Path,
    work_dir: Path,
    expected_team_id: str,
    build_dmg_mod: object,
    runner: RunnerFn,
) -> None:
    mnt = work_dir / "verify-dmg-mnt"
    extract_dir = work_dir / "verify-zip-extract"
    extract_dir.mkdir(parents=True, exist_ok=True)

    # Temporarily restore 0o022 umask while extracting the public notarized .zip so ditto
    # preserves archive symlink inode modes (0o755) instead of masking them to 0o700;
    # work_dir itself remains 0o700 throughout.
    prev_umask = os.umask(0o022)
    try:
        unzip_proc = runner(["/usr/bin/ditto", "-x", "-k", str(zip_path), str(extract_dir)])
    finally:
        os.umask(prev_umask)
    if unzip_proc.returncode != 0:
        raise SigningError("ERR_MOUNTED_DMG_VERIFY_FAILED", "extract_zip")
    zipped_app = extract_dir / "BloodCrate.app"
    if not zipped_app.is_dir():
        raise SigningError("ERR_MOUNTED_DMG_VERIFY_FAILED", "zip_missing_app")

    with build_dmg_mod.MountGuard(runner) as guard:  # type: ignore[attr-defined]
        try:
            guard.attach(dmg_path, mnt, readonly=True)
        except Exception as exc:
            raise SigningError("ERR_MOUNTED_DMG_VERIFY_FAILED", "attach_final_dmg") from exc
        mounted_app = mnt / "BloodCrate.app"
        if not mounted_app.is_dir():
            raise SigningError("ERR_MOUNTED_DMG_VERIFY_FAILED", "mounted_missing_app")
        verify_app_signatures_and_entitlements(mounted_app, expected_team_id, runner)
        val = runner(["/usr/bin/xcrun", "stapler", "validate", str(mounted_app)])
        if val.returncode != 0:
            raise SigningError("ERR_MOUNTED_DMG_VERIFY_FAILED", "mounted_app_staple")
        compare_app_trees_byte_for_byte(mounted_app, zipped_app)
        guard.detach(mnt)


def run_signing_pipeline(
    cfg: SignConfig,
    env: Mapping[str, str] | None = None,
    runner: RunnerFn = default_runner,
    dmg_builder: Callable[..., Path] | None = None,
) -> dict[str, object]:
    env_map = os.environ if env is None else env
    result_path = cfg.result_json or (cfg.output_dir / "signing-result.json")
    cfg.output_dir.mkdir(parents=True, exist_ok=True)

    if not VERSION_RE.match(cfg.version):
        err = SigningError("ERR_INVALID_ARGS", "version")
        res = build_sanitized_result(err.code, err.stage, "", "")
        write_sanitized_result(result_path, res)
        raise err
    if not SHA1_RE.match(cfg.identity_sha1):
        err = SigningError("ERR_INVALID_ARGS", "identity")
        res = build_sanitized_result(err.code, err.stage, cfg.version, "")
        write_sanitized_result(result_path, res)
        raise err
    if not TEAM_ID_RE.match(cfg.team_id):
        err = SigningError("ERR_INVALID_ARGS", "team_id")
        res = build_sanitized_result(err.code, err.stage, cfg.version, "")
        write_sanitized_result(result_path, res)
        raise err
    if not cfg.app_path.is_dir() or not (cfg.app_path / "Contents" / "Info.plist").is_file():
        err = SigningError("ERR_INVALID_ARGS", "app_bundle")
        res = build_sanitized_result(err.code, err.stage, cfg.version, cfg.team_id)
        write_sanitized_result(result_path, res)
        raise err

    build_dmg_mod = _load_build_dmg_module()
    old_umask = os.umask(0o077)
    work_dir = Path(tempfile.mkdtemp(prefix="bloodcrate-sign-"))
    os.chmod(work_dir, 0o700)
    secret_paths: list[Path] = []
    app_notary: dict[str, object] | None = None
    dmg_notary: dict[str, object] | None = None
    syspolicy_ok = False

    try:
        creds = load_and_decode_credentials(env_map, work_dir, secret_paths)
        g2_ca = acquire_g2_ca_cert(work_dir, cfg.g2_ca_cert, runner)

        staged_app = work_dir / "BloodCrate.app"
        copy_proc = runner(
            [
                "/usr/bin/ditto",
                "--norsrc",
                "--noextattr",
                "--noqtn",
                "--noacl",
                str(cfg.app_path),
                str(staged_app),
            ]
        )
        if copy_proc.returncode != 0 or not staged_app.is_dir():
            raise SigningError("ERR_CODESIGN_FAILED", "stage_app")
        build_dmg_mod.normalize_permissions(staged_app)  # type: ignore[attr-defined]

        dmg_name = f"BloodCrate-{cfg.version}-arm64.dmg"
        zip_name = f"BloodCrate-{cfg.version}-arm64.zip"
        staged_dmg = work_dir / dmg_name
        staged_zip = work_dir / zip_name
        final_dmg = cfg.output_dir / dmg_name
        final_zip = cfg.output_dir / zip_name

        with EphemeralKeychain(
            work_dir=work_dir,
            creds=creds,
            g2_ca_path=g2_ca,
            identity_sha1=cfg.identity_sha1,
            team_id=cfg.team_id,
            secret_paths=secret_paths,
            runner=runner,
        ) as kc:
            sign_app_inside_out(staged_app, cfg.identity_sha1, kc.keychain_path, cfg.entitlements_path, runner)
            # Normalize _CodeSignature/CodeResources created under umask 077 before zipping for notary.
            build_dmg_mod.normalize_permissions(staged_app)  # type: ignore[attr-defined]
            verify_app_signatures_and_entitlements(staged_app, cfg.team_id, runner)

            # Submission 1: Notarize & staple BloodCrate.app before DMG assembly.
            pre_staple_zip = work_dir / "app-pre-staple.zip"
            _zip_app(staged_app, pre_staple_zip, runner, "zip_pre_staple")
            app_notary = submit_and_inspect_notary(
                pre_staple_zip,
                creds.notary_key_path,
                creds.notary_key_id,
                creds.notary_issuer_id,
                work_dir,
                kind="app",
                runner=runner,
            )
            staple_and_validate(staged_app, kind="app", runner=runner)
            # Re-normalize permissions after codesign/stapler (which run under umask 077 and
            # create _CodeSignature/CodeResources and stapled CodeResources at 0600).
            build_dmg_mod.normalize_permissions(staged_app)  # type: ignore[attr-defined]
            syspolicy_ok = assess_gatekeeper(staged_app, kind="app", runner=runner, syspolicy_bin=cfg.syspolicy_bin)

            # Re-zip the now-stapled BloodCrate.app as the distributable standalone .zip.
            _zip_app(staged_app, staged_zip, runner, "zip_stapled_app")

            # Build branded ULFO .dmg strictly from the already-stapled .app (zero fallback).
            try:
                builder_fn = dmg_builder if dmg_builder is not None else build_dmg_mod.build_dmg  # type: ignore[attr-defined]
                builder_fn(
                    app_path=staged_app,
                    output_dmg=staged_dmg,
                    volname="BloodCrate",
                    icon_path=cfg.icon_path,
                    bg_path=cfg.bg_path,
                    allow_no_ds_store=False,
                    runner=runner,
                )
            except Exception as exc:
                raise SigningError("ERR_DMG_BUILD_FAILED", "build_ulfo_dmg") from exc

            # Submission 2: Sign, notarize, staple, and Gatekeeper-assess the ULFO .dmg.
            sign_and_verify_dmg(staged_dmg, cfg.identity_sha1, cfg.team_id, kc.keychain_path, runner)
            dmg_notary = submit_and_inspect_notary(
                staged_dmg,
                creds.notary_key_path,
                creds.notary_key_id,
                creds.notary_issuer_id,
                work_dir,
                kind="dmg",
                runner=runner,
            )
            staple_and_validate(staged_dmg, kind="dmg", runner=runner)
            assess_gatekeeper(staged_dmg, kind="dmg", runner=runner, syspolicy_bin=cfg.syspolicy_bin)

            # Mount final .dmg read-only and verify signature, staple, and byte-for-byte .app equality vs .zip.
            _verify_mounted_dmg_and_equality(staged_dmg, staged_zip, work_dir, cfg.team_id, build_dmg_mod, runner)

        # Stage and independently verify appcast.xml + release notes BEFORE publishing any artifact.
        appcast_meta: dict[str, object] | None = None
        staged_appcast_dir = work_dir / "appcast"
        if cfg.generate_appcast:
            appcast_mod = _load_appcast_module()
            try:
                upd_cfg = appcast_mod.read_updater_config(cfg.updater_config)  # type: ignore[attr-defined]
                sign_upd = cfg.sign_update_bin
                if sign_upd is None:
                    xdg_cache = env_map.get("XDG_CACHE_HOME", "")
                    default_cache = (Path(xdg_cache) / "bloodcrate") if xdg_cache else (Path.home() / ".cache" / "bloodcrate")
                    cache_root = Path(env_map.get("BLOODCRATE_CACHE_DIR") or str(default_cache))
                    sign_upd = cache_root / "sparkle" / "2.10.1" / "extracted" / "bin" / "sign_update"
                seed = None if cfg.sparkle_keychain_account else env_map.get(cfg.sparkle_key_env, "")
                dl_base = str(upd_cfg["macos"]["download_base_url"])
                rn_base = str(upd_cfg["macos"]["release_notes_base_url"])
                appcast_meta = appcast_mod.generate_signed_appcast(  # type: ignore[attr-defined]
                    version=cfg.version,
                    build=int(upd_cfg["build_number"]),
                    zip_path=staged_zip,
                    output_dir=staged_appcast_dir,
                    sign_update_bin=sign_upd,
                    public_key_b64=str(upd_cfg["macos"]["sparkle_public_ed_key"]),
                    summary=cfg.release_summary,
                    highlights=cfg.release_highlights,
                    private_key_seed=seed,
                    keychain_account=cfg.sparkle_keychain_account,
                    download_url=f"{dl_base}v{cfg.version}/{zip_name}",
                    notes_url=f"{rn_base}{cfg.version}.html",
                    existing_appcast=cfg.existing_appcast,
                    require_stapled_ticket=True,
                )
            except Exception as exc:
                raise SigningError("ERR_APPCAST_FAILED", "generate_appcast") from exc

        # Publish artifacts atomically only after every signature, notary log, staple, equality, and appcast check passed.
        publish_pairs: list[tuple[Path, Path]] = [(staged_dmg, final_dmg), (staged_zip, final_zip)]
        if appcast_meta is not None:
            notes_dst_dir = cfg.output_dir / "notes"
            notes_dst_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(notes_dst_dir, 0o755)
            publish_pairs.append((Path(str(appcast_meta["appcast_path"])), cfg.output_dir / "appcast.xml"))
            publish_pairs.append((Path(str(appcast_meta["notes_path"])), notes_dst_dir / f"{cfg.version}.html"))
        for src_p, dst_p in publish_pairs:
            tmp_dst = dst_p.parent / f".{dst_p.name}.publish.{os.getpid()}"
            shutil.copyfile(src_p, tmp_dst)
            os.chmod(tmp_dst, 0o644)
            os.replace(tmp_dst, dst_p)

        dmg_sha = sha256_file(final_dmg)
        zip_sha = sha256_file(final_zip)
        sums_lines = [f"{dmg_sha}  {dmg_name}\n", f"{zip_sha}  {zip_name}\n"]
        sums_path = cfg.output_dir / "SHA256SUMS.txt"
        tmp_sums = sums_path.parent / f".SHA256SUMS.tmp.{os.getpid()}"
        tmp_sums.write_text("".join(sums_lines), encoding="utf-8")
        os.chmod(tmp_sums, 0o644)
        os.replace(tmp_sums, sums_path)

        result = build_sanitized_result(
            code="OK",
            stage="complete",
            version=cfg.version,
            team_id=cfg.team_id,
            app_notary=app_notary,
            dmg_notary=dmg_notary,
            dmg_name=dmg_name,
            dmg_sha256=dmg_sha,
            zip_name=zip_name,
            zip_sha256=zip_sha,
            syspolicy_checked=syspolicy_ok,
            byte_equality_verified=True,
        )
        if appcast_meta is not None:
            result["artifacts"]["appcast"] = {  # type: ignore[index]
                "filename": "appcast.xml",
                "sha256": str(appcast_meta["appcast_sha256"]),
                "notes_filename": f"notes/{cfg.version}.html",
                "notes_sha256": str(appcast_meta["notes_sha256"]),
                "build": int(appcast_meta["build"]),
            }
        write_sanitized_result(result_path, result)
        return result
    except SigningError as exc:
        res = build_sanitized_result(
            code=exc.code,
            stage=exc.stage,
            version=cfg.version,
            team_id=cfg.team_id,
            app_notary=app_notary,
            dmg_notary=dmg_notary,
            syspolicy_checked=syspolicy_ok,
        )
        write_sanitized_result(result_path, res)
        raise
    except KeyboardInterrupt as exc:
        err = SigningError("ERR_INTERRUPTED", "keyboard_interrupt")
        res = build_sanitized_result(err.code, err.stage, cfg.version, cfg.team_id)
        write_sanitized_result(result_path, res)
        raise err from exc
    except Exception as exc:
        err = SigningError("ERR_INTERNAL", "unexpected")
        res = build_sanitized_result(err.code, err.stage, cfg.version, cfg.team_id)
        write_sanitized_result(result_path, res)
        raise err from exc
    finally:
        for sp in secret_paths:
            shred_file(sp)
        os.umask(old_umask)
        shutil.rmtree(work_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fail-closed Developer ID signing and dual notarization for Blood Crate.")
    parser.add_argument("--app", type=Path, required=True, help="Input BloodCrate.app bundle")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory for signed .dmg, .zip, SHA256SUMS.txt")
    parser.add_argument("--version", required=True, help="Release version string (e.g. 0.1.0)")
    parser.add_argument("--identity", required=True, help="Exact 40-char SHA-1 fingerprint of Developer ID certificate")
    parser.add_argument("--team-id", required=True, help="Exact 10-char Apple Team ID")
    parser.add_argument("--entitlements", type=Path, default=ROOT / "entitlements" / "vmm.entitlements")
    parser.add_argument("--icon", type=Path, default=ROOT / "packaging" / "macos" / "AppIcon.icns")
    parser.add_argument("--background", type=Path, default=ROOT / "packaging" / "macos" / "dmg-background.tiff")
    parser.add_argument("--g2-ca-cert", type=Path, default=None, help="Optional local DeveloperIDG2CA.cer path")
    parser.add_argument("--result-json", type=Path, default=None, help="Sanitized diagnostic JSON output path")
    parser.add_argument("--generate-appcast", action="store_true", help="Also emit EdDSA-signed appcast.xml and release notes")
    parser.add_argument("--updater-config", type=Path, default=RELEASE_DIR / "updater-config.json")
    parser.add_argument("--sign-update", type=Path, default=None, help="Path to Sparkle 2.10.1 bin/sign_update")
    parser.add_argument("--sparkle-key-env", default="BLOODCRATE_SPARKLE_PRIVATE_KEY")
    parser.add_argument("--sparkle-keychain-account", default=None)
    parser.add_argument("--release-summary", default="Blood Crate Apple Silicon macOS release.")
    parser.add_argument("--release-highlight", action="append", default=[])
    parser.add_argument("--existing-appcast", type=Path, default=None)
    args = parser.parse_args(argv)

    cfg = SignConfig(
        app_path=args.app.resolve(),
        output_dir=args.output_dir.resolve(),
        version=args.version,
        identity_sha1=args.identity,
        team_id=args.team_id,
        entitlements_path=args.entitlements.resolve(),
        icon_path=args.icon.resolve(),
        bg_path=args.background.resolve(),
        g2_ca_cert=args.g2_ca_cert.resolve() if args.g2_ca_cert else None,
        result_json=args.result_json.resolve() if args.result_json else None,
        generate_appcast=args.generate_appcast,
        updater_config=args.updater_config.resolve(),
        sign_update_bin=args.sign_update.resolve() if args.sign_update else None,
        sparkle_key_env=args.sparkle_key_env,
        sparkle_keychain_account=args.sparkle_keychain_account,
        release_summary=args.release_summary,
        release_highlights=tuple(args.release_highlight),
        existing_appcast=args.existing_appcast.resolve() if args.existing_appcast else None,
    )
    try:
        res = run_signing_pipeline(cfg)
    except SigningError as exc:
        print(f"[sign-macos] failed: code={exc.code} stage={exc.stage}", file=sys.stderr)
        return 1
    print(f"[sign-macos] ok: version={res['version']} team={res['team_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
