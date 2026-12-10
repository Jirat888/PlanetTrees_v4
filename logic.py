"""Project planning and learning rules. No web dependencies."""
from datetime import date, timedelta
import json, math
from simulation_model import MODELS, frame, model_info, planting_density
from pathlib import Path

TREES = json.loads(Path(__file__).with_name("trees.json").read_text(encoding="utf-8"))
SPECIES_DATABASE = json.loads(Path(__file__).with_name("species_database.json").read_text(encoding="utf-8"))
SPECIES_ALIASES={"อินทนิลนา":"อินทนิลน้ำ","ไม้สกุลจำปา":"ไม้สกุลจำปี"}
SPECIES_DATABASE_FOR_UI=dict(SPECIES_DATABASE)
SPECIES_DATABASE_FOR_UI.update({alias:SPECIES_DATABASE[target] for alias,target in SPECIES_ALIASES.items()})
STEPS = ["สิทธิผู้พัฒนา", "ความรู้ Carbon Credit", "ตรวจสอบพื้นที่", "ข้อมูลและหลักฐาน", "แผนการปลูก", "ความพร้อม"]
from learning import QUIZ, score
STAFF = ["การเตรียมข้อมูล","จัดทำเอกสารโครงการ","คำนวณ Carbon Credit","ตรวจสอบพื้นที่","ขึ้นทะเบียนโครงการ","Validation / Verification"]

def species_info(name):
    return SPECIES_DATABASE.get(name) or SPECIES_DATABASE.get(SPECIES_ALIASES.get(name,""))

def num(value, default=0):
    try:
        n = float(value)
        return n if math.isfinite(n) else default
    except (ValueError, TypeError):
        return default

def metrics(d):
    rai = max(0, num(d.get("rai")))
    spacing = num(d.get("spacing"))
    fraction = max(0, min(100, num(d.get("usable"), 85))) / 100
    row_spacing = num(d.get("row_spacing"), spacing) if d.get("row_spacing") else spacing
    capacity = math.floor(rai * 1600 * fraction / (spacing * row_spacing)) if spacing > 0 and row_spacing > 0 else 0
    count = capacity if d.get("count_mode") == "estimate" else max(0, int(num(d.get("count"))))
    species=species_info(d.get("tree")) or {}
    annual_care=num(species.get("annual_care_cost_per_tree"))
    care_years=2
    reserve_pct=10
    database_care=round(count*annual_care*care_years*(1+reserve_pct/100),2)
    additional_care=max(0,num(d.get("care_cost")))
    cost = count * max(0,num(d.get("seed_cost"))) + max(0,num(d.get("prep_cost"))) + database_care + additional_care
    return {"rai":rai, "usable_m2":round(rai*1600*fraction,2), "row_spacing":row_spacing, "capacity":capacity, "count":count,
            "annual_care_cost_per_tree":annual_care,"care_years":care_years,"reserve_pct":reserve_pct,
            "database_care_cost":database_care,"additional_care_cost":additional_care,
            "cost":cost,"gap":max(0,cost-num(d.get("budget")))}

