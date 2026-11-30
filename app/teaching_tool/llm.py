"""The LLM engine (component C5 / C16): one interface, so the logic does not depend on Gemini.

`LlmEngine.ask(prompt, text)` is all the summary and the review need. A test gives them a
fake engine instead, with no network and no key (design.md, section 3).
"""
import time
from abc import ABC, abstractmethod
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = REPO_ROOT / "secrets" / "gemini_api_key.txt"  # blocked by .gitignore
WAITS_S = (30, 60)  # D45: at most 3 tries, waiting 30 s and then 60 s between them


class LlmUnavailable(Exception):
    """The model stayed busy (503) after all the tries."""


class LlmEngine(ABC):
    model = "unknown"

    @abstractmethod
    def ask(self, prompt: str, text: str) -> str:
        """Send the prompt with the text, and return the answer."""


class GeminiLlmEngine(LlmEngine):
    """The Gemini API, free tier. On free-tier data use, see D38 and D42."""

    def __init__(self, model: str, key_file: Path = KEY_FILE, sleep=time.sleep, on_progress=None,
                 client=None):
        self.model = model
        self.key_file = key_file
        self.sleep = sleep
        self.on_progress = on_progress or (lambda message: None)
        self._client = client

    def _send(self, contents: str) -> str:
        if self._client is None:
            from google import genai  # imported here, so tests and the window start without it
            self._client = genai.Client(api_key=Path(self.key_file).read_text(encoding="utf-8").strip())
        response = self._client.models.generate_content(model=self.model, contents=contents)
        return response.text or ""

    def ask(self, prompt: str, text: str) -> str:
        contents = prompt + "\n\n===== Attached file =====\n\n" + text
        tries = len(WAITS_S) + 1
        for attempt in range(1, tries + 1):
            self.on_progress(f"{self.model}: try {attempt} of {tries}…")
            try:
                return self._send(contents)
            except Exception as e:  # the SDK raises ServerError with code 503 when the model is busy
                if getattr(e, "code", None) != 503:
                    raise
                if attempt == tries:
                    raise LlmUnavailable(f"{self.model} was busy (503) in all {tries} tries") from e
                wait = WAITS_S[attempt - 1]
                self.on_progress(f"{self.model}: busy (503), waiting {wait} s…")
                self.sleep(wait)
