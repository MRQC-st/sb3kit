"""sb3kit — Zero-dependency Scratch 3.0 (.sb3) toolkit for AI agents."""

from .project import ScratchProject, Target
from .builder import B, BlockNode, ExprNode, VarRef, ListRef, ArgRef, compile_spec
from .decompiler import inspect_sb3, format_inspect, decompile_sb3, diff_sb3
from .validator import validate_sb3, fix_sb3, ValidationReport
from .linter import lint_sb3, lint_project, LintReport, LintIssue, ALL_LINT_RULES
from .playtest import playtest_sb3, setup_vm_runner, is_vm_runner_installed, PlaytestReport
from .templates import build_template, TEMPLATES
from . import assets, schema

__all__ = [
    "ScratchProject",
    "Target",
    "B",
    "BlockNode",
    "ExprNode",
    "VarRef",
    "ListRef",
    "ArgRef",
    "compile_spec",
    "inspect_sb3",
    "format_inspect",
    "decompile_sb3",
    "diff_sb3",
    "validate_sb3",
    "fix_sb3",
    "ValidationReport",
    "lint_sb3",
    "lint_project",
    "LintReport",
    "LintIssue",
    "ALL_LINT_RULES",
    "playtest_sb3",
    "setup_vm_runner",
    "is_vm_runner_installed",
    "PlaytestReport",
    "build_template",
    "TEMPLATES",
    "assets",
    "schema",
]
