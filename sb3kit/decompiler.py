"""Human- and agent-readable Scratch 3.0 inspector, decompiler, and semantic differ."""

from __future__ import annotations

import difflib
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from . import schema


# ---------------------------------------------------------------------------
# Inspect
# ---------------------------------------------------------------------------

def inspect_sb3(path: str | Path) -> dict[str, Any]:
    """Return structured metadata summary of an .sb3 file."""
    p = Path(path)
    with zipfile.ZipFile(p, "r") as zf:
        names = zf.namelist()
        project = json.loads(zf.read("project.json").decode("utf-8"))
        file_sizes = {zi.filename: zi.file_size for zi in zf.infolist()}

    targets_info: list[dict[str, Any]] = []
    for t in (project.get("targets") if isinstance(project.get("targets"), list) else []):
        if not isinstance(t, dict):
            continue
        blocks = t.get("blocks") if isinstance(t.get("blocks"), dict) else {}
        top_scripts = sum(
            1 for b in blocks.values()
            if isinstance(b, dict) and b.get("topLevel")
        )
        array_blocks = sum(1 for b in blocks.values() if isinstance(b, list))
        costumes = t.get("costumes") if isinstance(t.get("costumes"), list) else []
        sounds = t.get("sounds") if isinstance(t.get("sounds"), list) else []
        vars_d = t.get("variables") if isinstance(t.get("variables"), dict) else {}
        lists_d = t.get("lists") if isinstance(t.get("lists"), dict) else {}
        bcs_d = t.get("broadcasts") if isinstance(t.get("broadcasts"), dict) else {}
        targets_info.append({
            "name": t.get("name", ""),
            "isStage": bool(t.get("isStage", False)),
            "x": t.get("x", 0),
            "y": t.get("y", 0),
            "size": t.get("size", 100),
            "direction": t.get("direction", 90),
            "visible": t.get("visible", True),
            "costumes": [c.get("name", "") for c in costumes if isinstance(c, dict)],
            "sounds": [
                {
                    "name": s.get("name", ""),
                    "rate": s.get("rate"),
                    "sampleCount": s.get("sampleCount"),
                    "duration_s": (
                        round(s["sampleCount"] / s["rate"], 3)
                        if isinstance(s.get("rate"), (int, float)) and s["rate"] > 0 and isinstance(s.get("sampleCount"), (int, float))
                        else None
                    ),
                }
                for s in sounds
                if isinstance(s, dict)
            ],
            "variables": [
                {"name": v[0], "value": v[1]}
                for v in vars_d.values()
                if isinstance(v, list) and len(v) >= 2
            ],
            "lists": [
                {"name": lv[0], "length": len(lv[1]) if isinstance(lv[1], list) else 0}
                for lv in lists_d.values()
                if isinstance(lv, list) and len(lv) >= 2
            ],
            "broadcasts": list(bcs_d.values()),
            "block_count": len(blocks),
            "script_count": top_scripts,
            "array_blocks": array_blocks,
        })

    monitors = [
        {
            "opcode": m.get("opcode", ""),
            "params": m.get("params", {}),
            "spriteName": m.get("spriteName"),
            "mode": m.get("mode", ""),
            "visible": m.get("visible", False),
            "x": m.get("x", 0),
            "y": m.get("y", 0),
        }
        for m in project.get("monitors", [])
        if isinstance(m, dict)
    ]

    return {
        "file": str(p),
        "zip_size_bytes": p.stat().st_size,
        "zip_entries": len(names),
        "project_json_first": bool(names and names[0] == "project.json"),
        "meta": project.get("meta", {}),
        "extensions": project.get("extensions", []),
        "target_count": len(targets_info),
        "monitors_count": len(monitors),
        "visible_monitors": [m for m in monitors if m["visible"]],
        "targets": targets_info,
        "total_asset_bytes": sum(sz for fn, sz in file_sizes.items() if fn != "project.json"),
    }


