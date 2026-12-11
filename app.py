"""Planet Trees local Flask web app. Run: python app.py"""
from pathlib import Path
from datetime import date, datetime, timedelta
from contextlib import closing
import json, os, re, smtplib, sqlite3, secrets, threading, webbrowser
import urllib.error, urllib.request
from calendar import monthrange
from email.message import EmailMessage
from uuid import uuid4
from flask import Flask, render_template, request, redirect, url_for, abort, jsonify, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
from logic import (STEPS,TREES,SPECIES_DATABASE_FOR_UI,STAFF,validate,metrics,growth,checklist,visible_checklist,demo,species_info)

from simulation_model import (MODELS, model_info, CHAVE_URL, IPCC_URL,
                              TVER_GUIDELINE_URL, TVER_ISSUANCE_URL)
from learning import QUIZ, LESSON, EXAMPLES, DOCUMENTS, score, feedback

ROOT=Path(__file__).resolve().parent
EMAIL_PATTERN=re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FIELDS={
 1: "name role permission permission_type",
 2: "studied " + " ".join(f"learn_q{i}" for i in range(len(QUIZ))),
 3: "land land_ready",
 4: "boundary latitude longitude terrain humidity geo_source rai location deed history history_known history_evidence chemical_use chemical_detail historic_care altitude slope soil soil_depth fertility drain climate temperature rain seasons risk sample_plot docs_ready",
 5: "plant_type tree source count_mode count spacing row_spacing usable recommend pattern care chemical_plan equipment height0 height_rate dbh0 dbh_rate survival growth_mode growth_source wood_density density_source baseline_co2e_t leakage_pct uncertainty_pct project_emissions_t",
 6: "seed_cost prep_cost care_cost budget fund_ready fund_plan fund_details staff_ready staff_plan team start_date"
}

def project_age(completed_at, today=None):
    try:
        start=date.fromisoformat(completed_at[:10])
        end=today or date.today()
        empty={"days":0,"months":0,"years":0,"total_days":0,"label":"0 วัน",
               "timeline_year":0,"timeline_month":0,"timeline_label":"ยังไม่เริ่ม",
               "remaining_days":0,"remaining_label":"ยังไม่มีวันที่เสร็จ"}
        if start>end: return empty
        years=end.year-start.year
        months=end.month-start.month
        days=end.day-start.day
        if days<0:
            months-=1
            days+=monthrange(start.year,start.month)[1]
        if months<0:
            years-=1
            months+=12
        total=(end-start).days
        if total==0:
            timeline={"timeline_year":1,"timeline_month":1,"timeline_label":"ปีที่ 1 · เดือนที่ 1"}
            target_year=start.year+5
            target=start.replace(year=target_year,day=min(start.day,monthrange(target_year,start.month)[1]))
            remaining=(target-end).days
            return {"days":0,"months":0,"years":0,"total_days":0,"label":"วันนี้",
                    **timeline,"remaining_days":remaining,"remaining_label":f"เหลืออีก {remaining:,} วัน"}
        parts=[]
        if years: parts.append(f"{years} ปี")
        if months: parts.append(f"{months} เดือน")
        if days or not parts: parts.append(f"{days} วัน")
        target_year=start.year+5
        target=start.replace(year=target_year,day=min(start.day,monthrange(target_year,start.month)[1]))
        if end>=target:
            timeline={"timeline_year":5,"timeline_month":12,"timeline_label":"ครบ 5 ปี"}
            remaining=0
            remaining_label="ครบ 5 ปีแล้ว"
        else:
            elapsed_months=(end.year-start.year)*12+end.month-start.month
            if end.day<start.day: elapsed_months-=1
            elapsed_months=max(0,elapsed_months)
            timeline_year=elapsed_months//12+1
            timeline_month=elapsed_months%12+1
            timeline={"timeline_year":timeline_year,"timeline_month":timeline_month,
                      "timeline_label":f"ปีที่ {timeline_year} · เดือนที่ {timeline_month}"}
            remaining=(target-end).days
            remaining_label=f"เหลืออีก {remaining:,} วัน"
        return {"days":days,"months":months,"years":years,"total_days":total,"label":" ".join(parts),
                **timeline,"remaining_days":remaining,"remaining_label":remaining_label}
    except (TypeError,ValueError):
        return {"days":0,"months":0,"years":0,"total_days":0,"label":"ยังไม่มีวันที่เสร็จ",
                "timeline_year":0,"timeline_month":0,"timeline_label":"ยังไม่เริ่ม",
                "remaining_days":0,"remaining_label":"ยังไม่มีวันที่เสร็จ"}

