"""Homework review (component C16, ReviewRunner; FR-10.x, UC-13). Minimal version.

Stage 1: one request per repository, with scores and a TOTAL line.
Stage 2: one request with all the reviews, for patterns in the class (no scores; the ranking
table is built here, from each review's TOTAL line).
The per-repository reviews stay on one model, so the scores are fair (D38): no fallback there.
The class comparison changes no score (the ranking comes only from each review's TOTAL line),
so after 3 busy tries it may use the fallback model, like the summary (D47). The report names it.
A repository that fails (download, or 503 after 3 tries) is marked as failed, and the run
goes on with the next one (UC-13). Free tier: 20 requests per day, so N repositories take N + 1.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

import openpyxl

from .bundler import RepoBundler, download_repo, parse_link
from .llm import LlmEngine, LlmUnavailable
from .summarizer import to_html

PROMPTS = Path(__file__).resolve().parent / "prompts"
REVIEW_MODEL = "gemini-4-hydrogen"
TOTAL_LINE = re.compile(r"TOTAL:\s*(\d+(?:\.\d+)?)\s*/\s*60")


@dataclass
class Review:
    label: str
    link: str
    text: str = ""
    error: str = ""

    def total(self) -> float | None:
        m = TOTAL_LINE.search(self.text)
        return float(m.group(1)) if m else None


def read_links(path) -> list[str]:
    """Public GitHub links from a .txt (one per line) or an .xlsx (any cell). Others are skipped; no duplicates."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        wb = openpyxl.load_workbook(path, read_only=True)
        cells = [str(c) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for c in row if c]
    else:
        cells = path.read_text(encoding="utf-8-sig").splitlines()
    links = []
    for c in cells:
        c = c.strip().rstrip("/")
        if parse_link(c) and c not in links:
            links.append(c)
    return links


def label(i: int) -> str:
    """Repo A … Repo Z, then Repo AA, Repo AB, …"""
    letters = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        letters = chr(ord("A") + r) + letters
    return f"Repo {letters}"


class ReviewCache:
    """Successful reviews, saved next to the links file (<name>.review-cache.json, blocked by .gitignore).

    A review is reused only for the same link, label and model: the label is written inside the
    review text, and one model for all reviews keeps the ranking fair (D38).
    """

    def __init__(self, path):
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    @classmethod
    def next_to(cls, links_path) -> "ReviewCache":
        p = Path(links_path)
        return cls(p.with_name(p.stem + ".review-cache.json"))

    def get(self, link, label_, model) -> str | None:
        e = self.data.get(link)
        return e["text"] if e and e.get("label") == label_ and e.get("model") == model else None

    def put(self, link, label_, model, text) -> None:
        self.data[link] = {"label": label_, "model": model, "text": text}
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def requests_needed(self, links: list[str], model: str) -> int:
        """Reviews still to send, plus 1 for the class comparison when there are at least two links."""
        pending = sum(self.get(link, label(i), model) is None for i, link in enumerate(links))
        return pending + (1 if len(links) >= 2 else 0)


