# Blood Crate macOS Release, Signing & Notarization Runbook

This runbook documents reproducible Apple Silicon macOS packaging, zero-toolchain first-run onboarding, branded ULFO DMG assembly, fail-closed ephemeral-keychain Developer ID signing, dual Apple notarization, distribution verification, Homebrew Cask publishing, and public-repository CI policy.

## 1. Prerequisites

- Apple Silicon Mac (`arm64`) running macOS 15 (Sequoia) or newer (`codesign`, `security`, `xcrun notarytool`, `xcrun stapler`, `hdiutil`, `ditto`, `plutil`, `otool`, `spctl`, and `syspolicy_check`).
- Blood `0.0.28` toolchain matching [workspace.blood](../workspace.blood) (build machines only; end-user Macs installing `BloodCrate.app` require zero Blood compiler or musl sysroot).
- Hash-pinned Python venv for headless `.DS_Store` DMG layout:

```sh
python3 -m venv "${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}/dmg-venv"
"${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}/dmg-venv/bin/pip" \
  install --require-hashes --no-deps -r scripts/release/requirements-dmg.txt
```

- Distribution signing & auto-update credentials (supplied via GitHub Environment `bloodcrate-macos-signing` or release shell environment, NEVER committed to Git):
  - `BLOODCRATE_SIGNING_P12_BASE64`: Base64-encoded Developer ID Application `.p12` certificate + private key.
  - `BLOODCRATE_SIGNING_P12_PASSWORD`: Export password for the `.p12`.
  - `BLOODCRATE_NOTARY_KEY_BASE64`: Base64-encoded App Store Connect API `.p8` key.
  - `BLOODCRATE_NOTARY_KEY_ID`: App Store Connect API Key ID.
  - `BLOODCRATE_NOTARY_ISSUER_ID`: App Store Connect Issuer UUID.
  - `BLOODCRATE_SPARKLE_PRIVATE_KEY` (or local macOS Keychain `--keychain-account`): Sparkle `2.10.1` EdDSA (Ed25519) private signing seed matching `sparkle_public_ed_key` in [scripts/release/updater-config.json](../scripts/release/updater-config.json).
  - `--identity`: Exact 40-character SHA-1 fingerprint of the Developer ID Application certificate.
  - `--team-id`: Exact 10-character Apple Team ID.

## 2. Pre-Release Verification Gates

Run the complete local verification suite on a clean `main` working tree before cutting a release:

```sh
./scripts/gate.sh
blood test --asan
blood test --ubsan
blood test --tsan pkg/ app/vmm/ app/guest_init/ app/daemon/ app/cli/
blood test --release --guard=underflow
blood test --tag fuzz --fuzz 5s
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/profile-perf.sh
```

Every lane must pass with zero lint findings, zero dead symbols, zero raw design literals, 100% `en`/`es` localization parity, passing release Python unit tests (`test_sign_macos.py`, `test_build_dmg.py`, `test_sparkle_appcast.py`), and 100% zero-overlap role ownership.

## 3. Reproducible Icons, Retina Background & Local Ad-Hoc Verification

Regenerate the Apple Icon Composer source (`packaging/macos/AppIcon.icon`), compiled Liquid Glass `packaging/macos/Assets.car` (`actool`), backward-compatible `packaging/macos/AppIcon.icns` (`ictool` + `iconutil`), custom `packaging/macos/MenuBarTemplate.pdf`, and combined `660x400@72dpi` + `1320x800@144dpi` Retina TIFF `packaging/macos/dmg-background.tiff` directly from [DESIGN.md](../DESIGN.md) tokens whenever visual tokens change:

```sh
python3 scripts/release/generate-assets.py
```

`Assets.car`, `AppIcon.icns`, `MenuBarTemplate.pdf`, and `dmg-background.tiff` are committed alongside `AppIcon.icon` so `macos-15` CI runners can assemble and verify `BloodCrate.app` without requiring Xcode 26/27 Icon Composer tools at bundle time.

