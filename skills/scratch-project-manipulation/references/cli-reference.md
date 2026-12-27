# `sb3.py` CLI Reference & Declarative JSON Spec

Zero-dependency CLI entry point at `sb3.py`. Forces UTF-8 stdout/stderr automatically so Chinese sprite/variable names work cleanly on Windows PowerShell.

## Commands

### `inspect`
```bash
sb3 inspect project.sb3
sb3 inspect project.sb3 --json
```
Shows file size, ZIP entry order (`project.json first`), `meta`, `extensions`, visible monitors, and every target's position, costumes, sounds, variables, lists, broadcasts, script count, and block count.

### `decompile`
```bash
sb3 decompile project.sb3
sb3 decompile project.sb3 --sprite 小鸟 --ids   # alias: -s
```
Outputs indented `scratchblocks`-style pseudocode. `--ids` prints `# id=...` next to each block for surgical patching via `Target.insert_after`, `replace_input`, `set_field`, or `remove_block_subtree`.

### `diff`
```bash
sb3 diff before.sb3 after.sb3
```
Produces unified semantic diff of structure (extensions, costumes, sounds, vars, lists, broadcasts, visible monitors) and decompiled scripts.

### `validate`
```bash
sb3 validate project.sb3
sb3 validate project.sb3 --strict --json
```
Checks ZIP integrity, entry ordering, root schema, block graph (bidirectional `next`/`parent`, cycles, `topLevel`), input types (`SUBSTACK`/`CONDITION`), shadow menus, cross-references (vars/lists/broadcasts/procedures), extensions, asset MD5s, forbidden `assetUrl`, and monitors. With `--strict`, warnings also return exit code `1`.

### `lint`
```bash
sb3 lint project.sb3
sb3 lint project.sb3 --strict --json
sb3 lint project.sb3 --only dead-broadcast,warp-blocking-block
sb3 lint project.sb3 --ignore score-without-floor
```
Runs 12 pure-Python static gameplay/logic rules: `dead-broadcast`, `untriggered-broadcast`, `unused-sound`, `unused-variable`, `empty-c-block`, `broadcast-before-state`, `touching-while-hidden`, `gameover-visible-sprites`, `warp-blocking-block`, `unbounded-warp-loop`, `continuous-key-in-forever`, `score-without-floor`. With `--strict`, warnings and infos also return exit code `1`.

### `playtest`
```bash
sb3 playtest --setup                                 # One-time install of optional Node runtime
sb3 playtest game.sb3 --seconds 5 --screenshots out/ # Default 30fps headless smoke test
sb3 playtest game.sb3 --scenario scenario.json --json
```
Runs the `.sb3` headlessly inside official `scratch-vm@5.0.300` with a 2D software renderer (`@resvg/resvg-js` + `@napi-rs/canvas`), stub audio engine, and virtual 30fps clock. Scenario JSON supports actions: `green_flag`, `wait`, `key_down`, `key_up`, `key_tap`, `mouse_move`, `mouse_down`, `mouse_up`, `click`, `click_sprite`, `screenshot`, and `assert` (`var`+`op`+`value`, `backdrop`, `visible_sprites`, `sprite_hidden`, `sprite_visible`, `min_clones`, `sound_played`).

### `fix`
```bash
sb3 fix broken.sb3 -o fixed.sb3 --layout
sb3 fix broken.sb3              # in-place with timestamped backup
sb3 fix broken.sb3 --no-backup --keep-orphans
```
Repairs: `project.json` ZIP order, `assetUrl` stripping, `control_stop` boolean `hasnext` → string, `SUBSTACK`/`CONDITION` type `1`/`3` → `2`, missing `extensions`, dangling `next`/`parent`, `topLevel` mismatch, bidirectional parent pointers, dangling monitors, and orphan ZIP assets. Re-validates after saving.

### `new`
```bash
sb3 new game.sb3 --template flappy   # alias: -t
```
Built-in templates: `blank`, `catcher`, `flappy`, `whack`, `starfish`, `maze`, `snake`. Always passes `--strict` validation out of the box.

