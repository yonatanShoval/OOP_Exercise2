"""Homework review with fakes: no network, no Gemini (FR-10.x, UC-13)."""
import io
import zipfile

import openpyxl

from teaching_tool.bundler import RepoBundler, RepoFiles, parse_link
from teaching_tool.llm import LlmEngine, LlmUnavailable
from teaching_tool.review import Review, ReviewCache, ReviewRunner, label, read_entries, read_links, save_report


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
    assert read_links(txt) == ["https://github.com/a/one", "https://github.com/b/two"]
    xlsx = tmp_path / "links.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["Student 01", "https://github.com/c/three"])
    wb.active.append(["Student 02", "not a link"])
    wb.save(xlsx)
    assert read_links(xlsx) == ["https://github.com/c/three"]
    assert parse_link("https://github.com/b/two.git") == ("b", "two")
    assert parse_link("https://github.com/a/one/tree/main") == ("a", "one")


def test_links_from_a_google_form_export(tmp_path):
    """Shaped like the lecturer's form export: Timestamp, Email, Link, Additional materials."""
    xlsx = tmp_path / "form.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Timestamp", "Email", "Link to your repo (e.g. https://github.com/user/repo)", "Additional materials"])
    ws.append(["1/12/2026", "a@x.com", "https://github.com/u1/r1", "https://github.com/U1/R1.git"])  # same repo again
    ws.append(["1/12/2026", "b@x.com", "https://github.com/u2/r2.git"])
    ws.append(["1/12/2026", "c@x.com", " https://github.com/u3/r3"])
    ws.append(["1/12/2026", "d@x.com", "https://github.com/u4/r4/tree/main"])
    ws.append(["1/12/2026", "e@x.com", "https://github.com/u5/r5/blob/main/START_HERE.md"])
    ws.append(["1/12/2026", "f@x.com", "https://github.com/u5/r5/blob/main/demo/video.mp4?raw=true"])  # same as u5
    wb.save(xlsx)
    skipped = []
    entries = read_entries(xlsx, skipped)
    assert [link for link, _ in entries] == [f"https://github.com/u{i}/r{i}" for i in range(1, 6)]
    assert entries[0][1] == "1/12/2026 a@x.com"  # the other text cells stay as the name, on this computer
    assert skipped == ["Link to your repo (e.g. https://github.com/user/repo)"]  # reported, not silent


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
    md_path, html_path, copies = save_report(reviews, comparison, "fake", links)
    md = md_path.read_text(encoding="utf-8")
    assert md.index("| Repo B |") < md.index("| Repo A |") < md.index("| Repo C |")
    assert "| Repo B | https://github.com/s/two | 50.0 |" in md  # no name in a .txt: the link instead
    assert "<table>" in html_path.read_text(encoding="utf-8")


def test_names_come_from_the_xlsx_row_and_never_go_to_gemini(tmp_path):
    xlsx = tmp_path / "links.xlsx"
    wb = openpyxl.Workbook()
    wb.active.append(["Dana", "Levi", "https://github.com/s/one", 7])
    wb.active.append(["https://github.com/s/two"])
    wb.save(xlsx)
    assert read_entries(xlsx) == [("https://github.com/s/one", "Dana Levi"), ("https://github.com/s/two", None)]
    engine = FakeEngine()
    zips = {"one": make_zip({"README.md": "A"}), "two": make_zip({"README.md": "B"})}
    runner = ReviewRunner(engine, fetch=lambda o, r: zips[r])
    runner.compare_class(runner.run(["https://github.com/s/one", "https://github.com/s/two"]))
    assert not any("Dana" in sent or "Levi" in sent for sent in engine.asked)


def test_a_student_copy_has_no_other_label_or_name(tmp_path):
    reviews = [Review("Repo A", "https://github.com/s/one", text="Repo A: good README.\nTOTAL: 41/60"),
               Review("Repo B", "https://github.com/s/two", text="Repo B: clear SRS.\nTOTAL: 50/60"),
               Review("Repo C", "https://github.com/s/three", error="busy")]
    names = {"https://github.com/s/one": "Dana Levi", "https://github.com/s/two": "Noam Cohen"}
    comparison = "Most READMEs are clear. Repo B shows a good SRS."  # a label that slipped through
    md_path, _, copies = save_report(reviews, comparison, "fake", tmp_path / "links.xlsx", names=names)
    lecturer = md_path.read_text(encoding="utf-8")
    assert "Dana Levi" in lecturer and "Noam Cohen" in lecturer and "Lecturer only" in lecturer
    files = sorted(f.name for f in copies.iterdir())
    assert files == ["Repo A - Dana Levi.html", "Repo B - Noam Cohen.html"]  # no copy for a failed review
    a = (copies / "Repo A - Dana Levi.html").read_text(encoding="utf-8")
    assert "good README" in a and "41/60" in a and "Most READMEs are clear" in a
    for other in ("Repo B", "Repo C", "Noam", "Cohen", "50/60", "clear SRS", "Dana", "Levi", "github.com"):
        assert other not in a, other
    assert "another submission shows a good SRS" in a
    assert not (tmp_path / "links.review.key.html").exists()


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
    md_path, html_path, copies = save_report(reviews, comparison, "fake", links_file)
    assert "TOTAL: 50/60" in md_path.read_text(encoding="utf-8") and len(list(copies.iterdir())) == 2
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
    assert text.index("| Repo B |") < text.index("| Repo A |")  # ranking from TOTAL lines only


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
