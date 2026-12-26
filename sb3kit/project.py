"""ScratchProject & Target: load, create, edit, patch, auto-layout, and atomically save .sb3 files."""

from __future__ import annotations

import copy
import io
import json
import os
import re
import shutil
import struct
import tempfile
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from . import assets, builder, schema


def _png_dimensions(raw: bytes) -> tuple[int, int] | None:
    if len(raw) >= 24 and raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        w, h = struct.unpack(">II", raw[16:24])
        if w > 0 and h > 0:
            return w, h
    return None


def _backup_path(p: Path) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return p.with_name(f"{p.stem}_backup_{ts}{p.suffix}")


def _uid(prefix: str = "") -> str:
    s = uuid.uuid4().hex[:16]
    return f"{prefix}{s}" if prefix else s


class Target:
    """Wrapper around a Scratch Stage or Sprite target dict."""

    def __init__(self, project: "ScratchProject", data: dict[str, Any]):
        self.project = project
        self.data = data

    @property
    def name(self) -> str:
        return self.data.get("name", "")

    @property
    def is_stage(self) -> bool:
        return bool(self.data.get("isStage", False))

    @property
    def blocks(self) -> dict[str, Any]:
        return self.data.setdefault("blocks", {})

    # -- Variables / Lists --------------------------------------------------
    def add_var(
        self,
        name: str,
        value: Any = 0,
        show: bool = False,
        mode: str = "default",
        x: int | None = None,
        y: int | None = None,
        slider_min: float = 0,
        slider_max: float = 100,
    ) -> builder.VarRef:
        vars_dict = self.data.setdefault("variables", {})
        var_id: str | None = None
        for vid, vdef in vars_dict.items():
            if isinstance(vdef, list) and vdef and vdef[0] == name:
                var_id = vid
                break
        if var_id is None:
            var_id = _uid("v_")
            vars_dict[var_id] = [name, value]
        if show:
            self.project.ensure_monitor(
                item_id=var_id,
                opcode="data_variable",
                name=name,
                param_key="VARIABLE",
                sprite_name=None if self.is_stage else self.name,
                value=value,
                mode=mode,
                x=x,
                y=y,
                slider_min=slider_min,
                slider_max=slider_max,
            )
        return builder.VarRef(name, local=not self.is_stage)

    def add_list(
        self,
        name: str,
        items: list[Any] | None = None,
        show: bool = False,
        x: int | None = None,
        y: int | None = None,
        width: int = 120,
        height: int = 200,
    ) -> builder.ListRef:
        lists_dict = self.data.setdefault("lists", {})
        list_id: str | None = None
        for lid, ldef in lists_dict.items():
            if isinstance(ldef, list) and ldef and ldef[0] == name:
                list_id = lid
                break
        if list_id is None:
            list_id = _uid("l_")
            lists_dict[list_id] = [name, list(items or [])]
        if show:
            self.project.ensure_monitor(
                item_id=list_id,
                opcode="data_listcontents",
                name=name,
                param_key="LIST",
                sprite_name=None if self.is_stage else self.name,
                value=list(items or []),
                mode="list",
                x=x,
                y=y,
                width=width,
                height=height,
            )
        return builder.ListRef(name, local=not self.is_stage)

    def resolve_or_create_var(self, name: str, prefer_local: bool | None = None) -> tuple[str, str]:
        # Explicit global scope (e.g. VarRef returned by Stage.add_var): check Stage first
        if prefer_local is False and not self.is_stage:
            for vid, vdef in self.project.stage.data.get("variables", {}).items():
                if isinstance(vdef, list) and vdef and vdef[0] == name:
                    return vid, vdef[0]
        # Local target
        for vid, vdef in self.data.get("variables", {}).items():
            if isinstance(vdef, list) and vdef and vdef[0] == name:
                return vid, vdef[0]
        # Stage global fallback
        if not self.is_stage:
            for vid, vdef in self.project.stage.data.get("variables", {}).items():
                if isinstance(vdef, list) and vdef and vdef[0] == name:
                    return vid, vdef[0]
        # Auto-create
        if prefer_local is True and not self.is_stage:
            self.add_var(name, 0)
            return self.resolve_or_create_var(name, prefer_local=True)
        self.project.stage.add_var(name, 0)
        return self.resolve_or_create_var(name, prefer_local=False)

    def resolve_or_create_list(self, name: str, prefer_local: bool | None = None) -> tuple[str, str]:
        if prefer_local is False and not self.is_stage:
            for lid, ldef in self.project.stage.data.get("lists", {}).items():
                if isinstance(ldef, list) and ldef and ldef[0] == name:
                    return lid, ldef[0]
        for lid, ldef in self.data.get("lists", {}).items():
            if isinstance(ldef, list) and ldef and ldef[0] == name:
                return lid, ldef[0]
        if not self.is_stage:
            for lid, ldef in self.project.stage.data.get("lists", {}).items():
                if isinstance(ldef, list) and ldef and ldef[0] == name:
                    return lid, ldef[0]
        if prefer_local is True and not self.is_stage:
            self.add_list(name, [])
            return self.resolve_or_create_list(name, prefer_local=True)
        self.project.stage.add_list(name, [])
        return self.resolve_or_create_list(name, prefer_local=False)

    # -- Costumes / Backdrops / Sounds --------------------------------------
    def add_costume_svg(
        self,
        name: str,
        svg_data: bytes | str,
        center_x: float | None = None,
        center_y: float | None = None,
    ) -> dict[str, Any]:
        raw = svg_data.encode("utf-8") if isinstance(svg_data, str) else svg_data
        asset_id = assets.md5_hex(raw)
        md5ext = f"{asset_id}.svg"
        if center_x is None or center_y is None:
            w, h = assets.svg_dimensions(raw)
            center_x = w / 2 if center_x is None else center_x
            center_y = h / 2 if center_y is None else center_y
        self.project.assets[md5ext] = raw
        entry = {
            "name": name,
            "bitmapResolution": 1,
            "dataFormat": "svg",
            "assetId": asset_id,
            "md5ext": md5ext,
            "rotationCenterX": center_x,
            "rotationCenterY": center_y,
        }
        self.data.setdefault("costumes", []).append(entry)
        return entry

    def add_costume_preset(self, preset: str, name: str | None = None, **kwargs) -> dict[str, Any]:
        svg_bytes, cx, cy = assets.make_sprite_svg(preset, **kwargs)
        return self.add_costume_svg(name or preset, svg_bytes, cx, cy)

    def add_backdrop_preset(self, preset: str, name: str | None = None, **kwargs) -> dict[str, Any]:
        svg_bytes, cx, cy = assets.make_backdrop_svg(preset, **kwargs)
        return self.add_costume_svg(name or preset, svg_bytes, cx, cy)

    def add_costume_file(
        self,
        name: str,
        filepath: str | Path,
        center_x: float | None = None,
        center_y: float | None = None,
        bitmap_resolution: int | None = None,
    ) -> dict[str, Any]:
        p = Path(filepath)
        raw = p.read_bytes()
        ext = p.suffix.lstrip(".").lower()
        asset_id = assets.md5_hex(raw)
        md5ext = f"{asset_id}.{ext}"
        self.project.assets[md5ext] = raw
        if ext == "svg":
            if center_x is None or center_y is None:
                w, h = assets.svg_dimensions(raw)
                center_x = w / 2 if center_x is None else center_x
                center_y = h / 2 if center_y is None else center_y
            br = 1 if bitmap_resolution is None else bitmap_resolution
        else:
            br = 2 if bitmap_resolution is None else bitmap_resolution
            dims = _png_dimensions(raw) if ext == "png" else None
            if dims:
                center_x = dims[0] / 2 if center_x is None else center_x
                center_y = dims[1] / 2 if center_y is None else center_y
            else:
                center_x = 0 if center_x is None else center_x
                center_y = 0 if center_y is None else center_y
        entry = {
            "name": name,
            "bitmapResolution": br,
            "dataFormat": ext,
            "assetId": asset_id,
            "md5ext": md5ext,
            "rotationCenterX": center_x,
            "rotationCenterY": center_y,
        }
        self.data.setdefault("costumes", []).append(entry)
        return entry

    def add_sound_wav(self, name: str, wav_bytes: bytes) -> dict[str, Any]:
        asset_id = assets.md5_hex(wav_bytes)
        md5ext = f"{asset_id}.wav"
        rate, sample_count = assets.wav_info(wav_bytes)
        self.project.assets[md5ext] = wav_bytes
        entry = {
            "name": name,
            "assetId": asset_id,
            "dataFormat": "wav",
            "format": "",
            "rate": rate,
            "sampleCount": sample_count,
            "md5ext": md5ext,
        }
        self.data.setdefault("sounds", []).append(entry)
        return entry

    def add_sound_preset(self, preset: str, name: str | None = None) -> dict[str, Any]:
        wav = assets.make_sound_preset(preset)
        return self.add_sound_wav(name or preset, wav)

    def add_sound_file(self, name: str, filepath: str | Path) -> dict[str, Any]:
        p = Path(filepath)
        raw = p.read_bytes()
        ext = p.suffix.lstrip(".").lower()
        if ext == "wav":
            return self.add_sound_wav(name, raw)
        asset_id = assets.md5_hex(raw)
        md5ext = f"{asset_id}.{ext}"
        self.project.assets[md5ext] = raw
        entry = {
            "name": name,
            "assetId": asset_id,
            "dataFormat": ext,
            "rate": 44100,
            "sampleCount": 0,
            "md5ext": md5ext,
        }
        self.data.setdefault("sounds", []).append(entry)
        return entry

    # -- Script Authoring ---------------------------------------------------
    def add_script(self, *nodes: builder.BlockNode, x: float | None = None, y: float | None = None) -> str:
        if len(nodes) == 1 and isinstance(nodes[0], (list, tuple)):
            nodes = tuple(nodes[0])
        if not nodes:
            raise ValueError("add_script requires at least one BlockNode")
        if x is None or y is None:
            sx, sy = self._next_script_pos()
            x = sx if x is None else x
            y = sy if y is None else y
        first_id = builder.compile_chain(self, list(nodes), parent_id=None, top_level=True, x=x, y=y)
        self.project.sync_extensions()
        return first_id or ""

    def _next_script_pos(self) -> tuple[float, float]:
        ys = [
            b.get("y") for b in self.blocks.values()
            if isinstance(b, dict) and b.get("topLevel") and isinstance(b.get("y"), (int, float))
        ]
        if not ys:
            return 40, 40
        return 40, max(ys) + 220

    # -- Surgical Inspection & Patching on Existing Targets -----------------
    def list_scripts(self) -> list[dict[str, Any]]:
        from .decompiler import _summarize_block

        result: list[dict[str, Any]] = []
        blocks = self.blocks
        for bid, b in blocks.items():
            if not isinstance(b, dict) or not b.get("topLevel"):
                continue
            count = 0
            cur = bid
            seen: set[str] = set()
            while cur and cur not in seen and isinstance(blocks.get(cur), dict):
                seen.add(cur)
                count += 1
                cur = blocks[cur].get("next")
            result.append({
                "id": bid,
                "opcode": b.get("opcode", ""),
                "summary": _summarize_block(blocks, bid),
                "chain_length": count,
                "x": b.get("x", 0),
                "y": b.get("y", 0),
            })
        return result

    def find_blocks(
        self,
        opcode: str | None = None,
        field_name: str | None = None,
        field_value: str | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        matches: list[tuple[str, dict[str, Any]]] = []
        for bid, b in self.blocks.items():
            if not isinstance(b, dict):
                continue
            if opcode and b.get("opcode") != opcode:
                continue
            if field_name or field_value is not None:
                fields = b.get("fields", {})
                hit = False
                for fn, fv in fields.items():
                    if field_name and fn != field_name:
                        continue
                    cur_val = fv[0] if isinstance(fv, list) and fv else fv
                    if field_value is None or str(cur_val) == str(field_value):
                        hit = True
                        break
                if not hit:
                    continue
            matches.append((bid, b))
        return matches

    def _collect_subtree_ids(self, block_id: str, include_next: bool = True) -> set[str]:
        blocks = self.blocks
        collected: set[str] = set()
        stack = [block_id]
        while stack:
            cur = stack.pop()
            if not cur or cur in collected or cur not in blocks:
                continue
            collected.add(cur)
            b = blocks[cur]
            if not isinstance(b, dict):
                continue
            if include_next or cur != block_id:
                nxt = b.get("next")
                if isinstance(nxt, str):
                    stack.append(nxt)
            for ival in b.get("inputs", {}).values():
                if not isinstance(ival, list):
                    continue
                for elem in ival[1:]:
                    if isinstance(elem, str) and elem in blocks:
                        stack.append(elem)
        return collected

    def remove_script(self, top_block_id: str) -> int:
        """Delete a top-level script and all blocks owned by it. Returns deleted count."""
        return self.remove_block_subtree(top_block_id, include_next=True)

    def remove_block_subtree(self, block_id: str, include_next: bool = False) -> int:
        """Remove a block and its owned input/substack/shadow descendants cleanly.

        If include_next=False (default), splices parent -> next seamlessly.
        """
        blocks = self.blocks
        if block_id not in blocks:
            return 0
        b = blocks[block_id]
        if not isinstance(b, dict):
            del blocks[block_id]
            return 1

        parent_id = b.get("parent")
        raw_next = None if include_next else b.get("next")
        next_id = raw_next if (isinstance(raw_next, str) and raw_next != block_id and raw_next in blocks) else None
        spliced_into_parent = False

        if parent_id and isinstance(blocks.get(parent_id), dict):
            p = blocks[parent_id]
            if p.get("next") == block_id:
                p["next"] = next_id
                spliced_into_parent = next_id is not None
            else:
                for iname, ival in list(p.get("inputs", {}).items()):
                    if not isinstance(ival, list) or len(ival) < 2:
                        continue
                    if ival[1] == block_id:
                        if next_id and iname in ("SUBSTACK", "SUBSTACK2"):
                            p["inputs"][iname] = [schema.INPUT_NO_SHADOW, next_id]
                            spliced_into_parent = True
                        elif len(ival) >= 3 and ival[0] == schema.INPUT_OBSCURED_SHADOW:
                            p["inputs"][iname] = [schema.INPUT_SHADOW, ival[2]]
                        else:
                            p["inputs"][iname] = [schema.INPUT_NO_SHADOW, None]
                    elif len(ival) >= 3 and ival[2] == block_id:
                        p["inputs"][iname] = [schema.INPUT_NO_SHADOW, ival[1]]
        elif parent_id is None and next_id:
            spliced_into_parent = True

        if spliced_into_parent and next_id and isinstance(blocks.get(next_id), dict):
            blocks[next_id]["parent"] = parent_id
            if parent_id is None:
                blocks[next_id]["topLevel"] = True
                blocks[next_id].setdefault("x", b.get("x", 40))
                blocks[next_id].setdefault("y", b.get("y", 40))

        to_delete = self._collect_subtree_ids(block_id, include_next=include_next)
        if spliced_into_parent and next_id:
            protected = self._collect_subtree_ids(next_id, include_next=True)
            protected.discard(block_id)
            to_delete -= protected
        for did in to_delete:
            blocks.pop(did, None)
        return len(to_delete)

    def append_to_script(self, top_block_id: str, *nodes: builder.BlockNode) -> str:
        """Append compiled nodes to the tail of the script starting at top_block_id."""
        if len(nodes) == 1 and isinstance(nodes[0], (list, tuple)):
            nodes = tuple(nodes[0])
        blocks = self.blocks
        if top_block_id not in blocks:
            raise KeyError(f"Block {top_block_id!r} not found in target {self.name!r}")
        cur = top_block_id
        seen: set[str] = set()
        while True:
            seen.add(cur)
            nxt = blocks[cur].get("next")
            if not nxt or nxt in seen or nxt not in blocks:
                break
            cur = nxt
        first_new = builder.compile_chain(self, list(nodes), parent_id=cur, top_level=False)
        blocks[cur]["next"] = first_new
        self.project.sync_extensions()
        return first_new or ""

    def insert_after(self, block_id: str, *nodes: builder.BlockNode) -> str:
        """Splice compiled nodes right after block_id, preserving the old next chain."""
        if len(nodes) == 1 and isinstance(nodes[0], (list, tuple)):
            nodes = tuple(nodes[0])
        blocks = self.blocks
        if block_id not in blocks:
            raise KeyError(f"Block {block_id!r} not found in target {self.name!r}")
        old_next = blocks[block_id].get("next")
        first_new = builder.compile_chain(self, list(nodes), parent_id=block_id, top_level=False)
        blocks[block_id]["next"] = first_new
        if first_new and old_next and old_next in blocks:
            tail = first_new
            seen: set[str] = set()
            while blocks[tail].get("next") and tail not in seen:
                seen.add(tail)
                nxt = blocks[tail]["next"]
                if nxt not in blocks:
                    break
                tail = nxt
            blocks[tail]["next"] = old_next
            blocks[old_next]["parent"] = tail
        self.project.sync_extensions()
        return first_new or ""

    def replace_input(self, block_id: str, input_name: str, new_value: Any) -> None:
        """Replace an input slot on block_id, compiling new_value safely before removing old children."""
        blocks = self.blocks
        if block_id not in blocks:
            raise KeyError(f"Block {block_id!r} not found in target {self.name!r}")
        b = blocks[block_id]
        op = b.get("opcode", "")
        old = b.setdefault("inputs", {}).get(input_name)

        is_bool_slot = input_name == "CONDITION" or (
            op in ("operator_and", "operator_or") and input_name in ("OPERAND1", "OPERAND2")
        ) or (op == "operator_not" and input_name == "OPERAND")
        if op == "procedures_call" and isinstance(b.get("mutation"), dict):
            mut = b["mutation"]
            try:
                aids = json.loads(mut.get("argumentids", "[]"))
                phs = re.findall(r"%[sb]", mut.get("proccode", ""))
                if input_name in aids:
                    idx = aids.index(input_name)
                    if idx < len(phs) and phs[idx] == "%b":
                        is_bool_slot = True
            except Exception:
                pass

        if input_name in ("SUBSTACK", "SUBSTACK2"):
            val = ("__stack__", builder._as_block_list(new_value))
        elif is_bool_slot:
            val = ("__cond__", new_value)
        elif op in ("event_broadcast", "event_broadcastandwait") and input_name == "BROADCAST_INPUT":
            val = ("__bc_in__", new_value)
        else:
            val = new_value

        old_ids = set(blocks.keys())
        old_vars = dict(self.data.get("variables", {}))
        old_lists = dict(self.data.get("lists", {}))
        old_stage_vars = dict(self.project.stage.data.get("variables", {}))
        old_stage_lists = dict(self.project.stage.data.get("lists", {}))
        old_stage_bcs = dict(self.project.stage.data.get("broadcasts", {}))
        try:
            new_compiled = builder._compile_input_value(self, block_id, op, input_name, val)
        except Exception:
            for k in list(blocks.keys()):
                if k not in old_ids:
                    blocks.pop(k, None)
            self.data["variables"] = old_vars
            self.data["lists"] = old_lists
            self.project.stage.data["variables"] = old_stage_vars
            self.project.stage.data["lists"] = old_stage_lists
            self.project.stage.data["broadcasts"] = old_stage_bcs
            raise

        if isinstance(old, list):
            for elem in old[1:]:
                if isinstance(elem, str) and elem in blocks and elem in old_ids:
                    for did in self._collect_subtree_ids(elem, include_next=True):
                        if did in old_ids:
                            blocks.pop(did, None)
        b["inputs"][input_name] = new_compiled
        self.project.sync_extensions()

    def set_field(self, block_id: str, field_name: str, value: Any) -> None:
        """Set a field on block_id (or on its un-obscured shadow menu block)."""
        blocks = self.blocks
        if block_id not in blocks:
            raise KeyError(f"Block {block_id!r} not found in target {self.name!r}")
        b = blocks[block_id]
        if field_name in b.get("fields", {}):
            if field_name == "VARIABLE":
                vname, is_local = builder._norm_var_name(value)
                vid, resolved = self.resolve_or_create_var(vname, prefer_local=is_local)
                b["fields"][field_name] = [resolved, vid]
            elif field_name == "LIST":
                lname, is_local = builder._norm_list_name(value)
                lid, resolved = self.resolve_or_create_list(lname, prefer_local=is_local)
                b["fields"][field_name] = [resolved, lid]
            elif field_name == "BROADCAST_OPTION":
                bname, bcid = self.project.add_broadcast(str(value))
                b["fields"][field_name] = [bname, bcid]
            else:
                old = b["fields"][field_name]
                b["fields"][field_name] = [str(value), old[1] if isinstance(old, list) and len(old) > 1 else None]
            return
        menu_spec = schema.INPUT_SHADOW_MENUS.get((b.get("opcode", ""), field_name))
        if menu_spec and field_name in b.get("inputs", {}):
            ival = b["inputs"][field_name]
            if isinstance(ival, list):
                if ival[0] == schema.INPUT_OBSCURED_SHADOW:
                    raise ValueError(
                        f"Input {field_name!r} on block {block_id!r} is obscured by a reporter block; "
                        f"use replace_input() instead of set_field()"
                    )
                for elem in ival[1:]:
                    if isinstance(elem, str) and isinstance(blocks.get(elem), dict) and blocks[elem].get("shadow"):
                        blocks[elem]["fields"][menu_spec[1]] = [str(value), None]
                        return
        raise KeyError(f"Field {field_name!r} not found on block {block_id!r} ({b.get('opcode')})")


class ScratchProject:
    """High-level wrapper over a Scratch 3.0 .sb3 archive."""

    def __init__(self, data: dict[str, Any], asset_map: dict[str, bytes] | None = None):
        self.data = data
        self.assets: dict[str, bytes] = dict(asset_map or {})

    @classmethod
    def new(
        cls,
        backdrop: str = "sky",
        backdrop_color: str | None = None,
        backdrop_accent: str | None = None,
        backdrop_label: str = "",
        backdrop_subtitle: str = "",
        backdrop_name: str | None = None,
    ) -> "ScratchProject":
        data: dict[str, Any] = {
            "targets": [
                {
                    "isStage": True,
                    "name": "Stage",
                    "variables": {},
                    "lists": {},
                    "broadcasts": {},
                    "blocks": {},
                    "comments": {},
                    "currentCostume": 0,
                    "costumes": [],
                    "sounds": [],
                    "volume": 100,
                    "layerOrder": 0,
                    "tempo": 60,
                    "videoTransparency": 50,
                    "videoState": "on",
                    "textToSpeechLanguage": None,
                }
            ],
            "monitors": [],
            "extensions": [],
            "meta": dict(schema.DEFAULT_META),
        }
        proj = cls(data, {})
        proj.stage.add_backdrop_preset(
            backdrop,
            name=backdrop_name or backdrop,
            color=backdrop_color,
            accent=backdrop_accent,
            label=backdrop_label,
            subtitle=backdrop_subtitle,
        )
        return proj

    @classmethod
    def load(cls, path: str | Path) -> "ScratchProject":
        p = Path(path)
        with zipfile.ZipFile(p, "r") as zf:
            project_json = json.loads(zf.read("project.json").decode("utf-8"))
            asset_map = {
                name: zf.read(name)
                for name in zf.namelist()
                if name != "project.json" and not name.endswith("/")
            }
        return cls(project_json, asset_map)

    @property
    def stage(self) -> Target:
        for t in self.data.get("targets", []):
            if t.get("isStage"):
                return Target(self, t)
        raise ValueError("Project has no Stage target")

    @property
    def sprites(self) -> list[Target]:
        return [Target(self, t) for t in self.data.get("targets", []) if not t.get("isStage")]

    def get_target(self, name: str) -> Target:
        for t in self.data.get("targets", []):
            if t.get("name") == name:
                return Target(self, t)
        if name.lower() == "stage":
            return self.stage
        raise KeyError(f"Target {name!r} not found")

    def add_sprite(
        self,
        name: str,
        x: float = 0,
        y: float = 0,
        size: float = 100,
        direction: float = 90,
        visible: bool = True,
        rotation_style: str = "all around",
        draggable: bool = False,
        costume: str | None = None,
        costume_color: str | None = None,
        costume_accent: str | None = None,
        costume_label: str = "",
        costume_size: int = 64,
    ) -> Target:
        if any(t.get("name") == name for t in self.data["targets"]):
            raise ValueError(f"Target named {name!r} already exists")
        if rotation_style not in schema.VALID_ROTATION_STYLES:
            raise ValueError(f"Invalid rotation_style {rotation_style!r}; use {schema.VALID_ROTATION_STYLES}")
        layer = len(self.data["targets"])
        tdata: dict[str, Any] = {
            "isStage": False,
            "name": name,
            "variables": {},
            "lists": {},
            "broadcasts": {},
            "blocks": {},
            "comments": {},
            "currentCostume": 0,
            "costumes": [],
            "sounds": [],
            "volume": 100,
            "layerOrder": layer,
            "visible": bool(visible),
            "x": x,
            "y": y,
            "size": size,
            "direction": direction,
            "draggable": bool(draggable),
            "rotationStyle": rotation_style,
        }
        self.data["targets"].append(tdata)
        target = Target(self, tdata)
        preset = costume or "circle"
        target.add_costume_preset(
            preset,
            name=preset,
            color=costume_color,
            accent=costume_accent,
            label=costume_label,
            size=costume_size,
        )
        return target

    def remove_sprite(self, name: str) -> None:
        targets = self.data["targets"]
        idx = None
        for i, t in enumerate(targets):
            if t.get("name") == name and not t.get("isStage"):
                idx = i
                break
        if idx is None:
            raise KeyError(f"Sprite {name!r} not found")
        removed = targets.pop(idx)
        removed_ids = set(removed.get("variables", {}).keys()) | set(removed.get("lists", {}).keys())
        self.data["monitors"] = [
            m for m in self.data.get("monitors", [])
            if m.get("spriteName") != name and m.get("id") not in removed_ids
        ]
        # Re-normalize layerOrder
        for i, t in enumerate(targets):
            t["layerOrder"] = i

    def add_var(
        self,
        name: str,
        value: Any = 0,
        show: bool = False,
        mode: str = "default",
        x: int | None = None,
        y: int | None = None,
        slider_min: float = 0,
        slider_max: float = 100,
    ) -> builder.VarRef:
        return self.stage.add_var(name, value, show, mode, x, y, slider_min, slider_max)

    def add_list(
        self,
        name: str,
        items: list[Any] | None = None,
        show: bool = False,
        x: int | None = None,
        y: int | None = None,
        width: int = 120,
        height: int = 200,
    ) -> builder.ListRef:
        return self.stage.add_list(name, items, show, x, y, width, height)

    def add_broadcast(self, name: str) -> tuple[str, str]:
        bcs = self.stage.data.setdefault("broadcasts", {})
        for bid, bname in bcs.items():
            if bname == name:
                return bname, bid
        bid = _uid("bc_")
        bcs[bid] = name
        return name, bid

    def ensure_monitor(
        self,
        item_id: str,
        opcode: str,
        name: str,
        param_key: str,
        sprite_name: str | None,
        value: Any,
        mode: str = "default",
        x: int | None = None,
        y: int | None = None,
        width: int = 0,
        height: int = 0,
        slider_min: float = 0,
        slider_max: float = 100,
    ) -> dict[str, Any]:
        monitors = self.data.setdefault("monitors", [])
        for m in monitors:
            if m.get("id") == item_id:
                m["visible"] = True
                m["value"] = list(value) if isinstance(value, list) else value
                if mode:
                    m["mode"] = mode
                if x is not None:
                    m["x"] = x
                if y is not None:
                    m["y"] = y
                if width:
                    m["width"] = width
                if height:
                    m["height"] = height
                if opcode == "data_variable":
                    m["sliderMin"] = slider_min
                    m["sliderMax"] = slider_max
                return m
        visible_vars = sum(1 for m in monitors if m.get("visible", True) and m.get("opcode") == "data_variable")
        visible_lists = sum(1 for m in monitors if m.get("visible", True) and m.get("opcode") == "data_listcontents")
        mx = 5 if x is None else x
        my = (5 + visible_vars * 32) if y is None else y
        if opcode == "data_listcontents":
            mx = (340 - min(visible_lists, 2) * 10) if x is None else x
            my = (10 + visible_lists * 210) if y is None else y
            mon = {
                "id": item_id,
                "mode": "list",
                "opcode": "data_listcontents",
                "params": {param_key: name},
                "spriteName": sprite_name,
                "value": list(value) if isinstance(value, list) else [],
                "width": width or 120,
                "height": height or 200,
                "x": mx,
                "y": my,
                "visible": True,
            }
        else:
            mon = {
                "id": item_id,
                "mode": mode,
                "opcode": "data_variable",
                "params": {param_key: name},
                "spriteName": sprite_name,
                "value": value,
                "width": width,
                "height": height,
                "x": mx,
                "y": my,
                "visible": True,
                "sliderMin": slider_min,
                "sliderMax": slider_max,
                "isDiscrete": True,
            }
        monitors.append(mon)
        return mon

    def copy_costume_from(
        self,
        other_sb3: str | Path,
        target_name: str | None,
        asset_name: str,
        to_target: str,
        new_name: str | None = None,
    ) -> dict[str, Any]:
        meta, raw = assets.extract_asset(other_sb3, asset_name, target_name=target_name, kind="costume")
        md5 = assets.md5_hex(raw)
        ext = meta.get("dataFormat", "svg")
        meta["assetId"] = md5
        meta["md5ext"] = f"{md5}.{ext}"
        if new_name:
            meta["name"] = new_name
        self.assets[meta["md5ext"]] = raw
        dest = self.get_target(to_target)
        dest.data.setdefault("costumes", []).append(meta)
        return meta

    def copy_sound_from(
        self,
        other_sb3: str | Path,
        target_name: str | None,
        asset_name: str,
        to_target: str,
        new_name: str | None = None,
    ) -> dict[str, Any]:
        meta, raw = assets.extract_asset(other_sb3, asset_name, target_name=target_name, kind="sound")
        md5 = assets.md5_hex(raw)
        ext = meta.get("dataFormat", "wav")
        meta["assetId"] = md5
        meta["md5ext"] = f"{md5}.{ext}"
        if new_name:
            meta["name"] = new_name
        self.assets[meta["md5ext"]] = raw
        dest = self.get_target(to_target)
        dest.data.setdefault("sounds", []).append(meta)
        return meta

    def sync_extensions(self) -> list[str]:
        exts = list(self.data.get("extensions", []))
        seen = set(exts)
        for t in self.data.get("targets", []):
            for b in t.get("blocks", {}).values():
                if not isinstance(b, dict):
                    continue
                ext = schema.required_extension(b.get("opcode", ""))
                if ext and ext not in seen:
                    exts.append(ext)
                    seen.add(ext)
        self.data["extensions"] = exts
        return exts

    def prune_unused_assets(self) -> list[str]:
        referenced: set[str] = set()
        for t in self.data.get("targets", []):
            for key in ("costumes", "sounds"):
                for a in t.get(key, []):
                    md5ext = a.get("md5ext") or f"{a.get('assetId')}.{a.get('dataFormat')}"
                    if md5ext:
                        referenced.add(md5ext)
        removed = [k for k in list(self.assets.keys()) if k not in referenced]
        for k in removed:
            del self.assets[k]
        return removed

    def auto_layout(self) -> None:
        """Arrange all top-level scripts on each target into clean non-overlapping columns."""
        for t in self.data.get("targets", []):
            blocks = t.get("blocks", {})
            tops = [
                (bid, b) for bid, b in blocks.items()
                if isinstance(b, dict) and b.get("topLevel")
            ]
            if not tops:
                continue

            # Estimate script visual height via recursive count of statement blocks
            def _est_height(bid: str, seen: set[str]) -> int:
                if not bid or bid in seen or not isinstance(blocks.get(bid), dict):
                    return 0
                seen.add(bid)
                b = blocks[bid]
                h = 56
                for sn in ("SUBSTACK", "SUBSTACK2"):
                    iv = b.get("inputs", {}).get(sn)
                    if isinstance(iv, list) and len(iv) >= 2 and isinstance(iv[1], str):
                        h += max(36, _est_height(iv[1], seen))
                nxt = b.get("next")
                if isinstance(nxt, str):
                    h += _est_height(nxt, seen)
                return h

            col_x = 40
            cur_y = 40
            col_max_y = 950
            col_width = 420
            for bid, b in tops:
                est_h = _est_height(bid, set())
                if cur_y > 40 and cur_y + est_h > col_max_y:
                    col_x += col_width
                    cur_y = 40
                b["x"] = col_x
                b["y"] = cur_y
                cur_y += est_h + 70

    def to_bytes(self) -> bytes:
        # Strip any leftover assetUrl fields before serializing
        clean = copy.deepcopy(self.data)
        for t in clean.get("targets", []):
            for key in ("costumes", "sounds"):
                for a in t.get(key, []):
                    a.pop("assetUrl", None)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            # project.json MUST be the first entry in the ZIP
            zf.writestr("project.json", json.dumps(clean, ensure_ascii=False))
            for fname in sorted(self.assets.keys()):
                zf.writestr(fname, self.assets[fname])
        return buf.getvalue()

    def save(
        self,
        path: str | Path,
        backup: bool = False,
        validate: bool = True,
        auto_layout: bool = False,
    ) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        for t in self.data.get("targets", []):
            builder.reconcile_procedures(t)
        if auto_layout:
            self.auto_layout()
        self.sync_extensions()

        raw = self.to_bytes()
        # Validate temp file BEFORE overwriting destination!
        fd, tmp_name = tempfile.mkstemp(prefix=".sb3tmp_", suffix=".sb3", dir=str(p.parent))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            if validate:
                from .validator import validate_sb3
                report = validate_sb3(tmp_name)
                if report.errors:
                    raise ValueError(
                        f"Saved .sb3 failed validation ({len(report.errors)} errors):\n"
                        + "\n".join(f"  - {e}" for e in report.errors[:15])
                    )
            if backup and p.exists():
                shutil.copy2(p, _backup_path(p))
            os.replace(tmp_name, p)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