Run [scripts/package-macos.sh](../scripts/package-macos.sh) for local ad-hoc verification builds (produces `BloodCrate.app`, branded **ULFO** `.dmg`, and `SHA256SUMS.txt` in `dist/release/`; ad-hoc builds omit `--options runtime` so macOS AMFI Library Validation permits `dlopen` of bundled `Sparkle.framework` without a Team ID, while Developer ID builds via `APPLE_SIGNING_IDENTITY` and `scripts/release/sign-macos.py` enforce `--options runtime --timestamp` with a unified Team ID across all 7 Mach-Os):

```sh
./scripts/package-macos.sh
```

### License-Safe Bundle Layout & Least-Privilege Entitlements

`BloodCrate.app` is 100% `MIT OR Apache-2.0`. GPL Linux kernel images and `.ko` modules are never bundled inside `.app`; on first run, `bcrate start` or Blood Crate Desktop fetches pinned-SHA-256 Alpine kernel artifacts into `~/.cache/bloodcrate/` and packs `initramfs.cpio.gz` locally in ~1s from our MIT/Apache-2.0 static `guest_init` binary.

```text
BloodCrate.app/
  Contents/
    Info.plist                                  (from packaging/macos/Info.plist.in + updater-config.json: integer CFBundleVersion, SUFeedURL, SUPublicEDKey, SURequireSignedFeed=true, SUVerifyUpdateBeforeExtraction=true, SUEnableJavaScript=false)
    PkgInfo                                     (APPL????)
    Frameworks/
      Sparkle.framework/                        (MIT License, pinned 2.10.1 via fetch-sparkle.sh, pure arm64 ~959 KiB, XPCServices/Headers/Modules/PrivateHeaders stripped, closed 5-symlink allowlist, empty entitlements {})
        Versions/B/Sparkle                      (arm64, 468,336 B unsigned)
        Versions/B/Autoupdate                   (arm64, 331,456 B unsigned; signed with --identifier org.sparkle-project.Sparkle.Autoupdate)
        Versions/B/Updater.app/Contents/MacOS/Updater (arm64, 159,504 B unsigned)
    MacOS/
      bloodcrate-gui                            (CFBundleExecutable; Hardened Runtime, empty entitlements {}; runtime-loads Sparkle via libobjc + NSBundle)
      bloodcrate-daemon                         (Hardened Runtime, empty entitlements {}; zero AppKit/Sparkle linkage)
      bloodcrate-vmm                            (Hardened Runtime + com.apple.security.virtualization ONLY; zero AppKit/Sparkle linkage)
      bcrate                                    (Hardened Runtime, empty entitlements {}; zero AppKit/Sparkle linkage)
      bcr -> bcrate                             (CLI shorthand symlink)
    Resources/
      Assets.car                                (compiled Liquid Glass AppIcon from AppIcon.icon via actool)
      AppIcon.icns                              (backward-compatible macOS 15 icon + DMG volume icon)
      MenuBarTemplate.pdf                       (Retina vector template glyph for macOS NSStatusItem)
      LICENSE-MIT
      LICENSE-APACHE
      LICENSE-SPARKLE                           (Sparkle 2.10.1 MIT License)
      guest/
        guest_init                              (static aarch64-unknown-linux-musl PID 1, MIT OR Apache-2.0)
      scripts/vm/
        fetch-kernel.sh                         (pinned Alpine kernel + 21 .ko modules fetcher)
        pack-initramfs.sh                       (toolchain-free initramfs packer)
        build-rootfs.sh                         (bundle-aware pinned Docker ext4 rootfs builder)
        fetch-distro-rootfs.sh                  (bundle-aware Alpine/Debian/Ubuntu machine image builder)
```

## 4. Fail-Closed Ephemeral-Keychain Signing, Dual Notarization & Signed Appcast

Production releases MUST use [scripts/release/sign-macos.py](../scripts/release/sign-macos.py) (zero ad-hoc fallback; invoked manually or via [.github/workflows/release.yml](../.github/workflows/release.yml)):

