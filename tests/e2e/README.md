# Pretend-student tests

The real LucidPie pages and lesson pipeline, run locally with recorded lessons in place of the AI and a silent
voice with word timings. A scripted student uses the app on a phone and a desktop the way people do, and every
run leaves a contact sheet (screenshots in order) per flow plus a report of what went wrong.

    python3 tests/e2e/fake_server.py --port 8777 &          # E2E_WORD_SECS=0.08 for a faster voice
    python3 tests/e2e/student.py --out /tmp/e2e/run          # every flow, phone + desktop
    python3 tests/e2e/student.py --only reopen_old,controls --sizes phone

Flows: new lesson, right and wrong Quick Check answers, Help me / Skip, follow-up questions, a new question
mid-lesson, double send, reopening old lessons (Recap and Continue), refresh mid-lesson, a dropped connection,
empty / foreign-language / very long messages, rotating the phone, the player controls (pause, play, rewind,
skip, mute, speed, replay), switching tutor, rename / delete / Recently deleted / restore, search, Fresh page and
the browser Back button.

Checks on every flow: page and console errors; the board's own layout record (overlapping text, text too small
to read, ink off the page or across a page break, big blank gaps); UI cut off at the screen edge or sideways
scrolling; lessons that never finish; calls the app made that the local server doesn't know.
