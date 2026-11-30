# Conclusion: summary of results (step 12)

Ex2 in Introduction to Software Engineering (OOP, OOD), Ariel University.

The design is in the SoW, SRS, use cases, components, diagrams and testing strategy. The demo system implements a simple version of all five features: a Python window for the lecturer (tkinter), and a phone page on Firebase Hosting.

## 1. What was built and tested

| Feature | What works | How it was tested |
|---|---|---|
| 1. Attendance: check-in | Rotating QR code on the projector; the email is typed once and saved on the phone; the code is valid for 60 s, checked by the security rules at the entrance. Check-in can be at any time in the lesson. | iPhone; security rules tested as a client, without the key |
| 1. Attendance: head count | YOLO26x at 1920 with a strict double-count rule, on the lecturer's computer; the photo is never uploaded by our system. | Within ±10% on all 5 class photos (worst +2.6%) |
| 1. Attendance: mismatch, challenge, decision, sheet | Mismatch alert; the numbered photo on the projector only; students type their box number; the lecturer decides per email; a local `.xlsx` sheet that opens by itself. Closing the lesson deletes the codes, check-ins and challenge answers from the cloud. | iPhone; rules 9 of 9 for the challenge |
| 2. Comments | Anonymous; open during the lesson, only after it, or closed; written to a "Comments" tab. | iPhone; rules as a client |
| 3. Polls | Opened from the window with a duration; a fixed QR code; the page blocks a second tap (not enforced by the server); closed by time. | iPhone |
| 4. Lecture summary | A button: transcript (`.txt` or Zoom `.vtt`) in, confirmation, Gemini, `.md` and `.html` out. 3 tries on 503, then a fallback model. | Worked from the button (503, then success) |
| 5. Homework review | A button: a file of GitHub links in; one review per repository, then patterns in the class; a lecturer report with names, and one copy per student without names. Saved reviews are not sent again. | 2 repositories reviewed (54/60 and 55/60) |

**Unit tests:** 65 of 65 pass, with fakes for the database and the LLM (no network, no key).

## 2. What was not done, or is limited

- **Head count on other cameras:** on low-resolution ceiling security-camera frames (SCUT-HEAD), no setting met ±10%. The system is meant for phone photos taken from the front.
- **Gemini free tier:** the models are often busy (error 503), and there are only 20 requests per day per Google project. The review needs one request per repository plus one, so a class of 100 needs 101 requests, about 6 days. Saved reviews make a second run cheaper.
- **LLM scores vary:** the same repository got 53 and then 54 out of 60 in two runs. The review supports a human grader and does not replace one.
- **The review prompt holds the Ex1 criteria.** For another assignment, the lecturer edits the prompt file.
- **One answer per phone is not enforced:** poll answers are anonymous, so the security rules cannot tell two answers from the same phone apart. Only the page blocks a second tap; a student who reloads the page or edits it can answer again. This stops double votes by mistake, not on purpose.
- **Late comments:** in "only after the lesson" mode, the lecturer's window must stay open until "Close comments".
- **Not built:** `ManualLlmEngine` (pasting into a free chat), a ranking sheet, a "Polls" tab in the sheet, and writing to Google Sheets from the app (tested only in the tools report).
- **Not tested:** Android phones, and a real classroom projector.
- **The fallback model:** on 30/11 the class comparison ran on `gemini-3.6-flash`, after Hydrogen stayed busy, and it worked. The summary did not need its fallback that day.

## 3. Future work

- Collect late comments from the cloud for any lesson, so the window does not need to stay open.
- `ManualLlmEngine`, as a backup when the free tier is busy, through the same `LlmEngine` interface.
- A ranking sheet for the review, and the assignment criteria as an input, not inside the prompt.
- Test on Android and on a classroom projector, and test the head count on new photos in class.

## 4. The live demo

The live demo in class (step 11) shows attendance end to end, comments and polls live. The summary and the review also run live: they start in the background at the start of the demo, and run while attendance is shown. If Gemini stays busy, the window's log shows the retries, and a saved result from the same morning is shown instead, and we say so. A backup run will be recorded before the demo.
