#!/usr/bin/env python3
"""One-command sync of submodule GPUI pins with the host workspace.

The host workspace (`Cargo.toml [workspace.dependencies]` plus its
`Cargo.lock`) is the single source of truth for the GPUI backend: the
`gpui-pre =x.y.z` snapshot, `gpui-fast x.y.z`, the Zed revision the snapshot
was cut from, and the `gpui-component` release the host builds against.
`script/check-submodule-pins.py` verifies the submodule satellites against
those pins; this script is its write counterpart and performs the sync.

Usage:
    python3 tools/sync-submodule-pins.py          # dry run (default): print
                                                  # every action, change nothing
    python3 tools/sync-submodule-pins.py --apply  # perform the sync, then
                                                  # re-verify from disk

Exit code is 0 when the tree is in sync (dry run included), 1 when actions
are pending or a step fails, so CI can run the dry run as a gate.

What the sync covers, in order:

  1. Manifest pins: every mismatch `check-submodule-pins.py` reports with an
     automatic fix (exact `gpui-pre` requirements, `gpui-fast` /
     `gpui-component` versions, Zed `rev`s).
  2. Example shells: each satellite example builds against the published
     GPUI Kit release whose pinned `gpui-pre` equals the host snapshot. The
     checker never looks at examples, yet a stale `gpui-kit = "0.8"`
     requirement breaks whole-workspace resolution, so the target
     (`^{host-kit-major}.{host-kit-minor}`) is enforced here.
  3. Feature parity the checker reports but refuses to fix: the
     `gpui_platform` backend list must equal the host's, and satellite
     `gpui-component` requirements must use the host's requirement string
     verbatim.
  4. Lockfiles: for every satellite, `cargo update -p <pkg> --precise <ver>`
     for each `gpui-pre*` / `gpui-fast*` family member whose locked version
     differs from the host lockfile. The family-wide pin-down (not just the
     top-level packages the checker watches) is what keeps a freshly
     published but broken family member (e.g. one calling nightly-only
     `str::trim_prefix`) out of the build.

What the sync never does:

  - It never touches any `[package] version`: satellite crates keep their
    own release cadence and stay at their current versions.
  - It never runs a git command: committing the result stays manual.
  - The dry run never writes and never runs cargo; it only reads.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
CHECKER = ROOT / "script" / "check-submodule-pins.py"

SATELLITES = [
    "crates/tray",
    "crates/autostart",
    "crates/global-hotkey",
    "crates/gpui-image",
    "crates/compograph",
]


def load_checker():
    """Import check-submodule-pins.py as a module without running it."""
    spec = importlib.util.spec_from_file_location("submodule_pins", CHECKER)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load checker module from {CHECKER}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["submodule_pins"] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class Action:
    """One sync step: human description plus the work to do."""

    scope: str
    detail: str
    kind: str = "manifest"
    apply: object = None


@dataclass
class Plan:
    actions: list = field(default_factory=list)

    def add(self, scope: str, detail: str, kind: str = "manifest", apply=None) -> None:
        self.actions.append(Action(scope, detail, kind, apply))

    def __bool__(self) -> bool:
        return bool(self.actions)


def read_text(path: Path) -> str:
    return path.read_text()


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    """Replace exactly one occurrence of `old` with `new` in `path`."""
    text = path.read_text()
    count = text.count(old)
    if count != 1:
        raise SystemExit(
            f"{path.relative_to(ROOT)}: expected one {label} {old!r}, found {count}; "
            f"edit it by hand"
        )
    path.write_text(text.replace(old, new, 1))


def host_kit_caret() -> str:
    """Caret requirement tracking the host gpui-kit release, e.g. "0.11"."""
    manifest = tomllib.loads((ROOT / "crates" / "kit" / "Cargo.toml").read_text())
    version = manifest["package"]["version"]
    major, minor, *_ = version.split(".")
    if major == "0":
        return f"{major}.{minor}"
    return major


def host_component_req() -> str:
    """The host's gpui-component requirement string, used verbatim."""
    manifest = tomllib.loads((ROOT / "Cargo.toml").read_text())
    return manifest["workspace"]["dependencies"]["gpui-component"]["version"]


def host_lock_family() -> dict:
    """Every gpui-pre* / gpui-fast* member locked by the host, by name."""
    return family_of(ROOT / "Cargo.lock")


