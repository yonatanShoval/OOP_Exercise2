"""The lecturer's window (component C6), in tkinter.

The window holds no logic: it calls the other classes, and shows their results.
Firestore and the head counter work in background threads, so their results go
through a queue, and the window reads the queue every 200 ms.
"""
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import qrcode
from PIL import ImageTk

from .attendance import AttendanceService
from .challenge import Challenge, numbered_image
from .checkin import CheckInService, ROTATE_SECONDS
from .comments import CommentService
from .polls import PollService, DEFAULT_DURATION_S
from .course import Course
from .headcount import HeadCounter
from .lesson import Lesson
from .llm import GeminiLlmEngine
from .review import REVIEW_MODEL, ReviewCache, ReviewRunner, label, read_entries, save_report
from .settings import load_last_course, load_last_dir, save_last_course, save_last_dir
from .summarizer import FALLBACK_MODEL, MAIN_MODEL, Summarizer, read_transcript, save_summary
from .xlsx_writer import XlsxSheetWriter, sheet_path_for

CHECKIN_URL = "https://oop-exercise2.web.app/checkin.html"
LESSON_URL = "https://oop-exercise2.web.app/lesson.html"
REPO_ROOT = Path(__file__).resolve().parents[2]
PRIVATE_DIR = REPO_ROOT / "course-materials"  # blocked by .gitignore
SHEET_DIR = PRIVATE_DIR / "attendance"  # one file per course list: attendance_<list name>.xlsx
FONT = ("Segoe UI", 12)


