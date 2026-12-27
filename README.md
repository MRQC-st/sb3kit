# sb3kit

**English** · [简体中文](README.zh-CN.md)

**Zero-dependency Scratch 3.0 (`.sb3`) CLI, Python DSL, decompiler, validator, auto-fixer, and AI Agent Skill.**

`sb3kit` lets AI coding agents (and humans) **create, inspect, decompile, diff, surgically patch, validate, and repair** Scratch 3.0 projects directly from the terminal — using only the Python standard library. No Rust compiler, no Node.js runtime, no MCP server setup, and no manual GUI block dragging required.

![sb3kit Snake running live in Scratch 3.32.1](examples/snake_preview.png)

*Playable Snake generated directly from `sb3 new snake.sb3 --template snake`, running live in Scratch 3.32.1.*

## Why `sb3kit`?

| Capability | Raw `project.json` editing | `goboscript` | `sb3kit` |
|------------|:---:|:---:|:---:|
| Zero external dependencies (Python stdlib only) | ✅ | ❌ (Rust) | ✅ |
| Create games from scratch (Templates / JSON Spec / DSL) | Painful | ✅ | ✅ |
| Decompile existing `.sb3` into readable pseudocode | ❌ | Lossy (`sb2gs`) | ✅ |
| Semantic `diff` between two `.sb3` versions | ❌ | ❌ | ✅ |
| Surgical patching of existing `.sb3` (keep original art/layout) | Error-prone | ❌ | ✅ |
| Procedural SVG costumes/backdrops & WAV sound synthesis | ❌ | ❌ | ✅ |
| 7-layer deep validation + safe auto-fixer | ❌ | Compile-time only | ✅ |
| Static gameplay linter (`sb3 lint`, 12 rules) | ❌ | ❌ | ✅ |
| Optional headless `scratch-vm` playtest + PNG screenshots (`sb3 playtest`) | ❌ | ❌ | ✅ |
| Ready-to-use AI Agent Skill (`SKILL.md`) | ❌ | ❌ | ✅ |

## Quick Start

### Option 1 — Install as `sb3` CLI (recommended)

```bash
pip install -e .
sb3 --help
```

### Option 2 — Zero-install straight from repo

```bash
python sb3.py --help
# or
python -m sb3kit --help
```

### Generate a playable game in one command

```bash
sb3 new snake.sb3 --template snake
sb3 validate snake.sb3 --strict
```

### Build from a declarative JSON spec

```bash
sb3 build examples/space_shooter_spec.json -o space_shooter.sb3
sb3 validate space_shooter.sb3 --strict
```

### Inspect, decompile, diff, and fix existing projects

```bash
sb3 inspect game.sb3                # Targets, monitor (x,y), sound rate & duration
sb3 decompile game.sb3 --ids        # Readable pseudocode with block IDs for patching
sb3 diff before.sb3 after.sb3       # Semantic diff (vars, sprites, assets, scripts)
sb3 validate game.sb3 --strict      # 7-layer integrity check
sb3 lint game.sb3 --strict          # 12 static gameplay/logic rules
sb3 playtest --setup                # One-time optional Node runtime setup
sb3 playtest game.sb3 --seconds 5 --screenshots out/
sb3 fix broken.sb3 -o fixed.sb3 --layout
sb3 assets search ./folder parrot   # Search reusable costumes/sounds across .sb3 files
```

## Built-in Playable Templates

| Template | Game | Highlights |
|----------|------|------------|
| `snake` | 贪吃蛇 (Snake) | 20px exact grid, direction buffering (Arrow + WASD), step-counter clone body, red & golden apples, 3-state restart, 5 synthesized WAV sounds |
| `flappy` | Flappy Bird | Ready / Playing / GameOver state machine, gravity jump, random pipe clones, high score |
| `catcher` | Fruit Catcher | Moving basket, falling fruit clones, speed ramp, lives & game-over sound |
| `whack` | Whack-a-Mole | 30s countdown timer, random mole clones, click-to-score difficulty curve |
| `starfish` | Catch Starfish | Underwater backdrop, arrow movement, starfish clones with anti-double-score respawn, patrolling shark |
| `maze` | Maze | 8×6 spanning-tree labyrinth (48 cells, dead ends), Arrow + WASD collision rollback, rotating goal star, clean win screen |
| `blank` | Starter | Clean sky stage + cat sprite starter |

![Snake game over screen in Scratch 3.32.1](examples/snake_gameover.png)

## Python DSL & Surgical Patching

