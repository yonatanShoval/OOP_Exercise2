"""The lecture summary (component C15, FR-9.x): transcript in, summary out.

The window asks the lecturer to confirm before anything is sent (D42); this class does not
know the window. The main model is tried first; after its 3 tries, the fallback model (D47).
The summary file names the model that made it.
"""
import html
import re
from dataclasses import dataclass
from pathlib import Path

import markdown

from .llm import LlmEngine, LlmUnavailable

PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "summary_prompt.md"
MAIN_MODEL = "gemini-4-hydrogen"
FALLBACK_MODEL = "gemini-3.6-flash"  # summary only; the review stays on one model (D38, D47)


@dataclass
class Summary:
    text: str
    model: str


def read_transcript(path) -> str:
    """A .txt as it is. A .vtt (e.g. from Zoom) without the header, cue numbers and times."""
    raw = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() != ".vtt":
        return raw.strip()
    lines = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s == "WEBVTT" or s.isdigit() or "-->" in s or s.startswith(("NOTE", "Kind:", "Language:")):
            continue
        lines.append(s)
    return "\n".join(lines)


class Summarizer:
    def __init__(self, engine: LlmEngine, fallback: LlmEngine | None = None, prompt: str | None = None):
        self.engine = engine
        self.fallback = fallback
        self.prompt = prompt if prompt is not None else PROMPT_FILE.read_text(encoding="utf-8")

    def summarize(self, transcript: str) -> Summary:
        if not transcript.strip():
            raise ValueError("The transcript is empty.")
        try:
            return Summary(self.engine.ask(self.prompt, transcript), self.engine.model)
        except LlmUnavailable:
            if self.fallback is None:
                raise
            return Summary(self.fallback.ask(self.prompt, transcript), self.fallback.model)


def save_summary(summary: Summary, transcript_path) -> tuple[Path, Path]:
    """Save next to the transcript: <name>.summary.md and <name>.summary.html."""
    t = Path(transcript_path)
    md_path = t.with_name(t.stem + ".summary.md")
    html_path = t.with_name(t.stem + ".summary.html")
    note = f"*Summary of `{t.name}` by `{summary.model}` (Gemini API). Check it before you share it.*"
    md_path.write_text(summary.text + "\n\n---\n" + note + "\n", encoding="utf-8")
    html_path.write_text(to_html(f"Summary: {t.stem}", summary.text + "\n\n---\n" + note), encoding="utf-8")
    return md_path, html_path


LIST_ITEM = re.compile(r"^(\s*)([*+-]|\d+\.)\s")


def normalize_markdown(md_text: str) -> str:
    """Make Gemini's Markdown readable by the `markdown` package.

    Gemini writes a list right under a heading or a line of text, and nests lists with 2 spaces.
    The package needs a blank line before a list, and 4 spaces for a nested list; without
    them, the items are glued into one paragraph.
    """
    out = []
    for line in md_text.splitlines():
        m = LIST_ITEM.match(line)
        if m:
            indent = len(m.group(1).expandtabs(4))
            if indent % 4:
                line = " " * ((indent // 2) * 4) + line.lstrip()
            prev = out[-1] if out else ""
            if prev.strip() and not LIST_ITEM.match(prev):
                out.append("")
        out.append(line)
        if line.lstrip().startswith("#"):
            out.append("")
    return "\n".join(out)


def to_html(title: str, md_text: str) -> str:
    """A simple page, right to left when the text is Hebrew."""
    body = markdown.markdown(normalize_markdown(md_text), extensions=["tables"])
    rtl = re.search(r"[֐-׿]", md_text) is not None
    return f"""<!doctype html>
<html lang="{'he' if rtl else 'en'}" dir="{'rtl' if rtl else 'ltr'}">
<head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 900px; margin: 24px auto; padding: 0 16px; line-height: 1.6; }}
table {{ border-collapse: collapse; }} th, td {{ border: 1px solid #999; padding: 4px 8px; }}
code {{ background: #f2f2f2; padding: 0 3px; }}
</style></head>
<body>
{body}
</body>
</html>
"""
