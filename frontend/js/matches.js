function reasonsHtml(matches){
  const labels={allergen:"Аллерген",restriction:"Ограничение",unwanted:"Нежелательно"};
  return matches.map(item=>{
    const lines=item.reasons.map(reason=>
      `<div>${labels[reason.kind]} — ${esc(reason.name.toLowerCase())}</div>`).join("");
    const same=item.reasons.some(reason=>nrm(reason.name)===nrm(item.name));
    return `<div class="reason">${same?"":`<b>${esc(cap(item.name))}</b>`}${lines}</div>`;
  }).join("");
}

function matchColumn(data,pair){
  if(data.state==="loading")return "Проверяем состав…";
  if(data.state==="unknown")return "Проверить состав не удалось";
  if(data.state==="empty")return "";
  if(data.state!=="checked")return "Совпадения недоступны";
  const n=data.matches.length;
  if(!n&&!pair)return "Совпадений не найдено";
  return (pair?`<b>Найдено компонентов: ${n}</b>`:"")+reasonsHtml(data.matches);
}

function verdict(results){
  if(results.length!==2||results.some(r=>r.state!=="checked"))return "";
  const [a,b]=results.map(r=>r.matches.length);
  if(a===b)return a===0?"Совпадений не найдено":"Совпадений поровну";
  return "Меньше совпадений у состава №"+(a<b?1:2);
}

function drawMatches(card,results){
  card.hidden=results.every(x=>x.state==="empty");
  if(card.hidden)return;
  const pair=results.length===2;
  const positive=results.some(x=>x.matches?.length);
  card.classList.toggle("warning",positive);
  const columns=results.map(x=>`<div>${matchColumn(x,pair)}</div>`).join("");
  const conclusion=verdict(results);
  card.innerHTML=`<h3>Совпадения с профилем</h3><div class="${pair?"columns":"individual"}">${columns}</div>`+
    (conclusion?`<div class="verdict">${conclusion}</div>`:"")+(positive?XRB:"");
  if(positive&&card.classList.contains("open"))setExpanded(card.querySelector(".xr"),true);
}

// Новый узел на каждый показ. Ответы прошлой проверки не меняют текущий экран.
function loadMatches(anchor,products){
  if(!API_BASE)return;
  const card=document.createElement("div");
  card.className="card matches";
  card.setAttribute("aria-live","polite");
  anchor.parentElement.querySelector(".matches")?.remove();
  anchor.after(card);
  const results=products.map(r=>({state:r.id?"loading":r.unknownShare===1?"unknown":"unavailable"}));
  drawMatches(card,results);
  products.forEach(async(r,i)=>{
    if(!r.id)return;
    try{
      const data=await personalRequest("scans/"+r.id+"/matches");
      if(data.state==="checked"&&!Array.isArray(data.matches))throw new Error();
      results[i]=data;
    }catch{
      results[i]={state:"unavailable"};
    }
    if(card.isConnected)drawMatches(card,results);
  });
}

async function historyMatches(entries){
  if(!API_BASE||!entries.length)return;
  let results;
  try{
    results=await personalRequest("history/matches","POST",entries.map(x=>x.id));
  }catch{results={}}
  for(const {id,row} of entries){
    if(!row.isConnected)continue;
    const data=results[id];
    if(data?.matches?.length){
      const icon=new Image();
      icon.src="assets/icons/warn.png";
      icon.alt="Есть совпадения с профилем";
      icon.width=22;
      row.querySelector(".h").firstElementChild.after(icon);
    }
    const detail=row.querySelector(".historyMatches");
    if(!detail||data?.state==="empty")continue;
    if(data?.matches?.length){
      detail.innerHTML=`<b>Совпадения с профилем</b><div>Найдено компонентов: ${data.matches.length}</div>`+
        reasonsHtml(data.matches);
    }else if(data?.state!=="checked")detail.textContent="Совпадения недоступны";
  }
}