class ReviewRunner:
    def __init__(self, engine: LlmEngine, bundler: RepoBundler | None = None, fetch=download_repo,
                 on_progress=None, compare_fallback: LlmEngine | None = None):
        self.engine = engine
        self.compare_fallback = compare_fallback  # for the class comparison only
        self.compare_model = None  # the model that made the comparison, once it ran
        self.bundler = bundler or RepoBundler()
        self.fetch = fetch
        self.on_progress = on_progress or (lambda message: None)
        self.review_prompt = (PROMPTS / "review_prompt.md").read_text(encoding="utf-8")
        self.compare_prompt = (PROMPTS / "compare_prompt.md").read_text(encoding="utf-8")

    def run(self, links: list[str], cache: "ReviewCache | None" = None) -> list[Review]:
        """Review each link. A link with a saved review (same label, same model) is not sent again."""
        reviews = []
        for i, link in enumerate(links):
            r = Review(label(i), link)
            saved = cache.get(link, r.label, self.engine.model) if cache else None
            if saved:
                r.text = saved
                self.on_progress(f"{r.label} ({i + 1} of {len(links)}): saved review, not sent again "
                                 f"(total {r.total()})")
                reviews.append(r)
                continue
            self.on_progress(f"{r.label} ({i + 1} of {len(links)}): reading from GitHub…")
            try:
                owner, repo = parse_link(link)
                bundle = self.bundler.bundle(self.fetch(owner, repo), r.label)
                self.on_progress(f"{r.label}: {len(bundle):,} characters, asking {self.engine.model}…")
                r.text = self.engine.ask(self.review_prompt, bundle)
                if cache:
                    cache.put(link, r.label, self.engine.model, r.text)  # saved at once, so a later failure keeps it
                self.on_progress(f"{r.label}: done, total {r.total()}")
            except Exception as e:  # one failed repository does not stop the others (UC-13)
                r.error = str(e) or type(e).__name__
                self.on_progress(f"{r.label}: FAILED: {r.error}")
            reviews.append(r)
        return reviews

    def compare_class(self, reviews: list[Review]) -> str:
        done = [r for r in reviews if r.text]
        if len(done) < 2:
            return "(No class comparison: fewer than two reviews succeeded.)"
        self.on_progress(f"Class comparison of {len(done)} reviews, asking {self.engine.model}…")
        text = "\n\n".join(f"===== REVIEW OF {r.label} =====\n{r.text}" for r in done)
        try:
            try:
                answer = self.engine.ask(self.compare_prompt, text)
                self.compare_model = self.engine.model
            except LlmUnavailable:
                if self.compare_fallback is None:
                    raise
                self.on_progress(f"{self.engine.model} stayed busy; the comparison tries "
                                 f"{self.compare_fallback.model} (it changes no score)…")
                answer = self.compare_fallback.ask(self.compare_prompt, text)
                self.compare_model = self.compare_fallback.model
            return answer
        except Exception as e:  # the reviews are still written; the comparison can run again later
            self.on_progress(f"Class comparison FAILED: {e}")
            return (f"**Class comparison failed ({'busy' if isinstance(e, LlmUnavailable) else e}). "
                    "Run the review again later: the saved reviews are not sent again, "
                    "so it needs only one request.**")


def report_markdown(reviews: list[Review], comparison: str, model: str, compare_model: str | None = None) -> str:
    ranked = sorted(reviews, key=lambda r: (r.total() is None, -(r.total() or 0)))
    lines = [f"# Homework review", "",
             f"Model: `{model}` (Gemini API, free tier). This review supports a human grader and does not "
             "replace one.", "", "## Ranking by total score", "", "| Label | Total /60 | Status |",
             "|---|---|---|"]
    for r in ranked:
        lines.append(f"| {r.label} | {r.total() if r.total() is not None else '—'} | "
                     f"{'reviewed' if r.text else 'failed: ' + r.error} |")
    lines += ["", "## Class comparison", ""]
    if compare_model:
        lines += [f"*Made by `{compare_model}`. It changes no score: the ranking above comes from each "
                  "review's TOTAL line.*", ""]
    lines += [comparison, ""]
    for r in reviews:
        lines += [f"## {r.label}", "", r.text or f"**Failed:** {r.error}", ""]
    return "\n".join(lines) + "\n"  # no links: this report is safe to show in class


def key_markdown(reviews: list[Review]) -> str:
    lines = ["# Key: label to repository (lecturer only, do not share or project)", "",
             "| Label | Link |", "|---|---|"]
    return "\n".join(lines + [f"| {r.label} | {r.link} |" for r in reviews]) + "\n"


def save_report(reviews: list[Review], comparison: str, model: str, links_path,
                compare_model: str | None = None) -> tuple[Path, Path, Path]:
    """Save next to the links file: <name>.review.md / .html (anonymous), and <name>.review.key.html."""
    p = Path(links_path)
    md = report_markdown(reviews, comparison, model, compare_model)
    md_path, html_path = p.with_name(p.stem + ".review.md"), p.with_name(p.stem + ".review.html")
    key_path = p.with_name(p.stem + ".review.key.html")
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(to_html(f"Homework review: {p.stem}", md), encoding="utf-8")
    key_path.write_text(to_html(f"Key (lecturer only): {p.stem}", key_markdown(reviews)), encoding="utf-8")
    return md_path, html_path, key_path
