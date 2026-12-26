#!/usr/bin/env python3
"""
Chapter Test LMS — a tiny LMS-style test app.
Pure Python standard library only: no pip installs needed.
Run:  python3 app.py            (then open http://localhost:8000)
Port: set PORT environment variable on hosting platforms.
"""
import glob, hashlib, hmac, json, os, random, secrets, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH", os.path.join(BASE, "lms.db"))
PORT = int(os.environ.get("PORT", "8000"))
QUESTIONS_PER_TEST = 20
TEST_MINUTES = 20

# Default accounts (change passwords after first login! Teacher can change
# the student's password from the Teacher view.)
DEFAULT_USERS = [
    ("hanshika", os.environ.get("STUDENT_PASSWORD", "hanshika123"), "student", "Hanshika Datta"),
    ("nirjhar", os.environ.get("TEACHER_PASSWORD", "nirjhar123"), "teacher", "Nirjhar (Teacher)"),
]

# ---------- question bank ----------
def load_chapters():
    chapters = {}
    # Loads every questions_*.json file (bio, chem, physics, extra, ...),
    # so a new subject is added by just dropping in a new file.
    for path in sorted(glob.glob(os.path.join(BASE, "questions_*.json"))):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for key, ch in data.items():
            if key in chapters:  # allow adding more questions later
                chapters[key]["questions"].extend(ch["questions"])
            else:
                chapters[key] = ch
    return chapters

CHAPTERS = load_chapters()
SUBJECT_ORDER = ["Physics", "Chemistry", "Biology", "Biotechnology",
                 "Psychology", "Sociology",
                 "Physical Education", "Political Science", "Robotics"]
CHAPTER_ORDER = [k for k in (
    # Physics (NCERT Class XI order; school combo chapter last)
    "phy_units","phy_motion_straight","phy_motion_plane","phy_laws","phy_work",
    "phy_rotation","phy_gravitation","phy_solids","phy_fluids","phy_thermal",
    "phy_thermo","phy_ktg","phy_oscillations","phy_waves","physics",
    # Chemistry
    "chem_basic","chem_atom","chem_periodicity","bonding","chem_thermo",
    "chem_equilibrium","chem_redox","chem_organic","isomerism","chem_hydrocarbons",
    # Biology
    "bio_living","plant","bio_animal_kingdom","bio_morphology","bio_anatomy_plants",
    "bio_structural_animals","bio_cell","bio_biomolecules","bio_cell_cycle",
    "bio_photosynthesis","bio_respiration_plants","bio_plant_growth","bio_breathing",
    "bio_circulation","bio_excretory","movement","bio_neural","bio_chemical_coord",
    # Biotechnology (Hanshika's subject; Assessment II chapters first)
    "biotech_gene_mapping","biotech_cancer_genetics","biotech_cell_culture",
    "biotech_intro","biotech_rdna","biotech_microbial",
    # Phase-2 subjects (added when their question files land)
    "psy_methods","psy_development","psy_learning","psy_memory","psy_thinking","psy_emotions",
    "soc_concepts","soc_structure","soc_culture","soc_institutions",
    "pe_nutrition","pe_bodytypes","pe_fitness","pe_yoga",
    "polsci_constitution","polsci_freedom","polsci_justice","polsci_ussr",
    "robotics_sbc","robotics_programming","robotics_motors","robotics_batteries",
) if k in CHAPTERS]
CHAPTER_ORDER += [k for k in CHAPTERS if k not in CHAPTER_ORDER]
def subject_of(key):
    return CHAPTERS.get(key, {}).get("subject", "General")

# ---------- database ----------
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return salt, dk.hex()

