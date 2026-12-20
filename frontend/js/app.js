/* ===== CONFIG ===== */
// Фронт раздаётся самим FastAPI, поэтому API на том же origin. ?demo=1 — демо без бэка, ?dev=123 — отладка без Telegram.
const DEMO = new URLSearchParams(location.search).has("demo");
const API_BASE = (DEMO || !location.protocol.startsWith("http")) ? "" : location.origin;
const tg = window.Telegram && Telegram.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const H = {"Content-Type":"application/json","X-Telegram-Init-Data": tg ? tg.initData : "","X-Dev-User": new URLSearchParams(location.search).get("dev")||""};

/* ===== Справочник (демо-режим; на бэке — PostgreSQL, тот же файл заливается командой app.seed) ===== */
const ING = window.INGREDIENTS || [];   // data/ingredients.js
const CATS = {}; ING.forEach(r => (CATS[r.c] = CATS[r.c] || []).push(r.p));

/* Сопоставление по основам слов — зеркало app/matcher.py */
const SUF = "ыми ими ого его ому ему ами ями ов ев ей ой ий ый ая яя ое ее ые ие ых их ую юю ом ем ах ях ам ям а я у ю е о ы и ь й".split(" ").sort((a,b)=>b.length-a.length);
const STOP = new Set(["из","и","с","со","на","в","для","по","типа","тип","вид"]);
const nrm = s => s.toLowerCase().replace(/ё/g,"е").replace(/\s+/g," ").trim();
const stem = w => { for (const x of SUF) if (w.endsWith(x) && w.length - x.length >= 3) return w.slice(0, -x.length); return w; };
const isE = x => /^e\d{3,4}[a-d]?$/.test(x);
const toks = s => [...new Set(nrm(s).split(/[\s\-\/]+/).filter(t => t && !STOP.has(t)).map(stem))];
const EXACT = new Map(), EQ = new Map(), AL = [];
ING.forEach(r => [r.n, ...r.a].forEach(a => {
  const k = nrm(a); if (!EXACT.has(k)) EXACT.set(k, r);
  const t = toks(k); if (!t.length) return;
  const key = [...t].sort().join("|"); if (!EQ.has(key)) EQ.set(key, r);
  AL.push([new Set(t), r]);
}));
function findIng(name){
  const n = nrm(name); if (EXACT.has(n)) return EXACT.get(n);
  const t = toks(n); if (!t.length) return null;
  const key = [...t].sort().join("|"); if (EQ.has(key)) return EQ.get(key);
  let best = null, bk = null;
  for (const [at, r] of AL) {
    if (at.size > t.length || ![...at].every(x => t.includes(x))) continue;
    if (!(at.size >= 2 || at.size / t.length >= 0.5 || isE([...at][0]))) continue;
    const k = [at.size, [...at].some(isE) ? 1 : 0, -(t.length - at.size)];
    if (!bk || k[0] > bk[0] || (k[0] === bk[0] && (k[1] > bk[1] || (k[1] === bk[1] && k[2] > bk[2])))) { bk = k; best = r; }
  }
  return best;
}

