"""Composable Scratch 3.0 block AST builder (`B`) and declarative JSON spec compiler."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, TYPE_CHECKING

from . import schema

if TYPE_CHECKING:
    from .project import ScratchProject, Target


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:16]
    return f"{prefix}{uid}" if prefix else uid


# ---------------------------------------------------------------------------
# AST Node types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VarRef:
    name: str
    local: bool | None = None  # True=local-first, False=global-first, None=local-then-global


@dataclass(frozen=True)
class ListRef:
    name: str
    local: bool | None = None


@dataclass(frozen=True)
class ArgRef:
    name: str
    is_bool: bool = False


@dataclass
class BlockNode:
    opcode: str
    inputs: dict[str, Any] = field(default_factory=dict)
    fields: dict[str, Any] = field(default_factory=dict)
    mutation: dict[str, Any] | None = None
    is_reporter: bool = False
    # Special metadata for procedures
    _proc_meta: dict[str, Any] | None = None
    _shadow_menus: dict[str, tuple[str, str, str]] = field(default_factory=dict)


# Alias for readability
ExprNode = BlockNode


def _as_block_list(items) -> list[BlockNode]:
    if items is None:
        return []
    if isinstance(items, BlockNode):
        return [items]
    return list(items)


def _norm_var_name(v: VarRef | str) -> tuple[str, bool | None]:
    if isinstance(v, VarRef):
        return v.name, v.local
    return str(v), None


def _norm_list_name(v: ListRef | str) -> tuple[str, bool | None]:
    if isinstance(v, ListRef):
        return v.name, v.local
    return str(v), None


def _normalize_color(val: Any) -> str:
    s = str(val).strip()
    m3 = re.match(r"^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$", s)
    if m3:
        return f"#{m3.group(1)*2}{m3.group(2)*2}{m3.group(3)*2}".lower()
    if re.match(r"^#[0-9a-fA-F]{6}$", s):
        return s.lower()
    return s


def _split_proccode(proccode: str) -> tuple[str, list[str]]:
    """Extract (normalized_base_name, list_of_placeholders) from a proccode."""
    placeholders = re.findall(r"%[sb]", proccode)
    base = re.sub(r"\s+", " ", re.sub(r"%[sb]", "", proccode)).strip()
    return base, placeholders


def _format_proccode(name: str, params: list[tuple[str, str]]) -> str:
    parts = [name]
    for _pname, ptype in params:
        parts.append("%b" if ptype == "bool" else "%s")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Public Builder Namespace `B`
# ---------------------------------------------------------------------------

class _Builder:
    """Factory namespace for all Scratch 3.0 blocks and reporters."""

    # -- Events -------------------------------------------------------------
    @staticmethod
    def when_flag_clicked() -> BlockNode:
        return BlockNode("event_whenflagclicked")

    @staticmethod
    def when_key_pressed(key: str = "space") -> BlockNode:
        return BlockNode("event_whenkeypressed", fields={"KEY_OPTION": [str(key), None]})

    @staticmethod
    def when_clicked() -> BlockNode:
        return BlockNode("event_whenthisspriteclicked")

    @staticmethod
    def when_stage_clicked() -> BlockNode:
        return BlockNode("event_whenstageclicked")

    @staticmethod
    def when_backdrop_switches(backdrop: str) -> BlockNode:
        return BlockNode("event_whenbackdropswitchesto", fields={"BACKDROP": [str(backdrop), None]})

    @staticmethod
    def when_greater_than(menu: str, value: Any) -> BlockNode:
        return BlockNode(
            "event_whengreaterthan",
            inputs={"VALUE": value},
            fields={"WHENGREATERTHANMENU": [str(menu), None]},
        )

    @staticmethod
    def when_broadcast(msg: str) -> BlockNode:
        return BlockNode("event_whenbroadcastreceived", fields={"BROADCAST_OPTION": ("__bc__", str(msg))})

    @staticmethod
    def broadcast(msg: Any) -> BlockNode:
        return BlockNode("event_broadcast", inputs={"BROADCAST_INPUT": ("__bc_in__", msg)})

    @staticmethod
    def broadcast_and_wait(msg: Any) -> BlockNode:
        return BlockNode("event_broadcastandwait", inputs={"BROADCAST_INPUT": ("__bc_in__", msg)})

    # -- Control ------------------------------------------------------------
    @staticmethod
    def wait(secs: Any = 1) -> BlockNode:
        return BlockNode("control_wait", inputs={"DURATION": secs})

    @staticmethod
    def repeat(times: Any, *body: BlockNode) -> BlockNode:
        if len(body) == 1 and isinstance(body[0], (list, tuple)):
            body = tuple(body[0])
        return BlockNode("control_repeat", inputs={"TIMES": times, "SUBSTACK": ("__stack__", list(body))})

    @staticmethod
    def forever(*body: BlockNode) -> BlockNode:
        if len(body) == 1 and isinstance(body[0], (list, tuple)):
            body = tuple(body[0])
        return BlockNode("control_forever", inputs={"SUBSTACK": ("__stack__", list(body))})

    @staticmethod
    def if_(cond: Any, *body: BlockNode) -> BlockNode:
        if len(body) == 1 and isinstance(body[0], (list, tuple)):
            body = tuple(body[0])
        return BlockNode("control_if", inputs={"CONDITION": ("__cond__", cond), "SUBSTACK": ("__stack__", list(body))})

    @staticmethod
    def if_else(cond: Any, then_body: list[BlockNode] | BlockNode, else_body: list[BlockNode] | BlockNode) -> BlockNode:
        return BlockNode(
            "control_if_else",
            inputs={
                "CONDITION": ("__cond__", cond),
                "SUBSTACK": ("__stack__", _as_block_list(then_body)),
                "SUBSTACK2": ("__stack__", _as_block_list(else_body)),
            },
        )

    @staticmethod
    def wait_until(cond: Any) -> BlockNode:
        return BlockNode("control_wait_until", inputs={"CONDITION": ("__cond__", cond)})

    @staticmethod
    def repeat_until(cond: Any, *body: BlockNode) -> BlockNode:
        if len(body) == 1 and isinstance(body[0], (list, tuple)):
            body = tuple(body[0])
        return BlockNode("control_repeat_until", inputs={"CONDITION": ("__cond__", cond), "SUBSTACK": ("__stack__", list(body))})

    @staticmethod
    def stop(option: str = "all") -> BlockNode:
        hasnext = schema.STOP_HASNEXT.get(option, "false")
        return BlockNode(
            "control_stop",
            fields={"STOP_OPTION": [str(option), None]},
            mutation={"tagName": "mutation", "children": [], "hasnext": hasnext},
        )

    @staticmethod
    def when_clone_starts() -> BlockNode:
        return BlockNode("control_start_as_clone")

    @staticmethod
    def create_clone(target: Any = "_myself_") -> BlockNode:
        return BlockNode("control_create_clone_of", inputs={"CLONE_OPTION": target})

    @staticmethod
    def delete_clone() -> BlockNode:
        return BlockNode("control_delete_this_clone")

    # -- Motion -------------------------------------------------------------
    @staticmethod
    def move(steps: Any) -> BlockNode:
        return BlockNode("motion_movesteps", inputs={"STEPS": steps})

    @staticmethod
    def turn_right(degrees: Any) -> BlockNode:
        return BlockNode("motion_turnright", inputs={"DEGREES": degrees})

    @staticmethod
    def turn_left(degrees: Any) -> BlockNode:
        return BlockNode("motion_turnleft", inputs={"DEGREES": degrees})

    @staticmethod
    def go_to_target(target: Any = "_random_") -> BlockNode:
        return BlockNode("motion_goto", inputs={"TO": target})

    @staticmethod
    def go_to(x: Any, y: Any) -> BlockNode:
        return BlockNode("motion_gotoxy", inputs={"X": x, "Y": y})

    @staticmethod
    def glide_to(secs: Any, target: Any = "_random_") -> BlockNode:
        return BlockNode("motion_glideto", inputs={"SECS": secs, "TO": target})

    @staticmethod
    def glide(secs: Any, x: Any, y: Any) -> BlockNode:
        return BlockNode("motion_glidesecstoxy", inputs={"SECS": secs, "X": x, "Y": y})

    @staticmethod
    def point_in_dir(direction: Any) -> BlockNode:
        return BlockNode("motion_pointindirection", inputs={"DIRECTION": direction})

    @staticmethod
    def point_towards(target: Any = "_mouse_") -> BlockNode:
        return BlockNode("motion_pointtowards", inputs={"TOWARDS": target})

    @staticmethod
    def change_x(dx: Any) -> BlockNode:
        return BlockNode("motion_changexby", inputs={"DX": dx})

    @staticmethod
    def set_x(x: Any) -> BlockNode:
        return BlockNode("motion_setx", inputs={"X": x})

    @staticmethod
    def change_y(dy: Any) -> BlockNode:
        return BlockNode("motion_changeyby", inputs={"DY": dy})

    @staticmethod
    def set_y(y: Any) -> BlockNode:
        return BlockNode("motion_sety", inputs={"Y": y})

    @staticmethod
    def if_on_edge_bounce() -> BlockNode:
        return BlockNode("motion_ifonedgebounce")

    @staticmethod
    def set_rotation_style(style: str = "left-right") -> BlockNode:
        return BlockNode("motion_setrotationstyle", fields={"STYLE": [str(style), None]})

    @staticmethod
    def x_pos() -> ExprNode:
        return BlockNode("motion_xposition", is_reporter=True)

    @staticmethod
    def y_pos() -> ExprNode:
        return BlockNode("motion_yposition", is_reporter=True)

    @staticmethod
    def direction() -> ExprNode:
        return BlockNode("motion_direction", is_reporter=True)

    # -- Looks --------------------------------------------------------------
    @staticmethod
    def say_for(message: Any, secs: Any = 2) -> BlockNode:
        return BlockNode("looks_sayforsecs", inputs={"MESSAGE": message, "SECS": secs})

    @staticmethod
    def say(message: Any) -> BlockNode:
        return BlockNode("looks_say", inputs={"MESSAGE": message})

    @staticmethod
    def think_for(message: Any, secs: Any = 2) -> BlockNode:
        return BlockNode("looks_thinkforsecs", inputs={"MESSAGE": message, "SECS": secs})

    @staticmethod
    def think(message: Any) -> BlockNode:
        return BlockNode("looks_think", inputs={"MESSAGE": message})

    @staticmethod
    def switch_costume(name: Any) -> BlockNode:
        return BlockNode("looks_switchcostumeto", inputs={"COSTUME": name})

    @staticmethod
    def next_costume() -> BlockNode:
        return BlockNode("looks_nextcostume")

    @staticmethod
    def switch_backdrop(name: Any) -> BlockNode:
        return BlockNode("looks_switchbackdropto", inputs={"BACKDROP": name})

    @staticmethod
    def switch_backdrop_and_wait(name: Any) -> BlockNode:
        return BlockNode("looks_switchbackdroptoandwait", inputs={"BACKDROP": name})

    @staticmethod
    def next_backdrop() -> BlockNode:
        return BlockNode("looks_nextbackdrop")

    @staticmethod
    def change_size(delta: Any) -> BlockNode:
        return BlockNode("looks_changesizeby", inputs={"CHANGE": delta})

    @staticmethod
    def set_size(pct: Any) -> BlockNode:
        return BlockNode("looks_setsizeto", inputs={"SIZE": pct})

    @staticmethod
    def change_effect(effect: str, delta: Any) -> BlockNode:
        return BlockNode("looks_changeeffectby", inputs={"CHANGE": delta}, fields={"EFFECT": [str(effect).upper(), None]})

    @staticmethod
    def set_effect(effect: str, value: Any) -> BlockNode:
        return BlockNode("looks_seteffectto", inputs={"VALUE": value}, fields={"EFFECT": [str(effect).upper(), None]})

    @staticmethod
    def clear_effects() -> BlockNode:
        return BlockNode("looks_cleargraphiceffects")

    @staticmethod
    def show() -> BlockNode:
        return BlockNode("looks_show")

    @staticmethod
    def hide() -> BlockNode:
        return BlockNode("looks_hide")

    @staticmethod
    def go_to_layer(front_back: str = "front") -> BlockNode:
        return BlockNode("looks_gotofrontback", fields={"FRONT_BACK": [str(front_back), None]})

    @staticmethod
    def go_layers(direction: str = "forward", num: Any = 1) -> BlockNode:
        return BlockNode(
            "looks_goforwardbackwardlayers",
            inputs={"NUM": num},
            fields={"FORWARD_BACKWARD": [str(direction), None]},
        )

    @staticmethod
    def costume_num() -> ExprNode:
        return BlockNode("looks_costumenumbername", fields={"NUMBER_NAME": ["number", None]}, is_reporter=True)

    @staticmethod
    def costume_name() -> ExprNode:
        return BlockNode("looks_costumenumbername", fields={"NUMBER_NAME": ["name", None]}, is_reporter=True)

    @staticmethod
    def backdrop_num() -> ExprNode:
        return BlockNode("looks_backdropnumbername", fields={"NUMBER_NAME": ["number", None]}, is_reporter=True)

    @staticmethod
    def backdrop_name() -> ExprNode:
        return BlockNode("looks_backdropnumbername", fields={"NUMBER_NAME": ["name", None]}, is_reporter=True)

    @staticmethod
    def size() -> ExprNode:
        return BlockNode("looks_size", is_reporter=True)

    # -- Sound --------------------------------------------------------------
    @staticmethod
    def play_sound_until_done(name: Any) -> BlockNode:
        return BlockNode("sound_playuntildone", inputs={"SOUND_MENU": name})

    @staticmethod
    def start_sound(name: Any) -> BlockNode:
        return BlockNode("sound_play", inputs={"SOUND_MENU": name})

    @staticmethod
    def stop_all_sounds() -> BlockNode:
        return BlockNode("sound_stopallsounds")

    @staticmethod
    def change_sound_effect(effect: str, value: Any) -> BlockNode:
        return BlockNode("sound_changeeffectby", inputs={"VALUE": value}, fields={"EFFECT": [str(effect).upper(), None]})

    @staticmethod
    def set_sound_effect(effect: str, value: Any) -> BlockNode:
        return BlockNode("sound_seteffectto", inputs={"VALUE": value}, fields={"EFFECT": [str(effect).upper(), None]})

    @staticmethod
    def clear_sound_effects() -> BlockNode:
        return BlockNode("sound_cleareffects")

    @staticmethod
    def change_volume(delta: Any) -> BlockNode:
        return BlockNode("sound_changevolumeby", inputs={"VOLUME": delta})

    @staticmethod
    def set_volume(volume: Any) -> BlockNode:
        return BlockNode("sound_setvolumeto", inputs={"VOLUME": volume})

    @staticmethod
    def volume() -> ExprNode:
        return BlockNode("sound_volume", is_reporter=True)

    # -- Sensing ------------------------------------------------------------
    @staticmethod
    def touching(target: Any) -> ExprNode:
        return BlockNode("sensing_touchingobject", inputs={"TOUCHINGOBJECTMENU": target}, is_reporter=True)

    @staticmethod
    def touching_color(hex_color: Any) -> ExprNode:
        return BlockNode("sensing_touchingcolor", inputs={"COLOR": hex_color}, is_reporter=True)

    @staticmethod
    def color_is_touching_color(c1: Any, c2: Any) -> ExprNode:
        return BlockNode("sensing_coloristouchingcolor", inputs={"COLOR": c1, "COLOR2": c2}, is_reporter=True)

    @staticmethod
    def distance_to(target: Any = "_mouse_") -> ExprNode:
        return BlockNode("sensing_distanceto", inputs={"DISTANCETOMENU": target}, is_reporter=True)

    @staticmethod
    def ask(question: Any) -> BlockNode:
        return BlockNode("sensing_askandwait", inputs={"QUESTION": question})

    @staticmethod
    def answer() -> ExprNode:
        return BlockNode("sensing_answer", is_reporter=True)

    @staticmethod
    def key_pressed(key: Any = "space") -> ExprNode:
        return BlockNode("sensing_keypressed", inputs={"KEY_OPTION": key}, is_reporter=True)

    @staticmethod
    def mouse_down() -> ExprNode:
        return BlockNode("sensing_mousedown", is_reporter=True)

    @staticmethod
    def mouse_x() -> ExprNode:
        return BlockNode("sensing_mousex", is_reporter=True)

    @staticmethod
    def mouse_y() -> ExprNode:
        return BlockNode("sensing_mousey", is_reporter=True)

    @staticmethod
    def set_drag_mode(mode: str = "draggable") -> BlockNode:
        return BlockNode("sensing_setdragmode", fields={"DRAG_MODE": [str(mode), None]})

    @staticmethod
    def loudness() -> ExprNode:
        return BlockNode("sensing_loudness", is_reporter=True)

    @staticmethod
    def timer() -> ExprNode:
        return BlockNode("sensing_timer", is_reporter=True)

    @staticmethod
    def reset_timer() -> BlockNode:
        return BlockNode("sensing_resettimer")

    @staticmethod
    def of(prop: str, target: str = "_stage_") -> ExprNode:
        return BlockNode(
            "sensing_of",
            inputs={"OBJECT": target},
            fields={"PROPERTY": [str(prop), None]},
            is_reporter=True,
        )

    @staticmethod
    def current(menu: str = "SECOND") -> ExprNode:
        return BlockNode("sensing_current", fields={"CURRENTMENU": [str(menu).upper(), None]}, is_reporter=True)

    @staticmethod
    def days_since_2000() -> ExprNode:
        return BlockNode("sensing_dayssince2000", is_reporter=True)

    @staticmethod
    def username() -> ExprNode:
        return BlockNode("sensing_username", is_reporter=True)

    # -- Operators ----------------------------------------------------------
    @staticmethod
    def add(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_add", inputs={"NUM1": a, "NUM2": b}, is_reporter=True)

    @staticmethod
    def sub(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_subtract", inputs={"NUM1": a, "NUM2": b}, is_reporter=True)

    @staticmethod
    def mul(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_multiply", inputs={"NUM1": a, "NUM2": b}, is_reporter=True)

    @staticmethod
    def div(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_divide", inputs={"NUM1": a, "NUM2": b}, is_reporter=True)

    @staticmethod
    def random(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_random", inputs={"FROM": a, "TO": b}, is_reporter=True)

    @staticmethod
    def gt(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_gt", inputs={"OPERAND1": a, "OPERAND2": b}, is_reporter=True)

    @staticmethod
    def lt(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_lt", inputs={"OPERAND1": a, "OPERAND2": b}, is_reporter=True)

    @staticmethod
    def eq(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_equals", inputs={"OPERAND1": a, "OPERAND2": b}, is_reporter=True)

    @staticmethod
    def gte(a: Any, b: Any) -> ExprNode:
        return _Builder.not_(_Builder.lt(a, b))

    @staticmethod
    def lte(a: Any, b: Any) -> ExprNode:
        return _Builder.not_(_Builder.gt(a, b))

    @staticmethod
    def neq(a: Any, b: Any) -> ExprNode:
        return _Builder.not_(_Builder.eq(a, b))

    @staticmethod
    def and_(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_and", inputs={"OPERAND1": ("__cond__", a), "OPERAND2": ("__cond__", b)}, is_reporter=True)

    @staticmethod
    def or_(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_or", inputs={"OPERAND1": ("__cond__", a), "OPERAND2": ("__cond__", b)}, is_reporter=True)

    @staticmethod
    def not_(a: Any) -> ExprNode:
        return BlockNode("operator_not", inputs={"OPERAND": ("__cond__", a)}, is_reporter=True)

    @staticmethod
    def join(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_join", inputs={"STRING1": a, "STRING2": b}, is_reporter=True)

    @staticmethod
    def letter_of(index: Any, text: Any) -> ExprNode:
        return BlockNode("operator_letter_of", inputs={"LETTER": index, "STRING": text}, is_reporter=True)

    @staticmethod
    def length(text: Any) -> ExprNode:
        return BlockNode("operator_length", inputs={"STRING": text}, is_reporter=True)

    @staticmethod
    def contains(text: Any, sub: Any) -> ExprNode:
        return BlockNode("operator_contains", inputs={"STRING1": text, "STRING2": sub}, is_reporter=True)

    @staticmethod
    def mod(a: Any, b: Any) -> ExprNode:
        return BlockNode("operator_mod", inputs={"NUM1": a, "NUM2": b}, is_reporter=True)

    @staticmethod
    def round_(num: Any) -> ExprNode:
        return BlockNode("operator_round", inputs={"NUM": num}, is_reporter=True)

    @staticmethod
    def mathop(op: str, num: Any) -> ExprNode:
        return BlockNode("operator_mathop", inputs={"NUM": num}, fields={"OPERATOR": [str(op), None]}, is_reporter=True)

    # -- Variables & Lists --------------------------------------------------
    @staticmethod
    def var(ref: VarRef | str, local: bool | None = None) -> VarRef:
        if isinstance(ref, VarRef):
            return ref
        return VarRef(str(ref), local=local)

    @staticmethod
    def set_var(ref: VarRef | str, value: Any) -> BlockNode:
        name, is_local = _norm_var_name(ref)
        return BlockNode("data_setvariableto", inputs={"VALUE": value}, fields={"VARIABLE": ("__var__", name, is_local)})

    @staticmethod
    def change_var(ref: VarRef | str, delta: Any) -> BlockNode:
        name, is_local = _norm_var_name(ref)
        return BlockNode("data_changevariableby", inputs={"VALUE": delta}, fields={"VARIABLE": ("__var__", name, is_local)})

    @staticmethod
    def show_var(ref: VarRef | str) -> BlockNode:
        name, is_local = _norm_var_name(ref)
        return BlockNode("data_showvariable", fields={"VARIABLE": ("__var__", name, is_local)})

    @staticmethod
    def hide_var(ref: VarRef | str) -> BlockNode:
        name, is_local = _norm_var_name(ref)
        return BlockNode("data_hidevariable", fields={"VARIABLE": ("__var__", name, is_local)})

    @staticmethod
    def list_val(ref: ListRef | str, local: bool | None = None) -> ListRef:
        if isinstance(ref, ListRef):
            return ref
        return ListRef(str(ref), local=local)

    @staticmethod
    def add_to_list(ref: ListRef | str, item: Any) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_addtolist", inputs={"ITEM": item}, fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def delete_of_list(ref: ListRef | str, index: Any) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_deleteoflist", inputs={"INDEX": index}, fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def delete_all_of_list(ref: ListRef | str) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_deletealloflist", fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def insert_at_list(ref: ListRef | str, index: Any, item: Any) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_insertatlist", inputs={"INDEX": index, "ITEM": item}, fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def replace_in_list(ref: ListRef | str, index: Any, item: Any) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_replaceitemoflist", inputs={"INDEX": index, "ITEM": item}, fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def item_of_list(ref: ListRef | str, index: Any) -> ExprNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_itemoflist", inputs={"INDEX": index}, fields={"LIST": ("__list__", name, is_local)}, is_reporter=True)

    @staticmethod
    def item_num_in_list(ref: ListRef | str, item: Any) -> ExprNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_itemnumoflist", inputs={"ITEM": item}, fields={"LIST": ("__list__", name, is_local)}, is_reporter=True)

    @staticmethod
    def length_of_list(ref: ListRef | str) -> ExprNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_lengthoflist", fields={"LIST": ("__list__", name, is_local)}, is_reporter=True)

    @staticmethod
    def list_contains(ref: ListRef | str, item: Any) -> ExprNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_listcontainsitem", inputs={"ITEM": item}, fields={"LIST": ("__list__", name, is_local)}, is_reporter=True)

    @staticmethod
    def show_list(ref: ListRef | str) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_showlist", fields={"LIST": ("__list__", name, is_local)})

    @staticmethod
    def hide_list(ref: ListRef | str) -> BlockNode:
        name, is_local = _norm_list_name(ref)
        return BlockNode("data_hidelist", fields={"LIST": ("__list__", name, is_local)})

    # -- Custom Blocks (My Blocks) ------------------------------------------
    @staticmethod
    def define(name: str, params: list[str | tuple[str, str]] | None = None, warp: bool = False) -> BlockNode:
        """Create a `procedures_definition` hat block with prototype & argument shadows.

        params items can be:
          - "x" -> string/number argument (%s)
          - ("flag", "bool") -> boolean argument (%b)
          - ("n", "str") -> string/number argument (%s)
        """
        norm_params: list[tuple[str, str]] = []
        for p in params or []:
            if isinstance(p, (tuple, list)) and len(p) >= 2:
                pname, ptype = str(p[0]), ("bool" if str(p[1]).startswith("b") else "str")
            elif isinstance(p, str) and p.startswith("?"):
                pname, ptype = p[1:], "bool"
            else:
                pname, ptype = str(p), "str"
            norm_params.append((pname, ptype))
        return BlockNode(
            "procedures_definition",
            _proc_meta={
                "kind": "define",
                "name": name,
                "params": norm_params,
                "warp": bool(warp),
            },
        )

    @staticmethod
    def call(name: str, *args: Any, param_types: list[str] | None = None, warp: bool = False) -> BlockNode:
        return BlockNode(
            "procedures_call",
            _proc_meta={
                "kind": "call",
                "name": name,
                "args": list(args),
                "param_types": param_types,
                "warp": bool(warp),
            },
        )

    @staticmethod
    def arg(name: str) -> ArgRef:
        return ArgRef(str(name), is_bool=False)

    @staticmethod
    def arg_bool(name: str) -> ArgRef:
        return ArgRef(str(name), is_bool=True)

    # -- Pen Extension ------------------------------------------------------
    @staticmethod
    def pen_clear() -> BlockNode:
        return BlockNode("pen_clear")

    @staticmethod
    def pen_stamp() -> BlockNode:
        return BlockNode("pen_stamp")

    @staticmethod
    def pen_down() -> BlockNode:
        return BlockNode("pen_penDown")

    @staticmethod
    def pen_up() -> BlockNode:
        return BlockNode("pen_penUp")

    @staticmethod
    def pen_set_color(hex_color: Any) -> BlockNode:
        return BlockNode("pen_setPenColorToColor", inputs={"COLOR": hex_color})

    @staticmethod
    def pen_change_param(param: str, value: Any) -> BlockNode:
        return BlockNode("pen_changePenColorParamBy", inputs={"COLOR_PARAM": param, "VALUE": value})

    @staticmethod
    def pen_set_param(param: str, value: Any) -> BlockNode:
        return BlockNode("pen_setPenColorParamTo", inputs={"COLOR_PARAM": param, "VALUE": value})

    @staticmethod
    def pen_change_size(delta: Any) -> BlockNode:
        return BlockNode("pen_changePenSizeBy", inputs={"SIZE": delta})

    @staticmethod
    def pen_set_size(size: Any) -> BlockNode:
        return BlockNode("pen_setPenSizeTo", inputs={"SIZE": size})

    # -- Raw Escape Hatch ---------------------------------------------------
    @staticmethod
    def raw(
        opcode: str,
        inputs: dict[str, Any] | None = None,
        fields: dict[str, Any] | None = None,
        mutation: dict[str, Any] | None = None,
        is_reporter: bool = False,
    ) -> BlockNode:
        return BlockNode(
            opcode=opcode,
            inputs=dict(inputs or {}),
            fields=dict(fields or {}),
            mutation=dict(mutation) if mutation else None,
            is_reporter=is_reporter,
        )


B = _Builder()


# ---------------------------------------------------------------------------
# AST Compiler (writes directly into a Target's blocks dict)
# ---------------------------------------------------------------------------

def _make_block_dict(opcode: str, parent: str | None, top_level: bool = False, x: float = 0, y: float = 0) -> dict[str, Any]:
    d: dict[str, Any] = {
        "opcode": opcode,
        "next": None,
        "parent": parent,
        "inputs": {},
        "fields": {},
        "shadow": False,
        "topLevel": top_level,
    }
    if top_level:
        d["x"] = x
        d["y"] = y
    return d


def _find_target_proc_proto(
    target_data: dict[str, Any],
    name: str,
    arg_count: int,
    param_types: list[str] | None = None,
) -> dict[str, Any] | None:
    """Find matching procedures_prototype mutation on a target by exact base name, arg count, and optional types."""
    norm_name = re.sub(r"\s+", " ", name).strip()
    want_ph = (
        ["%b" if str(pt).startswith("b") else "%s" for pt in param_types]
        if param_types and len(param_types) == arg_count
        else None
    )
    fallback: dict[str, Any] | None = None
    blocks = target_data.get("blocks", {})
    for b in blocks.values():
        if not isinstance(b, dict) or b.get("opcode") != "procedures_prototype":
            continue
        mut = b.get("mutation") or {}
        proccode = mut.get("proccode", "")
        if proccode == name and arg_count == 0:
            return mut
        base, placeholders = _split_proccode(proccode)
        if base == norm_name and len(placeholders) == arg_count:
            if want_ph is None or placeholders == want_ph:
                return mut
            if fallback is None:
                fallback = mut
    return fallback


def reconcile_procedures(target_data: dict[str, Any]) -> int:
    """Align every procedures_call's argumentids, input keys, bool slots, and warp with its matching prototype."""
    blocks = target_data.get("blocks", {})
    updated = 0
    for cid, b in list(blocks.items()):
        if not isinstance(b, dict) or b.get("opcode") != "procedures_call":
            continue
        mut = b.get("mutation")
        if not isinstance(mut, dict):
            continue
        pc = mut.get("proccode", "")
        try:
            old_ids = json.loads(mut.get("argumentids", "[]"))
        except Exception:
            continue
        if not isinstance(old_ids, list):
            continue
        base, placeholders = _split_proccode(pc)
        proto_mut = _find_target_proc_proto(target_data, base, len(placeholders))
        if not proto_mut:
            continue
        try:
            new_ids = json.loads(proto_mut.get("argumentids", "[]"))
        except Exception:
            continue
        if not isinstance(new_ids, list) or len(new_ids) != len(old_ids):
            continue
        _, proto_ph = _split_proccode(proto_mut.get("proccode", ""))
        new_warp = str(proto_mut.get("warp", "false")).lower()
        changed = (
            old_ids != new_ids
            or str(mut.get("warp", "false")).lower() != new_warp
            or mut.get("proccode") != proto_mut.get("proccode")
        )
        old_inputs = b.get("inputs", {})
        new_inputs: dict[str, Any] = {}
        for idx, (oid, nid) in enumerate(zip(old_ids, new_ids)):
            if oid not in old_inputs:
                continue
            iv = old_inputs[oid]
            is_bool = idx < len(proto_ph) and proto_ph[idx] == "%b"
            if is_bool and isinstance(iv, list) and len(iv) >= 2:
                if iv[0] == schema.INPUT_OBSCURED_SHADOW:
                    iv = [schema.INPUT_NO_SHADOW, iv[1]]
                    changed = True
                elif iv[0] == schema.INPUT_SHADOW and isinstance(iv[1], list) and len(iv[1]) >= 2 and iv[1][0] == schema.SUB_STRING and str(iv[1][1]).lower() in ("true", "false"):
                    eq_id = new_id("b_")
                    is_true = str(iv[1][1]).lower() == "true"
                    eq_blk = _make_block_dict("operator_equals", parent=cid, top_level=False)
                    eq_blk["inputs"] = {
                        "OPERAND1": [schema.INPUT_SHADOW, [schema.SUB_STRING, "1"]],
                        "OPERAND2": [schema.INPUT_SHADOW, [schema.SUB_STRING, "1" if is_true else "0"]],
                    }
                    blocks[eq_id] = eq_blk
                    iv = [schema.INPUT_NO_SHADOW, eq_id]
                    changed = True
            new_inputs[nid] = iv
        if changed:
            b["inputs"] = new_inputs
            mut["argumentids"] = proto_mut["argumentids"]
            mut["proccode"] = proto_mut["proccode"]
            mut["warp"] = new_warp
            updated += 1
    return updated


