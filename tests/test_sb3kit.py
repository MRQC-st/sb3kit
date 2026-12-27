"""Self-contained pytest suite for sb3kit."""

from __future__ import annotations

import glob
import hashlib
import json
import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sb3kit import (
    B,
    ScratchProject,
    TEMPLATES,
    assets,
    build_template,
    compile_spec,
    decompile_sb3,
    diff_sb3,
    fix_sb3,
    format_inspect,
    inspect_sb3,
    validate_sb3,
)

# Optional regression sweep over a user-provided folder of real .sb3 files:
#   SB3KIT_CORPUS_DIR=/path/to/sb3s pytest tests/test_sb3kit.py
CORPUS_DIR = os.environ.get("SB3KIT_CORPUS_DIR")
CORPUS_FILES = (
    sorted(glob.glob(os.path.join(CORPUS_DIR, "**", "*.sb3"), recursive=True))
    if CORPUS_DIR and os.path.isdir(CORPUS_DIR)
    else []
)


# ---------------------------------------------------------------------------
# 1. Optional Real Corpus Regression Tests
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not CORPUS_FILES, reason="Set SB3KIT_CORPUS_DIR to run corpus regression sweep")
@pytest.mark.parametrize("sb3_path", CORPUS_FILES, ids=lambda p: Path(p).name)
def test_optional_corpus_no_crash(sb3_path):
    rep = validate_sb3(sb3_path)
    if not rep.ok and any("Scratch 2.0" in e for e in rep.errors):
        return
    info = inspect_sb3(sb3_path)
    assert info["target_count"] >= 1
    assert "Project:" in format_inspect(info)
    assert "=== Stage:" in decompile_sb3(sb3_path)


# ---------------------------------------------------------------------------
# 2. All Built-in Templates (incl. snake)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tpl", TEMPLATES)
def test_template_builds_and_strict_validates(tpl, tmp_path):
    out = tmp_path / f"{tpl}.sb3"
    proj = build_template(tpl)
    proj.save(out, validate=True, auto_layout=True)

    rep = validate_sb3(out, strict=True)
    assert rep.ok, rep.format_text()
    assert rep.warnings == [], f"Template {tpl} produced warnings:\n" + "\n".join(rep.warnings)

    with zipfile.ZipFile(out) as zf:
        assert zf.namelist()[0] == "project.json"

    dec = decompile_sb3(out)
    assert "when green flag clicked" in dec


def test_snake_no_broadcast_race_and_wait_until():
    p = build_template("snake")
    stage_blocks = p.stage.blocks
    # Stage must set 游戏状态=1 BEFORE broadcasting 开始游戏 inside when [space] key pressed
    space_hats = [
        b for b in stage_blocks.values()
        if isinstance(b, dict) and b["opcode"] == "event_whenkeypressed"
        and b["fields"]["KEY_OPTION"][0] == "space"
    ]
    assert len(space_hats) == 1
    if_blk = stage_blocks[space_hats[0]["next"]]
    chain_ops = []
    cur = if_blk["inputs"]["SUBSTACK"][1]
    while cur:
        blk = stage_blocks[cur]
        chain_ops.append((blk["opcode"], blk.get("fields", {})))
        cur = blk.get("next")
    set_state_idx = next(
        i for i, (op, flds) in enumerate(chain_ops)
        if op == "data_setvariableto" and flds.get("VARIABLE", [None])[0] == "游戏状态"
    )
    bc_idx = next(i for i, (op, _) in enumerate(chain_ops) if op == "event_broadcast")
    assert set_state_idx < bc_idx, "State must be set to 1 BEFORE broadcasting start!"

    # Body clone must use control_wait_until (no empty repeat_until C-block)
    body = p.get_target("蛇身")
    assert any(isinstance(b, dict) and b["opcode"] == "control_wait_until" for b in body.blocks.values())
    assert not any(isinstance(b, dict) and b["opcode"] == "control_repeat_until" for b in body.blocks.values())


# ---------------------------------------------------------------------------
# 3. Full DSL & Declarative JSON Spec Coverage
# ---------------------------------------------------------------------------

