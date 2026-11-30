"""Summarizer and GeminiLlmEngine with fakes: no network, no key, no real waiting (D45, D47)."""
import pytest

from teaching_tool.llm import GeminiLlmEngine, LlmEngine, LlmUnavailable
from teaching_tool.summarizer import Summarizer, read_transcript, save_summary, to_html


class Busy(Exception):
    code = 503


class FakeClient:
    """Answers like the SDK: fails with 503 `fails` times, then returns a text."""

    def __init__(self, fails, answer="summary"):
        self.fails, self.answer, self.calls = fails, answer, 0
        self.models = self

    def generate_content(self, model, contents):
        self.calls += 1
        if self.calls <= self.fails:
            raise Busy("503 UNAVAILABLE")
        return type("Response", (), {"text": self.answer})()


def engine(model, fails, waits):
    return GeminiLlmEngine(model, sleep=waits.append, client=FakeClient(fails, f"by {model}"))


class FakeLlmEngine(LlmEngine):
    model = "fake"

    def __init__(self):
        self.asked = []

    def ask(self, prompt, text):
        self.asked.append((prompt, text))
        return "- point one"


def test_busy_twice_waits_30_then_60_and_answers():
    waits = []
    e = engine("main", fails=2, waits=waits)
    assert e.ask("P", "T") == "by main"
    assert waits == [30, 60]


def test_busy_three_times_raises_and_other_errors_are_not_retried():
    waits = []
    with pytest.raises(LlmUnavailable):
        engine("main", fails=3, waits=waits).ask("P", "T")
    assert waits == [30, 60]

    class Broken(FakeClient):
        def generate_content(self, model, contents):
            raise ValueError("bad key")
    with pytest.raises(ValueError):
        GeminiLlmEngine("main", sleep=waits.append, client=Broken(0)).ask("P", "T")


def test_summary_falls_back_after_three_busy_tries():
    waits = []
    s = Summarizer(engine("gemini-4-hydrogen", 3, waits), engine("gemini-3.6-flash", 0, waits), prompt="P")
    summary = s.summarize("the transcript")
    assert (summary.text, summary.model) == ("by gemini-3.6-flash", "gemini-3.6-flash")


def test_summarizer_sends_prompt_and_transcript_and_refuses_empty():
    fake = FakeLlmEngine()
    assert Summarizer(fake, prompt="P").summarize("hello").model == "fake"
    assert fake.asked == [("P", "hello")]
    with pytest.raises(ValueError):
        Summarizer(fake, prompt="P").summarize("  ")


def test_read_vtt_keeps_only_the_words(tmp_path):
    vtt = tmp_path / "zoom.vtt"
    vtt.write_text("WEBVTT\n\n1\n00:00:01.000 --> 00:00:04.000\nשלום לכולם\n\n2\n"
                   "00:00:05.000 --> 00:00:07.000\nהיום נדבר על סקרים\n", encoding="utf-8")
    assert read_transcript(vtt) == "שלום לכולם\nהיום נדבר על סקרים"


GEMINI_SAMPLE = """### 1. נקודות עיקריות
* **הצגת פיצ'ר 2:** הערה פשוטה.
* **פיצ'ר 3:** סקר אמריקאי.
---
### 2. החלטות ודרישות מפורשות
* **פיצ'ר 2 (הערות):**
  * חייב להיות הכי פשוט.
  * הסטודנט קובע את התזמון.
* **פיצ'ר 3 (סקרים):**
  * המרצה מתזמן את הסקר."""


def test_gemini_lists_become_real_lists_with_nesting():
    page = to_html("t", GEMINI_SAMPLE)
    assert page.count("<ul>") == 4    # two lists under the headings, two nested lists
    assert page.count("<li>") == 7
    assert "* " not in page           # no item left as plain text
    assert page.count("<h3>") == 2 and "<hr />" in page


def test_save_writes_md_and_rtl_html_next_to_the_transcript(tmp_path):

    t = tmp_path / "lesson.txt"
    t.write_text("x", encoding="utf-8")
    summary = Summarizer(FakeLlmEngine(), prompt="P").summarize("x")
    summary.text = "### נקודות\n* **סקר** פשוט"
    md_path, html_path = save_summary(summary, t)
    assert md_path.name == "lesson.summary.md" and html_path.name == "lesson.summary.html"
    assert "fake" in md_path.read_text(encoding="utf-8")
    page = html_path.read_text(encoding="utf-8")
    assert 'dir="rtl"' in page and "<strong>סקר</strong>" in page and "<h3>" in page