/* ===== Нормализация, разбор, сопоставление (FR-030…FR-057) ===== */
function normalize(t){
  t = t.toLowerCase().replace(/ё/g,"е").replace(/(^|[^a-zа-я0-9])[eе]\s?-?(\d{3,4})([a-dавс]?)(?![a-zа-я0-9])/g,(m,p,d,l)=>p+"e"+d+({"а":"a","в":"b","с":"c"}[l]||l));
  const m = t.match(/(^|[^а-яa-z])(?:состав|ингредиенты)(?: продукта)?\s*:?\s*/); if (m) t = t.slice(m.index + m[0].length);
  const end = ["пищевая ценность","энергетическая ценность","изготовитель","производитель","срок годности","условия хранения","не рекомендуется","рекомендуемое суточное","хранить","масса нетто","дата изготовления","дата производства","калорийность"];
  end.forEach(e => { const i = t.indexOf(e); if (i > -1) t = t.slice(0,i); });
  const dot = t.match(/[а-яa-z]{4}\.\s+[а-яa-z]/); if (dot) t = t.slice(0, dot.index + 4);   // конец перечня: «…каротины. Натуральный кофеин…»
  t = t.replace(/;/g, ",").replace(/[}\]]/g, ")");
  return t.replace(/[^a-zа-я0-9\s,\-():]/g," ").replace(/\s+/g," ").trim();
}
function splitTop(s){ // запятые на нулевой глубине скобок
  const out=[];let d=0,cur="";
  for(const c of s){ if(c==="(")d++; if(c===")")d=Math.max(0,d-1); if(c===","&&d===0){out.push(cur);cur="";} else cur+=c; }
  out.push(cur); return out.map(x=>x.trim()).filter(Boolean);
}
const PAR=new Set();
function extract(s){
  let r=[];
  for(let it of splitTop(s)){
    const c = it.indexOf(":"), p0 = it.indexOf("("); if (c > -1 && (p0 === -1 || c < p0) && it.slice(c + 1).trim()) it = it.slice(c + 1).trim();   // «категория: ингредиент»; хвостовое «:» (OCR вместо точки) не трогаем
    it = it.replace(/:/g, " ");
    const i = it.indexOf("("), j = it.lastIndexOf(")");
    const name = (i>-1 ? it.slice(0,i) : it).replace(/[()]/g,"").trim();
    if(name) r.push(name);
    if(i>-1){ const inner = it.slice(i+1, j>i ? j : undefined); if(splitTop(inner).length>1){ PAR.add(name); r = r.concat(extract(inner)); } }
  }
  return r;
}
function match(name){
  const r = findIng(name);
  return r ? {name, key:r.n, category:r.c, pen:r.p, weight:r.weight ?? 100} : {name, key:null, cat:null, pen:0, unknown:true};
}
function evaluateLocal(text){
  PAR.clear(); const norm = normalize(text);
  if (norm.length < 3) throw new Error("short");
  const items = extract(norm).map(match);
  const seen = new Set(), known = [];
  const span = 2 * Math.max(1, items.length - 1);
  let numerator = 0;
  items.forEach((item, index) => {
    if(item.unknown || seen.has(item.key)){ item.pen = 0; return; }
    seen.add(item.key);
    const charge = item.pen * item.weight * (span - index);
    numerator += charge;
    item.pen = charge / (100 * span);
    known.push(item);
  });
  if(!known.length) throw new Error("none");
  const score = Math.max(0, Math.round(100 - numerator / (100 * span)));
  return {
    score, ingredients: items.map(i=>i.name), items,
    negatives: known.filter(i=>i.pen>0).sort((a,b)=>b.pen-a.pen).slice(0,3),
    positives: known.filter(i=>i.pen===0&&!PAR.has(i.name)).slice(0,3),
    unknown: items.filter(i=>i.unknown).map(i=>i.name),
    unknownShare: items.filter(i=>i.unknown).length/items.length, raw:text, full:text.trim(), ts:Date.now()};
}

/* ===== Фон: кисть из макета, свой файл на экран (assets/bg) ===== */
["welcome","home-top","home-bottom","form-top","form-bottom","history-top","history-bottom","result"].forEach(n=>{const i=new Image();i.src="assets/bg/"+n+".webp"}); // прогрев кэша: фоны к моменту перехода уже загружены
/* фон едет вместе с прокруткой экрана, чтобы текст не «плавал» относительно кистей */
document.querySelectorAll(".screen").forEach(s=>s.addEventListener("scroll",()=>document.body.style.setProperty("--sy",s.scrollTop+"px"),{passive:true}));
const BGMAP={welcome:"welcome",home:"home",photoS:"form",textS:"form",result:"result",hist:"history"};
const bgFor=id=>{document.body.dataset.bg=BGMAP[id]||"home"}; bgFor("welcome");
/* ===== Навигация ===== */
const stack=[];let cur="welcome";
function go(id,back){ $("#"+cur).classList.remove("on"); if(!back&&cur!==id)stack.push(cur); cur=id; $("#"+id).classList.add("on"); bgFor(id); $("#"+id).scrollTop=0; document.body.style.setProperty("--sy","0px");
  if(tg){ id==="welcome"?tg.BackButton.hide():tg.BackButton.show(); } }