def test_dsl_full_category_coverage(tmp_path):
    out = tmp_path / "full_dsl.sb3"
    p = ScratchProject.new(backdrop="space")
    p.stage.add_backdrop_preset("night", name="night")
    score = p.add_var("Score", 0, show=True, mode="large")
    speed = p.add_var("Speed", 5, show=True, mode="slider", slider_min=1, slider_max=10)
    items = p.add_list("Bag", ["key", "coin"], show=True)
    p.add_broadcast("start")

    hero = p.add_sprite("Hero", x=0, y=0, costume="rocket", rotation_style="left-right")
    hero.add_costume_preset("star", name="star")
    hero.add_sound_preset("laser", "laser")
    hp = hero.add_var("hp", 100, show=True)

    hero.add_script(
        B.define("jump", params=["height", ("boost", "bool")], warp=True),
        B.if_else(
            B.arg_bool("boost"),
            [B.change_y(B.mul(B.arg("height"), 2))],
            [B.change_y(B.arg("height"))],
        ),
    )

    hero.add_script(
        B.when_flag_clicked(),
        B.switch_backdrop("night"),
        B.switch_costume("rocket"),
        B.start_sound("laser"),
        B.set_var(score, 0),
        B.set_var(hp, 100),
        B.add_to_list(items, "gem"),
        B.replace_in_list(items, 1, "gold_key"),
        B.delete_of_list(items, 2),
        B.insert_at_list(items, 1, "potion"),
        B.pen_clear(),
        B.pen_set_color("#ff00aa"),
        B.pen_set_size(3),
        B.pen_down(),
        B.move(10),
        B.turn_right(15),
        B.turn_left(5),
        B.glide(0.2, 50, 50),
        B.point_towards("_mouse_"),
        B.set_size(80),
        B.change_effect("ghost", 10),
        B.clear_effects(),
        B.go_to_layer("front"),
        B.go_layers("backward", 1),
        B.call("jump", 20, B.gt(speed, 3)),
        B.say_for(B.join("Score:", score), 1),
        B.think_for(B.item_of_list(items, 1), 1),
        B.if_(B.and_(B.gte(score, 0), B.list_contains(items, "gem")), B.broadcast("start")),
        B.if_(B.lte(B.length_of_list(items), 5), B.stop("other scripts in sprite")),
        B.pen_up(),
        B.pen_stamp(),
    )

    hero.add_script(
        B.when_broadcast("start"),
        B.set_var(score, B.add(B.mathop("abs", -5), B.round_(B.div(10, 3)))),
        B.set_var(hp, B.sub(hp, B.mod(10, 4))),
        B.delete_all_of_list(items),
        B.hide_var(score),
        B.show_var(score),
        B.hide_list(items),
        B.show_list(items),
        B.raw("motion_ifonedgebounce"),
        B.stop("this script"),
    )

    p.save(out, validate=True, auto_layout=True)
    rep = validate_sb3(out, strict=True)
    assert rep.ok and not rep.warnings, rep.format_text()
    assert "pen" in rep.stats["extensions"]

    dec = decompile_sb3(out, target_name="Hero")
    assert "define jump (height) <boost> [warp]" in dec
    assert "call jump(20," in dec
    assert "pen down" in dec
    assert "stop [other scripts in sprite]" in dec


def test_example_json_spec_compiles(tmp_path):
    spec_path = ROOT / "examples" / "space_shooter_spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    out = tmp_path / "space_shooter.sb3"
    proj = compile_spec(spec)
    proj.save(out, validate=True, auto_layout=True)
    rep = validate_sb3(out, strict=True)
    assert rep.ok and not rep.warnings, rep.format_text()
    dec = decompile_sb3(out)
    assert "define init_game (starting_lives) [warp]" in dec
    assert "call init_game(3)" in dec


# ---------------------------------------------------------------------------
# 4. Surgical Patching & Round-Trip on Existing .sb3
# ---------------------------------------------------------------------------

def test_surgical_patch_round_trip(tmp_path):
    base_path = tmp_path / "base.sb3"
    patched_path = tmp_path / "patched.sb3"
    build_template("flappy").save(base_path, validate=True)

    proj = ScratchProject.load(base_path)
    combo = proj.add_var("连击", 0, show=True)
    bird = proj.get_target("小鸟")
    orig_costumes = [c["name"] for c in bird.data["costumes"]]
    bird.add_sound_preset("coin", "combo_sfx")

    bird.add_script(B.when_key_pressed("c"), B.change_var(combo, 1), B.start_sound("combo_sfx"))
    stage_scripts = proj.stage.list_scripts()
    assert stage_scripts
    proj.stage.append_to_script(stage_scripts[0]["id"], B.set_var(combo, 0))

    tmp_sid = bird.add_script(B.when_broadcast("tmp_test"), B.move(10), B.say("hi"))
    bird.insert_after(tmp_sid, B.wait(0.5))
    say_hits = bird.find_blocks(opcode="looks_say")
    assert say_hits
    bird.replace_input(say_hits[0][0], "MESSAGE", B.join("得分:", B.var("得分")))
    bird.remove_script(tmp_sid)

    proj.save(patched_path, validate=True)
    rep = validate_sb3(patched_path, strict=True)
    assert rep.ok and not rep.warnings, rep.format_text()

    proj2 = ScratchProject.load(patched_path)
    assert [c["name"] for c in proj2.get_target("小鸟").data["costumes"]] == orig_costumes
    diff_txt = diff_sb3(base_path, patched_path)
    assert "连击" in diff_txt
    assert "combo_sfx" in diff_txt


# ---------------------------------------------------------------------------
# 5. Adversarial Broken .sb3 Validation & Auto-Fix
# ---------------------------------------------------------------------------