def validate(step, d):
    """Return errors instead of allowing an invalid planning step to finish."""
    errors=[]
    def require(condition, message):
        if not condition: errors.append(message)
    if step == 1:
        require(d.get("name","").strip(), "ระบุชื่อโครงการ")
        require(d.get("role") in ("owner", "other"), "เลือกสถานะผู้พัฒนา")
        if d.get("role") == "other":
            require(d.get("permission") == "yes", "ยังไม่มีสิทธิในการพัฒนา: ต้องได้รับความยินยอมจากเจ้าของพื้นที่")
            require(d.get("permission_type") in ("หนังสืออนุญาตใช้พื้นที่","สัญญาเช่า","หนังสือยินยอมจากเจ้าของ","ข้อตกลงกับเจ้าของพื้นที่"), "ระบุประเภทเอกสาร")
    elif step == 2:
        require(d.get("studied") in ("yes","no"), "ระบุประสบการณ์")
        require(all(d.get(f"learn_q{i}") in [str(j) for j in range(len(q["options"]))] for i,q in enumerate(QUIZ)), "ลองตอบแบบฝึกหัดให้ครบทุกข้อ")
        points=score(d)
        require(points == len(QUIZ), f"เข้าใจแล้ว {points}/{len(QUIZ)} ข้อ — ทบทวนคำอธิบายและลองเลือกใหม่ได้ ไม่จำกัดจำนวนครั้ง")
    elif step == 3:
        require(d.get("land") in ("clear","some","farm","other"), "เลือกลักษณะพื้นที่")
        if d.get("land") != "clear":
            require(d.get("land_ready") == "yes", "พื้นที่ยังไม่พร้อมหรืออยู่นอกขอบเขตต้นแบบ")
    elif step == 4:
        require(0 < num(d.get("rai")) <= 100000, "ระบุขนาดพื้นที่มากกว่า 0 และไม่เกิน 100,000 ไร่")
        require(d.get("location","").strip() and d.get("deed"), "ระบุที่ตั้งและประเภทเอกสารสิทธิ")
        require(d.get("history") and d.get("history_known") == "yes", "ต้องทราบประวัติการใช้พื้นที่ก่อน")
        require(d.get("history_evidence") == "yes", "ต้องเตรียมหลักฐานประวัติพื้นที่")
        require(all(d.get("files",{}).get(k) for k in ("aerial","deed","history")), "เลือกหลักฐานภาพมุมสูง เอกสารสิทธิ และประวัติพื้นที่")
        require(d.get("docs_ready") == "yes", "เตรียมข้อมูลและเอกสารให้ครบถ้วน")
    elif step == 5:
        require(d.get("plant_type") == "economic", "ระบบนี้รองรับเฉพาะไม้เศรษฐกิจ / ไม้ยืนต้น — อยู่นอกขอบเขตของต้นแบบหากเลือกพืชประเภทอื่น")
        require(d.get("tree") in TREES, "เลือกชนิดไม้จาก 58 รายการ")
        require(.5 <= num(d.get("spacing")) <= 30 and .5 <= num(d.get("row_spacing") or d.get("spacing")) <= 30, "ระยะปลูกและระยะระหว่างแถว 0.5–30 เมตร")
        require(0 < num(d.get("usable")) <= 100, "พื้นที่ปลูกใช้ได้ต้องอยู่ระหว่าง 1–100%")
        require(d.get("count_mode") in ("manual","estimate"), "ระบุวิธีกำหนดจำนวนต้นไม้")
        if d.get("count_mode")=="manual":
            require(num(d.get("count")) == int(num(d.get("count"))), "จำนวนต้นต้องเป็นจำนวนเต็ม")
        m=metrics(d)
        require(0<m["count"]<=m["capacity"], f"จำนวนต้นต้องอยู่ในความจุแบบตารางโดยประมาณ ({m['capacity']:,} ต้น)")
        require(d.get("recommend") in ("yes","no") and d.get("pattern") in ("แถวตรง","แถวสลับ","กำหนดเอง"), "ระบุรูปแบบแผนปลูก")
        require(d.get("care","").strip(), "ระบุแนวทางดูแลต้นไม้")
        mode=d.get("growth_mode") or "research"
        require(mode in ("research","manual"), "เลือกแบบจำลอง")
        require(0.1<=num(d.get("height0"))<=1.2, "ความสูงกล้าเริ่มต้น 0.1–1.2 เมตร")
        if mode=="research":
            require(d.get("tree") in MODELS, "ชนิดนี้ยังไม่มีฐานข้อมูลวิจัย กรุณาใช้โหมดกรอกข้อมูลเอง")
            if d.get("tree")=="ประดู่ป่า":
                require(625<=planting_density(d,m["count"],num)<=2500, "แบบประดู่ป่ารองรับความหนาแน่น 625–2,500 ต้น/ha เท่านั้น กรุณาปรับระยะ/จำนวน หรือเลือกกรอกเอง")
        else:
            require(all(d.get(k,"")!="" for k in ("height_rate","dbh0","dbh_rate")), "กรอกค่าเติบโตจากข้อมูลของคุณ")
            require(0<=num(d.get("height_rate"),-1)<=10 and 0<=num(d.get("dbh0"),-1)<=20 and 0<=num(d.get("dbh_rate"),-1)<=10, "ตรวจสอบสมมติฐานการเติบโต")
            require(bool(d.get("growth_source","").strip()), "ระบุที่มาของค่าเติบโตหรือระบุว่าเป็นสมมติฐาน")
            if d.get("wood_density"):
                require(0.1<=num(d.get("wood_density"))<=1.5 and bool(d.get("density_source","").strip()), "ระบุความหนาแน่นเนื้อไม้และที่มา (0.1–1.5 g/cm³)")
        require(0<=num(d.get("survival"),-1)<=100, "อัตรารอดสมมติ 0–100%")
        for k in ("baseline_co2e_t","leakage_pct","uncertainty_pct","project_emissions_t"):
            require(d.get(k,"") != "", "กรอกข้อมูลฐานสำหรับคำนวณ T-VER")
        require(0<=num(d.get("baseline_co2e_t"),-1)<=1e12 and 0<=num(d.get("project_emissions_t"),-1)<=1e12,
                "คาร์บอนฐานและการปล่อยของโครงการต้องไม่ติดลบ")
        require(0<=num(d.get("leakage_pct"),-1)<=100 and 0<=num(d.get("uncertainty_pct"),-1)<=100,
                "การรั่วไหลและความไม่แน่นอนต้องอยู่ระหว่าง 0–100%")
    elif step == 6:
        for k in ("seed_cost","prep_cost","care_cost","budget"):
            require(d.get(k,"") != "" and 0<=num(d.get(k),-1)<=1e12, "กรอกต้นทุนและงบประมาณไม่ติดลบ")
        require(d.get("fund_ready") in ("yes","no"), "ประเมินความพร้อมด้านงบประมาณ")
        if metrics(d)["gap"]>0 or d.get("fund_ready") == "no":
            require(d.get("fund_plan")=="yes" and d.get("fund_details","").strip(), "งบยังไม่พอ: ต้องมีแผนจัดหาเงินทุน")
        require(d.get("staff_ready") in ("yes","no"), "ประเมินบุคลากร")
        if d.get("staff_ready") == "no":
            require(d.get("staff_gaps") and d.get("staff_plan","").strip(), "ระบุบุคลากรที่ขาดและแผนจัดหา")
        try: date.fromisoformat(d.get("start_date",""))
        except ValueError: errors.append("ระบุวันที่เริ่มโครงการ")
    return list(dict.fromkeys(errors))