```python
from sb3kit import ScratchProject, B

# Create a new project with synthesized art & audio
proj = ScratchProject.new(backdrop="underwater")
score = proj.add_var("score", 0, show=True)

fish = proj.add_sprite("Fish", x=-80, y=0, costume="fish", rotation_style="left-right")
fish.add_sound_preset("coin", "coin")
fish.add_script(
    B.when_flag_clicked(),
    B.forever(
        B.if_(B.key_pressed("right arrow"), B.change_x(6)),
        B.if_(B.key_pressed("left arrow"), B.change_x(-6)),
        B.if_on_edge_bounce(),
    ),
)
proj.save("ocean.sb3", validate=True, auto_layout=True)

# Or surgically patch an existing .sb3 without losing original assets
existing = ScratchProject.load("copy.sb3")
best = existing.add_var("best", 0, show=True)
stage_scripts = existing.stage.list_scripts()
existing.stage.append_to_script(
    stage_scripts[0]["id"],
    B.if_(B.gt(B.var("score"), best), B.set_var(best, B.var("score"))),
)
existing.save("patched.sb3", validate=True)
```

## AI Agent Skill Integration

This repository ships a ready-to-use Agent Skill under [`skills/scratch-project-manipulation/`](skills/scratch-project-manipulation/SKILL.md) (compatible with Claude Code, Codex, Gemini CLI, Antigravity, OpenClaw, and other `SKILL.md`-aware agents):

- Copy `skills/scratch-project-manipulation/` into your agent's skills directory (e.g. `~/.agents/skills/` or `<repo>/.claude/skills/`).
- Includes crisp CLI & DSL references, Scratch 3.0 block/input/shadow-menu specs, validation rules, and hard-won Scratch VM gotchas (broadcast state-update ordering, `wait_until` vs empty `repeat_until`, Windows IME polling, per-target asset rules).

## Architecture

```text
sb3kit/
├── __init__.py     # Public API exports
├── __main__.py     # `python -m sb3kit` entry point
├── schema.py       # Scratch 3.0 opcode metadata, 14 shadow-menu maps, extension prefixes
├── assets.py       # Pure-Python SVG presets, 22050Hz WAV synth, local .sb3 asset search/extract
├── builder.py      # Composable `B.*` AST builder, forward-call reconciler, JSON spec compiler
├── project.py      # ScratchProject / Target, surgical patching, auto-layout, atomic validated save
├── decompiler.py   # `inspect` (monitor coords, dir, audio duration), `decompile`, semantic `diff`
├── validator.py    # 7-layer validator + safe `fix_sb3` auto-repair
├── linter.py       # 12-rule pure-Python static gameplay/logic linter (`sb3 lint`)
├── playtest.py     # Optional headless `scratch-vm` playtester bridge (`sb3 playtest`)
├── vm_runner/      # Optional Node runner + software 2D SVG/PNG renderer
├── templates.py    # 7 playable built-in game templates
└── cli.py          # UTF-8-safe CLI dispatcher (`sb3`)
```

## What the 7-Layer Validator Checks

1. **ZIP integrity** — valid archive, `project.json` exists and is first entry, valid UTF-8 JSON.
2. **Root schema** — non-empty `targets` (detects Scratch 2.0 JSON wrapped in `.sb3`), `targets[0].isStage`, unique names, `meta.semver == "3.0.0"`, `>=1` costume per target, valid `rotationStyle`.
3. **Block graph** — bidirectional `next`/`parent`, input-child `parent`, `topLevel` consistency, `next` cycle detection (compatible with real `scratch.mit.edu` omitted `parent` on `procedures_prototype` and standalone array blocks).
4. **Inputs & control flow** — input types in `{1,2,3}`, non-empty `SUBSTACK`/`SUBSTACK2`/`CONDITION` type `2` (flags silent-fail type `1`, warns on Scratch Desktop 3.32.1 type `3`), inline tuple lengths (`11/12/13` 3-tuples), hex colors.
5. **Semantics & cross-refs** — variable/list/broadcast IDs, `control_stop.mutation.hasnext` string type, `procedures_definition`/`prototype`/`call` matching, extension declarations (`pen`, `music`, etc.), per-target costume/backdrop/sound names under `--strict`.
6. **Assets** — 32-char lowercase hex MD5 `assetId`, `md5ext` consistency, no forbidden `assetUrl`, real ZIP MD5 verification, orphan file detection.
7. **Monitors** — variable/list monitor ID checks (preserves built-in monitors like `sensing_timer`).

## Development & Tests

```bash
pip install -e ".[dev]"
python -m pytest tests/test_sb3kit.py -v
```

Optional regression sweep against your own local `.sb3` folder:

```bash
SB3KIT_CORPUS_DIR=/path/to/sb3-files python -m pytest tests/test_sb3kit.py -v
```

## License

[MIT](LICENSE)
