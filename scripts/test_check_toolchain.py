#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Offline unit tests for scripts/check-toolchain.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

SCRIPT_PATH = Path(__file__).resolve().parent / "check-toolchain.py"
SPEC = importlib.util.spec_from_file_location("check_toolchain", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def make_fixture(
    root: Path,
    pin: str = "0.0.26",
    minos: str = "15.0",
    cask_macos: str = "sequoia",
    app_ver: str = "0.1.0",
) -> None:
    (root / "workspace.blood").write_text(
        f'Workspace {{\n  members: ["pkg/core", "app/cli"]\n  toolchain: "{pin}"\n}}\n',
        encoding="utf-8",
    )
    (root / "pkg" / "core" / "src").mkdir(parents=True)
    (root / "pkg" / "core" / "package.blood").write_text(
        f'Package {{\n    name: "bloodcrate_core"\n    version: "{app_ver}"\n}}\n',
        encoding="utf-8",
    )
    (root / "pkg" / "core" / "src" / "core.blood").write_text(
        f'namespace bloodcrate_core\npub const VERSION: str = "{app_ver}"\n',
        encoding="utf-8",
    )
    (root / "app" / "cli" / "src").mkdir(parents=True)
    (root / "app" / "cli" / "package.blood").write_text(
        f'Package {{\n    name: "bloodcrate_cli"\n    version: "{app_ver}"\n}}\n',
        encoding="utf-8",
    )
    (root / "app" / "cli" / "src" / "main.blood").write_text(
        f'@cli.Command(name: "bcrate", version: "{app_ver}", about: "CLI")\npub enum BcrateCmd {{}}\n',
        encoding="utf-8",
    )
    (root / "pkg" / "l10n").mkdir(parents=True)
    (root / "pkg" / "l10n" / "package.blood").write_text(
        'Package {\n    name: "bloodcrate_l10n"\n    version: "' + app_ver + '"\n    caps: []\n'
        '    deps: [\n        Dep { name: "i18n", source: .Git { url: "https://github.com/FernandoX7/blood-i18n.git", tag: "v1.3.1", path: "pkg/i18n" }, caps: [] }\n    ]\n}\n',
        encoding="utf-8",
    )
    (root / "package.lock").write_text(
        f'''Lock {{
  deps: [
    LockedDep {{
      name: "http"
      url: "https://github.com/anomalyco/blood.git"
      version: "0.1.0"
      ref: "refs/tags/v{pin}"
      commit: "c3b7430d145ebedb7248e0b92a86780d14c8c211"
    }}
    LockedDep {{
      name: "schedule"
      url: "https://github.com/anomalyco/blood.git"
      version: "0.1.0"
      commit: "c3b7430d145ebedb7248e0b92a86780d14c8c211"
    }}
    LockedDep {{
      name: "i18n"
      url: "https://github.com/FernandoX7/blood-i18n.git"
      version: "1.3.1"
      ref: "refs/tags/v1.3.1"
      commit: "1bc364bb8ac85bc705f9261c4dd553ac90b092f9"
    }}
  ]
}}
''',
        encoding="utf-8",
    )
    (root / "scripts" / "release").mkdir(parents=True)
    (root / "scripts" / "release" / "updater-config.json").write_text(
        json.dumps({"macos": {"minimum_system_version": minos}}),
        encoding="utf-8",
    )
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    for name in ("ci.yml", "release.yml"):
        (wf / name).write_text(
            f'name: Test\non: [workflow_dispatch]\nenv:\n  BLOOD_VERSION: "{pin}"\n',
            encoding="utf-8",
        )
    (root / "README.md").write_text(f"# Demo\nBuilt in **Blood {pin}**.\n", encoding="utf-8")
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "release.md").write_text(
        f"- macOS 15 (Sequoia) or newer.\n- Blood `{pin}` toolchain.\n",
        encoding="utf-8",
    )
    (root / "AGENTS.md").write_text("# Agents\nPinned in workspace.blood.\n", encoding="utf-8")
    (root / ".agents" / "roles").mkdir(parents=True)
    (root / ".agents" / "roles" / "qa.md").write_text("# Role\nUse pinned toolchain.\n", encoding="utf-8")
    (root / ".agents" / "skills" / "blood-ground-truth").mkdir(parents=True)
    (root / ".agents" / "skills" / "blood-ground-truth" / "SKILL.md").write_text(
        "# Skill\nQuery ~/.blood/toolchains/v<PIN>/share/skill/.\n",
        encoding="utf-8",
    )
    (root / "packaging" / "macos").mkdir(parents=True)
    (root / "packaging" / "macos" / "Info.plist.in").write_text(
        f"<plist><dict><key>LSMinimumSystemVersion</key><string>{minos}</string></dict></plist>\n",
        encoding="utf-8",
    )
    (root / "packaging" / "homebrew").mkdir(parents=True)
    (root / "packaging" / "homebrew" / "bloodcrate.rb").write_text(
        f'cask "bloodcrate" do\n  version "{app_ver}"\n  depends_on macos: :{cask_macos}\nend\n',
        encoding="utf-8",
    )