def init_db():
    conn = db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, username TEXT UNIQUE, salt TEXT,
        pass_hash TEXT, role TEXT, display TEXT);
    CREATE TABLE IF NOT EXISTS sessions(
        token TEXT PRIMARY KEY, user_id INTEGER, created INTEGER);
    CREATE TABLE IF NOT EXISTS tests(
        token TEXT PRIMARY KEY, user_id INTEGER, chapter TEXT,
        payload TEXT, started INTEGER);
    CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY, user_id INTEGER, chapter TEXT,
        score INTEGER, total INTEGER, time_taken INTEGER,
        tab_switches INTEGER, end_reason TEXT, created INTEGER,
        details TEXT);
    """)
    for username, password, role, display in DEFAULT_USERS:
        if not conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            salt, ph = hash_pw(password)
            conn.execute("INSERT INTO users(username,salt,pass_hash,role,display) VALUES(?,?,?,?,?)",
                         (username, salt, ph, role, display))
    conn.commit(); conn.close()

def check_pw(user, password):
    _, ph = hash_pw(password, user["salt"])
    return hmac.compare_digest(ph, user["pass_hash"])

# ---------- HTTP handler ----------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def send_json(self, obj, code=200, cookie=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def current_user(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        if "session" not in cookie:
            return None
        conn = db()
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",
            (cookie["session"].value,)).fetchone()
        conn.close()
        return row

    # ----- GET -----
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = INDEX_HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        if u.path == "/api/me":
            user = self.current_user()
            if not user: return self.send_json({"error": "not logged in"}, 401)
            return self.send_json({"username": user["username"], "role": user["role"],
                                   "display": user["display"]})
        if u.path == "/api/chapters":
            user = self.current_user()
            if not user: return self.send_json({"error": "not logged in"}, 401)
            subjects = []
            for subj in SUBJECT_ORDER + sorted({subject_of(k) for k in CHAPTER_ORDER} - set(SUBJECT_ORDER)):
                chs = [{"key": k, "title": CHAPTERS[k]["title"], "subject": subj,
                        "pool": len(CHAPTERS[k]["questions"]),
                        "per_test": min(QUESTIONS_PER_TEST, len(CHAPTERS[k]["questions"])),
                        "minutes": TEST_MINUTES}
                       for k in CHAPTER_ORDER if subject_of(k) == subj]
                if chs:
                    subjects.append({"subject": subj, "chapters": chs})
            return self.send_json({"subjects": subjects})
        if u.path == "/api/my-attempts":
            user = self.current_user()
            if not user: return self.send_json({"error": "not logged in"}, 401)
            return self.send_json({"attempts": self.attempts_for(user["id"])})
        if u.path == "/api/teacher/attempts":
            user = self.current_user()
            if not user or user["role"] != "teacher":
                return self.send_json({"error": "teacher only"}, 403)
            conn = db()
            rows = conn.execute(
                "SELECT a.*, u.display, u.username FROM attempts a "
                "JOIN users u ON u.id=a.user_id ORDER BY a.created DESC").fetchall()
            conn.close()
            return self.send_json({"attempts": [self.attempt_row(r) for r in rows]})
        if u.path == "/api/teacher/attempt":
            user = self.current_user()
            if not user or user["role"] != "teacher":
                return self.send_json({"error": "teacher only"}, 403)
            aid = parse_qs(u.query).get("id", ["0"])[0]
            conn = db()
            r = conn.execute("SELECT a.*, u.display, u.username FROM attempts a "
                             "JOIN users u ON u.id=a.user_id WHERE a.id=?", (aid,)).fetchone()
            conn.close()
            if not r: return self.send_json({"error": "not found"}, 404)
            out = self.attempt_row(r); out["details"] = json.loads(r["details"])
            return self.send_json(out)
        if u.path in ("/api/teacher/export.csv", "/api/teacher/export.json"):
            user = self.current_user()
            if not user or user["role"] != "teacher":
                return self.send_json({"error": "teacher only"}, 403)
            conn = db()
            rows = conn.execute(
                "SELECT a.*, u.display, u.username FROM attempts a "
                "JOIN users u ON u.id=a.user_id ORDER BY a.created").fetchall()
            conn.close()
            if u.path.endswith(".json"):
                data = []
                for r in rows:
                    out = self.attempt_row(r); out["details"] = json.loads(r["details"])
                    data.append(out)
                body = json.dumps({"exported_at": int(time.time()), "attempts": data},
                                  indent=1).encode()
                ctype, fname = "application/json", "attempts-backup.json"
            else:
                import csv, io, datetime
                buf = io.StringIO(); w = csv.writer(buf)
                w.writerow(["date_ist","student","subject","chapter","score","total",
                            "percent","time_taken_sec","tab_switches","end_reason"])
                for r in rows:
                    a = self.attempt_row(r)
                    dt = datetime.datetime.fromtimestamp(
                        r["created"], datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
                    w.writerow([dt.strftime("%Y-%m-%d %H:%M"), a["student"], a["subject"],
                                a["chapter_title"], a["score"], a["total"],
                                round(a["score"]*100/a["total"]) if a["total"] else 0,
                                a["time_taken"], a["tab_switches"], a["end_reason"]])
                body = buf.getvalue().encode(); ctype, fname = "text/csv", "attempts-history.csv"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        return self.send_json({"error": "not found"}, 404)

    def attempt_row(self, r):
        return {"id": r["id"], "chapter": r["chapter"],
                "subject": subject_of(r["chapter"]),
                "chapter_title": CHAPTERS.get(r["chapter"], {}).get("title", r["chapter"]),
                "score": r["score"], "total": r["total"],
                "time_taken": r["time_taken"], "tab_switches": r["tab_switches"],
                "end_reason": r["end_reason"], "created": r["created"],
                "student": r["display"] if "display" in r.keys() else None}

    def attempts_for(self, user_id):
        conn = db()
        rows = conn.execute("SELECT * FROM attempts WHERE user_id=? ORDER BY created DESC",
                            (user_id,)).fetchall()
        conn.close()
        return [self.attempt_row(r) for r in rows]

    # ----- POST -----
    def do_POST(self):
        u = urlparse(self.path)
        data = self.read_json()
        if u.path == "/api/login":
            conn = db()
            user = conn.execute("SELECT * FROM users WHERE username=?",
                                (str(data.get("username", "")).strip().lower(),)).fetchone()
            if not user or not check_pw(user, str(data.get("password", ""))):
                conn.close()
                return self.send_json({"error": "Wrong ID or password"}, 401)
            token = secrets.token_urlsafe(32)
            conn.execute("INSERT INTO sessions(token,user_id,created) VALUES(?,?,?)",
                         (token, user["id"], int(time.time())))
            conn.commit(); conn.close()
            cookie = f"session={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={60*60*24*30}"
            return self.send_json({"username": user["username"], "role": user["role"],
                                   "display": user["display"]}, cookie=cookie)
        if u.path == "/api/logout":
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            if "session" in cookie:
                conn = db()
                conn.execute("DELETE FROM sessions WHERE token=?", (cookie["session"].value,))
                conn.commit(); conn.close()
            return self.send_json({"ok": True},
                cookie="session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")

        user = self.current_user()
        if not user:
            return self.send_json({"error": "not logged in"}, 401)

        if u.path == "/api/start":
            chapter = data.get("chapter")
            if chapter not in CHAPTERS:
                return self.send_json({"error": "unknown chapter"}, 400)
            pool = CHAPTERS[chapter]["questions"]
            picked = random.sample(pool, min(QUESTIONS_PER_TEST, len(pool)))
            payload, public = [], []
            for q in picked:
                order = list(range(len(q["options"]))); random.shuffle(order)
                payload.append({"q": q["q"], "options": [q["options"][i] for i in order],
                                "answer": order.index(q["answer"]), "explain": q.get("explain", ""),
                                "ncert": q.get("ncert", "")})
                public.append({"q": q["q"], "options": payload[-1]["options"]})
            token = secrets.token_urlsafe(24)
            conn = db()
            conn.execute("INSERT INTO tests(token,user_id,chapter,payload,started) VALUES(?,?,?,?,?)",
                         (token, user["id"], chapter, json.dumps(payload), int(time.time())))
            conn.commit(); conn.close()
            return self.send_json({"test_token": token, "chapter": chapter,
                "subject": subject_of(chapter),
                "chapter_title": CHAPTERS[chapter]["title"], "minutes": TEST_MINUTES,
                "questions": public})

        if u.path == "/api/submit":
            conn = db()
            t = conn.execute("SELECT * FROM tests WHERE token=? AND user_id=?",
                             (data.get("test_token", ""), user["id"])).fetchone()
            if not t:
                conn.close(); return self.send_json({"error": "test not found / already submitted"}, 400)
            payload = json.loads(t["payload"])
            answers = data.get("answers") or []
            details, score = [], 0
            for i, q in enumerate(payload):
                given = answers[i] if i < len(answers) else None
                correct = (given == q["answer"])
                score += 1 if correct else 0
                details.append({"q": q["q"], "options": q["options"], "given": given,
                                "answer": q["answer"], "correct": correct,
                                "explain": q["explain"], "ncert": q.get("ncert", "")})
            now = int(time.time())
            time_taken = min(now - t["started"], TEST_MINUTES * 60 + 120)
            end_reason = data.get("end_reason") if data.get("end_reason") in (
                "submitted", "time_up", "tab_switches") else "submitted"
            cur = conn.execute(
                "INSERT INTO attempts(user_id,chapter,score,total,time_taken,tab_switches,"
                "end_reason,created,details) VALUES(?,?,?,?,?,?,?,?,?)",
                (user["id"], t["chapter"], score, len(payload), time_taken,
                 int(data.get("tab_switches", 0)), end_reason, now, json.dumps(details)))
            conn.execute("DELETE FROM tests WHERE token=?", (t["token"],))
            conn.commit(); attempt_id = cur.lastrowid; conn.close()
            return self.send_json({"attempt_id": attempt_id, "score": score,
                "total": len(payload), "time_taken": time_taken,
                "subject": subject_of(t["chapter"]),
                "chapter_title": CHAPTERS[t["chapter"]]["title"], "details": details})

        if u.path == "/api/teacher/change-student-password":
            if user["role"] != "teacher":
                return self.send_json({"error": "teacher only"}, 403)
            new_pw = str(data.get("password", ""))
            if len(new_pw) < 6:
                return self.send_json({"error": "Password must be at least 6 characters"}, 400)
            salt, ph = hash_pw(new_pw)
            conn = db()
            conn.execute("UPDATE users SET salt=?,pass_hash=? WHERE username='hanshika'", (salt, ph))
            conn.commit(); conn.close()
            return self.send_json({"ok": True})

        if u.path == "/api/change-my-password":
            if not check_pw(user, str(data.get("current", ""))):
                return self.send_json({"error": "Current password is wrong"}, 400)
            new_pw = str(data.get("password", ""))
            if len(new_pw) < 6:
                return self.send_json({"error": "Password must be at least 6 characters"}, 400)
            salt, ph = hash_pw(new_pw)
            conn = db()
            conn.execute("UPDATE users SET salt=?,pass_hash=? WHERE id=?", (salt, ph, user["id"]))
            conn.commit(); conn.close()
            return self.send_json({"ok": True})

        return self.send_json({"error": "not found"}, 404)

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chapter Test Practice 🌸</title>
<style>
*{box-sizing:border-box} body{margin:0;font-family:'Segoe UI',system-ui,sans-serif;
background:linear-gradient(160deg,#fff0f6,#f3e8ff 60%,#e0f2fe);color:#4a2545;min-height:100vh}
.wrap{max-width:640px;margin:0 auto;padding:18px 14px 60px}
.card{background:#fff;border-radius:20px;padding:22px;box-shadow:0 8px 30px rgba(190,90,160,.18);margin:14px 0}
h1{font-size:26px;margin:6px 0} h2{font-size:20px;margin:4px 0 10px}
.sub{color:#9b6b95;font-size:14px}
input{width:100%;padding:13px;border:2px solid #f5c6e0;border-radius:12px;font-size:16px;margin:7px 0}
button{background:linear-gradient(90deg,#ec4899,#a855f7);color:#fff;border:0;border-radius:12px;
padding:13px 20px;font-size:16px;font-weight:600;cursor:pointer;width:100%;margin:8px 0}
button.secondary{background:#fdf2f8;color:#be185d;border:2px solid #f5c6e0}
button:disabled{opacity:.5}
.chapter{text-align:left;background:#fff;border:2px solid #f5c6e0;color:#4a2545}
.chapter b{font-size:17px}.chapter span{display:block;color:#9b6b95;font-size:13px;margin-top:3px;font-weight:400}
.opt{display:block;width:100%;text-align:left;background:#fdf7fb;color:#4a2545;
border:2px solid #f3d1e6;font-weight:500}
.opt.sel{background:#fce7f3;border-color:#ec4899}
.row{display:flex;gap:10px}.row button{flex:1}
.nav{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}
.nav button{width:40px;height:40px;padding:0;border-radius:10px;background:#fdf2f8;color:#be185d;border:2px solid #f5c6e0}
.nav button.done{background:#ec4899;color:#fff}.nav button.cur{outline:3px solid #a855f7}
.topbar{display:flex;justify-content:space-between;align-items:center;font-weight:700}
.timer{font-size:20px;color:#be185d}.timer.low{color:#dc2626}
.no-select{user-select:none;-webkit-user-select:none}
.review{border-left:5px solid #22c55e;padding:10px 12px;margin:10px 0;background:#f0fdf4;border-radius:10px}
.review.wrong{border-color:#ef4444;background:#fef2f2}
.small{font-size:13px;color:#7c5a76}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:8px 6px;border-bottom:1px solid #f5d6ea;text-align:left}
.badge{background:#fce7f3;color:#be185d;border-radius:99px;padding:2px 10px;font-size:12px;font-weight:700}
.modal{position:fixed;inset:0;background:rgba(74,37,69,.55);display:flex;align-items:center;justify-content:center;padding:20px;z-index:9}
.modal .card{max-width:420px;width:100%;text-align:center}
.hidden{display:none}
</style></head><body><div class="wrap" id="app"></div>
<div id="modal" class="modal hidden"><div class="card">
<h2 id="modalTitle"></h2><p id="modalText"></p>
<button onclick="closeModal()">Okay, I understand</button></div></div>
<script>
const app=document.getElementById('app');
let me=null, test=null, cur=0, answers=[], tabLeaves=0, timerInt=null, secondsLeft=0, lastLeave=0;
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opts={}){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});
  const d=await r.json().catch(()=>({})); if(!r.ok) throw new Error(d.error||'Something went wrong'); return d;}
function fmtTime(s){return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}
function fmtDate(ts){return new Date(ts*1000).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})}

function showLogin(msg=''){app.innerHTML=`<div class="card" style="text-align:center;margin-top:40px">
<div style="font-size:44px">🌸</div><h1>Chapter Test Practice</h1>
<p class="sub">Class XI • G.D. Birla Centre for Education</p>
${msg?`<p style="color:#dc2626">${esc(msg)}</p>`:''}
<input id="uid" placeholder="Your ID" autocomplete="username">
<input id="pw" type="password" placeholder="Password" autocomplete="current-password"
 onkeydown="if(event.key==='Enter')login()">
<button onclick="login()">Login ✨</button></div>`;}
async function login(){try{me=await api('/api/login',{method:'POST',body:JSON.stringify(
 {username:document.getElementById('uid').value,password:document.getElementById('pw').value})});
 home();}catch(e){showLogin(e.message)}}
async function logout(){await api('/api/logout',{method:'POST',body:'{}'});me=null;showLogin();}

let subjectsData=[], myAttempts=[];
const subjectIcon={'Physics':'⚛️','Chemistry':'🧪','Biology':'🧬','Biotechnology':'🔬','Psychology':'🧠','Sociology':'👥','Physical Education':'🏃‍♀️','Political Science':'🏛️','Robotics':'🤖'};
async function home(){
 const [{subjects},{attempts}]=await Promise.all([api('/api/chapters'),api('/api/my-attempts')]);
 subjectsData=subjects; myAttempts=attempts;
 app.innerHTML=`<div class="topbar"><span>🌸 Hi, ${esc(me.display.split(' ')[0])}!</span>
 <button class="secondary" style="width:auto;padding:8px 14px" onclick="logout()">Logout</button></div>
 <div class="card"><h2>Pick a subject 📚</h2><p class="sub">Class XI • NEET-level practice • 20 random questions per test • 20 minutes</p>
 ${subjects.map((s,i)=>`<button class="chapter" onclick="subjectView(${i})"><b>${subjectIcon[s.subject]||'📖'} ${esc(s.subject)}</b>
 <span>${s.chapters.length} chapter${s.chapters.length>1?'s':''} • ${s.chapters.reduce((n,c)=>n+c.pool,0)} questions</span></button>`).join('')}
 <p class="small">⚠️ Rules: copy-paste is off during the test. If you leave the tab 3 times, the test closes and submits automatically.</p></div>
 ${me.role==='teacher'?`<div class="card"><h2>👩‍🏫 Teacher view</h2>
 <button onclick="teacherView()">See all student attempts</button>
 <input id="newStudentPw" placeholder="New password for Hanshika">
 <button class="secondary" onclick="changeStudentPw()">Change Hanshika's password</button></div>`:''}
 <div class="card"><h2>My progress 📈</h2>
 <button onclick="myReport()">History & progress report 📊</button>${attempts.length?`<table>
 <tr><th>Subject — Chapter</th><th>Score</th><th>When</th></tr>
 ${attempts.slice(0,15).map(a=>`<tr><td>${esc(a.subject)} — ${esc(a.chapter_title)}</td>
 <td><span class="badge">${a.score}/${a.total}</span></td><td>${fmtDate(a.created)}</td></tr>`).join('')}
 </table>`:'<p class="sub">No tests yet — your first attempt will appear here!</p>'}</div>`;}

function subjectView(i){
 const s=subjectsData[i];
 const best={}; myAttempts.forEach(a=>{if(!best[a.chapter]||a.score/a.total>best[a.chapter].score/best[a.chapter].total)best[a.chapter]=a});
 app.innerHTML=`<div class="topbar"><span>${subjectIcon[s.subject]||'📖'} ${esc(s.subject)}</span>
 <button class="secondary" style="width:auto;padding:8px 14px" onclick="home()">← Subjects</button></div>
 <div class="card"><h2>Pick a chapter</h2><p class="sub">20 random questions • 20 minutes • new questions every time!</p>
 ${s.chapters.map(c=>`<button class="chapter" onclick="startTest('${c.key}')"><b>${esc(c.title)}</b>
 <span>${c.pool} questions in pool${best[c.key]?` • Best: ${best[c.key].score}/${best[c.key].total}`:''}</span></button>`).join('')}
 <p class="small">⚠️ Copy-paste is off during the test. Leave the tab 3 times and the test closes and submits automatically.</p></div>`;}


function pct(a){return a.total?Math.round(a.score*100/a.total):0}
function statsOf(list){ // list newest-first
 const ps=list.map(pct);
 return {n:list.length,best:Math.max(...ps),latest:ps[0],
         avg:Math.round(ps.reduce((x,y)=>x+y,0)/ps.length)};}
function reportHTML(attempts){
 if(!attempts.length)return '<p class="sub">No attempts yet.</p>';
 const bySubj={},byChap={},byDate={};
 attempts.forEach(a=>{
  (bySubj[a.subject]=bySubj[a.subject]||[]).push(a);
  const ck=a.subject+' — '+a.chapter_title;(byChap[ck]=byChap[ck]||[]).push(a);
  const d=new Date(a.created*1000).toLocaleDateString('en-IN',{weekday:'short',day:'numeric',month:'short',year:'numeric'});
  (byDate[d]=byDate[d]||[]).push(a);});
 const overall=statsOf(attempts);
 const chrono=[...attempts].reverse();
 const bars=chrono.map(a=>`<div title="${esc(a.subject)} — ${esc(a.chapter_title)}: ${pct(a)}% (${fmtDate(a.created)})"
   style="flex:1;min-width:8px;display:flex;flex-direction:column;justify-content:flex-end;height:110px">
   <div style="background:linear-gradient(180deg,#ec4899,#a855f7);border-radius:4px 4px 0 0;height:${Math.max(pct(a),3)}%"></div>
   <div class="small" style="text-align:center;font-size:10px">${pct(a)}</div></div>`).join('');
 const statRows=obj=>Object.entries(obj).map(([k,list])=>{const st=statsOf(list);
   const first=pct(list[list.length-1]);
   const trend=list.length>1?(st.latest>first?'📈 +'+(st.latest-first)+'%':st.latest<first?'📉 '+(st.latest-first)+'%':'➡️ 0%'):'—';
   return `<tr><td>${esc(k)}</td><td>${st.n}</td><td>${st.best}%</td><td>${st.latest}%</td><td>${st.avg}%</td><td>${trend}</td></tr>`}).join('');
 return `<div class="card"><h2>Overall summary 🌟</h2>
 <p class="sub">${overall.n} attempt${overall.n>1?'s':''} • Best ${overall.best}% • Latest ${overall.latest}% • Average ${overall.avg}%</p>
 <h3>Improvement trend (each bar = one test, oldest → latest)</h3>
 <div style="display:flex;gap:3px;align-items:flex-end">${bars}</div></div>
 <div class="card"><h2>Subject-wise progress</h2><table>
 <tr><th>Subject</th><th>Attempts</th><th>Best</th><th>Latest</th><th>Average</th><th>Trend</th></tr>
 ${statRows(bySubj)}</table></div>
 <div class="card"><h2>Chapter-wise progress</h2><table>
 <tr><th>Subject — Chapter</th><th>Attempts</th><th>Best</th><th>Latest</th><th>Average</th><th>Trend</th></tr>
 ${statRows(byChap)}</table></div>
 <div class="card"><h2>History (date-wise) 🗓️</h2>
 ${Object.entries(byDate).map(([d,list])=>`<h3>${esc(d)}</h3><table>
 <tr><th>Time</th><th>Subject — Chapter</th><th>Score</th><th>Time taken</th><th>Tab leaves</th></tr>
 ${list.map(a=>`<tr><td>${new Date(a.created*1000).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit'})}</td>
 <td>${esc(a.subject)} — ${esc(a.chapter_title)}</td>
 <td><span class="badge">${a.score}/${a.total} (${pct(a)}%)</span></td>
 <td>${fmtTime(a.time_taken)}</td><td>${a.tab_switches}${a.end_reason==='tab_switches'?' (closed)':a.end_reason==='time_up'?' (time up)':''}</td></tr>`).join('')}
 </table>`).join('')}</div>`;}
async function myReport(){
 const {attempts}=await api('/api/my-attempts'); myAttempts=attempts;
 app.innerHTML=`<div class="topbar"><span>📈 My History & Progress</span>
 <button class="secondary" style="width:auto;padding:8px 14px" onclick="home()">← Back</button></div>`
 +reportHTML(attempts);}

async function startTest(chapter){
 test=await api('/api/start',{method:'POST',body:JSON.stringify({chapter})});
 cur=0;answers=new Array(test.questions.length).fill(null);tabLeaves=0;
 secondsLeft=test.minutes*60;
 document.body.classList.add('no-select');
 document.addEventListener('visibilitychange',onLeave);
 window.addEventListener('blur',onLeave);
 timerInt=setInterval(()=>{secondsLeft--;const t=document.getElementById('timer');
   if(t){t.textContent='⏰ '+fmtTime(Math.max(secondsLeft,0));t.classList.toggle('low',secondsLeft<120);}
   if(secondsLeft<=0)submitTest('time_up');},1000);
 renderQ();}
function onLeave(){
 if(!test||document.visibilityState==='visible'&&document.hasFocus())return;
 const now=Date.now(); if(now-lastLeave<1000)return; lastLeave=now;
 tabLeaves++;
 if(tabLeaves>=3){submitTest('tab_switches');}
 else showModal(`⚠️ Warning ${tabLeaves} of 2`,
   `You left the test tab. ${tabLeaves===2?'One more time and your test will close and submit automatically!':'Please stay on this tab during the test.'}`);}
function showModal(t,x){document.getElementById('modalTitle').textContent=t;
 document.getElementById('modalText').textContent=x;
 document.getElementById('modal').classList.remove('hidden');}
function closeModal(){document.getElementById('modal').classList.add('hidden');}
document.addEventListener('contextmenu',e=>{if(test)e.preventDefault()});
document.addEventListener('copy',e=>{if(test)e.preventDefault()});

function renderQ(){const q=test.questions[cur];
 app.innerHTML=`<div class="topbar"><span>${esc(test.subject)} — ${esc(test.chapter_title)}</span>
 <span class="timer" id="timer">⏰ ${fmtTime(secondsLeft)}</span></div>
 <p class="small">Question ${cur+1} of ${test.questions.length} • Answered ${answers.filter(a=>a!==null).length} • Tab leaves: ${tabLeaves}/3</p>
 <div class="card"><h2>${esc(q.q)}</h2>
 ${q.options.map((o,i)=>`<button class="opt ${answers[cur]===i?'sel':''}" onclick="pick(${i})">${'ABCD'[i]}. ${esc(o)}</button>`).join('')}
 <div class="row"><button class="secondary" ${cur===0?'disabled':''} onclick="cur--;renderQ()">← Previous</button>
 ${cur<test.questions.length-1?`<button onclick="cur++;renderQ()">Next →</button>`
 :`<button onclick="confirmSubmit()">Submit test ✅</button>`}</div>
 <div class="nav">${test.questions.map((_,i)=>`<button class="${answers[i]!==null?'done':''} ${i===cur?'cur':''}" onclick="cur=${i};renderQ()">${i+1}</button>`).join('')}</div>
 ${cur<test.questions.length-1?`<button class="secondary" onclick="confirmSubmit()">Submit test ✅</button>`:''}
 </div>`;}
function pick(i){answers[cur]=i;renderQ();}
function confirmSubmit(){const left=answers.filter(a=>a===null).length;
 if(left&&!confirm(`You have ${left} unanswered question(s). Submit anyway?`))return;
 submitTest('submitted');}
async function submitTest(reason){
 if(!test)return; const t=test; test=null;
 clearInterval(timerInt);document.body.classList.remove('no-select');
 document.removeEventListener('visibilitychange',onLeave);
 window.removeEventListener('blur',onLeave); closeModal();
 const r=await api('/api/submit',{method:'POST',body:JSON.stringify(
  {test_token:t.test_token,answers,tab_switches:tabLeaves,end_reason:reason})});
 const pct=Math.round(r.score/r.total*100);
 app.innerHTML=`<div class="card" style="text-align:center"><div style="font-size:44px">${pct>=80?'🏆':pct>=50?'🌸':'💪'}</div>
 <h1>${r.score} / ${r.total}</h1><p class="sub">${esc(r.subject)} — ${esc(r.chapter_title)} • ${pct}% • Time taken ${fmtTime(r.time_taken)}
 ${reason==='tab_switches'?'<br>⚠️ Test was closed because the tab was left 3 times.':''}
 ${reason==='time_up'?'<br>⏰ Time was up, so the test submitted automatically.':''}</p>
 <button onclick="home()">Back to chapters</button></div>
 <div class="card"><h2>Review your answers 📖</h2>
 ${r.details.map((d,i)=>`<div class="review ${d.correct?'':'wrong'}">
 <b>Q${i+1}. ${esc(d.q)}</b><br>
 Your answer: ${d.given===null?'<i>not answered</i>':esc(d.options[d.given])} ${d.correct?'✅':'❌'}<br>
 ${d.correct?'':`Correct answer: <b>${esc(d.options[d.answer])}</b><br>`}
 <span class="small">${esc(d.explain)}</span>
 ${d.ncert?`<br><span class="small">📚 ${esc(d.ncert)}</span>`:''}</div>`).join('')}</div>`;}

async function teacherView(){
 const {attempts}=await api('/api/teacher/attempts');
 const byCh={};attempts.forEach(a=>{const k=a.subject+' — '+a.chapter_title;(byCh[k]=byCh[k]||[]).push(a)});
 app.innerHTML=`<div class="topbar"><span>👩‍🏫 Teacher view</span>
 <button class="secondary" style="width:auto;padding:8px 14px" onclick="home()">← Back</button></div>
 <div class="card"><h2>Backup / export 💾</h2>
 <p class="sub">Download Hanshika's full attempt history. Do this before any app update — free hosting may clear old data on redeploy.</p>
 <div class="row"><button onclick="location.href='/api/teacher/export.csv'">Download CSV</button>
 <button class="secondary" onclick="location.href='/api/teacher/export.json'">Download JSON backup</button></div></div>`
 +reportHTML(attempts)+`
 <div class="card"><h2>Chapter summary</h2>${Object.keys(byCh).length?`<table>
 <tr><th>Chapter</th><th>Attempts</th><th>Best</th><th>Latest</th></tr>
 ${Object.entries(byCh).map(([t,list])=>`<tr><td>${esc(t)}</td><td>${list.length}</td>
 <td>${Math.max(...list.map(a=>a.score))}/${list[0].total}</td><td>${list[0].score}/${list[0].total}</td></tr>`).join('')}
 </table>`:'<p class="sub">No attempts yet.</p>'}</div>
 <div class="card"><h2>All attempts</h2>${attempts.length?`<table>
 <tr><th>Student</th><th>Chapter</th><th>Score</th><th>Tab leaves</th><th>When</th><th></th></tr>
 ${attempts.map(a=>`<tr><td>${esc(a.student)}</td><td>${esc(a.subject)} — ${esc(a.chapter_title)}</td>
 <td><span class="badge">${a.score}/${a.total}</span></td><td>${a.tab_switches}${a.end_reason==='tab_switches'?' (closed)':''}</td>
 <td>${fmtDate(a.created)}</td><td><button class="secondary" style="width:auto;padding:6px 10px" onclick="attemptDetail(${a.id})">View</button></td></tr>`).join('')}
 </table>`:'<p class="sub">Hanshika has not given a test yet.</p>'}</div>`;}
async function attemptDetail(id){
 const a=await api('/api/teacher/attempt?id='+id);
 app.innerHTML=`<div class="topbar"><span>${esc(a.student)} — ${a.score}/${a.total}</span>
 <button class="secondary" style="width:auto;padding:8px 14px" onclick="teacherView()">← Back</button></div>
 <div class="card"><h2>${esc(a.subject)} — ${esc(a.chapter_title)}</h2>
 <p class="sub">${fmtDate(a.created)} • Time ${fmtTime(a.time_taken)} • Tab leaves ${a.tab_switches} • Ended: ${esc(a.end_reason)}</p>
 ${a.details.map((d,i)=>`<div class="review ${d.correct?'':'wrong'}"><b>Q${i+1}. ${esc(d.q)}</b><br>
 Her answer: ${d.given===null?'<i>not answered</i>':esc(d.options[d.given])} ${d.correct?'✅':'❌'}<br>
 ${d.correct?'':`Correct: <b>${esc(d.options[d.answer])}</b><br>`}
 <span class="small">${esc(d.explain)}</span>
 ${d.ncert?`<br><span class="small">📚 ${esc(d.ncert)}</span>`:''}</div>`).join('')}</div>`;}
async function changeStudentPw(){
 const pw=document.getElementById('newStudentPw').value;
 try{await api('/api/teacher/change-student-password',{method:'POST',body:JSON.stringify({password:pw})});
 alert("Hanshika's password changed. Tell her the new one!");}catch(e){alert(e.message)}}

(async()=>{try{me=await api('/api/me');home();}catch(e){showLogin();}})();
</script></body></html>"""

if __name__ == "__main__":
    init_db()
    print(f"Chapter Test LMS running on port {PORT} — chapters: "
          + ", ".join(f"{k}({len(CHAPTERS[k]['questions'])})" for k in CHAPTER_ORDER))
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
