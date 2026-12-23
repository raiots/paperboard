"""Mechanical architecture guardrails derived from AGENTS.md."""

import ast
import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

from paperboard.renderer.palette import SPECTRA_6_COLORS, SPECTRA_6_MEASURED_COLORS

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_SOURCE_LINES = 200
HARDWARE_MODULES = {"spidev", "gpiod"}
EXTERNAL_ASSET_PATTERN = re.compile(r"""(?:https?:)?//[^\s"'()]+""", re.IGNORECASE)


def test_font_binaries_are_not_tracked() -> None:
    if not (PROJECT_ROOT / ".git").exists():
        return  # The ROCK 3C rsync copy has no Git metadata.
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=PROJECT_ROOT)
    assert not [
        name for name in files.split(b"\0") if name.lower().endswith((b".ttf", b".otf", b".ttc"))
    ]


def test_python_source_files_stay_within_line_budget() -> None:
    source_root = PROJECT_ROOT / "src" / "paperboard"
    files = sorted(source_root.rglob("*.py"))

    assert files, "expected Python source files"
    violations = [_line_violation(path) for path in files if _line_count(path) > MAX_SOURCE_LINES]
    assert violations == []


def test_hardware_libraries_are_not_imported_outside_drivers() -> None:
    source_root = PROJECT_ROOT / "src" / "paperboard"
    violations: list[str] = []

    for path in sorted(source_root.rglob("*.py")):
        relative = path.relative_to(source_root)
        if relative.parts and relative.parts[0] == "drivers":
            continue
        imported = _imported_roots(path)
        forbidden = sorted(imported & HARDWARE_MODULES)
        if forbidden:
            violations.append(f"{relative}: {', '.join(forbidden)}")

    assert violations == []


def test_web_source_files_stay_within_line_budget() -> None:
    web_root = PROJECT_ROOT / "web"
    files = sorted(
        set(web_root.rglob("*.html")) | set(web_root.rglob("*.js")) | set(web_root.rglob("*.css"))
    )

    assert files, "expected web source files"
    violations = [_line_violation(path) for path in files if _line_count(path) > MAX_SOURCE_LINES]
    assert violations == []


def test_index_html_has_no_external_dependencies_or_inline_handlers() -> None:
    audit = IndexHtmlAudit()
    audit.feed((PROJECT_ROOT / "web" / "index.html").read_text(encoding="utf-8"))

    assert audit.external_urls == []
    assert audit.inline_handlers == []


def test_web_styles_and_scripts_have_no_external_urls() -> None:
    web_root = PROJECT_ROOT / "web"
    offenders: list[str] = []
    for path in sorted(set(web_root.rglob("*.css")) | set(web_root.rglob("*.js"))):
        for match in EXTERNAL_ASSET_PATTERN.findall(path.read_text(encoding="utf-8")):
            offenders.append(f"{path.relative_to(PROJECT_ROOT)}: {match}")

    assert offenders == []


def test_canvas_ink_indices_match_renderer_palettes() -> None:
    source = (PROJECT_ROOT / "web/scripts/utils/spectra6.js").read_text(encoding="utf-8")
    for name, inks in (
        ("CANONICAL_PALETTE", SPECTRA_6_COLORS),
        ("MEASURED_PALETTE", SPECTRA_6_MEASURED_COLORS),
    ):
        declaration = re.search(rf"const {name}\s*=\s*(\[.*?\]);", source, re.DOTALL)
        assert declaration, name
        assert json.loads(declaration[1]) == [list(ink) for ink in inks], name


def test_web_scripts_do_not_use_innerhtml() -> None:
    scripts_root = PROJECT_ROOT / "web" / "scripts"
    offenders = [
        str(path.relative_to(PROJECT_ROOT))
        for path in sorted(scripts_root.rglob("*.js"))
        if ".innerHTML" in path.read_text(encoding="utf-8")
    ]

    assert offenders == []


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _line_violation(path: Path) -> str:
    return f"{path.relative_to(PROJECT_ROOT)} has {_line_count(path)} lines"


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split(".", 1)[0])
    return roots


class IndexHtmlAudit(HTMLParser):
    """Collect external script/link URLs and inline event-handler attributes."""

    def __init__(self) -> None:
        super().__init__()
        self.external_urls: list[str] = []
        self.inline_handlers: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attribute_map = dict(attrs)
        if tag.lower() in {"script", "link"}:
            self._collect_external_url(tag, attribute_map)
        for name in attribute_map:
            if name.lower().startswith("on"):
                self.inline_handlers.append(f"{tag}[{name}]")

    def _collect_external_url(self, tag: str, attrs: dict[str, str | None]) -> None:
        for attribute in ("src", "href"):
            value = attrs.get(attribute)
            if value and value.lower().startswith(("http://", "https://", "//")):
                self.external_urls.append(f"{tag}[{attribute}]={value}")
