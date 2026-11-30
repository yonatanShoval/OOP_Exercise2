"""Homework review with fakes: no network, no Gemini (FR-10.x, UC-13)."""
import io
import zipfile

import openpyxl

from teaching_tool.bundler import RepoBundler, RepoFiles, parse_link
from teaching_tool.llm import LlmEngine, LlmUnavailable
from teaching_tool.review import Review, ReviewCache, ReviewRunner, label, read_links, save_report


def make_zip(files: dict) -> RepoFiles:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr("repo-main/" + name, data)
    return RepoFiles.from_zip(buf.getvalue())


class FakeEngine(LlmEngine):
    model = "fake"

    def __init__(self, busy_for=()):
        self.busy_for, self.asked = busy_for, []

    def ask(self, prompt, text):
        self.asked.append(text)
        if any(f"##### {b} #####" in text for b in self.busy_for):
            raise LlmUnavailable("busy in all 3 tries")
        if "REVIEW OF" in text:
            return "| 1 | Repo B | 50 | better docs |"
        return "Scores...\nTOTAL: 50/60" if "Repo B" in text else "Scores...\nTOTAL: 41/60"


def test_links_from_txt_and_xlsx_only_public_github(tmp_path):
    txt = tmp_path / "links.txt"
    txt.write_text("https://github.com/a/one\n# a note\nhttps://gitlab.com/x/y\n"
                   "https://github.com/a/one/\nhttps://github.com/b/two.git\n", encoding="utf-8")
    assert read_links(txt) == ["https://github.com/a/one", "https://github.com/b/two.git"]
    xlsx = tmp_path / "links.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["Student 01", "https://github.com/c/three"])
    wb.active.append(["Student 02", "not a link"])
    wb.save(xlsx)
    assert read_links(xlsx) == ["https://github.com/c/three"]
    assert parse_link("https://github.com/b/two.git") == ("b", "two")
    assert parse_link("https://github.com/a/one/tree/main") is None


def test_bundle_reads_text_in_order_lists_binaries_and_never_extracts(tmp_path):
    z = make_zip({"src/main.py": "print(1)", "README.md": "# Readme", "data/big.nrrd": b"\0" * 2000,
                  "../../evil.py": "x"})
    text = RepoBundler().bundle(z, "Repo A")
    assert text.index("FILE: README.md") < text.index("FILE: src/main.py")
    assert "data/big.nrrd" in text and "FILE: data/big.nrrd" not in text
    assert list(tmp_path.iterdir()) == []  # nothing written to disk


def test_bundle_respects_the_budget():
    text = RepoBundler(budget=10).bundle(make_zip({"README.md": "x" * 8, "a.py": "y" * 8}), "Repo A")
    assert "FILE: README.md" in text and "FILE: a.py" not in text
    assert text.rstrip().endswith("a.py")  # listed under "Not included"


def test_run_reviews_each_repo_then_compares_and_a_failure_does_not_stop_it(tmp_path):
    zips = {"one": make_zip({"README.md": "A"}), "two": make_zip({"README.md": "B"}),
            "three": make_zip({"README.md": "C"})}
    engine = FakeEngine(busy_for=["Repo C"])
    runner = ReviewRunner(engine, fetch=lambda owner, repo: zips[repo])
    reviews = runner.run(["https://github.com/s/one", "https://github.com/s/two", "https://github.com/s/three"])
    assert [r.label for r in reviews] == ["Repo A", "Repo B", "Repo C"]
    assert [r.total() for r in reviews] == [41, 50, None]
    assert "busy" in reviews[2].error
    comparison = runner.compare_class(reviews)
    assert "Repo B" in comparison and len(engine.asked) == 4  # 3 reviews (1 failed) + 1 comparison
    assert "s/one" not in engine.asked[-1]  # the links never go to Gemini

    links = tmp_path / "links.txt"
    md_path, html_path, key_path = save_report(reviews, comparison, "fake", links)
    md = md_path.read_text(encoding="utf-8")
    assert md.index("| Repo B | 50.0") < md.index("| Repo A | 41.0") < md.index("| Repo C | —")
    assert "<table>" in html_path.read_text(encoding="utf-8")


