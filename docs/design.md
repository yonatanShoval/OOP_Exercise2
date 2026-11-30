# Design: Class Diagrams and Sequence Diagrams

Ex2 in Introduction to Software Engineering (OOP, OOD), Ariel University.
Project: Web-based Teaching Tool.

This document shows the Python classes of the system (class diagrams), and how they work together over time (sequence diagrams). The components are in [components.md](components.md), the requirements in [srs.md](srs.md), and the use cases in [use-cases.md](use-cases.md).

Only the Python side has classes. The phone page (C1) is a thin page with no logic, so it appears only as a participant in the sequence diagrams.

## 1. How to read the diagrams

### 1.1 Class diagrams

A box is a class. Its top part is the name, the middle part is its data (fields), and the bottom part is what it can do (methods). A box marked `<<interface>>` is an interface: it only says what must be done, not how. In Python it is an abstract class (`ABC`).

| Sign | Name | Meaning | Example in our design |
|---|---|---|---|
| Solid line, empty triangle | **Inheritance** | "Is a kind of": the child gets everything the parent has. | Not used. Our classes reuse code by composition and interfaces instead. |
| Dashed line, empty triangle | **Interface realization** | "Implements": the class does what the interface promises, in its own way. | `GeminiLlmEngine` implements `LlmEngine`. |
| Solid line, filled diamond | **Composition** | "Is made of": the part lives only inside the whole. If the whole is deleted, so are its parts. The diamond is on the side of the whole. | A `Lesson` is made of its `CheckIn`s. |
| Solid line, open arrow | **Association** | "Uses" or "knows": one class calls or holds the other. The word on the line says how. | `CheckInService` uses `Database`. |
| `<<future>>` in a box | **Future** | Designed, but not built in the app yet. | `Transcriber`, `ManualLlmEngine`, `GoogleSheetWriter`. |

The numbers at the ends of a line say how many: `1` is exactly one, and `*` is any number.

```mermaid
classDiagram
    direction TB
    class Parent
    class Child
    class Iface {
        <<interface>>
    }
    class Impl
    class Whole
    class Part
    class User
    class Used
    Parent <|-- Child : inheritance
    Iface <|.. Impl : realization
    Whole "1" *-- "*" Part : composition
    User --> Used : association
```

**In plain words:** this legend shows the four lines once, with made-up names, so you can recognize them in the real diagrams below.

**Example:** in "`Whole "1" *-- "*" Part`", one whole has any number of parts, for example, one lesson with 50 check-ins.

### 1.2 Sequence diagrams

Each column is a participant: a person, a class, or an outside service. Time runs from top to bottom. A solid arrow is a call or a message, and a dashed arrow is an answer. A frame marked `alt` shows two possible paths, and a frame marked `loop` repeats. A yellow note explains a step. A note that starts with "future" is a step that is designed but not built yet.

## 2. Class diagrams

There is one diagram per feature. The three interfaces are shown in section 2.7, in two diagrams, because together they have nine classes, and each diagram has at most eight.

### 2.1 Attendance (part 1): course, lesson and check-in

```mermaid
classDiagram
    direction TB
    class Course {
        +students: list~Student~
        +load_xlsx(path)
        +find(email) Student
    }
    class Student {
        +first_name: str
        +last_name: str
        +email: str
        +group: str
    }
    class Lesson {
        +id: str
        +date: date
        +comment_mode: CommentMode
    }
    class RotatingCode {
        +value: str
        +shown_at: datetime
    }
    class CheckIn {
        +email: str
        +code: str
        +server_time: datetime
    }
    class CheckInService {
        +start()
        +stop()
        +next_code() RotatingCode
        +accept(c: CheckIn) bool
    }
    Course "1" *-- "*" Student : has
    Lesson "1" *-- "*" RotatingCode : shows
    Lesson "1" *-- "*" CheckIn : holds
    CheckInService --> Lesson : current
    CheckInService --> Course : checks email
```

