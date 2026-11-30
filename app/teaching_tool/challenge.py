"""The challenge (component C11, part 3): each checked-in student points to their own box
in the class photo (FR-5.1 – FR-5.5, FR-4.1 c-d). Simple version.

The photo is shown only on the projector, by the lecturer's window. It never goes to the
phones or to the cloud. The phone sends only an email and a box number:
  lessons/<id>/challenge/<auto id>  {"email", "box", "server_time"}   box 0 = "I am not in the photo"
The security rules accept an answer only while the challenge is open, and only with a
box number from 0 to the number of boxes. Python never decides: it lists the cases.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .attendance import Mismatch
from .course import normalize_email
from .database import Database
from .lesson import Lesson

NOT_IN_PHOTO = 0


@dataclass
class ChallengeReport:
    shared_boxes: dict = field(default_factory=dict)  # box -> emails, when more than one student chose it
    not_in_photo: list = field(default_factory=list)  # emails
    no_answer: list = field(default_factory=list)     # checked-in emails with no answer
    unchosen_boxes: list = field(default_factory=list)
    not_checked_in: list = field(default_factory=list)  # answered, but no accepted check-in

    def mismatches(self) -> list[Mismatch]:
        """FR-4.1 (c) and (d): the cases that need the lecturer."""
        out = [Mismatch("shared_box", f"box {b} chosen by {', '.join(emails)}")
               for b, emails in sorted(self.shared_boxes.items())]
        out += [Mismatch("not_in_photo", f"{e} says: I am not in the photo") for e in self.not_in_photo]
        return out

    def lines(self) -> list[str]:
        """The four lists of FR-5.5, for the window's log."""
        return [
            "Boxes chosen by more than one student: " +
            (", ".join(f"{b} ({', '.join(e)})" for b, e in sorted(self.shared_boxes.items())) or "none"),
            "I am not in the photo: " + (", ".join(self.not_in_photo) or "none"),
            "Checked in, no answer: " + (", ".join(self.no_answer) or "none"),
            "Boxes no one chose: " + (", ".join(map(str, self.unchosen_boxes)) or "none"),
        ] + (["Answered without an accepted check-in: " + ", ".join(self.not_checked_in)]
             if self.not_checked_in else [])


class Challenge:
    """One per lesson and photo. Each open() starts a new, clean challenge; the last answer of each email counts."""

    def __init__(self, db: Database, lesson: Lesson, photo):
        self.db = db
        self.lesson = lesson
        self.photo = photo  # the photo with the highest count, shown on the projector only
        self.box_count = photo.count()
        self.answers: dict[str, int] = {}  # email -> box
        self._listening = False

    def _set_open(self, is_open: bool) -> None:
        record = self.db.get(self.lesson.path()) or {}
        self.db.set(self.lesson.path(), {**record, "challenge_open": is_open, "challenge_boxes": self.box_count})

    def open(self, on_answer=None) -> None:
        """Each challenge starts clean: the lesson's earlier answers are deleted first."""
        self.db.delete_collection(self.lesson.path("challenge"))
        self.answers.clear()
        self._set_open(True)
        if not self._listening:
            self._listening = True
            self.db.listen(self.lesson.path("challenge"), lambda doc: self._handle(doc, on_answer))

    def close(self) -> None:
        """After this, the security rules reject new answers (FR-5.4)."""
        self._set_open(False)

    def _handle(self, doc: dict, on_answer) -> None:
        email, box = normalize_email(doc.get("email", "")), doc.get("box")
        if not email or not isinstance(box, int) or not 0 <= box <= self.box_count:
            return  # the rules already reject these; this is a backup
        self.answers[email] = box
        if on_answer:
            on_answer(email, box)

    def report(self, checked_in: set) -> ChallengeReport:
        checked_in = {normalize_email(e) for e in checked_in}
        by_box = defaultdict(list)
        for email, box in sorted(self.answers.items()):
            by_box[box].append(email)
        return ChallengeReport(
            shared_boxes={b: e for b, e in by_box.items() if b != NOT_IN_PHOTO and len(e) > 1},
            not_in_photo=by_box.get(NOT_IN_PHOTO, []),
            no_answer=sorted(checked_in - set(self.answers)),
            unchosen_boxes=[b for b in range(1, self.box_count + 1) if b not in by_box],
            not_checked_in=sorted(set(self.answers) - checked_in),
        )

    def results(self, checked_in: set) -> list[Mismatch]:
        """The mismatches for the lecturer (design.md, 2.2): boxes chosen twice, and "not in the photo"."""
        return self.report(checked_in).mismatches()


def numbered_image(photo, max_width: int, max_height: int) -> Image.Image:
    """The photo, scaled to fit, with each box drawn and numbered 1..n (FR-5.2). For the projector only."""
    img = ImageOps.exif_transpose(Image.open(photo.path)).convert("RGB")
    scale = min(max_width / img.width, max_height / img.height, 1.0)
    img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))))
    draw = ImageDraw.Draw(img)
    size = max(14, img.height // 30)
    try:
        font = ImageFont.truetype("arialbd.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    for n, box in enumerate(photo.boxes, start=1):
        x1, y1, x2, y2 = (v * scale for v in box.xyxy)
        draw.rectangle((x1, y1, x2, y2), outline="yellow", width=max(2, size // 8))
        label = str(n)
        left, top, right, bottom = draw.textbbox((x1, y1), label, font=font)
        draw.rectangle((left - 3, top - 3, right + 3, bottom + 3), fill="black")
        draw.text((x1, y1), label, fill="yellow", font=font)
    return img
