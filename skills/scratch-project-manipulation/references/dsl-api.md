# Python DSL & Surgical Patching API (`sb3kit`)

```python
import sys
from sb3kit import ScratchProject, B, assets, compile_spec, validate_sb3, fix_sb3
```

## `ScratchProject`

- `ScratchProject.new(backdrop="sky", backdrop_color=None, backdrop_accent=None, backdrop_label="", backdrop_subtitle="", backdrop_name=None)`
- `ScratchProject.load(path)` — loads existing `.sb3`, preserving all untouched assets/blocks/comments/monitors.
- `compile_spec(spec: dict) -> ScratchProject` — compiles a declarative JSON spec dict (see [cli-reference.md](cli-reference.md)).
- `proj.stage` → `Target` for Stage (`targets[0]`)
- `proj.sprites` → `list[Target]`
- `proj.get_target(name)` → `Target`
- `proj.add_sprite(name, x=0, y=0, size=100, direction=90, visible=True, rotation_style="all around", draggable=False, costume=None, costume_color=None, costume_accent=None, costume_label="", costume_size=64)` → `Target` (auto-attaches valid SVG costume)
- `proj.remove_sprite(name)` — removes sprite, its monitors, and re-normalizes `layerOrder`
- `proj.add_var(name, value=0, show=False, mode="default", x=None, y=None, slider_min=0, slider_max=100)` → `VarRef(name, local=False)` (global Stage variable, idempotent; auto-stacks visible monitors neatly below any pre-existing monitors)
- `proj.add_list(name, items=None, show=False, x=None, y=None, width=120, height=200)` → `ListRef(name, local=False)` (auto-stacks visible list monitors without overlap)
- `proj.add_broadcast(name)` → `(name, broadcast_id)` (idempotent)
- `proj.copy_costume_from(other_sb3, target_name, asset_name, to_target, new_name=None)` (appends costume, strips `assetUrl`, recomputes MD5; does not auto-switch `currentCostume`)
- `proj.copy_sound_from(other_sb3, target_name, asset_name, to_target, new_name=None)`
- `proj.sync_extensions()` — auto-adds `pen`, `music`, etc. when matching opcodes exist
- `proj.prune_unused_assets()`
- `proj.auto_layout()`
- `proj.save(path, backup=False, validate=True, auto_layout=False)` — reconciles procedures, writes to temp file, validates temp file **before** replacing `path`, strips `assetUrl`, puts `project.json` first in ZIP, UTF-8

## `Target` (Stage or Sprite)

### Variables, Lists & Assets
- `t.add_var(name, value=0, show=False, mode="default", x=None, y=None, slider_min=0, slider_max=100)` → `VarRef` (`local=True` on Sprite, `local=False` on Stage)
- `t.add_list(name, items=None, show=False, x=None, y=None, width=120, height=200)` → `ListRef`
- `t.add_costume_svg(name, svg_data, center_x=None, center_y=None)` (`svg_data`: `bytes | str`)
- `t.add_costume_preset(preset, name=None, **kwargs)` — kwargs: `color`, `accent`, `size`, `width`, `height`, `label`
  - `text_badge` and `button` auto-derive a darker border stroke from `color` when `accent` is omitted.
- `t.add_backdrop_preset(preset, name=None, **kwargs)` — kwargs: `color`, `accent`, `label`, `subtitle` (used by `gameover` and optional top text)
- `t.add_costume_file(name, filepath, center_x=None, center_y=None, bitmap_resolution=None)` (auto-centers SVG and PNG via IHDR)
- `t.add_sound_wav(name, wav_bytes)` — auto-computes `rate`, `sampleCount`, `assetId`, and `md5ext`
- `t.add_sound_preset(preset, name=None)`
- `t.add_sound_file(name, filepath)` (WAV parses RIFF header; non-WAV sets safe `rate=44100, sampleCount=0`)