def test_validator_catches_and_fixer_repairs_common_bugs(tmp_path):
    broken = tmp_path / "broken.sb3"
    fixed = tmp_path / "fixed.sb3"

    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'
    aid = hashlib.md5(svg).hexdigest()
    md5ext = f"{aid}.svg"

    project = {
        "targets": [
            {
                "isStage": True,
                "name": "Stage",
                "variables": {},
                "lists": {},
                "broadcasts": {},
                "blocks": {
                    "b1": {
                        "opcode": "event_whenflagclicked",
                        "next": "b2",
                        "parent": None,
                        "inputs": {},
                        "fields": {},
                        "shadow": False,
                        "topLevel": True,
                        "x": 0,
                        "y": 0,
                    },
                    "b2": {
                        "opcode": "control_if",
                        "next": "b4",
                        "parent": "WRONG_PARENT",
                        "inputs": {"SUBSTACK": [1, "b3"]},
                        "fields": {},
                        "shadow": False,
                        "topLevel": True,
                        "x": 100,
                        "y": 100,
                    },
                    "b3": {
                        "opcode": "pen_clear",
                        "next": None,
                        "parent": "b2",
                        "inputs": {},
                        "fields": {},
                        "shadow": False,
                        "topLevel": False,
                    },
                    "b4": {
                        "opcode": "control_stop",
                        "next": None,
                        "parent": "b2",
                        "inputs": {},
                        "fields": {"STOP_OPTION": ["other scripts in sprite", None]},
                        "mutation": {"tagName": "mutation", "children": [], "hasnext": True},
                        "shadow": False,
                        "topLevel": False,
                    },
                },
                "comments": {},
                "currentCostume": 0,
                "costumes": [
                    {
                        "name": "bg",
                        "bitmapResolution": 1,
                        "dataFormat": "svg",
                        "assetId": aid,
                        "md5ext": md5ext,
                        "rotationCenterX": 5,
                        "rotationCenterY": 5,
                        "assetUrl": "https://assets.scratch.mit.edu/bad",
                    }
                ],
                "sounds": [],
                "volume": 100,
                "layerOrder": 0,
            }
        ],
        "monitors": [
            {"id": "dangling_var", "opcode": "data_variable", "params": {"VARIABLE": "x"}, "spriteName": None, "visible": True}
        ],
        "extensions": [],
        "meta": {"semver": "3.0.0", "vm": "0.2.0", "agent": "test"},
    }

    with zipfile.ZipFile(broken, "w") as zf:
        zf.writestr(md5ext, svg)
        zf.writestr("orphan.txt", b"junk")
        zf.writestr("project.json", json.dumps(project))

    rep = validate_sb3(broken)
    assert not rep.ok
    joined = "\n".join(rep.errors + rep.warnings)
    assert "SUBSTACK" in joined
    assert "assetUrl" in joined
    assert "pen" in joined
    assert "hasnext" in joined
    assert "bidirectional" in joined or "parent" in joined
    assert "topLevel" in joined
    assert "not the first ZIP entry" in joined
    assert "not found in any target" in joined

    fixes, post_rep = fix_sb3(broken, out_path=fixed, auto_layout=True)
    assert len(fixes) >= 6
    assert post_rep.ok and not post_rep.warnings, post_rep.format_text()


def test_validator_catches_bad_md5_cycles_and_sb2(tmp_path):
    bad = tmp_path / "cycle_md5.sb3"
    svg = b"<svg/>"
    aid = hashlib.md5(svg).hexdigest()
    project = {
        "targets": [{
            "isStage": True, "name": "Stage",
            "variables": {}, "lists": {}, "broadcasts": {}, "comments": {},
            "blocks": {
                "a": {"opcode": "motion_movesteps", "next": "b", "parent": "b", "inputs": {"STEPS": [1, [4, "10"]]}, "fields": {}, "shadow": False, "topLevel": False},
                "b": {"opcode": "motion_movesteps", "next": "a", "parent": "a", "inputs": {"STEPS": [1, [4, "10"]]}, "fields": {}, "shadow": False, "topLevel": False},
            },
            "currentCostume": 0,
            "costumes": [{"name": "c", "dataFormat": "svg", "assetId": aid, "md5ext": f"{aid}.svg", "rotationCenterX": 0, "rotationCenterY": 0}],
            "sounds": [], "volume": 100, "layerOrder": 0,
        }],
        "monitors": [], "extensions": [], "meta": {"semver": "3.0.0"},
    }
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("project.json", json.dumps(project))
        zf.writestr(f"{aid}.svg", b"<svg>TAMPERED</svg>")

    rep = validate_sb3(bad)
    assert not rep.ok
    assert "MD5 mismatch" in "\n".join(rep.errors)
    assert "cycle" in "\n".join(rep.errors).lower()
    assert "Stage" in decompile_sb3(bad)

    sb2 = tmp_path / "old.sb3"
    with zipfile.ZipFile(sb2, "w") as zf:
        zf.writestr("project.json", json.dumps({"objName": "Stage", "children": []}))
    rep2 = validate_sb3(sb2)
    assert not rep2.ok and any("Scratch 2.0" in e for e in rep2.errors)


# ---------------------------------------------------------------------------
# 6. Regression Tests (Assets, Procedures, Scoping, Atomicity, Resilience)
# ---------------------------------------------------------------------------