def family_of(lockfile: Path) -> dict:
    """Locked versions of gpui-pre* / gpui-fast* family members."""
    versions: dict = {}
    current: str | None = None
    for line in lockfile.read_text().splitlines():
        name = re.match(r'name = "([^"]+)"', line.strip())
        if name is not None:
            current = name.group(1)
            continue
        if current is not None and re.fullmatch(r"gpui-(pre|fast)(-|$).*", current):
            literal = re.match(r'version = "([^"]+)"', line.strip())
            if literal is not None:
                versions[current] = literal.group(1)
                current = None
    return versions


def checker_manifest_actions(checker, pins) -> list:
    """Manifest actions derived from the checker's own mismatches.

    Lockfile and feature-parity mismatches are skipped here: the lock phase
    and the feature phase below own those with executable actions, so
    reporting them again would only duplicate the plan.
    """
    mismatches: list = []
    checker.check_tray(pins, mismatches)
    checker.check_upstream_flavors(pins, mismatches, "crates/autostart")
    checker.check_upstream_flavors(pins, mismatches, "crates/global-hotkey")
    checker.check_image(pins, mismatches)
    checker.check_compograph(pins, mismatches)
    actions = []
    for mismatch in mismatches:
        where = str(mismatch.where)
        if mismatch.fix is None and ("Cargo.lock" in where or "gpui_platform" in where):
            continue
        if mismatch.fix is None:
            actions.append(("manual", mismatch))
        else:
            actions.append(("auto", mismatch))
    return actions


def example_manifests() -> list:
    """Every satellite example manifest that names a gpui-kit dependency."""
    found = []
    for satellite in SATELLITES:
        for manifest in sorted((ROOT / satellite / "examples").glob("*/Cargo.toml")):
            try:
                data = tomllib.loads(manifest.read_text())
            except tomllib.TOMLDecodeError:
                continue
            deps = data.get("dependencies", {})
            if "gpui-kit" in deps:
                found.append(manifest)
    return found


