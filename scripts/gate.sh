#!/usr/bin/env bash
# SPDX-License-Identifier: MIT OR Apache-2.0
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> [1/7] AI harness, toolchain parity, package isolation, CI trigger policy, shell syntax & hygiene check"
python3 scripts/check-harness.py
python3 scripts/check-toolchain.py --offline
python3 -B -m unittest scripts/test_check_toolchain.py
for s in scripts/*.sh scripts/vm/*.sh scripts/release/*.sh; do
  if [ -f "$s" ]; then
    bash -n "$s"
  fi
done
for h in .githooks/*; do
  if [ -f "$h" ]; then
    sh -n "$h"
  fi
done

if [ -f DESIGN.md ] && [ -f scripts/sync-design-tokens.py ]; then
  echo "==> [design] Verifying DESIGN.md token sync"
  python3 scripts/sync-design-tokens.py --check
fi
if [ -f scripts/audit-l10n.py ]; then
  echo "==> [l10n] Verifying blood-i18n zero-hardcoded-string audit"
  python3 scripts/audit-l10n.py --check
fi
if [ -d scripts/release ]; then
  echo "==> [release-tests] Running offline macOS signing & DMG builder unit tests"
  python3 -B -m unittest discover -s scripts/release -p 'test_*.py'
fi

echo "==> [2/7] blood check --all-errors"
blood check --all-errors

echo "==> [3/7] blood lint --dead"
blood lint --dead \
  --entry bloodcrate_vmm.main \
  --entry bloodcrate_guest_init.main \
  --entry bloodcrate_daemon.main \
  --entry bloodcrate_cli.main \
  --entry bloodcrate_gui.main \
  pkg/wire pkg/core pkg/l10n pkg/vz_mac pkg/sys_darwin pkg/sys_linux \
  app/vmm app/guest_init app/daemon app/cli app/gui

echo "==> [4/7] blood test (dev)"
blood test

echo "==> [5/7] blood test --release --guard (all tests incl. fuzz) + VM fuzz regression lane"
blood test --release --guard
blood test --tag fuzz --fuzz 100

echo "==> [6/7] macOS build + entitlements codesign + C stub -Werror check"
STUB_TMP="$(mktemp -d)"
trap 'rm -rf "$STUB_TMP"' EXIT
cc -std=c11 -Wall -Wextra -Werror -Ipkg/vz_mac/mac -c pkg/vz_mac/stub/vz_stub.c -o "$STUB_TMP/vz_stub.o"
cc -std=c11 -Wall -Wextra -Werror -Ipkg/sys_darwin/csrc -c pkg/sys_darwin/stub/sys_darwin_stub.c -o "$STUB_TMP/sys_darwin_stub.o"
cc -std=c11 -Wall -Wextra -Werror -Ipkg/sys_linux/csrc -c pkg/sys_linux/stub/sys_linux_stub.c -o "$STUB_TMP/sys_linux_stub.o"
mkdir -p dist
blood build --release --opt 3 --lto thin bloodcrate_vmm.main -o dist/bloodcrate-vmm
./scripts/codesign-vmm.sh dist/bloodcrate-vmm
./dist/bloodcrate-vmm --help >/dev/null
blood build --release --opt 3 --lto thin bloodcrate_daemon.main -o dist/bloodcrate-daemon
./dist/bloodcrate-daemon --help >/dev/null
blood build --release --opt 3 --lto thin bloodcrate_cli.main -o dist/bcrate
ln -sf bcrate dist/bcr
./dist/bcrate --help >/dev/null
LANG=en_US.UTF-8 ./dist/bcrate version >/dev/null
LANG=es_MX.UTF-8 ./dist/bcr version >/dev/null
blood build --release --opt 3 --lto thin bloodcrate_gui.main -o dist/bloodcrate-gui
LANG=en_US.UTF-8 ./dist/bloodcrate-gui --help >/dev/null
LANG=es_MX.UTF-8 ./dist/bloodcrate-gui --help >/dev/null

echo "==> [7/7] aarch64-unknown-linux-musl cross-build (app/guest_init + initramfs)"
./scripts/vm/build-guest-initramfs.sh

echo "All Blood Crate gates passed."