def compile_chain(
    target: "Target",
    nodes: list[BlockNode],
    parent_id: str | None = None,
    top_level: bool = False,
    x: float = 0,
    y: float = 0,
) -> str | None:
    """Compile a sequence of BlockNodes into target's blocks dict. Returns first block ID."""
    if not nodes:
        return None
    blocks = target.data.setdefault("blocks", {})
    first_id: str | None = None
    prev_id: str | None = None

    for idx, node in enumerate(nodes):
        if not isinstance(node, BlockNode):
            raise TypeError(f"Expected BlockNode in script chain, got {type(node).__name__}: {node!r}")
        if node._proc_meta and node._proc_meta.get("kind") == "define" and (not top_level or idx > 0):
            raise ValueError("B.define(...) can only be the first (top-level) block of a script")
        is_top = top_level and idx == 0
        par = None if is_top else (prev_id if idx > 0 else parent_id)
        bid = _compile_single_block(target, node, parent_id=par, top_level=is_top, x=x, y=y)
        if first_id is None:
            first_id = bid
        if prev_id is not None:
            blocks[prev_id]["next"] = bid
        prev_id = bid

    return first_id


def _compile_input_value(
    target: "Target",
    host_id: str,
    host_opcode: str,
    input_name: str,
    val: Any,
) -> list[Any]:
    blocks = target.data.setdefault("blocks", {})

    # Tagged tuples produced by Builder
    if isinstance(val, tuple) and len(val) >= 2 and isinstance(val[0], str) and val[0].startswith("__"):
        tag = val[0]
        if tag == "__stack__":
            stack_nodes = val[1]
            if not stack_nodes:
                return [schema.INPUT_NO_SHADOW, None]
            first = compile_chain(target, stack_nodes, parent_id=host_id, top_level=False)
            return [schema.INPUT_NO_SHADOW, first]
        if tag == "__cond__":
            cond = val[1]
            if cond is None:
                return [schema.INPUT_NO_SHADOW, None]
            if isinstance(cond, bool):
                expr = B.eq(1, 1) if cond else B.eq(1, 0)
                cid = _compile_single_block(target, expr, parent_id=host_id, top_level=False)
                return [schema.INPUT_NO_SHADOW, cid]
            if isinstance(cond, BlockNode):
                cid = _compile_single_block(target, cond, parent_id=host_id, top_level=False)
                return [schema.INPUT_NO_SHADOW, cid]
            if isinstance(cond, ArgRef):
                aid = _compile_arg_reporter(target, host_id, cond)
                return [schema.INPUT_NO_SHADOW, aid]
            if isinstance(cond, VarRef):
                vid, vname = target.resolve_or_create_var(cond.name, prefer_local=cond.local)
                # Boolean/CONDITION slots must use type 2 (no string shadow)
                return [schema.INPUT_NO_SHADOW, [schema.SUB_VARIABLE, vname, vid]]
            raise TypeError(f"Condition slot {input_name} expects boolean block/ArgRef/VarRef/bool, got {type(cond).__name__}")
        if tag == "__bc_in__":
            bc_val = val[1]
            if isinstance(bc_val, (BlockNode, VarRef, ListRef, ArgRef)):
                # Reuse an existing broadcast as obscured shadow without inventing phantom "message1"
                existing_bcs = target.project.stage.data.get("broadcasts", {})
                if existing_bcs:
                    ebid, ebname = next(iter(existing_bcs.items()))
                    shadow_bc: list[Any] = [schema.SUB_BROADCAST, ebname, ebid]
                else:
                    shadow_bc = [schema.SUB_STRING, ""]
                if isinstance(bc_val, BlockNode):
                    rid = _compile_single_block(target, bc_val, parent_id=host_id, top_level=False)
                    return [schema.INPUT_OBSCURED_SHADOW, rid, shadow_bc]
                if isinstance(bc_val, ArgRef):
                    aid = _compile_arg_reporter(target, host_id, bc_val)
                    return [schema.INPUT_OBSCURED_SHADOW, aid, shadow_bc]
                if isinstance(bc_val, VarRef):
                    vid, vname = target.resolve_or_create_var(bc_val.name, prefer_local=bc_val.local)
                    return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_VARIABLE, vname, vid], shadow_bc]
                lid, lname = target.resolve_or_create_list(bc_val.name, prefer_local=bc_val.local)
                return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_LIST, lname, lid], shadow_bc]
            bname, bid = target.project.add_broadcast(str(bc_val))
            return [schema.INPUT_SHADOW, [schema.SUB_BROADCAST, bname, bid]]

    # Shadow menu slot?
    menu_spec = schema.INPUT_SHADOW_MENUS.get((host_opcode, input_name))
    if menu_spec is not None:
        menu_op, menu_field = menu_spec
        if isinstance(val, (BlockNode, VarRef, ListRef, ArgRef)):
            shadow_id = new_id("m_")
            sd = _make_block_dict(menu_op, parent=host_id, top_level=False)
            sd["shadow"] = True
            default_val = _default_menu_value(target, menu_op)
            sd["fields"][menu_field] = [default_val, None]
            blocks[shadow_id] = sd
            if isinstance(val, BlockNode):
                rid = _compile_single_block(target, val, parent_id=host_id, top_level=False)
                return [schema.INPUT_OBSCURED_SHADOW, rid, shadow_id]
            if isinstance(val, ArgRef):
                aid = _compile_arg_reporter(target, host_id, val)
                return [schema.INPUT_OBSCURED_SHADOW, aid, shadow_id]
            if isinstance(val, VarRef):
                vid, vname = target.resolve_or_create_var(val.name, prefer_local=val.local)
                return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_VARIABLE, vname, vid], shadow_id]
            lid, lname = target.resolve_or_create_list(val.name, prefer_local=val.local)
            return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_LIST, lname, lid], shadow_id]
        else:
            shadow_id = new_id("m_")
            sd = _make_block_dict(menu_op, parent=host_id, top_level=False)
            sd["shadow"] = True
            sd["fields"][menu_field] = [str(val), None]
            blocks[shadow_id] = sd
            return [schema.INPUT_SHADOW, shadow_id]

    # Normal value slot
    sub = schema.default_subtype(host_opcode, input_name, val)
    default_lit = "" if sub == schema.SUB_STRING else ("0" if sub in (4, 5, 6, 7, 8) else ("#ff0000" if sub == 9 else ""))

    if isinstance(val, BlockNode):
        rid = _compile_single_block(target, val, parent_id=host_id, top_level=False)
        return [schema.INPUT_OBSCURED_SHADOW, rid, [sub, default_lit]]

    if isinstance(val, VarRef):
        vid, vname = target.resolve_or_create_var(val.name, prefer_local=val.local)
        return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_VARIABLE, vname, vid], [sub, default_lit]]

    if isinstance(val, ListRef):
        lid, lname = target.resolve_or_create_list(val.name, prefer_local=val.local)
        return [schema.INPUT_OBSCURED_SHADOW, [schema.SUB_LIST, lname, lid], [sub, default_lit]]

    if isinstance(val, ArgRef):
        aid = _compile_arg_reporter(target, host_id, val)
        return [schema.INPUT_OBSCURED_SHADOW, aid, [sub, default_lit]]

    # Raw already-encoded Scratch input array passed via B.raw()
    if isinstance(val, list) and len(val) in (2, 3) and val[0] in (1, 2, 3):
        return val

    if val is None:
        return [schema.INPUT_NO_SHADOW, None]

    # Literal primitive
    if sub == schema.SUB_COLOR:
        lit_str = _normalize_color(val)
    elif isinstance(val, bool):
        lit_str = "true" if val else "false"
    else:
        lit_str = str(val)
    return [schema.INPUT_SHADOW, [sub, lit_str]]


