import os, sqlite3, secrets, csv, io
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import Flask, g, request, redirect, url_for, session, flash, render_template, jsonify, make_response
from werkzeug.security import generate_password_hash, check_password_hash

ROOT = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(ROOT, "nextgen_engineering.db")
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-before-deployment-" + secrets.token_hex(8))
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(exc):
    conn = g.pop("db", None)
    if conn: conn.close()

def init_db():
    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
      password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'student',
      active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS subjects(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
      description TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS exams(
      id INTEGER PRIMARY KEY AUTOINCREMENT, subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
      title TEXT NOT NULL, password_hash TEXT NOT NULL, duration INTEGER NOT NULL DEFAULT 30,
      active INTEGER NOT NULL DEFAULT 1, negative_mark REAL NOT NULL DEFAULT 0,
      show_answers INTEGER NOT NULL DEFAULT 0, instructions TEXT DEFAULT '',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS questions(
      id INTEGER PRIMARY KEY AUTOINCREMENT, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
      question TEXT NOT NULL, a TEXT NOT NULL, b TEXT NOT NULL, c TEXT NOT NULL, d TEXT NOT NULL,
      correct TEXT NOT NULL CHECK(correct IN ('A','B','C','D')), marks REAL NOT NULL DEFAULT 1,
      explanation TEXT DEFAULT '', sort_order INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS attempts(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
      exam_id INTEGER NOT NULL REFERENCES exams(id), started_at TEXT NOT NULL, ends_at TEXT NOT NULL,
      submitted_at TEXT, status TEXT NOT NULL DEFAULT 'active', termination_reason TEXT DEFAULT '',
      score REAL DEFAULT 0, max_score REAL DEFAULT 0, percentage REAL DEFAULT 0,
      correct_count INTEGER DEFAULT 0, incorrect_count INTEGER DEFAULT 0, unanswered_count INTEGER DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS answers(
      id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
      question_id INTEGER NOT NULL REFERENCES questions(id), answer TEXT DEFAULT '',
      UNIQUE(attempt_id, question_id)
    );
    CREATE INDEX IF NOT EXISTS idx_attempt_user ON attempts(user_id);
    CREATE INDEX IF NOT EXISTS idx_attempt_exam ON attempts(exam_id);
    """)
    seeds = ["Data Structures and Algorithms (DSA)", "Probability & Statistics", "Linear Algebra", "Electronics"]
    for s in seeds:
        conn.execute("INSERT OR IGNORE INTO subjects(name) VALUES(?)", (s,))
    conn.commit(); conn.close()

def current_user():
    if "user_id" not in session: return None
    return db().execute("SELECT * FROM users WHERE id=? AND active=1", (session["user_id"],)).fetchone()

@app.context_processor
def inject():
    return {"me": current_user()}

def login_required(fn):
    @wraps(fn)
    def wrapped(*a, **kw):
        if not current_user():
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(*a, **kw):
        u=current_user()
        if not u or u["role"] != "admin":
            flash("Administrator access required.", "danger")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return wrapped

def admin_setup():
    init_db()
    with app.app_context():
        if not db().execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone():
            email=os.environ.get("ADMIN_EMAIL","admin@nextgen.local")
            password=os.environ.get("ADMIN_PASSWORD","ChangeMe123!")
            db().execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                         ("NextGen Administrator",email.lower(),generate_password_hash(password)))
            db().commit()
            print(f"Initial admin created: {email} / {password}")
        print("SQLite database ready:", DB)

def utcnow():
    return datetime.now(timezone.utc)

def parse_dt(s):
    return datetime.fromisoformat(s)

def finalize_attempt(attempt_id, status="completed", reason=""):
    conn=db()
    at=conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
    if not at or at["status"] != "active": return at
    qs=conn.execute("SELECT * FROM questions WHERE exam_id=? ORDER BY sort_order,id", (at["exam_id"],)).fetchall()
    ans={r["question_id"]:r["answer"] for r in conn.execute("SELECT question_id,answer FROM answers WHERE attempt_id=?", (attempt_id,))}
    score=maxscore=0.0; correct=incorrect=unanswered=0
    exam=conn.execute("SELECT negative_mark FROM exams WHERE id=?", (at["exam_id"],)).fetchone()
    neg=float(exam["negative_mark"] or 0)
    for q in qs:
        m=float(q["marks"]); maxscore+=m
        chosen=ans.get(q["id"],"")
        if not chosen: unanswered+=1
        elif chosen==q["correct"]: correct+=1; score+=m
        else: incorrect+=1; score-=neg
    score=round(score,2); maxscore=round(maxscore,2)
    pct=round((score/maxscore*100),2) if maxscore else 0
    submitted=utcnow().isoformat()
    conn.execute("""UPDATE attempts SET submitted_at=?,status=?,termination_reason=?,score=?,max_score=?,
      percentage=?,correct_count=?,incorrect_count=?,unanswered_count=? WHERE id=?""",
      (submitted,status,reason,score,maxscore,pct,correct,incorrect,unanswered,attempt_id))
    conn.commit()
    return conn.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()

@app.route("/")
def index():
    if current_user():
        return redirect(url_for("admin" if current_user()["role"]=="admin" else "dashboard"))
    return render_template("home.html")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method=="POST":
        name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower()
        pw=request.form.get("password",""); confirm=request.form.get("confirm","")
        if not name or not email or len(pw)<8 or pw!=confirm:
            flash("Enter all details. Passwords must match and contain at least 8 characters.","danger")
        else:
            try:
                db().execute("INSERT INTO users(name,email,password_hash) VALUES(?,?,?)",
                             (name,email,generate_password_hash(pw)))
                db().commit(); flash("Account created. Please log in.","success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError: flash("That email is already registered.","danger")
    return render_template("auth.html", mode="register")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower(); pw=request.form.get("password","")
        u=db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if u and u["active"] and check_password_hash(u["password_hash"],pw):
            session.clear(); session["user_id"]=u["id"]
            return redirect(url_for("admin" if u["role"]=="admin" else "dashboard"))
        flash("Invalid credentials or inactive account.","danger")
    return render_template("auth.html", mode="login")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    u=current_user()
    if u["role"]=="admin": return redirect(url_for("admin"))
    subjects=db().execute("SELECT * FROM subjects WHERE active=1 ORDER BY name").fetchall()
    exams=db().execute("""SELECT e.*,s.name subject_name,(SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) qcount,
       (SELECT COALESCE(SUM(marks),0) FROM questions q WHERE q.exam_id=e.id) total_marks
       FROM exams e JOIN subjects s ON s.id=e.subject_id WHERE e.active=1 ORDER BY s.name,e.id""").fetchall()
    history=db().execute("""SELECT a.*,e.title,s.name subject_name FROM attempts a JOIN exams e ON e.id=a.exam_id
       JOIN subjects s ON s.id=e.subject_id WHERE a.user_id=? AND a.status!='active' ORDER BY a.id DESC LIMIT 8""",(u["id"],)).fetchall()
    return render_template("dashboard.html",subjects=subjects,exams=exams,history=history)

@app.route("/exam/<int:exam_id>/enter", methods=["POST"])
@login_required
def enter_exam(exam_id):
    u=current_user()
    if u["role"]!="student": return redirect(url_for("admin"))
    exam=db().execute("""SELECT e.*,s.name subject_name FROM exams e JOIN subjects s ON s.id=e.subject_id
                         WHERE e.id=? AND e.active=1""",(exam_id,)).fetchone()
    if not exam: flash("Examination is unavailable.","danger"); return redirect(url_for("dashboard"))
    if not check_password_hash(exam["password_hash"],request.form.get("exam_password","")):
        flash("Incorrect examination password.","danger"); return redirect(url_for("dashboard"))
    if not db().execute("SELECT id FROM questions WHERE exam_id=?",(exam_id,)).fetchone():
        flash("This examination has no questions yet.","warning"); return redirect(url_for("dashboard"))
    started=utcnow(); ends=started+timedelta(minutes=exam["duration"])
    cur=db().execute("INSERT INTO attempts(user_id,exam_id,started_at,ends_at) VALUES(?,?,?,?)",
                     (u["id"],exam_id,started.isoformat(),ends.isoformat()))
    db().commit()
    return redirect(url_for("take_exam",attempt_id=cur.lastrowid))

@app.route("/exam/attempt/<int:attempt_id>")
@login_required
def take_exam(attempt_id):
    at=db().execute("SELECT * FROM attempts WHERE id=? AND user_id=?",(attempt_id,current_user()["id"])).fetchone()
    if not at: return redirect(url_for("dashboard"))
    if at["status"]!="active": return redirect(url_for("result",attempt_id=attempt_id))
    if utcnow()>=parse_dt(at["ends_at"]):
        finalize_attempt(attempt_id,"time_expired","Time limit reached")
        return redirect(url_for("result",attempt_id=attempt_id))
    exam=db().execute("SELECT e.*,s.name subject_name FROM exams e JOIN subjects s ON s.id=e.subject_id WHERE e.id=?",(at["exam_id"],)).fetchone()
    qs=db().execute("SELECT id,question,a,b,c,d,marks,sort_order FROM questions WHERE exam_id=? ORDER BY sort_order,id",(at["exam_id"],)).fetchall()
    answers={r["question_id"]:r["answer"] for r in db().execute("SELECT question_id,answer FROM answers WHERE attempt_id=?",(attempt_id,))}
    return render_template("exam.html",attempt=at,exam=exam,questions=qs,answers=answers)

@app.route("/api/attempt/<int:attempt_id>/answer",methods=["POST"])
@login_required
def save_answer(attempt_id):
    at=db().execute("SELECT * FROM attempts WHERE id=? AND user_id=?",(attempt_id,current_user()["id"])).fetchone()
    if not at or at["status"]!="active": return jsonify(ok=False,error="Attempt is no longer active"),403
    if utcnow()>=parse_dt(at["ends_at"]):
        finalize_attempt(attempt_id,"time_expired","Time limit reached")
        return jsonify(ok=False,terminated=True),410
    data=request.get_json(silent=True) or {}; qid=data.get("question_id"); answer=data.get("answer","")
    q=db().execute("SELECT id FROM questions WHERE id=? AND exam_id=?",(qid,at["exam_id"])).fetchone()
    if not q or answer not in ("","A","B","C","D"): return jsonify(ok=False,error="Invalid answer"),400
    db().execute("""INSERT INTO answers(attempt_id,question_id,answer) VALUES(?,?,?)
      ON CONFLICT(attempt_id,question_id) DO UPDATE SET answer=excluded.answer""",(attempt_id,qid,answer))
    db().commit()
    return jsonify(ok=True)

@app.route("/api/attempt/<int:attempt_id>/terminate",methods=["POST"])
@login_required
def terminate_attempt(attempt_id):
    at=db().execute("SELECT * FROM attempts WHERE id=? AND user_id=?",(attempt_id,current_user()["id"])).fetchone()
    if not at: return jsonify(ok=False),404
    if at["status"]=="active":
        data=request.get_json(silent=True) or {}
        reason=data.get("reason","Exam window lost")
        finalize_attempt(attempt_id,"terminated",reason[:120])
    return jsonify(ok=True,redirect=url_for("result",attempt_id=attempt_id))

@app.route("/exam/attempt/<int:attempt_id>/submit",methods=["POST"])
@login_required
def submit_exam(attempt_id):
    at=db().execute("SELECT * FROM attempts WHERE id=? AND user_id=?",(attempt_id,current_user()["id"])).fetchone()
    if not at: return redirect(url_for("dashboard"))
    if at["status"]=="active":
        status="time_expired" if utcnow()>=parse_dt(at["ends_at"]) else "completed"
        finalize_attempt(attempt_id,status,"Time limit reached" if status=="time_expired" else "")
    return redirect(url_for("result",attempt_id=attempt_id))

@app.route("/result/<int:attempt_id>")
@login_required
def result(attempt_id):
    u=current_user()
    query="""SELECT a.*,e.title,e.show_answers,s.name subject_name,u.name student_name
      FROM attempts a JOIN exams e ON e.id=a.exam_id JOIN subjects s ON s.id=e.subject_id
      JOIN users u ON u.id=a.user_id WHERE a.id=?"""
    at=db().execute(query,(attempt_id,)).fetchone()
    if not at or (u["role"]!="admin" and at["user_id"]!=u["id"]): return redirect(url_for("dashboard"))
    if at["status"]=="active": return redirect(url_for("take_exam",attempt_id=attempt_id))
    details=[]
    if at["show_answers"] or u["role"]=="admin":
        details=db().execute("""SELECT q.question,q.a,q.b,q.c,q.d,q.correct,q.marks,q.explanation,an.answer
          FROM questions q LEFT JOIN answers an ON an.question_id=q.id AND an.attempt_id=?
          WHERE q.exam_id=? ORDER BY q.sort_order,q.id""",(attempt_id,at["exam_id"])).fetchall()
    return render_template("result.html",attempt=at,details=details)

@app.route("/admin")
@admin_required
def admin():
    stats={
      "students":db().execute("SELECT COUNT(*) n FROM users WHERE role='student'").fetchone()["n"],
      "subjects":db().execute("SELECT COUNT(*) n FROM subjects").fetchone()["n"],
      "exams":db().execute("SELECT COUNT(*) n FROM exams").fetchone()["n"],
      "attempts":db().execute("SELECT COUNT(*) n FROM attempts").fetchone()["n"],
      "terminated":db().execute("SELECT COUNT(*) n FROM attempts WHERE status='terminated'").fetchone()["n"]
    }
    recent=db().execute("""SELECT a.*,u.name student_name,e.title,s.name subject_name FROM attempts a
      JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id JOIN subjects s ON s.id=e.subject_id
      ORDER BY a.id DESC LIMIT 10""").fetchall()
    return render_template("admin.html",stats=stats,recent=recent)

@app.route("/admin/subjects",methods=["GET","POST"])
@admin_required
def subjects_admin():
    if request.method=="POST":
        name=request.form.get("name","").strip(); desc=request.form.get("description","").strip()
        if name:
            try: db().execute("INSERT INTO subjects(name,description) VALUES(?,?)",(name,desc)); db().commit(); flash("Subject added.","success")
            except sqlite3.IntegrityError: flash("Subject already exists.","danger")
        return redirect(url_for("subjects_admin"))
    rows=db().execute("SELECT * FROM subjects ORDER BY name").fetchall()
    return render_template("subjects.html",subjects=rows)

@app.route("/admin/subjects/<int:sid>/toggle",methods=["POST"])
@admin_required
def toggle_subject(sid):
    db().execute("UPDATE subjects SET active=1-active WHERE id=?",(sid,)); db().commit()
    return redirect(url_for("subjects_admin"))

@app.route("/admin/subjects/<int:sid>/delete",methods=["POST"])
@admin_required
def delete_subject(sid):
    db().execute("DELETE FROM subjects WHERE id=?",(sid,)); db().commit()
    flash("Subject deleted along with its exam sets.","warning"); return redirect(url_for("subjects_admin"))

@app.route("/admin/exams",methods=["GET","POST"])
@admin_required
def exams_admin():
    if request.method=="POST":
        sid=request.form.get("subject_id"); title=request.form.get("title","").strip()
        password=request.form.get("password",""); duration=max(1,int(request.form.get("duration",30)))
        if sid and title and password:
            db().execute("""INSERT INTO exams(subject_id,title,password_hash,duration,negative_mark,instructions)
              VALUES(?,?,?,?,?,?)""",(sid,title,generate_password_hash(password),duration,
              float(request.form.get("negative_mark",0) or 0),request.form.get("instructions","")))
            db().commit(); flash("Examination set created.","success")
        else: flash("Subject, title and password are required.","danger")
        return redirect(url_for("exams_admin"))
    exams=db().execute("""SELECT e.*,s.name subject_name,(SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) qcount,
      (SELECT COALESCE(SUM(marks),0) FROM questions q WHERE q.exam_id=e.id) total_marks
      FROM exams e JOIN subjects s ON s.id=e.subject_id ORDER BY e.id DESC""").fetchall()
    subjects=db().execute("SELECT * FROM subjects ORDER BY name").fetchall()
    return render_template("exams.html",exams=exams,subjects=subjects)

@app.route("/admin/exams/<int:eid>/toggle",methods=["POST"])
@admin_required
def toggle_exam(eid):
    db().execute("UPDATE exams SET active=1-active WHERE id=?",(eid,)); db().commit()
    return redirect(url_for("exams_admin"))

@app.route("/admin/exams/<int:eid>/password",methods=["POST"])
@admin_required
def change_exam_password(eid):
    pw=request.form.get("password","")
    if len(pw)>=4:
        db().execute("UPDATE exams SET password_hash=? WHERE id=?",(generate_password_hash(pw),eid)); db().commit()
        flash("Exam password updated.","success")
    else: flash("Password must be at least 4 characters.","danger")
    return redirect(url_for("exams_admin"))

@app.route("/admin/exams/<int:eid>/delete",methods=["POST"])
@admin_required
def delete_exam(eid):
    db().execute("DELETE FROM exams WHERE id=?",(eid,)); db().commit()
    flash("Examination deleted.","warning"); return redirect(url_for("exams_admin"))

@app.route("/admin/exams/<int:eid>/questions",methods=["GET","POST"])
@admin_required
def questions_admin(eid):
    exam=db().execute("SELECT e.*,s.name subject_name FROM exams e JOIN subjects s ON s.id=e.subject_id WHERE e.id=?",(eid,)).fetchone()
    if not exam: return redirect(url_for("exams_admin"))
    if request.method=="POST":
        vals=[request.form.get(x,"").strip() for x in ("question","a","b","c","d","correct")]
        marks=float(request.form.get("marks",1) or 1); explanation=request.form.get("explanation","")
        if all(vals) and vals[5] in ("A","B","C","D") and marks>0:
            db().execute("""INSERT INTO questions(exam_id,question,a,b,c,d,correct,marks,explanation)
              VALUES(?,?,?,?,?,?,?,?,?)""",(eid,*vals,marks,explanation))
            db().commit(); flash("Question added.","success")
        else: flash("Complete all question fields and select a correct option. Marks must be positive.","danger")
        return redirect(url_for("questions_admin",eid=eid))
    qs=db().execute("SELECT * FROM questions WHERE exam_id=? ORDER BY sort_order,id",(eid,)).fetchall()
    total=sum(float(q["marks"]) for q in qs)
    return render_template("questions.html",exam=exam,questions=qs,total=total)

@app.route("/admin/questions/<int:qid>/delete",methods=["POST"])
@admin_required
def delete_question(qid):
    row=db().execute("SELECT exam_id FROM questions WHERE id=?",(qid,)).fetchone()
    if row:
        eid=row["exam_id"]; db().execute("DELETE FROM questions WHERE id=?",(qid,)); db().commit()
        return redirect(url_for("questions_admin",eid=eid))
    return redirect(url_for("exams_admin"))

@app.route("/admin/students")
@admin_required
def students_admin():
    rows=db().execute("""SELECT u.*,COUNT(a.id) attempts,ROUND(AVG(a.percentage),1) average
      FROM users u LEFT JOIN attempts a ON a.user_id=u.id AND a.status!='active'
      WHERE u.role='student' GROUP BY u.id ORDER BY u.created_at DESC""").fetchall()
    return render_template("students.html",students=rows)

@app.route("/admin/students/<int:uid>/toggle",methods=["POST"])
@admin_required
def toggle_student(uid):
    db().execute("UPDATE users SET active=1-active WHERE id=? AND role='student'",(uid,)); db().commit()
    return redirect(url_for("students_admin"))

@app.route("/admin/results")
@admin_required
def results_admin():
    rows=db().execute("""SELECT a.*,u.name student_name,u.email,e.title,s.name subject_name
      FROM attempts a JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id
      JOIN subjects s ON s.id=e.subject_id ORDER BY a.id DESC""").fetchall()
    return render_template("results_admin.html",results=rows)

@app.route("/admin/results.csv")
@admin_required
def export_results():
    rows=db().execute("""SELECT u.name,u.email,s.name subject,e.title,a.score,a.max_score,a.percentage,
      a.correct_count,a.incorrect_count,a.unanswered_count,a.status,a.submitted_at,a.termination_reason
      FROM attempts a JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id
      JOIN subjects s ON s.id=e.subject_id ORDER BY a.id DESC""").fetchall()
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(["Student","Email","Subject","Set","Score","Maximum","Percentage","Correct","Incorrect","Unanswered","Status","Submitted","Termination reason"])
    for r in rows: w.writerow(list(r))
    resp=make_response("\\ufeff"+out.getvalue()); resp.headers["Content-Type"]="text/csv; charset=utf-8"
    resp.headers["Content-Disposition"]="attachment; filename=nextgen_results.csv"
    return resp

@app.route("/admin/backup")
@admin_required
def backup():
    import shutil
    from flask import send_file
    dest=os.path.join(ROOT,"nextgen_backup.db")
    src=sqlite3.connect(DB); target=sqlite3.connect(dest)
    src.backup(target); target.close(); src.close()
    return send_file(dest,as_attachment=True,download_name="nextgen_engineering_backup.db")

@app.cli.command("init-db")
def init_db_command():
    init_db(); print("Database initialized.")

@app.cli.command("create-admin")
def create_admin_command():
    init_db()
    import getpass
    email=input("Admin email: ").strip().lower()
    name=input("Admin name: ").strip()
    password=getpass.getpass("Admin password (minimum 10 chars): ")
    if len(password)<10: print("Password too short."); return
    with app.app_context():
        try:
            db().execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                         (name,email,generate_password_hash(password)))
            db().commit(); print("Administrator created.")
        except sqlite3.IntegrityError: print("Email already exists.")

admin_setup()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
    