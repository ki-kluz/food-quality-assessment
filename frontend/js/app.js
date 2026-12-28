/* ===== CONFIG ===== */
// Фронт раздаётся самим FastAPI, поэтому API на том же origin. ?demo=1 — демо без бэка, ?dev=123 — отладка без Telegram.
const DEMO = new URLSearchParams(location.search).has("demo");
const API_BASE = (DEMO || !location.protocol.startsWith("http")) ? "" : location.origin;
const tg = window.Telegram && Telegram.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const H = {"Content-Type":"application/json","X-Telegram-Init-Data": tg ? tg.initData : "","X-Dev-User": new URLSearchParams(location.search).get("dev")||""};

// Проверяем доступ при открытии и при возврате в Mini App.
async function checkAccess(){
  if(!API_BASE || !(H["X-Dev-User"] || H["X-Telegram-Init-Data"]))return;
  try{
    const response=await fetch(API_BASE+"/api/v1/me",{headers:H,cache:"no-store"});
    if(response.status===403){
      document.querySelectorAll(".screen,.modal").forEach(el=>el.inert=true);
      alertBox("Доступ заблокирован","Обратитесь к администратору FoodQA.",[["Проверить снова",()=>location.reload()]]);
      $("#mAlert").inert=false;
    }
  }catch{ /* Об ошибке соединения сообщит сам запрос оценки. */ }
}
window.addEventListener("pageshow",checkAccess);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)checkAccess()});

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
// Дополнительные точные названия для уже загруженного справочника.
["i","ii","iii","iv","v","vi","vii","viii"].forEach((code,i)=>{
  const add=(name,key)=>{if(EXACT.has(key)) EXACT.set(name,EXACT.get(key))};
  for(const head of ["пирофосфат","пирофосфаты","e450","е450"]) add(head+" "+code,"e450");
  if(i<4) for(const prefix of ["","сахарный ","краситель сахарный ","краситель "])
    add(prefix+"колер "+code,"e150"+"abcd"[i]);
  if(i<2) for(const head of ["мука","мука пшеничная","мука хлебопекарная","мука пшеничная хлебопекарная"])
    add(head+" "+code+" сорта","мука пшеничная");
});
const vocab = new Set([...EXACT.keys()].flatMap(k=>k.split(/[\s\-/]+/)));
const maxWords = Math.max(...[...EXACT.keys()].map(k=>k.split(" ").length));
function repairWord(w){
  if(!/^[а-я]+$/.test(w) || vocab.has(w)) return w;
  for(let i=w.length-1;i>0 && w[i]===w[i-1];i--){
    if(vocab.has(w.slice(0,i))) return w.slice(0,i);
  }
  return w;
}
function repairIngredient(name){
  const raw = nrm(name); if (EXACT.has(raw)) return raw;
  return raw.split(" ").map(repairWord).join(" ");
}
// Защищаем начала составных названий, например «натриевая соль».
if(EXACT.has("гидрогенизированные масла")) EXACT.set("растительные масла в том числе гидрогенизированные", EXACT.get("гидрогенизированные масла"));
const compoundNames=[...EXACT.keys()].filter(name=>name.includes(" "));
// Вариант с этикетки сохраняем целиком только при расстановке запятых.
const resinPhrase="эфиры глицерина и смоляные кислоты";
compoundNames.push(resinPhrase);
const phraseStarts=new Set([resinPhrase,resinPhrase.slice(0,resinPhrase.lastIndexOf(" "))]);
for(const name of EXACT.keys()){
  const parts=name.split(" ");
  for(let n=2;n<parts.length;n++) phraseStarts.add(parts.slice(0,n).join(" "));
}
// Сначала ищем полное название, затем допускаем до трёх определений перед ним.
function* ingredientStarts(words, start){
  yield start;
  for(let i=start;i<start+3 && i+1<words.length;i++){
    if(!/^[а-я-]{2,}(?:ый|ий|ой|ая|яя|ое|ее|ые|ие)$/.test(words[i]) || EXACT.has(words[i])) break;
    yield i+1;
  }
}
// Предлог и зависимое слово относятся к предыдущему ингредиенту.
function withComplement(words,end){
  if(!/^(из|с|со|без)$/.test(words[end])) return end;
  let j=end+1;
  while(j+1<words.length && /(?:ой|ей|ых|их|ого|его|ым|им|ыми|ими)$/.test(words[j])) j++;
  return Math.min(j+1,words.length);
}
function ingredientEnd(words, start){
  if(/^витамины?$/.test(words[start])){
    let end=start+1;
    while(end<words.length && vitaminToken.test(words[end])) end++;
    if(end>start+1) return end;
  }
  for(const head of ingredientStarts(words,start)){
    for(let end=Math.min(words.length,head+maxWords);end>head;end--){
      const name=words.slice(head,end).join(" ");
      const code=words[end]?.replace(/^е/,"e");
      if(code && isE(code) && EXACT.has(name) && EXACT.get(name)===EXACT.get(code)) return end+1;
      if(EXACT.has(name)||phraseStarts.has(name)) return withComplement(words,end);
    }
  }
  return start;
}
function ingredientBoundaries(words, typing){
  // Не ставим запятую в ещё не дописанном названии, например «соль мор…».

  const boundaries=new Set();
  let unknown=false;
  for(let i=0;i<words.length;){
    let end=ingredientEnd(words,i);
    if(typing && end===words.length-1 && words[end]==="и") end=words.length;
    if(typing && i+1<words.length && end<words.length && words.length-i<=maxWords){
      const tail=words.slice(i).join(" ");
      if(compoundNames.some(name=>name.startsWith(tail))) end=words.length;
    }
    const found=end>i;
    // Служебный оборот и следующий ингредиент читаются вместе.
    const linked = i >= 2 && words[i-2] === "с" &&
      /^(использованием|добавлением|содержанием)$/.test(words[i-1]);
    if(i && !linked && (found||!unknown)) boundaries.add(i);
    unknown=!found;
    i=found?end:i+1;
  }
  return boundaries;
}
function editorEdits(text, typing=false){
  const edits=[];
  // В составах с уточнениями полагаемся на исходные разделители.
  const structured=/[()«»„“”"']|\s[-–—−]\s/u.test(text);
  for(const chunk of text.matchAll(/[^,;():]+/g)){
    const tokens=[...chunk[0].replace(/\.+\s*$/u,"").matchAll(/\S+/g)];
    const words=tokens.map(t=>repairWord(nrm(t[0])));
    const boundaries=structured ? new Set() : ingredientBoundaries(words, typing && chunk.index+chunk[0].length===text.length);
    tokens.forEach((token,i)=>{
      const start=chunk.index+token.index, end=start+token[0].length;
      if(boundaries.has(i)){
        const prev=tokens[i-1];
        edits.push([chunk.index+prev.index+prev[0].length,start,", "]);
      }
      if(words[i].length<token[0].length) edits.push([start+words[i].length,end,""]);
    });
  }
  return edits;
}
// Те же контексты, что в pipeline.roman_labels.
const romanLabel=/(?<![\p{L}\p{N}_])(?:(колер)\s*(iv|iii|ii|i|[1-4])(?![\p{L}\p{N}_])|(пирофосфаты?|[еe]450)\s*(?:\((i{1,3}|iv|vi{0,3})\)|(i{1,3}|iv|vi{0,3})(?![\p{L}\p{N}_]))|(мука(?: пшеничная)?(?: хлебопекарная)?)\s+(ii?|[12])\s+сорта(?![\p{L}\p{N}_]))/giu;
function romanText(m,check=false){
  const code=m[2]||m[4]||m[5]||m[7];
  const number=["I","II","III","IV"][Number(code)-1]||code.toUpperCase();
  return (m[1]||m[3]||m[6])+" "+(check?"номер":number)+(m[6]?" сорта":"");
}
function formatRomans(text,check=false){
  return text.replace(romanLabel,(...args)=>romanText(args,check));
}
function correctEditor(typing=false){
  const ta=$("#ta");
  for(const m of [...ta.value.matchAll(romanLabel)].reverse()){
    const value=romanText(m);
    if(value!==m[0]) ta.setRangeText(value,m.index,m.index+m[0].length,"preserve");
  }
  // Восстанавливаем название, если редактор уже разделил его запятой.
  for(const m of [...ta.value.matchAll(/(?<![\p{L}\p{N}_])экстракт(\s*,\s*)лаванды(?![\p{L}\p{N}_])/giu)].reverse()){
    const start=m.index+"экстракт".length;
    ta.setRangeText(" ",start,start+m[1].length,"preserve");
  }
  // Как в pipeline.normalize, объединяем категорию с названием красителя.
  for(const m of [...ta.value.matchAll(/(^|[^\p{L}\p{N}_])(краситель)(\s*,\s*)(?=(?:каротин[аы]?|экстракт\s+паприки)(?![\p{L}\p{N}_]))/giu)].reverse()){
    const start=m.index+m[1].length+m[2].length;
    ta.setRangeText(" ",start,start+m[3].length,"preserve");
  }
  for(const m of [...ta.value.matchAll(/эфиры\s+глицерина\s+и(\s*,\s*)смоляные(?![а-яё])/giu)].reverse()){
    const comma=m.index+m[0].indexOf(m[1]);
    ta.setRangeText(" ",comma,comma+m[1].length,"preserve");
  }
  const brokenB=/(?<![\p{L}\p{N}_])витамины?\s+[bв]витамины\s*,?\s*(12|[12356789])(?![\p{L}\p{N}_])/giu;
  for(const m of [...ta.value.matchAll(brokenB)].reverse())
    ta.setRangeText("витамин B"+m[1],m.index,m.index+m[0].length,"preserve");
  for(const m of [...ta.value.matchAll(vitaminList)].reverse()){
    const value=groupVitamins(m[1],m[2]||m[3],ta.value.slice(m.index+m[0].length));
    if(value!==m[0] && ta.value.length+value.length-m[0].length<=ta.maxLength)
      ta.setRangeText(value,m.index,m.index+m[0].length,"preserve");
  }
  const edits=editorEdits(ta.value, typing);
  if(ta.value.length+edits.reduce((n,[a,b,s])=>n+s.length-(b-a),0)>ta.maxLength) return;
  for(const [a,b,s] of edits.reverse()) ta.setRangeText(s,a,b,"preserve");
}
function findIng(n){
  if (EXACT.has(n)) return EXACT.get(n);
  if(vitaminGroup.test(n)) return EXACT.get("витамины");
  if (n==="натриевая соль") return null;
  const head=n.split(/ (?:из|с|со|без) /,1)[0];
  if(head!==n && EXACT.has(head)) return EXACT.get(head);
  const t = toks(n); if (!t.length) return null;
  const key = [...t].sort().join("|"); if (EQ.has(key)) return EQ.get(key);
  const words=n.split(" ");
  for(const head of ingredientStarts(words,0)){
    if(!head) continue;
    const base=words.slice(head).join(" ");
    if(base==="натриевая соль") return null;
    if(EXACT.has(base)) return EXACT.get(base);
  }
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
function expandOils(t){
  const list=/(^|[,;(:]\s*)(?:(?:рафинированные|дезодорированные|модифицированные|растительные)\s+)*масла(?:\s+растительные)?\s*:\s*((?:пальмовое|подсолнечное|соевое|рапсовое|кукурузное|оливковое|льняное|кокосовое|горчичное|кунжутное|арахисовое)(?:\s*,\s*(?:пальмовое|подсолнечное|соевое|рапсовое|кукурузное|оливковое|льняное|кокосовое|горчичное|кунжутное|арахисовое))*)(?=\s*(?:[,;).]|$))/giu;
  return t.trim().replace(list,(_,prefix,kinds)=>prefix+kinds.split(",").map(k=>"масло "+k.trim().toLowerCase()).join(", "));
}
function normalize(t){
  t=expandOils(t).replace(/(?<![\p{L}\d])(?:масла\s+растительные|растительные\s+масла)(?:\s+(?:рафинированные|дезодорированные))*\s*,?\s+(?:в\s+т\s*\.?\s*ч\.?|в том числе)\s+гидрогенизированные(?![\p{L}\d])/giu,"растительные масла в том числе гидрогенизированные");
  t = t.toLowerCase().replace(/ё/g,"е").replace(/(^|[^a-zа-я0-9])[eе]\s?-?(\d{3,4})([a-dавсд]?)(?![a-zа-я0-9])/g,(m,p,d,l)=>p+"e"+d+({"а":"a","в":"b","с":"c","д":"d"}[l]||l));
  const m = t.match(/(^|[^а-яa-z])(?:состав|ингредиенты)(?: продукта)?\s*:?\s*/); if (m) t = t.slice(m.index + m[0].length);
  const end = ["пищевая ценность","пищевая и энергетическая ценность","энергетическая ценность","изготовитель","производитель","срок годности","условия хранения","не рекомендуется","рекомендуемое суточное","хранить","масса нетто","дата изготовления","дата производства","калорийность"];
  end.forEach(e => { const i = t.indexOf(e); if (i > -1) t = t.slice(0,i); });
  for(const m of t.matchAll(/(?<![а-яa-z])пищевая(?![а-яa-z]|\s+(?:соль|сода|добавка|кислота|клетчатка|йодированная|каменная|выварочная|поваренная)(?![а-я]))/gu)){
    if(/(?:соль|сода|кислота|клетчатка|добавка|соль поваренная)\s+$/.test(t.slice(0,m.index)) && /^\s*(?:[,;).]|$)/.test(t.slice(m.index+m[0].length))) continue;
    t=t.slice(0,m.index); break;
  }
  t=t.replace(vitaminList,(all,name,inner,plain,i,s)=>groupVitamins(name,inner||plain,s.slice(i+all.length)));
  t=t.replace(/(^|[^а-я])краситель\s*[:,]\s*(каротин[аы]?|экстракт\s+паприки)(?![а-я])/gu,"$1краситель $2");
  const dot = t.match(/[а-яa-z]{4}\.\s+[а-яa-z]/); if (dot) t = t.slice(0, dot.index + 4);   // конец перечня: «…каротины. Натуральный кофеин…»
  t = t.replace(/;/g, ",").replace(/[}\]]/g, ")");
  return t.replace(/[^a-zа-я0-9\s,\-():]/g," ").replace(/\s+/g," ").trim();
}
function splitTop(s){ // запятые на нулевой глубине скобок
  const out=[];let d=0,cur="";
  for(const c of s){ if(c==="(")d++; if(c===")")d=Math.max(0,d-1); if(c===","&&d===0){out.push(cur);cur="";} else cur+=c; }
  out.push(cur); return out.map(x=>x.trim()).filter(Boolean);
}
const functionalRoles=new Set("подсластитель|подсластители|краситель|красители|консервант|консерванты|эмульгатор|эмульгаторы|стабилизатор|стабилизаторы|антиокислитель|антиокислители|антиоксидант|антиоксиданты|регулятор кислотности|регуляторы кислотности|усилитель вкуса и аромата|усилители вкуса и аромата|загуститель|загустители|разрыхлитель|разрыхлители|фиксатор окраски|фиксаторы окраски|агент влагоудерживающий|влагоудерживающий агент".split("|"));
const PAR=new Set();
function extract(s){
  let r=[];
  for(let it of splitTop(s)){
    const c = it.indexOf(":"), p0 = it.indexOf("("); if (c > -1 && (p0 === -1 || c < p0) && it.slice(c + 1).trim()) it = it.slice(c + 1).trim();   // «категория: ингредиент»; хвостовое «:» (OCR вместо точки) не трогаем
    it = it.replace(/:/g, " ");
    const i = it.indexOf("("), j = it.lastIndexOf(")");
    const name = (i>-1 ? it.slice(0,i) : it).replace(/[()]/g,"").trim();
    if(i>-1 && functionalRoles.has(name)){
      const inner=it.slice(i+1,j>i?j:undefined);
      if(splitTop(inner).length>1 || findIng(inner.trim())){
        r=r.concat(extract(inner));
        continue;
      }
    }
    if(name) r.push(name);
    if(i>-1){ const inner = it.slice(i+1, j>i ? j : undefined); if(splitTop(inner).length>1){ PAR.add(name); r = r.concat(extract(inner)); } }
  }
  return r;
}
function match(name){
  const corrected = repairIngredient(name);
  const r = findIng(corrected);
  return r ? {name:corrected, key:r.n, category:r.c, pen:r.p, weight:r.weight ?? 100} : {name, key:null, cat:null, pen:0, unknown:true};
}
function evaluateLocal(text){
  PAR.clear(); const norm = normalize(text);
  if (norm.length < 3) throw new Error("short");
  const items = extract(norm).map(match).filter(i=>EXACT.has(i.name) || PAR.has(i.name) || !orphanAdjective.test(i.name));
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
  if(!items.length) throw new Error("none");
  const score = known.length ? Math.max(0, Math.round(100 - numerator / (100 * span))) : 0;
  return {
    score, ingredients: items.map(i=>i.name), items,
    negatives: known.filter(i=>i.pen>0).sort((a,b)=>b.pen-a.pen).slice(0,3),
    positives: known.filter(i=>i.pen===0&&!PAR.has(i.name)).slice(0,3),
    unknown: items.filter(i=>i.unknown).map(i=>i.name),
    unknownShare: items.filter(i=>i.unknown).length/items.length, raw:text, full:expandOils(text), ts:Date.now()};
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
if(tg) tg.BackButton.onClick(()=>{ if($("#profile").classList.contains("on"))closeProfilePanel(); else if($(".sheet.on"))$(".sheet.on").classList.remove("on"); else if(cur==="result")resultBack(); else if(cur==="home")homeBack(); else go("home",true); }); // с результата — к составу/истории, как стрелка на экране
$$("[data-go]").forEach(b=>b.onclick=()=>{ const t=b.dataset.go; if(t==="policy")return $("#mPol").classList.add("on"); go(t); });
$("#bBackRes").onclick=resultBack; // со «Результата» — на предыдущий экран (состав или история)
$$("[data-close]").forEach(b=>b.onclick=()=>b.closest(".modal").classList.remove("on"));
$$(".modal").forEach(m=>m.addEventListener("click",e=>{ if(e.target===m){if(m.id==="profile")closeProfilePanel();else m.classList.remove("on")} }));

function alertBox(title, body, btns){
  $("#aT").textContent=title; $("#aB").textContent=body||""; $("#aB").style.display=body?"":"none";
  const r=$("#aR"); r.innerHTML="";
  btns.forEach(([label,fn])=>{ const b=document.createElement("button"); b.className="pill"; b.textContent=label; b.onclick=()=>{ $("#mAlert").classList.remove("on"); fn&&fn(); }; r.appendChild(b); });
  $("#mAlert").classList.add("on");
}
const toText=()=>{$("#edh").hidden=true; $("#ta").value=""; updateEditor(); go("textS")}, toHome=()=>go("home");
const retryBtns=[["Ввести текст",toText],["Сделать фото",()=>$("#fCam").click()]];

/* ===== Ввод ===== */
$("#bText").onclick=toText; $("#bText").onkeydown=e=>{if(e.key==="Enter")toText()};
$("#bGal").onclick=()=>$("#fGal").click(); $("#bCam").onclick=()=>$("#fCam").click();
$("#toHist").onclick=()=>{renderHist(true);go("hist")};
const invalidChar=/[^a-zA-ZА-Яа-яЁё0-9\s,;:.()\[\]/%+–—−‑«»„“”"'-]/u;
const alphabetHint="Уберите недопустимые символы.";
// Те же обозначения, что в app/main.py. B8 есть в справочнике FoodQA.
const numberedVitamin="[bв](?:1|2|3|5|6|7|8|9|12)|[dд][23]|[kк][12]";
const vitaminLetter="[abcdehkавсденк]|pp|рр";
const vitaminCode=`(?:${numberedVitamin}|${vitaminLetter})(?![\\p{L}\\p{N}_])`;
const vitaminCodes=String.raw`${vitaminCode}(?:[\s,;/]+${vitaminCode})*`;
const repeatedCodes=String.raw`${vitaminCode}(?:[\s,;/]+(?:витамины?\s+)?${vitaminCode})*`;
const vitaminList=new RegExp(String.raw`(?<![\p{L}\p{N}_])(витамины?)(?![\p{L}\p{N}_])[\s,:;]*(?:\(\s*(${repeatedCodes})\s*\)|(${repeatedCodes}))`,"giu");
const vitaminToken=new RegExp(`^${vitaminCode}$`,"iu");
const vitaminGroup=new RegExp(`^витамины? (?:${vitaminCodes})$`,"iu");
const orphanAdjective=/^(?!(?:магний|кремний|алюминий|настой|мороженое|сурими)$)[а-я-]{3,}(?:ый|ский|ний|чий|ной|вой|той|ая|яя|ое|ее|ые|ие|ых|их|ого|его|ыми|ими)$/u;
function groupVitamins(name,codes,tail){
  const list=codes.replace(/витамины?\s+/giu,"").toUpperCase().replace(/В(?=\d)/gu,"B").split(/[\s,;/]+/);
  if(list.length>1) name="витамины";
  return name+" "+list.join(" ")+(/^\s+[a-zа-яё]/iu.test(tail)?",":"");
}
const codePattern=new RegExp(String.raw`(^|[^\p{L}\p{N}_])(?:[eе]\s?-?[0-9]{3,4}[a-dавсд]?|${numberedVitamin})(?![\p{L}\p{N}_])`,"giu");
const vitamins=new RegExp(String.raw`(^|[^\p{L}\p{N}_])витамин(?:ы|а|ов)?(?:[\s,:;/(-]+(?:${vitaminLetter}|${numberedVitamin})(?![\p{L}\p{N}_]))+`,"giu");
const badVitamin=new RegExp(String.raw`(^|[^\p{L}\p{N}_])(?:${vitaminLetter})[0-9]+(?![\p{L}\p{N}_])`,"iu");
function russianCodes(text){
  text=text.replace(/(?<![\p{L}\p{N}_@])[а-яё0@]+(?![\p{L}\p{N}_@])/giu,raw=>{
    const word=raw.replaceAll("@","а").replaceAll("0","о");
    return vocab.has(nrm(word)) || nrm(word)==="состав" ? word : raw;
  });
  return text.replace(/(^|[^\p{L}\p{N}_])[eе](\s?-?[0-9]{3,4})([a-dавсд]?)(?![\p{L}\p{N}_])/giu,
    (_,prefix,num,suffix)=>prefix+"Е"+num.replace(/[\s-]/g,"")+({a:"а",b:"в",c:"с",d:"д"}[suffix.toLowerCase()]||suffix));
}
function inputError(text){
  if(invalidChar.test(text)) return alphabetHint;
  const check=formatRomans(text,true).replace(vitamins,"$1 Е ").replace(codePattern,"$1 Е ");
  if(badVitamin.test(check)) return "Проверьте обозначение витамина. Например, B12, D3 или K2.";
  const words=check.match(/[a-zA-Zа-яА-ЯёЁ0-9]+(?:[-‑–][a-zA-Zа-яА-ЯёЁ0-9]+)*/g)||[];
  if(words.some(w=>/[a-zA-Z]/.test(w) && !/[А-Яа-яЁё]/.test(w)))
    return "Напишите английские слова по-русски. Допустимы витамин C, B12 и E211.";
  return /[А-Яа-яЁё]/.test(check) ? "" : "Введите названия ингредиентов.";
}
function updateEditor(blocked=false){
  const ta=$("#ta"), hint=$("#inputHint"), error=inputError(ta.value);
  $("#bEval").disabled=!!error;
  hint.textContent=blocked ? alphabetHint : ta.value.trim() ? error : "";
  hint.hidden=!hint.textContent;
  refresh();
}
let previousText="", previousStart=0, previousEnd=0;
const editor=$("#ta");
editor.onbeforeinput=e=>{
  if(e.isComposing) return;
  previousText=editor.value;
  previousStart=editor.selectionStart;
  previousEnd=editor.selectionEnd;
};
function acceptEdit(){
  const value=russianCodes(editor.value);
  // Отклоняем всю некорректную вставку, чтобы не потерять часть состава незаметно.
  const rejected=invalidChar.test(value) && !invalidChar.test(previousText);
  if(rejected){
    editor.value=previousText;
    editor.setSelectionRange(previousStart,previousEnd);
  }else if(value!==editor.value){
    const {selectionStart,selectionEnd}=editor;
    editor.value=value;
    editor.setSelectionRange(selectionStart,selectionEnd);
  }
  updateEditor(rejected);
}
editor.oninput=e=>{
  if(e.isComposing){clearTimeout(pt);$("#bEval").disabled=true;paint();return;}
  acceptEdit();
};
editor.oncompositionend=acceptEdit;
let flagged=[], pt;
function paint(){ let h=esc($("#ta").value); flagged.forEach(f=>{ const re=new RegExp(esc(f).replace(/[.*+?^${}()|[\]\\]/g,"\\$&").replace(/[её]/g,"[её]"),"gi"); h=h.replace(re,m=>`<span class="u">${m}</span>`)}); $("#hl2").innerHTML=h+"\n"; }
function refresh(){
  clearTimeout(pt);
  if(inputError(editor.value)){flagged=[];paint();return;}
  paint(); pt=setTimeout(async()=>{ correctEditor(true); paint(); const t=$("#ta").value;
  try{ flagged = t.trim().length<3 ? [] : API_BASE ? (await (await fetch(API_BASE+"/api/v1/scans/preview",{method:"POST",headers:H,body:JSON.stringify({text:t})})).json()).flagged : evaluateLocal(t).negatives.map(i=>i.name); }catch(e){flagged=[]}
  paint(); },450); }
function setExpanded(button,expanded){
  button.closest(".card").classList.toggle("open",expanded);
  button.setAttribute("aria-expanded",String(expanded));
  button.setAttribute("aria-label",expanded?"Свернуть":"Развернуть");
  button.querySelector("img").src="assets/icons/"+(expanded?"minus":"expand")+".png";
}
document.addEventListener("click",e=>{
  const b=e.target.closest(".xr");
  if(b)setExpanded(b,!b.closest(".card").classList.contains("open"));
});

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
    if(!d.text || d.confidence===0) throw 0;
    editor.value=russianCodes(d.text); $("#edh").hidden=false; updateEditor(); go("textS",true);
    // Оценку сами не запускаем: человек сначала проверяет распознанный текст и жмёт «Оценка».
    if(d.confidence<0.6 || d.ai_cleaned) alertBox("Проверьте текст","Мы не уверены в распознавании. Исправьте текст при необходимости и нажмите «Оценка».",[["Понятно"]]);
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
    if(isRated(res)&&res.unknownShare>0.3) alertBox("Низкая достоверность оценки","Не удалось распознать более 30% ингредиентов. Итоговая оценка может быть неточной.",[["Понятно"]]);
  }catch(e){
    const msg = e&&e.message&&e.message!=="x" ? (e.message==="none"?"Состав не распознан. Проверьте текст или введите его заново.":e.message) : "Не удалось связаться с сервером. Проверьте интернет и повторите.";
    alertBox("Не получилось оценить", msg, [["Понятно"]]);
  }finally{ $("#mLoad").classList.remove("on") }
}
$("#bEval").onclick=()=>{
  if(inputError(editor.value)){updateEditor();return;}
  correctEditor(); paint(); evaluate(editor.value);
};

