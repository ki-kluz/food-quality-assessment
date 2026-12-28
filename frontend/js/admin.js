const params=new URLSearchParams(location.search);
const demo=location.protocol==='file:';
const tg=window.Telegram?.WebApp;
const source=demo?window.INGREDIENTS:[];
let busy=false;
async function api(path,body,method=body?'POST':'GET'){
  const r=await fetch('/api/v1/admin/'+path,{
    method, cache:'no-store', body:JSON.stringify(body),
    headers:{'Content-Type':'application/json','X-Telegram-Init-Data':tg?.initData||'','X-Dev-User':params.get('dev')||''}
  });
  const result=await r.json().catch(()=>({}));
  if(!r.ok){
    if([401,403].includes(r.status)&&!path.startsWith('users/')) denied(result.detail);
    throw new Error(typeof result.detail==='string'?result.detail:r.status===422?'Проверьте заполнение полей':'Не удалось выполнить запрос');
  }
  return result;
}
function denied(message){
  modal.close();
  $('nav').hidden=true;
  view.innerHTML='<div class="highlight">'+esc(message||'Нет доступа')+'</div>';
}
async function refresh(tab){
  if(demo)return;
  if(tab==='stats'){
    stats=(await api('stats')).map(({total,users,name,count,labels,values},i)=>{
      const step=i===2?4:3;
      const max=step*Math.ceil(Math.max(1,...values)/step);
      const ticks=labels.filter((_,k)=>k%Math.ceil(labels.length/5)===0||k===labels.length-1);
      return [total,users,name?title(name):'—',count,['часам','дням','месяцам'][i],max,ticks,values,labels];
    });
  }else if(tab==='users'){
    people=(await api('users')).map(x=>({...x,id:Number(x.id)}));
  }else{
    const data=await api('catalog');
    categories=data.categories;items=data.items;
    for(const key of ['allergens','restrictions']){
      features[key]=data[key].map(({id,name})=>({id,n:name}));
    }
  }
}
const $ = s => document.querySelector(s);
const view = $('#view'), modal = $('dialog');
const esc = v => String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const title = s => esc(s[0].toUpperCase()+s.slice(1));
const norm = s => s.trim().toLowerCase().replaceAll('ё','е').replace(/^е[ -]?(?=\d)/,'e');
const fmt = n => n.toLocaleString('ru-RU');
const button = (act,label,cls='',attrs='') => `<button type="button" data-act="${act}" class="${cls}" ${attrs}>${label}</button>`;
const closeButton = button('close','','clear','aria-label="Закрыть"');
const search = (id,hint,val='') => `<div class="search"><input id="${id}" placeholder="${hint}" aria-label="${hint}" value="${esc(val)}">${button('clear','','clear',`aria-label="Очистить" ${val?'':'hidden'}`)}</div>`;
const segment = (act,labels,selected) => '<div class="switch">'+labels.map((v,i)=>button(act,v,'',`data-i="${i}" aria-pressed="${selected===i}"`)).join('')+'</div>';
const actions = (act,label,cls='primary') => `<div class="row footer">${['save','saveCat'].includes(act)
  ? button('resetForm','Сбросить','action') : button('close','Отмена','action')}${button(act,label,'action '+cls)}</div>`;