def fake_runner(active: str = "0.0.26", default: str = "0.0.26", update_code: int = 0, update_out: str = "up to date"):
    def _run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["blood", "--version"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=f"blood {active} (#abc)\n", stderr="")
        if cmd[:3] == ["blood", "toolchain", "list"]:
            payload = {"ok": True, "verb": "toolchain", "code": 0, "output": f"  0.0.25\n* {default} (default)\n"}
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload), stderr="")
        if cmd[:2] == ["blood", "update"]:
            payload = {"ok": update_code == 0, "verb": "update", "code": update_code, "output": update_out}
            return subprocess.CompletedProcess(cmd, update_code, stdout=json.dumps(payload), stderr="")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected")
    return _run


class TestCheckToolchain(unittest.TestCase):
    def test_clean_fixture_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root)
            errors, warnings, pin, minos = MOD.run_checks(
                root=root, check_upstream=True, offline=False, strict=True, runner=fake_runner()
            )
            self.assertEqual(errors, [])
            self.assertEqual(warnings, [])
            self.assertEqual(pin, "0.0.26")
            self.assertEqual(minos, "15.0")

    def test_rejects_lock_workflow_and_doc_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root)
            (root / "package.lock").write_text(
                (root / "package.lock").read_text(encoding="utf-8").replace("v0.0.26", "v0.0.25"),
                encoding="utf-8",
            )
            (root / ".github" / "workflows" / "release.yml").write_text(
                'name: Rel\non: [workflow_dispatch]\nenv:\n  BLOOD_VERSION: "0.0.25"\n',
                encoding="utf-8",
            )
            (root / "README.md").write_text("# Demo\nBuilt in Blood 0.0.25.\n", encoding="utf-8")
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner())
            joined = "\n".join(errors)
            self.assertIn("package.lock", joined)
            self.assertIn("release.yml", joined)
            self.assertIn("README.md", joined)

    def test_rejects_hardcoded_blood_version_in_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root)
            (root / ".agents" / "skills" / "blood-ground-truth" / "SKILL.md").write_text(
                "# Blood 0.0.26 Ground Truth\nSee ~/.blood/toolchains/v0.0.26/share/skill/\n",
                encoding="utf-8",
            )
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner())
            ver_errors = [e for e in errors if "hardcoded Blood version" in e]
            self.assertEqual(len(ver_errors), 2)
            self.assertTrue(any("v0.0.26" in e for e in ver_errors))

    def test_older_host_default_does_not_false_trigger_upstream_when_pin_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, pin="0.0.26")
            runner = fake_runner(active="0.0.26", default="0.0.25", update_code=1, update_out="blood 0.0.26 available")
            errors, warnings, _, _ = MOD.run_checks(
                root=root, check_upstream=True, offline=False, strict=False, runner=runner
            )
            self.assertEqual(errors, [])
            self.assertEqual(len(warnings), 1)
            self.assertIn("older than workspace.blood pin", warnings[0])
            self.assertNotIn("upstream Blood update available", warnings[0])

    def test_rejects_macos_deployment_target_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, minos="15.0", cask_macos="ventura")
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner())
            self.assertTrue(any("depends_on macos" in e for e in errors))

    def test_warns_or_fails_strict_on_newer_host_and_upstream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, pin="0.0.26")
            runner = fake_runner(active="0.0.27", default="0.0.27", update_code=1, update_out="0.0.28 available")
            errors, warnings, _, _ = MOD.run_checks(root=root, check_upstream=True, offline=False, strict=False, runner=runner)
            self.assertEqual(errors, [])
            self.assertGreaterEqual(len(warnings), 2)
            strict_errors, strict_warnings, _, _ = MOD.run_checks(
                root=root, check_upstream=True, offline=False, strict=True, runner=runner
            )
            self.assertEqual(strict_warnings, [])
            self.assertGreaterEqual(len(strict_errors), 2)

    def test_rejects_app_version_parity_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, app_ver="0.1.0")
            (root / "app" / "cli" / "package.blood").write_text(
                'Package {\n    name: "bloodcrate_cli"\n    version: "0.2.0"\n}\n',
                encoding="utf-8",
            )
            (root / "app" / "cli" / "src" / "main.blood").write_text(
                '@cli.Command(name: "bcrate", version: "0.2.0", about: "CLI")\npub enum BcrateCmd {}\n',
                encoding="utf-8",
            )
            (root / "packaging" / "homebrew" / "bloodcrate.rb").write_text(
                'cask "bloodcrate" do\n  version "0.2.0"\n  depends_on macos: :sequoia\nend\n',
                encoding="utf-8",
            )
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner())
            joined = "\n".join(errors)
            self.assertIn("app/cli/package.blood", joined)
            self.assertIn("app/cli/src/main.blood", joined)
            self.assertIn("packaging/homebrew/bloodcrate.rb", joined)

    def test_offline_skips_upstream_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, pin="0.0.26")
            runner = fake_runner(active="0.0.26", default="0.0.26", update_code=1, update_out="0.0.27 available")
            errors, warnings, _, _ = MOD.run_checks(
                root=root, check_upstream=True, offline=True, strict=True, runner=runner
            )
            self.assertEqual(errors, [])
            self.assertEqual(warnings, [])

    def test_rejects_transitive_commit_i18n_and_updater_minos_drift_and_spoofed_urls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, pin="0.0.28", minos="15.0")
            lock_txt = (root / "package.lock").read_text(encoding="utf-8")
            lock_txt = lock_txt.replace(
                'name: "schedule"\n      url: "https://github.com/anomalyco/blood.git"\n      version: "0.1.0"\n      commit: "c3b7430d145ebedb7248e0b92a86780d14c8c211"',
                'name: "schedule"\n      url: "https://github.com/anomalyco/blood.git"\n      version: "0.1.0"\n      commit: "5e39bf1df33b0000000000000000000000000000"',
            )
            lock_txt = lock_txt.replace('version: "1.3.1"', 'version: "1.3.0"').replace('v1.3.1', 'v1.3.0')
            (root / "package.lock").write_text(lock_txt, encoding="utf-8")
            (root / "scripts" / "release" / "updater-config.json").write_text(
                json.dumps({"macos": {"minimum_system_version": "14.0"}}),
                encoding="utf-8",
            )
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner(active="0.0.28", default="0.0.28"))
            joined = "\n".join(errors)
            self.assertIn("commit drift", joined)
            self.assertIn("`i18n` version", joined)
            self.assertIn("updater-config.json", joined)

        self.assertTrue(MOD._is_github_repo_url("https://github.com/anomalyco/blood.git", "anomalyco", "blood"))
        for spoof in (
            "https://evil.example/github.com/anomalyco/blood.git",
            "https://github.com.evil.example/anomalyco/blood.git",
            "https://github.com@evil.example/anomalyco/blood.git",
            "http://github.com/anomalyco/blood.git",
            "https://github.com:443/anomalyco/blood.git",
            "https://github.com/anomalyco/blood.git?next=evil",
        ):
            self.assertFalse(MOD._is_github_repo_url(spoof, "anomalyco", "blood"), spoof)

    def test_accepts_cli_run_as_core_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_fixture(root, pin="0.0.28", app_ver="0.1.0")
            (root / "app" / "cli" / "src" / "main.blood").write_text(
                '@cli.Command(name: "bcrate", about: "CLI")\npub enum BcrateCmd {}\n'
                'pub fn main() -> u8 { cli.run_as<BcrateCmd>("", bloodcrate_core.VERSION) { move c => 0u8 } }\n',
                encoding="utf-8",
            )
            errors, _, _, _ = MOD.run_checks(root=root, offline=True, runner=fake_runner(active="0.0.28", default="0.0.28"))
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
