"""Pure-Python static gameplay and logic linter for Scratch 3.0 (.sb3) projects."""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ALL_LINT_RULES: tuple[str, ...] = (
    "dead-broadcast",
    "untriggered-broadcast",
    "unused-sound",
    "unused-variable",
    "empty-c-block",
    "broadcast-before-state",
    "touching-while-hidden",
    "gameover-visible-sprites",
    "warp-blocking-block",
    "unbounded-warp-loop",
    "continuous-key-in-forever",
    "score-without-floor",
)

_BLOCKING_OPCODES = frozenset({
    "control_wait",
    "control_wait_until",
    "looks_sayforsecs",
    "looks_thinkforsecs",
    "motion_glidesecstoxy",
    "motion_glideto",
    "sound_playuntildone",
    "sensing_askandwait",
    "event_broadcastandwait",
    "control_forever",
})

_C_BLOCK_OPCODES = frozenset({
    "control_repeat",
    "control_repeat_until",
    "control_forever",
    "control_if",
    "control_if_else",
})

_END_BACKDROP_NAME_RE = re.compile(r"(gameover|game[_\-\s]?over|win[_\-\s]?bg|you[_\-\s]?win|lose|end[_\-\s]?screen)", re.IGNORECASE)
_END_BACKDROP_TEXT_RE = re.compile(r"(GAME\s*OVER|游戏结束|恭喜通关|时间到|YOU\s*WIN)", re.IGNORECASE)
_SCORE_VAR_RE = re.compile(r"(得分|score|分数|金币|coins)", re.IGNORECASE)
_VEL_VAR_RE = re.compile(r"(vy|vx|vel|velocity|speed|速度|跳跃)", re.IGNORECASE)

_SEVERITY_ICON = {"error": "ERROR", "warning": "WARN ", "info": "INFO "}


@dataclass
class LintIssue:
    rule: str
    severity: str  # "error" | "warning" | "info"
    target: str
    block_id: str | None
    message: str
    suggestion: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "target": self.target,
            "block_id": self.block_id,
            "message": self.message,
            "suggestion": self.suggestion,
        }


@dataclass
class LintReport:
    path: str
    issues: list[LintIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def infos(self) -> list[LintIssue]:
        return [i for i in self.issues if i.severity == "info"]

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "ok": self.ok,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "info_count": len(self.infos),
            "issues": [i.to_dict() for i in self.issues],
        }

    def format_text(self) -> str:
        status = "PASS" if self.ok else "FAIL"
        lines = [
            f"[{status}] {self.path} | errors={len(self.errors)} warnings={len(self.warnings)} infos={len(self.infos)}"
        ]
        for issue in self.issues:
            loc = f"{issue.target}" + (f"#{issue.block_id}" if issue.block_id else "")
            lines.append(f"  {_SEVERITY_ICON.get(issue.severity, issue.severity.upper())} [{issue.rule}] {loc}: {issue.message}")
            if issue.suggestion:
                lines.append(f"        -> {issue.suggestion}")
        return "\n".join(lines)


def _iter_chain(blocks: dict[str, Any], start_id: str | None) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    cur = start_id
    seen: set[str] = set()
    while isinstance(cur, str) and cur in blocks and cur not in seen:
        seen.add(cur)
        blk = blocks[cur]
        if not isinstance(blk, dict):
            break
        out.append((cur, blk))
        cur = blk.get("next")
    return out


def _input_block_id(blk: dict[str, Any], name: str) -> str | None:
    inp = blk.get("inputs", {}).get(name)
    if isinstance(inp, list) and len(inp) >= 2 and isinstance(inp[1], str):
        return inp[1]
    return None


def _input_has_block(blk: dict[str, Any], blocks: dict[str, Any], name: str) -> bool:
    bid = _input_block_id(blk, name)
    return bid is not None and bid in blocks and isinstance(blocks[bid], dict)


def _literal_value(inp: Any) -> Any | None:
    if isinstance(inp, list) and len(inp) >= 2 and isinstance(inp[1], list) and len(inp[1]) >= 2:
        if inp[1][0] in (4, 5, 6, 7, 8, 9, 10, 11):
            return inp[1][1]
    return None