if(tg) tg.BackButton.onClick(()=>{ if(cur==="result")go(stack.pop()||"home",true); else if(cur==="home")go("welcome",true); else go("home",true); }); // с результата — к составу/истории, как стрелка на экране
$$("[data-go]").forEach(b=>b.onclick=()=>{ const t=b.dataset.go; if(t==="policy")return $("#mPol").classList.add("on"); go(t); });
$("#bBackRes").onclick=()=>go(stack.pop()||"home",true); // со «Результата» — на предыдущий экран (состав или история)
$$("[data-close]").forEach(b=>b.onclick=()=>b.closest(".modal").classList.remove("on"));
$$(".modal").forEach(m=>m.addEventListener("click",e=>{ if(e.target===m)m.classList.remove("on") }));

function alertBox(title, body, btns){
  $("#aT").textContent=title; $("#aB").textContent=body||""; $("#aB").style.display=body?"":"none";
  const r=$("#aR"); r.innerHTML="";
  btns.forEach(([label,fn])=>{ const b=document.createElement("button"); b.className="pill"; b.textContent=label; b.onclick=()=>{ $("#mAlert").classList.remove("on"); fn&&fn(); }; r.appendChild(b); });
  $("#mAlert").classList.add("on");
}
const toText=()=>{$("#edh").hidden=true; $("#ta").value=""; $("#bEval").disabled=true; refresh(); go("textS")}, toHome=()=>go("home");
const retryBtns=[["Ввести текст",toText],["Сделать фото",()=>$("#fCam").click()]];

/* ===== Ввод ===== */
$("#bText").onclick=toText; $("#bText").onkeydown=e=>{if(e.key==="Enter")toText()};
$("#bGal").onclick=()=>$("#fGal").click(); $("#bCam").onclick=()=>$("#fCam").click();
$("#toHist").onclick=()=>{renderHist(true);go("hist")};
$("#ta").oninput=e=>{$("#bEval").disabled=!e.target.value.trim(); refresh()};
let flagged=[], pt;
function paint(){ let h=esc($("#ta").value); flagged.forEach(f=>{ const re=new RegExp(esc(f).replace(/[.*+?^${}()|[\]\\]/g,"\\$&").replace(/[её]/g,"[её]"),"gi"); h=h.replace(re,m=>`<span class="u">${m}</span>`)}); $("#hl2").innerHTML=h+"\n"; }
function refresh(){ paint(); clearTimeout(pt); pt=setTimeout(async()=>{ const t=$("#ta").value;
  try{ flagged = t.trim().length<3 ? [] : API_BASE ? (await (await fetch(API_BASE+"/api/v1/scans/preview",{method:"POST",headers:H,body:JSON.stringify({text:t})})).json()).flagged : evaluateLocal(t).negatives.map(i=>i.name); }catch(e){flagged=[]}
  paint(); },450); }
document.addEventListener("click",e=>{const b=e.target.closest(".xr"); if(b)b.closest(".card").classList.toggle("open")});

// Уменьшаем фото до ~2000px и пересохраняем в JPEG: быстрее грузится, исправляется ориентация, снимается проблема с нестандартными типами
async function shrink(f,max=2000){
  try{
    const bmp=await createImageBitmap(f,{imageOrientation:"from-image"});
    const k=Math.min(1,max/Math.max(bmp.width,bmp.height));
    if(k===1&&f.size<3*1024*1024&&/jpeg/.test(f.type)){bmp.close&&bmp.close();return f}
    const c=document.createElement("canvas");c.width=Math.round(bmp.width*k);c.height=Math.round(bmp.height*k);
    c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);
    return await new Promise(r=>c.toBlob(b=>r(b||f),"image/jpeg",.92));
  }catch(e){return f}
}
[$("#fGal"),$("#fCam")].forEach(inp=>inp.onchange=async()=>{
  const f=inp.files[0]; inp.value=""; if(!f)return;
  if(!/^image\/(jpeg|png)$/.test(f.type)) return alertBox("Формат не подходит","Загрузите фото в формате JPG или PNG.",retryBtns);
  if(f.size>10000000) return alertBox("Фото слишком большое","Размер изображения превышает 10 МБ. Загрузите фото меньшего размера или введите текст, чтобы продолжить анализ.",retryBtns);
  $("#photo").src=URL.createObjectURL(f); go("photoS");
  try{
    if(!API_BASE) throw new Error("no-api");
    const fd=new FormData(); fd.append("image",await shrink(f),"photo.jpg");
    const {"Content-Type":_,...HF}=H; const r=await fetch(API_BASE+"/api/v1/scans/image",{method:"POST",headers:HF,body:fd});
    if(!r.ok){ console.warn("scan/image",r.status,await r.text().catch(()=>"")); throw 0; } const d=await r.json();
    if(cur!=="photoS") return;
    if(!d.text || !(d.confidence>0 && d.confidence<=1)) throw 0;
    $("#ta").value=d.text; $("#bEval").disabled=false; $("#edh").hidden=false; refresh();
    if(d.confidence>=0.6) {
      await evaluate(d.text);
    } else {
      go("textS",true);
      alertBox("Проверьте текст","Исправьте ошибки распознавания и нажмите «Оценка».",[["Понятно"]]);
    }
  }catch(e){ alertBox("Фото не удалось проанализировать. Переснять?","",retryBtns); }
});

