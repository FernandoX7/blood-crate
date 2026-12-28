# BloodCrate macOS Release, Signing & Notarization Runbook

This runbook documents the reproducible Apple Silicon macOS packaging, Developer ID signing, Apple notarization, Homebrew Cask release, and public-repository CI activation procedures for BloodCrate.

## 1. Prerequisites

- Apple Silicon Mac (`arm64`) running macOS 13 (Ventura) or newer with Xcode Command Line Tools (`codesign`, `xcrun notarytool`, `xcrun stapler`, `hdiutil`, `plutil`, `otool`, `spctl`).
- Blood `0.0.25` toolchain matching [workspace.blood](../workspace.blood).
- For distribution builds only (never committed to Git):
  - An Apple **Developer ID Application** certificate installed in the login keychain (`security find-identity -v -p codesigning`).
  - Apple notarization credentials configured via one of:
    1. Keychain profile (recommended): `xcrun notarytool store-credentials "bloodcrate-notary" ...`
    2. App Store Connect API key (`APPLE_API_KEY`, `APPLE_API_KEY_ID`, `APPLE_API_ISSUER`)
    3. Apple ID + team ID + app-specific password (`APPLE_ID`, `APPLE_TEAM_ID`, `APPLE_APP_PASSWORD`)

## 2. Pre-Release Verification Gates

Run the complete local verification suite on a clean `main` working tree before cutting a release tag:

```sh
./scripts/gate.sh
blood test --asan --skip-tag fuzz
blood test --ubsan --skip-tag fuzz
blood test --tag fuzz --fuzz 5s
./scripts/run-spike-proofs.sh
./scripts/verify-e2e.sh
./scripts/profile-perf.sh
```

Every lane must pass with zero lint findings, zero dead symbols, zero raw design literals, 100% `en`/`es` localization parity, and 100% zero-overlap role ownership.

## 3. Local Ad-Hoc Bundle & DMG Verification

Running [scripts/package-macos.sh](../scripts/package-macos.sh) without `APPLE_SIGNING_IDENTITY` builds `-O3` arm64 binaries, verifies Mach-O process-isolation linkage (`otool -L`), assembles `dist/release/BloodCrate.app`, signs inside-out with Hardened Runtime (`--options runtime`) and `com.apple.security.virtualization` scoped strictly to `bloodcrate-vmm`, builds a compressed `UDZO` `.dmg`, generates `SHA256SUMS.txt`, and executes bundle + mounted-DMG smoke checks:

```sh
./scripts/package-macos.sh
```

Inspect the generated artifacts in `dist/release/` (ignored by Git and blocked from commits by `.githooks/pre-commit` and `scripts/check-harness.py`):

- `dist/release/BloodCrate.app`
- `dist/release/BloodCrate-<version>-arm64.dmg`
- `dist/release/SHA256SUMS.txt`

### Bundle Layout & Least-Privilege Entitlements

```text
BloodCrate.app/
  Contents/
    Info.plist                                  (from packaging/macos/Info.plist.in)
    PkgInfo                                     (APPL????)
    MacOS/
      bloodcrate-gui                            (CFBundleExecutable; Hardened Runtime, no virtualization entitlement)
      bloodcrate-daemon                         (Hardened Runtime, no virtualization entitlement)
      bloodcrate-vmm                            (Hardened Runtime + com.apple.security.virtualization ONLY)
      bcrate                                    (Hardened Runtime, no virtualization entitlement)
      bcr -> bcrate                             (CLI shorthand symlink)
    Resources/
      LICENSE-MIT
      LICENSE-APACHE
      scripts/vm/fetch-distro-rootfs.sh
      scripts/vm/fetch-kernel.sh
```

All bundled tools resolve sibling executables from `Contents/MacOS/` automatically via `std.sys.Process.self_path()`, and `Contents/Resources/scripts/vm/fetch-distro-rootfs.sh` dereferences symlinks and automatically resolves its sibling `fetch-kernel.sh` and bundled `Contents/MacOS/bloodcrate-vmm` (overridable via `BLOODCRATE_VMM_BIN`, `BLOODCRATE_KERNEL`, and `BLOODCRATE_INITRD`).

