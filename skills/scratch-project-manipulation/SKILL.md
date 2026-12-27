---
name: scratch-project-manipulation
description: "Create, inspect, decompile, diff, patch, validate, or repair Scratch 3.0 (.sb3 / .sprite3 / project.json) projects from the terminal via sb3kit, including SVG costumes/backdrops and synthesized WAV sound effects."
---

# Scratch 3.0 Agent Workflow (`sb3kit`)

Use `sb3 <cmd>` (or `python sb3.py <cmd>` / `python -m sb3kit <cmd>`) and `from sb3kit import ScratchProject, B` instead of hand-editing raw `project.json`.

## Quick Decision Table

| Task | Preferred Command / API |
|------|-------------------------|
| Create a playable game immediately | `sb3 new out.sb3 --template snake\|flappy\|catcher\|whack\|starfish\|maze\|blank` |
| Build a custom game from JSON spec | `sb3 build spec.json -o out.sb3` |
| Build a complex custom game in Python | `from sb3kit import ScratchProject, B` → `p.save("out.sb3", validate=True, auto_layout=True)` |
| Inspect an existing `.sb3` overview | `sb3 inspect file.sb3` (add `--json` for structured output) |
| Read scripts as clean pseudocode | `sb3 decompile file.sb3 [--sprite NAME] [--ids]` |
| Compare two `.sb3` versions | `sb3 diff old.sb3 new.sb3` |
| Surgically patch an existing `.sb3` | `ScratchProject.load(path)` → `list_scripts` / `find_blocks` / `add_script` / `append_to_script` / `insert_after` / `replace_input` / `set_field` / `remove_script` / `remove_block_subtree` |
| Reuse costumes/sounds from local `.sb3` files | `sb3 assets search ./folder parrot` + `proj.copy_costume_from(...)` / `copy_sound_from(...)` |
| Generate procedural SVG/WAV assets | `target.add_costume_preset(...)`, `target.add_backdrop_preset(...)`, `target.add_sound_preset(...)` |
| Validate `.sb3` integrity | `sb3 validate file.sb3 --strict` |
| Static gameplay/logic lint (12 rules) | `sb3 lint file.sb3 --strict` |
| Headless `scratch-vm` playtest + PNG shots | `sb3 playtest file.sb3 --seconds 5 --screenshots out/` (first run `sb3 playtest --setup`) |
| Auto-repair a broken `.sb3` | `sb3 fix broken.sb3 -o fixed.sb3 --layout` |
| Tidy messy script positions | `sb3 layout in.sb3 -o out.sb3` |

## Standard Agent Loop

1. **Understand** (existing files): `sb3 inspect target.sb3` then `sb3 decompile target.sb3 --ids`. Copy existing `.sb3` files to a working path before editing; only modify originals in-place when explicitly asked.
2. **Build or Patch**: Use a template, declarative JSON spec, or `ScratchProject` + `B.*` DSL. Prefer presets or local asset reuse over raw inline SVG unless custom art is needed.
3. **Verify**:
   - **New / template / JSON spec builds**: run `sb3 validate out.sb3 --strict` and `sb3 lint out.sb3 --strict` (expect exit code `0`, `errors=0`, `warnings=0`).
   - **Runtime playtest (when optional VM runtime is installed)**: run `sb3 playtest out.sb3 --seconds 5 --screenshots shots/` (or pass `--scenario play.json`) and inspect screenshots/assertions.
   - **Patched existing `.sb3` files**: run `sb3 validate` before and after to confirm zero *new* errors or warnings (some community files contain pre-existing warnings).
   - Always `decompile` (and `diff` when patching) to audit the compiled logic.
4. **Fix** (if errors appear): Inspect the reported error line, patch the spec/script, or run `sb3 fix`.

## Key Gotchas

1. **`B.var(...)` in expressions**: In `B.join("Score:", B.var("score"))`, `B.gt(B.var("score"), 10)`, etc., a bare string `"score"` compiles as a literal string — wrap it in `B.var("score")` (or `{"var": "score"}` in JSON spec). Only the target slot of `set_var` / `change_var` / `show_var` / `hide_var` accepts a bare string. (Same for `B.list_val`.)
2. **Per-target assets**: Calling `B.start_sound("win")` on sprite `A` requires sound `"win"` on sprite `A`, not only on `Stage`.
3. **Variable scope precedence**: `VarRef` from `proj.add_var(...)` resolves Stage-first (global); `VarRef` from `sprite.add_var(...)` resolves local-first; bare string names check local first then Stage.
4. **Broadcast race condition**: Always update state variables (e.g. `set_var(state, 1)`) **before** calling `B.broadcast("start")`. Sprite receivers run concurrently in Scratch VM and may observe the stale state on frame 1 if the state change lives inside another receiver.
5. **Waiting in clones/loops**: Use `B.wait_until(cond)` instead of an empty `B.repeat_until(cond)` so Scratch GUI renders a clean flat block instead of an empty C-mouth.
6. **Input responsiveness (Windows IME)**: Pair `when_key_pressed` hats with a `key_pressed` polling `forever` loop and support arrow keys alongside WASD so Chinese/Japanese IMEs do not swallow direction inputs.
7. **Custom blocks**: `compile_spec` and `save()` auto-reconcile forward-referenced `B.call(...)` IDs, `%b` slots, and `warp` with matching `B.define(...)` prototypes on the same target.
8. **Windows PowerShell 5.1**: Avoid nested quotes inside `python -c "..."`; use `@' ... '@ | python -` or a temporary `.py` script file.

## References (load on demand)

| Need | File |
|------|------|
| All CLI subcommands, flags, and JSON spec format | [references/cli-reference.md](references/cli-reference.md) |
| Python DSL (`ScratchProject`, `Target`, `B.*`, patching, assets) | [references/dsl-api.md](references/dsl-api.md) |
| Raw `project.json` structure & Target fields | [references/project-json.md](references/project-json.md) |
| Block schema, input types, shadow menus, mutations, opcode list | [references/block-system.md](references/block-system.md) |
| Costumes, sounds, MD5 naming, `.sprite3` | [references/asset-management.md](references/asset-management.md) |
| Stage monitors (`default`, `large`, `slider`, `list`) | [references/monitor.md](references/monitor.md) |
| Validation checks, common errors, auto-fixer limits | [references/validation.md](references/validation.md) |
| Low-level safe Python patterns (without sb3kit) | [references/common-patterns.md](references/common-patterns.md) |
| Historical reverse-engineering example | [references/appendix.md](references/appendix.md) |
