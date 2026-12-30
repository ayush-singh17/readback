# Feature map (v0.1)

| ID | What the user does | What should happen | Check in tests/test_v01.py |
|----|--------------------|--------------------|----------------------------|
| F1 | Uploads a PDF | Reading starts at the first real page | test_01, test_08, test_28 |
| F2 | Imports a web article | Article is split into virtual pages | MANUAL |
| F3 | Uploads a scanned PDF | NO_TEXT, nothing stored | test_10 |
| F4 | Imports the same file again | Flags and position are kept | test_11 |
| F5 | Presses play | Audio starts, later pages buffer | test_02, test_03, test_e2e |
| F6 | Jumps to a sentence | That sentence is synthesized next | test_04, test_27 |
| F7 | Skips to the next heading | Playback moves there | MANUAL |
| F8 | Closes and reopens | Resumes at the last position | test_late_played (partial), MANUAL |
| F9 | Presses the flag hotkey | Current and up to 2 earlier sentences are saved | test_05, test_06, test_07 |
| F10 | Selects text and flags it | That range is saved, max 20 | test_selection (API only), MANUAL |
| F11 | Voice fails on a sentence | It is skipped and not counted as heard | test_12 |
| F12 | A website or bad URL tries to reach the app | Request is refused | test_24, test_25, test_26, test_non_public, test_fetch |

## Manual run (dev page)
1. Run `python -m app.server` and open http://127.0.0.1:8765/ui/dev.html
2. Import a real PDF, press play and listen for 1 minute (F1, F5)
3. Jump forward, then back (F6)
4. Skip a heading (F7)
5. Flag with the hotkey and by selecting text (F9, F10)
6. Close the tab and reopen it (F8)
7. Import a public article URL (F2)