```sh
./scripts/release/fetch-sparkle.sh
./scripts/package-macos.sh --version 0.1.1 --unsigned-app-only --out-dir dist/unsigned

"${BLOODCRATE_CACHE_DIR:-$HOME/.cache/bloodcrate}/dmg-venv/bin/python" \
  scripts/release/sign-macos.py \
  --app dist/unsigned/BloodCrate.app \
  --output-dir dist/signed \
  --version 0.1.1 \
  --identity "<40-HEX-SHA1-FINGERPRINT>" \
  --team-id "<10-CHAR-TEAM-ID>" \
  --generate-appcast \
  --sparkle-keychain-account bloodcrate \
  --existing-appcast <prior-appcast.xml> \
  --release-summary "Blood Crate 0.1.1 patch release." \
  --release-highlight "Per-glyph CJK and emoji terminal cell alignment." \
  --release-highlight "Draggable customizable sidebar width with double-click reset."
```

`sign-macos.py` enforces the full production sequence:

1. Runs under `umask 077` inside a `0700` temp workspace; decodes base64 `.p12`/`.p8` into `0600` files, verifies Apple's pinned `DeveloperIDG2CA.cer` SHA-256 (`f16cd3c54c7f83cea4bf1a3e6a0819c8aaa8e4a1528fd144715f350643d2df3a`), creates an ephemeral keychain with `set-key-partition-list -S apple-tool:,apple:,codesign:`, pins exact SHA-1 + Team ID, and restores user keychains + deletes the ephemeral keychain + shreds `.p12`/`.p8` in `finally` and `SIGINT`/`SIGTERM` handlers.
2. Normalizes `0755`/`0644` permissions (and `0755` symlink inode modes without following targets), enforces the closed 7-binary `arm64` Mach-O inventory (4 Blood Crate + 3 Sparkle, excluding Linux ELF `guest_init`), closed 5-symlink Sparkle allowlist, and hardened `Info.plist` contract, signs strictly inside-out without `--deep` (`Autoupdate` with `--identifier org.sparkle-project.Sparkle.Autoupdate` -> `Updater` -> `Updater.app` -> `Sparkle.framework` -> `bloodcrate-vmm` -> `bloodcrate-daemon` -> `bcrate` -> `BloodCrate.app`), and verifies every Mach-O with `codesign --verify --strict` and XML entitlements parsing (`com.apple.security.virtualization` strictly on `bloodcrate-vmm`, empty `{}` on all 6 other Mach-Os).
3. **Notary Submission #1 (`.app`):** Zips `BloodCrate.app`, runs `xcrun notarytool submit --wait`, fetches and inspects `notarytool log` (`Accepted` + 0 error issues), runs `xcrun stapler staple` + `validate`, `spctl --assess --type execute`, and `syspolicy_check distribution`, then re-zips the stapled `.app` as `BloodCrate-<version>-arm64.zip`.
4. **Headless Branded ULFO DMG & Notary Submission #2 (`.dmg`):** Calls [scripts/release/build-dmg.py](../scripts/release/build-dmg.py) (zero AppleScript, `ditto --norsrc --noextattr --noqtn --noacl`, `.VolumeIcon.icns`, Retina TIFF background, programmatic `.DS_Store`, ULFO compression) from the stapled `.app`, signs the `.dmg`, runs a second `notarytool submit` -> `log` -> `stapler staple` + `validate` -> `spctl --assess --type open`.
5. Mounts the final `.dmg` read-only to verify strict signatures, offline staple, closed Sparkle layout, and byte-for-byte `.app` identity against `BloodCrate-<version>-arm64.zip`, optionally generates and Ed25519 self-verifies `appcast.xml` + CSP-locked release notes HTML via [scripts/release/generate-appcast.py](../scripts/release/generate-appcast.py), and transactionally publishes `BloodCrate-<version>-arm64.dmg`, `BloodCrate-<version>-arm64.zip`, `SHA256SUMS.txt`, and a secret-free allowlisted `signing-result.json`.

## 5. Distribution, Quarantined Offline & Developer ID Footprint Verification

After Developer ID signing and notarization, install `BloodCrate.app` to `/Applications` (by dragging from `dist/signed/BloodCrate-0.1.0-arm64.dmg` or extracting `dist/signed/BloodCrate-0.1.0-arm64.zip` via `ditto -x -k`) and verify all three release-day acceptance checks on Apple Silicon macOS:

