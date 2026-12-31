#!/usr/bin/env python3
# SPDX-License-Identifier: MIT OR Apache-2.0
"""Blood Crate AAIF harness, zero-overlap role ownership, package isolation, CI trigger policy, and hygiene sensor."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent

ROOT_AGENTS_MAX_LINES = 100
ROOT_AGENTS_MAX_BYTES = 5500
INDEX_AGENTS_MAX_LINES = 25
INDEX_AGENTS_MAX_BYTES = 2500
NESTED_AGENTS_MAX_LINES = 80
SKILL_MAX_LINES = 150
SKILL_DESC_MAX_CHARS = 300
LINE_SOFT_LIMIT = 500
LINE_HARD_LIMIT = 650

REQUIRED_ROLE_KEYS = {
    "name", "owns", "reads", "forbidden", "required_skills", "gate_commands", "handoff_contract",
}
EXPECTED_ROLES = {
    "vmm-hypervisor-engineer",
    "guest-kernel-engineer",
    "daemon-net-docker-engineer",
    "design-gui-cli-engineer",
    "qa-harness-release-auditor",
}
ALLOWED_SKILL_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

FORBIDDEN_VENDOR_FILES = {
    "agent.md", "claude.md", "claude.local.md", "gemini.md", "gemini.local.md",
    "codex.md", "cursor.md", "copilot.md", "opencode.md", "antigravity.md",
    "windsurf.md", ".cursorrules", ".clinerules", ".windsurfrules", ".roorules",
    ".aider.conf.yml", "copilot-instructions.md", ".claudeignore", ".cursorignore",
    ".geminiignore", ".aiderignore",
}
FORBIDDEN_VENDOR_DIRS = (
    ".claude/", ".gemini/", ".cursor/", ".windsurf/", ".cline/", ".roo/", ".codex/",
    ".opencode/", ".agent/", "_agent/", "_agents/", ".antigravity/", ".kilocode/",
    ".continue/", ".amazonq/", ".trae/", ".junie/", ".kiro/", ".augment/", ".qoder/",
    ".github/instructions/", ".github/prompts/", ".github/agents/",
)

PURE_PKGS = ("pkg/wire", "pkg/core", "pkg/l10n")
NATIVE_FFI_PREFIXES = ("pkg/vz_mac/", "pkg/sys_darwin/", "pkg/sys_linux/")
NATIVE_EXTS = {".c", ".cc", ".cpp", ".cxx", ".m", ".mm", ".h", ".hpp", ".s", ".S"}
CODE_EXTS = {".blood", ".c", ".m", ".h", ".py", ".sh", ".swift", ".rb"}
SPDX_EXTS = {".blood", ".c", ".m", ".h", ".py", ".sh", ".yml", ".yaml", ".swift", ".rb"}
FORBIDDEN_BIN_EXTS = (".cpio", ".cpio.gz", ".img", ".raw", ".qcow2", ".apk", ".deb", ".ko", ".ko.gz", ".iso", ".vmdk", ".vdi", ".dmg")

EM_DASH = "\u2014"
HOME_PREFIXES = (chr(47) + "Users" + chr(47), chr(47) + "home" + chr(47))
PRIVATE_KEY_RE = re.compile("BEGIN" + r" ([A-Z0-9 ]+ )?" + "PRIVATE KEY")
UNAUDITED_CRYPTO_DEPS = ('"tls"', '"tls.io"', '"tls.openssl"', '"tls.awslc"', '"http.tls"', '"crypto"', '"crypto.openssl"', '"crypto.awslc"', '"bls"', '"jwt"', '"kzg"', '"merkle"', '"secp256k1"')
UNAUDITED_CRYPTO_RE = re.compile(r"\b(std\.crypto|std\.hash\.(?:BLAKE3|Blake3|blake3|derive_key_cv)\w*|crypto|tls|bls|jwt|kzg|merkle|secp256k1)\b")
EXTERN_SERVICE_RE = re.compile(r"\bextern\s+service\b")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
SPDX_TAG = "SPDX-License-Identifier: MIT OR Apache-2.0"


def list_repo_files(errors: list[str], root: Path = ROOT) -> list[str]:
    res = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        errors.append(f"git ls-files failed (exit {res.returncode}): {res.stderr.strip()}")
        return []
    files = {
        rel
        for raw in res.stdout.splitlines()
        if (rel := raw.strip())
        and rel not in (".blood", "dist")
        and not rel.startswith((".blood/", "dist/"))
        and (root / rel).is_file()
    }
    return sorted(files)


def parse_yaml_data(text: str) -> tuple[object | None, str | None]:
    try:
        import yaml  # type: ignore[import-not-found]
        return yaml.safe_load(text), None
    except ImportError:
        pass
    ruby = shutil.which("ruby")
    if ruby:
        script = (
            'require "yaml"; require "json"; '
            'data = YAML.safe_load(STDIN.read, aliases: true); '
            'puts JSON.generate(data)'
        )
        res = subprocess.run([ruby, "-e", script], input=text, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            return None, res.stderr.strip() or "ruby YAML parse error"
        import json
        return json.loads(res.stdout), None
    return None, "neither PyYAML nor ruby is installed to validate YAML"


def parse_frontmatter(path: Path, root: Path) -> tuple[dict | None, str | None]:
    raw = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    if not raw.startswith("---\n"):
        return None, f"{path.relative_to(root)}: missing YAML frontmatter"
    parts = raw.split("\n---\n", 1)
    if len(parts) != 2:
        return None, f"{path.relative_to(root)}: unterminated YAML frontmatter"
    data, err = parse_yaml_data(parts[0][4:])
    if err:
        return None, f"{path.relative_to(root)}: YAML frontmatter error: {err}"
    if not isinstance(data, dict):
        return None, f"{path.relative_to(root)}: frontmatter must be a mapping"
    return data, None


def _norm_own(p: str) -> str:
    return p.strip().rstrip("/")


def _owns_match(rel: str, pat: str) -> bool:
    np = _norm_own(pat)
    return rel == np or rel.startswith(np + "/")


def _paths_overlap(a: str, b: str) -> bool:
    na, nb = _norm_own(a), _norm_own(b)
    return na == nb or na.startswith(nb + "/") or nb.startswith(na + "/")


def check_vendor_and_binaries(repo_files: list[str], errors: list[str]) -> None:
    for rel in repo_files:
        low = rel.lower()
        base = PurePosixPath(rel).name
        low_base = base.lower()
        if low_base in FORBIDDEN_VENDOR_FILES or low_base.endswith(".instructions.md"):
            errors.append(f"{rel}: forbidden vendor-specific agent file")
        if low_base in ("agents.md", "skill.md"):
            expected = "AGENTS.md" if low_base == "agents.md" else "SKILL.md"
            if base != expected:
                errors.append(f"{rel}: must be exact uppercase `{expected}`")
        for d in FORBIDDEN_VENDOR_DIRS:
            if low.startswith(d) or f"/{d}" in low:
                errors.append(f"{rel}: forbidden vendor-specific agent directory `{d}`")
        if low.endswith(FORBIDDEN_BIN_EXTS) or base == "Image" or base.startswith("vmlinuz"):
            errors.append(f"{rel}: binary VM/sysroot artifact must never be committed")


def check_markdown_links(repo_files: list[str], errors: list[str], root: Path) -> dict[Path, set[Path]]:
    resolved_map: dict[Path, set[Path]] = {}
    root_res = root.resolve()
    for rel in repo_files:
        if not rel.endswith(".md"):
            continue
        p = root / rel
        pres = p.resolve()
        links: set[Path] = set()
        text = p.read_text(encoding="utf-8", errors="ignore")
        in_fence = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for m in MD_LINK_RE.finditer(line):
                target = m.group(1).strip().split()[0]
                if not target or target.startswith(("#", "http://", "https://", "mailto:")):
                    continue
                clean = target.split("#", 1)[0]
                if not clean:
                    continue
                dest = (p.parent / clean).resolve()
                try:
                    dest.relative_to(root_res)
                except ValueError:
                    errors.append(f"{rel}:{lineno}: link `{target}` escapes repository root")
                    continue
                if not dest.exists():
                    errors.append(f"{rel}:{lineno}: broken relative link `{target}`")
                else:
                    links.add(dest)
        resolved_map[pres] = links
    return resolved_map


def check_agents_budgets(repo_files: list[str], links: dict[Path, set[Path]], errors: list[str], root: Path) -> None:
    root_agents = root / "AGENTS.md"
    if not root_agents.is_file():
        errors.append("AGENTS.md: missing root AGENTS.md")
        return
    raw = root_agents.read_bytes()
    nlines = len(raw.decode("utf-8").splitlines())
    if nlines > ROOT_AGENTS_MAX_LINES or len(raw) > ROOT_AGENTS_MAX_BYTES:
        errors.append(
            f"AGENTS.md: {nlines} lines / {len(raw)} bytes exceeds budget ({ROOT_AGENTS_MAX_LINES} lines / {ROOT_AGENTS_MAX_BYTES} bytes)"
        )
    idx_agents = root / ".agents" / "AGENTS.md"
    if not idx_agents.is_file():
        errors.append(".agents/AGENTS.md: missing index file")
    else:
        iraw = idx_agents.read_bytes()
        ilines = len(iraw.decode("utf-8").splitlines())
        if ilines > INDEX_AGENTS_MAX_LINES or len(iraw) > INDEX_AGENTS_MAX_BYTES:
            errors.append(
                f".agents/AGENTS.md: {ilines} lines / {len(iraw)} bytes exceeds budget ({INDEX_AGENTS_MAX_LINES} lines / {INDEX_AGENTS_MAX_BYTES} bytes)"
            )
    root_links = links.get(root_agents.resolve(), set())
    for rel in repo_files:
        if rel in ("AGENTS.md", ".agents/AGENTS.md") or PurePosixPath(rel).name != "AGENTS.md":
            continue
        p = root / rel
        plines = len(p.read_text(encoding="utf-8").splitlines())
        if plines > NESTED_AGENTS_MAX_LINES:
            errors.append(f"{rel}: {plines} lines exceeds nested AGENTS.md cap ({NESTED_AGENTS_MAX_LINES})")
        if p.resolve() not in root_links:
            errors.append(f"{rel}: nested AGENTS.md is not linked from root AGENTS.md")


def check_roles_and_skills(repo_files: list[str], links: dict[Path, set[Path]], errors: list[str], root: Path) -> int:
    roles_dir = root / ".agents" / "roles"
    skills_dir = root / ".agents" / "skills"
    role_files = sorted(roles_dir.glob("*.md"))
    if not role_files:
        errors.append(".agents/roles/: no role files found")
        return 0
    seen_names: set[str] = set()
    ownerships: list[tuple[str, str]] = []
    referenced_skills: set[str] = set()

    for rf in role_files:
        rel_rf = rf.relative_to(root)
        fm, err = parse_frontmatter(rf, root)
        if err or fm is None:
            errors.append(err or f"{rel_rf}: invalid frontmatter")
            continue
        missing = REQUIRED_ROLE_KEYS - set(fm)
        extra = set(fm) - REQUIRED_ROLE_KEYS
        if missing:
            errors.append(f"{rel_rf}: missing frontmatter keys: {sorted(missing)}")
            continue
        if extra:
            errors.append(f"{rel_rf}: unexpected frontmatter keys: {sorted(extra)}")
        name = fm["name"]
        if not isinstance(name, str) or name != rf.stem:
            errors.append(f"{rel_rf}: name `{name}` must match filename `{rf.stem}`")
            continue
        seen_names.add(name)
        owns = fm["owns"]
        forb = fm["forbidden"]
        if not isinstance(owns, list) or not owns:
            errors.append(f"{rel_rf}: `owns` must be a non-empty list")
            continue
        for item in owns:
            ownerships.append((name, str(item)))
            if not (root / _norm_own(str(item))).exists():
                errors.append(f"{rel_rf}: `owns` path `{item}` does not exist")
            if isinstance(forb, list):
                for f_item in forb:
                    if _paths_overlap(str(item), str(f_item)):
                        errors.append(f"{rel_rf}: `owns` ({item}) overlaps own `forbidden` ({f_item})")
        if isinstance(fm["required_skills"], list):
            for sk in fm["required_skills"]:
                referenced_skills.add(str(sk))
                if not (skills_dir / str(sk) / "SKILL.md").is_file():
                    errors.append(f"{rel_rf}: required_skill `{sk}` missing")

    if seen_names != EXPECTED_ROLES:
        errors.append(f".agents/roles/: expected {sorted(EXPECTED_ROLES)}, found {sorted(seen_names)}")
    for i, (ra, pa) in enumerate(ownerships):
        for rb, pb in ownerships[i + 1 :]:
            if ra != rb and _paths_overlap(pa, pb):
                errors.append(f"role ownership overlap: `{ra}` ({pa}) vs `{rb}` ({pb})")

    root_links = links.get((root / "AGENTS.md").resolve(), set())
    idx_links = links.get((root / ".agents" / "AGENTS.md").resolve(), set())
    skill_dirs = sorted(e for e in skills_dir.iterdir() if e.is_dir()) if skills_dir.is_dir() else []
    for sdir in skill_dirs:
        sk_name = sdir.name
        sk_file = sdir / "SKILL.md"
        if not sk_file.is_file():
            errors.append(f".agents/skills/{sk_name}/: missing SKILL.md")
            continue
        fm, err = parse_frontmatter(sk_file, root)
        if err or fm is None:
            errors.append(err or f"{sk_file.relative_to(root)}: invalid frontmatter")
        else:
            extra_sk = set(fm) - ALLOWED_SKILL_KEYS
            if extra_sk:
                errors.append(f"{sk_file.relative_to(root)}: unexpected keys {sorted(extra_sk)}")
            fm_name, fm_desc = fm.get("name"), fm.get("description")
            if not isinstance(fm_name, str) or fm_name != sk_name or not SKILL_NAME_RE.match(fm_name):
                errors.append(f"{sk_file.relative_to(root)}: invalid skill name `{fm_name}`")
            if not isinstance(fm_desc, str) or not fm_desc.strip() or len(fm_desc) > SKILL_DESC_MAX_CHARS:
                errors.append(f"{sk_file.relative_to(root)}: description must be 1..{SKILL_DESC_MAX_CHARS} chars")
        sk_lines = len(sk_file.read_text(encoding="utf-8").splitlines())
        if sk_lines > SKILL_MAX_LINES:
            errors.append(f"{sk_file.relative_to(root)}: {sk_lines} lines exceeds {SKILL_MAX_LINES}")
        for cond, where in (
            (sk_name not in referenced_skills, "any role `required_skills`"),
            (sk_file.resolve() not in idx_links, "`.agents/AGENTS.md`"),
            (sk_file.resolve() not in root_links, "root `AGENTS.md`"),
        ):
            if cond:
                errors.append(f"orphaned skill `{sk_name}`: not referenced in {where}")

    unowned: list[str] = []
    multi: list[str] = []
    for rel in repo_files:
        owners = {role for role, pat in ownerships if _owns_match(rel, pat)}
        if not owners:
            unowned.append(rel)
        elif len(owners) > 1:
            multi.append(f"{rel} ({sorted(owners)})")
    if unowned:
        errors.append(f"unowned files ({len(unowned)}): {', '.join(unowned[:12])}")
    if multi:
        errors.append(f"multiply-owned files ({len(multi)}): {', '.join(multi[:12])}")
    return len(skill_dirs)


def check_package_isolation(repo_files: list[str], errors: list[str], root: Path) -> None:
    for pkg in PURE_PKGS:
        manifest = root / pkg / "package.blood"
        if not manifest.is_file():
            errors.append(f"{pkg}/package.blood: missing pure package manifest")
            continue
        text = manifest.read_text(encoding="utf-8")
        if not re.search(r"\bcaps\s*:\s*\[\s*\]", text):
            errors.append(f"{pkg}/package.blood: pure package must declare `caps: []`")
        if re.search(r"\bffi\s*:", text) or re.search(r"\ballow_ffi\s*:", text):
            errors.append(f"{pkg}/package.blood: pure package must not declare `ffi:` or `allow_ffi:`")

    vmm_manifest = root / "app" / "vmm" / "package.blood"
    if vmm_manifest.is_file():
        vmm_text = vmm_manifest.read_text(encoding="utf-8")
        for banned_dep in (
            '"http"', '"tls"', '"tls.io"', '"http.tls"', '"dns"', '"ws"',
            '"ui"', '"ui.app"', '"vt"', '"bloodcrate_gui"',
            '"bloodcrate_daemon"', '"bloodcrate_sys_linux"',
        ):
            if banned_dep in vmm_text:
                errors.append(f"app/vmm/package.blood: forbidden dependency {banned_dep} in minimal VMM process")

    for rel in repo_files:
        p = Path(rel)
        if p.suffix in NATIVE_EXTS and not rel.startswith(NATIVE_FFI_PREFIXES):
            errors.append(f"{rel}: native C/ObjC source outside quarantined leaf FFI packages")
        if p.name == "package.blood":
            mtext = (root / rel).read_text(encoding="utf-8", errors="ignore")
            if not rel.startswith(NATIVE_FFI_PREFIXES) and re.search(r"\bffi\s*:", mtext):
                errors.append(f"{rel}: `ffi:` block forbidden outside quarantined leaf FFI packages")
            for dep in UNAUDITED_CRYPTO_DEPS:
                if dep in mtext:
                    errors.append(f"{rel}: direct unaudited Blood crypto/TLS dependency {dep} forbidden")
        elif rel.endswith(".blood") and p.name != "workspace.blood":
            src = (root / rel).read_text(encoding="utf-8", errors="ignore")
            if not rel.startswith(NATIVE_FFI_PREFIXES) and EXTERN_SERVICE_RE.search(src):
                errors.append(f"{rel}: `extern service` forbidden outside quarantined leaf FFI packages")
            if UNAUDITED_CRYPTO_RE.search(src):
                errors.append(f"{rel}: unaudited Blood crypto/TLS/BLAKE3 usage forbidden")


def check_ci_and_licenses(repo_files: list[str], errors: list[str], root: Path) -> None:
    for lic in ("LICENSE-MIT", "LICENSE-APACHE"):
        if not (root / lic).is_file():
            errors.append(f"{lic}: missing dual-license file")

    ws_text = (root / "workspace.blood").read_text(encoding="utf-8")
    m_ws = re.search(r'toolchain\s*:\s*"([^"]+)"', ws_text)
    if not m_ws:
        errors.append("workspace.blood: missing toolchain pin")

    wf_dir = root / ".github" / "workflows"
    if not (wf_dir / "ci.yml").is_file():
        errors.append(".github/workflows/ci.yml: missing CI workflow")
    for rel in repo_files:
        if not rel.endswith((".yml", ".yaml")):
            continue
        data, err = parse_yaml_data((root / rel).read_text(encoding="utf-8"))
        if err:
            errors.append(f"{rel}: invalid YAML: {err}")
            continue
        if rel.startswith(".github/workflows/"):
            if not isinstance(data, dict):
                errors.append(f"{rel}: workflow root must be a mapping")
                continue
            on_val = data.get("on", data.get(True, data.get("true")))
            on_keys = set(on_val.keys()) if isinstance(on_val, dict) else set()
            ok_dispatch = on_val in ("workflow_dispatch", ["workflow_dispatch"]) or on_keys == {"workflow_dispatch"}
            if rel == ".github/workflows/ci.yml":
                if not (ok_dispatch or ("workflow_dispatch" in on_keys and on_keys.issubset({"push", "pull_request", "workflow_dispatch"}))):
                    errors.append(f"{rel}: `on:` must allow only push/pull_request/workflow_dispatch")
                elif isinstance(on_val, dict):
                    bad = [t for t in ("push", "pull_request") if t in on_keys and (not isinstance(on_val.get(t), dict) or on_val[t].get("branches") != ["main"])]
                    if bad:
                        errors.append(f"{rel}: `{', '.join(bad)}` must be scoped to `branches: [main]`")
            elif not ok_dispatch:
                errors.append(f"{rel}: `on:` must remain strictly `workflow_dispatch` ONLY")
            ci_ver = (data.get("env") or {}).get("BLOOD_VERSION") if isinstance(data.get("env"), dict) else None
            if m_ws and (ci_ver is not None or rel in (".github/workflows/ci.yml", ".github/workflows/release.yml")) and ci_ver != m_ws.group(1):
                errors.append(f"{rel}: BLOOD_VERSION ({ci_ver}) != workspace.blood ({m_ws.group(1)})")


def check_stale_claims(repo_files: list[str], errors: list[str], root: Path) -> None:
    claims_path = root / "docs" / "stale-claims.txt"
    if not claims_path.is_file():
        errors.append("docs/stale-claims.txt: missing")
        return
    rules: list[tuple[str, re.Pattern[str] | None]] = []
    for raw in claims_path.read_text(encoding="utf-8").splitlines():
        entry = raw.strip()
        if not entry or entry.startswith("#"):
            continue
        rules.append((entry, re.compile(entry[3:]) if entry.startswith("re:") else None))
    for rel in repo_files:
        if rel == "docs/stale-claims.txt":
            continue
        if not (rel.endswith(".md") or rel.startswith((".github/", ".githooks/"))):
            continue
        for idx, line in enumerate((root / rel).read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            for label, rx in rules:
                if (rx.search(line) is not None) if rx is not None else (label in line):
                    errors.append(f"{rel}:{idx}: matches retired claim `{label}`")


def check_hygiene_and_sizes(repo_files: list[str], warnings: list[str], errors: list[str], root: Path) -> None:
    for rel in repo_files:
        p = root / rel
        raw = p.read_bytes()
        if b"\x00" in raw:
            continue
        text = raw.decode("utf-8", errors="ignore")
        is_hook = rel.startswith(".githooks/")
        if p.suffix in CODE_EXTS or is_hook:
            nlines = len(text.splitlines())
            if nlines > LINE_HARD_LIMIT:
                errors.append(f"{rel}: {nlines} lines exceeds {LINE_HARD_LIMIT}-line hard limit")
            elif nlines > LINE_SOFT_LIMIT:
                warnings.append(f"{rel}: {nlines} lines exceeds {LINE_SOFT_LIMIT}-line soft target")
        if (p.suffix in SPDX_EXTS or is_hook) and p.name not in ("workspace.blood", "package.blood"):
            if SPDX_TAG not in "\n".join(text.splitlines()[:3]):
                errors.append(f"{rel}: missing SPDX header `{SPDX_TAG}`")
        if EM_DASH in text:
            errors.append(f"{rel}: contains forbidden em dash (U+2014)")
        if any(pfx in text for pfx in HOME_PREFIXES):
            errors.append(f"{rel}: contains forbidden local home path prefix")
        if PRIVATE_KEY_RE.search(text):
            errors.append(f"{rel}: private key material detected")


def check_design_tokens(errors: list[str], root: Path) -> None:
    if (root / "DESIGN.md").is_file() and (root / "scripts" / "sync-design-tokens.py").is_file():
        res = subprocess.run([sys.executable, str(root / "scripts" / "sync-design-tokens.py"), "--check"], capture_output=True, text=True, check=False)
        if res.returncode != 0:
            lines = (res.stderr or res.stdout).strip().splitlines()
            errors.append(f"DESIGN.md token drift: {lines[0] if lines else 'token sync failed'}")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    repo_files = list_repo_files(errors, ROOT)
    check_vendor_and_binaries(repo_files, errors)
    links = check_markdown_links(repo_files, errors, ROOT)
    check_agents_budgets(repo_files, links, errors, ROOT)
    skill_count = check_roles_and_skills(repo_files, links, errors, ROOT)
    check_package_isolation(repo_files, errors, ROOT)
    check_ci_and_licenses(repo_files, errors, ROOT)
    check_stale_claims(repo_files, errors, ROOT)
    check_hygiene_and_sizes(repo_files, warnings, errors, ROOT)
    check_design_tokens(errors, ROOT)

    for w in warnings:
        print(f"[check-harness] warn: {w}")
    if errors:
        for e in errors:
            print(f"[check-harness] error: {e}", file=sys.stderr)
        return 1
    print(
        f"[check-harness] ok (0 vendor files, AGENTS.md budgets, {len(EXPECTED_ROLES)} zero-overlap roles, "
        f"100% file ownership, {skill_count} AAIF skills, FFI/VMM isolation, public CI + manual-only release.yml, "
        "dual MIT/Apache-2.0, <=650-line files, 0 em dashes, 0 home paths, 0 broken links)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