/* ===== Оценка ===== */
let last=null;
async function evaluate(text){
  $("#mLoad").classList.add("on");
  try{
    let res;
    if(API_BASE){ const r=await fetch(API_BASE+"/api/v1/scans/text",{method:"POST",headers:H,body:JSON.stringify({text})}); if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error(e.detail||"x")} res=await r.json(); res.positives=res.positives||[]; res.negatives=res.negatives||[]; res.unknown=res.unknown||[]; res.unknownShare=res.unknownShare||0; }
    else { await new Promise(r=>setTimeout(r,500)); res=evaluateLocal(text); }
    last=res; save(res); showResult(res);
    if(res.unknownShare>0.3) alertBox("Состав распознан частично",
      "Более 30% ингредиентов неизвестны. Для более точной оценки переснимите фото или введите состав вручную.",
      [["Исправить",()=>go("textS",true)],["Переснять",()=>$("#fCam").click()],["Закрыть"]]);
  }catch(e){
    const msg = e&&e.message&&e.message!=="x" ? (e.message==="none"?"Состав не распознан. Проверьте текст или введите его заново.":e.message) : "Не удалось связаться с сервером. Проверьте интернет и повторите.";
    if(cur==="photoS") go("textS",true);
    alertBox("Не получилось оценить", msg, [["Понятно"]]);
  }finally{ $("#mLoad").classList.remove("on") }
}
$("#bEval").onclick=()=>evaluate($("#ta").value);

