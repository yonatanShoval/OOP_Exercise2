"""Pack one repository into one text for the LLM (component C16, RepoBundler). From the tools test
(tools-tests/07-homework-review/python/bundle_repo.py), changed to read straight from GitHub.

Why not always a zip: a student repository with data sets can be over 100 MB (one of the two
test repositories was), while the review needs only about 150,000 characters of text.

Safety: everything is read in memory. Nothing is written to disk, and no file from the
repository is ever run. Only small text files are read; the rest are listed with their sizes.
"""
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile

TEXT_EXT = {".md", ".py", ".java", ".c", ".cpp", ".h", ".txt", ".toml", ".yml", ".yaml", ".cfg", ".csv"}
MAX_CSV = 5_000            # small CSV files only (inputs like the lecturer's example)
MAX_TEXT_FILE = 1_000_000  # bytes; a bigger "text" file is listed, not read
DEFAULT_BUDGET = 150_000   # characters per repository (100,000 left out the main code of a repo with long docs)
MAX_ZIP = 100 * 1024 * 1024  # bytes downloaded per repository
# Any link inside a repository counts: /tree/..., /blob/..., .git, ?query (the lecturer's Google Form export).
GITHUB_LINK = re.compile(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/?#].*)?$",
                         re.IGNORECASE)


def priority(rel: str) -> int:
    """Lower number = included first."""
    low = rel.lower()
    name = low.rsplit("/", 1)[-1]
    if low == "readme.md":
        return 0
    if name in ("srs.md", "algorithm.md", "testing.md"):
        return 1
    if name == "ex0.py":
        return 2
    is_code = low.endswith((".py", ".java", ".c", ".cpp", ".h"))
    is_test = low.startswith(("tests/", "test/")) or name.startswith("test_")
    is_helper = "generat" in low or low.startswith("tools/")
    if is_code and not is_test and not is_helper:
        return 3  # the main source code, before the other docs
    if low.endswith(".md"):
        return 4
    if is_test:
        return 5
    if is_helper:
        return 6
    return 7


def parse_link(text: str) -> tuple[str, str] | None:
    """(owner, repo) of a public GitHub repository link, or None."""
    m = GITHUB_LINK.match(text.strip())
    return (m.group(1), m.group(2)) if m else None


HEADERS = {"User-Agent": "teaching-tool-homework-review"}


def _get(url: str, max_bytes: int) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"{url}: over {max_bytes // (1024 * 1024)} MB")
    return data


class RepoFiles:
    """The files of one repository: (path, size) for each, and a way to read one. Read only."""

    def __init__(self, entries: list[tuple[str, int]], read):
        self.entries = sorted(e for e in entries if e[0] and ".git/" not in e[0] and not e[0].startswith(".git/"))
        self.read = read

    @classmethod
    def from_zip(cls, zip_bytes: bytes) -> "RepoFiles":
        """From a zip in memory. Nothing is extracted to disk."""
        z = zipfile.ZipFile(io.BytesIO(zip_bytes))
        infos = [i for i in z.infolist() if not i.is_dir()]
        # GitHub puts everything under one top folder, "<repo>-<branch>/"; drop it.
        rel = {(i.filename.split("/", 1)[1] if "/" in i.filename else i.filename): i for i in infos}
        return cls([(name, i.file_size) for name, i in rel.items()], lambda name: z.read(rel[name]))

    @classmethod
    def from_github(cls, owner: str, repo: str) -> "RepoFiles":
        """One API request for the file list with sizes; then only the text files that are needed, raw."""
        listing = json.loads(_get(f"https://api.github.com/repos/{owner}/{repo}/git/trees/HEAD?recursive=1",
                                  20 * 1024 * 1024))
        entries = [(t["path"], t.get("size", 0)) for t in listing.get("tree", []) if t.get("type") == "blob"]
        raw = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/"
        return cls(entries, lambda name: _get(raw + urllib.parse.quote(name), MAX_TEXT_FILE))


def download_repo(owner: str, repo: str) -> RepoFiles:
    """The GitHub API first (no big download). If it fails, for example over the limit of 60
    requests per hour without an account, the whole repository as a zip, up to MAX_ZIP."""
    try:
        return RepoFiles.from_github(owner, repo)
    except (urllib.error.URLError, ValueError, KeyError):
        return RepoFiles.from_zip(_get(f"https://github.com/{owner}/{repo}/archive/HEAD.zip", MAX_ZIP))


class RepoBundler:
    def __init__(self, budget: int = DEFAULT_BUDGET):
        self.budget = budget

    def bundle(self, files: RepoFiles, label: str) -> str:
        """The file tree with sizes, then the text files, most important first, within the budget."""
        tree = "\n".join(f"{size:>10,}  {name}" for name, size in files.entries)

        def readable(name, size):
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name.rsplit("/", 1)[-1] else ""
            return ext in TEXT_EXT and size <= MAX_TEXT_FILE and not (ext == ".csv" and size > MAX_CSV)
        candidates = sorted(((n, s) for n, s in files.entries if readable(n, s)),
                            key=lambda e: (priority(e[0]), e[0]))

        parts, used, skipped = [], 0, []
        for name, size in candidates:
            if used + size > self.budget:  # size in bytes >= characters, so this never cuts too late
                skipped.append(name)
                continue
            text = files.read(name).decode("utf-8", errors="replace")
            parts.append(f"\n===== FILE: {name} =====\n{text}")
            used += len(text)

        return (f"##### {label} #####\n\n--- File tree (bytes) ---\n{tree}\n"
                + "".join(parts)
                + f"\n\n--- Not included (over the {self.budget:,}-character budget) ---\n"
                + ("\n".join(skipped) or "(none)") + "\n")
