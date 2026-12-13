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


def read_entries(path, skipped: list | None = None) -> list[tuple[str, str | None]]:
    """(link, student name) pairs. From an .xlsx, the name is the other text cells of the link's row;
    from a .txt (one link per line) there is no name. The names stay on this computer: they are never
    sent to Gemini. Any github.com link inside a repository counts, as https://github.com/<owner>/<repo>;
    each repository once, case-insensitive. A cell that mentions github.com but is not read is added
    to `skipped`, so the window can report it: nothing is skipped silently."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        wb = openpyxl.load_workbook(path, read_only=True)
        rows = [[str(c).strip() for c in row if isinstance(c, str) and c.strip()]
                for ws in wb.worksheets for row in ws.iter_rows(values_only=True)]
    else:
        rows = [[line.strip()] for line in path.read_text(encoding="utf-8-sig").splitlines()]
    entries, seen = [], set()
    for cells in rows:
        for c in cells:
            parsed = parse_link(c)
            if parsed is None:
                if skipped is not None and "github.com" in c.lower():
                    skipped.append(c)
                continue
            key = (parsed[0].lower(), parsed[1].lower())
            if key in seen:
                continue
            seen.add(key)
            name = " ".join(x for x in cells if x is not c and not parse_link(x))
            entries.append((f"https://github.com/{parsed[0]}/{parsed[1]}", name or None))
    return entries


def read_links(path) -> list[str]:
    """Public GitHub links from a .txt (one per line) or an .xlsx (any cell). Others are skipped; no duplicates."""
    return [link for link, _ in read_entries(path)]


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


LABEL = re.compile(r"\bRepo [A-Z]{1,3}\b")


def who(r: Review, names: dict) -> str:
    """The student's name from the links file, or the repository link when there is no name."""
    return names.get(r.link) or r.link


def report_markdown(reviews: list[Review], comparison: str, model: str, compare_model: str | None = None,
                    names: dict | None = None) -> str:
    """The lecturer report: everything, with the student next to each label. Not for sharing."""
    names = names or {}
    ranked = sorted(reviews, key=lambda r: (r.total() is None, -(r.total() or 0)))
    lines = ["# Homework review: lecturer report", "",
             "**Lecturer only. Not for sharing or projecting:** it has the students' names. "
             "Each student gets their own copy from the student-copies folder.", "",
             f"Model: `{model}` (Gemini API, free tier). The names were never sent to Gemini. This review "
             "supports a human grader and does not replace one.", "", "## Ranking by total score", "",
             "| Label | Student | Total /60 | Status |", "|---|---|---|---|"]
    for r in ranked:
        lines.append(f"| {r.label} | {who(r, names)} | {r.total() if r.total() is not None else '—'} | "
                     f"{'reviewed' if r.text else 'failed: ' + r.error} |")
    lines += ["", "## Patterns in the class", ""]
    if compare_model:
        lines += [f"*Made by `{compare_model}`. It changes no score: the ranking above comes from each "
                  "review's TOTAL line.*", ""]
    lines += [comparison, ""]
    for r in reviews:
        lines += [f"## {r.label}: {who(r, names)}", "", r.text or f"**Failed:** {r.error}", ""]
    return "\n".join(lines) + "\n"


def student_markdown(r: Review, comparison: str) -> str:
    """One student's copy: their own review, and the class patterns. No names, no other label or score."""
    patterns = LABEL.sub(lambda m: m.group(0) if m.group(0) == r.label else "another submission", comparison)
    return (f"# Your homework review ({r.label})\n\n"
            "This review was made by an LLM (Gemini). It supports the human grader and does not replace one.\n\n"
            f"{r.text}\n\n## Patterns in the class\n\n{patterns}\n")


def safe_file_name(text: str) -> str:
    """Letters (any language), digits, spaces, '-' and '_' only."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)).strip()[:80] or "student"


def save_report(reviews: list[Review], comparison: str, model: str, links_path,
                compare_model: str | None = None, names: dict | None = None) -> tuple[Path, Path, Path]:
    """Save next to the links file: the lecturer report <name>.review.md / .html, and one copy per
    reviewed student in student-copies/. Returns (report .md, report .html, the copies folder)."""
    names = names or {}
    p = Path(links_path)
    md = report_markdown(reviews, comparison, model, compare_model, names)
    md_path, html_path = p.with_name(p.stem + ".review.md"), p.with_name(p.stem + ".review.html")
    md_path.write_text(md, encoding="utf-8")
    html_path.write_text(to_html(f"Lecturer report: {p.stem}", md), encoding="utf-8")
    copies = p.parent / "student-copies"
    copies.mkdir(exist_ok=True)
    for r in reviews:
        if not r.text:
            continue  # a failed review has no copy; the lecturer report lists it
        name = names.get(r.link)
        file_name = safe_file_name(f"{r.label} - {name}" if name else r.label) + ".html"
        (copies / file_name).write_text(to_html(f"Your homework review ({r.label})",
                                                student_markdown(r, comparison)), encoding="utf-8")
    return md_path, html_path, copies
