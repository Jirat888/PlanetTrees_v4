(() => {
  const form = document.querySelector('#wizard');
  const field = name => form.elements.namedItem(name);
  const status = document.querySelector('#geoStatus');
  const preview = document.querySelector('#geoPreview');
  const apply = document.querySelector('#applyGeo');
  let marker, proposal, generation = 0;
  function reset() {
    generation++;
    proposal = null;
    apply.hidden = true;
    preview.textContent = '';
    status.textContent = 'กดค้นข้อมูลเพื่อดูค่าประมาณของตำแหน่งนี้';
  }
  for (const key of ['latitude','longitude']) field(key).addEventListener('input', reset);
  if (window.L) {
    const saved = field('latitude').value && field('longitude').value;
    const center = saved ? [+field('latitude').value,+field('longitude').value] : [15,101];
    const map = L.map('plotMap').setView(center,saved ? 12 : 6);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap contributors'}).addTo(map);
    if (saved) marker = L.marker(center).addTo(map);
    let drawing=false, points=[], outline;
    const draw=document.querySelector('#drawBoundary'), finish=document.querySelector('#finishBoundary');
    const note=document.querySelector('#boundaryStatus');
    function paint(vertices) {
      if(outline) outline.remove();
      outline=L.polygon(vertices).addTo(map);
    }
    function restore() {
      let saved=[];
      try { saved=JSON.parse(field('boundary').value || '[]'); } catch {}
      if(Array.isArray(saved) && saved.length>=3 && saved.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))) paint(saved);
      else if(outline) outline.remove();
    }
    restore();
    draw.onclick=()=>{
      drawing=!drawing; points=[]; finish.hidden=!drawing;
      draw.textContent=drawing?'ยกเลิกการวาด':'วาดขอบเขตแปลง';
      if(drawing && outline) outline.remove();
      if(!drawing) restore();
      note.textContent=drawing?'คลิกจุดรอบแปลงตามลำดับ แล้วกดใช้พื้นที่':'เลือกขอบเขตแปลง';
    };
    finish.onclick=()=>{
      if(points.length<3){note.textContent='ต้องมีอย่างน้อย 3 จุด';return;}
      // Local tangent-plane approximation for small planting plots.
      const scale=111195, [lat0,lon0]=points[0];
      const xy=points.map(([a,b])=>[(b-lon0)*scale*Math.cos(lat0*Math.PI/180),(a-lat0)*scale]);
      let twiceArea=0;
      xy.forEach(([x,y],i)=>{const [u,v]=xy[(i+1)%xy.length];twiceArea+=x*v-y*u;});
      const rai=Math.abs(twiceArea)/3200;
      if(rai<0.001){note.textContent='ตรวจขอบเขตอีกครั้ง พื้นที่เล็กเกินไป';return;}
      field('rai').value=rai.toFixed(3); field('boundary').value=JSON.stringify(points);
      draw.click();note.textContent='พื้นที่โดยประมาณ '+rai.toFixed(3)+' ไร่ ตรวจสอบได้ในช่องพื้นที่';
    };
    map.on('click', ({latlng}) => {
      if(drawing){if(points.length>=65){note.textContent='รองรับสูงสุด 65 จุด';return;}points.push([+latlng.lat.toFixed(6),+latlng.lng.toFixed(6)]);paint(points);note.textContent='เลือกแล้ว '+points.length+' จุด';return;}
      if (marker) marker.remove();
      marker = L.marker(latlng).addTo(map);
      field('latitude').value = latlng.lat.toFixed(6);
      field('longitude').value = latlng.wrap().lng.toFixed(6);
      document.querySelector('#lookup').click();
    });
  } else status.textContent = 'โหลดแผนที่ไม่ได้ กรอกพิกัดหรือข้อมูลแปลงด้วยตนเองได้';
  async function get(endpoint, params) {
    const r = await fetch(endpoint+'?'+new URLSearchParams(params),{signal:AbortSignal.timeout(18000)});
    if (!r.ok) throw Error('service');
    return r.json();
  }
  document.querySelector('#lookup').onclick = async () => {
    reset();
    const id = generation, lat = field('latitude').valueAsNumber, lon = field('longitude').valueAsNumber;
    if (!Number.isFinite(lat)||!Number.isFinite(lon)||Math.abs(lat)>90||Math.abs(lon)>180) {
      status.textContent='กรอกละติจูด −90 ถึง 90 และลองจิจูด −180 ถึง 180'; return;
    }
    status.textContent='กำลังค้นข้อมูล…';
    const year = new Date().getFullYear()-1;
    const delta = 0.001;
    const [land,weather] = await Promise.allSettled([
      get('https://api.open-meteo.com/v1/elevation',{latitude:[lat,lat+delta,lat-delta,lat,lat].join(','),longitude:[lon,lon,lon,lon+delta,lon-delta].join(',')}),
      get('https://archive-api.open-meteo.com/v1/archive',{latitude:lat,longitude:lon,start_date:year+'-01-01',end_date:year+'-12-31',daily:'temperature_2m_mean,precipitation_sum',hourly:'relative_humidity_2m',timezone:'auto'})
    ]);
    if (id!==generation) return;
    const values = {};
    const h=land.value?.elevation;
    if (Number.isFinite(h?.[0])) values.altitude=h[0];
    if (h?.length===5 && h.every(Number.isFinite) && Math.abs(lat)<89.9) {
      values.slope=+((100*Math.hypot((h[1]-h[2])/222.4,(h[3]-h[4])/(222.4*Math.cos(lat*Math.PI/180)))).toFixed(1));
      values.terrain=values.slope<2?'ค่อนข้างราบ':values.slope<10?'ลาดเอียง':'ลาดชัน';
    }
    const days=new Date(Date.UTC(year,1,29)).getUTCDate()===29?366:365;
    function aggregate(key,arr,length,mean) {
      if(arr?.length===length && arr.every(Number.isFinite)) values[key]=+(arr.reduce((a,b)=>a+b,0)/(mean?length:1)).toFixed(1);
    }
    aggregate('temperature',weather.value?.daily?.temperature_2m_mean,days,true);
    aggregate('rain',weather.value?.daily?.precipitation_sum,days,false);
    aggregate('humidity',weather.value?.hourly?.relative_humidity_2m,days*24,true);
    const labels={altitude:'ระดับสูง (m)',slope:'ความลาดชัน (%)',terrain:'ภูมิประเทศ',temperature:'อุณหภูมิเฉลี่ย (°C)',rain:'ฝนรวม (mm)',humidity:'ความชื้นเฉลี่ย (%)'};
    proposal=Object.entries(values);
    preview.textContent=proposal.map(([k,v])=>labels[k]+' '+v).join(' · ');
    status.textContent=proposal.length?'Open-Meteo · ข้อมูลอากาศปี '+year+' · ตรวจค่าก่อนนำไปใช้ ช่องที่ขาดให้กรอกเอง':'ค้นข้อมูลไม่ได้ กรุณาลองอีกครั้งหรือกรอกข้อมูลเอง';
    apply.hidden=!proposal.length;
    apply.onclick=()=>{for(const [k,v] of proposal) field(k).value=v;
      field('location').value=lat+', '+lon; field('geo_source').value='Open-Meteo • '+lat+', '+lon+' • ข้อมูลอากาศปี '+year+' • '+proposal.map(([k])=>labels[k]).join(', ');
      status.textContent='เติมข้อมูลแล้ว ตรวจสอบและแก้ไขได้ก่อนบันทึก'; apply.hidden=true;};
  };
})();
