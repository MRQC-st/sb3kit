"""Command-line interface for sb3kit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import assets
from .builder import compile_spec
from .decompiler import decompile_sb3, diff_sb3, format_inspect, inspect_sb3
from .linter import lint_sb3
from .playtest import playtest_sb3, setup_vm_runner
from .project import ScratchProject
from .templates import TEMPLATES, build_template
from .validator import fix_sb3, validate_sb3


def _ensure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sb3",
        description="Zero-dependency Scratch 3.0 (.sb3) CLI toolkit for AI agents",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # inspect
    sp = sub.add_parser("inspect", help="Show structured overview of an .sb3 file")
    sp.add_argument("file")
    sp.add_argument("--json", action="store_true", help="Output raw JSON")

    # decompile
    sp = sub.add_parser("decompile", help="Decompile .sb3 scripts into readable pseudocode")
    sp.add_argument("file")
    sp.add_argument("--sprite", "-s", default=None, help="Filter to a single target name")
    sp.add_argument("--ids", action="store_true", help="Show block IDs for surgical patching")

    # diff
    sp = sub.add_parser("diff", help="Semantic diff between two .sb3 files")
    sp.add_argument("file_a")
    sp.add_argument("file_b")

    # validate
    sp = sub.add_parser("validate", help="Deeply validate an .sb3 file")
    sp.add_argument("file")
    sp.add_argument("--strict", action="store_true", help="Treat warnings as failures")
    sp.add_argument("--json", action="store_true", help="Output JSON report")

    # lint
    sp = sub.add_parser("lint", help="Run pure-Python static gameplay/logic checks on an .sb3 file")
    sp.add_argument("file")
    sp.add_argument("--strict", action="store_true", help="Treat warnings and infos as failures")
    sp.add_argument("--json", action="store_true", help="Output JSON report")
    sp.add_argument("--only", default=None, help="Comma-separated rule IDs to enable")
    sp.add_argument("--ignore", default=None, help="Comma-separated rule IDs to ignore")

    # playtest
    sp = sub.add_parser("playtest", help="Run an .sb3 headlessly in official scratch-vm (optional Node deps)")
    sp.add_argument("file", nargs="?", default=None, help="Path to .sb3 file (omit when using --setup)")
    sp.add_argument("--scenario", default=None, help="Path to JSON scenario file")
    sp.add_argument("--seconds", type=float, default=3.0, help="Simulated seconds for default smoke test")
    sp.add_argument("--screenshots", default=None, help="Directory to write 480x360 PNG screenshots")
    sp.add_argument("--json", action="store_true", help="Output JSON report")
    sp.add_argument("--setup", action="store_true", help="Install optional Node runtime (scratch-vm + canvas + resvg)")
    sp.add_argument("--vm-dir", default=None, help="Custom directory for the optional Node VM runner")

    # fix
    sp = sub.add_parser("fix", help="Auto-repair common .sb3 schema/link/asset errors")
    sp.add_argument("input")
    sp.add_argument("-o", "--output", default=None, help="Output path (default: in-place with backup)")
    sp.add_argument("--layout", action="store_true", help="Also run auto_layout on scripts")
    sp.add_argument("--no-backup", action="store_true", help="Skip backup when editing in-place")
    sp.add_argument("--keep-orphans", action="store_true", help="Do not remove unreferenced ZIP assets")

    # build
    sp = sub.add_parser("build", help="Compile a declarative JSON spec into an .sb3 file")
    sp.add_argument("spec")
    sp.add_argument("-o", "--output", required=True)
    sp.add_argument("--no-layout", action="store_true")

    # new
    sp = sub.add_parser("new", help="Create a new playable .sb3 from a built-in template")
    sp.add_argument("output")
    sp.add_argument("--template", "-t", default="blank", choices=TEMPLATES)

    # layout
    sp = sub.add_parser("layout", help="Auto-arrange top-level scripts cleanly in an .sb3")
    sp.add_argument("input")
    sp.add_argument("-o", "--output", default=None)

    # assets
    ap = sub.add_parser("assets", help="Inspect, search, extract, or list preset SVG/WAV assets")
    asub = ap.add_subparsers(dest="assets_cmd", required=True)

    a_list = asub.add_parser("list", help="List all costumes/sounds in an .sb3")
    a_list.add_argument("file")

    a_search = asub.add_parser("search", help="Search costumes/sounds across .sb3 files in a directory")
    a_search.add_argument("dir")
    a_search.add_argument("query")

    a_ext = asub.add_parser("extract", help="Extract all assets from an .sb3 into a directory")
    a_ext.add_argument("file")
    a_ext.add_argument("out_dir")

    asub.add_parser("presets", help="List built-in SVG backdrop/sprite and WAV sound presets")

    return p


def main(argv: list[str] | None = None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        cmd = args.command
        if cmd == "inspect":
            info = inspect_sb3(args.file)
            print(json.dumps(info, ensure_ascii=False, indent=2) if args.json else format_inspect(info))
            return 0

        if cmd == "decompile":
            print(decompile_sb3(args.file, target_name=args.sprite, show_ids=args.ids))
            return 0

        if cmd == "diff":
            print(diff_sb3(args.file_a, args.file_b))
            return 0

        if cmd == "validate":
            rep = validate_sb3(args.file, strict=args.strict)
            if args.json:
                print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(rep.format_text())
            if not rep.ok or (args.strict and rep.warnings):
                return 1
            return 0

        if cmd == "lint":
            only = {r.strip() for r in args.only.split(",") if r.strip()} if args.only else None
            ignore = {r.strip() for r in args.ignore.split(",") if r.strip()} if args.ignore else None
            rep = lint_sb3(args.file, only=only, ignore=ignore)
            if args.json:
                print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(rep.format_text())
            if not rep.ok or (args.strict and (rep.warnings or rep.infos)):
                return 1
            return 0

        if cmd == "playtest":
            if args.setup:
                installed = setup_vm_runner(args.vm_dir)
                print(f"Headless Scratch VM runtime ready at: {installed}")
                if not args.file:
                    return 0
            if not args.file:
                print("Error: Provide an .sb3 file path (or pass --setup to install the optional VM runtime).", file=sys.stderr)
                return 1
            rep = playtest_sb3(
                args.file,
                scenario=args.scenario,
                seconds=args.seconds,
                screenshots_dir=args.screenshots,
                vm_dir=args.vm_dir,
            )
            if args.json:
                print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(rep.format_text())
            return 0 if rep.ok else 1

        if cmd == "fix":
            fixes, rep = fix_sb3(
                args.input,
                out_path=args.output,
                backup=not args.no_backup,
                auto_layout=args.layout,
                prune_orphans=not args.keep_orphans,
            )
            print(f"Applied {len(fixes)} fix(es):")
            for fx in fixes[:30]:
                print(f"  * {fx}")
            if len(fixes) > 30:
                print(f"  ... ({len(fixes) - 30} more)")
            print(rep.format_text())
            return 0 if rep.ok else 1

        if cmd == "build":
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
            proj = compile_spec(spec)
            proj.save(args.output, validate=True, auto_layout=not args.no_layout)
            print(f"Built: {args.output}")
            print(f"[PASS] {args.output} | errors=0 warnings={len(validate_sb3(args.output).warnings)}")
            return 0

        if cmd == "new":
            proj = build_template(args.template)
            proj.save(args.output, validate=True, auto_layout=True)
            print(f"Created ({args.template}): {args.output}")
            print(f"[PASS] {args.output} | errors=0 warnings={len(validate_sb3(args.output).warnings)}")
            return 0

        if cmd == "layout":
            dst = args.output or args.input
            same = Path(dst).resolve() == Path(args.input).resolve()
            proj = ScratchProject.load(args.input)
            proj.auto_layout()
            proj.save(dst, backup=same, validate=False)
            print(f"Auto-layout saved: {dst}")
            return 0

        if cmd == "assets":
            sub = args.assets_cmd
            if sub == "list":
                items = assets.list_assets(args.file)
                for it in items:
                    print(f"[{it['kind']:7}] {it['target']}: {it['name']} ({it['format']}, {it['size']:,} B) {it['md5ext']}")
                return 0
            if sub == "search":
                items = assets.search_assets(args.dir, args.query)
                if not items:
                    print(f"No assets matching {args.query!r} in {args.dir}")
                    return 0
                for it in items:
                    print(f"[{it['kind']:7}] {it['file']} | {it['target']}: {it['name']} ({it['format']}, {it['size']:,} B)")
                return 0
            if sub == "extract":
                saved = assets.extract_all_assets(args.file, args.out_dir)
                print(f"Extracted {len(saved)} asset(s) to {args.out_dir}")
                return 0
            if sub == "presets":
                print("Backdrops:", ", ".join(assets.BACKDROP_PRESETS))
                print("Sprites:  ", ", ".join(assets.SPRITE_PRESETS))
                print("Sounds:   ", ", ".join(assets.SOUND_PRESETS))
                return 0

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