const lvl=s=>s>=80?["отличный состав!","#6ba51b"]:s>=50?["средняя оценка","#e8a63a"]:["низкая оценка","#d9534f"];
const isRated=r=>r.rated!==undefined?r.rated:(r.unknownShare||0)<0.5;      // «много неизвестного» = оценку ставить нельзя (порог 0.5 — как UNRATED_SHARE на сервере)
const GRAY="#9aa5ad", STRIPES="repeating-linear-gradient(45deg,#c5ccd1 0 8px,#dfe3e6 8px 16px)";
const hs=h=>(h.rated!==undefined?h.rated:isRated(h.r||{}))?[lvl(h.score)[1],h.score+" / 100"]:[GRAY,"невозможно оценить"];
const li=a=>a.length?"<ol>"+a.map(i=>`<li>${esc(cap(i.name))}.</li>`).join("")+"</ol>":"Отсутствуют";
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])), cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
function displayComposition(r){
  const text=r.full || r.raw || r.ingredients.join(", ");
  return cap(formatRomans(text).replace(vitaminList, (_,name,group,codes)=>groupVitamins(name,group||codes,"")));
}
function showResult(r){
  if (comparison) return renderPair(comparison.first, r);
  const ok=isRated(r), part=ok&&(r.unknownShare||0)>0.3;
  let [l,c]=lvl(r.score);
  if(!ok) l=(r.unknownShare||0)>=0.999?"невозможно оценить — ни один ингредиент не найден в справочнике":"невозможно оценить — больше половины ингредиентов нет в справочнике";
  else if(part){ l+=(l.endsWith("!") ? " Но" : ", но")+" оценка приблизительная: часть состава не распознана"; }
  const col=ok?c:GRAY;
  $("#rs").textContent=ok?r.score+"/100":"—"; $("#rs").style.color=col;
  $("#rb").style.width=ok?r.score+"%":"100%"; $("#rb").style.background=ok?c:STRIPES;
  $("#bAI").style.display=ok?"":"none";                      // объяснять нечего, если оценки нет
  $("#rl").textContent=l; $("#rp").innerHTML=li(r.positives); $("#rn").innerHTML=li(r.negatives);
  $("#ru").textContent=r.unknown.length?r.unknown.join(", "):"Отсутствуют"; $("#rf").textContent=displayComposition(r);
  go("result");
  loadMatches($("#rs").closest(".card"),[r]);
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
  $("#tbl").innerHTML="<tr><th>Категория</th><th>Вес, %</th><th>Штраф</th></tr>"+
    rows.map(i=>`<tr><td>${esc(i.category)}</td><td>${esc(i.weight)}</td><td>${esc(i.min)}–${esc(i.max)}</td></tr>`).join("");
  $("#mHow").classList.add("on");
};

