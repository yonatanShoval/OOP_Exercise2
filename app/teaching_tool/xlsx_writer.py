"""The local .xlsx attendance sheet (component C12, offline implementation).

One row per student, one column per lesson. A sheet with real names is kept only as a
file on the lecturer's computer (FR-6.3, FR-6.4, D49).
"""
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

from .sheet_writer import SheetWriter

FIXED = ["First name", "Last name", "Email", "Group"]
MAX_WIDTH = 60  # long comments stay readable without a huge column


def save_fitted(wb, path):
    """Fit every column of every tab to its longest value, then save."""
    for ws in wb.worksheets:
        for col in ws.iter_cols():
            longest = max((len(str(c.value)) for c in col if c.value is not None), default=0)
            ws.column_dimensions[get_column_letter(col[0].column)].width = min(longest + 2, MAX_WIDTH)
    wb.save(path)


def sheet_path_for(folder, course_path) -> Path:
    """One sheet file per course list, so students of different lists never mix (fix of 13/12)."""
    return Path(folder) / f"attendance_{Path(course_path).stem}.xlsx"


class XlsxSheetWriter(SheetWriter):
    def __init__(self, path: str | Path | None):
        if path is None:
            raise ValueError("No course list loaded: load a course list first.")
        self.path = Path(path)

    def write_attendance(self, lesson_name, rows):
        """Add (or replace) this lesson's column. Students are matched by email."""
        if self.path.exists():
            wb = openpyxl.load_workbook(self.path)
            if "Attendance" in wb.sheetnames:
                ws = wb["Attendance"]
            else:  # the file was made by write_comments only
                ws = wb.create_sheet("Attendance", 0)
                ws.append(FIXED)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Attendance"
            ws.append(FIXED)

        header = [c.value for c in ws[1]]
        if lesson_name in header:
            col = header.index(lesson_name) + 1
        else:
            col = len(header) + 1
            ws.cell(row=1, column=col, value=lesson_name)

        row_of = {str(ws.cell(row=r, column=3).value or "").lower(): r for r in range(2, ws.max_row + 1)}
        for data in rows:
            r = row_of.get(data["email"].lower())
            if r is None:
                r = ws.max_row + 1
                for c, key in enumerate(("first_name", "last_name", "email", "group"), start=1):
                    ws.cell(row=r, column=c, value=data[key])
                row_of[data["email"].lower()] = r
            ws.cell(row=r, column=col, value=data["status"])
        save_fitted(wb, self.path)
        return str(self.path)

    def write_lesson_summary(self, lesson_name, checked_in, head_count):
        """A "Lessons" tab: one row per lesson with its numbers (replaced if written again)."""
        wb = openpyxl.load_workbook(self.path)
        if "Lessons" not in wb.sheetnames:
            wb.create_sheet("Lessons").append(["Lesson", "Checked in", "Head count"])
        ws = wb["Lessons"]
        for r in range(2, ws.max_row + 1):
            if ws.cell(row=r, column=1).value == lesson_name:
                ws.delete_rows(r)
                break
        ws.append([lesson_name, checked_in, head_count])
        save_fitted(wb, self.path)

    def write_comments(self, lesson_name, rows):
        """The "Comments" tab. This lesson's old rows are replaced, so writing again does not repeat them."""
        if self.path.exists():
            wb = openpyxl.load_workbook(self.path)
        else:  # late comments of a lesson whose sheet was never written
            self.path.parent.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            wb.active.title = "Comments"
            wb.active.append(["Lesson", "Time", "Text"])
        if "Comments" not in wb.sheetnames:
            wb.create_sheet("Comments").append(["Lesson", "Time", "Text"])
        ws = wb["Comments"]
        for r in range(ws.max_row, 1, -1):
            if ws.cell(row=r, column=1).value == lesson_name:
                ws.delete_rows(r)
        for row in rows:
            ws.append([lesson_name, row["time"], row["text"]])
        save_fitted(wb, self.path)
