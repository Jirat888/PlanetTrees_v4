"use strict";
const model=JSON.parse(document.querySelector("#sim-data").textContent);
const $=id=>document.getElementById(id);
const ns="http://www.w3.org/2000/svg";
const total=Math.min(80,model.count),cols=Math.ceil(Math.sqrt(total*1.5)),rows=Math.ceil(total/cols);
let selected=0,year=0,timer=null;
const trees=[];
function svg(tag,attrs){const el=document.createElementNS(ns,tag);Object.entries(attrs).forEach(([k,v])=>el.setAttribute(k,v));return el}
for(let i=0;i<total;i++){
 const row=Math.floor(i/cols),col=i%cols;
 const y=100+(rows===1?100:row*240/(rows-1));
 const width=420+row*150/Math.max(1,rows-1);
 const x=360-width/2+(col+.5+(model.pattern==="แถวสลับ"&&row%2?.25:0))*width/cols;
 const g=svg("g",{transform:"translate("+x+" "+y+")",tabindex:"0",role:"button","aria-label":"ต้นไม้ตัวอย่าง "+(i+1),class:"tree"});
 const ring=svg("ellipse",{cx:0,cy:3,rx:12,ry:5,fill:"none",stroke:"#efb536","stroke-width":2,opacity:0});
 const trunk=svg("rect",{x:-1.7,y:-7,width:3.4,height:8,rx:1,fill:"#79522d"});
 const crown=svg("circle",{cx:0,cy:-8,r:5,fill:"#307447",stroke:"#215a3e","stroke-width":1});
 g.append(ring,trunk,crown);
 function focus(){selected=i;inspect()}
 g.addEventListener("pointerenter",focus);g.addEventListener("click",focus);g.addEventListener("focus",focus);
 g.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();focus()}});
 $("trees").append(g);trees.push({g,ring,trunk,crown});
}
function isAlive(i){return i<Math.round(total*model.frames[year].alive/model.count)}
function inspect(){
 const frame=model.frames[year], alive=isAlive(selected);
 trees.forEach((t,i)=>t.ring.setAttribute("opacity",i===selected?1:0));
 $("treeId").textContent="#"+(selected+1);
 $("treeState").textContent=alive?"ต้นรอดในแบบจำลอง":"ต้นไม่รอดในแบบจำลอง";
 $("height").textContent=alive?frame.height.toFixed(2)+" m":"—";
 $("dbh").textContent=alive&&frame.dbh!==null?frame.dbh.toFixed(2)+" cm":"—";
 $("alive").textContent=frame.alive.toLocaleString("th-TH")+" ต้น";
 const fmt=(val,unit)=>val===null?"—":val.toLocaleString("th-TH",{maximumFractionDigits:3})+" "+unit;
 $("carbonTree").textContent=alive?fmt(frame.carbon_kg,"kg C"):"—";
 $("carbonTotal").textContent=fmt(frame.carbon_t,"t C");
 $("co2Total").textContent=fmt(frame.co2_t,"t CO₂");
 $("creditYear").textContent=fmt(frame.creditable_co2e_t,"t CO₂e");
 $("creditTotal").textContent=fmt(frame.cumulative_creditable_t,"t CO₂e");
 $("carbonNote").textContent=frame.carbon_note;

}
function render(){
 const frame=model.frames[year];$("yearBadge").textContent="ปีที่ "+year;$("year").value=year;
 trees.forEach((t,i)=>{
  const alive=isAlive(i),h=alive?8+Math.min(40,frame.height*4):4,r=alive?5+Math.min(13,frame.height*1.7):2;
  t.trunk.setAttribute("y",-h);t.trunk.setAttribute("height",h);
  t.crown.setAttribute("cy",-h);t.crown.setAttribute("r",r);
  t.crown.setAttribute("fill",alive?"#307447":"#a6a49a");
  t.g.setAttribute("aria-label","ต้นไม้ตัวอย่าง "+(i+1)+(alive?" รอด":" ไม่รอด"));
 });inspect();
}
function stop(){clearInterval(timer);timer=null;$("play").disabled=false;$("pause").disabled=true}
$("play").addEventListener("click",()=>{if(timer)return;if(year===5){year=0;render()}$("play").disabled=true;$("pause").disabled=false;timer=setInterval(()=>{year=Math.min(5,year+1);render();if(year===5)stop()},900)});
$("pause").addEventListener("click",stop);
$("reset").addEventListener("click",()=>{stop();year=0;render()});
$("year").addEventListener("input",e=>{stop();year=Number(e.target.value);render()});
window.addEventListener("pagehide",stop);render();
