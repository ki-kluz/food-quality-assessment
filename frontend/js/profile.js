async function personalRequest(path, method="GET", data){
  if(!API_BASE) throw new Error("Нет подключения к серверу");
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),15000);
  try{
    const response=await fetch(API_BASE+"/api/v1/"+path,{
      headers:H, cache:"no-store", method, body:JSON.stringify(data), signal:controller.signal
    });
    if(!response.ok) throw new Error("Не удалось получить данные");
    return await response.json();
  }finally{clearTimeout(timeout)}
}

const profilePanel=$("#profile"), settings=$("#settings");
const profileGroups=[
  ["allergens","Аллергены","Поиск аллергенов"],
  ["restrictions","Ограничения","Поиск ограничений"],
  ["unwanted","Нежелательные ингредиенты","Название или E-код"]
];
let profileSession=null;

function closeProfilePanel(){
  if(profileSession?.saving)return;
  profileSession=null;
  profilePanel.classList.remove("on");
  $("#home").inert=false;
  settings.replaceChildren();
  $("#bProfile").focus({preventScroll:true});
}
document.addEventListener("keydown",e=>{
  if(profileSession && e.key==="Escape")closeProfilePanel();
});
$("#closeProfile").onclick=closeProfilePanel;
$("#bProfile").hidden=!API_BASE;
$("#bProfile").onclick=async()=>{
  setCompareMenu(false);
  const session=profileSession={};
  $("#home").inert=true;
  profilePanel.classList.add("on");
  $("#closeProfile").focus();
  $("#profile .sc").scrollTop=0;
  settings.textContent="Загружаем настройки…";
  loadStats("month");
  try{
    const data=await personalRequest("profile");
    if(session!==profileSession)return;
    drawSettings(data,session);
  }catch{
    if(session===profileSession)settings.textContent="Не удалось загрузить настройки. Откройте профиль ещё раз.";
  }
};

function searchKey(value){
  return nrm(value).replace(/^[еe]\s*-?\s*(?=\d)/,"e").replace(/^(e\d+)([авсд])$/,(_,n,c)=>n+"abcd"["авсд".indexOf(c)]);
}
function ingredientLabel(item){
  const code=item.code;
  if(!code)return cap(item.name);
  const name=code.toLowerCase()===item.name ? item.aliases.find(x=>!/^е?e?\d/i.test(x)) : item.name;
  return code+(name?" — "+cap(name):"");
}

function drawSettings(data,session){
  const {user,selected}=data;
  settings.innerHTML=`<div class="identity"><span class="avatar" aria-hidden="true"></span>
    <div><strong>${esc(user.first_name||"Профиль")}</strong>${user.username?"<br>@"+esc(user.username):""}</div></div>`;
  if(user.photo_url?.startsWith("https://")){
    const image=new Image();
    image.alt="";
    image.referrerPolicy="no-referrer";
    if(profileSession===session){
      const avatar=settings.querySelector(".avatar");
      image.onload=()=>avatar.replaceWith(image);
      image.src=user.photo_url;
    }
  }
  const draft={};
  for(const [key,label,hint] of profileGroups){
    const picked=draft[key]=new Set(selected[key]);
    const group=document.createElement("details");
    group.className="preference";
    group.name="profileGroup";
    group.innerHTML=`<summary><span>${label}</span><b></b></summary>
      <input type="search" maxlength="255" placeholder="${hint}" aria-label="${hint}">
      <div class="options"></div>
      <div class="row"><button class="pill reset">Сбросить</button><button class="pill apply">Сохранить</button></div>
      <div role="alert"></div>`;
    settings.append(group);
    const input=group.querySelector("input"), list=group.querySelector(".options");
    const count=()=>{
      const badge=group.querySelector("b");
      badge.textContent=picked.size;
      badge.setAttribute("aria-label","Выбрано · "+picked.size);
    };
    const rows=data[key].map(item=>({
      ...item, label:ingredientLabel(item)+(item.archived?" (в архиве)":""),
      terms:[item.name,item.code||"",...item.aliases||[]].map(searchKey)
    }));
    function draw(){
      const q=searchKey(input.value);
      const visible=rows.filter(x=>x.terms.some(t=>t.includes(q)))
        .sort((a,b)=>Number(picked.has(b.id))-Number(picked.has(a.id)));
      list.innerHTML=visible.map(x=>`<label><input type="checkbox" value="${x.id}" ${picked.has(x.id)?"checked":""}>${esc(x.label)}</label>`).join("")||"Ничего не найдено";
      list.scrollTop=0;
      count();
    }
    group.ontoggle=()=>{
      if(group.open){
        settings.querySelectorAll("details[open]").forEach(other=>{if(other!==group)other.open=false});
        draw();
      }
    };
    input.oninput=draw;
    list.onchange=e=>{
      const box=e.target;
      if(box.checked)picked.add(+box.value);else picked.delete(+box.value);
      count();
    };
    group.querySelector(".reset").onclick=()=>{picked.clear();input.value="";draw()};
    group.querySelector(".apply").onclick=async()=>{
      const body=Object.fromEntries(Object.entries(draft).map(([k,v])=>[k,[...v]]));
      const error=group.querySelector('[role="alert"]');
      error.textContent="";
      session.saving=settings.inert=$("#closeProfile").disabled=true;
      try{
        await personalRequest("profile","PUT",body);
        for(const [k] of profileGroups)data[k]=data[k].filter(x=>!x.archived||draft[k].has(x.id));
        data.selected=body;
        drawSettings(data,session);
      }catch{
        error.textContent="Не удалось сохранить настройки. Проверьте выбор и повторите попытку.";
      }finally{
        session.saving=settings.inert=$("#closeProfile").disabled=false;
      }
    };
    count();
  }
}