def _literal_float(inp: Any) -> float | None:
    val = _literal_value(inp)
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _field_first(blk: dict[str, Any], name: str) -> str | None:
    fval = blk.get("fields", {}).get(name)
    if isinstance(fval, list) and fval and isinstance(fval[0], str):
        return fval[0]
    return None


def _collect_expr_blocks(blocks: dict[str, Any], root_id: str | None) -> list[tuple[str, dict[str, Any]]]:
    """Collect all reporter/shadow blocks reachable via inputs (not SUBSTACK/next)."""
    out: list[tuple[str, dict[str, Any]]] = []
    if not isinstance(root_id, str) or root_id not in blocks:
        return out
    stack = [root_id]
    seen: set[str] = set()
    while stack:
        bid = stack.pop()
        if bid in seen or bid not in blocks:
            continue
        seen.add(bid)
        blk = blocks[bid]
        if not isinstance(blk, dict):
            continue
        out.append((bid, blk))
        for iname, ival in (blk.get("inputs") or {}).items():
            if iname in ("SUBSTACK", "SUBSTACK2"):
                continue
            if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], str):
                stack.append(ival[1])
    return out


def _collect_subtree_blocks(blocks: dict[str, Any], root_id: str | None) -> list[tuple[str, dict[str, Any]]]:
    """Collect all blocks reachable from root_id via next AND inputs (including SUBSTACKs)."""
    out: list[tuple[str, dict[str, Any]]] = []
    if not isinstance(root_id, str) or root_id not in blocks:
        return out
    stack = [root_id]
    seen: set[str] = set()
    while stack:
        bid = stack.pop()
        if bid in seen or bid not in blocks:
            continue
        seen.add(bid)
        blk = blocks[bid]
        if not isinstance(blk, dict):
            continue
        out.append((bid, blk))
        nxt = blk.get("next")
        if isinstance(nxt, str):
            stack.append(nxt)
        for ival in (blk.get("inputs") or {}).values():
            if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], str):
                stack.append(ival[1])
    return out


def _collect_var_refs_in_blocks(block_pairs: list[tuple[str, dict[str, Any]]]) -> set[tuple[str, str]]:
    """Return set of (var_id_or_name, var_name) read or referenced in given blocks."""
    refs: set[tuple[str, str]] = set()
    for _, blk in block_pairs:
        op = blk.get("opcode", "")
        if op in ("data_variable", "data_setvariableto", "data_changevariableby", "data_showvariable", "data_hidevariable"):
            fv = blk.get("fields", {}).get("VARIABLE")
            if isinstance(fv, list) and fv:
                vname = str(fv[0])
                vid = str(fv[1]) if len(fv) > 1 and fv[1] is not None else vname
                refs.add((vid, vname))
        for ival in (blk.get("inputs") or {}).values():
            if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], list) and len(ival[1]) >= 2:
                if ival[1][0] in (12, 13):
                    vname = str(ival[1][1])
                    vid = str(ival[1][2]) if len(ival[1]) >= 3 and ival[1][2] is not None else vname
                    refs.add((vid, vname))
    return refs


def _collect_read_var_names_in_blocks(block_pairs: list[tuple[str, dict[str, Any]]]) -> set[str]:
    names: set[str] = set()
    for _, blk in block_pairs:
        op = blk.get("opcode", "")
        if op == "data_variable":
            fv = blk.get("fields", {}).get("VARIABLE")
            if isinstance(fv, list) and fv:
                names.add(str(fv[0]))
        for ival in (blk.get("inputs") or {}).values():
            if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], list) and len(ival[1]) >= 2:
                if ival[1][0] == 12:
                    names.add(str(ival[1][1]))
    return names


def _collect_modified_var_names_in_blocks(block_pairs: list[tuple[str, dict[str, Any]]]) -> set[str]:
    names: set[str] = set()
    for _, blk in block_pairs:
        if blk.get("opcode") in ("data_setvariableto", "data_changevariableby"):
            fv = blk.get("fields", {}).get("VARIABLE")
            if isinstance(fv, list) and fv:
                names.add(str(fv[0]))
    return names


def _is_warp_proc(blocks: dict[str, Any], def_blk: dict[str, Any]) -> tuple[bool, str]:
    proto_id = _input_block_id(def_blk, "custom_block")
    if not proto_id or proto_id not in blocks:
        return False, "<unknown>"
    proto = blocks[proto_id]
    mut = proto.get("mutation") or {}
    proccode = str(mut.get("proccode", "<proc>"))
    warp_raw = mut.get("warp", False)
    is_warp = warp_raw is True or str(warp_raw).lower() == "true"
    return is_warp, proccode


