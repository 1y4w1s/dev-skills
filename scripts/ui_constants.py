from __future__ import annotations

import ast
import json
import operator
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

UI_EXTENSIONS = {
    ".html",
    ".htm",
    ".css",
    ".scss",
    ".tsx",
    ".jsx",
    ".vue",
    ".ts",
    ".js",
    ".mjs",
    ".mts",
    ".cjs",
}
SKIP_DIRS = {
    "node_modules",
    ".git",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "__pycache__",
    ".venv",
    "venv",
    "vendor",
    "third_party",
    "swagger-ui",
}

UI_RULE_IDS = (
    "UI_TRANSITION_ALL",
    "UI_SCALE_ZERO",
    "UI_REFLOW_ANIMATION",
    "UI_IMG_MISSING_ALT",
    "UI_OFF_SCALE_SPACING",
    "UI_UNSAFE_NOWRAP",
    "UI_DIV_CLICK_NO_SEMANTICS",
    "UI_DANGER_AUTOFOCUS",
    "UI_LAZY_HIGH_PRIORITY_CONFLICT",
    "UI_UNSAFE_TARGET_BLANK",
    "UI_JAVASCRIPT_HREF",
    "UI_ZOOM_DISABLED_VIEWPORT",
    "UI_DECODE_ERROR",
    "UI_GIANT_COMPONENT_OR_MIXED_CONCERNS",
    "UI_DANGEROUS_HTML_SINK",
    "UI_TW_ESCAPED_CLASS_LITERAL",
    "UI_NONDETERMINISTIC_RENDER",
    "UI_MICRO_SLOP_BORDER",
    "UI_EXTERNAL_CSS_IMPORT",
    "UI_IME_ENTER_UNSAFE",
    "UI_KEEPALIVE_UNGATED_EFFECT",
    "UI_PASTE_UNSANITIZED_HTML",
    "UI_HOVER_LAYOUT_SHIFT",
    "UI_HIGH_RISK_FORM_GUARD",
)

_HOVER_SHIFT_CSS_PROPS = {
    "border-width",
    "padding",
    "padding-left",
    "padding-right",
    "padding-top",
    "padding-bottom",
    "margin",
    "margin-left",
    "margin-right",
    "margin-top",
    "margin-bottom",
    "font-weight",
    "font-size",
    "width",
    "height",
}
_HOVER_SHIFT_TW_RE = re.compile(
    r"^(?:border-(?:0|2|4|8|\[)|p[xytrbl]?-|m[xytrbl]?-|font-(?:bold|semibold|medium|extrabold)|text-(?:xs|sm|base|lg|xl|2xl)|w-|h-)"
)

REFLOW_PROPS = {
    "width",
    "height",
    "max-width",
    "min-width",
    "max-height",
    "min-height",
    "top",
    "left",
    "right",
    "bottom",
    "inset",
    "inset-inline",
    "inset-block",
    "margin",
    "padding",
    "font-size",
    "line-height",
    "border-width",
    "gap",
    "flex-basis",
    "grid-template-columns",
    "grid-template-rows",
}
REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion\s*:\s*reduce", re.IGNORECASE)
CSS_DURATION_RE = re.compile(r"(?<![a-z0-9_.-])(\d+(?:\.\d+)?|\.\d+)(m?s)\b", re.IGNORECASE)
CSS_VAR_REF_RE = re.compile(r"var\(\s*(--[a-z0-9_-]+)\s*(?:,[^)]*)?\)", re.IGNORECASE)
TW_DURATION_ARB_RE = re.compile(r"^duration-\[([^\]]+)\]$", re.IGNORECASE)
OFF_SCALE_TW_VAR_RE = re.compile(
    r"^-?(?:m|mt|mr|mb|ml|mx|my|p|pt|pr|pb|pl|px|py|gap|gap-x|gap-y|space-x|space-y)-\((--[^)]+)\)$"
)
OFF_SCALE_TW_BASE_RE = re.compile(
    r"^-?(?:m|mt|mr|mb|ml|mx|my|p|pt|pr|pb|pl|px|py|"
    r"gap|gap-x|gap-y|space-x|space-y)-\[([^\]]+)\]$"
)
TRANSITION_ARB_TW_RE = re.compile(r"^transition-\[([^\]]+)\]$")
SCALE_FN_CSS_RE = re.compile(
    r"\bscale(?:3d|x|y)?\s*\(([^()]*|[^()]*\([^()]*\)[^()]*)\)",
    re.IGNORECASE,
)
SCALE_TW_BASE_RE = re.compile(r"^(?:scale|scale-x|scale-y)-(0|\[([^\]]+)\])$")
OVERFLOW_GUARD_TW = {
    "truncate",
    "overflow-hidden",
    "overflow-clip",
    "overflow-x-auto",
    "overflow-x-scroll",
    "overflow-x-hidden",
    "overflow-x-clip",
    "overflow-auto",
}
OVERFLOW_GUARD_VALUES = {"hidden", "clip", "auto", "scroll"}
CLASS_SELECTOR_RE = re.compile(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)")
EXPLICIT_ALT_ATTR_NAMES = {
    "alt",
    ":alt",
    "v-bind:alt",
    "[alt]",
    "bind-alt",
    "[attr.alt]",
    "attr.alt",
}
CSS_TIMING_KEYWORDS = {
    "ease",
    "linear",
    "ease-in",
    "ease-out",
    "ease-in-out",
    "step-start",
    "step-end",
    "normal",
    "allow-discrete",
    "!important",
}
SAFE_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
SAFE_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


@dataclass(frozen=True)
class UiFinding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    detail: str


@dataclass(frozen=True)
class UiCheckReport:
    status: str
    passed: bool | None
    findings: list[UiFinding]
    unknowns: list[UiFinding]
    warnings: tuple[UiFinding, ...] = ()


@dataclass(frozen=True)
class CssBlock:
    selector: str
    at_context: str
    decls: list[tuple[int, str, str]]


def load_locale_messages(lang: str, locales_dir: Path | None = None) -> dict[str, str]:
    base = locales_dir or (Path(__file__).resolve().parent.parent / "locales")
    target = base / f"{lang}.json"
    if not target.is_file():
        available = sorted(p.stem for p in base.glob("*.json")) if base.is_dir() else []
        raise FileNotFoundError(f"Locale '{lang}' not found in {base}. Available: {available}")
    data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
    return data["messages"]