def format_inspect(info: dict[str, Any]) -> str:
    meta = info.get("meta") if isinstance(info.get("meta"), dict) else {}
    lines = [
        f"Project: {info['file']}",
        f"Size: {info['zip_size_bytes']:,} bytes | ZIP entries: {info['zip_entries']} | project.json first: {info['project_json_first']}",
        f"Meta: semver={meta.get('semver')} vm={meta.get('vm')} | Extensions: {info['extensions'] or '[]'}",
        f"Targets ({info['target_count']}): | Monitors: {info['monitors_count']} (visible: {len(info['visible_monitors'])})",
    ]
    for m in info["visible_monitors"]:
        scope = m["spriteName"] or "Stage"
        lines.append(
            f"  [monitor] {scope}: {m['opcode']} {m['params']} mode={m['mode']} pos=({m.get('x', 0)}, {m.get('y', 0)})"
        )
    lines.append("")
    for t in info["targets"]:
        kind = "Stage" if t["isStage"] else "Sprite"
        pos = "" if t["isStage"] else f" pos=({t['x']}, {t['y']}) size={t['size']} dir={t['direction']} visible={t['visible']}"
        lines.append(f"[{kind}] {t['name']}{pos} | scripts={t['script_count']} blocks={t['block_count']}")
        lines.append(f"  costumes: {t['costumes']}")
        if t["sounds"]:
            s_parts = []
            for s in t["sounds"]:
                if isinstance(s, dict):
                    dur = f"{s['duration_s']:.2f}s" if s.get("duration_s") is not None else "?"
                    s_parts.append(f"{s['name']}({s.get('rate', '?')}Hz,{dur})")
                else:
                    s_parts.append(str(s))
            lines.append(f"  sounds:   {', '.join(s_parts)}")
        if t["variables"]:
            vs = ", ".join(f"{v['name']}={v['value']!r}" for v in t["variables"])
            lines.append(f"  vars:     {vs}")
        if t["lists"]:
            ls = ", ".join(f"{lv['name']}[{lv['length']}]" for lv in t["lists"])
            lines.append(f"  lists:    {ls}")
        if t["broadcasts"]:
            lines.append(f"  broadcasts: {t['broadcasts']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Decompiler
# ---------------------------------------------------------------------------

def _fmt_field(fields: dict[str, Any], name: str, default: str = "") -> str:
    fv = fields.get(name)
    if isinstance(fv, list) and fv:
        return str(fv[0])
    if fv is not None:
        return str(fv)
    return default


def _fmt_input(blocks: dict[str, Any], inputs: dict[str, Any], name: str, seen: set[str], depth: int = 0) -> str:
    if not isinstance(inputs, dict):
        return ""
    ival = inputs.get(name)
    if ival is None:
        return ""
    if not isinstance(ival, list) or len(ival) < 2:
        return repr(ival)
    val = ival[1]
    if val is None:
        return ""
    if isinstance(val, list):
        # Literal primitive tuple [subtype, val, (id)]
        if len(val) >= 2:
            sub = val[0]
            if sub == 12:
                return f"({val[1]})"
            if sub == 13:
                return f"[list:{val[1]}]"
            if sub == 11:
                return f"[{val[1]}]"
            if sub == 9:
                return f"({val[1]})"
            return str(val[1])
        return repr(val)
    if isinstance(val, str):
        return _fmt_expr_block(blocks, val, seen, depth + 1)
    return repr(val)


def _fmt_expr_block(blocks: dict[str, Any], bid: str, seen: set[str], depth: int = 0) -> str:
    if depth > 40 or bid in seen:
        return f"<cycle:{bid}>"
    b = blocks.get(bid)
    if b is None:
        return f"<missing:{bid}>"
    if isinstance(b, list):
        return f"({b[1]})" if len(b) >= 2 else repr(b)
    if not isinstance(b, dict):
        return repr(b)

    seen = seen | {bid}
    op = b.get("opcode", "")
    ins = b.get("inputs") if isinstance(b.get("inputs"), dict) else {}
    flds = b.get("fields") if isinstance(b.get("fields"), dict) else {}

    # Shadow menu blocks inline their selected value directly
    if op in schema.SHADOW_MENU_OPCODES:
        return f"[{_fmt_field(flds, schema.SHADOW_MENU_OPCODES[op])}]"

    g = lambda n: _fmt_input(blocks, ins, n, seen, depth)
    f = lambda n: _fmt_field(flds, n)

    if op == "argument_reporter_string_number":
        return f"({f('VALUE')})"
    if op == "argument_reporter_boolean":
        return f"<{f('VALUE')}>"
    if op == "motion_xposition":
        return "(x position)"
    if op == "motion_yposition":
        return "(y position)"
    if op == "motion_direction":
        return "(direction)"
    if op == "looks_costumenumbername":
        return f"(costume {f('NUMBER_NAME')})"
    if op == "looks_backdropnumbername":
        return f"(backdrop {f('NUMBER_NAME')})"
    if op == "looks_size":
        return "(size)"
    if op == "sound_volume":
        return "(volume)"
    if op == "sensing_touchingobject":
        return f"<touching {g('TOUCHINGOBJECTMENU')}?>"
    if op == "sensing_touchingcolor":
        return f"<touching color {g('COLOR')}?>"
    if op == "sensing_coloristouchingcolor":
        return f"<color {g('COLOR')} touching {g('COLOR2')}?>"
    if op == "sensing_distanceto":
        return f"(distance to {g('DISTANCETOMENU')})"
    if op == "sensing_answer":
        return "(answer)"
    if op == "sensing_keypressed":
        return f"<key {g('KEY_OPTION')} pressed?>"
    if op == "sensing_mousedown":
        return "<mouse down?>"
    if op == "sensing_mousex":
        return "(mouse x)"
    if op == "sensing_mousey":
        return "(mouse y)"
    if op == "sensing_loudness":
        return "(loudness)"
    if op == "sensing_timer":
        return "(timer)"
    if op == "sensing_of":
        return f"({f('PROPERTY')} of {g('OBJECT')})"
    if op == "sensing_current":
        return f"(current {f('CURRENTMENU')})"
    if op == "sensing_dayssince2000":
        return "(days since 2000)"
    if op == "sensing_username":
        return "(username)"
    if op == "operator_add":
        return f"({g('NUM1')} + {g('NUM2')})"
    if op == "operator_subtract":
        return f"({g('NUM1')} - {g('NUM2')})"
    if op == "operator_multiply":
        return f"({g('NUM1')} * {g('NUM2')})"
    if op == "operator_divide":
        return f"({g('NUM1')} / {g('NUM2')})"
    if op == "operator_random":
        return f"(pick random {g('FROM')} to {g('TO')})"
    if op == "operator_gt":
        return f"<{g('OPERAND1')} > {g('OPERAND2')}>"
    if op == "operator_lt":
        return f"<{g('OPERAND1')} < {g('OPERAND2')}>"
    if op == "operator_equals":
        return f"<{g('OPERAND1')} = {g('OPERAND2')}>"
    if op == "operator_and":
        return f"<{g('OPERAND1')} and {g('OPERAND2')}>"
    if op == "operator_or":
        return f"<{g('OPERAND1')} or {g('OPERAND2')}>"
    if op == "operator_not":
        return f"<not {g('OPERAND')}>"
    if op == "operator_join":
        s1, s2 = g("STRING1"), g("STRING2")
        f1 = s1 if (s1.startswith("(") or s1.startswith("<")) else f"[{s1}]"
        f2 = s2 if (s2.startswith("(") or s2.startswith("<")) else f"[{s2}]"
        return f"(join {f1} {f2})"
    if op == "operator_letter_of":
        return f"(letter {g('LETTER')} of {g('STRING')})"
    if op == "operator_length":
        return f"(length of {g('STRING')})"
    if op == "operator_contains":
        return f"<{g('STRING1')} contains {g('STRING2')}?>"
    if op == "operator_mod":
        return f"({g('NUM1')} mod {g('NUM2')})"
    if op == "operator_round":
        return f"(round {g('NUM')})"
    if op == "operator_mathop":
        return f"({f('OPERATOR')} of {g('NUM')})"
    if op == "data_itemoflist":
        return f"(item {g('INDEX')} of [{f('LIST')}])"
    if op == "data_itemnumoflist":
        return f"(item # of {g('ITEM')} in [{f('LIST')}])"
    if op == "data_lengthoflist":
        return f"(length of [{f('LIST')}])"
    if op == "data_listcontainsitem":
        return f"<[{f('LIST')}] contains {g('ITEM')}?>"
    if op == "data_variable":
        return f"({f('VARIABLE')})"
    if op == "data_listcontents":
        return f"[list:{f('LIST')}]"

    # Generic fallback
    parts = [f"{k}={_fmt_input(blocks, ins, k, seen, depth)}" for k in ins]
    parts += [f"{k}={_fmt_field(flds, k)}" for k in flds]
    return f"{op}({', '.join(parts)})"


def _summarize_block(blocks: dict[str, Any], bid: str) -> str:
    b = blocks.get(bid)
    if not isinstance(b, dict):
        return repr(b)
    op = b.get("opcode", "")
    ins = b.get("inputs") if isinstance(b.get("inputs"), dict) else {}
    flds = b.get("fields") if isinstance(b.get("fields"), dict) else {}
    seen = {bid}
    g = lambda n: _fmt_input(blocks, ins, n, seen, 0)
    f = lambda n: _fmt_field(flds, n)

    if op == "event_whenflagclicked":
        return "when green flag clicked"
    if op == "event_whenkeypressed":
        return f"when [{f('KEY_OPTION')}] key pressed"
    if op == "event_whenthisspriteclicked":
        return "when this sprite clicked"
    if op == "event_whenstageclicked":
        return "when stage clicked"
    if op == "event_whenbackdropswitchesto":
        return f"when backdrop switches to [{f('BACKDROP')}]"
    if op == "event_whengreaterthan":
        return f"when [{f('WHENGREATERTHANMENU')}] > {g('VALUE')}"
    if op == "event_whenbroadcastreceived":
        return f"when I receive [{f('BROADCAST_OPTION')}]"
    if op == "event_broadcast":
        return f"broadcast {g('BROADCAST_INPUT')}"
    if op == "event_broadcastandwait":
        return f"broadcast {g('BROADCAST_INPUT')} and wait"
    if op == "control_start_as_clone":
        return "when I start as a clone"
    if op == "control_create_clone_of":
        return f"create clone of {g('CLONE_OPTION')}"
    if op == "control_delete_this_clone":
        return "delete this clone"
    if op == "control_wait":
        return f"wait {g('DURATION')} seconds"
    if op == "control_wait_until":
        return f"wait until {g('CONDITION')}"
    if op == "control_stop":
        return f"stop [{f('STOP_OPTION')}]"
    if op == "control_forever":
        return "forever"
    if op == "control_repeat":
        return f"repeat {g('TIMES')}"
    if op == "control_repeat_until":
        return f"repeat until {g('CONDITION')}"
    if op == "control_if":
        return f"if {g('CONDITION')} then"
    if op == "control_if_else":
        return f"if {g('CONDITION')} then"
    if op == "motion_movesteps":
        return f"move {g('STEPS')} steps"
    if op == "motion_turnright":
        return f"turn right {g('DEGREES')} degrees"
    if op == "motion_turnleft":
        return f"turn left {g('DEGREES')} degrees"
    if op == "motion_goto":
        return f"go to {g('TO')}"
    if op == "motion_gotoxy":
        return f"go to x: {g('X')} y: {g('Y')}"
    if op == "motion_glideto":
        return f"glide {g('SECS')} secs to {g('TO')}"
    if op == "motion_glidesecstoxy":
        return f"glide {g('SECS')} secs to x: {g('X')} y: {g('Y')}"
    if op == "motion_pointindirection":
        return f"point in direction {g('DIRECTION')}"
    if op == "motion_pointtowards":
        return f"point towards {g('TOWARDS')}"
    if op == "motion_changexby":
        return f"change x by {g('DX')}"
    if op == "motion_setx":
        return f"set x to {g('X')}"
    if op == "motion_changeyby":
        return f"change y by {g('DY')}"
    if op == "motion_sety":
        return f"set y to {g('Y')}"
    if op == "motion_ifonedgebounce":
        return "if on edge, bounce"
    if op == "motion_setrotationstyle":
        return f"set rotation style [{f('STYLE')}]"
    if op == "looks_sayforsecs":
        return f"say [{g('MESSAGE')}] for {g('SECS')} seconds"
    if op == "looks_say":
        return f"say [{g('MESSAGE')}]"
    if op == "looks_thinkforsecs":
        return f"think [{g('MESSAGE')}] for {g('SECS')} seconds"
    if op == "looks_think":
        return f"think [{g('MESSAGE')}]"
    if op == "looks_switchcostumeto":
        return f"switch costume to {g('COSTUME')}"
    if op == "looks_nextcostume":
        return "next costume"
    if op == "looks_switchbackdropto":
        return f"switch backdrop to {g('BACKDROP')}"
    if op == "looks_switchbackdroptoandwait":
        return f"switch backdrop to {g('BACKDROP')} and wait"
    if op == "looks_nextbackdrop":
        return "next backdrop"
    if op == "looks_changesizeby":
        return f"change size by {g('CHANGE')}"
    if op == "looks_setsizeto":
        return f"set size to {g('SIZE')}%"
    if op == "looks_changeeffectby":
        return f"change [{f('EFFECT')}] effect by {g('CHANGE')}"
    if op == "looks_seteffectto":
        return f"set [{f('EFFECT')}] effect to {g('VALUE')}"
    if op == "looks_cleargraphiceffects":
        return "clear graphic effects"
    if op == "looks_show":
        return "show"
    if op == "looks_hide":
        return "hide"
    if op == "looks_gotofrontback":
        return f"go to [{f('FRONT_BACK')}] layer"
    if op == "looks_goforwardbackwardlayers":
        return f"go [{f('FORWARD_BACKWARD')}] {g('NUM')} layers"
    if op == "sound_playuntildone":
        return f"play sound {g('SOUND_MENU')} until done"
    if op == "sound_play":
        return f"start sound {g('SOUND_MENU')}"
    if op == "sound_stopallsounds":
        return "stop all sounds"
    if op == "sound_changeeffectby":
        return f"change [{f('EFFECT')}] effect by {g('VALUE')}"
    if op == "sound_seteffectto":
        return f"set [{f('EFFECT')}] effect to {g('VALUE')}"
    if op == "sound_cleareffects":
        return "clear sound effects"
    if op == "sound_changevolumeby":
        return f"change volume by {g('VOLUME')}"
    if op == "sound_setvolumeto":
        return f"set volume to {g('VOLUME')}%"
    if op == "sensing_askandwait":
        return f"ask [{g('QUESTION')}] and wait"
    if op == "sensing_resettimer":
        return "reset timer"
    if op == "sensing_setdragmode":
        return f"set drag mode [{f('DRAG_MODE')}]"
    if op == "data_setvariableto":
        return f"set [{f('VARIABLE')}] to {g('VALUE')}"
    if op == "data_changevariableby":
        return f"change [{f('VARIABLE')}] by {g('VALUE')}"
    if op == "data_showvariable":
        return f"show variable [{f('VARIABLE')}]"
    if op == "data_hidevariable":
        return f"hide variable [{f('VARIABLE')}]"
    if op == "data_addtolist":
        return f"add {g('ITEM')} to [{f('LIST')}]"
    if op == "data_deleteoflist":
        return f"delete {g('INDEX')} of [{f('LIST')}]"
    if op == "data_deletealloflist":
        return f"delete all of [{f('LIST')}]"
    if op == "data_insertatlist":
        return f"insert {g('ITEM')} at {g('INDEX')} of [{f('LIST')}]"
    if op == "data_replaceitemoflist":
        return f"replace item {g('INDEX')} of [{f('LIST')}] with {g('ITEM')}"
    if op == "data_showlist":
        return f"show list [{f('LIST')}]"
    if op == "data_hidelist":
        return f"hide list [{f('LIST')}]"
    if op == "procedures_definition":
        cb = ins.get("custom_block") if isinstance(ins, dict) else None
        proto_id = cb[1] if isinstance(cb, list) and len(cb) >= 2 else None
        proto = blocks.get(proto_id) if isinstance(proto_id, str) else None
        if isinstance(proto, dict):
            mut = proto.get("mutation") if isinstance(proto.get("mutation"), dict) else {}
            pc = str(mut.get("proccode", "?"))
            try:
                parsed = json.loads(mut.get("argumentnames", "[]"))
                anames = parsed if isinstance(parsed, list) else []
            except Exception:
                anames = []
            warp = " [warp]" if str(mut.get("warp", "false")).lower() == "true" else ""
            # Single-pass replacement so %s/%b inside parameter names cannot be corrupted
            it = iter(anames)

            def _repl(m):
                tok = m.group(0)
                try:
                    an = str(next(it))
                except StopIteration:
                    return tok
                return f"<{an}>" if tok == "%b" else f"({an})"

            disp = re.sub(r"%[sb]", _repl, pc)
            return f"define {disp}{warp}"
        return "define <unknown>"
    if op == "procedures_call":
        mut = b.get("mutation") if isinstance(b.get("mutation"), dict) else {}
        pc = str(mut.get("proccode", "?"))
        try:
            parsed_ids = json.loads(mut.get("argumentids", "[]"))
            aids = parsed_ids if isinstance(parsed_ids, list) else []
        except Exception:
            aids = []
        base = re.sub(r"\s+", " ", re.sub(r"%[sb]", "", pc)).strip() or pc
        args_str = ", ".join(g(str(aid)) for aid in aids)
        return f"call {base}({args_str})"
    if op == "music_playDrumForBeats":
        return f"play drum {g('DRUM')} for {g('BEATS')} beats"
    if op == "music_restForBeats":
        return f"rest for {g('BEATS')} beats"
    if op == "music_playNoteForBeats":
        return f"play note {g('NOTE')} for {g('BEATS')} beats"
    if op == "music_setInstrument":
        return f"set instrument to {g('INSTRUMENT')}"
    if op == "music_setTempo":
        return f"set tempo to {g('TEMPO')}"
    if op == "music_changeTempo":
        return f"change tempo by {g('TEMPO')}"
    if op == "pen_clear":
        return "erase all"
    if op == "pen_stamp":
        return "stamp"
    if op == "pen_penDown":
        return "pen down"
    if op == "pen_penUp":
        return "pen up"
    if op == "pen_setPenColorToColor":
        return f"set pen color to {g('COLOR')}"
    if op == "pen_changePenColorParamBy":
        return f"change pen {g('COLOR_PARAM')} by {g('VALUE')}"
    if op == "pen_setPenColorParamTo":
        return f"set pen {g('COLOR_PARAM')} to {g('VALUE')}"
    if op == "pen_changePenSizeBy":
        return f"change pen size by {g('SIZE')}"
    if op == "pen_setPenSizeTo":
        return f"set pen size to {g('SIZE')}"

    return _fmt_expr_block(blocks, bid, set(), 0)


def _decompile_chain(
    blocks: dict[str, Any],
    start_id: str | None,
    indent: int,
    show_ids: bool,
    seen: set[str],
    out: list[str],
) -> None:
    pad = "  " * indent
    cur = start_id
    while cur:
        if cur in seen:
            out.append(f"{pad}# <cycle detected at {cur}>")
            return
        b = blocks.get(cur)
        if b is None:
            out.append(f"{pad}# <missing block {cur}>")
            return
        if isinstance(b, list):
            out.append(f"{pad}# <standalone reporter {b}>")
            return
        if not isinstance(b, dict):
            return
        seen.add(cur)

        id_tag = f"  # id={cur}" if show_ids else ""
        op = b.get("opcode", "")
        summary = _summarize_block(blocks, cur)
        out.append(f"{pad}{summary}{id_tag}")

        ins = b.get("inputs", {})
        if op in ("control_forever", "control_repeat", "control_repeat_until", "control_if"):
            sub = ins.get("SUBSTACK")
            sub_id = sub[1] if isinstance(sub, list) and len(sub) >= 2 and isinstance(sub[1], str) else None
            if sub_id:
                _decompile_chain(blocks, sub_id, indent + 1, show_ids, seen, out)
            out.append(f"{pad}end")
        elif op == "control_if_else":
            sub1 = ins.get("SUBSTACK")
            sub1_id = sub1[1] if isinstance(sub1, list) and len(sub1) >= 2 and isinstance(sub1[1], str) else None
            if sub1_id:
                _decompile_chain(blocks, sub1_id, indent + 1, show_ids, seen, out)
            out.append(f"{pad}else")
            sub2 = ins.get("SUBSTACK2")
            sub2_id = sub2[1] if isinstance(sub2, list) and len(sub2) >= 2 and isinstance(sub2[1], str) else None
            if sub2_id:
                _decompile_chain(blocks, sub2_id, indent + 1, show_ids, seen, out)
            out.append(f"{pad}end")

        nxt = b.get("next")
        cur = nxt if isinstance(nxt, str) else None


def decompile_project(project: dict[str, Any], target_name: str | None = None, show_ids: bool = False) -> str:
    lines: list[str] = []
    targets = project.get("targets") if isinstance(project.get("targets"), list) else []
    for t in targets:
        if not isinstance(t, dict):
            continue
        name = t.get("name", "")
        if target_name and name != target_name:
            continue
        kind = "Stage" if t.get("isStage") else "Sprite"
        lines.append(f"=== {kind}: {name} ===")
        vars_d = t.get("variables") if isinstance(t.get("variables"), dict) else {}
        lists_d = t.get("lists") if isinstance(t.get("lists"), dict) else {}
        if vars_d:
            vs = ", ".join(f"{v[0]}={v[1]!r}" for v in vars_d.values() if isinstance(v, list) and len(v) >= 2)
            lines.append(f"vars: {vs}")
        if lists_d:
            ls = ", ".join(f"{lv[0]}[{len(lv[1]) if isinstance(lv[1], list) else 0}]" for lv in lists_d.values() if isinstance(lv, list) and len(lv) >= 2)
            lines.append(f"lists: {ls}")
        blocks = t.get("blocks") if isinstance(t.get("blocks"), dict) else {}
        tops = [bid for bid, b in blocks.items() if isinstance(b, dict) and b.get("topLevel")]
        if not tops:
            lines.append("(no scripts)")
        for bid in tops:
            lines.append("")
            _decompile_chain(blocks, bid, 0, show_ids, set(), lines)
        # Also note standalone array blocks (e.g. loose variable reporters)
        arrs = [(bid, b) for bid, b in blocks.items() if isinstance(b, list)]
        if arrs:
            lines.append(f"\n# ({len(arrs)} standalone variable/list block(s))")
        lines.append("")
    return "\n".join(lines).rstrip()


def decompile_sb3(path: str | Path, target_name: str | None = None, show_ids: bool = False) -> str:
    with zipfile.ZipFile(path, "r") as zf:
        project = json.loads(zf.read("project.json").decode("utf-8"))
    return decompile_project(project, target_name=target_name, show_ids=show_ids)


# ---------------------------------------------------------------------------
# Semantic Diff
# ---------------------------------------------------------------------------

def diff_sb3(path_a: str | Path, path_b: str | Path) -> str:
    """Produce a readable semantic diff between two .sb3 files."""
    with zipfile.ZipFile(path_a, "r") as za:
        pa = json.loads(za.read("project.json").decode("utf-8"))
    with zipfile.ZipFile(path_b, "r") as zb:
        pb = json.loads(zb.read("project.json").decode("utf-8"))

    out: list[str] = [f"--- {path_a}", f"+++ {path_b}"]

    def _meta_lines(p: dict[str, Any]) -> list[str]:
        exts = p.get("extensions") if isinstance(p.get("extensions"), list) else []
        lines = [f"extensions: {sorted(str(e) for e in exts)}"]
        targets = p.get("targets") if isinstance(p.get("targets"), list) else []
        for t in targets:
            if not isinstance(t, dict):
                continue
            kind = "Stage" if t.get("isStage") else "Sprite"
            lines.append(f"target: {kind}:{t.get('name')}")
            if not t.get("isStage"):
                lines.append(
                    f"  props: x={t.get('x')} y={t.get('y')} size={t.get('size')} dir={t.get('direction')} visible={t.get('visible')}"
                )
            costumes = t.get("costumes") if isinstance(t.get("costumes"), list) else []
            sounds = t.get("sounds") if isinstance(t.get("sounds"), list) else []
            vars_d = t.get("variables") if isinstance(t.get("variables"), dict) else {}
            lists_d = t.get("lists") if isinstance(t.get("lists"), dict) else {}
            bcs_d = t.get("broadcasts") if isinstance(t.get("broadcasts"), dict) else {}
            lines.append(f"  costumes: {[c.get('name') for c in costumes if isinstance(c, dict)]}")
            lines.append(f"  sounds: {[s.get('name') for s in sounds if isinstance(s, dict)]}")
            lines.append(f"  vars: {sorted(str(v[0]) for v in vars_d.values() if isinstance(v, list) and v)}")
            lines.append(f"  lists: {sorted(str(lv[0]) for lv in lists_d.values() if isinstance(lv, list) and lv)}")
            lines.append(f"  broadcasts: {sorted(str(bv) for bv in bcs_d.values() if bv is not None)}")
        mons = p.get("monitors") if isinstance(p.get("monitors"), list) else []
        vis_mons = sorted(
            f"{m.get('spriteName') or 'Stage'}:{m.get('opcode')}:{m.get('params')}"
            for m in mons
            if isinstance(m, dict) and m.get("visible")
        )
        lines.append(f"visible_monitors: {vis_mons}")
        return lines

    meta_diff = list(difflib.unified_diff(_meta_lines(pa), _meta_lines(pb), fromfile="meta_a", tofile="meta_b", lineterm=""))
    if meta_diff:
        out.append("\n## Structure Diff")
        out.extend(meta_diff)

    dec_a = decompile_project(pa).splitlines()
    dec_b = decompile_project(pb).splitlines()
    script_diff = list(difflib.unified_diff(dec_a, dec_b, fromfile="scripts_a", tofile="scripts_b", lineterm=""))
    if script_diff:
        out.append("\n## Script Diff")
        out.extend(script_diff)

    if not meta_diff and not script_diff:
        out.append("(no semantic differences detected)")
    return "\n".join(out)