def _literal_broadcast_name(blk: dict[str, Any]) -> tuple[str | None, bool]:
    """Return (name, is_dynamic)."""
    inp = blk.get("inputs", {}).get("BROADCAST_INPUT")
    if isinstance(inp, list) and len(inp) >= 2:
        if isinstance(inp[1], list) and len(inp[1]) >= 2 and inp[1][0] == 11:
            return str(inp[1][1]), False
        if isinstance(inp[1], str):
            return None, True
    return None, False


def _sound_menu_ref(blk: dict[str, Any], blocks: dict[str, Any]) -> tuple[str | None, bool]:
    """Return (sound_name, is_dynamic)."""
    inp = blk.get("inputs", {}).get("SOUND_MENU")
    if isinstance(inp, list) and len(inp) >= 2:
        if isinstance(inp[1], str) and inp[1] in blocks:
            menu = blocks[inp[1]]
            if isinstance(menu, dict) and menu.get("opcode") == "sound_sounds_menu":
                return _field_first(menu, "SOUND_MENU"), False
            return None, True
        if isinstance(inp[1], list) and len(inp[1]) >= 2 and inp[1][0] == 10:
            return str(inp[1][1]), False
    return None, False


def _key_option_name(blk: dict[str, Any], blocks: dict[str, Any]) -> str | None:
    kid = _input_block_id(blk, "KEY_OPTION")
    if kid and kid in blocks:
        return _field_first(blocks[kid], "KEY_OPTION")
    return None


def _is_end_backdrop(name: str, backdrop_entry: dict[str, Any], zip_assets: dict[str, bytes] | None) -> bool:
    if _END_BACKDROP_NAME_RE.search(name):
        return True
    if zip_assets:
        md5ext = backdrop_entry.get("md5ext") or ""
        raw = zip_assets.get(md5ext)
        if raw and md5ext.lower().endswith(".svg"):
            text = raw.decode("utf-8", errors="ignore")
            if _END_BACKDROP_TEXT_RE.search(text):
                return True
    return False


