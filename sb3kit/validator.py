"""Deep Scratch 3.0 .sb3 validator and safe auto-fixer."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import schema

MD5_RE = re.compile(r"^[a-f0-9]{32}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _is_hashable(val: Any) -> bool:
    try:
        hash(val)
        return True
    except TypeError:
        return False


@dataclass
class ValidationReport:
    path: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "stats": self.stats,
        }

    def format_text(self) -> str:
        status = "PASS" if self.ok else "FAIL"
        lines = [
            f"[{status}] {self.path} | errors={len(self.errors)} warnings={len(self.warnings)}",
        ]
        if self.stats:
            lines.append(
                f"  targets={self.stats.get('targets', 0)} blocks={self.stats.get('blocks', 0)} "
                f"costumes={self.stats.get('costumes', 0)} sounds={self.stats.get('sounds', 0)}"
            )
        for e in self.errors:
            lines.append(f"  ERROR: {e}")
        for w in self.warnings:
            lines.append(f"  WARN:  {w}")
        return "\n".join(lines)


def _check_inline_primitive(val: list[Any], ctx: str, errors: list[str], warnings: list[str] | None = None) -> None:
    if len(val) < 2:
        errors.append(f"{ctx}: inline primitive too short: {val!r}")
        return
    sub = val[0]
    if sub not in range(4, 14):
        errors.append(f"{ctx}: invalid primitive subtype {sub!r} in {val!r}")
        return
    if sub in (11, 12, 13) and len(val) < 3:
        errors.append(f"{ctx}: subtype {sub} requires 3-tuple [subtype, name, id], got {val!r}")
    if sub == 9 and warnings is not None and not HEX_COLOR_RE.match(str(val[1])):
        warnings.append(f"{ctx}: color primitive {val[1]!r} should be 6-digit hex '#rrggbb'")


def _collect_var_list_ids(target: dict[str, Any], stage: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    vids = set(target.get("variables", {}).keys()) | set(stage.get("variables", {}).keys())
    lids = set(target.get("lists", {}).keys()) | set(stage.get("lists", {}).keys())
    bids = set(stage.get("broadcasts", {}).keys()) | set(target.get("broadcasts", {}).keys())
    return vids, lids, bids


def validate_sb3(path: str | Path, strict: bool = False) -> ValidationReport:
    """Validate an .sb3 file across ZIP, schema, block graph, semantics, assets, and monitors."""
    p = Path(path)
    report = ValidationReport(path=str(p))

    if not p.exists():
        report.errors.append(f"File not found: {p}")
        return report

    try:
        zf = zipfile.ZipFile(p, "r")
    except Exception as exc:
        report.errors.append(f"Invalid ZIP archive: {exc}")
        return report

    with zf:
        bad = zf.testzip()
        if bad is not None:
            report.errors.append(f"Corrupted ZIP entry: {bad}")
            return report

        names = zf.namelist()
        if "project.json" not in names:
            report.errors.append("Missing project.json in ZIP")
            return report
        if names[0] != "project.json":
            report.warnings.append(f"project.json is not the first ZIP entry (first is {names[0]!r})")

        try:
            project = json.loads(zf.read("project.json").decode("utf-8"))
        except Exception as exc:
            report.errors.append(f"Invalid UTF-8 JSON in project.json: {exc}")
            return report

        asset_bytes: dict[str, bytes] = {}
        for n in names:
            if n != "project.json" and not n.endswith("/"):
                try:
                    asset_bytes[n] = zf.read(n)
                except Exception as exc:
                    report.errors.append(f"Failed reading ZIP entry {n!r}: {exc}")

    # Root schema
    targets = project.get("targets")
    # Check Scratch 2.0 JSON wrapped inside .sb3 ZIP
    if not isinstance(targets, list) or not targets:
        if "objName" in project and "children" in project:
            report.errors.append("targets missing: this file appears to contain Scratch 2.0 (.sb2) JSON instead of Scratch 3.0 (.sb3)")
        else:
            report.errors.append("targets must be a non-empty list")
        return report

    if not targets[0].get("isStage"):
        report.errors.append("targets[0].isStage must be true")
    for ti, t in enumerate(targets[1:], start=1):
        if t.get("isStage"):
            report.errors.append(f"targets[{ti}] ({t.get('name')}) has isStage=true (only targets[0] may be Stage)")

    seen_names: set[str] = set()
    for ti, t in enumerate(targets):
        tname = t.get("name")
        if not tname or not isinstance(tname, str):
            report.errors.append(f"targets[{ti}] missing valid name")
        elif tname in seen_names:
            report.warnings.append(f"Duplicate target name: {tname!r}")
        else:
            seen_names.add(tname)

    meta = project.get("meta")
    if not isinstance(meta, dict) or meta.get("semver") != "3.0.0":
        report.errors.append(f"meta.semver must be '3.0.0', got {meta.get('semver') if isinstance(meta, dict) else meta!r}")

    stage = targets[0]
    declared_exts = set(project.get("extensions", []))
    all_backdrop_names = {c.get("name") for c in stage.get("costumes", [])}
    referenced_zip_files: set[str] = set()

    total_blocks = 0
    total_costumes = 0
    total_sounds = 0

    for ti, t in enumerate(targets):
        tname = t.get("name", f"target[{ti}]")
        is_stage = bool(t.get("isStage"))
        vids, lids, bc_ids = _collect_var_list_ids(t, stage)
        costumes = t.get("costumes", [])
        sounds = t.get("sounds", [])
        total_costumes += len(costumes)
        total_sounds += len(sounds)

        if not costumes:
            report.errors.append(f"{tname}: must have at least 1 costume")
        else:
            cc = t.get("currentCostume", 0)
            if not isinstance(cc, int) or cc < 0 or cc >= len(costumes):
                report.warnings.append(f"{tname}: currentCostume={cc} out of range (0..{len(costumes)-1})")

        if not is_stage:
            rs = t.get("rotationStyle")
            if rs is not None and rs not in schema.VALID_ROTATION_STYLES:
                report.warnings.append(f"{tname}: unusual rotationStyle {rs!r}")

        costume_names = {c.get("name") for c in costumes}
        sound_names = {s.get("name") for s in sounds}

        # Validate assets
        for kind, alist in (("costume", costumes), ("sound", sounds)):
            for ai, a in enumerate(alist):
                actx = f"{tname}.{kind}[{ai}]({a.get('name')})"
                if "assetUrl" in a:
                    report.errors.append(f"{actx}: contains forbidden 'assetUrl' field")
                aid = a.get("assetId", "")
                fmt = a.get("dataFormat", "")
                md5ext = a.get("md5ext", "")
                if not isinstance(aid, str) or not MD5_RE.match(aid):
                    report.errors.append(f"{actx}: invalid assetId {aid!r} (expected 32 lowercase hex)")
                expected_md5ext = f"{aid}.{fmt}" if aid and fmt else ""
                if md5ext and expected_md5ext and md5ext != expected_md5ext:
                    report.errors.append(f"{actx}: md5ext {md5ext!r} != {expected_md5ext!r}")
                fname = md5ext or expected_md5ext
                if fname:
                    referenced_zip_files.add(fname)
                    if fname not in asset_bytes:
                        report.errors.append(f"{actx}: missing asset file in ZIP: {fname!r}")
                    elif isinstance(aid, str) and MD5_RE.match(aid):
                        actual_md5 = hashlib.md5(asset_bytes[fname]).hexdigest()
                        if actual_md5 != aid:
                            report.errors.append(f"{actx}: MD5 mismatch (declared {aid}, actual {actual_md5})")

        # Validate blocks
        blocks = t.get("blocks", {})
        if not isinstance(blocks, dict):
            report.errors.append(f"{tname}: blocks must be a dict")
            continue
        total_blocks += len(blocks)

        defined_proccodes: set[str] = set()
        for bid, b in blocks.items():
            if isinstance(b, dict) and b.get("opcode") == "procedures_prototype":
                pc = (b.get("mutation") or {}).get("proccode")
                if pc:
                    defined_proccodes.add(pc)

        for bid, b in blocks.items():
            bctx = f"{tname}.block[{bid}]"
            # Array-form standalone variable/list block
            if isinstance(b, list):
                if len(b) not in (4, 5) or b[0] not in (12, 13):
                    report.errors.append(f"{bctx}: malformed array block {b!r}")
                elif _is_hashable(b[2]):
                    if b[0] == 12 and b[2] not in vids:
                        report.warnings.append(f"{bctx}: standalone variable id {b[2]!r} ({b[1]!r}) not found")
                    elif b[0] == 13 and b[2] not in lids:
                        report.warnings.append(f"{bctx}: standalone list id {b[2]!r} ({b[1]!r}) not found")
                continue
            if not isinstance(b, dict):
                report.errors.append(f"{bctx}: block must be dict or array, got {type(b).__name__}")
                continue

            op = b.get("opcode", "")
            if not op:
                report.errors.append(f"{bctx}: missing opcode")
                continue

            ext_req = schema.required_extension(op)
            if ext_req and ext_req not in declared_exts:
                report.errors.append(f"{bctx} ({op}): requires extension {ext_req!r} in project.extensions")

            nxt = b.get("next")
            par = b.get("parent")
            top = bool(b.get("topLevel", False))

            if top and par is not None:
                report.errors.append(f"{bctx} ({op}): topLevel=true but parent={par!r}")
            if top and b.get("shadow"):
                report.warnings.append(f"{bctx} ({op}): shadow=true block should not be topLevel=true")
            if not top and par is None:
                # Genuine scratch.mit.edu exports (e.g. Platformer.sb3, Soccer-Game.sb3) omit `parent` on procedures_prototype shadows
                if op == "procedures_prototype" and b.get("shadow") and "parent" not in b:
                    pass
                else:
                    report.errors.append(f"{bctx} ({op}): topLevel=false but parent is null")

            if nxt is not None:
                if not isinstance(nxt, str) or nxt not in blocks:
                    report.errors.append(f"{bctx} ({op}): next={nxt!r} does not exist")
                elif isinstance(blocks[nxt], dict) and blocks[nxt].get("parent") != bid:
                    report.errors.append(
                        f"{bctx} ({op}): bidirectional link mismatch (next={nxt!r} has parent={blocks[nxt].get('parent')!r})"
                    )
            if par is not None:
                if not isinstance(par, str) or par not in blocks:
                    report.errors.append(f"{bctx} ({op}): parent={par!r} does not exist")

            # control_stop mutation.hasnext must be string "true" / "false"
            if op == "control_stop":
                mut = b.get("mutation")
                if isinstance(mut, dict) and "hasnext" in mut:
                    if not isinstance(mut["hasnext"], str):
                        report.errors.append(f"{bctx} (control_stop): mutation.hasnext must be string 'true'/'false', got {mut['hasnext']!r}")
                    elif mut["hasnext"].lower() == "false" and nxt is not None:
                        report.warnings.append(f"{bctx} (control_stop): cap block (hasnext='false') has unreachable next={nxt!r}")

            # procedures checks
            if op == "procedures_prototype":
                mut = b.get("mutation")
                if isinstance(mut, dict):
                    try:
                        aids = json.loads(mut.get("argumentids", "[]"))
                        anames = json.loads(mut.get("argumentnames", "[]"))
                        adefs = json.loads(mut.get("argumentdefaults", "[]"))
                        if not (isinstance(aids, list) and isinstance(anames, list) and isinstance(adefs, list)):
                            report.errors.append(f"{bctx} (procedures_prototype): mutation argument* fields must decode to lists")
                        elif not (len(aids) == len(anames) == len(adefs)):
                            report.errors.append(f"{bctx} (procedures_prototype): argumentids/names/defaults length mismatch")
                    except Exception as exc:
                        report.errors.append(f"{bctx} (procedures_prototype): invalid JSON in mutation argument* field: {exc}")
            if op == "procedures_definition":
                cb = b.get("inputs", {}).get("custom_block") if isinstance(b.get("inputs"), dict) else None
                if not (isinstance(cb, list) and len(cb) >= 2 and isinstance(cb[1], str) and isinstance(blocks.get(cb[1]), dict) and blocks[cb[1]].get("opcode") == "procedures_prototype"):
                    report.errors.append(f"{bctx} (procedures_definition): custom_block must point to a procedures_prototype")
            elif op == "procedures_call":
                pc = (b.get("mutation") or {}).get("proccode") if isinstance(b.get("mutation"), dict) else None
                if pc and pc not in defined_proccodes:
                    report.warnings.append(f"{bctx} (procedures_call): proccode {pc!r} has no matching prototype on {tname}")

            # Inputs validation
            inputs_dict = b.get("inputs")
            if inputs_dict is not None and not isinstance(inputs_dict, dict):
                report.errors.append(f"{bctx} ({op}): inputs must be a dict")
                inputs_dict = {}
            for iname, ival in (inputs_dict or {}).items():
                ictx = f"{bctx}({op}).inputs.{iname}"
                if not isinstance(ival, list) or len(ival) < 2:
                    report.errors.append(f"{ictx}: must be [type, value], got {ival!r}")
                    continue
                itype = ival[0]
                if itype not in (1, 2, 3):
                    report.errors.append(f"{ictx}: input type must be 1, 2, or 3, got {itype!r}")
                    continue

                if iname in schema.NO_SHADOW_INPUTS:
                    if ival[1] is None and itype in (1, 2):
                        pass  # empty slot ([1, None] or [2, None]) occurs in real Scratch projects
                    elif itype == 3 and (len(ival) < 3 or ival[2] is None):
                        report.warnings.append(f"{ictx}: control-flow slot {iname} uses type 3 (canonical is 2)")
                    elif itype != 2:
                        report.errors.append(f"{ictx}: control-flow slot {iname} MUST have input type 2, got {itype}")

                val = ival[1]
                if isinstance(val, str):
                    if val not in blocks:
                        report.errors.append(f"{ictx}: referenced block {val!r} does not exist")
                    elif isinstance(blocks[val], dict):
                        child_par = blocks[val].get("parent")
                        is_proto_no_par = (
                            iname == "custom_block"
                            and blocks[val].get("opcode") == "procedures_prototype"
                            and blocks[val].get("shadow")
                            and "parent" not in blocks[val]
                        )
                        if child_par != bid and not is_proto_no_par:
                            report.errors.append(f"{ictx}: child block {val!r} has parent={child_par!r}, expected {bid!r}")
                        # Check shadow menu flag
                        menu_spec = schema.INPUT_SHADOW_MENUS.get((op, iname))
                        if menu_spec and blocks[val].get("opcode") == menu_spec[0] and not blocks[val].get("shadow"):
                            report.warnings.append(f"{ictx}: menu block {val!r} ({menu_spec[0]}) should have shadow=true")
                        # Warn on missing costume/backdrop/sound names (static menu only)
                        if strict and menu_spec and blocks[val].get("opcode") == menu_spec[0]:
                            mf = blocks[val].get("fields", {}).get(menu_spec[1])
                            mval = mf[0] if isinstance(mf, list) and mf else None
                            if mval is not None:
                                if menu_spec[0] == "looks_costume" and mval not in costume_names and not str(mval).isdigit():
                                    report.warnings.append(f"{ictx}: costume {mval!r} not found on {tname}")
                                elif menu_spec[0] == "looks_backdrops" and mval not in all_backdrop_names and mval not in ("next backdrop", "previous backdrop", "random backdrop"):
                                    report.warnings.append(f"{ictx}: backdrop {mval!r} not found on Stage")
                                elif menu_spec[0] == "sound_sounds_menu" and mval not in sound_names:
                                    report.warnings.append(f"{ictx}: sound {mval!r} not found on {tname}")
                elif isinstance(val, list):
                    _check_inline_primitive(val, ictx, report.errors, report.warnings)
                    if len(val) >= 3 and _is_hashable(val[2]):
                        sub = val[0]
                        ref_id = val[2]
                        if sub == 12 and ref_id not in vids:
                            report.warnings.append(f"{ictx}: variable id {ref_id!r} ({val[1]!r}) not found in {tname}/Stage")
                        elif sub == 13 and ref_id not in lids:
                            report.warnings.append(f"{ictx}: list id {ref_id!r} ({val[1]!r}) not found in {tname}/Stage")
                        elif sub == 11 and ref_id not in bc_ids:
                            report.warnings.append(f"{ictx}: broadcast id {ref_id!r} ({val[1]!r}) not found")
                elif val is None:
                    pass  # empty input slot allowed in Scratch 3.0
                else:
                    report.errors.append(f"{ictx}: unexpected value {val!r}")

                # Check obscured shadow element (ival[2])
                if itype == 3:
                    if len(ival) < 3:
                        report.warnings.append(f"{ictx}: input type 3 missing shadow element")
                    else:
                        sh = ival[2]
                        if isinstance(sh, str):
                            if sh not in blocks:
                                report.errors.append(f"{ictx}: obscured shadow block {sh!r} does not exist")
                        elif isinstance(sh, list):
                            _check_inline_primitive(sh, f"{ictx}[shadow]", report.errors, report.warnings)

            # Fields cross-reference check
            fields_dict = b.get("fields")
            if fields_dict is not None and not isinstance(fields_dict, dict):
                report.errors.append(f"{bctx} ({op}): fields must be a dict")
                fields_dict = {}
            for fname, fv in (fields_dict or {}).items():
                if not isinstance(fv, list) or not fv:
                    continue
                if fname == "VARIABLE" and len(fv) >= 2 and fv[1] and _is_hashable(fv[1]) and fv[1] not in vids:
                    report.warnings.append(f"{bctx}({op}): variable id {fv[1]!r} ({fv[0]!r}) not found")
                elif fname == "LIST" and len(fv) >= 2 and fv[1] and _is_hashable(fv[1]) and fv[1] not in lids:
                    report.warnings.append(f"{bctx}({op}): list id {fv[1]!r} ({fv[0]!r}) not found")
                elif fname == "BROADCAST_OPTION" and len(fv) >= 2 and fv[1] and _is_hashable(fv[1]) and fv[1] not in bc_ids:
                    report.warnings.append(f"{bctx}({op}): broadcast id {fv[1]!r} ({fv[0]!r}) not found")

        # Cycle check on `next` pointers
        global_visited: set[str] = set()
        for bid, b in blocks.items():
            if not isinstance(b, dict) or bid in global_visited:
                continue
            path_seen: set[str] = set()
            cur: str | None = bid
            while cur and cur in blocks and isinstance(blocks[cur], dict):
                if cur in path_seen:
                    report.errors.append(f"{tname}: cycle detected in next chain at block {cur!r}")
                    break
                if cur in global_visited:
                    break
                path_seen.add(cur)
                nxt = blocks[cur].get("next")
                cur = nxt if isinstance(nxt, str) else None
            global_visited |= path_seen

    # Orphan files in ZIP
    orphan_files = sorted(set(asset_bytes.keys()) - referenced_zip_files)
    if orphan_files:
        report.warnings.append(f"{len(orphan_files)} unreferenced asset file(s) in ZIP: {orphan_files[:5]}")

    # Monitor integrity
    all_vids: set[str] = set()
    all_lids: set[str] = set()
    for t in targets:
        all_vids.update(t.get("variables", {}).keys())
        all_lids.update(t.get("lists", {}).keys())
    for mi, m in enumerate(project.get("monitors", [])):
        mop = m.get("opcode", "")
        mid = m.get("id", "")
        if mop == "data_variable" and mid not in all_vids:
            report.warnings.append(f"monitor[{mi}]: data_variable id {mid!r} not found in any target")
        elif mop == "data_listcontents" and mid not in all_lids:
            report.warnings.append(f"monitor[{mi}]: data_listcontents id {mid!r} not found in any target")

    report.stats = {
        "targets": len(targets),
        "blocks": total_blocks,
        "costumes": total_costumes,
        "sounds": total_sounds,
        "extensions": sorted(declared_exts),
    }

    if strict and report.warnings:
        # In strict mode, warnings are surfaced clearly (caller may fail on warnings)
        pass

    return report


# ---------------------------------------------------------------------------
# Auto-Fixer
# ---------------------------------------------------------------------------

def fix_sb3(
    in_path: str | Path,
    out_path: str | Path | None = None,
    backup: bool = True,
    auto_layout: bool = False,
    prune_orphans: bool = True,
) -> tuple[list[str], ValidationReport]:
    """Repair common Scratch 3.0 .sb3 issues safely and return (fixes_applied, post_report)."""
    src = Path(in_path)
    dst = Path(out_path) if out_path else src
    fixes: list[str] = []

    # Open & read ZIP FIRST before creating any backup
    with zipfile.ZipFile(src, "r") as zf:
        names = zf.namelist()
        if names and names[0] != "project.json":
            fixes.append("reordered project.json to first ZIP entry")
        project = json.loads(zf.read("project.json").decode("utf-8"))
        asset_map = {
            n: zf.read(n)
            for n in names
            if n != "project.json" and not n.endswith("/")
        }

    if backup and dst.resolve() == src.resolve() and src.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        bkp = src.with_name(f"{src.stem}_backup_{ts}{src.suffix}")
        shutil.copy2(src, bkp)
        fixes.append(f"created backup: {bkp.name}")

    data = copy.deepcopy(project)
    targets = data.get("targets", [])
    referenced_assets: set[str] = set()
    needed_exts = list(data.get("extensions", []))
    seen_exts = set(needed_exts)

    for t in targets:
        tname = t.get("name", "?")
        for kind in ("costumes", "sounds"):
            for a in t.get(kind, []):
                if "assetUrl" in a:
                    a.pop("assetUrl", None)
                    fixes.append(f"{tname}.{a.get('name')}: stripped assetUrl")
                # Keep BOTH md5ext and assetId.dataFormat so stale md5ext never deletes the real file,
                # and rewrite stale md5ext when the real assetId.dataFormat file exists in the ZIP.
                cur_md5ext = a.get("md5ext")
                expected_md5ext = f"{a['assetId']}.{a['dataFormat']}" if (a.get("assetId") and a.get("dataFormat")) else ""
                if cur_md5ext:
                    referenced_assets.add(cur_md5ext)
                if expected_md5ext:
                    referenced_assets.add(expected_md5ext)
                    if cur_md5ext and cur_md5ext != expected_md5ext and cur_md5ext not in asset_map and expected_md5ext in asset_map:
                        a["md5ext"] = expected_md5ext
                        fixes.append(f"{tname}.{a.get('name')}: rewrote stale md5ext {cur_md5ext!r} -> {expected_md5ext!r}")

        blocks = t.get("blocks", {})
        if not isinstance(blocks, dict):
            continue

        # 1. Fix control_stop mutation.hasnext, extensions, SUBSTACK/CONDITION type, topLevel
        for bid, b in blocks.items():
            if not isinstance(b, dict):
                continue
            op = b.get("opcode", "")
            ext_req = schema.required_extension(op)
            if ext_req and ext_req not in seen_exts:
                needed_exts.append(ext_req)
                seen_exts.add(ext_req)
                fixes.append(f"added missing extension: {ext_req!r}")

            if op == "control_stop":
                mut = b.get("mutation")
                if isinstance(mut, dict) and "hasnext" in mut and not isinstance(mut["hasnext"], str):
                    mut["hasnext"] = "true" if mut["hasnext"] else "false"
                    fixes.append(f"{tname}.{bid}: normalized control_stop mutation.hasnext to string")

            # Repair SUBSTACK / SUBSTACK2 / CONDITION input type -> 2 (strip trailing shadow element)
            for iname, ival in list(b.get("inputs", {}).items()):
                if iname in schema.NO_SHADOW_INPUTS and isinstance(ival, list) and len(ival) >= 2:
                    if ival[1] is None and ival[0] in (1, 2):
                        continue
                    if ival[0] != 2 or len(ival) > 2:
                        b["inputs"][iname] = [2, ival[1]]
                        fixes.append(f"{tname}.{bid}({op}).{iname}: normalized control-flow input to [2, {ival[1]!r}]")

            # Repair bidirectional parent links from inputs and next
            nxt = b.get("next")
            if isinstance(nxt, str):
                if nxt not in blocks:
                    b["next"] = None
                    fixes.append(f"{tname}.{bid}: cleared dangling next={nxt!r}")
                elif isinstance(blocks[nxt], dict) and blocks[nxt].get("parent") != bid:
                    blocks[nxt]["parent"] = bid
                    fixes.append(f"{tname}.{nxt}: repaired parent pointer -> {bid!r}")

            for iname, ival in b.get("inputs", {}).items():
                if isinstance(ival, list) and len(ival) >= 2 and isinstance(ival[1], str):
                    cid = ival[1]
                    if cid in blocks and isinstance(blocks[cid], dict) and blocks[cid].get("parent") != bid:
                        blocks[cid]["parent"] = bid
                        fixes.append(f"{tname}.{cid}: repaired input child parent -> {bid!r}")
                if isinstance(ival, list) and len(ival) >= 3 and ival[0] == 3 and isinstance(ival[2], str):
                    sid = ival[2]
                    if sid in blocks and isinstance(blocks[sid], dict) and blocks[sid].get("parent") != bid:
                        blocks[sid]["parent"] = bid
                        fixes.append(f"{tname}.{sid}: repaired shadow child parent -> {bid!r}")

        # 2. Repair dangling parent & topLevel consistency
        for bid, b in blocks.items():
            if not isinstance(b, dict):
                continue
            par = b.get("parent")
            if par is not None and par not in blocks:
                b["parent"] = None
                fixes.append(f"{tname}.{bid}: cleared dangling parent={par!r}")
            par = b.get("parent")
            if par is None and not b.get("topLevel"):
                # Don't promote orphaned shadow blocks onto the canvas
                if b.get("shadow"):
                    continue
                b["topLevel"] = True
                b.setdefault("x", 40)
                b.setdefault("y", 40)
                fixes.append(f"{tname}.{bid}: set topLevel=true for null-parent block")
            elif par is not None and b.get("topLevel"):
                b["topLevel"] = False
                b.pop("x", None)
                b.pop("y", None)
                fixes.append(f"{tname}.{bid}: set topLevel=false for child block")

    data["extensions"] = needed_exts

    # 3. Remove dangling variable/list monitors
    all_vids = {vid for t in targets for vid in t.get("variables", {}).keys()}
    all_lids = {lid for t in targets for lid in t.get("lists", {}).keys()}
    new_monitors = []
    for m in data.get("monitors", []):
        mop = m.get("opcode", "")
        mid = m.get("id", "")
        if mop == "data_variable" and mid not in all_vids:
            fixes.append(f"removed dangling variable monitor: {mid!r}")
            continue
        if mop == "data_listcontents" and mid not in all_lids:
            fixes.append(f"removed dangling list monitor: {mid!r}")
            continue
        new_monitors.append(m)
    data["monitors"] = new_monitors

    # 4. Prune orphan assets
    if prune_orphans:
        for fn in list(asset_map.keys()):
            if fn not in referenced_assets:
                del asset_map[fn]
                fixes.append(f"pruned orphan asset: {fn}")

    from .project import ScratchProject
    proj_obj = ScratchProject(data, asset_map)
    if auto_layout:
        proj_obj.auto_layout()
        fixes.append("applied auto_layout")

    raw = proj_obj.to_bytes()
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".sb3fix_", suffix=".sb3", dir=str(dst.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.replace(tmp_name, dst)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

    return fixes, validate_sb3(dst)