def test_the_report_has_no_links_and_the_key_is_a_separate_file(tmp_path):
    reviews = [Review("Repo A", "https://github.com/s/one", text="TOTAL: 41/60"),
               Review("Repo B", "https://github.com/s/two", error="busy")]
    md_path, html_path, key_path = save_report(reviews, "comparison", "fake", tmp_path / "links.txt")
    for report in (md_path, html_path):
        text = report.read_text(encoding="utf-8")
        assert "github.com" not in text and "Key" not in text  # safe to project in class
    assert key_path.name == "links.review.key.html"
    key = key_path.read_text(encoding="utf-8")
    assert "https://github.com/s/one" in key and "https://github.com/s/two" in key


def test_a_busy_comparison_still_writes_the_report_and_the_key(tmp_path):
    class BusyCompare(FakeEngine):
        def ask(self, prompt, text):
            if "REVIEW OF" in text:
                raise LlmUnavailable("busy in all 3 tries")
            return super().ask(prompt, text)
    links_file = tmp_path / "links.txt"
    zips = {"one": make_zip({"README.md": "A"}), "two": make_zip({"README.md": "B"})}
    links = ["https://github.com/s/one", "https://github.com/s/two"]
    cache = ReviewCache.next_to(links_file)
    runner = ReviewRunner(BusyCompare(), fetch=lambda o, r: zips[r])
    reviews = runner.run(links, cache)
    comparison = runner.compare_class(reviews)
    assert "Class comparison failed (busy)" in comparison
    md_path, html_path, key_path = save_report(reviews, comparison, "fake", links_file)
    assert "TOTAL: 50/60" in md_path.read_text(encoding="utf-8") and key_path.exists()
    assert ReviewCache.next_to(links_file).requests_needed(links, "fake") == 1  # next run: the comparison only


def test_a_busy_comparison_falls_back_but_reviews_never_do(tmp_path):
    class BusyMain(FakeEngine):
        model = "main"

        def ask(self, prompt, text):
            if "REVIEW OF" in text:
                raise LlmUnavailable("busy in all 3 tries")
            return super().ask(prompt, text)

    class Fallback(FakeEngine):
        model = "fallback"
    zips = {"one": make_zip({"README.md": "A"}), "two": make_zip({"README.md": "B"})}
    fallback = Fallback()
    runner = ReviewRunner(BusyMain(), fetch=lambda o, r: zips[r], compare_fallback=fallback)
    reviews = runner.run(["https://github.com/s/one", "https://github.com/s/two"])
    assert len(fallback.asked) == 0  # the per-repo reviews stay on the main model (D38)
    comparison = runner.compare_class(reviews)
    assert len(fallback.asked) == 1 and runner.compare_model == "fallback"
    md = save_report(reviews, comparison, "main", tmp_path / "links.txt", runner.compare_model)[0]
    text = md.read_text(encoding="utf-8")
    assert "Made by `fallback`" in text
    assert text.index("| Repo B | 50.0") < text.index("| Repo A | 41.0")  # ranking from TOTAL lines only


def test_saved_reviews_are_not_sent_again(tmp_path):
    links_file = tmp_path / "links.txt"
    links = ["https://github.com/s/one", "https://github.com/s/two", "https://github.com/s/three"]
    zips = {"one": make_zip({"README.md": "A"}), "two": make_zip({"README.md": "B"}),
            "three": make_zip({"README.md": "C"})}
    cache = ReviewCache.next_to(links_file)
    assert cache.requests_needed(links, "fake") == 4  # 3 reviews + 1 comparison

    first = FakeEngine(busy_for=["Repo C"])
    ReviewRunner(first, fetch=lambda o, r: zips[r]).run(links, cache)
    assert len(first.asked) == 3

    cache = ReviewCache.next_to(links_file)  # read back from the file, as on the next run
    assert cache.requests_needed(links, "fake") == 2  # only Repo C, then the comparison
    second = FakeEngine()
    reviews = ReviewRunner(second, fetch=lambda o, r: zips[r]).run(links, cache)
    assert len(second.asked) == 1 and "##### Repo C #####" in second.asked[0]
    assert [r.total() for r in reviews] == [41, 50, 41]
    assert cache.requests_needed(links, "fake") == 1  # all saved: only the comparison
    assert cache.requests_needed(links, "another-model") == 4  # another model: nothing is reused
    assert cache.requests_needed(links[1:], "fake") == 3  # the order changed: labels differ, sent again


def test_labels_go_past_z():
    assert [label(0), label(25), label(26), label(27)] == ["Repo A", "Repo Z", "Repo AA", "Repo AB"]