def _default_menu_value(target: "Target", menu_op: str) -> str:
    if menu_op == "looks_costume":
        cs = target.data.get("costumes", [])
        return cs[0]["name"] if cs else "costume1"
    if menu_op == "looks_backdrops":
        cs = target.project.stage.data.get("costumes", [])
        return cs[0]["name"] if cs else "backdrop1"
    if menu_op == "sound_sounds_menu":
        ss = target.data.get("sounds", [])
        return ss[0]["name"] if ss else "pop"
    if menu_op == "sensing_keyoptions":
        return "space"
    if menu_op == "sensing_touchingobjectmenu":
        return "_mouse_"
    if menu_op == "control_create_clone_of_menu":
        return "_myself_"
    if menu_op in ("motion_goto_menu", "motion_glideto_menu"):
        return "_random_"
    if menu_op == "motion_pointtowards_menu":
        return "_mouse_"
    if menu_op == "sensing_distancetomenu":
        return "_mouse_"
    if menu_op == "sensing_of_object_menu":
        return "_stage_"
    if menu_op == "pen_menu_colorParam":
        return "color"
    if menu_op == "music_menu_DRUM":
        return "1"
    if menu_op == "music_menu_INSTRUMENT":
        return "1"
    return ""


def _compile_arg_reporter(target: "Target", parent_id: str, arg: ArgRef) -> str:
    bid = new_id("a_")
    op = "argument_reporter_boolean" if arg.is_bool else "argument_reporter_string_number"
    d = _make_block_dict(op, parent=parent_id, top_level=False)
    d["fields"]["VALUE"] = [arg.name, None]
    target.data["blocks"][bid] = d
    return bid