const lvl=s=>s>=80?["высокая оценка","#5a9a1a"]:s>=50?["средняя оценка","#e8a63a"]:["низкая оценка","#d9534f"];
const isRated=r=>r.rated!==undefined?r.rated:(r.unknownShare||0)<0.5;      // «много неизвестного» = оценку ставить нельзя (порог 0.5 — как UNRATED_SHARE на сервере)
const GRAY="#9aa5ad", STRIPES="repeating-linear-gradient(45deg,#c5ccd1 0 8px,#dfe3e6 8px 16px)";
const hs=h=>(h.rated!==undefined?h.rated:isRated(h.r||{}))?[lvl(h.score)[1],h.score+" / 100"]:[GRAY,"невозможно оценить"];
const li=(a,details=false)=>a.length?"<ol>"+a.map(i=>{
  const category = details && (i.category || i.cat);
  return `<li>${esc(cap(i.name))}${category ? " — "+esc(category) : ""}.</li>`;
}).join("")+"</ol>":"Отсутствуют";
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])), cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
function showResult(r){
  const ok=isRated(r), part=ok&&(r.unknownShare||0)>0.3;
  let [l,c]=lvl(r.score);
  if(!ok) l=(r.unknownShare||0)>=0.999?"невозможно оценить — ни один ингредиент не найден в справочнике":"невозможно оценить — не менее половины ингредиентов нет в справочнике";
  else if(part){ l+=", но оценка приблизительная: часть состава не распознана"; }
  const col=ok?c:GRAY;
  $("#rs").textContent=ok?r.score+"/100":"—"; $("#rs").style.color=col;
  $("#rb").style.width=ok?r.score+"%":"100%"; $("#rb").style.background=ok?c:STRIPES;
  $("#bAI").style.display=ok?"":"none";                      // объяснять нечего, если оценки нет
  $("#rl").textContent=l; $("#rp").innerHTML=li(r.positives); $("#rn").innerHTML=r.negatives.length?"<b>Оценка снижена:</b>"+li(r.negatives,true):"Отсутствуют";
  $("#ru").textContent=r.unknown.length?r.unknown.join(", "):"Отсутствуют"; $("#rf").textContent=cap(r.full||r.raw||r.ingredients.join(", "));
  if(cur==="photoS") stack.push("textS");
  go("result",cur==="photoS");
}
$("#bHow").onclick=async()=>{
  let rows=Object.entries(CATS).map(([category,v])=>({category,min:Math.min(...v),max:Math.max(...v),weight:100}));
  if(API_BASE){
    try{
      const r=await fetch(API_BASE+"/api/v1/rules",{headers:H});
      if(!r.ok) throw new Error();
      rows=(await r.json()).items;
    }catch(e){
      return alertBox("Правила недоступны","Попробуйте открыть таблицу позже.",[["Понятно"]]);
    }
  }
  $("#tbl").innerHTML="<tr><th>Категория</th><th>Вес, %</th><th>Базовый штраф</th></tr>"+
    rows.map(i=>`<tr><td>${esc(i.category)}</td><td>${esc(i.weight)}</td><td>${esc(i.min)}–${esc(i.max)}</td></tr>`).join("");
  $("#mHow").classList.add("on");
};

/* ===== Подробности от ИИ ===== */
const XRB='<button class="ci xr" aria-label="Развернуть"><img class="i" style="width:22px;height:22px" src="assets/icons/expand.png" alt=""></button>';
const blk=(c,t,a)=>`<div class="card ${c}"><h3>${t}</h3><ol>${a.map(i=>`<li><b>${esc(cap(i.name))}</b>${i.text?" – "+esc(i.text):""}</li>`).join("")}</ol>${XRB}</div>`;
const aiHtml=(p,n)=>(p.length?blk("pos","Положительные факторы:",p):"")+(n.length?blk("neg","Обратите внимание:",n):"")+`<div class="card" style="display:flex;gap:10px;align-items:center"><img class="i" style="width:34px;height:34px" src="assets/icons/warn.png" alt=""><span><b>Важно:</b> это не медицинское заключение, а аналитическая информация на основе состава продукта.</span></div>`;
async function explain(){
  $("#aiBody").innerHTML='<i class="spin"></i> Готовим объяснение…'; $("#mAI").classList.add("on");
  try{
    let d;
    if(API_BASE){ const r=await fetch(API_BASE+"/api/v1/scans/"+last.id+"/explain",{method:"POST",headers:H}); if(!r.ok)throw 0; d=await r.json(); $("#aiBody").innerHTML=d.data?aiHtml(d.data.positives||[],d.data.negatives||[]):`<p style="margin:0">${esc(d.explanation)}</p>`; }
    else { await new Promise(r=>setTimeout(r,600));
      $("#aiBody").innerHTML=aiHtml(last.positives.map(i=>({name:i.name,category:i.category||i.cat})),last.negatives.map(i=>({name:i.name,category:i.category||i.cat}))); }
  }catch(e){ $("#mAI").classList.remove("on");
    alertBox("Объяснение временно недоступно","Языковая модель сейчас недоступна. Попробуйте позже — мы обязательно всё покажем.",[["Повторить",explain],["Понятно"]]); }
}
$("#bAI").onclick=explain;