const field = (id,label,value='') => `<label><b>${label}</b><input id="${id}" value="${esc(value)}" maxlength="255" placeholder="Введите название" required></label>`;
const number = (id,label,value='') => `<input type="number" step="any" min="0" max="100" id="${id}" aria-label="${label}" placeholder="${label}" value="${value}">`;
let categories = [...new Set(source.map(x=>x.c))].map((n,id)=>({id,n,w:100}));
const featured = [1,4,54,62,103,115,130];
let items = source.map(({n,c,a,p},i)=>({
  id:i+1,n,p,cats:[categories.find(x=>x.n===c).id],aliases:[...a],
  code:/^e\d/i.test(n)?n.toUpperCase():''
}));
if(demo)items = [...featured.map(id=>items[id-1]),...items.filter(x=>!featured.includes(x.id))];
let nextId=items.length+1;
let people = Array.from({length:12},(_,i)=>({id:100000001+i,me:i===3,blocked:i===5}));
let stats = [
  [128,47,'Сахар',32,'часам',12,['00','06','12','18','23'],[3,2,1,0,1,1,2,4,6,5,7,9,12,8,6,4,6,7,10,11,9,7,5,2]],
  [3645,826,'E211',720,'дням',180,['01','08','15','22','30'],[78,87,117,142,107,91,120,132,114,82,94,111,130,165,144,107,120,150,93,105,98,120,132,144,177,128,110,122,151,126]],
  [29395,4183,'Сахар',6304,'месяцам',4000,['Янв','Апр','Июл','Окт','Дек'],[1000,1450,1200,2050,2650,2345,2900,3050,2800,3330,3150,3470]]
];
let page='stats', period=0, query='', userQuery='', catQuery='', limit=7;
let selecting=false, selected=new Set(), filter={ids:[],lo:'',hi:'',range:false};
let draft, choices, range, toastTimer;
function notify(msg='Изменения применены'){
  const out=$('output');
  out.textContent=msg; out.hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>out.hidden=true,2000);
}
document.addEventListener('pointerdown',e=>{
  const tip=view.querySelector('.bar-tip');
  if(tip&&!e.target.closest('.bars button'))tip.hidden=true;
});
function showStats(){
  const [total,users,name,count,unit,max,labels,values,axis]=stats[period];
  const steps=period===2?4:3;
  const sum=values.reduce((a,b)=>a+b,0);
  let running=0;
  const bars=values.map((v,i)=>{
    const y=!demo?v:Math.round((running+v)*total/sum)-Math.round(running*total/sum);
    running+=v;
    if(!y)return '<span class="empty-bar" aria-hidden="true"></span>';
    const label=axis?axis[i]:String(period?i+1:i).padStart(2,'0');
    const when=period===0?label+':00–'+label+':59':period===1?(axis?label:label+' число'):
      title(new Intl.DateTimeFormat('ru',{month:'long'}).format(new Date(2000,Number(label.slice(0,2))-1,1)))+
      (axis?' 20'+label.slice(3):'');
    const word={one:'оценка',few:'оценки',many:'оценок'}[new Intl.PluralRules('ru').select(y)];
    return `<button type="button" aria-label="${esc(when)} · ${fmt(y)} ${word}"><i style="height:${100*y/max}%"></i></button>`;
  }).join('');
  view.innerHTML=`<div class="stats">${segment('period',['За день','За месяц','За всё время'],period)}
    <div class="counts"><div><strong>${fmt(total)}</strong>Оценки</div><div><strong>${fmt(users)}</strong>Пользователи</div></div>
    <div class="panel" style="min-height:auto"><h3>Оценки по ${unit}</h3>
    <div class="chart"><div class="grid">${Array.from({length:steps+1},(_,i)=>`<div><span>${fmt(max-i*max/steps)}</span></div>`).join('')}</div>
    <div class="bars">${bars}<span class="bar-tip" aria-hidden="true" hidden></span></div><div class="ticks">${labels.map(l=>`<span>${l}</span>`).join('')}</div></div></div>
    <div class="highlight"><h3>Чаще всего снижает оценку</h3><div class="spread"><strong>${name}</strong>${count?'В '+fmt(count)+' из '+fmt(total):'Пока нет штрафов'}</div></div></div>`;
  const plot=view.querySelector('.bars'), tip=plot.querySelector('.bar-tip');
  function reveal(bar){
    tip.textContent=bar.getAttribute('aria-label');
    tip.hidden=false;
    const center=bar.offsetLeft+bar.offsetWidth/2;
    tip.style.left=Math.max(0,Math.min(center-tip.offsetWidth/2,plot.clientWidth-tip.offsetWidth))+'px';
    tip.style.bottom=Math.min(plot.clientHeight,bar.firstElementChild.offsetHeight+7)+'px';
  }
  for(const bar of plot.querySelectorAll('button')){
    bar.onpointerenter=e=>{if(e.pointerType==='mouse')reveal(bar)};
    bar.onpointerleave=e=>{if(e.pointerType==='mouse')tip.hidden=true};
    bar.onfocus=bar.onclick=()=>reveal(bar);
    bar.onblur=()=>tip.hidden=true;
    bar.onkeydown=e=>{if(e.key==='Escape')tip.hidden=true};
  }
}
function show(){
  $('main').scrollTop=0;
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.act===(page==='categories'?'list':page)));
  if(page==='stats') return showStats();
  if(page==='list'){
    const active=filter.ids.length||filter.lo!==''||filter.hi!=='';
    view.innerHTML=`<div class="row">${search('query','ID или ингредиент',query)}${button('filter','Фильтры','action '+(active?'primary':''),'style="flex:none"')}</div>
      <div class="tools"><b id="total"></b>${button('categories','Категории и веса','action')}</div>
      <div class="panel ingredients" id="table"></div>
      <div class="row footer">${selecting?button('cancelDelete','Отмена','action'):button('add','+ Добавить','action primary')}${button('delete','Удалить','action danger')}</div>`;
  } else if(page==='users'){
    view.innerHTML=search('userQuery','Поиск по tgID',userQuery)+'<div class="panel people" id="table"></div>';
  } else {
    view.innerHTML=`<div class="panel categories"><div class="caption"><h2>Категории и веса</h2>${button('list','','clear','aria-label="К ингредиентам"')}</div>
      ${search('catQuery',`Поиск по ${categories.length} категориям`,catQuery)}<div id="table"></div></div>
      <div class="row footer">${button('list','Назад','action')}${button('newCat','+ Категория','action primary')}</div>`;
  }
  drawTable();
}
function tag(id){
  const n=categories.find(c=>c.id===id)?.n||'Без категории';
  const tint={'консерванты':1,'масла и жиры':2,'подсластители и сахара':3,'молочные':0,'добавки прочие':3}[n]??id%4;
  return `<span class="tag t${tint}">${title(n)}</span>`;
}
function drawTable(keep=false){
  const box=$('#table'), scroll=keep?box.querySelector('.table')?.scrollTop:0;
  let rows,head;
  if(page==='list'){
    const q=norm(query);
    const hits=items.filter(x=>(!q||String(x.id)===q||[x.n,x.code,...x.aliases].some(s=>norm(s).includes(q)))&&
      (!filter.ids.length||x.cats.some(id=>filter.ids.includes(id)))&&
      (filter.lo===''||x.p>=+filter.lo)&&(filter.hi===''||x.p<=+filter.hi));
    $('#total').textContent=selecting?'Выбрано · '+selected.size:(hits.length===items.length?'Всего':'Найдено')+' · '+hits.length;
    const del=$('[data-act=delete]');
    del.disabled=selecting&&!selected.size;
    del.textContent=selecting?'Удалить ('+selected.size+')':'Удалить';
    head=['ID','Ингредиент','Категория','Штраф'];
    rows=hits.map(x=>button('edit',`<span>${selecting?(selected.has(x.id)?'☑':'☐'):x.id}</span><b>${title(x.n)}</b><span>${x.cats.map(tag).join('')}</span><b>${x.p}</b>${q&&x.aliases.length?`<small>${title(x.aliases.find(a=>norm(a).includes(q))||x.aliases[0])}</small>`:''}`,'line',`data-i="${x.id}" ${selecting?'aria-pressed="'+selected.has(x.id)+'"':''}`));
  } else if(page==='users'){
    head=['tgID','Статус','Роль'];
    rows=people.filter(x=>String(x.id).includes(userQuery.trim())).map(x=>`<div class="account">
      <div class="line person"><b>${x.id}</b><span class="${x.blocked?'blocked':''}">${x.blocked?'Заблокирован':'Активен'}</span><div>${x.me||x.admin?'Администратор':'Пользователь'}</div></div>
      ${!x.me&&!x.blocked&&(demo||x.can_manage_role)?button('role',x.admin?'Снять права администратора':'Назначить админом','action '+(x.admin?'danger':'ok'),`data-i="${x.id}"`):''}
      ${x.me?'<p>Ваша учётная запись</p>':x.admin?'':button('block',x.blocked?'Снять ограничение':'Заблокировать доступ','action '+(x.blocked?'ok':'danger'),`data-i="${x.id}"`)}</div>`);
  } else {
    head=['Категория','Вес, %'];
    rows=categories.filter(x=>norm(x.n).includes(norm(catQuery))).sort((a,b)=>a.n.localeCompare(b.n,'ru')).map(x=>
      button('editCat',`<span>${title(x.n)}</span><b>${x.w}</b>`,'line',`data-i="${x.id}"`));
  }
  box.innerHTML=`<div class="table"><div class="line head">${head.map(h=>'<span>'+h+'</span>').join('')}</div>
    ${rows.length?rows.slice(0,limit).join(''):`<div class="empty"><h3>Ничего не найдено</h3>${button('reset',page==='list'?'Очистить поиск и фильтры':'Очистить поиск','link')}</div>`}</div>
    ${rows.length>limit?button('more','<span>•••</span>','more','aria-label="Показать ещё"'):''}`;
  box.querySelector('.table').scrollTop=scroll||0;
}
function popup(name,html,extra=''){
  modal.innerHTML=(name?`<div class="caption"><h2 id="heading">${name}</h2>${extra}${closeButton}</div>`:'')+html+'<div role="alert" class="error"></div>';
  if(!modal.open) modal.showModal();
  modal.scrollTop=0;
}
function error(msg){
  $('.error').textContent=msg;
  $('.error').scrollIntoView({block:'nearest'});
}
function confirmAction(name,description,label,act,id='',ok=false){
  popup('',`<div class="confirm"><h2 id="heading">${name}</h2><b>${description}</b>${actions(act,label,ok?'ok':'danger')}</div>`);
  modal.dataset.id=id;
}
const features={allergens:[],restrictions:[]};
const groups=['cats','allergens','restrictions'];
const labels=['Категории','Аллергены','Ограничения'];
const hints=['Поиск по категориям','Поиск аллергенов','Поиск ограничений'];
let activeGroup, queries;
function options(){
  return !$('#picker')||activeGroup===0 ? categories : features[groups[activeGroup]];
}
function choiceBox(){
  return `<div class="spread"><b>Категории</b><span id="selectedCount"></span></div>
    <div style="margin-top:9px">${search('catSearch','Поиск по категориям')}</div><div class="choices"></div>`;
}
function drawChoices(){
  const q=norm($('#catSearch').value);
  $('.choices').innerHTML=options().filter(c=>norm(c.n).includes(q)).sort((a,b)=>a.n.localeCompare(b.n,'ru')).map(c=>
    `<label class="check"><input type="checkbox" value="${c.id}" ${choices.has(c.id)?'checked':''}>${title(c.n)}</label>`).join('');
  countChoices();
}
function countChoices(){ $('#selectedCount').textContent='Выбрано · '+choices.size }
function filterDialog(){
  range=filter.range; choices=new Set(filter.ids);
  popup('Фильтры',choiceBox()+`<hr><div class="spread"><b>Базовый штраф</b>0–100</div>
    <div id="bounds" style="margin-top:14px"></div><hr>
    <div class="row">${button('resetFilter','Сбросить','action')}${button('apply','Применить','action primary')}</div>`);
  drawChoices(); drawBounds(filter.lo,filter.hi);
}
function drawBounds(lo='',hi=''){
  $('#bounds').innerHTML=segment('range',['Равно','Диапазон'],+range)+
    `<div class="row" style="margin:15px 0 8px">${number('lo',range?'От':'Штраф',lo)}${range?number('hi','До',hi):''}</div>
    <small>${range?'Обе границы включены':'Только указанное значение'}</small>`;
}
function categoryDialog(x){
  draft=x?{...x}:{n:'',w:100};
  popup(x?'Изменить категорию':'Новая категория',field('name','Название',x?titleRaw(x.n):'')+
    `<div class="field">Вес категории, %${number('weight','Вес',draft.w)}</div><small>Допустимый вес от 0 до 100 %</small>
    <hr><b id="weightNote">${x?'Текущий вес · '+x.w+' %':'Начальный вес можно изменить'}</b>
    <p>${x?'Изменятся только будущие оценки.':'Вес учитывается при расчёте оценки.'}</p>`+actions('saveCat',x?'Сохранить':'Добавить'));
  $('#name').maxLength=100;
}
function titleRaw(s){return s?s[0].toUpperCase()+s.slice(1):''}
function ingredientDialog(x){
  activeGroup=0; queries=['','',''];
  draft=x?{...x,aliases:[...x.aliases]}:{n:'',cats:[],aliases:[],code:'',p:''};
  popup(x?'Редактирование':'Новый ингредиент',field('name','Название',titleRaw(draft.n))+
    `<div id="groups">${segment('group',labels,0)}</div>
    ${button('pick','','pick','aria-label="Выбрать категории"')}
    <div id="picker" hidden class="picker"></div>
    <div class="field"><div><b>Базовый штраф</b><small>От 0 до 100</small></div>${number('penalty','0–100',draft.p)}</div>
    <hr><label class="spread"><b>Е-добавка</b><input type="checkbox" class="toggle" id="additive" ${draft.code?'checked':''}></label>
    <label class="field" id="codeField" ${draft.code?'':'hidden'}><b>Е-код</b><input id="code" type="text" maxlength="16" placeholder="E211" value="${esc(draft.code)}"></label>
    <hr><b>Синонимы</b><div id="aliases"></div>
    <div class="search"><input id="alias" maxlength="255" placeholder="Добавить синоним">${button('alias','+','link','style="position:absolute;right:2px;font-size:23px" aria-label="Добавить синоним"')}</div>`+
    actions('save',x?'Сохранить':'Добавить'),x?'<small>ID '+x.id+'</small>':'');
  drawPicked(); drawAliases();
}
function drawPicked(){
  const label=labels[activeGroup].toLowerCase();
  $('.pick').setAttribute('aria-label','Выбрать '+label);
  $('.pick').innerHTML=(draft[groups[activeGroup]]||[]).map(id=>activeGroup===0 ? tag(id) :
    `<span class="tag t3">${title(options().find(x=>x.id===id).n)}</span>`).join('')||'Выберите '+label;
  $('#picker').hidden=true;
}
function openPicker(){
  choices=new Set(draft[groups[activeGroup]]);
  $('#picker').innerHTML=search('catSearch',hints[activeGroup],queries[activeGroup])+
    '<div class="choices"></div><div class="spread"><small>Можно выбрать несколько</small><b id="selectedCount"></b></div>'+
    button('done','Готово','action primary','style="margin-top:10px;width:100%"');
  $('#picker').hidden=false;
  drawChoices();
}
function drawAliases(){
  $('#aliases').innerHTML=draft.aliases.map((a,i)=>`<div class="spread alias">${title(a)}${button('removeAlias','','clear',`data-i="${i}" aria-label="Убрать синоним"`)}</div>`).join('')||'<p>Укажите другие названия ингредиента</p>';
}
function addAlias(){
  const val=$('#alias').value.trim();
  if(!val) return true;
  if(draft.aliases.some(a=>norm(a)===norm(val))||norm(val)===norm($('#name').value)){
    error('Такое название уже указано'); return false;
  }
  draft.aliases.push(val); $('#alias').value=''; drawAliases(); return true;
}
async function saveIngredient(){
  const n=$('#name').value.trim(), code=$('#additive').checked?norm($('#code').value).toUpperCase():'';
  if(!n) return error('Введите название ингредиента');
  if(items.some(x=>x.id!==draft.id&&norm(x.n)===norm(n))) return error('Ингредиент с таким названием уже есть');
  if(!draft.cats.length) return error('Выберите категорию');
  if(!$('#penalty').value||!$('#penalty').checkValidity()) return error('Укажите штраф от 0 до 100');
  if($('#additive').checked&&!/^E\d{3,4}[A-Z]?$/.test(code)) return error('Укажите Е-код, например E211');
  if(!addAlias()) return;
  Object.assign(draft,{n,code,p:+$('#penalty').value});
  const saved=demo?draft:await api('ingredient',draft);
  if(draft.id) items[items.findIndex(x=>x.id===draft.id)]=saved;
  else {items.unshift(demo?{...draft,id:nextId++}:saved);resetList()}
  if(draft.id){
    const row = `[data-act="edit"][data-i="${draft.id}"]`;
    const top = $(row)?.getBoundingClientRect().top;
    const mainScroll = $('main').scrollTop;
    modal.close();
    drawTable(true);
    $('main').scrollTop = mainScroll;
    const updated = $(row);
    if(updated && top != null){
      $('.table').scrollTop += updated.getBoundingClientRect().top - top;
      updated.focus({preventScroll:true});
    }
  }else{
    modal.close();
    show();
  }
  notify();
}
function resetList(){
  filter={ids:[],lo:'',hi:'',range:false};query='';limit=7;
}
function changePage(next){
  page=next; limit=page==='users'?4:7; selecting=false; selected.clear(); show();
}
document.addEventListener('input',e=>{
  const el=e.target, v=el.value;
  if(el.closest('.search')?.querySelector('.clear')) el.nextElementSibling.hidden=!v;
  if(el.closest('dialog')) $('.error').textContent='';
  if(el.id==='query'||el.id==='catQuery'||el.id==='userQuery'){
    if(el.id==='query') query=v;
    if(el.id==='catQuery') catQuery=v;
    if(el.id==='userQuery') userQuery=v;
    limit=page==='users'?4:7; drawTable();
  }
  if(el.id==='catSearch'){
    if($('#picker')) queries[activeGroup]=v;
    drawChoices();
  }
  if(el.id==='additive') $('#codeField').hidden=!el.checked;
  if(el.id==='weight'&&draft.id!=null) $('#weightNote').textContent='Было '+draft.w+' % → станет '+v+' %';
  if(el.closest('.choices')){
    if(el.checked) choices.add(+v); else choices.delete(+v);
    if($('#picker')){
      draft[groups[activeGroup]]=[...choices];
      drawPicked();
      $('#picker').hidden=false;
    }
    countChoices();
  }
});
document.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&e.target.id==='alias'){e.preventDefault();addAlias()}
});
modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');
  if(!b||busy)return;
  busy=true;
  try {await handleClick(b)}
  catch(err){if(modal.open)error(err.message);else notify(err.message)}
  finally{busy=false}
});
async function handleClick(b){
  const act=b.dataset.act, id=Number(b.dataset.i);
  switch(act){
    case 'stats':case 'list':case 'categories':case 'users':await refresh(act);return changePage(act);
    case 'period':period=id;return showStats();
    case 'more':{
      const table=$('.table'),old=table.scrollHeight;
      limit+=page==='users'?4:7;drawTable(true);
      $('.table').scrollTop=old-39;return;
    }
    case 'clear':{
      const input=b.previousElementSibling;
      input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));input.focus();return;
    }
    case 'close':return modal.close();
    case 'reset':if(page==='list')resetList();else if(page==='users')userQuery='';else catQuery='';return show();
    case 'filter':return filterDialog();
    case 'range':if(range!==!!id){range=!!id;drawBounds($('#lo').value)}return;
    case 'resetFilter':filter={ids:[],lo:'',hi:'',range:false};limit=7;modal.close();return show();
    case 'apply':{
      const lo=$('#lo'),hi=range?$('#hi'):lo;
      if(!lo.checkValidity()||!hi.checkValidity())return error('Штраф должен быть от 0 до 100');
      if(lo.value&&hi.value&&+lo.value>+hi.value)return error('Начало диапазона больше конца');
      filter={ids:[...choices],lo:lo.value,hi:hi.value,range};limit=7;modal.close();return show();
    }
    case 'newCat':return categoryDialog();
    case 'editCat':return categoryDialog(categories.find(c=>c.id===id));
    case 'saveCat':{
      const n=$('#name').value.trim(),w=$('#weight');
      if(!n)return error('Введите название категории');
      if(categories.some(x=>x.id!==draft.id&&norm(x.n)===norm(n)))return error('Такая категория уже есть');
      if(!w.value||!w.checkValidity())return error('Укажите вес от 0 до 100');
      const i=draft.id==null?categories.length:categories.findIndex(c=>c.id===draft.id);
      const data={id:draft.id,n,w:+w.value};
      categories[i]=demo?{...data,id:i}:await api('category',data);catQuery=n;modal.close();show();return notify();
    }
    case 'add':return ingredientDialog();
    case 'edit':
      if(!selecting)return ingredientDialog(items.find(x=>x.id===id));
      if(selected.has(id))selected.delete(id);else selected.add(id);
      return drawTable(true);
    case 'resetForm':
      return $('#picker') ? ingredientDialog(items.find(x=>x.id===draft.id))
        : categoryDialog(categories.find(x=>x.id===draft.id));
    case 'group':{
      const expanded=!$('#picker').hidden;
      activeGroup=id;
      $('#groups').innerHTML=segment('group',labels,id);
      drawPicked();
      if(expanded) openPicker();
      return;
    }
    case 'pick':return $('#picker').hidden ? openPicker() : drawPicked();
    case 'done':return drawPicked();
    case 'alias':return addAlias();
    case 'removeAlias':draft.aliases.splice(id,1);return drawAliases();
    case 'save':return saveIngredient();
    case 'cancelDelete':selecting=false;selected.clear();return show();
    case 'delete':
      if(!selecting){selecting=true;return show()}
      return confirmAction('Удалить ингредиенты?', 'Выбрано записей · '+selected.size+'<br>'+items.filter(x=>selected.has(x.id)).slice(0,3).map(x=>title(x.n)).join(', ')+(selected.size>3?'…':''),'Удалить','remove');
    case 'remove':
      if(!demo)await api('remove',[...selected]);
      items=items.filter(x=>!selected.has(x.id));modal.close();changePage('list');return notify();
    case 'role':{
      const x=people.find(p=>p.id===id);
      return confirmAction(x.admin?'Снять права администратора?':'Назначить админом?',
        'tgID '+id,x.admin?'Снять права':'Назначить','saveRole',id,!x.admin);
    }
    case 'saveRole':{
      const x=people.find(p=>p.id===+modal.dataset.id);
      const admin=!x.admin;
      if(!demo)await api('users/'+x.id+'/role',{admin},'PUT');
      x.admin=admin;
      modal.close();
      drawTable(true);
      return notify(admin?'Администратор назначен':'Права сняты');
    }
    case 'block':{
      const x=people.find(p=>p.id===id);
      if(!x.me)confirmAction(x.blocked?'Снять ограничение?':'Заблокировать доступ?','tgID '+id,x.blocked?'Разблокировать':'Заблокировать','toggleBlock',id,x.blocked);
      return;
    }
    case 'toggleBlock':{
      const x=people.find(p=>p.id===+modal.dataset.id);
      if(!x.me&&!x.admin){
        if(!demo)await api('users/'+x.id,{blocked:!x.blocked},'PUT');
        x.blocked=!x.blocked;
        // The server also recalculates can_manage_role after unblocking.
        if(!demo&&!x.blocked){
          modal.close();
          drawTable(true);
          await refresh('users');
          return drawTable(true);
        }
      }
      modal.close();drawTable(true);return;
    }
  }
}
async function init(){
  if(!demo){
    document.title='Панель администратора · FoodQA';
    tg?.ready();tg?.expand();
    $('nav').hidden=true;
    view.textContent='Загрузка…';
    try {await refresh('stats')} catch(err){denied(err.message);return}
    $('nav').hidden=false;
  }
  show();
}
init();