/* ===== Подробности от ИИ ===== */
const XRB='<button class="ci xr" aria-label="Развернуть"><img class="i" style="width:22px;height:22px" src="assets/icons/expand.png" alt=""></button>';
const blk=(c,t,a)=>`<div class="card ${c}"><h3>${t}</h3><ol>${a.map(i=>`<li><b>${esc(cap(i.name))}</b>${i.text?" – "+esc(i.text):""}</li>`).join("")}</ol>${XRB}</div>`;
const aiHtml=(p,n)=>(p.length?blk("pos","Положительные факторы:",p):"")+(n.length?blk("neg","Обратите внимание:",n):"")+`<div class="card" style="display:flex;gap:10px;align-items:center"><img class="i" style="width:34px;height:34px" src="assets/icons/warn.png" alt=""><span><b>Важно:</b> это не медицинское заключение, а аналитическая информация на основе состава продукта.</span></div>`;
async function explain(last){
  $("#aiBody").innerHTML='<i class="spin"></i> Готовим объяснение…'; $("#mAI").classList.add("on");
  try{
    let d;
    if(API_BASE){ const r=await fetch(API_BASE+"/api/v1/scans/"+last.id+"/explain",{method:"POST",headers:H}); if(!r.ok)throw 0; d=await r.json(); $("#aiBody").innerHTML=d.data?aiHtml(d.data.positives||[],d.data.negatives||[]):`<p style="margin:0">${esc(d.explanation)}</p>`; }
    else { await new Promise(r=>setTimeout(r,600));
      $("#aiBody").innerHTML=aiHtml(last.positives.map(i=>({name:i.name,category:i.category||i.cat})),last.negatives.map(i=>({name:i.name,category:i.category||i.cat}))); }
  }catch(e){ $("#mAI").classList.remove("on");
    alertBox("Объяснение временно недоступно","Языковая модель сейчас недоступна. Попробуйте позже — мы обязательно всё покажем.",[["Повторить",()=>explain(last)],["Понятно"]]); }
}
$("#bAI").onclick=()=>explain(last);