def lint_project(
    project_data: dict[str, Any],
    path: str = "<memory>",
    only: set[str] | None = None,
    ignore: set[str] | None = None,
    zip_assets: dict[str, bytes] | None = None,
) -> LintReport:
    """Run static gameplay/logic checks over parsed Scratch 3.0 project.json dict."""
    report = LintReport(path=str(path))
    enabled = set(ALL_LINT_RULES)
    if only:
        enabled &= only
    if ignore:
        enabled -= ignore

    def emit(rule: str, severity: str, target: str, block_id: str | None, message: str, suggestion: str = "") -> None:
        if rule in enabled:
            report.issues.append(LintIssue(rule, severity, target, block_id, message, suggestion))

    targets = [t for t in (project_data.get("targets") or []) if isinstance(t, dict)]
    if not targets:
        return report

    stage = next((t for t in targets if t.get("isStage")), targets[0])
    monitors = [m for m in (project_data.get("monitors") or []) if isinstance(m, dict)]
    visible_monitor_ids = {str(m.get("id")) for m in monitors if m.get("visible", False)}

    # Pre-index broadcasts across project
    sent_bcs: list[tuple[str, str, str]] = []  # (target_name, block_id, bc_name)
    any_dynamic_bc = False
    received_bcs: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}  # bc_name -> [(target_name, hat_id, target)]
    global_var_reads_in_bc: dict[str, set[str]] = {}
    stage_var_names = {str(v[0]) for v in (stage.get("variables") or {}).values() if isinstance(v, list) and v}

    for t in targets:
        tname = str(t.get("name", "?"))
        blks = t.get("blocks") or {}
        if not isinstance(blks, dict):
            continue
        for bid, blk in blks.items():
            if not isinstance(blk, dict):
                continue
            op = blk.get("opcode")
            if op in ("event_broadcast", "event_broadcastandwait"):
                bname, is_dyn = _literal_broadcast_name(blk)
                if is_dyn:
                    any_dynamic_bc = True
                elif bname is not None:
                    sent_bcs.append((tname, bid, bname))
            elif op == "event_whenbroadcastreceived":
                bname = _field_first(blk, "BROADCAST_OPTION")
                if bname:
                    received_bcs.setdefault(bname, []).append((tname, bid, t))
                    body_blocks = _collect_subtree_blocks(blks, blk.get("next"))
                    global_var_reads_in_bc.setdefault(bname, set()).update(
                        _collect_read_var_names_in_blocks(body_blocks) & stage_var_names
                    )

    received_names = set(received_bcs.keys())
    sent_names = {b for _, _, b in sent_bcs}

    # 1. dead-broadcast
    for tname, bid, bname in sent_bcs:
        if bname not in received_names:
            emit(
                "dead-broadcast",
                "warning",
                tname,
                bid,
                f"Broadcast {bname!r} is sent but never received by any sprite or stage.",
                "Add a 'when I receive' handler or remove the unused broadcast.",
            )

    # 2. untriggered-broadcast
    if not any_dynamic_bc:
        for bname, recs in received_bcs.items():
            if bname not in sent_names:
                tname, hat_id, _ = recs[0]
                emit(
                    "untriggered-broadcast",
                    "info",
                    tname,
                    hat_id,
                    f"Broadcast receiver {bname!r} has no matching broadcast sender.",
                    "Broadcast this message somewhere or remove the dead handler.",
                )

    # Track global variable/list usage across entire project
    all_used_var_ids: set[str] = set()
    all_used_var_names: set[str] = set()
    all_used_list_ids: set[str] = set()
    all_used_list_names: set[str] = set()
    for t in targets:
        blks = t.get("blocks") or {}
        if not isinstance(blks, dict):
            continue
        for blk in blks.values():
            if not isinstance(blk, dict):
                continue
            op = blk.get("opcode", "")
            if op in ("data_variable", "data_setvariableto", "data_changevariableby", "data_showvariable", "data_hidevariable"):
                fv = blk.get("fields", {}).get("VARIABLE")
                if isinstance(fv, list) and fv:
                    all_used_var_names.add(str(fv[0]))
                    if len(fv) > 1 and fv[1] is not None:
                        all_used_var_ids.add(str(fv[1]))
            elif op in (
                "data_listcontents", "data_addtolist", "data_deleteoflist", "data_deletealloflist",
                "data_insertatlist", "data_replaceitemoflist", "data_itemoflist", "data_itemnumoflist",
                "data_lengthoflist", "data_listcontainsitem", "data_showlist", "data_hidelist",
            ):
                fl = blk.get("fields", {}).get("LIST")
                if isinstance(fl, list) and fl:
                    all_used_list_names.add(str(fl[0]))
                    if len(fl) > 1 and fl[1] is not None:
                        all_used_list_ids.add(str(fl[1]))
            for ival in (blk.get("inputs") or {}).values():
                if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], list) and len(ival[1]) >= 2:
                    if ival[1][0] == 12:
                        all_used_var_names.add(str(ival[1][1]))
                        if len(ival[1]) >= 3 and ival[1][2] is not None:
                            all_used_var_ids.add(str(ival[1][2]))
                    elif ival[1][0] == 13:
                        all_used_list_names.add(str(ival[1][1]))
                        if len(ival[1]) >= 3 and ival[1][2] is not None:
                            all_used_list_ids.add(str(ival[1][2]))

    # 3. unused-variable (variables & lists)
    for t in targets:
        tname = str(t.get("name", "?"))
        for vid, vdef in (t.get("variables") or {}).items():
            if not isinstance(vdef, list) or not vdef:
                continue
            vname = str(vdef[0])
            if vid not in visible_monitor_ids and vid not in all_used_var_ids and vname not in all_used_var_names:
                emit(
                    "unused-variable",
                    "info",
                    tname,
                    None,
                    f"Variable {vname!r} is never used in scripts and has no visible monitor.",
                    "Remove it if unneeded, or wire it into scripts/HUD.",
                )
        for lid, ldef in (t.get("lists") or {}).items():
            if not isinstance(ldef, list) or not ldef:
                continue
            lname = str(ldef[0])
            if lid not in visible_monitor_ids and lid not in all_used_list_ids and lname not in all_used_list_names:
                emit(
                    "unused-variable",
                    "info",
                    tname,
                    None,
                    f"List {lname!r} is never used in scripts and has no visible monitor.",
                    "Remove it if unneeded, or wire it into scripts/HUD.",
                )

    # Identify end-screen backdrops on Stage
    end_backdrop_names: set[str] = set()
    for c in stage.get("costumes") or []:
        if isinstance(c, dict):
            cname = str(c.get("name", ""))
            if _is_end_backdrop(cname, c, zip_assets):
                end_backdrop_names.add(cname)

    switches_to_end_backdrop = False
    end_broadcasts_near_switch: set[str] = set()

    # Per-target checks
    for t in targets:
        tname = str(t.get("name", "?"))
        blks = t.get("blocks") or {}
        if not isinstance(blks, dict):
            continue

        # 4. unused-sound
        attached_sounds = [str(s.get("name", "")) for s in (t.get("sounds") or []) if isinstance(s, dict)]
        played_sounds: set[str] = set()
        has_dynamic_sound = False
        for blk in blks.values():
            if not isinstance(blk, dict):
                continue
            if blk.get("opcode") in ("sound_play", "sound_playuntildone"):
                sname, is_dyn = _sound_menu_ref(blk, blks)
                if is_dyn:
                    has_dynamic_sound = True
                elif sname:
                    played_sounds.add(sname)
        if not has_dynamic_sound:
            for sname in attached_sounds:
                if sname and sname not in played_sounds:
                    emit(
                        "unused-sound",
                        "warning",
                        tname,
                        None,
                        f"Sound {sname!r} is attached to {tname!r} but never played.",
                        "Play it with start_sound/play_sound_until_done or remove it.",
                    )

        # 5. empty-c-block + end-backdrop detection
        for bid, blk in blks.items():
            if not isinstance(blk, dict):
                continue
            op = blk.get("opcode")
            if op in _C_BLOCK_OPCODES and not _input_has_block(blk, blks, "SUBSTACK"):
                if op == "control_repeat_until":
                    emit(
                        "empty-c-block",
                        "warning",
                        tname,
                        bid,
                        "Empty 'repeat until' C-block body.",
                        "Use 'wait until' (control_wait_until) instead of an empty repeat_until loop.",
                    )
                else:
                    emit(
                        "empty-c-block",
                        "warning",
                        tname,
                        bid,
                        f"Empty body in C-block {op!r}.",
                        "Add inner blocks or remove the empty control block.",
                    )
            if op in ("looks_switchbackdropto", "looks_switchbackdroptoandwait"):
                bd_id = _input_block_id(blk, "BACKDROP")
                bd_name = _field_first(blks[bd_id], "BACKDROP") if (bd_id and bd_id in blks and isinstance(blks[bd_id], dict)) else None
                if bd_name and bd_name in end_backdrop_names:
                    switches_to_end_backdrop = True
                    # Look nearby in the chain for end broadcasts
                    for _, nb in _iter_chain(blks, blk.get("next"))[:3]:
                        if nb.get("opcode") in ("event_broadcast", "event_broadcastandwait"):
                            bn, _ = _literal_broadcast_name(nb)
                            if bn:
                                end_broadcasts_near_switch.add(bn)
                    # Also check if inside a broadcast receiver itself
                    parent = blk.get("parent")
                    while isinstance(parent, str) and parent in blks and isinstance(blks[parent], dict):
                        pb = blks[parent]
                        if pb.get("opcode") == "event_whenbroadcastreceived":
                            bn = _field_first(pb, "BROADCAST_OPTION")
                            if bn:
                                end_broadcasts_near_switch.add(bn)
                            break
                        parent = pb.get("parent")

        # Walk top-level chains for sequential checks
        for hat_id, hat_blk in blks.items():
            if not isinstance(hat_blk, dict) or not hat_blk.get("topLevel"):
                continue
            hat_op = hat_blk.get("opcode", "")

            # 6. broadcast-before-state (walk ALL chains including inside C-blocks)
            def _scan_chain_for_bc_race(start_id: str | None) -> None:
                chain = _iter_chain(blks, start_id)
                for idx, (cid, cblk) in enumerate(chain):
                    if cblk.get("opcode") == "event_broadcast":
                        bname, is_dyn = _literal_broadcast_name(cblk)
                        if not is_dyn and bname and bname in global_var_reads_in_bc:
                            reads = global_var_reads_in_bc[bname]
                            if reads:
                                for _, nblk in chain[idx + 1 : idx + 4]:
                                    if nblk.get("opcode") == "data_setvariableto":
                                        vname = _field_first(nblk, "VARIABLE")
                                        if vname and vname in reads:
                                            emit(
                                                "broadcast-before-state",
                                                "warning",
                                                tname,
                                                cid,
                                                f"Broadcast {bname!r} fires before setting global variable {vname!r}, which its receiver reads.",
                                                f"Move 'set {vname}' before 'broadcast {bname}' to prevent a frame-1 race condition.",
                                            )
                                            break
                    for subname in ("SUBSTACK", "SUBSTACK2"):
                        sub_id = _input_block_id(cblk, subname)
                        if sub_id:
                            _scan_chain_for_bc_race(sub_id)

            _scan_chain_for_bc_race(hat_blk.get("next"))

            # 7. touching-while-hidden (only on event/clone hats, not custom procedures)
            if not t.get("isStage") and hat_op in (
                "event_whenflagclicked",
                "control_start_as_clone",
                "event_whenbroadcastreceived",
                "event_whenkeypressed",
                "event_whenthisspriteclicked",
            ):
                if hat_op in ("event_whenflagclicked", "control_start_as_clone"):
                    init_hidden = not bool(t.get("visible", True))
                else:
                    init_hidden = False

                def _scan_hidden_touch(start_id: str | None, hidden: bool) -> bool:
                    for cid, cblk in _iter_chain(blks, start_id):
                        cop = cblk.get("opcode", "")
                        if cop == "looks_show":
                            hidden = False
                        elif cop == "looks_hide":
                            hidden = True
                        if hidden:
                            # Check expressions of this block (not SUBSTACK) for touching
                            for iname, ival in (cblk.get("inputs") or {}).items():
                                if iname in ("SUBSTACK", "SUBSTACK2"):
                                    continue
                                if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], str):
                                    for _, eblk in _collect_expr_blocks(blks, ival[1]):
                                        if eblk.get("opcode") in ("sensing_touchingobject", "sensing_touchingcolor"):
                                            emit(
                                                "touching-while-hidden",
                                                "warning",
                                                tname,
                                                cid,
                                                f"{eblk.get('opcode')} runs while sprite {tname!r} may be hidden (always returns false in Scratch).",
                                                "Call 'show' before checking touching collisions.",
                                            )
                                            break
                        # Recurse into branches
                        sub1 = _input_block_id(cblk, "SUBSTACK")
                        sub2 = _input_block_id(cblk, "SUBSTACK2")
                        if sub1 and sub2:
                            h1 = _scan_hidden_touch(sub1, hidden)
                            h2 = _scan_hidden_touch(sub2, hidden)
                            hidden = h1 and h2
                        elif sub1:
                            _scan_hidden_touch(sub1, hidden)
                    return hidden

                _scan_hidden_touch(hat_blk.get("next"), init_hidden)

            # 8. warp-blocking-block & unbounded-warp-loop
            if hat_op == "procedures_definition":
                is_warp, proccode = _is_warp_proc(blks, hat_blk)
                if is_warp:
                    body = _collect_subtree_blocks(blks, hat_blk.get("next"))
                    for bid, bblk in body:
                        bop = bblk.get("opcode", "")
                        if bop in _BLOCKING_OPCODES:
                            emit(
                                "warp-blocking-block",
                                "error",
                                tname,
                                bid,
                                f"Custom block {proccode!r} (run without screen refresh) contains blocking block {bop!r}.",
                                "Remove yielding/wait blocks from warp=true procedures or disable warp.",
                            )
                        elif bop == "control_repeat_until":
                            cond_id = _input_block_id(bblk, "CONDITION")
                            sub_id = _input_block_id(bblk, "SUBSTACK")
                            cond_vars = _collect_read_var_names_in_blocks(_collect_expr_blocks(blks, cond_id))
                            body_mod_vars = _collect_modified_var_names_in_blocks(_collect_subtree_blocks(blks, sub_id))
                            if not (cond_vars & body_mod_vars):
                                emit(
                                    "unbounded-warp-loop",
                                    "warning",
                                    tname,
                                    bid,
                                    f"Custom block {proccode!r} (warp=true) has a repeat_until loop whose condition does not depend on any variable modified inside it.",
                                    "Add a bounded retry counter (e.g., tries > 30) updated inside the loop to prevent freezing Scratch.",
                                )

        # 9. continuous-key-in-forever
        def _branch_has_space_key_trigger(cond_id: str | None) -> bool:
            for _, eblk in _collect_expr_blocks(blks, cond_id):
                if eblk.get("opcode") == "sensing_keypressed" and _key_option_name(eblk, blks) == "space":
                    return True
            return False

        def _body_has_edge_guard(if_blk: dict[str, Any], sub_id: str | None) -> bool:
            cond_id = _input_block_id(if_blk, "CONDITION")
            cond_blocks = _collect_expr_blocks(blks, cond_id)
            if _collect_read_var_names_in_blocks(cond_blocks):
                return True
            sub_chain = _iter_chain(blks, sub_id)
            for _, sblk in sub_chain:
                sop = sblk.get("opcode", "")
                if sop in ("control_wait", "control_wait_until"):
                    return True
                if sop in ("control_if", "control_if_else"):
                    nested_cond_vars = _collect_read_var_names_in_blocks(
                        _collect_expr_blocks(blks, _input_block_id(sblk, "CONDITION"))
                    )
                    if nested_cond_vars:
                        return True
            return False

        for bid, blk in blks.items():
            if not isinstance(blk, dict) or blk.get("opcode") != "control_forever":
                continue
            for cid, cblk in _iter_chain(blks, _input_block_id(blk, "SUBSTACK")):
                if cblk.get("opcode") not in ("control_if", "control_if_else"):
                    continue
                if not _branch_has_space_key_trigger(_input_block_id(cblk, "CONDITION")):
                    continue
                sub_id = _input_block_id(cblk, "SUBSTACK")
                if _body_has_edge_guard(cblk, sub_id):
                    continue
                for _, sblk in _iter_chain(blks, sub_id):
                    sop = sblk.get("opcode", "")
                    if sop in ("control_create_clone_of", "sound_play"):
                        emit(
                            "continuous-key-in-forever",
                            "info",
                            tname,
                            cid,
                            f"Holding 'space' inside 'forever' continuously triggers {sop!r} every frame without debounce.",
                            "Add a lock variable (rising-edge detection) or 'wait until not <key space pressed?>'.",
                        )
                        break
                    if sop == "data_setvariableto":
                        vname = _field_first(sblk, "VARIABLE") or ""
                        if _VEL_VAR_RE.search(vname):
                            emit(
                                "continuous-key-in-forever",
                                "info",
                                tname,
                                cid,
                                f"Holding 'space' inside 'forever' continuously resets {vname!r} every frame without edge detection.",
                                "Use a key-lock variable for single-press jumps or add a cooldown.",
                            )
                            break

        # 10. score-without-floor
        def _scan_score_floor(start_id: str | None, guarded_vars: set[str]) -> None:
            chain = _iter_chain(blks, start_id)
            for idx, (cid, cblk) in enumerate(chain):
                cop = cblk.get("opcode", "")
                if cop == "data_changevariableby":
                    vname = _field_first(cblk, "VARIABLE") or ""
                    delta = _literal_float(cblk.get("inputs", {}).get("VALUE"))
                    if _SCORE_VAR_RE.search(vname) and delta is not None and delta < 0:
                        clamped_after = False
                        for _, nblk in chain[idx + 1 : idx + 3]:
                            if nblk.get("opcode") in ("control_if", "control_if_else"):
                                cvars = _collect_read_var_names_in_blocks(
                                    _collect_expr_blocks(blks, _input_block_id(nblk, "CONDITION"))
                                )
                                if vname in cvars:
                                    clamped_after = True
                                    break
                        if vname not in guarded_vars and not clamped_after:
                            emit(
                                "score-without-floor",
                                "info",
                                tname,
                                cid,
                                f"Score variable {vname!r} is decremented by {delta:g} without a zero-floor guard.",
                                f"Wrap in 'if {vname} > 0' or clamp negative values back to 0.",
                            )
                elif cop in ("control_if", "control_if_else"):
                    cond_vars = _collect_read_var_names_in_blocks(
                        _collect_expr_blocks(blks, _input_block_id(cblk, "CONDITION"))
                    )
                    sub1 = _input_block_id(cblk, "SUBSTACK")
                    sub2 = _input_block_id(cblk, "SUBSTACK2")
                    if sub1:
                        _scan_score_floor(sub1, guarded_vars | cond_vars)
                    if sub2:
                        _scan_score_floor(sub2, guarded_vars | cond_vars)
                elif cop in ("control_forever", "control_repeat", "control_repeat_until"):
                    sub1 = _input_block_id(cblk, "SUBSTACK")
                    if sub1:
                        _scan_score_floor(sub1, guarded_vars)

        for hat_blk in blks.values():
            if isinstance(hat_blk, dict) and hat_blk.get("topLevel"):
                _scan_score_floor(hat_blk.get("next"), set())

    # 11. gameover-visible-sprites
    if switches_to_end_backdrop:
        for t in targets:
            if t.get("isStage"):
                continue
            tname = str(t.get("name", "?"))
            blks = t.get("blocks") or {}
            if not isinstance(blks, dict):
                continue
            all_ops = {b.get("opcode") for b in blks.values() if isinstance(b, dict)}
            ever_visible = bool(t.get("visible", True)) or ("looks_show" in all_ops)
            if not ever_visible:
                continue
            if not bool(t.get("visible", True)) and "control_delete_this_clone" in all_ops and "control_wait_until" in all_ops:
                # Hidden clone-only sprite that self-deletes clones on state change (e.g. snake 蛇身)
                continue
            has_hide = "looks_hide" in all_ops
            if not has_hide:
                emit(
                    "gameover-visible-sprites",
                    "warning",
                    tname,
                    None,
                    f"Project switches to an end-screen backdrop, but sprite {tname!r} never calls 'hide'.",
                    "Hide this sprite (or delete its clones) when receiving the game-over/win broadcast.",
                )
            elif end_broadcasts_near_switch:
                has_end_handler = False
                for blk in blks.values():
                    if not isinstance(blk, dict):
                        continue
                    if blk.get("opcode") == "event_whenbroadcastreceived":
                        bn = _field_first(blk, "BROADCAST_OPTION")
                        if bn in end_broadcasts_near_switch:
                            h_ops = {b.get("opcode") for _, b in _collect_subtree_blocks(blks, blk.get("next"))}
                            if h_ops & {"looks_hide", "control_delete_this_clone"}:
                                has_end_handler = True
                                break
                if not has_end_handler:
                    # Only warn if this sprite does NOT already guard its state via wait_until + delete_clone
                    if not (not bool(t.get("visible", True)) and "control_delete_this_clone" in all_ops):
                        emit(
                            "gameover-visible-sprites",
                            "warning",
                            tname,
                            None,
                            f"End broadcast(s) {sorted(end_broadcasts_near_switch)} exist, but sprite {tname!r} has no hide/delete handler for them.",
                            "Add a 'when I receive' handler that hides the sprite and stops its other scripts.",
                        )

    return report