$$(".periods button").forEach(b=>b.onclick=()=>loadStats(b.dataset.period));
async function loadStats(period){
  const session=profileSession, token=session.stats=Symbol();
  const summary=$("#summary");
  $$(".periods button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.period===period));
  summary.style.minHeight=summary.offsetHeight+"px";
  summary.textContent="Загружаем статистику…";
  try{
    const tz=Intl.DateTimeFormat().resolvedOptions().timeZone||"Europe/Moscow";
    const stats=await personalRequest("profile/stats?"+new URLSearchParams({period,tz}));
    if(session!==profileSession||token!==session.stats)return;
    summary.innerHTML=stats.total ? statisticsHtml(stats,period) :
      '<div class="card empty"><h3>Оценок пока нет</h3>Проверьте состав продукта на главном экране. Здесь появятся средний балл и график оценок.</div>';
  }catch{
    if(session===profileSession&&token===session.stats)summary.textContent="Не удалось загрузить статистику. Нажмите на период ещё раз.";
  }finally{
    if(session===profileSession&&token===session.stats)summary.style.minHeight="";
  }
}

function statisticsHtml({total,average,bars,ranges,category,ingredient},period){
  const unit={day:"часам",month:"дням",all:"месяцам"}[period];
  const max=2*Math.ceil(Math.max(...bars.map(x=>x.count))/2);
  const frequent=(label,item)=>`<div class="frequency"><b>${label}</b>${item?
    `<span>${esc(cap(item.name))}</span><span>в ${item.count} из ${total}</span>`:"—"}</div>`;
  const ticks=new Set([0,1,2,3,4].map(i=>Math.round((bars.length-1)*i/4)));
  const tickLabel=label=>period==="all" ? new Date(2000,Number(label.slice(0,2))-1)
    .toLocaleString("ru",{month:"short"}).replace(".","") : label;
  return `<div class="totals"><div><strong>${total}</strong>Оценки</div><div><strong>${average}/100</strong>Средний балл</div></div>
    <div class="card"><h3>Оценки по ${unit}</h3>
      <div class="graph"><div class="axis"><span>${max}</span><span>${max/2}</span><span>0</span></div>
      <div class="bars">${bars.map(({label,count},i)=>`<div title="${label} · ${count}" aria-label="${label} · ${count}">
        <i style="height:${100*count/max}%"></i>${ticks.has(i)?`<small>${tickLabel(label)}</small>`:""}</div>`).join("")}</div></div>
    </div>
    <div class="card"><h3>Распределение оценок</h3>
    ${ranges.map((count,i)=>`<div class="range"><b>${["80–100","50–79","0–49"][i]}</b><div><i style="width:${count*100/total}%"></i></div><b>${count}</b></div>`).join("")}</div>
    ${frequent("Частая категория добавок",category)}${frequent("Чаще всего снижает оценку",ingredient)}`;
}