def growth(d, year):
    return frame(d, year, metrics(d)["count"], num)

def checklist(d, progress_base=None):
    """Example schedule calculated from project's start date, risk and care details."""
    start=date.fromisoformat(d["start_date"])
    tasks=[]
    def add(key, title, days, note):
        tasks.append({"id":key,"title":title,"due":(start+timedelta(days=days)).isoformat(),"note":note})
    add("doc","ตรวจข้อมูลและเอกสารโครงการ",0,"ตรวจสิทธิ แผนพื้นที่ และหลักฐานประวัติการใช้พื้นที่")
    add("plant","เตรียมพื้นที่และบันทึกการปลูก",0,f"{d.get('tree')} • {metrics(d)['count']:,} ต้น • ระยะ {d.get('spacing')} ม.")
    add("care7","ติดตามสภาพกล้าไม้",7,d.get("care") or "ตรวจความชื้นและสภาพต้นไม้")
    add("survive30","สำรวจอัตราการรอด",30,"บันทึกจำนวนต้นรอดและต้นเสียหาย")
    progress_start=(date.fromisoformat(progress_base[:10]) if isinstance(progress_base,str)
                    else progress_base) if progress_base else start
    for period in range(1,21):
        add(f"progress{period}", f"อัปเดตข้อมูลต้นไม้ รอบที่ {period} (ทุก 3 เดือน)",
            (progress_start+timedelta(days=90*period)-start).days,
            "กรอกความสูง เส้นผ่านศูนย์กลาง จำนวนต้นรอด สถานะต้นไม้ และผลที่พบในรอบนี้")
    if d.get("risk","").strip() and d.get("risk") not in ("ไม่มี","-","ไม่ทราบ"):
        add("risk","ตรวจความเสี่ยงเฉพาะพื้นที่",14,d["risk"])
    if d.get("chemical_use")=="yes":
        add("chem","ทบทวนบันทึกสารเคมี",30,d.get("chemical_detail") or "บันทึกชนิดและความถี่การใช้")
    from calendar import monthrange
    def months_after(n):
        year, month = divmod(start.year * 12 + start.month - 1 + n, 12)
        return start.replace(year=year, month=month+1, day=min(start.day, monthrange(year,month+1)[1]))
    for week in range(1,14):
        if start + timedelta(weeks=week) <= months_after(3):
            add(f"week{week}", f"วัดต้นไม้ สัปดาห์ที่ {week}", week*7, "วัดต้นตัวอย่างเดิม ระบุความสูง (m) และเส้นผ่านศูนย์กลาง (cm)")
    for month in range(5,61,5):
        add(f"disaster{month}", f"สำรวจภัยพิบัติ เดือนที่ {month}", (months_after(month)-start).days, "บันทึกภัยที่พบ พื้นที่เสียหาย และวิธีดูแล หรือระบุว่าไม่พบ")
    for y in range(1,6):
        add(f"review{y}", f"ทบทวนแผนปีที่ {y}", (months_after(12*y)-start).days, "ระบุงานตามแผน งานล่าช้า และแผนแก้ไขสำหรับรอบต่อไป")
        add(f"measure{y}", f"ปีที่ {y}: สำรวจขนาดและจำนวนต้นไม้",365*y,"บันทึกความสูง เส้นผ่านศูนย์กลาง และจำนวนต้นรอดจริง")
    return sorted(tasks,key=lambda t:t["due"])