def _compile_single_block(
    target: "Target",
    node: BlockNode,
    parent_id: str | None = None,
    top_level: bool = False,
    x: float = 0,
    y: float = 0,
) -> str:
    blocks = target.data.setdefault("blocks", {})

    # Special: procedures_definition
    if node._proc_meta and node._proc_meta["kind"] == "define":
        meta = node._proc_meta
        def_id = new_id("def_")
        proto_id = new_id("pro_")
        params: list[tuple[str, str]] = meta["params"]
        arg_ids = [f"arg_{i}_{uuid.uuid4().hex[:6]}" for i in range(len(params))]
        arg_names = [p[0] for p in params]
        arg_defaults = ["false" if p[1] == "bool" else "" for p in params]
        proccode = _format_proccode(meta["name"], params)

        proto_block = _make_block_dict("procedures_prototype", parent=def_id, top_level=False)
        proto_block["shadow"] = True
        proto_block["mutation"] = {
            "tagName": "mutation",
            "children": [],
            "proccode": proccode,
            "argumentids": json.dumps(arg_ids, ensure_ascii=False),
            "argumentnames": json.dumps(arg_names, ensure_ascii=False),
            "argumentdefaults": json.dumps(arg_defaults, ensure_ascii=False),
            "warp": "true" if meta["warp"] else "false",
        }
        for aid, (pname, ptype) in zip(arg_ids, params):
            rep_id = new_id("ar_")
            rep_op = "argument_reporter_boolean" if ptype == "bool" else "argument_reporter_string_number"
            rep_b = _make_block_dict(rep_op, parent=proto_id, top_level=False)
            rep_b["shadow"] = True
            rep_b["fields"]["VALUE"] = [pname, None]
            blocks[rep_id] = rep_b
            proto_block["inputs"][aid] = [schema.INPUT_SHADOW, rep_id]
        blocks[proto_id] = proto_block

        def_block = _make_block_dict("procedures_definition", parent=None, top_level=True, x=x, y=y)
        def_block["inputs"]["custom_block"] = [schema.INPUT_SHADOW, proto_id]
        blocks[def_id] = def_block
        return def_id

    # Special: procedures_call
    if node._proc_meta and node._proc_meta["kind"] == "call":
        meta = node._proc_meta
        args = meta["args"]
        matched_mut = _find_target_proc_proto(target.data, meta["name"], len(args), param_types=meta["param_types"])
        if matched_mut:
            proccode = matched_mut["proccode"]
            arg_ids = json.loads(matched_mut["argumentids"])
            warp = str(matched_mut.get("warp", "false")).lower()
        else:
            ptypes = meta["param_types"] or ["str"] * len(args)
            norm_params = [(f"arg{i}", "bool" if str(ptypes[i]).startswith("b") else "str") for i in range(len(args))]
            proccode = _format_proccode(meta["name"], norm_params)
            arg_ids = [f"arg_{i}" for i in range(len(args))]
            warp = "true" if meta["warp"] else "false"

        cid = new_id("call_")
        cblock = _make_block_dict("procedures_call", parent=parent_id, top_level=top_level, x=x, y=y)
        cblock["mutation"] = {
            "tagName": "mutation",
            "children": [],
            "proccode": proccode,
            "argumentids": json.dumps(arg_ids, ensure_ascii=False),
            "warp": warp,
        }
        blocks[cid] = cblock
        # Determine bool vs str slots from proccode
        placeholders = re.findall(r"%[sb]", proccode)
        for i, (aid, aval) in enumerate(zip(arg_ids, args)):
            is_bool = i < len(placeholders) and placeholders[i] == "%b"
            if is_bool:
                cblock["inputs"][aid] = _compile_input_value(target, cid, "procedures_call", aid, ("__cond__", aval))
            else:
                cblock["inputs"][aid] = _compile_input_value(target, cid, "procedures_call", aid, aval)
        return cid

    # Regular block
    bid = new_id("b_")
    bdict = _make_block_dict(node.opcode, parent=parent_id, top_level=top_level, x=x, y=y)
    if node.mutation is not None:
        bdict["mutation"] = json.loads(json.dumps(node.mutation))
    blocks[bid] = bdict

    # Fields
    for fname, fval in node.fields.items():
        if isinstance(fval, tuple) and len(fval) >= 2 and isinstance(fval[0], str):
            tag = fval[0]
            if tag == "__var__":
                vname, is_local = fval[1], fval[2] if len(fval) > 2 else False
                vid, resolved_name = target.resolve_or_create_var(vname, prefer_local=is_local)
                bdict["fields"][fname] = [resolved_name, vid]
            elif tag == "__list__":
                lname, is_local = fval[1], fval[2] if len(fval) > 2 else False
                lid, resolved_name = target.resolve_or_create_list(lname, prefer_local=is_local)
                bdict["fields"][fname] = [resolved_name, lid]
            elif tag == "__bc__":
                bname, bcid = target.project.add_broadcast(fval[1])
                bdict["fields"][fname] = [bname, bcid]
            else:
                bdict["fields"][fname] = list(fval)
        else:
            bdict["fields"][fname] = list(fval) if isinstance(fval, (list, tuple)) else [str(fval), None]

    # Inputs
    for iname, ival in node.inputs.items():
        bdict["inputs"][iname] = _compile_input_value(target, bid, node.opcode, iname, ival)

    return bid