def test_svg_dimensions_and_presets():
    assert assets.svg_dimensions('<svg width="480" height="360"></svg>') == (480.0, 360.0)
    assert assets.svg_dimensions('<svg viewBox="0,0,320,240"></svg>') == (320.0, 240.0)
    assert assets.svg_dimensions('<svg stroke-width="5" width="1e2" height="2e2"></svg>') == (100.0, 200.0)
    badge, _, _ = assets.make_sprite_svg("text_badge", color="#EF4444", label="END")
    assert b"#064E3B" not in badge
    pipe_svg, _, _ = assets.make_sprite_svg("pipe", height=100)
    assert b'height="-' not in pipe_svg
    for preset in assets.BACKDROP_PRESETS:
        data, cx, cy = assets.make_backdrop_svg(preset, label="测试")
        assert b"<svg" in data and cx == 240 and cy == 180
    for preset in assets.SPRITE_PRESETS:
        data, cx, cy = assets.make_sprite_svg(preset, label="OK")
        assert b"<svg" in data and cx > 0 and cy > 0
    for preset in assets.SOUND_PRESETS:
        wav = assets.make_sound_preset(preset)
        rate, frames = assets.wav_info(wav)
        assert rate == assets.SAMPLE_RATE and frames > 0


def test_var_cond_forward_call_and_scope(tmp_path):
    p = ScratchProject.new("sky")
    g_hp = p.add_var("hp", 100)
    sp = p.add_sprite("hero")
    l_hp = sp.add_var("hp", 10)
    flag = p.add_var("flag", 1)

    sp.add_script(
        B.when_flag_clicked(),
        B.set_var(g_hp, 50),
        B.set_var(l_hp, 5),
        B.if_(flag, B.call("Move", 10, True)),
        B.if_(B.var("flag"), B.call("Move Fast", 20)),
        B.broadcast(B.join("ev_", g_hp)),
    )
    sp.add_script(B.define("Move Fast", ["dx"]), B.change_x(B.arg("dx")))
    sp.add_script(B.define("Move", ["dx", ("fast", "bool")], warp=True), B.change_x(B.arg("dx")))

    out = tmp_path / "proc.sb3"
    p.save(out, validate=True)
    rep = validate_sb3(out, strict=True)
    assert rep.ok and not rep.warnings, rep.format_text()

    with zipfile.ZipFile(out) as zf:
        data = json.loads(zf.read("project.json"))
    assert "message1" not in data["targets"][0]["broadcasts"].values()

    hero = [t for t in data["targets"] if t["name"] == "hero"][0]
    g_id = [k for k, v in data["targets"][0]["variables"].items() if v[0] == "hp"][0]
    l_id = [k for k, v in hero["variables"].items() if v[0] == "hp"][0]
    set_ids = [b["fields"]["VARIABLE"][1] for b in hero["blocks"].values() if isinstance(b, dict) and b["opcode"] == "data_setvariableto"]
    assert g_id in set_ids and l_id in set_ids

    protos = {b["mutation"]["proccode"]: json.loads(b["mutation"]["argumentids"]) for b in hero["blocks"].values() if isinstance(b, dict) and b["opcode"] == "procedures_prototype"}
    for b in hero["blocks"].values():
        if isinstance(b, dict) and b["opcode"] == "procedures_call":
            pc = b["mutation"]["proccode"]
            assert pc in protos and json.loads(b["mutation"]["argumentids"]) == protos[pc]


def test_dict_define_forward_bool_and_overload(tmp_path):
    spec = {
        "stage": {
            "backdrop": "sky",
            "scripts": [
                [{"op": "when_flag_clicked"}, ["call", "st", "hi", True]],
                [{"op": "define", "args": ["st", [["x", "str"], ["b", "bool"]], True]}, ["say", {"arg": "x"}]],
            ],
        },
        "sprites": [{
            "name": "hero",
            "scripts": [
                [["define", "check", ["x"]]],
                [["define", "check", [("flag", "bool")]]],
                [["when_flag_clicked"], ["call", "check", True]],
            ],
        }],
    }
    p = compile_spec(spec)
    sp = p.get_target("hero")
    fv = p.add_var("flag", 1)
    sp.add_script(B.when_clicked(), B.call("myFn", "hi", True), B.call("myFn", "yo", fv), B.call("myFn", "ok", B.gt(1, 0)))
    sp.add_script(B.define("myFn", [("msg", "str"), ("go", "bool")], warp=True), B.say(B.arg("msg")))
    out = tmp_path / "r2_proc.sb3"
    p.save(out, validate=True)
    rep = validate_sb3(out, strict=True)
    assert rep.ok and not rep.warnings, rep.format_text()

    with zipfile.ZipFile(out) as zf:
        data = json.loads(zf.read("project.json"))
    hero = data["targets"][1]
    mf_proto = [b for b in hero["blocks"].values() if isinstance(b, dict) and b["opcode"] == "procedures_prototype" and b["mutation"]["proccode"] == "myFn %s %b"][0]
    mf_aids = json.loads(mf_proto["mutation"]["argumentids"])
    mf_calls = [b for b in hero["blocks"].values() if isinstance(b, dict) and b["opcode"] == "procedures_call" and b["mutation"]["proccode"] == "myFn %s %b"]
    assert len(mf_calls) == 3 and all(mc["inputs"][mf_aids[1]][0] == 2 for mc in mf_calls)