def collect_plan(checker, pins) -> Plan:
    plan = Plan()

    # 1. Manifest pins the checker can fix.
    for kind, mismatch in checker_manifest_actions(checker, pins):
        where = mismatch.where
        if kind == "auto":
            _path, key, field_name, old, new, _scope = mismatch.fix
            plan.add(
                str(Path(where).relative_to(ROOT))
                if str(where).startswith(str(ROOT))
                else str(where),
                f"{mismatch.detail} -> rewrite to {new!r}",
                kind="manifest",
                apply=("checker", mismatch.fix),
            )
        else:
            plan.add(str(where), f"{mismatch.detail} (needs a manual edit)", kind="manual")

    # 2. Example shells track the published gpui-kit of the host snapshot.
    target = host_kit_caret()
    for manifest in example_manifests():
        for lineno, line in enumerate(manifest.read_text().splitlines(), start=1):
            if not re.match(r"\s*gpui-kit\s*=", line):
                continue
            version = re.search(r'version\s*=\s*"([^"]+)"', line)
            if version is None or version.group(1) == target:
                continue
            old, new = version.group(0), f'version = "{target}"'

            def make_apply(path=manifest, old=old, new=new):
                def run() -> None:
                    replace_once(path, old, new, "gpui-kit requirement")
                return run

            plan.add(
                f"{manifest.relative_to(ROOT)}:{lineno}",
                f"example gpui-kit requirement {old} tracks {new!r} "
                f"(published Kit of the host snapshot)",
                kind="examples",
                apply=make_apply(),
            )

    # 3a. compograph gpui_platform features equal the host's, in host order.
    # (The checker compares sorted sets; the sync converges to the host's
    # literal order so repeated runs reach a byte-stable fixed point.)
    compo = ROOT / "crates" / "compograph" / "Cargo.toml"
    wanted = list(pins.platform_features)
    block = re.search(
        r"gpui_platform\s*=\s*\{.*?features\s*=\s*\[(.*?)\]",
        compo.read_text(),
        re.DOTALL,
    )
    if block is not None:
        current = re.findall(r'"([^"]+)"', block.group(1))
        if current != wanted:
            wanted_text = ",\n    ".join(f'"{feature}"' for feature in wanted)

            def apply_features(block=block, wanted_text=wanted_text) -> None:
                text = compo.read_text()
                old_block = block.group(0)
                new_block = re.sub(
                    r"features\s*=\s*\[.*?\]",
                    f"features = [\n    {wanted_text},\n]",
                    old_block,
                    flags=re.DOTALL,
                )
                replace_once(compo, old_block, new_block, "gpui_platform features")

            plan.add(
                "crates/compograph/Cargo.toml [workspace.dependencies] gpui_platform",
                f"backend features {current} -> {wanted} (host set)",
                kind="features",
                apply=apply_features,
            )

    # 3b. compograph's gpui-component requirement uses the host string verbatim.
    # (The checker only covers gpui-image; compograph needs the same rule.)
    component_req = host_component_req()
    for satellite in ("crates/compograph",):
        manifest = ROOT / satellite / "Cargo.toml"
        for table_name, table in checker.all_dependency_tables(
            tomllib.loads(manifest.read_text())
        ):
            entry = table.get("gpui-component")
            if not isinstance(entry, dict) or "version" not in entry:
                continue
            if entry["version"] == component_req:
                continue
            old = f'version = "{entry["version"]}"'
            new = f'version = "{component_req}"'

            def make_component_apply(path=manifest, old=old, new=new):
                def run() -> None:
                    replace_once(path, old, new, "gpui-component requirement")
                return run

            plan.add(
                f"{manifest.relative_to(ROOT)} [{table_name}] gpui-component",
                f"requirement {entry['version']!r} -> {component_req!r} (host string)",
                kind="manifest",
                apply=make_component_apply(),
            )

    # 4. Lockfiles: every family member to the host-locked version.
    host_family = host_lock_family()
    for satellite in SATELLITES:
        lock = ROOT / satellite / "Cargo.lock"
        if not lock.is_file():
            plan.add(f"{satellite}/Cargo.lock", "missing lockfile (needs a manual edit)",
                     kind="manual")
            continue
        sat_family = family_of(lock)
        for name in sorted(host_family):
            if name not in sat_family or sat_family[name] == host_family[name]:
                continue

            def make_lock_apply(satellite=satellite, name=name,
                                version=host_family[name]):
                def run() -> None:
                    completed = subprocess.run(
                        ["cargo", "update", "-p", name, "--precise", version],
                        cwd=ROOT / satellite,
                        capture_output=True,
                        text=True,
                    )
                    if completed.returncode != 0:
                        raise SystemExit(
                            f"cargo update -p {name} --precise {version} "
                            f"in {satellite} failed:\n{completed.stderr}"
                        )
                return run

            plan.add(
                f"{satellite}/Cargo.lock {name}",
                f"locks {sat_family[name]!r} but the host locks "
                f"{host_family[name]!r}: "
                f"(cd {satellite} && cargo update -p {name} "
                f"--precise {host_family[name]})",
                kind="lock",
                apply=make_lock_apply(),
            )
    return plan


def print_plan(plan: Plan, pins) -> None:
    print(f"host gpui-pre snapshot : {pins.pre_req} (locked {pins.locked_pre})")
    print(f"host gpui-fast snapshot : {pins.fast_version} (locked {pins.locked_fast})")
    print(f"host gpui-component      : {host_component_req()}")
    print(f"host gpui-kit (examples) : ^{host_kit_caret()}")
    print()
    if not plan:
        print("every submodule pins the host GPUI backend; no sync actions")
        return
    for action in plan.actions:
        print(f"[{action.kind}] {action.scope}\n    {action.detail}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync submodule GPUI pins with the host.")
    parser.add_argument("--apply", action="store_true",
                        help="perform the sync, then re-verify (default is dry run)")
    args = parser.parse_args()

    checker = load_checker()
    pins = checker.read_host()
    plan = collect_plan(checker, pins)
    print_plan(plan, pins)
    if not plan:
        return 0
    if not args.apply:
        print(f"\ndry run: {len(plan.actions)} action(s) pending, nothing changed")
        return 1
    for action in plan.actions:
        if action.kind == "manual" or action.apply is None:
            print(f"::error {action.scope}: {action.detail}")
            return 1
        if isinstance(action.apply, tuple):
            _kind, fix = action.apply
            if not checker.apply_fix(fix):
                return 1
        else:
            action.apply()
    replan = collect_plan(checker, pins)
    if replan:
        print("\nsync applied but actions remain:")
        print_plan(replan, pins)
        return 1
    print("\nsync applied; every submodule pins the host GPUI backend")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