**In plain words:** a `Course` is made of `Student`s, loaded from the `.xlsx` list. A `Lesson` is made of the codes that were shown in it and the check-ins it received. `CheckInService` makes a new code every 10 seconds. For each check-in, it asks two questions:
- Was the code saved less than 60 seconds before the check-in? (The security rules ask this first; this class asks again, as a backup.)
- Is the email on the course list?

**Example with numbers:** a lesson of 90 minutes, with check-in open for the first 10 minutes. 10 minutes is 600 seconds, so `next_code()` makes 60 `RotatingCode`s. A check-in arrives at 09:05:30 with a code shown at 09:05:20: 10 seconds old, so `accept()` returns `True`. A second check-in uses a code from 09:03:50: 100 seconds old, more than 60, so `accept()` returns `False` (in practice, the security rules already rejected it at the entrance). A third has the email `x@typo.com`: `Course.find()` returns nothing, so it becomes a mismatch.

### 2.2 Attendance (part 2): head count, mismatch and challenge

```mermaid
classDiagram
    direction TB
    class Photo {
        +path: str
        +boxes: list~Box~
        +count() int
    }
    class Box {
        +number: int
        +xyxy: tuple
        +confidence: float
    }
    class HeadCounter {
        +count(photo: Photo) int
    }
    class DoubleCountRule {
        +apply(boxes) list~Box~
    }
    class AttendanceService {
        +lesson_count() int
        +compare() list~Mismatch~
        +decide(email, present)
    }
    class Mismatch {
        +kind: MismatchKind
        +details: str
    }
    class Challenge {
        +db: Database
        +photo: Photo
        +open(on_answer)
        +close()
        +report(checked_in) ChallengeReport
        +results(checked_in) list~Mismatch~
    }
    class ChallengeReport {
        +shared_boxes: dict
        +not_in_photo: list
        +no_answer: list
        +unchosen_boxes: list
        +mismatches() list~Mismatch~
    }
    Photo "1" *-- "*" Box : has
    HeadCounter --> DoubleCountRule : uses
    HeadCounter --> Photo : fills boxes
    AttendanceService --> Photo : reads counts
    AttendanceService "1" *-- "*" Mismatch : raises
    AttendanceService --> Challenge : starts
    Challenge --> Photo : shows
    Challenge --> ChallengeReport : creates
```

**In plain words:** `HeadCounter` runs the local model on a `Photo`, and fills it with `Box`es. Before that, `DoubleCountRule` merges two boxes of the same person. `AttendanceService` takes the highest count of the lesson's photos, compares it with the accepted check-ins, and raises `Mismatch`es. A `Challenge` shows one photo on the projector, collects the students' answers, and turns problems into more `Mismatch`es. It opens and closes the challenge through `Database` (the field `db`), and `report()` sorts the answers into a `ChallengeReport`, with the lists for the lecturer. `MismatchKind` has four values: a count gap, an unknown email, a box chosen twice, and "not in the photo".

**Example with numbers:** 3 photos. The model finds 31, 30 and 29 boxes. The rule merges 1 pair in the first photo, which gives 30, 30 and 29. `lesson_count()` returns the highest, 30. With 50 accepted check-ins, `compare()` returns one `Mismatch` of the kind "count gap", with "50 checked in, 30 counted". After the challenge, `results()` returns 3 more of the kind "box chosen twice".

### 2.3 Comments

```mermaid
classDiagram
    direction TB
    class Lesson {
        +id: str
        +comment_mode: CommentMode
    }
    class CommentMode {
        <<enumeration>>
        DURING
        AFTER
        CLOSED
    }
    class Comment {
        +text: str
        +server_time: datetime
    }
    class CommentService {
        +set_mode(mode: CommentMode)
        +on_new(c: Comment)
        +export(writer: SheetWriter)
    }
    class Database {
        <<interface>>
    }
    class SheetWriter {
        <<interface>>
    }
    Lesson --> CommentMode : has
    Lesson "1" *-- "*" Comment : holds
    CommentService --> Lesson : sets mode
    CommentService --> Database : listens
    CommentService --> SheetWriter : writes tab
```

