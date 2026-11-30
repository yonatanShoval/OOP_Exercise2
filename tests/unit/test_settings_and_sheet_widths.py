"""The window remembers only the path of the last course list; the sheet fits its columns."""
import json

import openpyxl

from teaching_tool.settings import load_last_course, load_last_dir, save_last_course, save_last_dir
from teaching_tool.xlsx_writer import MAX_WIDTH, XlsxSheetWriter


def test_last_course_list_round_trip_saves_the_path_only(tmp_path):
    course = tmp_path / "course.xlsx"
    course.write_bytes(b"not read")
    settings = tmp_path / "local_settings.json"
    save_last_course(course, settings)
    assert json.loads(settings.read_text(encoding="utf-8")) == {"last_course_list": str(course.resolve())}
    assert load_last_course(settings) == course.resolve()


def test_no_settings_or_a_missing_list_gives_none(tmp_path):
    settings = tmp_path / "local_settings.json"
    assert load_last_course(settings) is None
    save_last_course(tmp_path / "gone.xlsx", settings)
    assert load_last_course(settings) is None
    settings.write_text("{broken", encoding="utf-8")
    assert load_last_course(settings) is None


def test_last_folders_are_kept_beside_the_course_list(tmp_path):
    settings = tmp_path / "local_settings.json"
    course = tmp_path / "course.xlsx"
    course.write_bytes(b"x")
    transcripts = tmp_path / "zoom"
    transcripts.mkdir()
    assert load_last_dir("transcript", settings) is None
    save_last_course(course, settings)
    save_last_dir("transcript", transcripts / "lesson.vtt", settings)
    save_last_dir("links", tmp_path / "repos.txt", settings)
    assert load_last_course(settings) == course.resolve()  # not overwritten by the folders
    assert load_last_dir("transcript", settings) == transcripts.resolve()
    assert load_last_dir("links", settings) == tmp_path.resolve()
    assert "lesson.vtt" not in settings.read_text(encoding="utf-8")  # the folder only
    transcripts.rmdir()
    assert load_last_dir("transcript", settings) is None  # a folder that is gone is ignored


def test_columns_fit_the_longest_value_in_every_tab(tmp_path):
    writer = XlsxSheetWriter(tmp_path / "attendance.xlsx")
    writer.write_attendance("2026-11-30-1208-d065", [
        {"first_name": "F", "last_name": "L", "email": "a.long.address@demo.test", "group": "1", "status": "present"}])
    writer.write_comments("2026-11-30-1208-d065", [{"time": "2026-11-30 12:10", "text": "x" * 300}])
    wb = openpyxl.load_workbook(tmp_path / "attendance.xlsx")
    att = wb["Attendance"]
    assert att.column_dimensions["C"].width >= len("a.long.address@demo.test")
    assert att.column_dimensions["E"].width >= len("2026-11-30-1208-d065")
    com = wb["Comments"]
    assert com.column_dimensions["B"].width >= len("2026-11-30 12:10")
    assert com.column_dimensions["C"].width == MAX_WIDTH


def test_late_comments_with_no_sheet_yet_make_a_file_and_attendance_still_works(tmp_path):
    writer = XlsxSheetWriter(tmp_path / "attendance.xlsx")
    writer.write_comments("L1", [{"time": "2026-11-30 12:10", "text": "late"}])
    writer.write_attendance("L2", [
        {"first_name": "F", "last_name": "L", "email": "a@demo.test", "group": "1", "status": "present"}])
    wb = openpyxl.load_workbook(tmp_path / "attendance.xlsx")
    assert wb.sheetnames == ["Attendance", "Comments"]
    assert [c.value for c in wb["Comments"][2]] == ["L1", "2026-11-30 12:10", "late"]
    assert [c.value for c in wb["Attendance"][1]][-1] == "L2"