## 4. Developer ID Signing, Notarization & Stapling

Export your signing identity and notarization credentials in the release shell environment (never store keys, certificates, or tokens inside the repository):

```sh
export APPLE_SIGNING_IDENTITY="Developer ID Application: Your Organization (TEAMID)"
export APPLE_NOTARY_KEYCHAIN_PROFILE="bloodcrate-notary"
./scripts/package-macos.sh --version 0.1.0
```

When `APPLE_SIGNING_IDENTITY` and notarization credentials are present, `scripts/package-macos.sh` executes:

1. Inside-out Developer ID signing with `--options runtime --timestamp` (`bloodcrate-vmm` with `entitlements/vmm.entitlements`, then `bloodcrate-daemon` and `bcrate`, then outer `BloodCrate.app`).
2. Strict verification via `codesign --verify --deep --strict --verbose=2`.
3. Zip submission (`ditto -c -k --keepParent`) of `BloodCrate.app` to `xcrun notarytool submit --wait`, followed by `xcrun stapler staple` + `xcrun stapler validate` + `spctl --assess --type execute` on `BloodCrate.app` BEFORE assembling the `.dmg` so the `.app` shipped inside the `.dmg` carries an offline notarization ticket.
4. Signed `BloodCrate-<version>-arm64.dmg` creation containing the stapled `BloodCrate.app`, followed by `xcrun notarytool submit --wait`, `xcrun stapler staple`, `xcrun stapler validate`, and `spctl --assess --type open` on the `.dmg`.
5. Deterministic `SHA256SUMS.txt` generation.

## 5. GitHub Release & Homebrew Cask Publishing

1. Verify `pkg/core/src/core.blood` `VERSION` matches the release tag (`vX.Y.Z`).
2. Tag the release commit (`git tag -s v0.1.0 -m "BloodCrate v0.1.0"`) and push the tag.
3. Upload `dist/release/BloodCrate-0.1.0-arm64.dmg` and `dist/release/SHA256SUMS.txt` to the GitHub Release.
4. Update [packaging/homebrew/bloodcrate.rb](../packaging/homebrew/bloodcrate.rb) (or the Homebrew tap repository) with:
   - `version "0.1.0"`
   - `sha256 "<exact hash from SHA256SUMS.txt>"`
5. Verify the Cask syntax, Homebrew RuboCop style, and tap audit before publishing:

```sh
ruby -c packaging/homebrew/bloodcrate.rb
# Copy into a Casks/ directory (or your Homebrew tap) to run Homebrew's Cask RuboCop cops and strict audit:
brew style Casks/bloodcrate.rb
brew audit --cask --strict bloodcrate/tap/bloodcrate
```

## 6. Public-Repository CI Flip Checklist

While this repository is **private**, `.github/workflows/ci.yml` MUST remain on `workflow_dispatch` only to prevent private macOS runner quota burn (enforced by `scripts/check-harness.py` and `.github/AGENTS.md`).

**Only after switching the GitHub repository visibility from Private to Public**, perform these exact steps in one dedicated commit:

1. Update [.github/workflows/ci.yml](../.github/workflows/ci.yml) trigger block to enable branch pushes and pull requests alongside manual dispatch:

```yaml
on:
  push:
    branches:
      - main
  pull_request:
    branches:
      - main
  workflow_dispatch:
```

2. Update [scripts/check-harness.py](../scripts/check-harness.py) `check_ci_and_licenses()` to allow `push` and `pull_request` triggers alongside `workflow_dispatch`.
3. Remove the private-repo CI trigger lines from [docs/stale-claims.txt](stale-claims.txt) and update [.github/AGENTS.md](../.github/AGENTS.md) and root [AGENTS.md](../AGENTS.md) to reflect public-repo CI policy.
4. Run `./scripts/gate.sh` locally to verify all harness and workflow YAML checks pass, then push and confirm the first GitHub Actions `macos-15` run succeeds cleanly.