# ---------------------------------------------------------------------------
# Declarative JSON Spec Compiler
# ---------------------------------------------------------------------------

def _spec_body_to_nodes(raw: Any) -> list[BlockNode]:
    """Normalize a JSON spec C-block body (list of stmts, single stmt, or dict op)."""
    if raw is None:
        return []
    if isinstance(raw, dict):
        return [_eval_spec_expr(raw)]
    if isinstance(raw, list):
        if not raw:
            return []
        # Single statement form like ["move", 10] instead of [["move", 10]]
        if isinstance(raw[0], str):
            return [_eval_spec_expr(raw)]
        return [_eval_spec_expr(s) for s in raw]
    return [_eval_spec_expr(raw)]


def _order_define_first(scripts: list[Any]) -> list[Any]:
    """Sort custom block `define` scripts ahead of callers for both list and dict spec forms."""
    defs = []
    others = []
    for sc in scripts:
        if sc and isinstance(sc, list):
            head = sc[0]
            is_def = (
                (isinstance(head, list) and head and head[0] == "define")
                or (isinstance(head, dict) and head.get("op") == "define")
            )
            if is_def:
                defs.append(sc)
                continue
        others.append(sc)
    return defs + others


def _eval_spec_expr(val: Any) -> Any:
    """Recursively convert a JSON spec expression into BlockNode / VarRef / ListRef / ArgRef / literal."""
    if isinstance(val, dict):
        if "var" in val:
            return VarRef(str(val["var"]), local=val.get("local"))
        if "list" in val:
            return ListRef(str(val["list"]), local=val.get("local"))
        if "arg" in val:
            return ArgRef(str(val["arg"]), is_bool=bool(val.get("bool", False)))
        if "op" in val:
            op = val["op"]
            args = [_eval_spec_expr(a) for a in val.get("args", [])]
            kwargs = {k: _eval_spec_expr(v) for k, v in val.get("kwargs", {}).items()}
            fn = getattr(B, op, None)
            if fn is None:
                raise ValueError(f"Unknown builder operation in JSON spec: {op!r}")
            return fn(*args, **kwargs)
        return val
    if isinstance(val, list) and val and isinstance(val[0], str):
        op = val[0]
        # Special control blocks that take nested lists of statements (or single stmt/dict)
        if op == "forever" and len(val) >= 2:
            if len(val) == 2:
                body = _spec_body_to_nodes(val[1])
            else:
                body = [_eval_spec_expr(s) for s in val[1:]]
            return B.forever(*body)
        if op in ("repeat_until", "repeat") and len(val) >= 2:
            cond_or_times = _eval_spec_expr(val[1])
            if len(val) == 3:
                body = _spec_body_to_nodes(val[2])
            else:
                body = [_eval_spec_expr(s) for s in val[2:]]
            return B.repeat(cond_or_times, *body) if op == "repeat" else B.repeat_until(cond_or_times, *body)
        if op == "if_" and len(val) >= 2:
            cond = _eval_spec_expr(val[1])
            if len(val) == 3:
                body = _spec_body_to_nodes(val[2])
            else:
                body = [_eval_spec_expr(s) for s in val[2:]]
            return B.if_(cond, *body)
        if op == "if_else" and len(val) >= 4:
            cond = _eval_spec_expr(val[1])
            then_b = _spec_body_to_nodes(val[2])
            else_b = _spec_body_to_nodes(val[3])
            return B.if_else(cond, then_b, else_b)
        if op == "define":
            # ["define", name, params?, warp?]
            name = val[1]
            params = val[2] if len(val) >= 3 else []
            norm_p = [tuple(p) if isinstance(p, list) else p for p in params]
            warp = bool(val[3]) if len(val) >= 4 else False
            return B.define(name, params=norm_p, warp=warp)
        fn = getattr(B, op, None)
        if fn is None:
            raise ValueError(f"Unknown builder operation in JSON spec: {op!r}")
        return fn(*[_eval_spec_expr(a) for a in val[1:]])
    return val