**In plain words:** each `Lesson` has one `CommentMode`:
- `DURING`: open during the lesson.
- `AFTER`: open only after it.
- `CLOSED`.

`CommentService` changes the mode, listens to new comments through `Database`, and at the end writes them to the sheet through `SheetWriter`. A `Comment` has no email field, so it is anonymous by design.

**Example with numbers:** the mode is `AFTER`. During the lesson, the security rules reject 2 comments that students tried to send. After the lesson, 7 comments arrive, and `on_new()` runs 7 times. `export()` writes 7 rows to the "Comments" tab. Then the lecturer sets `CLOSED`.

### 2.4 Polls

```mermaid
classDiagram
    direction TB
    class Lesson {
        +id: str
    }
    class Poll {
        +question: str
        +options: list~str~
        +duration_s: int = 120
        +closes_at: datetime
        +is_open() bool
    }
    class Answer {
        +option: int
        +server_time: datetime
    }
    class PollService {
        +open_poll(question, options, duration_s) Poll
        +close_poll(p: Poll)
        +results(p: Poll) list~int~
    }
    class Database {
        <<interface>>
    }
    Lesson "1" *-- "*" Poll : holds
    Poll "1" *-- "*" Answer : collects
    PollService --> Poll : opens, closes
    PollService --> Database : saves, listens
```

**In plain words:** a `Lesson` holds its `Poll`s, and each `Poll` collects `Answer`s. `PollService` opens a poll with a question, a few options and a duration, closes it, and counts the answers per option. Like a comment, an `Answer` has no email.

**Example with numbers:** `open_poll("Is it clear?", ["Yes", "Partly", "No"], 120)` opens a poll at 10:00:00. So `closes_at` is 10:02:00. 41 answers arrive. At 10:02:00, `close_poll()` runs, and `is_open()` becomes `False`. `results()` returns `[25, 10, 6]`, the number of answers for each option, in order.

### 2.5 Lecture summary

```mermaid
classDiagram
    direction TB
    class Transcriber {
        <<future>>
        +transcribe(recording) str
    }
    class LecturerWindow {
        +confirm(question) bool
    }
    class Summarizer {
        +engine: LlmEngine
        +fallback: LlmEngine
        +summarize(transcript: str) Summary
    }
    class Summary {
        +text: str
        +model: str
    }
    class LlmEngine {
        <<interface>>
        +model: str
        +ask(prompt, text) str
    }
    LecturerWindow --> Transcriber : future
    LecturerWindow --> Summarizer : calls if OK
    Summarizer --> LlmEngine : main, then fallback
    Summarizer --> Summary : creates
```

**In plain words:** `Transcriber` is `<<future>>`. Transcription was tested in the tools report (faster-whisper); in the app, the lecturer gives a ready transcript (e.g. Zoom), as a `.txt` or `.vtt` file. The window (`LecturerWindow`) asks the lecturer whether to send it. Only if the lecturer confirms does the window call `Summarizer`. `Summarizer` asks the main engine; if the model stays busy after 3 tries, it asks the fallback engine. The `Summary` records which model made it.

Look at the direction of the arrows: the window knows `Summarizer`, but `Summarizer` does not know the window. So the logic does not depend on the screen, and a unit test can call `Summarizer` directly, with no window at all. `Summarizer` also does not know whether the engine is Gemini or a test fake: that is the point of the interface.

**Example with numbers:** a Zoom transcript of a 90-minute lesson. `confirm()` returns `True`, the window calls `summarize()`, and `ask()` uses 1 of the 20 requests per day, leaving 19. If `gemini-4-hydrogen` is busy 3 times, `gemini-3.6-flash` answers, and `Summary.model` is `"gemini-3.6-flash"`. If `confirm()` had returned `False`, nothing would be sent.