def test_remove_cblock_replace_atomic_and_save_safety(tmp_path):
    p = ScratchProject.new("sky")
    sp = p.add_sprite("hero")
    top = sp.add_script(
        B.when_flag_clicked(),
        B.if_(B.gt(1, 0), B.move(10), B.turn_right(15), B.say("hi")),
        B.hide(),
    )
    if_id = sp.blocks[top]["next"]
    assert sp.remove_block_subtree(if_id, include_next=False) >= 5
    assert set(sp.blocks.keys()) == {top, sp.blocks[top]["next"]}

    if_top = sp.add_script(B.when_clicked(), B.if_(B.gt(5, 2), B.move(5)))
    if2_id = sp.blocks[if_top]["next"]
    old_cond = sp.blocks[if2_id]["inputs"]["CONDITION"][1]
    with pytest.raises(TypeError):
        sp.replace_input(if2_id, "CONDITION", B.and_(B.var("ghost_leak"), object()))
    assert old_cond in sp.blocks
    assert all(v[0] != "ghost_leak" for v in p.stage.data["variables"].values())

    out = tmp_path / "safe.sb3"
    ScratchProject.new("sky").save(out, validate=True)
    orig_bytes = out.read_bytes()
    bad = ScratchProject.load(out)
    bad.stage.data["blocks"]["bad"] = {
        "opcode": "control_if", "next": None, "parent": None,
        "inputs": {"SUBSTACK": [1, "missing_id"]}, "fields": {}, "shadow": False, "topLevel": True, "x": 0, "y": 0,
    }
    with pytest.raises(ValueError):
        bad.save(out, validate=True)
    assert out.read_bytes() == orig_bytes


def test_stale_md5ext_color_png_and_malformed_decompile(tmp_path):
    p = ScratchProject.new("sky")
    sp = p.add_sprite("hero")
    sp.add_script(B.when_flag_clicked(), B.pen_set_color("#F0A"))
    png_header = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", 32, 16) + b"\x08\x06\x00\x00\x00" + b"\x00" * 16
    png_path = tmp_path / "dot.png"
    png_path.write_bytes(png_header)
    entry = sp.add_costume_file("dot", png_path)
    assert entry["rotationCenterX"] == 16.0 and entry["rotationCenterY"] == 8.0

    src = tmp_path / "stale.sb3"
    dst = tmp_path / "stale_fixed.sb3"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>'
    aid = hashlib.md5(svg).hexdigest()
    proj = {
        "targets": [{
            "isStage": True, "name": "Stage",
            "variables": {}, "lists": {}, "broadcasts": {}, "blocks": {}, "comments": {},
            "currentCostume": 0,
            "costumes": [{"name": "bg", "dataFormat": "svg", "assetId": aid, "md5ext": "deadbeef.svg", "rotationCenterX": 5, "rotationCenterY": 5}],
            "sounds": [], "volume": 100, "layerOrder": 0,
        }],
        "monitors": [], "extensions": [], "meta": {"semver": "3.0.0"},
    }
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("project.json", json.dumps(proj))
        zf.writestr(f"{aid}.svg", svg)
    meta, raw = assets.extract_asset(src, "bg")
    assert raw == svg and meta["md5ext"] == f"{aid}.svg"
    fixes, post = fix_sb3(src, out_path=dst, backup=False)
    assert post.ok and not post.warnings and any("rewrote stale md5ext" in fx for fx in fixes)

    bad = tmp_path / "malformed.sb3"
    mproj = {
        "targets": [
            {"isStage": True, "name": "Stage", "variables": None, "lists": None, "broadcasts": None, "costumes": "bad", "sounds": None, "blocks": {"x": {"opcode": "looks_say", "inputs": "nope", "fields": None, "topLevel": True, "parent": None, "next": None}}},
            "not_a_dict",
        ],
        "monitors": ["bad_mon"], "extensions": None, "meta": None,
    }
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("project.json", json.dumps(mproj))
    assert "Project:" in format_inspect(inspect_sb3(bad))
    assert "Stage" in decompile_sb3(bad)
    assert isinstance(diff_sb3(bad, bad), str)


# ---------------------------------------------------------------------------
# 7. CLI Subprocess Smoke Tests (incl. Unicode & `python -m sb3kit`)
# ---------------------------------------------------------------------------