def compile_spec(spec: dict[str, Any]) -> "ScratchProject":
    """Compile a declarative JSON dict into a complete ScratchProject."""
    from .project import ScratchProject

    stage_spec = spec.get("stage", {})
    backdrop = stage_spec.get("backdrop", "sky")
    project = ScratchProject.new(
        backdrop=backdrop,
        backdrop_color=stage_spec.get("color"),
        backdrop_accent=stage_spec.get("accent"),
        backdrop_label=stage_spec.get("label", ""),
        backdrop_subtitle=stage_spec.get("subtitle", ""),
    )

    # Extra stage backdrops
    for bd in stage_spec.get("backdrops", []):
        if isinstance(bd, str):
            project.stage.add_backdrop_preset(bd, name=bd)
        elif isinstance(bd, dict):
            project.stage.add_backdrop_preset(
                bd.get("preset", "blank"),
                name=bd.get("name"),
                color=bd.get("color"),
                accent=bd.get("accent"),
                label=bd.get("label", ""),
                subtitle=bd.get("subtitle", ""),
            )

    # Stage sounds
    for snd in stage_spec.get("sounds", []):
        if isinstance(snd, str):
            project.stage.add_sound_preset(snd, name=snd)
        elif isinstance(snd, dict):
            project.stage.add_sound_preset(snd.get("preset", "pop"), name=snd.get("name"))

    # Global vars / lists / broadcasts
    for v in spec.get("variables", []):
        if isinstance(v, str):
            project.add_var(v, 0)
        elif isinstance(v, dict):
            project.add_var(
                v["name"],
                value=v.get("value", 0),
                show=bool(v.get("show", False)),
                mode=v.get("mode", "default"),
                x=v.get("x"),
                y=v.get("y"),
                slider_min=v.get("slider_min", 0),
                slider_max=v.get("slider_max", 100),
            )
    for lst in spec.get("lists", []):
        if isinstance(lst, str):
            project.add_list(lst, [])
        elif isinstance(lst, dict):
            project.add_list(
                lst["name"],
                items=lst.get("items", []),
                show=bool(lst.get("show", False)),
                x=lst.get("x"),
                y=lst.get("y"),
                width=lst.get("width", 120),
                height=lst.get("height", 200),
            )
    for bc in spec.get("broadcasts", []):
        project.add_broadcast(str(bc))

    # Stage scripts (compile define first)
    for script in _order_define_first(stage_spec.get("scripts", [])):
        nodes = [_eval_spec_expr(s) for s in script]
        project.stage.add_script(*nodes)
    reconcile_procedures(project.stage.data)

    # Sprites
    for sp_spec in spec.get("sprites", []):
        sp = project.add_sprite(
            name=sp_spec["name"],
            x=sp_spec.get("x", 0),
            y=sp_spec.get("y", 0),
            size=sp_spec.get("size", 100),
            direction=sp_spec.get("direction", 90),
            visible=bool(sp_spec.get("visible", True)),
            rotation_style=sp_spec.get("rotation_style", "all around"),
            draggable=bool(sp_spec.get("draggable", False)),
            costume=sp_spec.get("costume"),
            costume_color=sp_spec.get("costume_color"),
            costume_accent=sp_spec.get("costume_accent"),
            costume_label=sp_spec.get("costume_label", ""),
            costume_size=sp_spec.get("costume_size", 64),
        )
        for c in sp_spec.get("costumes", []):
            if isinstance(c, str):
                sp.add_costume_preset(c, name=c)
            elif isinstance(c, dict):
                if "svg" in c:
                    sp.add_costume_svg(c["name"], c["svg"], c.get("center_x"), c.get("center_y"))
                else:
                    sp.add_costume_preset(
                        c.get("preset", "circle"),
                        name=c.get("name"),
                        color=c.get("color"),
                        accent=c.get("accent"),
                        size=c.get("size", 64),
                        width=c.get("width"),
                        height=c.get("height"),
                        label=c.get("label", ""),
                    )
        for snd in sp_spec.get("sounds", []):
            if isinstance(snd, str):
                sp.add_sound_preset(snd, name=snd)
            elif isinstance(snd, dict):
                sp.add_sound_preset(snd.get("preset", "pop"), name=snd.get("name"))
        for v in sp_spec.get("variables", []):
            if isinstance(v, str):
                sp.add_var(v, 0)
            elif isinstance(v, dict):
                sp.add_var(
                    v["name"],
                    value=v.get("value", 0),
                    show=bool(v.get("show", False)),
                    mode=v.get("mode", "default"),
                    x=v.get("x"),
                    y=v.get("y"),
                    slider_min=v.get("slider_min", 0),
                    slider_max=v.get("slider_max", 100),
                )
        for lst in sp_spec.get("lists", []):
            if isinstance(lst, str):
                sp.add_list(lst, [])
            elif isinstance(lst, dict):
                sp.add_list(
                    lst["name"],
                    items=lst.get("items", []),
                    show=bool(lst.get("show", False)),
                    x=lst.get("x"),
                    y=lst.get("y"),
                    width=lst.get("width", 120),
                    height=lst.get("height", 200),
                )

        # Compile define scripts first so procedures_call can match prototypes
        for script in _order_define_first(sp_spec.get("scripts", [])):
            nodes = [_eval_spec_expr(s) for s in script]
            sp.add_script(*nodes)
        reconcile_procedures(sp.data)

    project.sync_extensions()
    project.auto_layout()
    return project