```sh
# 1. macOS 15+ distribution policy & Gatekeeper verification
/usr/bin/syspolicy_check distribution /Applications/BloodCrate.app
spctl --assess --type execute --verbose=4 /Applications/BloodCrate.app
xcrun stapler validate /Applications/BloodCrate.app
xcrun stapler validate dist/signed/BloodCrate-0.1.0-arm64.dmg

# 2. Clean-Mac quarantined offline launch proof (simulates Safari download with network disabled)
xattr -w com.apple.quarantine "0081;676f0000;Safari;" /Applications/BloodCrate.app
# Disconnect Wi-Fi / Ethernet, then launch BloodCrate.app and run:
/Applications/BloodCrate.app/Contents/MacOS/bcrate version

# 3. Developer ID Hardened Runtime VMM phys_footprint <= 10 MiB proof
# (Confirm whether Developer ID Hardened Runtime preserves MallocSpaceEfficient=1 on bloodcrate-vmm)
/Applications/BloodCrate.app/Contents/MacOS/bcrate start
VMM_PID="$(tr -d ' \n' < "$HOME/.bloodcrate/run/vmm.pid")"
footprint -p "$VMM_PID" -f bytes --noCategories
vmmap -summary "$VMM_PID" | grep DefaultMallocZone
/Applications/BloodCrate.app/Contents/MacOS/bcrate stop
```

## 6. GitHub Release & Homebrew Cask Publishing

1. Verify `pkg/core/src/core.blood` `VERSION` matches the release tag (`vX.Y.Z`), and increment `build_number` monotonically in [scripts/release/updater-config.json](../scripts/release/updater-config.json) (strictly greater than the previous published build so Sparkle recognizes the update).
2. Run the manual `workflow_dispatch` [.github/workflows/release.yml](../.github/workflows/release.yml) workflow (passing `existing_appcast` for `v0.1.1+` incremental feeds, or running `sign-macos.py` locally) and verify `signing-result.json` reports `"status": "ok"` and `"diagnostic_code": "OK"`.
3. Tag the release commit (`git tag -s v0.1.0 -m "Blood Crate v0.1.0"`), push the tag, attach `BloodCrate-0.1.0-arm64.dmg`, `BloodCrate-0.1.0-arm64.zip`, and `SHA256SUMS.txt` to the GitHub Release, and publish the signed `appcast.xml` + `notes/0.1.0.html` at `https://bloodcrate.com/updates/macos/`.
4. Update [packaging/homebrew/bloodcrate.rb](../packaging/homebrew/bloodcrate.rb) (`auto_updates true` + Sparkle `livecheck`) and your Homebrew tap `Casks/bloodcrate.rb` with `version` and exact DMG `sha256` from `SHA256SUMS.txt`, then validate:

```sh
ruby -c packaging/homebrew/bloodcrate.rb
brew style Casks/bloodcrate.rb
brew audit --cask --strict fernandox7/tap/bloodcrate
```

## 7. Public-Repository CI Policy

`FernandoX7/blood-crate` is public and runs automated `macos-15` CI with strict workflow separation (enforced by [scripts/check-harness.py](../scripts/check-harness.py) and [.github/AGENTS.md](../.github/AGENTS.md)):

- [.github/workflows/ci.yml](../.github/workflows/ci.yml): triggers on `push` (`branches: [main]`), `pull_request` (`branches: [main]`), and manual `workflow_dispatch`, using Node.js 24-compatible `actions/checkout@v7`.
- [.github/workflows/release.yml](../.github/workflows/release.yml): remains strictly `workflow_dispatch`-only permanently (never automatic tag or push triggers for Developer ID signing, Apple notarization, or appcast generation), using Node.js 24-compatible `actions/checkout@v7`, `actions/upload-artifact@v7`, and `actions/download-artifact@v8`.
- `BLOOD_VERSION` in both workflows stays lockstep-verified against `workspace.blood` via [scripts/check-harness.py](../scripts/check-harness.py) and [scripts/check-toolchain.py](../scripts/check-toolchain.py).