def send_gmail(to_address,subject,body,config):
    sendgrid_api_key=config.get("SENDGRID_API_KEY","").strip()
    if sendgrid_api_key:
        payload=json.dumps({
            "personalizations":[{"to":[{"email":to_address}]}],
            "from":{"email":config.get("SENDGRID_FROM","zen77.jirat@gmail.com"),
                    "name":config.get("SENDGRID_FROM_NAME","Planet Trees")},
            "subject":subject,
            "content":[{"type":"text/plain","value":body}],
        }).encode("utf-8")
        request=urllib.request.Request(
            "https://api.sendgrid.com/v3/mail/send",
            data=payload,
            headers={"Authorization":f"Bearer {sendgrid_api_key}",
                     "Content-Type":"application/json",
                     "User-Agent":"PlanetTrees/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request,timeout=15) as response:
                if response.status not in (200,202):
                    raise RuntimeError(f"SendGrid API returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            error=exc.read().decode("utf-8","replace")
            raise RuntimeError(f"SendGrid API returned HTTP {exc.code}: {error}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"ไม่สามารถเชื่อมต่อ SendGrid API: {exc}") from exc
        return
    resend_api_key=config.get("RESEND_API_KEY","").strip()
    if resend_api_key:
        payload=json.dumps({
            "from":config.get("RESEND_FROM","Planet Trees <onboarding@resend.dev>"),
            "to":[to_address],
            "subject":subject,
            "text":body,
        }).encode("utf-8")
        request=urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={"Authorization":f"Bearer {resend_api_key}",
                     "Content-Type":"application/json",
                     "User-Agent":"PlanetTrees/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request,timeout=15) as response:
                if response.status not in (200,201):
                    raise RuntimeError(f"Resend API returned HTTP {response.status}")
        except urllib.error.HTTPError as exc:
            error=exc.read().decode("utf-8","replace")
            raise RuntimeError(f"Resend API returned HTTP {exc.code}: {error}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"ไม่สามารถเชื่อมต่อ Resend API: {exc}") from exc
        return
    sender=config.get("GMAIL_ADDRESS","").strip()
    password=config.get("GMAIL_APP_PASSWORD","").strip()
    if not sender or not password:
        raise RuntimeError("ยังไม่ได้ตั้งค่า GMAIL_ADDRESS และ GMAIL_APP_PASSWORD")
    message=EmailMessage()
    message["From"]=sender
    message["To"]=to_address
    message["Subject"]=subject
    message.set_content(body)
    server=config.get("MAIL_SERVER","smtp.gmail.com")
    port=int(config.get("MAIL_PORT",587))
    use_ssl=bool(config.get("MAIL_USE_SSL",False))
    def send_with(smtp_class,selected_port,ssl_mode):
        with smtp_class(server,selected_port,timeout=15) as smtp:
            if not ssl_mode and config.get("MAIL_USE_TLS",True): smtp.starttls()
            smtp.login(sender,password)
            smtp.send_message(message)
    try:
        send_with(smtplib.SMTP_SSL if use_ssl else smtplib.SMTP,port,use_ssl)
    except (smtplib.SMTPServerDisconnected,smtplib.SMTPNotSupportedError,OSError) as exc:
        if use_ssl or port==465:
            raise RuntimeError(f"ไม่สามารถเชื่อมต่อ Gmail SMTP: {exc}") from exc
        try:
            send_with(smtplib.SMTP_SSL,465,True)
        except (smtplib.SMTPServerDisconnected,smtplib.SMTPNotSupportedError,OSError) as fallback_exc:
            raise RuntimeError(
                f"ไม่สามารถเชื่อมต่อ Gmail SMTP ทั้งพอร์ต 587 และ 465: {fallback_exc}"
            ) from fallback_exc

def create_app(config=None):
    app=Flask(__name__,instance_path=str(ROOT/"instance"))
    app.config.update(DATABASE=str(ROOT/"instance"/"projects.sqlite3"),DATABASE_URL=os.environ.get("DATABASE_URL",""),
                      UPLOAD_FOLDER=str(ROOT/"instance"/"uploads"),
                      MAX_CONTENT_LENGTH=30*1024*1024, SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
                      GMAIL_ADDRESS=os.environ.get("GMAIL_ADDRESS",""),
                      GMAIL_APP_PASSWORD=os.environ.get("GMAIL_APP_PASSWORD",""),
                      SENDGRID_API_KEY=os.environ.get("SENDGRID_API_KEY",""),
                      SENDGRID_FROM=os.environ.get("SENDGRID_FROM","zen77.jirat@gmail.com"),
                      SENDGRID_FROM_NAME=os.environ.get("SENDGRID_FROM_NAME","Planet Trees"),
                      RESEND_API_KEY=os.environ.get("RESEND_API_KEY",""),
                      RESEND_FROM=os.environ.get("RESEND_FROM","Planet Trees <onboarding@resend.dev>"),
                      ADMIN_USERNAME=os.environ.get("ADMIN_USERNAME","").strip().lower(),
                      MAIL_SERVER=os.environ.get("MAIL_SERVER","smtp.gmail.com"),
                      MAIL_PORT=int(os.environ.get("MAIL_PORT","587")),
                      MAIL_USE_TLS=os.environ.get("MAIL_USE_TLS","true").lower()!="false",
                      MAIL_USE_SSL=os.environ.get("MAIL_USE_SSL","false").lower()=="true",
                      SITE_URL=os.environ.get("SITE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
                      or "http://127.0.0.1:5000",
                      START_NOTIFICATION_WORKER=False,
                      NOTIFICATION_CHECK_SECONDS=86400)
    if config: app.config.update(config)
    if not app.config["DATABASE_URL"]:
        Path(app.config["DATABASE"]).parent.mkdir(parents=True,exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True,exist_ok=True)
    class DatabaseConnection:
        def __init__(self, connection, postgres):
            self.connection=connection
            self.postgres=postgres
            self.cursor=None
        def execute(self, sql, params=()):
            if self.postgres:
                sql=sql.replace("?", "%s").replace("datetime('now')","CURRENT_TIMESTAMP::TEXT")
                trimmed=sql.lstrip()
                if trimmed.startswith("INSERT OR IGNORE INTO"):
                    sql=sql.replace("INSERT OR IGNORE INTO","INSERT INTO",1).rstrip(";")+" ON CONFLICT DO NOTHING"
                elif trimmed.startswith("INSERT INTO") and "RETURNING" not in sql:
                    sql=sql.rstrip(";")+" RETURNING id"
                self.cursor=self.connection.cursor()
            else:
                self.cursor=self.connection.cursor()
            self.cursor.execute(sql,params)
            return self
        def fetchone(self):
            return self.cursor.fetchone()
        def fetchall(self):
            return self.cursor.fetchall()
        @property
        def lastrowid(self):
            if self.postgres:
                row=self.cursor.fetchone()
                return row["id"] if row else None
            return self.cursor.lastrowid
        def commit(self):
            self.connection.commit()
        def close(self):
            self.connection.close()
    def conn():
        database_url=app.config["DATABASE_URL"]
        if database_url:
            import psycopg2
            from psycopg2.extras import RealDictCursor
            connection=psycopg2.connect(database_url,cursor_factory=RealDictCursor)
            return DatabaseConnection(connection,True)
        connection=sqlite3.connect(app.config["DATABASE"])
        connection.row_factory=sqlite3.Row
        return DatabaseConnection(connection,False)
    with closing(conn()) as db:
        if app.config["DATABASE_URL"]:
            db.execute("CREATE TABLE IF NOT EXISTS projects (id SERIAL PRIMARY KEY, data TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, reached INTEGER NOT NULL DEFAULT 1, updates TEXT NOT NULL DEFAULT '{}', owner_id INTEGER, completed_at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS users (id SERIAL PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, display_name TEXT NOT NULL, email TEXT, created_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS account_activity (id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tree_progress (id SERIAL PRIMARY KEY, project_id INTEGER NOT NULL, measured_at TEXT NOT NULL, height_m TEXT, diameter_cm TEXT, alive_count INTEGER, condition TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS project_notifications (project_id INTEGER NOT NULL, period_key TEXT NOT NULL, sent_at TEXT NOT NULL, PRIMARY KEY(project_id,period_key))")
            db.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS owner_id INTEGER")
            db.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS completed_at TEXT")
            db.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT")
            db.execute("UPDATE projects SET completed_at=CURRENT_TIMESTAMP::TEXT WHERE completed=1 AND completed_at IS NULL")
        else:
            db.execute("CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY, data TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0, reached INTEGER NOT NULL DEFAULT 1, updates TEXT NOT NULL DEFAULT '{}')")
            columns={row["name"] for row in db.execute("PRAGMA table_info(projects)").fetchall()}
            if "owner_id" not in columns:
                db.execute("ALTER TABLE projects ADD COLUMN owner_id INTEGER")
            if "completed_at" not in columns:
                db.execute("ALTER TABLE projects ADD COLUMN completed_at TEXT")
            db.execute("UPDATE projects SET completed_at=datetime('now') WHERE completed=1 AND completed_at IS NULL")
            db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, display_name TEXT NOT NULL, created_at TEXT NOT NULL)")
            user_columns={row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
            if "email" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN email TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS account_activity (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS tree_progress (id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, measured_at TEXT NOT NULL, height_m TEXT, diameter_cm TEXT, alive_count INTEGER, condition TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS project_notifications (project_id INTEGER NOT NULL, period_key TEXT NOT NULL, sent_at TEXT NOT NULL, PRIMARY KEY(project_id,period_key))")
        db.execute("CREATE INDEX IF NOT EXISTS projects_owner_idx ON projects(owner_id)")
        db.execute("CREATE INDEX IF NOT EXISTS account_activity_user_idx ON account_activity(user_id, id DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS tree_progress_project_idx ON tree_progress(project_id, measured_at DESC)")
        db.commit()
    def current_user():
        uid=session.get("user_id")
        if not uid: return None
        with closing(conn()) as db:
            row=db.execute("SELECT id,username,display_name,email,created_at FROM users WHERE id=?",(uid,)).fetchone()
        return dict(row) if row else None
    def record_activity(uid,action,details=None):
        if not uid: return
        with closing(conn()) as db:
            db.execute("INSERT INTO account_activity(user_id,action,details,created_at) VALUES (?,?,?,datetime('now'))",
                       (uid,action,json.dumps(details or {},ensure_ascii=False)))
            db.commit()
    def process_due_notifications(now=None):
        today=(now.date() if isinstance(now,datetime) else now) or date.today()
        with closing(conn()) as db:
            projects=db.execute(
                "SELECT p.id,p.data,p.completed_at,u.id AS owner_id,u.email,u.display_name "
                "FROM projects p JOIN users u ON u.id=p.owner_id "
                "WHERE p.completed=1 AND p.completed_at IS NOT NULL AND u.email IS NOT NULL"
            ).fetchall()
        sent=0
        for project in projects:
            try:
                completed=date.fromisoformat(project["completed_at"][:10])
                elapsed=(today-completed).days
                periods=max(0,elapsed//90)
            except (TypeError,ValueError):
                app.logger.error("Invalid completed_at for project %s",project["id"])
                continue
            for period in range(1,periods+1):
                key=f"3-month-{period}"
                with closing(conn()) as db:
                    already=db.execute(
                        "SELECT 1 FROM project_notifications WHERE project_id=? AND period_key=?",
                        (project["id"],key)).fetchone()
                if already: continue
                project_name=json.loads(project["data"]).get("name") or "โครงการของคุณ"
                due_date=completed+timedelta(days=90*period)
                url=f"{app.config['SITE_URL'].rstrip('/')}/project/{project['id']}/tree-progress"
                body=(f"ตอนนี้การปลูกของคุณเป็นยังไงบ้าง ถึงเวลาตรวจสอบต้นไม้และทำการวัดค่าใหม่เพื่ออัพเดทข้อมูลได้แล้ว\n\n"
                      f"โครงการ: {project_name}\n"
                      f"รอบตรวจสอบที่ {period} · ถึงกำหนด {due_date.isoformat()}\n"
                      f"กรอกความสูง เส้นผ่านศูนย์กลาง จำนวนต้นรอด และสถานะต้นไม้ได้ที่:\n{url}")
                try:
                    send_gmail(project["email"],"Planet Trees - ถึงเวลาอัปเดตความคืบหน้าของต้นไม้",body,app.config)
                except (RuntimeError,smtplib.SMTPException,OSError) as exc:
                    app.logger.error("Could not send tree-progress email for project %s: %s",project["id"],exc)
                    record_activity(project["owner_id"],"email_notification_failed",
                                    {"project_id":project["id"],"period":period,"error":str(exc)})
                    continue
                with closing(conn()) as db:
                    db.execute("INSERT OR IGNORE INTO project_notifications(project_id,period_key,sent_at) VALUES (?,?,datetime('now'))",
                               (project["id"],key))
                    db.commit()
                record_activity(project["owner_id"],"tree_progress_email_sent",
                                {"project_id":project["id"],"period":period})
                sent+=1
        return sent
    def notification_worker():
        while True:
            process_due_notifications()
            threading.Event().wait(app.config["NOTIFICATION_CHECK_SECONDS"])
    def start_notification_worker():
        if app.extensions.get("notification_worker_started"): return
        app.extensions["notification_worker_started"]=True
        threading.Thread(target=notification_worker,name="planet-trees-notifications",daemon=True).start()
    app.extensions["process_due_notifications"]=process_due_notifications
    def load(pid):
        uid=session.get("user_id")
        if not uid:
            abort(403)
        with closing(conn()) as db:
            row=db.execute("SELECT * FROM projects WHERE id=?",(pid,)).fetchone()
        if row is None: abort(404)
        owner=row["owner_id"]
        if owner!=uid: abort(403)
        return dict(row)|{"data":json.loads(row["data"]),"updates":json.loads(row["updates"])}
    def insert(d,owner_id=None):
        with closing(conn()) as db:
            cur=db.execute("INSERT INTO projects(data,owner_id) VALUES (?,?)",(json.dumps(d,ensure_ascii=False),owner_id))
            db.commit()
            return cur.lastrowid
    def save(pid,d,completed,reached):
        completed_at=datetime.now().isoformat(timespec="seconds") if completed else None
        with closing(conn()) as db:
            db.execute("UPDATE projects SET data=?,completed=?,reached=?,completed_at=? WHERE id=?",
                       (json.dumps(d,ensure_ascii=False),int(completed),reached,completed_at,pid))
            db.commit()
    @app.context_processor
    def globals_():
        if "csrf" not in session: session["csrf"]=secrets.token_urlsafe(24)
        user=current_user()
        return {"csrf":session["csrf"],"steps":STEPS,"today":date.today().isoformat(),
                "current_user":user,"is_admin":bool(user and app.config["ADMIN_USERNAME"]
                and user["username"].lower()==app.config["ADMIN_USERNAME"])}
    @app.before_request
    def protect():
        if request.method=="POST":
            if not secrets.compare_digest(request.form.get("csrf",""),session.get("csrf","!")): abort(400,"Invalid form token; reload the page")
    @app.get("/")
    def home():
        with closing(conn()) as db:
            uid=session.get("user_id")
            if uid:
                rows=db.execute("SELECT * FROM projects WHERE owner_id=? ORDER BY id DESC",(uid,)).fetchall()
            else:
                rows=[]
        items=[dict(r)|{"data":json.loads(r["data"])} for r in rows]
        return render_template("home.html",projects=items)
    @app.route("/register",methods=["GET","POST"])
    def register():
        if request.method=="POST":
            username=request.form.get("username","").strip().lower()
            display_name=request.form.get("display_name","").strip()
            email=request.form.get("email","").strip().lower()
            password=request.form.get("password","")
            if not (3<=len(username)<=30 and all(c.isalnum() or c=="_" for c in username)):
                flash("ชื่อผู้ใช้ต้องมี 3–30 ตัวอักษรและใช้เฉพาะตัวอักษร ตัวเลข หรือ _")
                return render_template("register.html")
            if not display_name:
                flash("กรุณากรอกชื่อที่ใช้แสดง");return render_template("register.html")
            if not EMAIL_PATTERN.fullmatch(email):
                flash("กรุณากรอก Gmail หรืออีเมลที่ถูกต้อง");return render_template("register.html")
            if len(password)<8:
                flash("รหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร");return render_template("register.html")
            with closing(conn()) as db:
                exists=db.execute("SELECT 1 FROM users WHERE username=?",(username,)).fetchone()
                if exists:
                    flash("ชื่อผู้ใช้นี้มีคนใช้งานแล้ว");return render_template("register.html")
                cur=db.execute("INSERT INTO users(username,password_hash,display_name,email,created_at) VALUES (?,?,?,?,datetime('now'))",
                               (username,generate_password_hash(password),display_name,email))
                db.commit()
                uid=cur.lastrowid
            session.clear();session["user_id"]=uid;session["username"]=username;session["csrf"]=secrets.token_urlsafe(24)
            record_activity(uid,"register",{"display_name":display_name,"email":email})
            flash("สร้างบัญชีและเข้าสู่ระบบแล้ว");return redirect(url_for("home"))
        return render_template("register.html")
    @app.route("/login",methods=["GET","POST"])
    def login():
        if request.method=="POST":
            username=request.form.get("username","").strip().lower()
            password=request.form.get("password","")
            with closing(conn()) as db:
                row=db.execute("SELECT * FROM users WHERE username=?",(username,)).fetchone()
            if row is None or not check_password_hash(row["password_hash"],password):
                flash("ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง");return render_template("login.html")
            session.clear();session["user_id"]=row["id"];session["username"]=row["username"];session["csrf"]=secrets.token_urlsafe(24)
            record_activity(row["id"],"login")
            flash("เข้าสู่ระบบแล้ว");return redirect(url_for("home"))
        return render_template("login.html")
    @app.post("/logout")
    def logout():
        uid=session.get("user_id")
        record_activity(uid,"logout")
        session.pop("user_id",None);session.pop("username",None)
        flash("ออกจากระบบแล้ว");return redirect(url_for("home"))
    @app.get("/account")
    def account():
        uid=session.get("user_id")
        if not uid:
            flash("กรุณาเข้าสู่ระบบก่อนดูบัญชี");return redirect(url_for("login"))
        user=current_user()
        if user is None:
            session.pop("user_id",None);session.pop("username",None)
            flash("บัญชีนี้ไม่พร้อมใช้งาน กรุณาเข้าสู่ระบบอีกครั้ง");return redirect(url_for("login"))
        with closing(conn()) as db:
            projects=db.execute("SELECT * FROM projects WHERE owner_id=? ORDER BY id DESC",(uid,)).fetchall()
            activity=db.execute("SELECT * FROM account_activity WHERE user_id=? ORDER BY id DESC LIMIT 50",(uid,)).fetchall()
        project_items=[dict(p)|{"data":json.loads(p["data"]),
                                "age":project_age(p["completed_at"])} for p in projects]
        activity_items=[dict(a)|{"details":json.loads(a["details"])} for a in activity]
        return render_template("account.html",user=user,projects=project_items,activity=activity_items)
    @app.get("/admin/accounts")
    def admin_accounts():
        user=current_user()
        if not user:
            flash("กรุณาเข้าสู่ระบบก่อนเข้าหน้าผู้ดูแล");return redirect(url_for("login"))
        if not app.config["ADMIN_USERNAME"] or user["username"].lower()!=app.config["ADMIN_USERNAME"]:
            abort(403)
        with closing(conn()) as db:
            users=db.execute(
                "SELECT u.id,u.username,u.display_name,u.email,u.created_at,"
                "COUNT(p.id) AS project_count,MAX(p.completed_at) AS latest_completed_at FROM users u "
                "LEFT JOIN projects p ON p.owner_id=u.id "
                "GROUP BY u.id,u.username,u.display_name,u.email,u.created_at "
                "ORDER BY u.created_at DESC"
            ).fetchall()
            stats={
                "accounts":db.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"],
                "projects":db.execute("SELECT COUNT(*) AS count FROM projects").fetchone()["count"],
                "completed":db.execute("SELECT COUNT(*) AS count FROM projects WHERE completed=1").fetchone()["count"],
            }
            email_stats=db.execute(
                "SELECT action,COUNT(*) AS count FROM account_activity "
                "WHERE action IN ('admin_3_month_notification_sent','admin_3_month_notification_failed') "
                "GROUP BY action"
            ).fetchall()
        stats.update({row["action"]:row["count"] for row in email_stats})
        user_items=[dict(row)|{"project_age":project_age(row["latest_completed_at"])}
                    for row in users]
        return render_template("admin_accounts.html",users=user_items,
                               stats=stats)
    @app.post("/admin/accounts/send-reminder")
    def admin_send_reminder():
        user=current_user()
        if not user:
            flash("กรุณาเข้าสู่ระบบก่อนส่งอีเมล");return redirect(url_for("login"))
        if not app.config["ADMIN_USERNAME"] or user["username"].lower()!=app.config["ADMIN_USERNAME"]:
            abort(403)
        selected=[]
        for raw in request.form.getlist("recipient_ids"):
            try:
                uid=int(raw)
                if uid>0 and uid not in selected: selected.append(uid)
            except ValueError:
                continue
        if not selected:
            flash("กรุณาเลือกผู้รับอย่างน้อยหนึ่ง account");return redirect(url_for("admin_accounts"))
        def send_selected_reminders(recipient_ids,admin_username):
            sent=0
            failed=0
            for uid in recipient_ids:
                with closing(conn()) as db:
                    recipient=db.execute(
                        "SELECT id,username,display_name,email FROM users WHERE id=?",(uid,)
                    ).fetchone()
                if not recipient or not recipient["email"]:
                    failed+=1
                    record_activity(uid,"admin_3_month_notification_failed",
                                    {"reason":"recipient_has_no_email","sent_by":admin_username})
                    continue
                body=(f"สวัสดี {recipient['display_name']}\n\n"
                      "ถึงเวลาตรวจสอบความคืบหน้าของต้นไม้รอบ 3 เดือนแล้ว\n"
                      "กรุณากรอกความสูง เส้นผ่านศูนย์กลาง จำนวนต้นรอด และสถานะต้นไม้ล่าสุดได้ที่:\n"
                      f"{app.config['SITE_URL'].rstrip('/')}/account")
                try:
                    send_gmail(recipient["email"],"Planet Trees - แจ้งเตือนความคืบหน้ารอบ 3 เดือน",
                               body,app.config)
                except (RuntimeError,smtplib.SMTPException,OSError) as exc:
                    failed+=1
                    app.logger.error("Admin reminder failed for user %s: %s",uid,exc)
                    record_activity(uid,"admin_3_month_notification_failed",
                                    {"reason":str(exc),"sent_by":admin_username})
                    continue
                sent+=1
                record_activity(uid,"admin_3_month_notification_sent",
                                {"sent_by":admin_username})
            app.logger.info("Admin reminder completed: sent=%s failed=%s",sent,failed)
        threading.Thread(target=send_selected_reminders,args=(selected,user["username"]),
                         name="admin-reminders",daemon=True).start()
        flash(f"กำลังส่งอีเมลแจ้งเตือนถึง {len(selected)} account · ผลส่งจะอัปเดตในสถิติ")
        return redirect(url_for("admin_accounts"))
    @app.post("/admin/accounts/delete")
    def admin_delete_account():
        user=current_user()
        if not user:
            flash("กรุณาเข้าสู่ระบบก่อนลบ Account");return redirect(url_for("login"))
        if not app.config["ADMIN_USERNAME"] or user["username"].lower()!=app.config["ADMIN_USERNAME"]:
            abort(403)
        try:
            target_id=int(request.form.get("user_id",""))
        except ValueError:
            flash("ไม่พบ Account ที่ต้องการลบ");return redirect(url_for("admin_accounts"))
        if target_id<=0:
            flash("ไม่พบ Account ที่ต้องการลบ");return redirect(url_for("admin_accounts"))
        if target_id==user["id"]:
            flash("ไม่สามารถลบ Account ผู้ดูแลที่กำลังใช้งานอยู่");return redirect(url_for("admin_accounts"))
        with closing(conn()) as db:
            target=db.execute("SELECT id,username FROM users WHERE id=?",(target_id,)).fetchone()
            if not target:
                flash("ไม่พบ Account ที่ต้องการลบ");return redirect(url_for("admin_accounts"))
            db.execute(
                "DELETE FROM project_notifications "
                "WHERE project_id IN (SELECT id FROM projects WHERE owner_id=?)",
                (target_id,)
            )
            db.execute(
                "DELETE FROM tree_progress "
                "WHERE project_id IN (SELECT id FROM projects WHERE owner_id=?)",
                (target_id,)
            )
            db.execute("DELETE FROM projects WHERE owner_id=?",(target_id,))
            db.execute("DELETE FROM account_activity WHERE user_id=?",(target_id,))
            db.execute("DELETE FROM users WHERE id=?",(target_id,))
            db.commit()
        flash(f"ลบ Account {target['username']} และข้อมูลที่เกี่ยวข้องแล้ว")
        return redirect(url_for("admin_accounts"))
    @app.post("/account/email")
    def update_email():
        uid=session.get("user_id")
        if not uid:
            flash("กรุณาเข้าสู่ระบบก่อนแก้ไขอีเมล");return redirect(url_for("login"))
        email=request.form.get("email","").strip().lower()
        if not EMAIL_PATTERN.fullmatch(email):
            flash("กรุณากรอก Gmail หรืออีเมลที่ถูกต้อง");return redirect(url_for("account"))
        with closing(conn()) as db:
            db.execute("UPDATE users SET email=? WHERE id=?",(email,uid));db.commit()
        record_activity(uid,"email_updated",{"email":email})
        flash("บันทึกอีเมลสำหรับแจ้งเตือนแล้ว");return redirect(url_for("account"))
    @app.post("/account/test-email")
    def test_email():
        uid=session.get("user_id")
        if not uid:
            flash("กรุณาเข้าสู่ระบบก่อนทดสอบอีเมล");return redirect(url_for("login"))
        user=current_user()
        if not user or not user["email"]:
            flash("กรุณาบันทึกอีเมลก่อนทดสอบ");return redirect(url_for("account"))
        try:
            send_gmail(user["email"],"Planet Trees - ทดสอบการแจ้งเตือน",
                       "นี่คืออีเมลทดสอบจาก Planet Trees\nระบบพร้อมส่งการแจ้งเตือนความคืบหน้าของต้นไม้ในอนาคต",
                       app.config)
        except (RuntimeError,smtplib.SMTPException,OSError) as exc:
            flash(f"ส่งอีเมลทดสอบไม่สำเร็จ: {exc}");return redirect(url_for("account"))
        record_activity(uid,"email_test_sent",{"email":user["email"]})
        flash("ส่งอีเมลทดสอบสำเร็จ กรุณาตรวจสอบกล่องจดหมาย");return redirect(url_for("account"))
    @app.post("/new")
    def new():
        if not session.get("user_id"):
            flash("กรุณาสมัครสมาชิกหรือเข้าสู่ระบบก่อนสร้างโครงการ")
            return redirect(url_for("login"))
        data=demo() if request.form.get("demo")=="yes" else {}
        for i in range(len(QUIZ)): data.pop(f"learn_q{i}", None)
        pid=insert(data,session.get("user_id"))
        record_activity(session.get("user_id"),"project_created",{"project_id":pid,"project_name":data.get("name","")})
        return redirect(url_for("wizard",pid=pid,step=1))
    @app.route("/project/<int:pid>/step/<int:step>",methods=["GET","POST"])
    def wizard(pid,step):
        p=load(pid); d=p["data"]; errors=[]
        if not 1<=step<=6: abort(404)
        if step>p["reached"]: return redirect(url_for("wizard",pid=pid,step=p["reached"]))
        if request.method=="POST":
            # Only fields belonging to this step are accepted.
            for key in FIELDS[step].split(): d[key]=request.form.get(key,"").strip()[:3000]
            if step==6: d["staff_gaps"]=[v for v in request.form.getlist("staff_gaps") if v in STAFF]
            if step==4:
                import math
                for key, low, high in (("latitude",-90,90),("longitude",-180,180),("humidity",0,100)):
                    if d[key]:
                        try:
                            value=float(d[key])
                            if not math.isfinite(value) or not low<=value<=high: raise ValueError
                        except ValueError: errors.append("ตรวจสอบช่วงค่าพิกัดและความชื้นอีกครั้ง")
                if bool(d["latitude"]) != bool(d["longitude"]): errors.append("กรอกพิกัดให้ครบทั้งสองช่อง")
                d.setdefault("files",{})
                for key in ("aerial","deed","history"):
                    f=request.files.get(key)
                    if f and f.filename:
                        suffix=Path(f.filename).suffix.lower()
                        if suffix not in (".pdf",".png",".jpg",".jpeg",".webp"):
                            errors.append("หลักฐานต้องเป็น PDF หรือไฟล์ภาพ PNG/JPG/WEBP"); continue
                        content=f.read(10*1024*1024+1)
                        if len(content)>10*1024*1024 or not content:
                            errors.append("ไฟล์หลักฐานแต่ละไฟล์ต้องมีขนาด 1 ไบต์–10 MB"); continue
                        target=Path(app.config["UPLOAD_FOLDER"])/f"{uuid4().hex}{suffix}"
                        target.write_bytes(content)
                        d["files"][key]={"name":secure_filename(f.filename) or "document"+suffix,"stored":target.name}
            errors+=validate(step,d)
            # Editing an earlier step invalidates subsequent completion until reviewed.
            if errors:
                save(pid,d,False,step)
            else:
                completed=step==6
                save(pid,d,completed,min(6,step+1))
                if completed:
                    record_activity(session.get("user_id"),"project_completed",{"project_id":pid,"project_name":d.get("name","")})
                    return redirect(url_for("dashboard",pid=pid))
                return redirect(url_for("wizard",pid=pid,step=step+1))
        return render_template("wizard.html",pid=pid,step=step,d=d,p=p,errors=errors,trees=TREES,quiz=QUIZ,lesson=LESSON,examples=EXAMPLES,documents=DOCUMENTS,feedback=feedback(d),staff=STAFF,m=metrics(d),score=score(d),models=MODELS,species_database=SPECIES_DATABASE_FOR_UI,species=species_info(d.get("tree")))
    def ready(pid):
        p=load(pid)
        if not p["completed"]: return None
        return p
    @app.get("/project/<int:pid>")
    def dashboard(pid):
        p=ready(pid)
        if not p: flash("ต้องทำโหมดสร้างโครงการให้เสร็จก่อน");return redirect(url_for("wizard",pid=pid,step=load(pid)["reached"]))
        d=p["data"]; tasks=visible_checklist(d,progress_base=p["completed_at"])
        done=sum(p["updates"].get(t["id"],{}).get("status")=="done" for t in tasks)
        due=sum(t["due"]<=date.today().isoformat() and p["updates"].get(t["id"],{}).get("status")!="done" for t in tasks)
        return render_template("dashboard.html",p=p,d=d,pid=pid,m=metrics(d),done=done,total=len(tasks),due=due,
                               project_age=project_age(p["completed_at"]))
    @app.route("/project/<int:pid>/tree-progress",methods=["GET","POST"])
    def tree_progress(pid):
        p=ready(pid)
        if not p: return redirect(url_for("dashboard",pid=pid))
        errors=[]
        if request.method=="POST":
            import math
            measured_at=request.form.get("measured_at","").strip()
            height=request.form.get("height_m","").strip()
            diameter=request.form.get("diameter_cm","").strip()
            alive=request.form.get("alive_count","").strip()
            condition=request.form.get("condition","").strip()
            notes=request.form.get("notes","").strip()[:2000]
            try:
                measured_date=date.fromisoformat(measured_at)
                if measured_date>date.today(): raise ValueError
            except ValueError:
                errors.append("กรอกวันตรวจสอบที่ถูกต้องและไม่เป็นวันในอนาคต")
            values={}
            for field,raw in (("height_m",height),("diameter_cm",diameter)):
                if raw:
                    try:
                        value=float(raw)
                        if not math.isfinite(value) or value<0: raise ValueError
                        values[field]=raw[:64]
                    except ValueError:
                        errors.append("ความสูงและเส้นผ่านศูนย์กลางต้องเป็นจำนวนตั้งแต่ศูนย์")
            alive_count=None
            if alive:
                try:
                    alive_count=int(alive)
                    if alive_count<0 or alive_count>metrics(p["data"])["count"]: raise ValueError
                except ValueError:
                    errors.append("จำนวนต้นรอดต้องเป็นจำนวนเต็มและไม่เกินจำนวนต้นที่วางแผน")
            if not (height or diameter or alive):
                errors.append("กรอกอย่างน้อยหนึ่งค่า: ความสูง เส้นผ่านศูนย์กลาง หรือจำนวนต้นรอด")
            if condition not in ("","healthy","watch","issue"):
                errors.append("เลือกสถานะต้นไม้ที่ถูกต้อง")
            if not errors:
                with closing(conn()) as db:
                    db.execute(
                        "INSERT INTO tree_progress(project_id,measured_at,height_m,diameter_cm,alive_count,condition,notes,created_at) "
                        "VALUES (?,?,?,?,?,?,?,datetime('now'))",
                        (pid,measured_at,values.get("height_m"),values.get("diameter_cm"),alive_count,condition,notes))
                    db.commit()
                record_activity(session.get("user_id"),"tree_progress_added",
                                {"project_id":pid,"measured_at":measured_at})
                flash("บันทึกข้อมูลการตรวจสอบต้นไม้แล้ว");return redirect(url_for("tree_progress",pid=pid))
        with closing(conn()) as db:
            progress=db.execute(
                "SELECT * FROM tree_progress WHERE project_id=? ORDER BY measured_at DESC,id DESC",(pid,)
            ).fetchall()
        return render_template("tree_progress.html",pid=pid,p=p,d=p["data"],m=metrics(p["data"]),
                               progress=[dict(row) for row in progress],errors=errors)
    @app.get("/project/<int:pid>/simulation")
    def simulation(pid):
        p=ready(pid)
        if not p: return redirect(url_for("dashboard",pid=pid))
        return render_template("simulation.html",pid=pid,d=p["data"],m=metrics(p["data"]),frames=[growth(p["data"],y) for y in range(6)],model=model_info(p["data"]),chave_url=CHAVE_URL,ipcc_url=IPCC_URL,tver_guideline_url=TVER_GUIDELINE_URL,tver_issuance_url=TVER_ISSUANCE_URL)
    @app.get("/project/<int:pid>/checklist")
    def tasks(pid):
        p=ready(pid)
        if not p: flash("กรุณาทำโหมดสร้างโครงการให้ครบก่อนใช้งาน Checklist");return redirect(url_for("wizard",pid=pid,step=load(pid)["reached"]))
        ts=visible_checklist(p["data"],progress_base=p["completed_at"])
        due=[t for t in ts if t["due"]<=date.today().isoformat() and p["updates"].get(t["id"],{}).get("status")!="done"]
        return render_template("checklist.html",pid=pid,d=p["data"],tasks=ts,updates=p["updates"],due=due)
    @app.post("/project/<int:pid>/task/<key>")
    def update_task(pid,key):
        p=ready(pid)
        if not p: abort(403)
        if key not in {t["id"] for t in checklist(p["data"])}: abort(404)
        status=request.form.get("status")
        if status not in ("pending","done","issue"): abort(400)
        updates=p["updates"]; updates[key]={"status":status,"note":request.form.get("note","")[:2000],"updated":date.today().isoformat()}
        if key.startswith("week") or key.startswith("progress"):
            import math
            for field in ("height_m","diameter_cm"):
                raw=request.form.get(field,"").strip()
                try:
                    if raw and (not math.isfinite(float(raw)) or float(raw)<0): raise ValueError
                    if not raw and status=="done": raise ValueError
                except ValueError:
                    flash("กรอกความสูงและเส้นผ่านศูนย์กลางเป็นจำนวนตั้งแต่ศูนย์ก่อนบันทึกว่าเสร็จแล้ว")
                    return redirect(url_for("tasks",pid=pid))
                updates[key][field]=raw[:64]
            if key.startswith("progress"):
                alive=request.form.get("alive_count","").strip()
                try:
                    if alive:
                        count=int(alive)
                        if count<0 or count>metrics(p["data"])["count"]: raise ValueError
                    if not alive and status=="done": raise ValueError
                except ValueError:
                    flash("กรอกจำนวนต้นรอดเป็นจำนวนเต็มที่ไม่เกินจำนวนต้นตามแผนก่อนบันทึกว่าเสร็จแล้ว")
                    return redirect(url_for("tasks",pid=pid))
                updates[key]["alive_count"]=alive
        with closing(conn()) as db:
            db.execute("UPDATE projects SET updates=? WHERE id=?",(json.dumps(updates,ensure_ascii=False),pid));db.commit()
        record_activity(session.get("user_id"),"task_updated",{"project_id":pid,"task":key,"status":status})
        flash("บันทึกสถานะเรียบร้อย");return redirect(url_for("tasks",pid=pid))
    @app.get("/project/<int:pid>/export")
    def export(pid):
        p=ready(pid)
        if not p: abort(403)
        # Export project inputs + calculations; no file content or internal storage paths.
        d=dict(p["data"])
        d["files"]={k:{"name":v["name"],"demo":v.get("demo",False)} for k,v in d.get("files",{}).items()}
        with closing(conn()) as db:
            progress=db.execute(
                "SELECT measured_at,height_m,diameter_cm,alive_count,condition,notes,created_at "
                "FROM tree_progress WHERE project_id=? ORDER BY measured_at DESC,id DESC",(pid,)
            ).fetchall()
        return jsonify({"project":d,"metrics":metrics(d),"checklist":checklist(d),"updates":p["updates"],
                        "tree_progress":[dict(row) for row in progress],
                        "growth_model":model_info(d) or {"type":"manual","source":d.get("growth_source")},
                        "simulation":[growth(d,y) for y in range(6)]})
    @app.errorhandler(413)
    def large(_): return render_template("error.html",message="ไฟล์รวมใหญ่เกิน 30 MB กรุณาเลือกไฟล์ขนาดเล็กกว่า"),413
    if app.config["START_NOTIFICATION_WORKER"]: start_notification_worker()
    return app

if __name__=="__main__":
    from werkzeug.serving import make_server
    import sys
    app=create_app({"START_NOTIFICATION_WORKER":True})
    # Bind first, then open the browser, so an occupied port never opens another service.
    try:
        server=make_server("127.0.0.1",5000,app,threaded=True)
    except SystemExit:
        server=make_server("127.0.0.1",0,app,threaded=True)
    url=f"http://127.0.0.1:{server.server_port}/"
    print(f"Planet Trees is running at {url}",flush=True)
    print("Close this console or press Ctrl+C to stop.",flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.3,lambda:webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
