"""XlsxSheetWriter writes one column per lesson; Lesson.close deletes personal data (FR-1.5, FR-6.2)."""
import openpyxl

from teaching_tool.database import FakeDatabase
from teaching_tool.lesson import Lesson
import pytest

from teaching_tool.xlsx_writer import XlsxSheetWriter, sheet_path_for


def row(email, status):
    return {"first_name": "F", "last_name": "L", "email": email, "group": "1", "status": status}


def test_two_lessons_give_two_columns_and_read_back(tmp_path):
    writer = XlsxSheetWriter(tmp_path / "attendance.xlsx")
    writer.write_attendance("2026-11-26", [row("a@demo.test", "present"), row("b@demo.test", "absent")])
    writer.write_attendance("2026-11-30", [row("a@demo.test", "absent"), row("b@demo.test", "present")])
    ws = openpyxl.load_workbook(tmp_path / "attendance.xlsx").active
    assert [c.value for c in ws[1]] == ["First name", "Last name", "Email", "Group", "2026-11-26", "2026-11-30"]
    assert [c.value for c in ws[2]][4:] == ["present", "absent"]
    assert ws.max_row == 3


def test_lesson_summary_keeps_the_head_count(tmp_path):
    writer = XlsxSheetWriter(tmp_path / "attendance.xlsx")
    writer.write_attendance("L1", [row("a@demo.test", "present")])
    writer.write_lesson_summary("L1", 50, 30)
    writer.write_lesson_summary("L1", 50, 31)  # written again: replaced, not added
    ws = openpyxl.load_workbook(tmp_path / "attendance.xlsx")["Lessons"]
    assert [[c.value for c in r] for r in ws.iter_rows()] == [["Lesson", "Checked in", "Head count"], ["L1", 50, 31]]


def test_two_course_lists_give_two_sheet_files_that_never_mix(tmp_path):
    demo = sheet_path_for(tmp_path, "C:/lists/demo_list.xlsx")
    moodle = sheet_path_for(tmp_path, "C:/lists/moodle_list.xlsx")
    assert demo == tmp_path / "attendance_demo_list.xlsx" and moodle == tmp_path / "attendance_moodle_list.xlsx"
    XlsxSheetWriter(demo).write_attendance("L1", [row("a@demo.test", "present")])
    XlsxSheetWriter(moodle).write_attendance("L1", [row("b@real.test", "present")])
    emails = lambda p: [r[2] for r in openpyxl.load_workbook(p).active.iter_rows(min_row=2, values_only=True)]
    assert emails(demo) == ["a@demo.test"] and emails(moodle) == ["b@real.test"]


def test_no_course_list_loaded_is_a_clear_error_not_a_crash():
    with pytest.raises(ValueError, match="load a course list"):
        XlsxSheetWriter(None)


def test_closing_a_lesson_deletes_codes_and_check_ins():
    db = FakeDatabase()
    lesson = Lesson.open(db)
    db.add(lesson.path("codes"), {"value": "K7Q2"})
    db.add(lesson.path("checkins"), {"email": "a@demo.test", "code": "K7Q2"})
    db.add(lesson.path("checkins"), {"email": "b@demo.test", "code": "K7Q2"})
    assert lesson.close() == 3
    assert db.list(lesson.path("checkins")) == []
    assert db.get(lesson.path())["closed"] is True
