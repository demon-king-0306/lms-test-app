# Chapter Test Practice — LMS 🌸

A small LMS-style test app for Hanshika (Class XI, G.D. Birla Centre for Education).
She logs in with an ID + password (no sign-up needed), picks a chapter, gives a
20-question random test, and Nirjhar (teacher) sees every attempt and score.

**Chapters:** Biology — Movement & Locomotion • Biology — Plant Kingdom
(Virus, Viroids & Prions) • Chemistry — Chemical Bonding • Chemistry —
Structural Isomerism. Each chapter has a large question pool; every attempt
draws 20 random questions with shuffled options, so it feels new every time.

**Features:** 20-minute timer with auto-submit • copy-paste/right-click off
during test • leaving the tab gives 2 warnings, 3rd time the test closes and
submits • instant score + explanation for every question • progress history
and best score per chapter • teacher view with all attempts and per-question
detail • teacher can change Hanshika's password.

The app is **pure Python standard library** — nothing to install, no
`pip install` needed. Data (users, attempts) is stored in a SQLite file
`lms.db` created automatically on first run.

---

## 🔑 Login details (change these after first login!)

| Who | ID | Default password |
|---|---|---|
| Hanshika (student) | `hanshika` | `hanshika123` |
| Nirjhar (teacher) | `nirjhar` | `nirjhar123` |

- Nirjhar can change Hanshika's password from the **Teacher view** on the home screen.
- Tell Hanshika only her ID + password and the link. She stays logged in on her phone.

---

## 💻 Run it on your own computer first (test)

1. Make sure Python 3 is installed (check: `python3 --version`).
2. Open a terminal in this folder and run:
   ```
   python3 app.py
   ```
3. Open **http://localhost:8000** in your browser.
4. Login as `hanshika` / `hanshika123`, give a test, submit.
5. Logout, login as `nirjhar` / `nirjhar123`, open **Teacher view** — the attempt is there. ✅

---

## 🌐 Put it online free (so Hanshika can open it from her phone)

### Option A — Render (recommended, easiest)
Render's free tier runs this app directly. One catch: on the free tier the
disk is wiped when the app restarts/redeploys, so old attempts can disappear
after a redeploy. For a practice app this is usually fine; if you want
permanent data, use Option B.

1. Create a free account at **render.com** (sign up with Google/GitHub).
2. Put this folder on GitHub (create a free github.com account → New repository
   → upload these files), **or** use Render's manual deploy if offered.
3. In Render: **New → Web Service** → connect the GitHub repo.
4. Settings:
   - **Runtime/Language:** Python 3
   - **Build command:** *(leave empty, or `echo ok`)*
   - **Start command:** `python3 app.py`
   - **Instance type:** Free
5. Click **Create Web Service**. After a minute you get a link like
   `https://chapter-test.onrender.com` — that is the link to send Hanshika.
6. Note: free Render apps "sleep" after ~15 minutes idle, so the first open
   can take ~30–60 seconds. Normal — just wait and refresh once.

A `render.yaml` is included, so Render may auto-fill the settings above.

### Option B — PythonAnywhere (free, data stays saved)
PythonAnywhere's free tier keeps your files/database permanently, but setup
is a few more clicks:

1. Create a free account at **pythonanywhere.com**.
2. **Files** tab → upload `app.py`, `questions_bio.json`, `questions_chem.json`.
3. **Web** tab → **Add a new web app** → **Manual configuration** → Python 3.x.
4. Edit the WSGI file they show you and replace its contents with:
   ```python
   import sys
   sys.path.insert(0, '/home/YOUR_USERNAME')   # <-- your PythonAnywhere username
   from app import app_wsgi as application
   ```
   *(See note below — ask Noir to add the small `app_wsgi` wrapper if you pick this option.)*
5. Reload the web app; your link is `https://YOUR_USERNAME.pythonanywhere.com`.

### Option C — Railway / Fly.io
Also work (start command `python3 app.py`, they set the `PORT` variable
automatically). Railway's free credit is limited; Render/PythonAnywhere are
simpler for this.

---

## ➕ Adding more questions later (NEET level, PYQs)

Questions live in `questions_bio.json` and `questions_chem.json`. To add more,
either edit those files, or create a new file `questions_extra.json` with the
same structure — it is loaded automatically and merged into the chapters:

```json
{
  "movement": {
    "title": "Biology — Movement and Locomotion",
    "questions": [
      {"q": "Question text?", "options": ["A", "B", "C", "D"],
       "answer": 1, "explain": "Why B is correct."}
    ]
  }
}
```

`answer` is the index (0–3) of the correct option. New chapters can be added
the same way with a new key. After editing, restart/redeploy the app.

## ⚙️ Settings (optional environment variables)
- `PORT` — port to run on (hosting platforms set this automatically).
- `STUDENT_PASSWORD` / `TEACHER_PASSWORD` — default passwords used only when
  the database is first created.
- `DB_PATH` — where to store the SQLite database file.

## 🔒 Honest notes
- Anti-cheating (copy off, tab-leave warnings) discourages copying but cannot
  stop a second phone. The tab-leave count is saved with every attempt, so
  Nirjhar can see it in the Teacher view.
- Change both default passwords before sharing the link widely.