### 2.6 Homework review

```mermaid
classDiagram
    direction TB
    class RepoFiles {
        +entries: list
        +read(name) bytes
    }
    class RepoBundler {
        +budget: int = 150000
        +bundle(files: RepoFiles, label) str
    }
    class ReviewRunner {
        +engine: LlmEngine
        +compare_fallback: LlmEngine
        +run(links, cache) list~Review~
        +compare_class(reviews) str
    }
    class Review {
        +label: str
        +link: str
        +text: str
        +error: str
        +total() float
    }
    class ReviewCache {
        +get(link, label, model) str
        +put(link, label, model, text)
    }
    class LlmEngine {
        <<interface>>
        +ask(prompt, text) str
    }
    ReviewRunner --> RepoBundler : packs
    RepoBundler --> RepoFiles : reads
    ReviewRunner --> ReviewCache : skips saved
    ReviewRunner --> LlmEngine : asks
    ReviewRunner "1" *-- "*" Review : collects
```

**In plain words:** `ReviewRunner` goes over the links. For each link:
1. It reads the repository from GitHub into `RepoFiles`, in memory: the GitHub API first, a zip if that fails. Nothing is written to disk or run.
2. `RepoBundler` packs it into one text, under an anonymous label, such as "Repo A".
3. `ReviewRunner` sends the text to `LlmEngine`, and keeps the answer as a `Review`. `total()` reads the score from its TOTAL line.

A review saved in `ReviewCache` (same link, label and model) is not sent again. If a repository fails, its `Review` keeps the `error`, and the runner goes on. Then `compare_class()` asks for the patterns in the class. Only this request may switch to the fallback model, because it changes no score. At the end, `save_report()` writes the lecturer report, with the students' names from the links file, and one copy per student in `student-copies/`. The names never go to Gemini.

**Example with numbers:** 45 links. Day 1: 20 reviews are saved in the cache, and the rest fail over the daily quota. Days 2 and 3: the lecturer runs the same links file again, and only the missing reviews are sent. In the end, 1 repository still failed. `compare_class()` sends one request with the 44 good reviews.

### 2.7 The three interfaces

Each interface has two implementations (`GoogleSheetWriter` and `ManualLlmEngine` are still future). The other classes see only the interface, so an implementation can be replaced without changing them.

**Storage: `Database` and `SheetWriter`**

```mermaid
classDiagram
    direction TB
    class Database {
        <<interface>>
        +add(collection, data) str
        +set(path, data)
        +set_stamped(path, data)
        +get(path) dict
        +list(collection) list
        +listen(collection, callback)
        +delete_collection(collection) int
    }
    class FirestoreDatabase {
        +key_file: str
    }
    class FakeDatabase {
        +records: dict
    }
    class SheetWriter {
        <<interface>>
        +write_attendance(rows)
        +write_comments(rows)
    }
    class XlsxSheetWriter {
        +path: str
    }
    class GoogleSheetWriter {
        <<future>>
        +sheet_url: str
    }
    Database <|.. FirestoreDatabase : real
    Database <|.. FakeDatabase : for tests
    SheetWriter <|.. XlsxSheetWriter : offline
    SheetWriter <|.. GoogleSheetWriter : online
```

**In plain words:** `Database` is the only way to reach the data. In the sequence diagrams, the object behind this interface appears as `DatabaseGateway` (component C8), so that it is not confused with Firestore itself: Firestore is the database in the cloud, and the gateway is the Python door to it. The real implementation uses Firestore with the service account key. The fake one keeps everything in a Python dictionary in memory, so the unit tests need no network and no key. `SheetWriter` writes the rows to a local `.xlsx` file. `GoogleSheetWriter` is `<<future>>`: writing to a Google Sheet was tested only in the tools report.