// Первый результат остаётся в памяти до отмены или выхода на главную.
let comparison = null;
const toggleCompare = $("#compareToggle");
function setCompareMenu(open) {
  toggleCompare.setAttribute("aria-expanded", String(open));
  $("#cancelCompare").hidden = !open;
}
toggleCompare.onclick = () => setCompareMenu($("#cancelCompare").hidden);
document.addEventListener("click", e => {
  if (!e.target.closest("#compareMenu")) setCompareMenu(false);
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && !$("#cancelCompare").hidden) {
    setCompareMenu(false);
    toggleCompare.focus();
  }
});

$("#compareStart").onclick = startComparison;
function startComparison() {
  comparison = {
    first: last, path: [...stack], text: editor.value,
    manual: $("#edh").hidden, scroll: $("#result").scrollTop
  };
  $("#compareMenu").hidden = false;
  go("home", true);
};

function finishComparison() {
  comparison = null;
  setCompareMenu(false);
  $("#compareMenu").hidden = true;
  $("#pair").hidden = true;
  $("#single").hidden = false;
  $("#pairContent").replaceChildren();
}

function cancelComparison() {
  const saved = comparison;
  finishComparison();
  stack.splice(0, stack.length, ...saved.path);
  editor.value = saved.text;
  $("#edh").hidden = saved.manual;
  updateEditor();
  last = saved.first;
  go("result", true);
  loadMatches($("#rs").closest(".card"),[last]);
  $("#result").scrollTop = saved.scroll;
}
$("#cancelCompare").onclick = cancelComparison;