/* ===== История (сервер; без API_BASE — localStorage) ===== */
const KEY="foodqa_hist"; const pageSize=5, expanded=new Set();
let records=[], hasMore=false, historyRequest=0;
const lload=()=>{try{return JSON.parse(localStorage.getItem(KEY)||"[]")}catch(e){return[]}};
const store=a=>{try{localStorage.setItem(KEY,JSON.stringify(a))}catch(e){}};
function save(r){ if(API_BASE)return; const a=lload(); a.unshift({ts:r.ts,score:r.score,list:r.raw||r.ingredients.join(", "),r}); store(a); }
async function hload(offset){
  if(!API_BASE) return lload().slice(offset,offset+pageSize+1);
  const r=await fetch(API_BASE+`/api/v1/history?limit=${pageSize+1}&offset=${offset}`,{headers:H});
  if(!r.ok) throw new Error();
  return (await r.json()).items;
}
async function hdel(h){
  if(!API_BASE) store(lload().filter(x=>x.ts!==h.ts));
  else if(!(await fetch(API_BASE+"/api/v1/history/"+h.id,{method:"DELETE",headers:H})).ok)
    throw new Error();
}
async function hopen(h){ try{ if(API_BASE){const r=await fetch(API_BASE+"/api/v1/history/"+h.id,{headers:H}); if(!r.ok)throw 0; last=await r.json();} else last=h.r; showResult(last); }catch(e){alertBox("Не получилось открыть","Повторите попытку позже.",[["Понятно"]])} }
const fmt=t=>{const d=new Date(t),p=n=>String(n).padStart(2,"0");return `${p(d.getDate())}.${p(d.getMonth()+1)}.${d.getFullYear()} (${p(d.getHours())}:${p(d.getMinutes())})`};
async function renderHist(reset=false){
  const request=++historyRequest;
  const more=$("#bMore");
  more.disabled=true;
  if(reset){ records=[]; expanded.clear(); more.style.display="none"; $("#hl").textContent="Загружаем…"; }
  try{
    const page=await hload(records.length);
    if(request!==historyRequest) return;
    hasMore=page.length>pageSize;
    records.push(...page.slice(0,pageSize));
    drawHistory();
  }catch(e){
    if(request===historyRequest) alertBox("Не удалось загрузить историю","",[["Повторить",()=>renderHist(reset)],["Закрыть"]]);
  }finally{
    if(request===historyRequest) more.disabled=false;
  }
}
function drawHistory(){
  const key=h=>h.id||h.ts;
  const el=$("#hl");
  el.innerHTML=records.length?"":'<div class="card">Пока пусто. Проверьте состав — результат появится здесь.</div>';
  records.forEach(h=>{
    const o=expanded.has(key(h)), d=document.createElement("div"); d.className="card hi";
    d.innerHTML=`<div class="h"><span><b>Дата:</b> ${fmt(h.ts)}</span><span><button class="ci ex" aria-label="${o?"Свернуть":"Развернуть"}"><img class="i" src="assets/icons/${o?"minus":"expand"}.png" alt=""></button> <button class="ci x" aria-label="Удалить"><img class="i" src="assets/icons/close-sm.png" alt=""></button></span></div>`+(o?`<div><b>Оценка:</b> <span style="color:${hs(h)[0]};font-weight:800">${hs(h)[1]}</span></div><div><b>Список ингредиентов:</b> ${esc(h.list)}</div><button class="pill sm" style="align-self:flex-start">Открыть</button>`:"");
    d.querySelector(".ex").onclick=()=>{
      if(o) expanded.delete(key(h)); else expanded.add(key(h));
      drawHistory();
    };
    d.querySelector(".x").onclick=async()=>{
      try{
        await hdel(h);
        expanded.delete(key(h));
        records=records.filter(x=>key(x)!==key(h));
        drawHistory();
        if(!records.length && hasMore) await renderHist(true);
      }catch(e){ alertBox("Не удалось удалить запись","Повторите попытку.",[["Закрыть"]]); }
    };
    const ob=d.querySelector(".pill"); if(ob) ob.onclick=()=>hopen(h);
    el.appendChild(d);
  });
  $("#bMore").style.display=hasMore?"":"none";
}
$("#bMore").onclick=()=>renderHist();
$("#bClear").onclick=()=>alertBox("Вы точно хотите очистить всю историю?","",[["Нет"],["Да",async()=>{
  if(!API_BASE) store([]);
  else {
    try{
      if(!(await fetch(API_BASE+"/api/v1/history",{method:"DELETE",headers:H})).ok) throw new Error();
    }catch(e){ return alertBox("Не удалось очистить историю","Повторите попытку.",[["Закрыть"]]); }
  }
  await renderHist(true);
}]]);