**Example with numbers:** a unit test of `CheckInService` gives it a `FakeDatabase` with 3 check-ins: one fresh, one 100 seconds old, and one with an unknown email. The test expects 1 accepted, 1 rejected and 1 mismatch, and runs in well under a second, with no internet. In class, the same `CheckInService` gets a `FirestoreDatabase` instead, and its code does not change.

**LLM: `LlmEngine`**

```mermaid
classDiagram
    direction TB
    class LlmEngine {
        <<interface>>
        +ask(prompt, text) str
    }
    class GeminiLlmEngine {
        +model: str
        +key_file: str
    }
    class ManualLlmEngine {
        <<future>>
        +out_dir: str
    }
    class ReviewRunner
    class Summarizer
    LlmEngine <|.. GeminiLlmEngine : main
    LlmEngine <|.. ManualLlmEngine : backup
    ReviewRunner --> LlmEngine : reviews
    Summarizer --> LlmEngine : summarizes
```

**In plain words:** `LlmEngine` has one method: send a prompt and a text, and get an answer. `GeminiLlmEngine` sends them to the Gemini API, with the model name and the key file as parameters. While the model is busy, it tries at most 3 times, waiting 30 s and then 60 s. `ManualLlmEngine` is `<<future>>`: it would write the request to a file, and wait for the lecturer to paste back the answer from an LLM chat. The review and the summary both use the interface. For now, both read the same key file. A separate key and Google project for the summary is future.

**Example with numbers:** the review runs with `GeminiLlmEngine(model="gemini-4-hydrogen")`. A unit test gives `ReviewRunner` and `Summarizer` a fake engine instead, with no network and no key. Their code stays exactly the same: 0 lines change.

## 3. Sequence diagrams

### 3.1 Check-in

```mermaid
sequenceDiagram
    actor S as Student
    participant P as Phone page
    participant F as Firestore
    participant D as DatabaseGateway
    participant K as CheckInService
    participant C as Course
    participant W as Window
    K->>D: save code + time
    K->>W: show code
    S->>P: scan code
    P->>F: add check-in
    Note over F: rules: check-in open?<br/>code under 60 s old?
    F-->>D: new check-in
    D->>K: on_new(check-in)
    K->>K: code age < 60 s? (backup)
    K->>C: find(email)
    C-->>K: student
    K->>W: accepted: 1 more
    P-->>S: "Check-in received"
```

**In plain words:**
1. `CheckInService` saves each new code with the server time, and the window shows it.
2. The student scans the code. The page adds a check-in to Firestore, and the database adds the server time. The security rules check at the entrance that check-in is open and that the code is less than 60 seconds old. If not, the write is rejected, and the phone says why: the code expired, or check-in is closed.
3. Firestore pushes it to Python, through the gateway.
4. `CheckInService` checks the age of the code and the email.
5. The window shows one more accepted check-in.

The page tells the student "Check-in received" as soon as Firestore saved it. Because the rules checked the code first, a saved check-in always had a valid code. Python then checks the email against the course list.

Why the check is at the entrance: in the phone test on 25/11, the code was checked only in Python, after the write had already succeeded. A check-in with an expired code was saved, so the phone said "received", while Python rejected it. The student believed they had checked in, but had not (D52).

**Example with numbers:** the code "K7Q2" is shown at 09:05:20. The student scans it, and the check-in gets the server time 09:05:27. The age is 7 seconds, less than 60, so the security rules let it in, and the check-in passes. The email is on the list. The window counter goes from 41 to 42.

### 3.2 Attendance: head count, mismatch, challenge and decision

```mermaid
sequenceDiagram
    actor L as Lecturer
    participant W as Window
    participant H as HeadCounter
    participant A as AttendanceService
    participant Ch as Challenge
    participant G as DatabaseGateway
    participant F as Firestore
    participant P as Phone pages
    L->>W: add 3 photos
    W->>H: count(photo) × 3
    H-->>A: 30, 30, 29
    A->>A: max = 30, vs 50
    A-->>W: mismatch alert
    L->>W: start challenge
    W->>Ch: open()
    Note over W: photo with numbered boxes,<br/>shown on the projector only
    Ch->>G: challenge open
    G->>F: save "open"
    P->>F: box numbers
    F-->>G: new answers
    G->>Ch: answers
    L->>W: close challenge
    Ch-->>W: results lists
    L->>W: decide each case
    W->>A: decide(email, present)
    Note over A: then SheetWriter<br/>writes the sheet
```

