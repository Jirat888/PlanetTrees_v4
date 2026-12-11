"""Run from project root: python -m unittest discover -s tests -v"""
import io, sqlite3, tempfile, unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from app import create_app, FIELDS, send_gmail, project_age
from logic import demo, validate, metrics, growth, checklist, visible_checklist, TREES, SPECIES_DATABASE
from learning import QUIZ, score, EXAMPLES, DOCUMENTS
class FlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name)
        self.app=create_app({"TESTING":True,"DATABASE":str(root/"test.sqlite"),"UPLOAD_FOLDER":str(root/"uploads"),"ADMIN_USERNAME":"admin"})
        self.client=self.app.test_client()
        self.client.get("/")
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
    def tearDown(self):self.tmp.cleanup()
    def post(self,path,data):
        return self.client.post(path,data={"csrf":self.csrf,**data},follow_redirects=False)
    def ensure_account(self):
        with self.client.session_transaction() as s:
            if s.get("user_id"): return
        res=self.post("/register",{"username":"testuser","display_name":"Test User","email":"test@example.com","password":"secret123"})
        self.assertEqual(res.status_code,302)
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
    def make(self, sample=True):
        self.ensure_account()
        res=self.post("/new",{"demo":"yes"} if sample else {})
        self.assertEqual(res.status_code,302)
        return int(res.location.split("/")[2])
    def complete(self):
        pid=self.make();d=demo()
        for step in range(1,7):
            path=f"/project/{pid}/step/{step}"
            self.assertEqual(self.client.get(path).status_code,200)
            res=self.post(path,{k:d.get(k,"") for k in FIELDS[step].split()})
            self.assertEqual(res.status_code,302,res.get_data(as_text=True)[:1500])
        return pid
    def test_full_demo(self):
        pid=self.complete()
        for suffix in ["","/simulation","/checklist","/export"]:
            self.assertEqual(self.client.get(f"/project/{pid}"+suffix).status_code,200)
        j=self.client.get(f"/project/{pid}/export").json
        self.assertEqual(j["metrics"]["count"],850)
        self.assertEqual(j["metrics"]["cost"],352053.2)
        self.assertEqual(self.post(f"/project/{pid}/task/doc",{"status":"done","note":"ตรวจแล้ว"}).status_code,302)
        self.assertEqual(self.client.get(f"/project/{pid}/export").json["updates"]["doc"]["status"],"done")
    def test_dashboard_links_to_tver_application_forms(self):
        pid=self.complete()
        html=self.client.get(f"/project/{pid}").get_data(as_text=True)
        self.assertIn("ใบขอยื่นเปิดโครงการ T-VER",html)
        self.assertIn("https://tver.tgo.or.th/database/public-form/standard-form?lang=th",html)
    def test_simulation_has_data_verification_note(self):
        pid=self.complete()
        html=self.client.get(f"/project/{pid}/simulation").get_data(as_text=True)
        self.assertIn("ก่อนนำผลการ Simulation ไปใช้หรือใส่ในเอกสาร",html)
        self.assertIn("เปรียบเทียบกับข้อมูลจากแหล่งอื่น",html)
    def test_project_creation_requires_account(self):
        res=self.post("/new",{})
        self.assertEqual(res.status_code,302)
        self.assertTrue(res.location.endswith("/login"))
        self.assertIn("กรุณาสมัครสมาชิก",self.client.get(res.location).get_data(as_text=True))
    def test_admin_accounts_page(self):
        admin=self.app.test_client()
        admin.get("/")
        with admin.session_transaction() as s:csrf=s["csrf"]
        admin.post("/register",data={"csrf":csrf,"username":"admin","display_name":"Admin","email":"admin@example.com","password":"secret123"})
        with admin.session_transaction() as s:csrf=s["csrf"]
        created=admin.post("/new",data={"csrf":csrf,"demo":"yes"})
        pid=int(created.location.split("/")[2])
        d=demo()
        for step in range(1,7):
            admin.post(f"/project/{pid}/step/{step}",
                       data={"csrf":csrf,**{k:d.get(k,"") for k in FIELDS[step].split()}})
        response=admin.get("/admin/accounts")
        self.assertEqual(response.status_code,200)
        self.assertIn("admin",response.get_data(as_text=True))
        self.assertIn("อายุโครงการล่าสุด",response.get_data(as_text=True))
        self.assertIn("วันนี้",response.get_data(as_text=True))
        self.assertNotIn("password_hash",response.get_data(as_text=True))
        other=self.app.test_client()
        other.get("/")
        with other.session_transaction() as s:csrf=s["csrf"]
        other.post("/register",data={"csrf":csrf,"username":"member","display_name":"Member","email":"member@example.com","password":"secret123"})
        self.assertEqual(other.get("/admin/accounts").status_code,403)
    def test_admin_sends_selected_reminder(self):
        admin=self.app.test_client()
        admin.get("/")
        with admin.session_transaction() as s:csrf=s["csrf"]
        admin.post("/register",data={"csrf":csrf,"username":"admin","display_name":"Admin","email":"admin@example.com","password":"secret123"})
        member=self.app.test_client()
        member.get("/")
        with member.session_transaction() as s:csrf=s["csrf"]
        member.post("/register",data={"csrf":csrf,"username":"member","display_name":"Member","email":"member@example.com","password":"secret123"})
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            member_id=db.execute("SELECT id FROM users WHERE username='member'").fetchone()[0]
        with admin.session_transaction() as s:csrf=s["csrf"]
        with patch("app.send_gmail") as send:
            with patch("app.threading.Thread") as thread:
                admin.application.config["SITE_URL"]="https://planet-trees-v4.onrender.com"
                response=admin.post("/admin/accounts/send-reminder",data={"csrf":csrf,"recipient_ids":str(member_id)})
                self.assertEqual(response.status_code,302)
                thread.assert_called_once()
                thread.return_value.start.assert_called_once()
                target=thread.call_args.kwargs["target"]
                target(*thread.call_args.kwargs["args"])
                send.assert_called_once()
                self.assertEqual(send.call_args.args[0],"member@example.com")
                self.assertIn("https://planet-trees-v4.onrender.com/account",send.call_args.args[2])
        html=admin.get("/admin/accounts").get_data(as_text=True)
        self.assertIn("ส่งแจ้งเตือนสำเร็จ / ล้มเหลว",html)
    def test_admin_deletes_account_and_related_data(self):
        admin=self.app.test_client()
        admin.get("/")
        with admin.session_transaction() as s:csrf=s["csrf"]
        admin.post("/register",data={"csrf":csrf,"username":"admin","display_name":"Admin","email":"admin@example.com","password":"secret123"})
        member=self.app.test_client()
        member.get("/")
        with member.session_transaction() as s:csrf=s["csrf"]
        member.post("/register",data={"csrf":csrf,"username":"member","display_name":"Member","email":"member@example.com","password":"secret123"})
        with member.session_transaction() as s:csrf=s["csrf"]
        pid=member.post("/new",data={"csrf":csrf,"demo":"yes"}).location.split("/")[2]
        self.assertIn("ลบ Account",admin.get("/admin/accounts").get_data(as_text=True))
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            member_id=db.execute("SELECT id FROM users WHERE username='member'").fetchone()[0]
            db.execute("INSERT INTO tree_progress(project_id,measured_at,height_m,diameter_cm,alive_count,condition,notes,created_at) VALUES (?,datetime('now'),'1','2',10,'good','','now')",(pid,))
            db.execute("INSERT INTO project_notifications(project_id,period_key,sent_at) VALUES (?,'month-3','now')",(pid,))
            db.commit()
        with admin.session_transaction() as s:csrf=s["csrf"]
        response=admin.post("/admin/accounts/delete",data={"csrf":csrf,"user_id":str(member_id)})
        self.assertEqual(response.status_code,302)
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM users WHERE id=?",(member_id,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM projects WHERE owner_id=?",(member_id,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM account_activity WHERE user_id=?",(member_id,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM tree_progress WHERE project_id=?",(pid,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM project_notifications WHERE project_id=?",(pid,)).fetchone())
            self.assertIsNotNone(db.execute("SELECT 1 FROM users WHERE username='admin'").fetchone())
        response=admin.post("/admin/accounts/delete",data={"csrf":csrf,"user_id":str(member_id)})
        self.assertEqual(response.status_code,302)
        self.assertIn("ไม่พบ Account",admin.get("/admin/accounts").get_data(as_text=True))
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            admin_id=db.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
        response=admin.post("/admin/accounts/delete",data={"csrf":csrf,"user_id":str(admin_id)})
        self.assertEqual(response.status_code,302)
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM users WHERE id=?",(admin_id,)).fetchone())
    def test_quiz_hints_do_not_reveal_answers(self):
        for quiz in QUIZ:
            hint=quiz["hint"]
            answer=quiz["options"][quiz["correct"]]
            self.assertNotIn(answer,hint)
            self.assertGreater(len(hint),20)
    def test_calculation_guides_render_for_every_step(self):
        pid=self.complete()
        for step in range(1,7):
            html=self.client.get(f"/project/{pid}/step/{step}").get_data(as_text=True)
            self.assertIn("วิธีคำนวณ · สมการ · แหล่งข้อมูล",html)
            self.assertIn("calculation-guide",html)
    def test_checklist_releases_three_month_tasks_progressively(self):
        d=demo()
        start=date.fromisoformat(d["start_date"])
        before=visible_checklist(d,start+timedelta(days=89))
        after=visible_checklist(d,start+timedelta(days=90))
        self.assertFalse(any(t["id"]=="progress1" for t in before))
        self.assertTrue(any(t["id"]=="progress1" for t in after))
        self.assertFalse(any(t["id"]=="progress2" for t in after))
        self.assertEqual(len([t for t in checklist(d) if t["id"].startswith("progress")]),20)
        completion=start+timedelta(days=30)
        self.assertFalse(any(t["id"]=="progress1" for t in visible_checklist(d,completion+timedelta(days=89),completion)))
        self.assertTrue(any(t["id"]=="progress1" for t in visible_checklist(d,completion+timedelta(days=90),completion)))
    def test_progress_task_updates_alive_count(self):
        pid=self.complete()
        with self.client.session_transaction() as s:self.csrf=s["csrf"]
        res=self.post(f"/project/{pid}/task/progress1",
                      {"status":"done","height_m":"1.5","diameter_cm":"2.4","alive_count":"800","note":"ตรวจรอบ 3 เดือน"})
        self.assertEqual(res.status_code,302)
        update=self.client.get(f"/project/{pid}/export").json["updates"]["progress1"]
        self.assertEqual(update["alive_count"],"800")
    def test_project_age_is_calendar_accurate(self):
        age=project_age("2025-12-31T12:00:00",date(2026,3,1))
        self.assertEqual((age["years"],age["months"],age["days"],age["total_days"]), (0,2,1,60))
        self.assertEqual(project_age("2025-12-31T12:00:00",date(2026,12,31))["label"],"1 ปี")
        self.assertEqual(project_age("2026-12-10T12:00:00",date(2026,12,10))["label"],"วันนี้")
        self.assertEqual(project_age("2026-12-10T12:00:00",date(2026,12,10))["timeline_label"],"ปีที่ 1 · เดือนที่ 1")
        self.assertEqual(project_age("2026-12-10T12:00:00",date(2027,1,10))["timeline_label"],"ปีที่ 1 · เดือนที่ 2")
        self.assertEqual(project_age("2026-12-10T12:00:00",date(2031,12,10))["timeline_label"],"ครบ 5 ปี")
    def test_projects_are_private_to_each_account(self):
        pid=self.make()
        project_name="สวนป่าตัวอย่าง (ข้อมูลสมมติ)"
        self.assertIn(project_name,self.client.get("/").get_data(as_text=True))
        other=self.app.test_client()
        other.get("/")
        with other.session_transaction() as s:csrf=s["csrf"]
        res=other.post("/register",data={"csrf":csrf,"username":"bob","display_name":"Bob","email":"bob@example.com","password":"secret123"})
        self.assertEqual(res.status_code,302)
        self.assertNotIn(project_name,other.get("/").get_data(as_text=True))
        self.assertEqual(other.get(f"/project/{pid}").status_code,403)
        owner_response=self.client.get(f"/project/{pid}")
        self.assertEqual(owner_response.status_code,302)
        self.assertTrue(owner_response.location.endswith("/step/1"))
    def test_gate_and_revise(self):
        pid=self.make(False)
        self.assertEqual(self.client.get(f"/project/{pid}/checklist").status_code,302)
        r=self.post(f"/project/{pid}/step/1",{"name":"Test","role":"other","permission":"no"})
        self.assertEqual(r.status_code,200)
        self.assertIn("ยังไม่มีสิทธิ",r.get_data(as_text=True))
        self.assertTrue(self.client.get(f"/project/{pid}/step/4").location.endswith("/step/1"))
        pid=self.complete()
        self.post(f"/project/{pid}/step/1",{"name":"Test","role":"other","permission":"no"})
        self.assertEqual(self.client.get(f"/project/{pid}/simulation").status_code,302)
    def test_real_upload(self):
        pid=self.make(False);d=demo()
        for step in (1,2,3):
            self.assertEqual(self.post(f"/project/{pid}/step/{step}",{k:d.get(k,"") for k in FIELDS[step].split()}).status_code,302)
        fields={k:d.get(k,"") for k in FIELDS[4].split()}
        # deed is both an ordinary input and a file; MultiDict carries both values.
        from werkzeug.datastructures import MultiDict
        payload=MultiDict([("csrf",self.csrf),*fields.items(),*[(k,(io.BytesIO(b"%PDF-1.4 test"),k+".pdf")) for k in ("aerial","deed","history")]])
        res=self.client.post(f"/project/{pid}/step/4",data=payload,content_type="multipart/form-data")
        self.assertEqual(res.status_code,302)
        self.assertEqual(len(list((Path(self.tmp.name)/"uploads").iterdir())),3)
    def test_account_registration_login_and_activity(self):
        r=self.post("/register",{"username":"alice","display_name":"Alice","email":"alice@gmail.com","password":"secret123"})
        self.assertEqual(r.status_code,302)
        with self.client.session_transaction() as s:
            uid=s["user_id"];self.csrf=s["csrf"]
        self.assertEqual(self.client.get("/account").status_code,200)
        self.assertIn("Alice",self.client.get("/account").get_data(as_text=True))
        self.assertIn("alice@gmail.com",self.client.get("/account").get_data(as_text=True))
        with patch("app.send_gmail") as send:
            self.assertEqual(self.post("/account/test-email",{}).status_code,302)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0],"alice@gmail.com")
        pid=self.make(False)
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            self.assertEqual(db.execute("SELECT owner_id FROM projects WHERE id=?",(pid,)).fetchone()[0],uid)
        account=self.client.get("/account").get_data(as_text=True)
        self.assertIn("สร้างโครงการ",account)
        self.assertIn("โครงการที่ยังไม่ตั้งชื่อ",account)
        self.assertEqual(self.post("/logout",{}).status_code,302)
        with self.client.session_transaction() as s:
            self.assertNotIn("user_id",s);self.csrf=s["csrf"]
        self.assertEqual(self.post("/login",{"username":"alice","password":"secret123"}).status_code,302)
        with self.client.session_transaction() as s:
            self.assertEqual(s["user_id"],uid);self.csrf=s["csrf"]
        self.assertEqual(self.client.get("/account").status_code,200)
        self.assertEqual(self.post("/login",{"username":"alice","password":"wrong"}).status_code,200)
    def test_gmail_sender(self):
        config={"GMAIL_ADDRESS":"sender@gmail.com","GMAIL_APP_PASSWORD":"app-password",
                "MAIL_SERVER":"smtp.gmail.com","MAIL_PORT":587,"MAIL_USE_TLS":True}
        with patch("app.smtplib.SMTP") as smtp:
            server=smtp.return_value.__enter__.return_value
            send_gmail("user@gmail.com","Test","Hello",config)
            server.starttls.assert_called_once()
            server.login.assert_called_once_with("sender@gmail.com","app-password")
            server.send_message.assert_called_once()
            message=server.send_message.call_args.args[0]
            self.assertEqual(message["To"],"user@gmail.com")
            self.assertEqual(message["Subject"],"Test")
    def test_resend_sender(self):
        config={"RESEND_API_KEY":"re_test","RESEND_FROM":"Planet Trees <onboarding@resend.dev>"}
        with patch("app.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status=200
            send_gmail("user@gmail.com","Test","Hello",config)
            request=urlopen.call_args.args[0]
            self.assertEqual(request.full_url,"https://api.resend.com/emails")
            self.assertEqual(request.get_header("Authorization"),"Bearer re_test")
            self.assertEqual(request.get_header("User-agent"),"PlanetTrees/1.0")
            payload=__import__("json").loads(request.data)
            self.assertEqual(payload["to"],["user@gmail.com"])
    def test_sendgrid_sender(self):
        config={"SENDGRID_API_KEY":"SG_test","SENDGRID_FROM":"zen77.jirat@gmail.com"}
        with patch("app.urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status=202
            send_gmail("user@gmail.com","Test","Hello",config)
            request=urlopen.call_args.args[0]
            self.assertEqual(request.full_url,"https://api.sendgrid.com/v3/mail/send")
            self.assertEqual(request.get_header("Authorization"),"Bearer SG_test")
            payload=__import__("json").loads(request.data)
            self.assertEqual(payload["personalizations"][0]["to"][0]["email"],"user@gmail.com")
    def test_email_links_use_configured_site_url(self):
        app=create_app({"TESTING":True,"DATABASE":str(Path(self.tmp.name)/"site-url.sqlite"),
                        "UPLOAD_FOLDER":str(Path(self.tmp.name)/"site-url-uploads"),
                        "SITE_URL":"https://planet-trees-v4.onrender.com"})
        self.assertEqual(app.config["SITE_URL"],"https://planet-trees-v4.onrender.com")
    def test_gmail_falls_back_to_ssl_port_465(self):
        config={"GMAIL_ADDRESS":"sender@gmail.com","GMAIL_APP_PASSWORD":"app-password",
                "MAIL_SERVER":"smtp.gmail.com","MAIL_PORT":587,"MAIL_USE_TLS":True}
        with patch("app.smtplib.SMTP") as smtp, patch("app.smtplib.SMTP_SSL") as smtp_ssl:
            smtp.return_value.__enter__.return_value.starttls.side_effect=__import__("smtplib").SMTPServerDisconnected(
                "Connection unexpectedly closed")
            send_gmail("user@gmail.com","Test","Hello",config)
            smtp_ssl.assert_called_once_with("smtp.gmail.com",465,timeout=15)
            ssl_server=smtp_ssl.return_value.__enter__.return_value
            ssl_server.starttls.assert_not_called()
            ssl_server.login.assert_called_once_with("sender@gmail.com","app-password")
            ssl_server.send_message.assert_called_once()
    def test_gmail_falls_back_when_starttls_not_supported(self):
        config={"GMAIL_ADDRESS":"sender@gmail.com","GMAIL_APP_PASSWORD":"app-password",
                "MAIL_SERVER":"smtp.gmail.com","MAIL_PORT":587,"MAIL_USE_TLS":True}
        with patch("app.smtplib.SMTP") as smtp, patch("app.smtplib.SMTP_SSL") as smtp_ssl:
            smtp.return_value.__enter__.return_value.starttls.side_effect=__import__("smtplib").SMTPNotSupportedError(
                "STARTTLS extension not supported by server")
            send_gmail("user@gmail.com","Test","Hello",config)
            smtp_ssl.assert_called_once_with("smtp.gmail.com",465,timeout=15)
            ssl_server=smtp_ssl.return_value.__enter__.return_value
            ssl_server.starttls.assert_not_called()
            ssl_server.login.assert_called_once_with(
                "sender@gmail.com","app-password")
    def test_tree_progress_and_3_month_notification(self):
        self.post("/register",{"username":"alice","display_name":"Alice","email":"alice@gmail.com","password":"secret123"})
        with self.client.session_transaction() as s:
            self.csrf=s["csrf"]
        pid=self.complete()
        self.assertEqual(self.post(f"/project/{pid}/tree-progress",
                                   {"measured_at":date.today().isoformat(),"height_m":"1.5",
                                    "diameter_cm":"2.4","alive_count":"800","condition":"healthy",
                                    "notes":"ต้นไม้เติบโตดี"}).status_code,302)
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            row=db.execute("SELECT height_m,diameter_cm,alive_count,notes FROM tree_progress WHERE project_id=?",(pid,)).fetchone()
            self.assertEqual(row,("1.5","2.4",800,"ต้นไม้เติบโตดี"))
            old_completion=(date.today()-timedelta(days=180)).isoformat()
            db.execute("UPDATE projects SET completed_at=? WHERE id=?",(old_completion,pid))
            db.commit()
        with patch("app.send_gmail") as send:
            process=self.app.extensions["process_due_notifications"]
            self.assertEqual(process(),2)
            self.assertEqual(process(),0)
            self.assertEqual(send.call_count,2)
            body=send.call_args.args[2]
            self.assertIn("ตอนนี้การปลูกของคุณเป็นยังไงบ้าง ถึงเวลาตรวจสอบต้นไม้และทำการวัดค่าใหม่เพื่ออัพเดทข้อมูลได้แล้ว",body)
            self.assertIn(f"/project/{pid}/tree-progress",body)
        with closing(sqlite3.connect(Path(self.tmp.name)/"test.sqlite")) as db:
            periods=[row[0] for row in db.execute(
                "SELECT period_key FROM project_notifications WHERE project_id=? ORDER BY period_key",(pid,)
            ).fetchall()]
            self.assertEqual(periods,["3-month-1","3-month-2"])
    def test_interactive_learning(self):
        pid=self.make();d=demo()
        self.assertEqual(self.post(f"/project/{pid}/step/1",{k:d.get(k,"") for k in FIELDS[1].split()}).status_code,302)
        path=f"/project/{pid}/step/2"
        html=self.client.get(path).get_data(as_text=True)
        self.assertIn("ดูคำใบ้",html)
        self.assertNotIn("เรียงลำดับทั้ง 8",html)
        self.assertNotIn("Flowchart",html)
        self.assertEqual(html.count('data-quiz-index='),len(QUIZ))
        self.assertNotIn('value="1" checked',html)
        fields={k:d.get(k,"") for k in FIELDS[2].split()}
        wrong=fields|{"learn_q0":"0"}
        r=self.post(path,wrong)
        self.assertEqual(r.status_code,200)
        self.assertIn("ยังไม่ถูก",r.get_data(as_text=True))
        self.assertEqual(score(wrong),len(QUIZ)-1)
        self.assertEqual(self.post(path,fields).status_code,302)
        self.assertEqual(self.post(f"/project/{pid}/step/3",{k:d.get(k,"") for k in FIELDS[3].split()}).status_code,302)
        html=self.client.get(f"/project/{pid}/step/4").get_data(as_text=True)
        for example in EXAMPLES.values(): self.assertIn(example,html)
        for doc in DOCUMENTS.values():
            for item in doc["items"]: self.assertIn(item,html)
        self.assertEqual(html.count("สิ่งที่ควรมีในเอกสาร"),3)
        self.assertNotIn("Flowchart",html)

    def test_rules(self):
        d=demo()
        self.assertEqual(len(TREES),58)
        self.assertEqual(len(SPECIES_DATABASE),58)
        self.assertEqual(growth(d,5)["height"],11.6)
        self.assertEqual(growth(d,5)["alive"],765)
        self.assertIsNone(growth(d,0)["dbh"])
        self.assertIsNone(growth(d,1)["co2_t"])
        self.assertAlmostEqual(growth(d,5)["co2_t"],0.045*(10.2**2*11.6)**.913*.47*44/12*765/1000,places=3)
        self.assertEqual(metrics(d|{"spacing":"2","row_spacing":"4"})["count"],1700)
        self.assertNotEqual(growth(d|{"tree":"พะยูง"},5)["height"],growth(d,5)["height"])
        self.assertTrue(validate(5,d|{"tree":"แดง"}))
        pradu=d|{"tree":"ประดู่ป่า"}
        self.assertEqual(growth(pradu,5)["dbh"],2.90)
        self.assertEqual(growth(pradu|{"spacing":"2"},5)["dbh"],3.34)
        self.assertGreater(growth(pradu,5)["co2_t"],0)
        self.assertFalse(validate(5,pradu))
        self.assertTrue(validate(5,pradu|{"spacing":"10"}))
        custom=d|{"tree":"แดง","growth_mode":"manual","growth_source":"ตัวอย่าง","wood_density":"0.7","density_source":"ตัวอย่าง"}
        self.assertFalse(validate(5,custom))
        self.assertIsNotNone(growth(custom,5)["co2_t"])
        self.assertIsNone(growth(custom|{"wood_density":""},5)["co2_t"])
        self.assertGreater(growth(d,5)["cumulative_creditable_t"],0)
        self.assertEqual(growth(d|{"project_emissions_t":"999999"},5)["cumulative_creditable_t"],0)
        credit=d|{"baseline_co2e_t":"0","leakage_pct":"10","uncertainty_pct":"5","project_emissions_t":"0"}
        self.assertGreater(growth(credit,5)["cumulative_creditable_t"],0)
        self.assertTrue(any(t["id"]=="risk" for t in checklist(d)))
        self.assertTrue(validate(2,d|{"learn_q0":"0"}))
        self.assertTrue(validate(3,d|{"land":"some","land_ready":"no"}))
        self.assertTrue(validate(5,d|{"plant_type":"garden"}))
        self.assertTrue(validate(6,d|{"budget":"1","fund_ready":"no"}))
if __name__=="__main__":unittest.main()
