# Web-based Teaching Tool

Ex2 in Introduction to Software Engineering (OOP, OOD), Ariel University.
Author: Yonatan Shoval

A simple web app that helps lecturers take attendance, run quick polls, and get AI summaries and homework reviews.

## The problem

Current online teaching tools are too complicated to use quickly in class, and most of them are not built to work with LLMs.

Attendance is the biggest problem: checking it by hand takes class time, and the lecturer has no simple way to get an accurate record.

During a lecture, there is no easy way for students to ask questions or give feedback, or for the lecturer to quickly check if the material is understood.

Automatic class summaries, like the one Zoom generates, are generic and not very useful for studying. Homework feedback rarely shows students how their solution compares to other approaches.

None of this needs a big system. It needs a few small tools that work from a phone.

## Who uses it

- **The lecturer** wants to know who is in the room without spending class time on it, get quick feedback during the lecture, and get useful summaries and reviews after it.
- **The student** wants to open a link on their phone, with no app to install.

## What I'm building

One web app with two views: a phone view for students and a dashboard for the lecturer.

1. **Attendance** (the main feature). Students check in from their phone. The lecturer can take a photo of the class to get a head count, and gets the attendance details in an online or offline spreadsheet.
2. **Comments and suggestions** that students can send during class or later.
3. **Quick polls** the lecturer can open on the spot about the current material.
4. **Lecture summary**: an ML/LLM summary of a recorded class (Zoom, Meet, Google Classroom).
5. **Homework review**: an LLM review of a submission, including how it compares to other students' work. Comparisons are anonymous.

The exact details of each feature (how check-in works, what the lecturer uploads, and so on) will be decided in the SRS.

## Out of scope

- No integration with Moodle or Zoom. Files are uploaded by hand.
- No personal information about students in the cloud, beyond the course email used to check in during the live demo. It is deleted from the cloud after the lesson, and the sheet with names stays only on the lecturer's computer.
- Only features that can be shown working in a 10-minute live demo in class.

## How to run

1. Python 3.13 or newer (tested on 3.13 and 3.14). From the repository root, in a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r app/requirements.txt
   ```
2. Put the keys in `secrets/` at the repository root. This folder is blocked by `.gitignore`, and the keys are never committed:
   - `secrets/serviceAccountKey.json`: the Firebase service-account key.
   - `secrets/gemini_api_key.txt`: the Gemini API key, needed only for the summary and the review.

   The keys are not in the repository. Without them, only the tests run (with fakes); the live demo runs on the author's computer.
3. The lecturer's window: `python app/run_lecturer.py`
4. The phone page: https://oop-exercise2.web.app
5. The unit tests (no network, no key): `python -m pytest`

## Progress

- [x] 1. Repository, problem and scope (this README)
- [x] 2. Submit the repository
- [x] 3. Tools report (every tool tested for real): [docs/tools-report.md](docs/tools-report.md)
- [x] 4. SoW: [docs/sow.md](docs/sow.md)
- [x] 5. SRS: [docs/srs.md](docs/srs.md)
- [x] 6. Use cases: [docs/use-cases.md](docs/use-cases.md)
- [x] 7. Main software components: [docs/components.md](docs/components.md)
- [x] 8. Class diagrams and sequence diagrams: [docs/design.md](docs/design.md)
- [x] 9. Testing strategy: [docs/testing.md](docs/testing.md)
- [x] 10. Demo web app: [app/](app/) (lecturer window: `python app/run_lecturer.py`; phone page: https://oop-exercise2.web.app)
- [ ] 11. Demo in class
- [x] 12. Summary of results: [docs/conclusion.md](docs/conclusion.md)

## Changes after submission (13/12)

These two fixes were made after the deadline. Both were found while rehearsing the demo.

- **One attendance sheet file for each course list.** Before the fix, "Write sheet" always added to one file, so students from different course lists (the invented demo list and the real course list) were mixed together in one sheet. Now each list has its own file, `attendance_<list name>.xlsx`. Late comments go to the sheet of their lesson's course. If no course list is loaded, the window shows a message and does not crash.
- **The links sheet for homework review** (commit `1c2c649`). Any github.com link that points into a repository is now read (`.git`, `/tree/...`, `/blob/...`), each repository is reviewed once (case-insensitive), and the window reports how many cells mentioned github.com but were not read. Before the fix, some links in a Google Form export were skipped without any message.

## License

License: AGPL-3.0 (required by Ultralytics YOLO, see docs/tools-report.md)