**In plain words:** the lecturer adds the photos. `HeadCounter` counts each one, and `AttendanceService` takes the highest count and compares it with the check-ins. Because they differ, the window shows an alert. The lecturer starts a challenge:
- **The photo:** the window shows it on the projector only, with a number on each box. No arrow carries the photo anywhere: it never leaves the lecturer's computer.
- **The phones:** `Challenge` marks the challenge as open in Firestore, so the phones show a box-number field.
- **The answers:** the students type box numbers on their phones. The phones never talk to the lecturer's computer directly, so the answers go phone → Firestore → `DatabaseGateway` → `Challenge`.

After closing, the window shows the lists. The lecturer decides each case, and then `SheetWriter` writes the sheet. It is not drawn here, to keep the diagram at eight participants.

**Example with numbers:**

| Step | Value |
|---|---|
| Accepted check-ins | 50 |
| Highest count | 30 |
| Gap | 20 |
| Challenge: own box | 27 |
| Challenge: box already taken | 3 boxes chosen twice |
| Challenge: no answer | 20 |
| Lecturer's decision | 20 absent, the 3 shared boxes checked by eye |
| Sheet | 104 rows, one per student on the course list, with this lesson's status |

### 3.3 Comment

```mermaid
sequenceDiagram
    actor S as Student
    participant P as Phone page
    participant F as Firestore + rules
    participant D as DatabaseGateway
    participant M as CommentService
    participant W as Window
    participant X as SheetWriter
    S->>P: type comment
    P->>F: add comment
    alt comments open
        F-->>P: saved
        F-->>D: new comment
        D->>M: on_new(comment)
        M->>W: show comment
    else comments closed
        F-->>P: rejected
        P-->>S: "Comments are closed"
    end
    W->>M: end of lesson
    M->>X: write_comments(rows)
```

**In plain words:** the student writes a comment, and the page sends it to Firestore. The security rules check it at the entrance:
- **Comments open:** the comment is saved and reaches the lecturer's window.
- **Comments closed:** the comment is rejected, and the student sees why.

At the end of the lesson, `CommentService` writes all the comments to the sheet.

**Example with numbers:** the mode is `DURING`. At 10:15, a student sends "Slower please", and it appears in the window about 3–4 seconds later. If the phone had no network, the comment would wait on the phone and arrive when the network returns. At the end, `write_comments()` writes 12 rows.

### 3.4 Poll

```mermaid
sequenceDiagram
    actor L as Lecturer
    participant W as Window
    participant Q as PollService
    participant D as DatabaseGateway
    participant F as Firestore + rules
    participant P as Phone page
    actor S as Student
    L->>W: question, 3 options
    W->>Q: open_poll(..., 120)
    Q->>D: save poll
    D->>F: poll, closes_at
    W-->>S: fixed code on projector
    F-->>P: poll appears
    S->>P: tap option
    P->>F: add answer
    Note over P: phone remembers it answered
    Q->>D: close_poll() after 120 s
    F-->>P: late answers rejected
    Q-->>W: results 25 / 10 / 6
```

**In plain words:** the lecturer types a question and options. `PollService` saves the poll with its closing time. The window shows a fixed code on the projector, for students whose page is not open. Phones that have the page open get the poll at once. The page blocks a second tap on the same phone; this is not enforced by the server. After the time ends, the poll is closed, the rules reject late answers, and the window shows the results.

**Example with numbers:** a poll opens at 10:00:00, with `duration_s = 120`. 38 phones already have the page open. 3 more students scan the fixed code. That makes 41 answers by 10:02:00. One student taps twice, and the phone blocks the second tap. An answer sent at 10:02:05 is rejected. Results: 25, 10, 6.