### Authoring Scripts
- `t.add_script(*nodes, x=None, y=None)` → returns first block ID. Auto-places at non-overlapping `(x, y)` and syncs extensions.

### Surgical Patching on Existing `.sb3`
- `t.list_scripts()` → `[{"id", "opcode", "summary", "chain_length", "x", "y"}, ...]`
- `t.find_blocks(opcode=None, field_name=None, field_value=None)` → `[(block_id, block_dict), ...]`
- `t.append_to_script(top_block_id, *nodes)` → appends compiled blocks to tail
- `t.insert_after(block_id, *nodes)` → splices compiled blocks right after `block_id`
- `t.replace_input(block_id, input_name, new_value)` → compiles `new_value` safely **before** removing old children; handles `SUBSTACK`/`SUBSTACK2`, `CONDITION`, `operator_and`/`or`/`not`, and `%b` `procedures_call` slots automatically
  - Example (replace a C-block body): `target.replace_input(if_id, "SUBSTACK", [B.move(5), B.turn_right(15)])`
- `t.set_field(block_id, field_name, value)` → updates field or un-obscured shadow menu; raises `ValueError` if a shadow menu is obscured by a reporter (use `replace_input()` instead); unwraps `VarRef`/`ListRef` cleanly
- `t.remove_script(top_block_id)` → deletes top-level script and all owned children
- `t.remove_block_subtree(block_id, include_next=False)` → deletes single block (+ all owned `inputs`/`SUBSTACK`/`shadow` descendants) and splices `parent → next`

## Builder Namespace `B`

> **Binary vs variadic**: `B.if_(cond, *body)`, `B.forever(*body)`, `B.repeat(n, *body)`, `B.repeat_until(cond, *body)` accept variadic statements. `B.if_else(cond, then_body, else_body)` accepts a list of statements **or** a single `BlockNode`. `B.and_(a, b)` / `B.or_(a, b)` / `B.add(a, b)` / `B.join(a, b)` are **binary** (nest them for 3+ operands).

- **Events**: `when_flag_clicked()`, `when_key_pressed(key)`, `when_clicked()`, `when_stage_clicked()`, `when_backdrop_switches(bd)`, `when_greater_than(menu, val)`, `when_broadcast(msg)`, `broadcast(msg)`, `broadcast_and_wait(msg)`
- **Control**: `wait(secs)`, `repeat(times, *body)`, `forever(*body)`, `if_(cond, *body)`, `if_else(cond, then_body, else_body)`, `wait_until(cond)`, `repeat_until(cond, *body)`, `stop("all"|"this script"|"other scripts in sprite"|"other scripts in stage")`, `when_clone_starts()`, `create_clone(target="_myself_")`, `delete_clone()`
- **Motion**: `move(n)`, `turn_right(deg)`, `turn_left(deg)`, `go_to_target(target)`, `go_to(x, y)`, `glide_to(secs, target)`, `glide(secs, x, y)`, `point_in_dir(deg)`, `point_towards(target)`, `change_x(dx)`, `set_x(x)`, `change_y(dy)`, `set_y(y)`, `if_on_edge_bounce()`, `set_rotation_style(style)`, `x_pos()`, `y_pos()`, `direction()`
- **Looks**: `say_for(msg, secs)`, `say(msg)`, `think_for(msg, secs)`, `think(msg)`, `switch_costume(name)`, `next_costume()`, `switch_backdrop(name)`, `switch_backdrop_and_wait(name)`, `next_backdrop()`, `change_size(d)`, `set_size(pct)`, `change_effect(effect, d)`, `set_effect(effect, val)`, `clear_effects()`, `show()`, `hide()`, `go_to_layer("front"|"back")`, `go_layers("forward"|"backward", n)`, `costume_num()`, `costume_name()`, `backdrop_num()`, `backdrop_name()`, `size()`
- **Sound**: `play_sound_until_done(name)`, `start_sound(name)`, `stop_all_sounds()`, `change_sound_effect(effect, val)`, `set_sound_effect(effect, val)`, `clear_sound_effects()`, `change_volume(d)`, `set_volume(vol)`, `volume()`
- **Sensing**: `touching(target)`, `touching_color(hex)`, `color_is_touching_color(c1, c2)`, `distance_to(target)`, `ask(q)`, `answer()`, `key_pressed(key)`, `mouse_down()`, `mouse_x()`, `mouse_y()`, `set_drag_mode(mode)`, `loudness()`, `timer()`, `reset_timer()`, `of(prop, target)`, `current(menu)`, `days_since_2000()`, `username()`
  - Common key names: `"space"`, `"up arrow"`, `"down arrow"`, `"left arrow"`, `"right arrow"`, `"any"`, `"a"`–`"z"`, `"0"`–`"9"`.