function resultBack() {
  if (comparison) {
    setCompareMenu(false);
    return go("home", true);
  }
  go(stack.pop() || "home", true);
}
function homeBack() {
  if (comparison) cancelComparison();
  else go("welcome", true);
}
$("#home [data-go=welcome]").onclick = homeBack;
$("#pairHome").onclick = () => {
  finishComparison();
  stack.length = 0;
  go("home", true);
};

function renderPair(first, second) {
  const products = [first, second];
  const columns = render => '<div class="columns">' +
    products.map((r,i) => '<div aria-label="Состав ' + (i+1) + '">' + render(r,i) + '</div>').join("") + '</div>';
  const block = (title, cls, render) =>
    `<div class="card ${cls}"><h3>${title}</h3>${columns(render)}${XRB}</div>`;
  const factors = items => items.length ? "<ol>" + items.map(item => {
    const category = item.category || item.cat;
    return `<li>${esc(cap(item.name))}${category ? " — " + esc(category) : ""}.</li>`;
  }).join("") + "</ol>" : "Отсутствуют";
  const rating = (r,i) => {
    const [label,color] = lvl(r.score);
    const ok = isRated(r);
    return `<div class="pairHeading"><strong>Состав №${i+1}</strong>
      <button type="button" class="ci removeProduct" aria-label="Убрать состав №${i+1} из сравнения">
        <img src="assets/icons/close-sm.png" alt="">
      </button></div>
      <b style="color:${ok ? color : GRAY}">${ok ? r.score+"/100" : "—"}</b>
      <div class="bar"><i style="width:${ok ? r.score : 100}%;background:${ok ? color : STRIPES}"></i></div>
      ${ok ? cap(label) : "Невозможно оценить"}${ok && r.unknownShare > .3 ? "<br>Оценка приблизительная" : ""}`;
  };
  $("#pairContent").innerHTML =
    '<div class="card pairScores">' + columns(rating) + '</div>' +
    block("Положительные факторы:", "pos", r => factors(r.positives)) +
    block("Отрицательные факторы:", "neg", r => factors(r.negatives)) +
    block("Неизвестные ингредиенты:", "", r => r.unknown.length ? esc(r.unknown.join(", ")) : "Отсутствуют") +
    block("Полный состав:", "", r => esc(displayComposition(r)));
  $$(".pairScores .removeProduct").forEach((button, i) => {
    button.onclick = () => {
      if (i === 0) {
        // Второй продукт становится основой новой пары.
        finishComparison();
        last = second;
        showResult(second);
      } else {
        cancelComparison();
      }
      startComparison();
    };
  });
  $("#pairAI").hidden = !products.some(isRated);
  $("#pairAI").onclick = () => alertBox("Подробности от ИИ", "Выберите состав", products.flatMap((r,i) =>
    isRated(r) ? [["Состав №"+(i+1), () => explain(r)]] : []
  ).concat([["Назад"]]));
  $("#single").hidden = true;
  $("#pair").hidden = false;
  go("result", true);
  loadMatches($(".pairScores"),products);
}