### `build`
```bash
sb3 build spec.json -o game.sb3
sb3 build spec.json -o game.sb3 --no-layout
```
Compiles a declarative JSON spec into a validated `.sb3`.

### `layout`
```bash
sb3 layout messy.sb3 -o tidy.sb3
sb3 layout messy.sb3                  # in-place with timestamped backup (saves with validate=False)
```
Re-arranges top-level scripts into non-overlapping columns without modifying logic.

### `assets`
```bash
sb3 assets presets
sb3 assets list project.sb3
sb3 assets search ./projects parrot
sb3 assets extract project.sb3 out_dir/
```
Available built-in presets:
- **Backdrops**: `blank`, `sky`, `night`, `underwater`, `grass`, `grid`, `space`, `gameover`
- **Sprites**: `circle`, `ball`, `rect`, `paddle`, `basket`, `button`, `pipe`, `star`, `starfish`, `apple`, `banana`, `bird`, `fish`, `shark`, `octopus`, `cat`, `mole`, `heart`, `coin`, `rocket`, `arrow`, `text_badge`
- **Sounds**: `pop`, `jump`, `coin`, `hit`, `gameover`, `win`, `laser`, `click`, `splash`, `meow`

---

## Declarative JSON Spec Format

```json
{
  "stage": {
    "backdrop": "underwater",
    "backdrops": [
      { "preset": "gameover", "name": "gameover", "label": "游戏结束", "subtitle": "点击绿旗重来" }
    ],
    "sounds": ["win"],
    "scripts": [
      [
        ["when_flag_clicked"],
        ["switch_backdrop", "underwater"],
        ["set_var", "得分", 0]
      ]
    ]
  },
  "variables": [
    { "name": "得分", "value": 0, "show": true, "mode": "default" }
  ],
  "lists": [
    { "name": "记录", "items": [], "show": false }
  ],
  "broadcasts": ["游戏结束"],
  "sprites": [
    {
      "name": "小鱼",
      "costume": "fish",
      "costume_color": "#38BDF8",
      "x": -100,
      "y": 0,
      "size": 80,
      "rotation_style": "left-right",
      "sounds": ["coin"],
      "scripts": [
        [
          ["define", "游动", ["速度"], true],
          ["move", { "arg": "速度" }],
          ["if_on_edge_bounce"]
        ],
        [
          ["when_flag_clicked"],
          ["forever", [
            ["call", "游动", 5],
            ["if_", ["key_pressed", "space"], [
              ["start_sound", "coin"],
              ["change_var", "得分", 1]
            ]]
          ]]
        ]
      ]
    }
  ]
}
```

### Expression Shortcuts inside JSON Specs
- Variable ref: `{"var": "得分"}` (add `"local": true` for sprite-local variable)
- List ref: `{"list": "背包"}` (add `"local": true` for sprite-local list)
- Custom block arg: `{"arg": "速度"}` or `{"arg": "加速", "bool": true}`
- Block/reporter call: `["op_name", arg1, arg2, ...]` matching any method on `B`
- Object call with kwargs: `{"op": "set_var", "args": ["得分", 10], "kwargs": {}}`
- Control bodies are nested arrays of statements:
  - `["forever", [stmt1, stmt2, ...]]`
  - `["repeat", 10, [stmt1, ...]]`
  - `["repeat_until", cond, [stmt1, ...]]`
  - `["if_", cond, [stmt1, ...]]`
  - `["if_else", cond, [then1, ...], [else1, ...]]`
  - `["define", "名称", ["参数1", ["布尔参数", "bool"]], warp_bool]`
- Body expressions accept a list of statements (`[["move", 10], ...]`), a single statement (`["move", 10]`), or a dict op (`{"op": "move", "args": [10]}`).
- Both `stage.scripts` and `sprites[].scripts` hoist `["define", ...]` / `{"op": "define", ...}` scripts before callers automatically.
- `stage` also supports `subtitle`; `sprites[]` also supports `direction`, `visible`, `draggable`, `rotation_style`, `costume_accent`, and `costume_size`; sprite-local `variables[]` / `lists[]` support full monitor fields (`show`, `mode`, `x`, `y`, `slider_min`, `slider_max`, `width`, `height`).
