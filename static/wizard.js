"use strict";
const form=document.querySelector("#wizard");
const get=k=>form.querySelector('[name="'+k+'"]:checked')?.value || form.querySelector('[name="'+k+'"]:not([type=radio])')?.value || "";
const n=k=>Number(get(k))||0;
const speciesModels=JSON.parse(document.querySelector("#speciesModels")?.textContent||"{}");
const speciesDatabase=JSON.parse(document.querySelector("#speciesDatabase")?.textContent||"{}");
const advice=document.querySelector("#speciesAdvice"), apply=document.querySelector("#applySpecies");
if(apply)apply.addEventListener("click",()=>{
 const tree=get("tree"),m=speciesModels[tree],db=speciesDatabase[tree];if(!m&&!db)return;
 const spacing=m?.spacing||db?.spacing_m;
 for(const [k,v] of Object.entries({spacing,row_spacing:spacing}))if(v!==undefined)form.querySelector('[name="'+k+'"]').value=v;
 if(m){for(const [k,v] of Object.entries({survival:m.survival5}))form.querySelector('[name="'+k+'"]').value=v;form.querySelector('[name="growth_mode"][value="research"]').checked=true;}
 else form.querySelector('[name="growth_mode"][value="manual"]').checked=true;
 render();
});
function render(){
 if(advice){
 const tree=get("tree"),m=speciesModels[tree],db=speciesDatabase[tree];
 advice.textContent=m?m.spacing_note+" • "+m.survival_note:db?`${db.planting_method} • ดิน: ${db.soil} • ${db.caution}`:"ยังไม่มีข้อมูลพันธุ์ไม้สำหรับชนิดนี้";
 apply.disabled=!m&&!db;
 document.querySelector("#growthAdvice").textContent=m?m.source+" — ปีที่ 0–5 ใช้ข้อมูลหรือประมาณระหว่างจุดอ้างอิง ไม่ใช่การวัดพื้นที่จริง":db?"ชนิดนี้ยังไม่มีข้อมูลเติบโตที่ตรวจสอบแล้ว กรุณากรอกค่าการเติบโตและแหล่งอ้างอิง":"กรุณาเลือกชนิดไม้";
 }

 document.querySelectorAll("[data-show]").forEach(el=>{
   const [key,values]=el.dataset.show.split(":");
   el.hidden=!values.split(",").includes(get(key));
 });
 const cap=document.querySelector("#capacity");
 if(cap){
  const s=n("spacing"), r=n("row_spacing"), c=s>0&&r>0?Math.floor(Number(cap.dataset.rai)*1600*n("usable")/100/(s*r)):0;
  cap.textContent="ความจุแบบตารางโดยประมาณ: "+c.toLocaleString("th-TH")+" ต้น (ไม่ใช่คำแนะนำเชิงวิชาการ)";
 }
 const cost=document.querySelector("#cost");
 if(cost){
  const total=Number(cost.dataset.count)*n("seed_cost")+n("prep_cost")+Number(cost.dataset.database_care||0)+n("care_cost");
  const gap=Math.max(0,total-n("budget"));
  cost.textContent="ต้นทุน "+total.toLocaleString("th-TH")+" บาท • ขาดงบ "+gap.toLocaleString("th-TH")+" บาท";
 }
}
form.querySelector('[name="tree"]')?.addEventListener("change",()=>{
 const m=speciesModels[get("tree")];
 if(m||speciesDatabase[get("tree")]){apply.click()}else{form.querySelector('[name="growth_mode"][value="manual"]').checked=true;render()}
});
form.addEventListener("change",render);form.addEventListener("input",render);render();

// Learning mode: feedback on each selection, unlimited practice, server checks on submit.
const quizData=JSON.parse(document.querySelector("#quizData")?.textContent || "[]");
if(quizData.length){
 const cards=[...document.querySelectorAll("[data-quiz-index]")];
 function updateQuiz(){
  let correct=0;
  cards.forEach((card,i)=>{
    const q=quizData[i], selected=card.querySelector("input:checked"), feedback=card.querySelector(".quiz-feedback");
    const value=selected?Number(selected.value):null;
    const pass=value===q.correct;
    if(pass)correct++;
    feedback.hidden=value===null;
    feedback.className="quiz-feedback"+(value===null?"":pass?" correct":" incorrect");
    if(value!==null){
      const heading=document.createElement("strong");
      heading.textContent=pass?"✓ ถูกต้อง!":"ยังไม่ถูก — ลองอีกครั้งได้";
      const explanation=document.createElement("p");
      explanation.textContent=q.explanation;
      feedback.replaceChildren(heading,explanation);
    }
  });
  document.querySelector("#quizProgress").textContent="เข้าใจแล้ว "+correct+" / "+quizData.length;
  document.querySelector("#quizBar").style.width=(correct/quizData.length*100)+"%";
  document.querySelector("#quizDone").hidden=correct!==quizData.length;
 }
 cards.forEach(card=>card.addEventListener("change",updateQuiz));
 updateQuiz();
}