- **Operators**: `add(a, b)`, `sub(a, b)`, `mul(a, b)`, `div(a, b)`, `random(a, b)`, `gt(a, b)`, `lt(a, b)`, `eq(a, b)`, `gte(a, b)`, `lte(a, b)`, `neq(a, b)`, `and_(a, b)`, `or_(a, b)`, `not_(a)`, `join(a, b)`, `letter_of(i, s)`, `length(s)`, `contains(s, sub)`, `mod(a, b)`, `round_(a)`, `mathop(op, x)`
  - Valid `mathop` ops: `"abs"`, `"floor"`, `"ceiling"`, `"sqrt"`, `"sin"`, `"cos"`, `"tan"`, `"asin"`, `"acos"`, `"atan"`, `"ln"`, `"log"`, `"e ^"`, `"10 ^"`. (No `min`/`max`/`clamp` — compose with `if_else` or `lt`/`gt`.)
- **Data**: `var(ref, local=None)`, `set_var(ref, val)`, `change_var(ref, d)`, `show_var(ref)`, `hide_var(ref)`, `list_val(ref, local=None)`, `add_to_list(ref, item)`, `delete_of_list(ref, i)`, `delete_all_of_list(ref)`, `insert_at_list(ref, i, item)`, `replace_in_list(ref, i, item)`, `item_of_list(ref, i)`, `item_num_in_list(ref, item)`, `length_of_list(ref)`, `list_contains(ref, item)`, `show_list(ref)`, `hide_list(ref)`
  - Passing a `VarRef` (from `add_var` or `B.var(...)`) inside any value/reporter/condition slot resolves to that variable (`CONDITION` uses canonical type `2` automatically). Bare strings inside expression slots compile as literal text!
- **Custom Blocks**: `define(name, params=None, warp=False)` (param `"x"` = `%s`, `("flag", "bool")` or `"?flag"` = `%b`; must be the first top-level block of a script), `call(name, *args, param_types=None, warp=False)` (accepts Python `bool` on `%b` slots; forward calls are reconciled automatically on `save()`/`compile_spec()`), `arg(name)`, `arg_bool(name)`
- **Pen** (auto-adds `"pen"` extension): `pen_clear()`, `pen_stamp()`, `pen_down()`, `pen_up()`, `pen_set_color(hex)`, `pen_change_param(param, val)`, `pen_set_param(param, val)`, `pen_change_size(d)`, `pen_set_size(sz)`
- **Escape Hatch**: `raw(opcode, inputs=None, fields=None, mutation=None, is_reporter=False)`

## Procedural Audio Helpers (`sb3kit.assets`)
- `assets.synth_tone(freq_start, freq_end=None, duration=0.15, waveform="sine"|"square"|"triangle"|"noise", volume=0.45, sample_rate=22050)` → `wav_bytes`
- `assets.synth_melody([(freq_hz, dur_sec), ...], waveform="sine"|"square"|"triangle"|"noise", volume=0.4, sample_rate=22050)` → `wav_bytes` (`freq=0` for rests)