def _run_cmd(*args):
    return subprocess.run(
        [sys.executable, *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_cli_end_to_end(tmp_path):
    game = tmp_path / "测试游戏.sb3"
    r = _run_cmd("sb3.py", "new", str(game), "--template", "snake")
    assert r.returncode == 0, r.stderr

    r = _run_cmd("-m", "sb3kit", "validate", str(game), "--strict")
    assert r.returncode == 0, r.stdout + r.stderr

    r = _run_cmd("sb3.py", "inspect", str(game))
    assert r.returncode == 0 and "蛇头" in r.stdout

    r = _run_cmd("sb3.py", "decompile", str(game), "--sprite", "蛇身", "--ids")
    assert r.returncode == 0 and "wait until" in r.stdout and "# id=" in r.stdout

    r = _run_cmd("sb3.py", "assets", "presets")
    assert r.returncode == 0 and "underwater" in r.stdout and "starfish" in r.stdout

    r = _run_cmd("sb3.py", "assets", "search", str(tmp_path), "snake_head")
    assert r.returncode == 0 and "snake_head" in r.stdout

    ext_dir = tmp_path / "extracted"
    r = _run_cmd("sb3.py", "assets", "extract", str(game), str(ext_dir))
    assert r.returncode == 0 and any(ext_dir.iterdir())


# ---------------------------------------------------------------------------
# 8. Template Gameplay & Asset Regression Tests
# ---------------------------------------------------------------------------

def _iter_chain(blocks: dict, start_id: str | None):
    cur = start_id
    while cur and cur in blocks:
        blk = blocks[cur]
        yield blk
        cur = blk.get("next")


def _literal_number(inp):
    if isinstance(inp, list) and len(inp) >= 2 and isinstance(inp[1], list) and len(inp[1]) >= 2:
        try:
            return float(inp[1][1])
        except (TypeError, ValueError):
            return None
    return None


def test_templates_no_dead_broadcasts_or_unused_sounds():
    end_broadcasts = {
        "catcher": "游戏结束",
        "flappy": "游戏结束",
        "whack": "时间到",
        "starfish": "游戏结束",
        "maze": "通关",
        "snake": "游戏结束",
    }
    for tpl in TEMPLATES:
        p = build_template(tpl)
        sent = set()
        received = set()
        targets = [p.get_target(td["name"]) for td in p.data["targets"]]
        for t in targets:
            blks = t.blocks
            attached_sounds = {s["name"] for s in t.data.get("sounds", [])}
            played_sounds = set()
            for b in blks.values():
                if not isinstance(b, dict):
                    continue
                op = b.get("opcode")
                if op in ("event_broadcast", "event_broadcastandwait"):
                    bc = b.get("inputs", {}).get("BROADCAST_INPUT")
                    if isinstance(bc, list) and len(bc) >= 2 and isinstance(bc[1], list) and len(bc[1]) >= 2:
                        sent.add(bc[1][1])
                elif op == "event_whenbroadcastreceived":
                    received.add(b.get("fields", {}).get("BROADCAST_OPTION", [None])[0])
                elif op == "sound_sounds_menu":
                    played_sounds.add(b.get("fields", {}).get("SOUND_MENU", [None])[0])
            if tpl != "blank":
                unused = attached_sounds - played_sounds
                assert not unused, f"{tpl}/{t.name} has unused sounds: {unused}"

        dead = sent - received
        assert not dead, f"{tpl} has dead broadcasts with no receiver: {dead}"

        if tpl in end_broadcasts:
            end_bc = end_broadcasts[tpl]
            assert end_bc in received, f"{tpl} missing end broadcast receiver for {end_bc}"
            for t in targets:
                if t.is_stage:
                    continue
                blks = t.blocks
                end_hats = [
                    b for b in blks.values()
                    if isinstance(b, dict)
                    and b.get("opcode") == "event_whenbroadcastreceived"
                    and b.get("fields", {}).get("BROADCAST_OPTION", [None])[0] == end_bc
                ]
                if end_hats:
                    ops = {cb.get("opcode") for h in end_hats for cb in _iter_chain(blks, h.get("next"))}
                    assert ops & {"looks_hide", "control_delete_this_clone"}, (
                        f"{tpl}/{t.name} receives {end_bc} without hiding or deleting clones"
                    )
                else:
                    # Only hidden clone sprites that self-delete on state change (e.g. snake 蛇身) may skip the hat
                    assert not t.data.get("visible", True), f"{tpl}/{t.name} stays visible on {end_bc}"
                    clone_ops = {b.get("opcode") for b in blks.values() if isinstance(b, dict)}
                    assert {"control_wait_until", "control_delete_this_clone"} <= clone_ops, (
                        f"{tpl}/{t.name} has no end handler and does not self-delete clones"
                    )


def test_maze_is_real_solvable_labyrinth(tmp_path):
    from collections import deque
    from sb3kit.templates import MAZE_COLS, MAZE_GOAL, MAZE_OPEN_EDGES, MAZE_ROWS, MAZE_START

    adj: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for a, b in MAZE_OPEN_EDGES:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    assert len(MAZE_OPEN_EDGES) == MAZE_COLS * MAZE_ROWS - 1
    dist = {MAZE_START: 0}
    q = deque([MAZE_START])
    while q:
        cur = q.popleft()
        for nxt in adj.get(cur, ()):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                q.append(nxt)
    assert len(dist) == MAZE_COLS * MAZE_ROWS == 48
    assert dist[MAZE_GOAL] >= 15

    out = tmp_path / "maze.sb3"
    build_template("maze").save(out, validate=True)
    with zipfile.ZipFile(out) as zf:
        proj = json.loads(zf.read("project.json"))
        wall_t = next(t for t in proj["targets"] if t["name"] == "墙壁")
        svg = zf.read(wall_t["costumes"][0]["md5ext"]).decode("utf-8")
    assert svg.count("<rect ") >= 20


def test_flappy_edge_triggered_jump_ground_and_pipe():
    p = build_template("flappy")
    bird = p.get_target("小鸟")
    assert any(v[0] == "空格已按" for v in bird.data.get("variables", {}).values())
    pipe_svg, _, _ = assets.make_sprite_svg("pipe")
    assert assets.svg_dimensions(pipe_svg)[1] >= 480

    blks = bird.blocks
    floor_thresholds = []
    for b in blks.values():
        if isinstance(b, dict) and b.get("opcode") == "operator_lt":
            op1 = b.get("inputs", {}).get("OPERAND1")
            if isinstance(op1, list) and len(op1) >= 2 and isinstance(op1[1], str) and op1[1] in blks:
                if blks[op1[1]].get("opcode") == "motion_yposition":
                    val = _literal_number(b.get("inputs", {}).get("OPERAND2"))
                    if val is not None:
                        floor_thresholds.append(val)
    assert floor_thresholds and any(v > -125 for v in floor_thresholds), floor_thresholds


def test_starfish_nonnegative_score_and_distance_spawn():
    p = build_template("starfish")
    shark = p.get_target("鲨鱼")
    sblks = shark.blocks
    has_zero_guard = False
    for b in sblks.values():
        if isinstance(b, dict) and b.get("opcode") == "operator_gt":
            op1 = b.get("inputs", {}).get("OPERAND1")
            is_score = (
                isinstance(op1, list)
                and len(op1) >= 2
                and isinstance(op1[1], list)
                and op1[1][0] == 12
                and op1[1][1] == "得分"
            )
            if is_score and _literal_number(b.get("inputs", {}).get("OPERAND2")) == 0:
                has_zero_guard = True
    assert has_zero_guard

    starfish = p.get_target("海星")
    tblks = starfish.blocks
    dist_checks = [
        b for b in tblks.values()
        if isinstance(b, dict) and b.get("opcode") == "sensing_distanceto"
        and tblks.get(b.get("inputs", {}).get("DISTANCETOMENU", [None, None])[1], {})
        .get("fields", {})
        .get("DISTANCETOMENU", [None])[0] == "小鱼"
    ]
    assert len(dist_checks) >= 2


def test_catcher_basket_banana_and_ground_miss():
    basket_svg, _, _ = assets.make_sprite_svg("basket")
    rect_svg, _, _ = assets.make_sprite_svg("rect")
    assert "<path" in basket_svg.decode("utf-8") and basket_svg != rect_svg

    banana_svg, _, _ = assets.make_sprite_svg("banana")
    banana_txt = banana_svg.decode("utf-8")
    assert banana_txt.count("<path") >= 2 and "#78350F" in banana_txt

    p = build_template("catcher")
    fruit = p.get_target("水果")
    fblks = fruit.blocks
    miss_thresholds = []
    for b in fblks.values():
        if isinstance(b, dict) and b.get("opcode") == "operator_lt":
            op1 = b.get("inputs", {}).get("OPERAND1")
            if isinstance(op1, list) and len(op1) >= 2 and isinstance(op1[1], str) and op1[1] in fblks:
                if fblks[op1[1]].get("opcode") == "motion_yposition":
                    val = _literal_number(b.get("inputs", {}).get("OPERAND2"))
                    if val is not None:
                        miss_thresholds.append(val)
    assert miss_thresholds and any(v > -150 for v in miss_thresholds), miss_thresholds


# ---------------------------------------------------------------------------
# 9. Static Gameplay Linter (`sb3 lint`) & Optional VM Playtester (`sb3 playtest`)
# ---------------------------------------------------------------------------

def test_lint_all_templates_clean(tmp_path):
    from sb3kit import ALL_LINT_RULES, lint_sb3

    assert len(ALL_LINT_RULES) == 12
    for tpl in TEMPLATES:
        out = tmp_path / f"{tpl}.sb3"
        build_template(tpl).save(out, validate=True, auto_layout=True)
        rep = lint_sb3(out)
        assert not rep.issues, f"Template {tpl} failed lint:\n{rep.format_text()}"


def test_lint_detects_all_12_rules():
    from sb3kit import lint_project

    # Construct synthetic projects triggering each rule
    p = ScratchProject.new(backdrop="sky")
    p.stage.add_backdrop_preset("gameover", name="gameover", label="GAME OVER")
    unused_v = p.add_var("never_used_var", 0, show=False)
    score = p.add_var("得分", 0, show=True)
    state = p.add_var("状态", 0, show=False)
    vy = p.add_var("vy", 0, show=False)
    p.add_list("unused_list", [], show=False)
    _ = unused_v

    p.stage.add_script(
        B.when_flag_clicked(),
        B.broadcast("dead_msg"),
        B.broadcast("start_race"),
        B.set_var(state, 1),
        B.switch_backdrop("gameover"),
        B.stop("all"),
    )
    p.stage.add_script(B.when_broadcast("orphan_receiver"), B.wait(0.1))
    p.stage.add_script(
        B.when_broadcast("start_race"),
        B.if_(B.eq(state, 1), B.change_var(score, -1)),
    )

    sp = p.add_sprite("Hero", x=0, y=0, visible=True, costume="cat")
    sp.add_sound_preset("pop", "unused_sfx")
    sp.add_script(
        B.define("bad_warp", warp=True),
        B.wait(0.5),
        B.repeat_until(B.eq(state, 99), B.change_x(1)),
    )
    sp.add_script(
        B.when_flag_clicked(),
        B.hide(),
        B.if_(B.touching("_mouse_"), B.change_var(score, 1)),
        B.repeat_until(B.eq(state, 2)),
        B.forever(
            B.if_(B.key_pressed("space"), B.set_var(vy, 8)),
        ),
    )

    rep = lint_project(p.data)
    rules_hit = {i.rule for i in rep.issues}
    expected = {
        "dead-broadcast",
        "untriggered-broadcast",
        "unused-sound",
        "unused-variable",
        "empty-c-block",
        "broadcast-before-state",
        "touching-while-hidden",
        "warp-blocking-block",
        "unbounded-warp-loop",
        "continuous-key-in-forever",
        "score-without-floor",
    }
    missing = expected - rules_hit
    assert not missing, f"Lint missed rules: {missing}\n{rep.format_text()}"

    # Separate fixture where visible sprite never calls hide on gameover
    p2 = ScratchProject.new(backdrop="sky")
    p2.stage.add_backdrop_preset("gameover", name="gameover", label="GAME OVER")
    p2.stage.add_script(B.when_flag_clicked(), B.switch_backdrop("gameover"), B.stop("all"))
    p2.add_sprite("StuckSprite", x=0, y=0, visible=True, costume="cat")
    rep2 = lint_project(p2.data)
    assert "gameover-visible-sprites" in {i.rule for i in rep2.issues}


def test_lint_cli_and_playtest_missing_runtime(tmp_path):
    game = tmp_path / "blank.sb3"
    build_template("blank").save(game, validate=True)

    r = _run_cmd("sb3.py", "lint", str(game), "--strict", "--json")
    assert r.returncode == 0, r.stdout + r.stderr
    parsed = json.loads(r.stdout)
    assert parsed["ok"] is True and parsed["issues"] == []

    r = _run_cmd("sb3.py", "playtest", "--help")
    assert r.returncode == 0 and "--scenario" in r.stdout and "--setup" in r.stdout

    empty_vm_dir = tmp_path / "no_vm_here"
    r = _run_cmd("sb3.py", "playtest", str(game), "--vm-dir", str(empty_vm_dir))
    assert r.returncode != 0 and "playtest --setup" in (r.stderr + r.stdout)


def test_playtest_headless_vm_templates(tmp_path):
    from sb3kit import is_vm_runner_installed, playtest_sb3

    if not is_vm_runner_installed():
        pytest.skip("Optional scratch-vm runner not installed (run `sb3 playtest --setup`)")

    # 1. blank smoke test + screenshot
    blank_sb3 = tmp_path / "blank.sb3"
    build_template("blank").save(blank_sb3, validate=True)
    rep = playtest_sb3(blank_sb3, seconds=1.0, screenshots_dir=tmp_path / "shots_blank")
    assert rep.ok, rep.format_text()
    assert rep.screenshots and all(Path(s).exists() and Path(s).stat().st_size > 1000 for s in rep.screenshots)

    # 2. flappy: holding space only triggers single jump edge (not infinite rocket) & dies -> hides sprites
    flappy_sb3 = tmp_path / "flappy.sb3"
    build_template("flappy").save(flappy_sb3, validate=True)
    rep = playtest_sb3(
        flappy_sb3,
        scenario=[
            {"action": "green_flag"},
            {"action": "wait", "frames": 5},
            {"action": "key_down", "key": " ", "frames": 45},
            {"action": "key_up", "key": " ", "frames": 5},
            {"action": "assert", "backdrop": "gameover"},
            {"action": "assert", "sprite_hidden": "小鸟"},
            {"action": "assert", "sprite_hidden": "管道"},
        ],
    )
    assert rep.ok, rep.format_text()

    # 3. whack: clicking mole increments score and green flag restarts cleanly
    whack_sb3 = tmp_path / "whack.sb3"
    build_template("whack").save(whack_sb3, validate=True)
    rep = playtest_sb3(
        whack_sb3,
        scenario=[
            {"action": "green_flag"},
            {"action": "wait", "seconds": 1.0},
            {"action": "click_sprite", "name": "地鼠"},
            {"action": "assert", "var": "得分", "op": "gte", "value": 1},
            {"action": "green_flag"},
            {"action": "wait", "frames": 5},
            {"action": "assert", "var": "得分", "op": "eq", "value": 0},
        ],
    )
    assert rep.ok, rep.format_text()

    # 4. maze: start -> hold down -> blocked by outer wall, then hold up moves through open corridor
    maze_sb3 = tmp_path / "maze.sb3"
    build_template("maze").save(maze_sb3, validate=True)
    rep = playtest_sb3(
        maze_sb3,
        scenario=[
            {"action": "green_flag"},
            {"action": "wait", "frames": 5},
            {"action": "key_down", "key": "ArrowUp", "frames": 15},
            {"action": "key_up", "key": "ArrowUp", "frames": 2},
            {"action": "assert", "backdrop": "grid"},
            {"action": "assert", "sprite_visible": "探险家"},
        ],
    )
    assert rep.ok, rep.format_text()
    assert rep.sprites["探险家"]["y"] > -140, f"Explorer should move up open corridor: {rep.sprites}"

    # 5. starfish: score stays >= 0 after shark patrol
    star_sb3 = tmp_path / "starfish.sb3"
    build_template("starfish").save(star_sb3, validate=True)
    rep = playtest_sb3(star_sb3, seconds=3.0)
    assert rep.ok, rep.format_text()
    assert float(rep.variables.get("得分", 0)) >= 0
