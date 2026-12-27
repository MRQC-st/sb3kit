"""Optional headless Scratch VM (scratch-vm@5.x) playtester bridge."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_RUNNER_SRC_DIR = Path(__file__).resolve().parent / "vm_runner"
_RUNNER_FILES = ("package.json", "software-renderer.mjs", "runner.mjs")


@dataclass
class PlaytestReport:
    ok: bool
    file: str
    vm_version: str = "unknown"
    frames_run: int = 0
    sim_seconds: float = 0.0
    wall_ms: int = 0
    runtime_errors: list[str] = field(default_factory=list)
    backdrop: str = ""
    variables: dict[str, Any] = field(default_factory=dict)
    visible_sprites: list[str] = field(default_factory=list)
    sprites: dict[str, dict[str, Any]] = field(default_factory=dict)
    sounds_played: list[str] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    assertions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "file": self.file,
            "vm_version": self.vm_version,
            "frames_run": self.frames_run,
            "sim_seconds": self.sim_seconds,
            "wall_ms": self.wall_ms,
            "runtime_errors": self.runtime_errors,
            "backdrop": self.backdrop,
            "variables": self.variables,
            "visible_sprites": self.visible_sprites,
            "sprites": self.sprites,
            "sounds_played": self.sounds_played,
            "screenshots": self.screenshots,
            "assertions": self.assertions,
        }

    def format_text(self) -> str:
        status = "PASS" if self.ok else "FAIL"
        lines = [
            f"[{status}] {self.file} | scratch-vm={self.vm_version} frames={self.frames_run} "
            f"({self.sim_seconds:.2f}s sim, {self.wall_ms}ms wall)",
            f"  backdrop={self.backdrop!r} visible={self.visible_sprites}",
        ]
        if self.variables:
            lines.append(f"  vars={self.variables}")
        if self.sounds_played:
            lines.append(f"  sounds={self.sounds_played}")
        if self.screenshots:
            lines.append(f"  screenshots={len(self.screenshots)} ({', '.join(Path(s).name for s in self.screenshots)})")
        for a in self.assertions:
            tag = "OK  " if a.get("passed") else "FAIL"
            msg = f" ({a.get('message')})" if not a.get("passed") and a.get("message") else ""
            lines.append(f"  [{tag}] {a.get('label')}{msg}")
        for err in self.runtime_errors:
            lines.append(f"  ERROR: {err}")
        return "\n".join(lines)


def default_vm_dir() -> Path:
    env = os.environ.get("SB3KIT_VM_DIR")
    if env:
        return Path(env)
    return Path.home() / ".cache" / "sb3kit" / "vm-runner"


def is_vm_runner_installed(vm_dir: str | Path | None = None) -> bool:
    d = Path(vm_dir) if vm_dir else default_vm_dir()
    return (
        shutil.which("node") is not None
        and (d / "node_modules" / "scratch-vm").is_dir()
        and (d / "node_modules" / "@napi-rs" / "canvas").is_dir()
        and (d / "node_modules" / "@resvg" / "resvg-js").is_dir()
    )


def ensure_runner_files(vm_dir: str | Path | None = None) -> Path:
    d = Path(vm_dir) if vm_dir else default_vm_dir()
    d.mkdir(parents=True, exist_ok=True)
    for fname in _RUNNER_FILES:
        src = _RUNNER_SRC_DIR / fname
        dst = d / fname
        if not src.exists():
            raise FileNotFoundError(f"Bundled vm_runner file missing: {src}")
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            shutil.copy2(src, dst)
    return d


def setup_vm_runner(vm_dir: str | Path | None = None) -> Path:
    """Install optional Node dependencies (scratch-vm, @napi-rs/canvas, @resvg/resvg-js)."""
    if shutil.which("node") is None:
        raise RuntimeError("Node.js is required for `sb3 playtest --setup`. Install Node.js 18+ and retry.")
    npm_cmd = shutil.which("npm")
    if npm_cmd is None:
        raise RuntimeError("npm is required for `sb3 playtest --setup`. Install Node.js/npm and retry.")
    d = ensure_runner_files(vm_dir)
    proc = subprocess.run(
        [npm_cmd, "install", "--no-audit", "--no-fund"],
        cwd=str(d),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"npm install failed in {d}:\n{proc.stderr or proc.stdout}")
    return d


def playtest_sb3(
    sb3_path: str | Path,
    scenario: str | Path | dict[str, Any] | list[dict[str, Any]] | None = None,
    seconds: float = 3.0,
    screenshots_dir: str | Path | None = None,
    auto_setup: bool = False,
    vm_dir: str | Path | None = None,
    timeout: int = 120,
) -> PlaytestReport:
    """Run an .sb3 project headlessly in official scratch-vm at 30fps."""
    p = Path(sb3_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")

    d = Path(vm_dir) if vm_dir else default_vm_dir()
    if not is_vm_runner_installed(d):
        if auto_setup:
            setup_vm_runner(d)
        else:
            raise RuntimeError(
                f"Headless Scratch VM runtime is not installed at {d}. "
                "Run `sb3 playtest --setup` once to install optional Node deps (scratch-vm, @napi-rs/canvas, @resvg/resvg-js)."
            )
    ensure_runner_files(d)

    tmp_scenario: Path | None = None
    scenario_path: Path | None = None
    try:
        if isinstance(scenario, (dict, list)):
            fd, tmp_name = tempfile.mkstemp(prefix="sb3kit_scenario_", suffix=".json")
            os.close(fd)
            tmp_scenario = Path(tmp_name)
            tmp_scenario.write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
            scenario_path = tmp_scenario
        elif scenario is not None:
            scenario_path = Path(scenario).resolve()
            if not scenario_path.exists():
                raise FileNotFoundError(f"Scenario file not found: {scenario_path}")

        node_cmd = shutil.which("node") or "node"
        cmd = [node_cmd, str(d / "runner.mjs"), str(p), "--seconds", str(seconds)]
        if scenario_path is not None:
            cmd.extend(["--scenario", str(scenario_path)])
        if screenshots_dir is not None:
            cmd.extend(["--screenshots", str(Path(screenshots_dir).resolve())])

        proc = subprocess.run(
            cmd,
            cwd=str(d),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        raw = (proc.stdout or "").strip()
        if not raw:
            raise RuntimeError(f"VM runner produced no output (exit={proc.returncode}): {proc.stderr}")
        payload = raw
        for line in reversed(raw.splitlines()):
            if line.startswith("__SB3KIT_JSON__"):
                payload = line[len("__SB3KIT_JSON__"):]
                break
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"VM runner returned invalid JSON (exit={proc.returncode}): {raw[:400]}\n{proc.stderr}") from exc

        return PlaytestReport(
            ok=bool(data.get("ok", False)),
            file=str(data.get("file", p)),
            vm_version=str(data.get("vm_version", "unknown")),
            frames_run=int(data.get("frames_run", 0)),
            sim_seconds=float(data.get("sim_seconds", 0.0)),
            wall_ms=int(data.get("wall_ms", 0)),
            runtime_errors=list(data.get("runtime_errors", [])),
            backdrop=str(data.get("backdrop", "")),
            variables=dict(data.get("variables", {})),
            visible_sprites=list(data.get("visible_sprites", [])),
            sprites=dict(data.get("sprites", {})),
            sounds_played=list(data.get("sounds_played", [])),
            screenshots=list(data.get("screenshots", [])),
            assertions=list(data.get("assertions", [])),
        )
    finally:
        if tmp_scenario and tmp_scenario.exists():
            try:
                tmp_scenario.unlink()
            except OSError:
                pass