def visible_checklist(d, today=None, progress_base=None):
    """Release checklist tasks only when their due date has arrived."""
    cutoff=(today or date.today()).isoformat()
    return [task for task in checklist(d,progress_base) if task["due"]<=cutoff]

def demo():
    d={"name":"สวนป่าตัวอย่าง (ข้อมูลสมมติ)","role":"owner","studied":"yes","land":"clear","rai":"10","location":"นครราชสีมา (สมมติ)","deed":"โฉนดที่ดิน","history":"พื้นที่รกร้าง","history_known":"yes","history_evidence":"yes","docs_ready":"yes","soil":"ดินร่วน","drain":"ดี","risk":"ภัยแล้ง","chemical_use":"no","plant_type":"economic","tree":"ไม้สัก","count_mode":"estimate","spacing":"4","row_spacing":"4","growth_mode":"research","usable":"85","recommend":"yes","pattern":"แถวตรง","care":"ตรวจความชื้น รดน้ำตามสภาพพื้นที่ และสำรวจการรอด","height0":"0.5","height_rate":"1.2","dbh0":"0.5","dbh_rate":"1.5","survival":"90","baseline_co2e_t":"0","leakage_pct":"0","uncertainty_pct":"0","project_emissions_t":"0","seed_cost":"35","prep_cost":"18000","care_cost":"25000","budget":"500000","fund_ready":"yes","staff_ready":"yes","start_date":date.today().isoformat(),"files":{k:{"name":f"DEMO-{k}.pdf","demo":True} for k in ("aerial","deed","history")}}
    d.update({f"learn_q{i}":str(q["correct"]) for i,q in enumerate(QUIZ)})
    return d
