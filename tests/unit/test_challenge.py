"""Challenge lists the cases of FR-5.5 and the mismatches of FR-4.1 (c, d); it never decides."""
from PIL import Image

from teaching_tool.challenge import Challenge, numbered_image
from teaching_tool.database import FakeDatabase
from teaching_tool.headcount import Box, Photo
from teaching_tool.lesson import Lesson


def started(box_count=5):
    db = FakeDatabase()
    lesson = Lesson.open(db)
    seen = []
    boxes = [Box((10 * i, 0, 10 * i + 5, 20), 0.9) for i in range(box_count)]
    challenge = Challenge(db, lesson, Photo("class.jpg", 100, boxes))
    challenge.open(on_answer=lambda email, box: seen.append((email, box)))
    return db, lesson, challenge, seen


def answer(db, lesson, email, box):
    db.add(lesson.path("challenge"), {"email": email, "box": box})


def test_start_and_stop_set_the_lesson_record_for_the_rules():
    db, lesson, challenge, _ = started(5)
    assert db.get(lesson.path())["challenge_open"] is True
    assert db.get(lesson.path())["challenge_boxes"] == 5
    challenge.close()
    assert db.get(lesson.path())["challenge_open"] is False


def test_report_lists_the_four_cases():
    db, lesson, challenge, seen = started(5)
    answer(db, lesson, "a@demo.test", 1)
    answer(db, lesson, "B@demo.test", 1)       # same box as a: shared
    answer(db, lesson, "c@demo.test", 0)       # not in the photo
    answer(db, lesson, "d@demo.test", 3)
    report = challenge.report({"a@demo.test", "b@demo.test", "c@demo.test", "d@demo.test", "e@demo.test"})
    assert report.shared_boxes == {1: ["a@demo.test", "b@demo.test"]}
    assert report.not_in_photo == ["c@demo.test"]
    assert report.no_answer == ["e@demo.test"]
    assert report.unchosen_boxes == [2, 4, 5]
    assert report.not_checked_in == []
    assert [m.kind for m in report.mismatches()] == ["shared_box", "not_in_photo"]
    assert challenge.results({"a@demo.test"}) == report.mismatches()
    assert len(seen) == 4


def test_the_last_answer_of_an_email_counts():
    db, lesson, challenge, _ = started(5)
    answer(db, lesson, "a@demo.test", 2)
    answer(db, lesson, "a@demo.test", 4)  # fixed a wrong number
    report = challenge.report({"a@demo.test"})
    assert challenge.answers == {"a@demo.test": 4}
    assert report.unchosen_boxes == [1, 2, 3, 5]


def test_bad_answers_are_ignored_and_strangers_are_listed():
    db, lesson, challenge, seen = started(3)
    answer(db, lesson, "a@demo.test", 9)      # no such box (the rules reject it too)
    answer(db, lesson, "a@demo.test", "2")    # not a number
    answer(db, lesson, "x@demo.test", 2)      # answered without a check-in
    report = challenge.report({"a@demo.test"})
    assert seen == [("x@demo.test", 2)]
    assert report.no_answer == ["a@demo.test"]
    assert report.not_checked_in == ["x@demo.test"]


def test_starting_twice_does_not_count_answers_twice():
    db, lesson, challenge, seen = started(3)
    challenge.close()
    challenge.open(on_answer=lambda email, box: seen.append((email, box)))
    answer(db, lesson, "a@demo.test", 1)
    assert len(seen) == 1


def test_a_new_challenge_starts_clean():
    db, lesson, challenge, _ = started(3)
    answer(db, lesson, "a@demo.test", 1)
    challenge.close()
    challenge.open()  # the next challenge of the same lesson
    assert db.list(lesson.path("challenge")) == []
    assert challenge.answers == {}
    assert challenge.report({"a@demo.test"}).no_answer == ["a@demo.test"]
    # A new Challenge object (a new photo) also starts clean.
    answer(db, lesson, "a@demo.test", 2)
    Challenge(db, lesson, challenge.photo).open()
    assert db.list(lesson.path("challenge")) == []


def test_closing_the_lesson_deletes_the_challenge_answers():
    db, lesson, challenge, _ = started(3)
    answer(db, lesson, "a@demo.test", 1)
    assert lesson.close() == 1
    assert db.list(lesson.path("challenge")) == []
    assert db.get(lesson.path())["challenge_open"] is False


def test_numbered_image_fits_the_projector(tmp_path):
    path = tmp_path / "class.jpg"
    Image.new("RGB", (4000, 3000), "gray").save(path)
    photo = Photo(str(path), 3000, [Box((100, 100, 600, 900), 0.9), Box((2000, 500, 2600, 1500), 0.8)])
    img = numbered_image(photo, 1600, 900)
    assert img.width <= 1600 and img.height <= 900
    assert img.getpixel((int(100 * 0.3) + 1, int(900 * 0.3))) != (128, 128, 128)  # a box line was drawn
