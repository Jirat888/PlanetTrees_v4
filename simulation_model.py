"""Transparent, source-linked planning scenarios; not verified carbon credits."""
import json
from pathlib import Path
MODELS = json.loads(Path(__file__).with_name("species_models.json").read_text(encoding="utf-8"))
CHAVE_URL = "https://doi.org/10.1111/gcb.12629"
IPCC_URL = "https://www.ipcc-nggip.iges.or.jp/public/2006gl/"
TVER_GUIDELINE_URL = "https://tver.tgo.or.th/images/2026/Guideline_for_Standard_T-VER_V.7.0.pdf"
TVER_ISSUANCE_URL = "https://tver.tgo.or.th/standard-tver/project-development/issuance"
CARBON_FRACTION = 0.47

def model_info(d):
    model=MODELS.get(d.get("tree"))
    research=(d.get("growth_mode") or "research")=="research" and model is not None
    return model if research else None

def planting_density(d, count, num):
    area=num(d.get("rai"))*1600*num(d.get("usable"),85)/100
    if d.get("count_mode")=="estimate":
        product=num(d.get("spacing"))*num(d.get("row_spacing") or d.get("spacing"))
        return 10000/product if product>0 else 0
    return 10000*count/area if area>0 else 0

def interpolate(x, points):
    for (a,u),(b,v) in zip(points,points[1:]):
        if a<=x<=b: return u+(v-u)*(x-a)/(b-a)
    return None

def _project_stock(d, year, count, num):
    model=model_info(d)
    year=int(max(0,min(5,num(year))))
    survival=max(0,min(100,num(d.get("survival"),90)))/100
    alive=round(count*(1-(1-survival)*year/5))
    h0=num(d.get("height0"),0.5)
    density_model=model and "density_growth" in model
    biomass=None
    if density_model:
        density=planting_density(d,count,num)
        if year==0:
            h,diameter=h0,0
        else:
            points=sorted((float(k), values[year-1]) for k,values in model["density_growth"].items())
            h=interpolate(density,[(k,v[0]) for k,v in points])
            diameter=interpolate(density,[(k,v[1]) for k,v in points])
            if h is None: h,diameter=0,0
        label="ข้อมูลรายปีจากทดลอง / เทียบระหว่างความหนาแน่น" if year else "ค่าตั้งต้นจากผู้ใช้"
        if year>=2 and 625<=density<=2500:
            biomass=interpolate(year,[(int(y),1/(a*density+b)) for y,(a,b) in model["agb_density"].items()])
    elif model:
        age, anchor_h, anchor_d=model["anchor"]
        # Linear interpolation from user seedling H and DBH=0 (not measured).
        h=h0+(anchor_h-h0)*year/age
        diameter=anchor_d*year/age
        label="ค่าจุดอ้างอิงวิจัย" if year==age else "ประมาณระหว่างจุดอ้างอิงและค่าเริ่มต้น"
    else:
        h=h0+year*num(d.get("height_rate"),0)
        diameter=num(d.get("dbh0"),0)+year*num(d.get("dbh_rate"),0)
        label="สมมติฐานจากผู้ใช้"
    dbh=diameter if h>=1.3 else None
    reason="ต้นไม้ยังสูงไม่ถึง 1.3 ม. หรือไม่มี DBH"
    if density_model:
        reason="ไม่มีสมการ C-D สำหรับปี 0–1 หรือความหนาแน่นอยู่นอกช่วง"
    elif dbh is not None:
        if model:
            if model["min_dbh"]<=dbh<=model["max_dbh"] and model["min_height"]<=h<=model["max_height"]:
                biomass=model["a"]*(dbh**2*h)**model["b"]
            else: reason="ขนาดอยู่นอกช่วงประมาณมวลชีวภาพของต้นแบบ"
        else:
            rho=num(d.get("wood_density"))
            if 0.1<=rho<=1.5 and 5<=dbh<=212 and h>=1.3 and not any(x in d.get("tree","") for x in ("ไผ่","ปาล์ม")):
                biomass=0.0673*(rho*dbh**2*h)**0.976
            else: reason="ต้องมี DBH 5–212 ซม. และความหนาแน่นเนื้อไม้ที่อ้างอิงได้ (ไม้ยืนต้นเขตร้อน)"
    carbon=None if biomass is None else biomass*CARBON_FRACTION
    return {"year":year,"height":round(h,2),"dbh":None if dbh is None else round(dbh,2),
            "alive":alive,"agb_kg":None if biomass is None else round(biomass,3),
            "carbon_kg":None if carbon is None else round(carbon,3),
            "carbon_t":None if carbon is None else round(carbon*alive/1000,3),
            "co2_t":None if carbon is None else round(carbon*alive*44/12/1000,3),
            "co2_kg_tree":None if carbon is None else round(carbon*44/12,3),
            "label":label,"carbon_note":reason if carbon is None else "ประมาณคาร์บอนสะสมในส่วนเหนือพื้นดินของต้นที่รอด"}

def _creditable_for_year(d, year, count, num):
    current=_project_stock(d,year,count,num)
    previous=_project_stock(d,max(0,year-1),count,num) if year else current
    baseline=max(0,num(d.get("baseline_co2e_t")))
    project_stock=current["co2_t"]
    previous_stock=previous["co2_t"]
    gross=0 if project_stock is None or previous_stock is None else max(0,
        max(0,project_stock-baseline)-max(0,previous_stock-baseline))
    leakage=gross*max(0,min(100,num(d.get("leakage_pct"))))/100
    emissions=max(0,num(d.get("project_emissions_t")))
    net=max(0,gross-leakage-emissions)
    uncertainty=net*max(0,min(100,num(d.get("uncertainty_pct"))))/100
    return {"annual_removal_co2e_t":round(gross,3),"leakage_co2e_t":round(leakage,3),
            "project_emissions_t":round(emissions,3),"uncertainty_co2e_t":round(uncertainty,3),
            "creditable_co2e_t":round(max(0,net-uncertainty),3)}

def frame(d, year, count, num):
    year=int(max(0,min(5,num(year))))
    current=_project_stock(d,year,count,num)
    credit=_creditable_for_year(d,year,count,num)
    cumulative=sum(_creditable_for_year(d,y,count,num)["creditable_co2e_t"] for y in range(1,year+1))
    current.update({
        "baseline_co2e_t":max(0,num(d.get("baseline_co2e_t"))),
        **credit,
        "cumulative_creditable_t":round(cumulative,3),
    })
    return current
