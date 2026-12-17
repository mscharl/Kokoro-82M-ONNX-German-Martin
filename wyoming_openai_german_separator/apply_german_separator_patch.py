from __future__ import annotations

from pathlib import Path
import re
import site

HELPERS = '''

def _protect_german_separator_dots(text: str) -> str:
    """Hide dots in German abbreviations, dates and ordinals before sentence segmentation."""
    protected = text
    for pattern in GERMAN_SEPARATOR_DOT_PATTERNS:
        protected = re.sub(
            pattern,
            lambda match: match.group(0).replace(".", GERMAN_SEPARATOR_DOT_PLACEHOLDER),
            protected,
            flags=re.IGNORECASE,
        )
    return protected


def _restore_german_separator_dots(text: str) -> str:
    """Restore dots hidden before sentence segmentation."""
    return text.replace(GERMAN_SEPARATOR_DOT_PLACEHOLDER, ".")
'''

SEGMENT_METHOD = '''

    def _segment_text(self, segmenter, text: str, **kwargs) -> list[str]:
        """Segment text while keeping common German abbreviations intact."""
        protected_text = _protect_german_separator_dots(text)
        return [
            _restore_german_separator_dots(sentence) for sentence in segmenter.segment(protected_text, **kwargs)
        ]
'''

IMPORT_LINE = "from german_text_rules import GERMAN_SEPARATOR_DOT_PATTERNS, GERMAN_SEPARATOR_DOT_PLACEHOLDER\n"


def find_handler() -> Path:
    candidates: list[Path] = []
    for package_dir in site.getsitepackages():
        candidates.append(Path(package_dir) / "wyoming_openai" / "handler.py")

    for candidate in candidates:
        if candidate.exists():
            return candidate

    joined = ", ".join(str(path) for path in candidates)
    raise FileNotFoundError(f"Could not find wyoming_openai/handler.py in: {joined}")


def replace_once(text: str, old: str, new: str) -> str:
    if old not in text:
        raise RuntimeError(
            f"Patch anchor not found:\n--- LOOKING FOR ---\n{old[:120]}"
            f"\n--- IN SOURCE (first 3000 chars) ---\n{text[:3000]}"
        )
    return text.replace(old, new, 1)


def insert_after_line(text: str, line_pattern: str, insertion: str) -> str:
    match = re.search(line_pattern, text, flags=re.MULTILINE)
    if match is None:
        raise RuntimeError(f"Patch anchor not found: {line_pattern}")
    return text[: match.end()] + insertion + text[match.end() :]


handler_path = find_handler()
source = handler_path.read_text(encoding="utf-8")
print(f"handler.py found at: {handler_path}")

if "GERMAN_SEPARATOR_DOT_PLACEHOLDER" in source:
    print("Patch already applied, skipping.")
else:
    if not re.search(r"^import re\n", source, flags=re.MULTILINE):
        source = replace_once(source, "import logging\n", "import logging\nimport re\n")

    source = insert_after_line(source, r"^from \.compatibility import [^\n]*\n", IMPORT_LINE)

    source = replace_once(
        source,
        "\nclass OpenAIEventHandler",
        HELPERS + "\nclass OpenAIEventHandler",
    )

    # Both the whole-text chunking and the streaming accumulator call segmenter.segment(...)
    source, patched_calls = re.subn(r"(?<!\w)segmenter\.segment\(", "self._segment_text(segmenter, ", source)
    if patched_calls < 2:
        raise RuntimeError(
            f"Expected at least 2 segmenter.segment() calls in handler.py, patched {patched_calls}. "
            "The upstream wyoming_openai version is probably incompatible with this patch."
        )

    source = replace_once(source, "\n    async def handle_event(", SEGMENT_METHOD + "\n    async def handle_event(")

    handler_path.write_text(source, encoding="utf-8")
    print(f"Applied German sentence separator patch to {handler_path} ({patched_calls} segment calls)")