def lint_sb3(
    path: str | Path,
    only: set[str] | None = None,
    ignore: set[str] | None = None,
) -> LintReport:
    """Load an .sb3 archive and run static gameplay/logic linting."""
    p = Path(path)
    if not p.exists():
        return LintReport(
            path=str(p),
            issues=[LintIssue("file-not-found", "error", "Project", None, f"File not found: {p}")],
        )
    try:
        with zipfile.ZipFile(p, "r") as zf:
            if "project.json" not in zf.namelist():
                return LintReport(
                    path=str(p),
                    issues=[LintIssue("invalid-sb3", "error", "Project", None, "Missing project.json in ZIP")],
                )
            data = json.loads(zf.read("project.json").decode("utf-8"))
            zip_assets: dict[str, bytes] = {}
            for name in zf.namelist():
                if name.lower().endswith(".svg"):
                    zip_assets[name] = zf.read(name)
    except Exception as exc:
        return LintReport(
            path=str(p),
            issues=[LintIssue("invalid-sb3", "error", "Project", None, f"Failed to read .sb3: {exc}")],
        )

    if isinstance(data, dict) and "objName" in data and "children" in data and "targets" not in data:
        return LintReport(
            path=str(p),
            issues=[LintIssue("scratch-2-format", "error", "Project", None, "Scratch 2.0 JSON project is not supported by lint.")],
        )
    return lint_project(data, path=str(p), only=only, ignore=ignore, zip_assets=zip_assets)