### 3.5 Lecture summary

```mermaid
sequenceDiagram
    actor L as Lecturer
    participant W as Window
    participant Su as Summarizer
    participant E as GeminiLlmEngine
    participant F as Fallback engine
    participant G as Gemini API
    Note over L,W: future: transcribe a recording here.<br/>Now: a ready transcript (e.g. Zoom)
    L->>W: choose transcript (.txt / .vtt)
    W->>L: "Send to Gemini?"
    alt lecturer clicks OK
        W->>Su: summarize(transcript)
        Su->>E: ask(prompt, transcript)
        E->>G: request, at most 3 tries,<br/>wait 30 s then 60 s
        alt answer
            G-->>E: summary
            E-->>Su: summary
        else busy 3 times
            E-->>Su: LlmUnavailable
            Su->>F: ask(prompt, transcript)
            F->>G: request (gemini-3.6-flash)
            G-->>F: summary
            F-->>Su: summary
        end
        Su-->>W: Summary(text, model)
        Note over W: saved as .summary.md and .html
    else lecturer clicks No
        Note over W: Summarizer is not called,<br/>nothing is sent
    end
```

**In plain words:** the lecturer chooses a ready transcript. Transcribing a recording in the app is future (see 2.5). Then the window asks the lecturer whether to send it:
- **OK:** the window calls `Summarizer`. `GeminiLlmEngine` tries the main model at most 3 times. If the model stays busy, `Summarizer` asks the fallback engine. The summary is saved next to the transcript, with the model's name.
- **No:** the window does not call `Summarizer` at all, and nothing leaves the computer.

The question is asked by the window, not by `Summarizer`. So `Summarizer` is pure logic, with no screen, and can be tested on its own.

**Example with numbers:** a Zoom transcript. The lecturer clicks OK. `gemini-4-hydrogen` returns error 503 three times, with waits of 30 s and 60 s, so `gemini-3.6-flash` answers, and the summary file names it. If the fallback had failed too, the window would say that the summary failed, and the transcript would stay.

### 3.6 Homework review

```mermaid
sequenceDiagram
    actor L as Lecturer
    participant W as Window
    participant R as ReviewRunner
    participant B as RepoBundler
    participant E as GeminiLlmEngine
    participant G as Gemini API
    participant F as Fallback engine
    L->>W: choose links file (.txt / .xlsx)
    W->>R: run(links, cache)
    loop each link not in the cache
        R->>R: read repo from GitHub
        R->>B: bundle(files, "Repo A")
        B-->>R: text
        R->>E: ask(prompt, text)
        E->>G: request, at most 3 tries,<br/>wait 30 s then 60 s
        G-->>E: review
        E-->>R: review with TOTAL
    end
    R->>E: ask(comparison, reviews)
    alt answer
        E-->>R: class comparison
    else busy 3 times
        R->>F: ask(comparison, reviews)
        F-->>R: class comparison
    end
    R-->>W: reviews, comparison
    Note over W: save_report: lecturer report<br/>+ student-copies/
```

**In plain words:** the runner goes over the links. For each one that is not in the cache, it reads the repository from GitHub, packs it under an anonymous name, sends it to Gemini with up to 3 tries, and keeps the review. Requests over the daily quota fail and are marked failed. The next day, the lecturer runs the same links file again, and the saved reviews are not sent again. Then the runner asks for the class comparison: only this request may use the fallback model, because it changes no score. The window saves the lecturer report and one copy per student.

**Example with numbers:**
- **Day 1:** 20 links are reviewed, about 22 seconds each, so about 7 minutes.
- **Days 2 and 3:** the same file runs again, and only the other 25 links are sent.
- **The end:** a lecturer report with a ranking of 45 rows. 1 is marked failed, and 44 have scores. 1 more request for the comparison, and 44 student copies.