/* ===== История (сервер; без API_BASE — localStorage) ===== */
const KEY="foodqa_hist"; let shown=5, open=new Set();
const lload=()=>{try{return JSON.parse(localStorage.getItem(KEY)||"[]")}catch(e){return[]}};
const store=a=>{try{localStorage.setItem(KEY,JSON.stringify(a))}catch(e){}};
function save(r){ if(API_BASE || r.unknownShare===1)return; const a=lload(); a.unshift({ts:r.ts,score:r.score,list:r.raw||r.ingredients.join(", "),r}); store(a); }
async function hload(){ if(!API_BASE)return lload(); const r=await fetch(API_BASE+"/api/v1/history?limit=50",{headers:H}); if(!r.ok)throw 0; return (await r.json()).items; }
async function hdel(h){ if(API_BASE)await fetch(API_BASE+"/api/v1/history/"+h.id,{method:"DELETE",headers:H}); else store(lload().filter(x=>x.ts!==h.ts)); }
async function hopen(h){
  const version=++historyVersion;
  try{
    let result=h.r;
    if(API_BASE){
      const response=await fetch(API_BASE+"/api/v1/history/"+h.id,{headers:H});
      if(!response.ok)throw new Error();
      result=await response.json();
    }
    if(version!==historyVersion||cur!=="hist")return;
    last=result;
    showResult(last);
  }catch{
    if(version===historyVersion&&cur==="hist")
      alertBox("Не получилось открыть","Повторите попытку позже.",[["Понятно"]]);
  }
}
const fmt=t=>{const d=new Date(t),p=n=>String(n).padStart(2,"0");return `${p(d.getDate())}.${p(d.getMonth()+1)}.${d.getFullYear()} (${p(d.getHours())}:${p(d.getMinutes())})`};
let historyVersion=0;
async function renderHist(reset){
  const version=++historyVersion;
  if(reset){shown=5;open=new Set()}
  let a=[]; try{a=await hload()}catch(e){ if(version!==historyVersion)return; $("#hl").innerHTML='<div class="card">Не удалось загрузить историю. Повторите позже.</div>'; return; }
  if(version!==historyVersion)return;
  const entries=[];
  const key=h=>h.id||h.ts; if(reset&&a[0])open.add(key(a[0]));
  const el=$("#hl"); el.innerHTML=a.length?"":'<div class="card">Пока пусто. Проверьте состав — результат появится здесь.</div>';
  const vis=a.slice(0,Math.min(shown,8));
  vis.forEach(h=>{
    const o=open.has(key(h)), d=document.createElement("div"); d.className="card hi";
    d.innerHTML=`<div class="h"><span><b>Дата:</b> ${fmt(h.ts)}</span><span><button class="ci ex" aria-label="${o?"Свернуть":"Развернуть"}"><img class="i" src="assets/icons/${o?"minus":"expand"}.png" alt=""></button> <button class="ci x" aria-label="Удалить"><img class="i" src="assets/icons/close-sm.png" alt=""></button></span></div>`+(o?`<div><b>Оценка:</b> <span style="color:${hs(h)[0]};font-weight:800">${hs(h)[1]}</span></div><div class="historyMatches"></div><div><b>Список ингредиентов:</b> ${esc(h.list)}</div><button class="pill sm" style="align-self:flex-start">Открыть</button>`:"");
    d.querySelector(".ex").onclick=()=>{o?open.delete(key(h)):(open.size>=2&&open.delete([...open][0]),open.add(key(h)));renderHist()};
    d.querySelector(".x").onclick=async()=>{await hdel(h);renderHist()};
    const ob=d.querySelector(".pill"); if(ob) ob.onclick=()=>hopen(h);
    el.appendChild(d);
    entries.push({id:h.id,row:d});
  });
  historyMatches(entries);
  $("#bMore").style.display=a.length>vis.length&&shown<8?"":"none";
}
$("#bMore").onclick=()=>{shown+=5;renderHist()};
$("#bClear").onclick=()=>alertBox("Вы точно хотите очистить всю историю?","",[["Нет"],["Да",async()=>{ if(API_BASE)await fetch(API_BASE+"/api/v1/history",{method:"DELETE",headers:H}); else store([]); renderHist(true)}]]);