class LecturerWindow:
    def __init__(self, db, counter: HeadCounter | None = None):
        self.db = db
        self.counter = counter or HeadCounter()
        self.events = queue.Queue()
        self.course = self.lesson = self.checkins = self.attendance = None
        self.comments = self.polls = None
        self.late_comments = None  # a closed lesson's comments, in "after" mode, until Close comments
        self.sheet_path = self.late_sheet_path = None  # the sheet of the loaded course list / of the late lesson
        self.poll_window = None
        self.best_photo = None  # the photo with the highest count: the one shown in the challenge (FR-5.2)
        self.challenge = None
        self.challenge_on = False
        self.challenge_window = None
        self.checkin_on = False
        self.sheet_written = False
        self.photo_paths = []  # this lesson's photos, deleted from the computer when the lesson closes
        self.counting = False  # True while photos are counted in the background

        self.root = tk.Tk()
        self.root.title("Teaching Tool: lecturer")
        self.root.configure(bg="white")
        # Two columns of grouped buttons, so the window fits a 1366 x 768 screen.
        self.btn = {}

        def group(parent, title):
            frame = tk.LabelFrame(parent, text=title, font=("Segoe UI", 11, "bold"), bg="white", padx=6, pady=4)
            frame.pack(fill="x", pady=(0, 8))
            return frame

        def button(frame, key, text, command):
            self.btn[key] = tk.Button(frame, text=text, command=command, font=FONT, width=21, anchor="w")
            self.btn[key].pack(pady=2)

        col1 = tk.Frame(self.root, bg="white")
        col1.pack(side="left", fill="y", padx=(10, 5), pady=10)
        col2 = tk.Frame(self.root, bg="white")
        col2.pack(side="left", fill="y", padx=5, pady=10)

        lesson = group(col1, "Lesson")
        for key, text, command in [
            ("load", "1. Load course list", self.load_course),
            ("open", "2. Open lesson", self.open_lesson),
            ("checkin", "3. Start check-in", self.toggle_checkin),
            ("photos", "4. Add class photos", self.add_photos),
            ("compare", "5. Compare", self.compare),
            ("challenge", "Start challenge", self.toggle_challenge),
            ("decide", "Decide…", self.decide),
            ("sheet", "6. Write sheet (.xlsx)", self.write_sheet),
            ("close", "7. Close lesson", self.close_lesson),
        ]:
            button(lesson, key, text, command)

        during = group(col2, "During the lesson")
        button(during, "poll", "Open a poll", self.open_poll)
        tk.Label(during, text="Comments:", font=FONT, bg="white").pack(anchor="w", pady=(6, 0))
        self.comment_mode = tk.StringVar(value="during")
        self.mode_buttons = [
            tk.Radiobutton(during, text=text, value=value, variable=self.comment_mode, font=FONT, bg="white",
                           command=self.set_comment_mode)
            for value, text in [("during", "During the lesson"), ("after", "Only after the lesson"), ("closed", "Closed")]
        ]
        for rb in self.mode_buttons:
            rb.pack(anchor="w")

        after = group(col2, "After the lesson")
        # In "after" mode: write the late comments to the sheet and close comments (UC-8).
        button(after, "close_comments", "Close comments", self.close_comments)
        # No open lesson needed (features 4 and 5).
        button(after, "summary", "Summarize lesson", self.summarize_lesson)
        button(after, "review", "Review homework", self.review_homework)
        self.summarizing = False
        self.reviewing = False

        right = tk.Frame(self.root, bg="white")
        right.pack(side="left", fill="both", expand=True, padx=10, pady=10)
        self.course_label = tk.Label(right, text="Course list: none", font=FONT, bg="white", anchor="w")
        self.course_label.pack(fill="x")
        self.counts = tk.Label(right, text="", font=("Segoe UI", 14, "bold"), bg="white", anchor="w", justify="left")
        self.counts.pack(fill="x")
        self.status = tk.Label(right, text="", font=FONT, fg="#1a5fb4", bg="white", anchor="w")
        self.status.pack(fill="x")
        self.log_box = tk.Text(right, width=60, height=20, font=("Consolas", 10), wrap="word")
        self.log_box.pack(fill="both", expand=True)

        self.projector = None
        self.qr_image = None
        self.update_buttons()
        last = load_last_course()
        if last:
            self.load_course_from(last)
        self.root.after(200, self.poll)

    # ---------- helpers ----------
    def log(self, text):
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")

    def update_buttons(self):
        has_lesson = self.lesson is not None
        self.btn["open"]["state"] = "normal" if self.course and not has_lesson else "disabled"
        for key in ("checkin", "photos", "compare", "decide", "poll", "sheet", "close"):
            self.btn[key]["state"] = "normal" if has_lesson else "disabled"
        self.btn["challenge"]["state"] = "normal" if has_lesson and self.best_photo and not self.counting \
            else "disabled"
        self.btn["challenge"]["text"] = "Stop challenge" if self.challenge_on else "Start challenge"
        for rb in self.mode_buttons:
            rb["state"] = "normal" if has_lesson else "disabled"
        if self.counting:  # one count at a time; Close lesson waits too, so no photo is deleted mid-count
            self.btn["photos"]["state"] = self.btn["close"]["state"] = "disabled"
        self.btn["close_comments"]["state"] = "normal" if self.late_comments else "disabled"
        self.btn["summary"]["state"] = "disabled" if self.summarizing else "normal"
        self.btn["review"]["state"] = "disabled" if self.reviewing else "normal"
        self.btn["checkin"]["text"] = "3. Stop check-in" if self.checkin_on else "3. Start check-in"
        self.show_counts()

    def show_counts(self):
        if not self.checkins:
            self.counts["text"] = "No lesson open."
            return
        c = self.checkins.counts
        count = self.attendance.lesson_count()
        # Expired codes are rejected by the security rules, at the entrance, and never reach Python.
        # This count is only what the backup check in Python caught, so it is almost always 0.
        self.counts["text"] = (f"Accepted: {len(c.accepted)}    Unknown emails: {len(c.unknown_emails)}    "
                               f"Rejected by backup check: {c.rejected}\n"
                               f"Head count: {count if count is not None else '—'}")

    def poll(self):
        """Read results from background threads (Firestore listener, head counter)."""
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "checkin":
                    self.log(f"check-in {value.status}: {value.email}")
                elif kind == "photo":
                    self.attendance.add_photo_count(value.count())
                    self.photo_paths.append(value.path)
                    if self.best_photo is None or value.count() > self.best_photo.count():
                        self.best_photo = value
                    self.log(f"{Path(value.path).name}: {value.count()} people")
                elif kind == "challenge":
                    email, box = value
                    self.log(f"challenge: {email} → " + ("not in the photo" if box == 0 else f"box {box}"))
                elif kind == "progress":
                    self.status["text"] = value
                elif kind == "counting_done":
                    self.counting = False
                    self.status["text"] = f"Counting done: {value} photo(s)."
                    self.update_buttons()
                elif kind == "comment":
                    self.log(f"COMMENT: {value['text']}")
                elif kind == "answer":
                    self.show_poll(value)
                elif kind == "llm_progress":
                    self.log("  " + value)
                elif kind == "summary_done":
                    self.summarizing = False
                    md_path, html_path, model = value
                    self.log(f"Summary ready ({model}): {html_path}")
                    self.log(f"  also as Markdown: {md_path}")
                    self.update_buttons()
                    try:
                        os.startfile(html_path)
                    except OSError as e:
                        self.log(f"Could not open the summary automatically: {e}")
                elif kind == "review_done":
                    self.reviewing = False
                    html_path, copies, ok, total = value
                    self.log(f"Review ready: {ok} of {total} repositories reviewed.")
                    self.log(f"  Lecturer report (has names, not for sharing): {html_path}")
                    self.log(f"  Student copies (one per student, no names): {copies}")
                    self.update_buttons()
                    for target in (html_path, copies):
                        try:
                            os.startfile(target)
                        except OSError as e:
                            self.log(f"Could not open {target} automatically: {e}")
                elif kind == "review_failed":
                    self.reviewing = False
                    self.log(f"Review failed: {value}")
                    self.update_buttons()
                elif kind == "summary_failed":
                    self.summarizing = False
                    self.log(f"Summary failed: {value}")
                    self.update_buttons()
                elif kind == "error":
                    self.log(f"error: {value}")
                self.show_counts()
        except queue.Empty:
            pass
        self.root.after(200, self.poll)

    # ---------- actions ----------
    def load_course(self):
        last = load_last_course()
        path = filedialog.askopenfilename(title="Course participant list",
                                          initialdir=last.parent if last else PRIVATE_DIR,
                                          filetypes=[("Excel", "*.xlsx")])
        if path:
            self.load_course_from(path)

    def load_course_from(self, path):
        try:
            self.course = Course.load_xlsx(path)
        except (ValueError, OSError) as e:
            messagebox.showerror("Course list", str(e))
            return
        self.sheet_path = sheet_path_for(SHEET_DIR, path)
        save_last_course(path)  # the path only, never the list
        self.course_label["text"] = f"Course list: {Path(path).name}"
        self.log(f"Loaded {len(self.course.students)} students from {Path(path).name}")
        for w in self.course.warnings:
            self.log("  warning: " + w)
        self.update_buttons()

    def open_lesson(self):
        self.lesson = Lesson.open(self.db)
        self.checkins = CheckInService(self.db, self.course, self.lesson)
        self.attendance = AttendanceService(self.course)
        self.checkins.listen(lambda result: self.events.put(("checkin", result)))
        self.comments = CommentService(self.db, self.lesson)
        self.comments.listen(lambda c: self.events.put(("comment", c)))
        self.comment_mode.set("during")
        self.log(f"Lesson opened: {self.lesson.id}")
        self.update_buttons()

    def toggle_checkin(self):
        self.checkin_on = not self.checkin_on
        self.lesson.set_checkin_open(self.checkin_on)
        if self.checkin_on:
            self.projector = tk.Toplevel(self.root, bg="white")
            self.projector.title("Check-in: scan with your phone")
            self.qr_label = tk.Label(self.projector, bg="white")
            self.qr_label.pack(padx=20, pady=20)
            tk.Label(self.projector, text="Scan to check in", font=("Segoe UI", 28), bg="white").pack(pady=(0, 20))
            self.projector.protocol("WM_DELETE_WINDOW", self.toggle_checkin)
            self.rotate()
            self.log("Check-in started")
        else:
            if self.projector:
                self.projector.destroy()
                self.projector = None
            self.log("Check-in stopped")
        self.update_buttons()

    def rotate(self):
        """Show a new code every 10 s. Its validity is checked with server times, not with this timer."""
        if not self.checkin_on:
            return
        code = self.checkins.next_code()
        url = f"{CHECKIN_URL}?l={self.lesson.id}&t={code}"
        self.qr_image = ImageTk.PhotoImage(qrcode.make(url, box_size=14, border=4).get_image())
        self.qr_label.configure(image=self.qr_image)
        self.root.after(ROTATE_SECONDS * 1000, self.rotate)

    def add_photos(self):
        paths = filedialog.askopenfilenames(title="Class photos", initialdir=PRIVATE_DIR,
                                            filetypes=[("Photos", "*.jpg *.jpeg *.png *.heic *.heif")])
        if not paths:
            return
        heic = [Path(p).name for p in paths if Path(p).suffix.lower() in (".heic", ".heif")]
        if heic:
            # The model's image reader cannot open HEIC, the iPhone's default photo format.
            messagebox.showwarning(
                "Photo format", "HEIC photos are not supported:\n" + "\n".join(heic) +
                "\n\nSend the photo as JPEG. For example, email it to yourself from the iPhone "
                "(Mail sends JPEG), or set the iPhone camera to Settings > Camera > Formats > "
                "Most Compatible.")
            paths = [p for p in paths if Path(p).suffix.lower() not in (".heic", ".heif")]
            if not paths:
                return
        self.log(f"Counting {len(paths)} photo(s) on this computer, about 20 s each…")
        self.counting = True
        self.update_buttons()

        def work():
            # Runs in a background thread, so the window does not freeze (about 20 s per phone photo).
            for i, p in enumerate(paths, start=1):
                self.events.put(("progress", f"Counting photo {i} of {len(paths)}…"))
                try:
                    self.events.put(("photo", self.counter.count(p)))
                except Exception as e:  # shown in the window, not lost in the thread
                    self.events.put(("error", e))
            self.events.put(("counting_done", len(paths)))
        threading.Thread(target=work, daemon=True).start()

    def compare(self):
        c = self.checkins.counts
        mismatches = self.attendance.compare(c.accepted, c.unknown_emails)
        if not mismatches:
            self.log("Compare: no mismatch.")
        for m in mismatches:
            self.log(f"MISMATCH ({m.kind}): {m.details}")

    def write_sheet(self):
        rows = self.attendance.rows(self.checkins.counts.accepted)
        try:
            writer = XlsxSheetWriter(self.sheet_path)
            where = writer.write_attendance(self.lesson.id, rows)
            writer.write_lesson_summary(self.lesson.id, len(self.checkins.counts.accepted),
                                        self.attendance.lesson_count())
            writer.write_comments(self.lesson.id, self.comments.rows())
        except PermissionError:
            self.log("The sheet is open in Excel. Close it, then click Write sheet again.")
            return
        except ValueError as e:
            self.log(str(e))
            return
        present = sum(r["status"] == "present" for r in rows)
        self.sheet_written = True
        self.log(f"Sheet written: {where} ({present} present of {len(rows)})")
        self.open_sheet(self.sheet_path)

    def close_lesson(self):
        if not self.sheet_written and not messagebox.askyesno(
                "Close lesson", "The sheet was not written yet. Close anyway?"):
            return
        if self.checkin_on:
            self.toggle_checkin()
        if self.challenge_on:
            self.toggle_challenge()
        deleted = self.lesson.close()
        self.log(f"Lesson closed. Deleted {deleted} records (codes, check-ins and challenge answers) "
                 f"from the cloud.")
        self.delete_photos()
        if self.poll_window:
            self.poll_window.destroy()
            self.poll_window = None
        if self.comment_mode.get() == "after":
            # Comments open now. The window keeps listening; the window must stay open until Close comments.
            self.late_comments = self.comments
            self.late_sheet_path = self.sheet_path  # the late comments go to this lesson's course sheet
            self.log("Comments are open after the lesson. Keep this window open, "
                     "and click Close comments when you are done.")
        self.lesson = self.checkins = self.attendance = self.comments = self.polls = None
        self.sheet_written = False
        self.photo_paths = []
        self.best_photo = self.challenge = None
        self.update_buttons()

    def toggle_challenge(self):
        """Show the numbered photo on the projector, collect answers, and list the cases (UC-5)."""
        if not self.challenge_on:
            if self.challenge is None or self.challenge.photo is not self.best_photo:
                self.challenge = Challenge(self.db, self.lesson, self.best_photo)
            self.challenge.open(on_answer=lambda email, box: self.events.put(("challenge", (email, box))))
            self.challenge_on = True
            self.challenge_window = tk.Toplevel(self.root, bg="black")
            self.challenge_window.title("Challenge: find your box")
            self.challenge_window.protocol("WM_DELETE_WINDOW", self.toggle_challenge)
            tk.Label(self.challenge_window, text="Find yourself. On the lesson page, type your box number.",
                     font=("Segoe UI", 22, "bold"), fg="white", bg="black").pack(pady=(10, 5))
            w, h = self.root.winfo_screenwidth() * 0.9, self.root.winfo_screenheight() * 0.75
            self.challenge_image = ImageTk.PhotoImage(numbered_image(self.best_photo, int(w), int(h)))
            tk.Label(self.challenge_window, image=self.challenge_image, bg="black").pack(padx=10, pady=(0, 10))
            self.log(f"Challenge started: {Path(self.best_photo.path).name}, {self.best_photo.count()} boxes, "
                     f"on the projector only.")
        else:
            self.challenge.close()
            self.challenge_on = False
            if self.challenge_window:
                self.challenge_window.destroy()
                self.challenge_window = None
            report = self.challenge.report(self.checkins.counts.accepted)
            self.log("Challenge closed. Results:")
            for line in report.lines():
                self.log("  " + line)
            for m in report.mismatches():
                self.log(f"MISMATCH ({m.kind}): {m.details}")
            self.log("The lecturer decides: use Decide… for each student.")
        self.update_buttons()

    def decide(self):
        """The lecturer's decision for one student, by email (UC-6). The system never decides by itself."""
        email = simpledialog.askstring("Decide", "Student email:", parent=self.root)
        if not email:
            return
        student = self.course.find(email.strip().lower())
        if student is None:
            messagebox.showerror("Decide", f"{email} is not on the course list.\n"
                                           "Add the student to the list, and load it again.")
            return
        answer = messagebox.askyesnocancel("Decide", f"{student.first_name} {student.last_name}\n{student.email}"
                                                     f"\n\nPresent? (Yes = present, No = absent)")
        if answer is None:
            return
        self.attendance.decide(student.email, answer)
        self.log(f"DECISION: {student.email} → {'present' if answer else 'absent'}")

    def summarize_lesson(self):
        """Feature 4: a transcript file in, a summary next to it (FR-9.x). Sent only after confirmation (D42)."""
        path = filedialog.askopenfilename(title="Lecture transcript",
                                          initialdir=load_last_dir("transcript") or PRIVATE_DIR,
                                          filetypes=[("Transcript", "*.txt *.vtt")])
        if not path:
            return
        save_last_dir("transcript", path)  # the folder only
        try:
            text = read_transcript(path)
        except (OSError, UnicodeDecodeError) as e:
            messagebox.showerror("Summarize lesson", f"Could not read the transcript:\n{e}")
            return
        if not text:
            messagebox.showerror("Summarize lesson", "The transcript is empty.")
            return
        if not messagebox.askyesno(
                "Send the transcript to Gemini?",
                f"{Path(path).name}: {len(text):,} characters.\n\n"
                f"It will be sent to the Gemini API (free tier), model {MAIN_MODEL}; "
                f"if it stays busy, {FALLBACK_MODEL}.\n\n"
                "On the free tier, Google uses the content to improve its products. The transcript may "
                "hold names and voices of students.\n\nSend it?"):
            self.log("Summary: not sent, at the lecturer's choice. The transcript stays on this computer.")
            return
        self.summarizing = True
        self.update_buttons()
        self.log(f"Summarizing {Path(path).name} in the background…")
        progress = lambda message: self.events.put(("llm_progress", message))

        def work():
            try:
                summarizer = Summarizer(GeminiLlmEngine(MAIN_MODEL, on_progress=progress),
                                        GeminiLlmEngine(FALLBACK_MODEL, on_progress=progress))
                summary = summarizer.summarize(text)
                md_path, html_path = save_summary(summary, path)
                self.events.put(("summary_done", (md_path, html_path, summary.model)))
            except Exception as e:  # shown in the window, not lost in the thread
                self.events.put(("summary_failed", e))
        threading.Thread(target=work, daemon=True).start()

    def review_homework(self):
        """Feature 5, minimal: a file of public GitHub links in, one HTML report out (FR-10.x)."""
        path = filedialog.askopenfilename(title="Repository links (.txt, one per line, or .xlsx)",
                                          initialdir=load_last_dir("links") or PRIVATE_DIR,
                                          filetypes=[("Links", "*.txt *.xlsx")])
        if not path:
            return
        save_last_dir("links", path)  # the folder only
        try:
            skipped = []
            entries = read_entries(path, skipped)
            links = [link for link, _ in entries]
            names = {link: name for link, name in entries if name}  # stay on this computer
        except (OSError, ValueError, UnicodeDecodeError) as e:
            messagebox.showerror("Review homework", f"Could not read the links:\n{e}")
            return
        self.log(f"Links file: {len(links)} repositories; {len(skipped)} cell(s) mentioned github.com "
                 "but were not read as a repository link.")
        if not links:
            messagebox.showerror("Review homework", "No public GitHub repository links were found.\n"
                                                    "Expected: https://github.com/<owner>/<repo>")
            return
        cache = ReviewCache.next_to(path)
        needed = cache.requests_needed(links, REVIEW_MODEL)
        saved = sum(cache.get(link, label(i), REVIEW_MODEL) is not None for i, link in enumerate(links))
        if not messagebox.askyesno(
                "Send the repositories to Gemini?",
                f"{len(links)} repositories from {Path(path).name}; {saved} already have a saved review.\n\n"
                f"Each new one is read through the GitHub API (text files only, in memory; no code from it "
                f"is run), packed into text under an anonymous name (Repo A, Repo B, ...), and sent to the "
                f"Gemini API (free tier), model {REVIEW_MODEL}. Student names are never sent.\n"
                f"This run needs {needed} request(s) of the 20 allowed per day.\n\n"
                "On the free tier, Google uses the content. Send only public repositories.\n\nSend them?"):
            self.log("Review: not sent, at the lecturer's choice.")
            return
        self.reviewing = True
        self.update_buttons()
        self.log(f"Reviewing {len(links)} repositories in the background…")
        progress = lambda message: self.events.put(("llm_progress", message))

        def work():
            try:
                runner = ReviewRunner(GeminiLlmEngine(REVIEW_MODEL, on_progress=progress), on_progress=progress,
                                      compare_fallback=GeminiLlmEngine(FALLBACK_MODEL, on_progress=progress))
                reviews = runner.run(links, cache)
                comparison = runner.compare_class(reviews)
                _, html_path, copies = save_report(reviews, comparison, REVIEW_MODEL, path,
                                                   runner.compare_model, names)
                self.events.put(("review_done", (html_path, copies, sum(bool(r.text) for r in reviews),
                                                 len(reviews))))
            except Exception as e:  # shown in the window, not lost in the thread
                self.events.put(("review_failed", e))
        threading.Thread(target=work, daemon=True).start()

    def close_comments(self):
        """Close the late comments of the last lesson, and write all its comments to the sheet."""
        late = self.late_comments
        try:
            XlsxSheetWriter(self.late_sheet_path).write_comments(late.lesson.id, late.rows())
        except PermissionError:
            self.log("The sheet is open in Excel. Close it, then click Close comments again.")
            return
        except ValueError as e:
            self.log(str(e))
            return
        late.set_mode("closed")
        self.late_comments = None
        if self.lesson is None:  # the radio buttons still show the closed lesson, not a newer one
            self.comment_mode.set("closed")
        self.log(f"Comments closed. {len(late.rows())} comment(s) of {late.lesson.id} written to the sheet: "
                 f"{self.late_sheet_path}")
        self.update_buttons()
        self.open_sheet(self.late_sheet_path)

    def open_sheet(self, path):
        try:
            os.startfile(path)  # opens in Excel, so the sheet appears at once in the demo (Windows)
        except OSError as e:
            self.log(f"Could not open the sheet automatically: {e}")

    def set_comment_mode(self):
        self.comments.set_mode(self.comment_mode.get())
        self.log(f"Comments: {self.comment_mode.get()}")

    def open_poll(self):
        question = simpledialog.askstring("Open a poll", "Question:", parent=self.root)
        if not question:
            return
        options = simpledialog.askstring("Open a poll", "Options, separated by ; (at least two):", parent=self.root)
        if not options:
            return
        duration = simpledialog.askinteger("Open a poll", "Duration in seconds:", initialvalue=DEFAULT_DURATION_S,
                                           minvalue=10, maxvalue=600, parent=self.root)
        if not duration:
            return
        self.polls = PollService(self.db, self.lesson)
        try:
            self.polls.open_poll(question, options.split(";"), duration,
                                 on_answer=lambda results: self.events.put(("answer", results)))
        except ValueError as e:
            messagebox.showerror("Open a poll", str(e))
            self.polls = None
            return
        self.log(f"Poll opened for {duration} s: {question}")
        # The fixed code on the projector opens the lesson page, for phones that do not have it open (FR-8.2).
        if self.poll_window:
            self.poll_window.destroy()
        self.poll_window = tk.Toplevel(self.root, bg="white")
        self.poll_window.title("Poll: scan to answer")
        tk.Label(self.poll_window, text=question, font=("Segoe UI", 26, "bold"), bg="white",
                 wraplength=700).pack(pady=(20, 5))
        self.poll_qr = ImageTk.PhotoImage(qrcode.make(f"{LESSON_URL}?l={self.lesson.id}",
                                                      box_size=10, border=3).get_image())
        tk.Label(self.poll_window, image=self.poll_qr, bg="white").pack()
        self.poll_label = tk.Label(self.poll_window, text="", font=("Segoe UI", 20), bg="white", justify="left")
        self.poll_label.pack(pady=(5, 20))
        self.show_poll(self.polls.results(), header=f"Open for {duration} s")
        self.root.after(duration * 1000, self.end_poll)

    def show_poll(self, results, header=None):
        if not self.poll_window or not self.polls:
            return
        header = header or f"{sum(c for _, c in results)} answers"
        self.poll_label["text"] = header + "\n" + "\n".join(f"{text}: {count}" for text, count in results)

    def end_poll(self):
        if not self.polls:
            return
        results = self.polls.close_poll()
        self.log("Poll closed. Results: " + ", ".join(f"{t} {c}" for t, c in results))
        self.show_poll(results, header=f"Closed: {sum(c for _, c in results)} answers")

    def delete_photos(self):
        """After the head count is saved in the sheet, delete this lesson's photos from the computer."""
        if not self.photo_paths:
            return
        if not self.sheet_written:
            self.log("Photos were kept: the head count is not saved in a sheet yet.")
            return
        names = "\n".join(Path(p).name for p in self.photo_paths)
        if not messagebox.askyesno("Delete class photos",
                                   f"The head count is saved in the sheet.\nDelete these "
                                   f"{len(self.photo_paths)} photo(s) from this computer?\n\n{names}"):
            self.log("Photos were kept, at the lecturer's choice.")
            return
        for p in self.photo_paths:
            try:
                os.remove(p)
                self.log(f"Deleted photo: {Path(p).name}")
            except OSError as e:
                self.log(f"Could not delete {Path(p).name}: {e}")

    def run(self):
        self.root.mainloop()
