'use strict';
const pages = {home:'Обзор',students:'Студенты',journal:'Журнал',labs:'Задания',works:'Работы',groups:'Группы'};
async function load(id=data?.group || 0){
  data=await api('state?group='+id);
  group=data.groups.find(g=>g.id===data.group);
  selectedDay=selectedDay || data.today;
  month=month || data.today.slice(0,7);
  dirty=false;
  render();
}
function render(){
  $('#nav').innerHTML=Object.entries(pages).map(([id,name])=>
    `<button data-act="page:${id}" ${page===id?'aria-current="page"':''}>${icon(id)}${name}</button>`).join('');
  $('#mode').textContent=data.demo?'Демонстрация':data.telegram?'Telegram':'На компьютере';
  demoLink(false);
  $('#groupPicker').innerHTML=group?`<span class="muted hide">Группа</span><select id="group" aria-label="Группа">${data.groups.map(g=>
    `<option value="${g.id}" ${g.id===group.id?'selected':''}>${esc(g.code)} · ${esc(g.course)}</option>`).join('')}</select>`:'ИТ-курсы';
  if(!group){
    content.innerHTML=`<section class="card empty"><h2>Создайте первую группу</h2>Введите шифр курса и список студентов или загрузите таблицу через /students в боте.<br>${controls('newgroup','students')}</section>`;
    return;
  }
  content.innerHTML=({home,students,journal,labs,works,groups})[page]();
  if(page==='students') htmx.process(content);
}
function stat(label,value,note,glyph,color,target){
  return `<button class="card stat" data-act="page:${target}"><div class="row">${label}<span class="symbol ${color}">${icon(glyph,21)}</span></div>
    <div class="count">${value}<small>${note}</small></div></button>`;
}
function trend(){
  const points=data.trend.slice(-period);
  if(!points.length) return empty('Заполните журнал, чтобы увидеть график.');
  const x = i=>points.length===1 ? 265 : 45+i*450/(points.length-1);
  const y = rate=>193-rate*1.72;
  const coords=points.map((point,i)=>[x(i),y(point.rate)]);
  let path='M'+coords[0].join(' ');
  for(let i=1;i<coords.length;i++){
    const [a,b]=coords[i-1],[c,d]=coords[i],mid=(a+c)/2;
    path+=` C${mid},${b} ${mid},${d} ${c},${d}`;
  }
  const grid=[0,25,50,75,100].map(n=>`<text x="0" y="${y(n)+4}">${n}%</text><path d="M45 ${y(n)}H495" stroke="var(--line)" stroke-dasharray="4 4"/>`).join('');
  const dots=points.map((point,i)=>{
    const label=dateText(point.day)+' · '+percent(point.rate);
    return `<circle cx="${x(i)}" cy="${y(point.rate)}" r="5" tabindex="0" role="button" aria-label="${label}" data-act="date:${point.day}" fill="var(--accent)"><title>${label}</title></circle>
      ${i%Math.ceil(points.length/6)===0?`<text x="${x(i)}" y="221" text-anchor="middle">${dateText(point.day).slice(0,5)}</text>`:''}`;
  }).join('');
  return `<svg class="chart" viewBox="0 0 520 230" aria-label="График посещаемости по датам">
    <defs><linearGradient id="tint" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#8175ff" stop-opacity=".32"/><stop offset="1" stop-color="#8175ff" stop-opacity=".02"/></linearGradient></defs>
    ${grid}<path d="${path} L${x(points.length-1)} 193 H${x(0)}Z" fill="url(#tint)"/>
    <path d="${path}" fill="none" stroke="var(--accent)" stroke-width="3.5"/>${dots}</svg>`;
}
function labRow(lab){
  return `<button class="deadline" data-act="edit:${lab.id}"><span class="date">${lab.deadline.slice(8)}<span>${months[+lab.deadline.slice(5,7)-1]}</span></span>
    <span>${esc(lab.title)}<small>${lab.number} · ${esc(group.course)}${lab.deadline===data.today?' · Сегодня':''}</small></span>${icon('right',16)}</button>`;
}
function home(){
  const next=data.labs.filter(l=>l.deadline>=data.today).slice(0,3);
  const registered=data.students.filter(s=>s.registered).length;
  const passed=data.students.reduce((n,s)=>n+s.passed,0);
  const total=data.students.length*data.labs.length;
  const day=format(data.today,{weekday:'long',day:'numeric',month:'long',year:'numeric'});
  return title('Обзор группы',day[0].toUpperCase()+day.slice(1),button('report','Отчёт Excel','export'))+
    `<div class="grid">
      ${stat('Студенты',data.students.length,registered+' в боте','students','','students')}
      ${stat('Посещаемость',percent(data.average),data.trend.length+' зан.','trend','green','journal')}
      ${stat('Сдано работ',passed,'из '+total,'file','orange','works')}
    </div>
    <div class="grid split">
      <section class="card"><div class="row"><h2>Посещаемость</h2><select id="period" aria-label="Число занятий">${[5,10,20].map(n=>`<option value="${n}" ${n===period?'selected':''}>${n} занятий</option>`).join('')}</select></div>
      ${trend()}</section>
      <section class="card"><div class="row"><h2>Ближайшие сроки</h2>${button('page:labs','Все','right','link')}</div>
      ${next.map(labRow).join('') || empty('Нет ближайших сроков.')}</section>
    </div>`+workTable(true);
}
function who(name){
  const initials=name.split(' ').slice(0,2).map(x=>x[0]).join('');
  return `<span class="who"><span class="avatar">${esc(initials)}</span><span>${esc(name)}</span></span>`;
}
function search(){return '<input id="search" type="search" placeholder="Поиск по фамилии" aria-label="Поиск по фамилии">'}
function workTable(short){
  const list=short?data.works.slice(0,5):data.works;
  return `<section class="card table"><div class="row"><h2>${short?'Последние работы':'Все попытки'}</h2>${short?button('page:works','Все работы','right','link'):search()}</div>
    ${list.length?`<table><thead><tr><th>Студент</th><th>Задание</th><th class="hide">Дата сдачи</th><th>Статус</th><th aria-label="Скачать архив"></th></tr></thead><tbody>
    ${list.map(w=>`<tr data-name="${esc(w.name)}"><td>${who(w.name)}</td><td>${w.number}<small class="mobileBrand">${dateText(w.time)}</small></td><td class="hide">${dateText(w.time)} · ${w.time.slice(11,16)}</td>
    <td><button class="reviewBtn" data-act="review:${w.id}"><span class="badge ${w.result==='Зачтено'?'green':w.result==='На доработку'?'orange':'blue'}">${esc(w.result)}${w.grade?' · '+w.grade:''}</span><small>${w.late?'Опоздание':'В срок'} · Проверить</small></button></td>
    <td><button class="link" data-act="work:${w.id}" title="Получить ZIP" aria-label="Получить ZIP">${icon('export',17)}</button></td></tr>`).join('')}
    </tbody></table><div id="noRows" class="empty" hidden>Ничего не найдено</div>`:empty('Пока нет сданных работ.')}</section>`;
}
function works(){
  return title('Работы',`Все отправки группы ${esc(group.code)}, включая повторные`,button('report','Отчёт Excel','export'))+workTable(false);
}
function students(){
  return title('Студенты',`Группа ${esc(group.code)} · ${esc(group.course)}`,controls('people','students'))+
    `<section class="card table"><div class="row"><h2>Список · ${data.students.length}</h2>${search()}</div>
    <table><thead><tr><th>Студент</th><th>Работы</th><th>Явка</th><th class="hide">Пропуски</th><th>В боте</th></tr></thead><tbody>
    ${data.students.map(s=>`<tr data-name="${esc(s.name)}"><td><button class="person" hx-get="/api/profile/${group.id}/${s.id}" hx-target="#dialog">${who(s.name)}${icon("right",14)}</button></td><td>${s.passed} / ${data.labs.length}</td><td>${percent(s.rate)}</td>
    <td class="hide">${s.missed}</td><td><span class="badge ${s.registered?'green':'orange'}">${s.registered?'Да':'Нет'}</span></td></tr>`).join('')}</tbody></table>
    <div id="noRows" class="empty" hidden>Ничего не найдено</div></section>`;
}
function groups(){
  return title('Группы','Выберите группу для перехода к её обзору',controls('newgroup','students'))+
    '<div class="actions addCourse">'+button('course','Добавить дисциплину для '+esc(group.code),'plus','link')+'</div>'+
    `<div class="grid groups">${data.groups.map(g=>`<button class="card group" aria-pressed="${g.id===data.group}" data-act="group:${g.id}">
    <span class="row"><span class="symbol">${icon('groups')}</span>${icon('right')}</span>
    <h2>${esc(g.code)} · ${esc(g.course)}</h2><small>Студентов — ${g.total}</small></button>`).join('')}</div>`;
}
function journal(){
  roster=new Set(data.marks[selectedDay] || []);
  return title('Журнал',data.marks[selectedDay]?'Изменение сохранённых отметок':'Новое занятие',
    `<input type="date" id="day" aria-label="Дата занятия" value="${selectedDay}">`)+
    `<section class="card table"><div class="row"><h2>Группа ${esc(group.code)}</h2><div class="actions">${button('all','Отметить всех','','link')}${button('none','Снять все','','link')}</div></div>
    ${data.students.map(s=>`<label class="check">${who(s.name)}<input type="checkbox" value="${s.id}" ${roster.has(s.id)?'checked':''}></label>`).join('')}</section>
    <footer class="row card"><b id="total">Пришли ${roster.size} из ${data.students.length}</b>${button('save','Сохранить','check')}</footer>`;
}
function labs(){
  const first=new Date(month+'-01T12:00:00');
  const days=new Date(first.getFullYear(), first.getMonth()+1,0).getDate();
  const dates=data.labs.filter(l=>l.deadline.startsWith(month));
  const shown=filterDay?dates.filter(l=>l.deadline===filterDay):dates;
  const label=format(month+'-01',{month:'long',year:'numeric'});
  let calendar='<span></span>'.repeat((first.getDay()+6)%7);
  for(let i=1;i<=days;i++){
    const day=month+'-'+pad(i);
    const has=dates.some(l=>l.deadline===day);
    calendar+=`<button data-act="filter:${day}" class="cell ${day===filterDay?'chosen':''} ${day===data.today?'now':''} ${has?'has':''}">${i}${has?'<i></i>':''}</button>`;
  }
  return title('Задания','Календарь сроков группы '+esc(group.code),controls('lab','labs'))+
    `<div class="grid split"><section class="card"><div class="row"><button class="icon" aria-label="Предыдущий месяц" data-act="prev">${icon('left')}</button>
    <h2>${label[0].toUpperCase()+label.slice(1)}</h2><button class="icon" aria-label="Следующий месяц" data-act="next">${icon('right')}</button></div>
    <div class="calendar">${'Пн Вт Ср Чт Пт Сб Вс'.split(' ').map(d=>'<small>'+d+'</small>').join('')}${calendar}</div>${button('clear','Показать весь месяц','','link')}</section>
    <section class="card"><h2>${filterDay?dateText(filterDay):'Сроки за месяц'}</h2>${shown.map(labRow).join('')||empty('Нет заданий на выбранные даты.')}</section></div>`;
}
function controls(action,kind){
  return '<div class="actions">'+button('import:'+kind,'Загрузить таблицу','file','secondary')+
    button(action,'Добавить','plus')+'</div>';
}
function showImport(kind){
  const students=kind==='students';
  const columns=students?'group, full_name, course_code':'course_code, lab_number, title, deadline';
  const hint=students?'Подойдут CSV или XLSX. Столбец course_code необязателен. Дубликаты будут пропущены.':
    'Загрузите CSV. При совпадении номера обновятся сроки и темы во всех группах курса.';
  dialog.innerHTML=`<div class="row"><h2>${students?'Список студентов':'Дедлайны'}</h2>
    <button class="icon" data-act="close" aria-label="Закрыть">${icon('close')}</button></div>
    <p>${hint}</p><p>${columns}</p>
    <form><label>Файл до 10 МБ<input type="file" accept="${students?'.xlsx,.csv':'.csv'}" required></label>
    <p id="error" role="alert"></p><button class="btn" type="submit">Загрузить</button></form>`;
  dialog.showModal();
  $('form').onsubmit=event=>{
    event.preventDefault();
    run(async()=>{
      const file=$('form input').files[0];
      if(!file || file.size>10*1024*1024)throw new Error('Выберите таблицу до 10 МБ.');
      const result=await api('import/'+kind+'?filename='+encodeURIComponent(file.name),file);
      dialog.close();
      page=students?'groups':'labs';
      if(!students && result.month){month=result.month;filterDay=''}
      notice(result.message);
      await load();
    });
  };
}
function showForm(action, id){
  const creating=action==='newgroup';
  const assignment=action==='lab'||action==='edit';
  let heading, fields;
  if(assignment){
    const lab=data.labs.find(l=>l.id===+id);
    const number=Math.max(0,...data.labs.map(l=>+l.number.slice(3)))+1;
    heading=lab?'Изменить задание':'Новое задание';
    fields=`<label>Номер<input name="lab_number" value="${lab?.number || 'lab'+pad(number)}" ${lab?'readonly':''} required></label>
      <label>Тема<input name="title" value="${esc(lab?.title || '')}" maxlength="200" required></label>
      <label>Срок сдачи<input name="deadline" type="date" value="${lab?.deadline || filterDay || (month===data.today.slice(0,7)?data.today:month+'-01')}" required></label>
      <small>Только для группы ${esc(group.code)}. Статусы уже принятых работ сохранятся.</small>`;
  } else {
    heading=creating?'Новая группа':'Добавить студентов';
    fields=creating?`<label>Группа<input name="group" placeholder="09-615" maxlength="24" required></label>
      <label>Шифр дисциплины<input name="course_code" value="PY" maxlength="12" required></label>`:
      `<p>${esc(group.code)} · ${esc(group.course)}</p>`;
    fields+='<label>ФИО, по одному в строке<textarea name="names" placeholder="Иванов Иван Иванович" required></textarea></label><small>До 500 студентов. Начните с фамилии.</small>';
  }
  dialog.innerHTML=`<div class="row"><h2>${heading}</h2><button aria-label="Закрыть" data-act="close">${icon('close')}</button></div>
    <form>${fields}<p id="error" role="alert"></p><button class="btn" type="submit">Сохранить</button></form>`;
  dialog.showModal();
  $('form').onsubmit=async event=>{
    event.preventDefault();
    if(busy) return;
    const values=Object.fromEntries(new FormData(event.target));
    const route=assignment?'lab':creating?'group':'people';
    if(assignment){
      values.title=values.title.trim();
      if(id) values.id=+id;
    }else{
      values.names=values.names.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
      if(!creating) Object.assign(values,{group:group.code,course_code:group.course});
    }
    await run(async()=>{
      const result=await api(route,{group_id:data.group,...values});
      dialog.close();
      if(creating) page='students';
      if(assignment){page='labs';month=values.deadline.slice(0,7);filterDay=''}
      await load(result.group || data.group);
      notice(result.message);
    });
  };
}
function editDetails(action,id){
  const work=data.works.find(w=>w.id===id);
  const review=action==='review';
  const options=(list,current)=>list.map(v=>`<option value="${v}" ${v===current?'selected':''}>${v||'Без оценки'}</option>`).join('');
  const fields=review?`
    <p>${esc(work.name)} · ${work.number} · ${dateText(work.time)} ${work.time.slice(11,16)}</p>
    <label>Статус проверки<select name="result">${options(['На проверке','Зачтено','На доработку'],work.result)}</select></label>
    <label>Оценка<select name="grade">${options(['',5,4,3,2],work.grade)}</select></label>
    <label>Комментарий студенту<textarea name="comment" maxlength="1000" placeholder="Что получилось и что исправить">${esc(work.comment)}</textarea></label>`
    :`<p>Группа ${esc(group.code)}. Студенты общие, работы и журнал отдельные.</p>
    <label>Шифр дисциплины<input name="code" maxlength="12" placeholder="SQL" required></label>`;
  dialog.innerHTML=`<div class="row"><h2>${review?'Проверка работы':'Новая дисциплина'}</h2><button aria-label="Закрыть" data-act="close">${icon('close')}</button></div>
    <form>${fields}<p id="error" role="alert"></p><button class="btn" type="submit">Сохранить</button></form>`;
  dialog.showModal();
  dialog.querySelector('form').onsubmit=event=>{
    event.preventDefault();
    const values=Object.fromEntries(new FormData(event.target));
    if(review) Object.assign(values,{work_id:id,revision:work.revision,grade:values.grade?+values.grade:null});
    run(async()=>{
      const saved=await api(action,{group_id:data.group,...values});
      dialog.close();
      if(!review)page='labs';
      await load(saved.group || data.group);
      notice(saved.message);
    });
  };
}
function leave(){
  return !dirty || confirm('Выйти из журнала без сохранения изменений?');
}
function count(){
  const initial=data.marks[selectedDay]||[];
  dirty=roster.size!==initial.length || initial.some(id=>!roster.has(id));
  $('#total').textContent='Пришли '+roster.size+' из '+data.students.length;
}
async function act(code){
  const [action,value]=code.split(':');
  switch(action){
    case 'theme':
      const dark=!document.documentElement.classList.contains('dark');
      localStorage.setItem('theme',dark?'dark':'light');setTheme(dark);break;
    case 'refresh': if(leave()){await load();notice('Данные обновлены')}break;
    case 'group':
      if(leave()){page='home';filterDay='';await load(+value);window.scrollTo(0,0)}break;
    case 'page': case 'date':
      if(!leave()) break;
      page=action==='date'?'journal':value;
      if(action==='date') selectedDay=value;
      if(page==='labs'){month=data.today.slice(0,7);filterDay=''}
      dirty=false;render();window.scrollTo(0,0);break;
    case 'all': case 'none':
      document.querySelectorAll('.check input').forEach(el=>el.checked=action==='all');
      roster=new Set(action==='all'?data.students.map(s=>s.id):[]);count();break;
    case 'save':
      if(!roster.size && !confirm('Отметить всех отсутствующими?')) break;
      const result=await api('marks',{group_id:data.group,day:selectedDay,roster:data.students.map(s=>s.id),
        previous:data.marks[selectedDay] || null,present:[...roster]});
      await load();notice(result.message);break;
    case 'prev': case 'next':
      const date=new Date(month+'-01T12:00:00');
      date.setMonth(date.getMonth()+(action==='next'?1:-1));
      month=date.getFullYear()+'-'+pad(date.getMonth()+1);filterDay='';render();break;
    case 'filter': filterDay=filterDay===value?'':value;render();break;
    case 'clear':filterDay='';render();break;
    case 'work': case 'report':
      const file=await api(action+'/'+data.group+(value?'/'+value:''),{});
      if(file)notice(file.message);break;
    case 'import': showImport(value);break;
    case 'review': case 'course': editDetails(action,+value);break;
    case 'newgroup': case 'people': case 'lab': case 'edit': showForm(action,value);break;
    case 'close':dialog.close();break;
  }
}
document.addEventListener('htmx:configRequest',event=>{
  Object.assign(event.detail.headers,headers);
});
document.addEventListener('htmx:afterSwap',event=>{
  if(event.detail.target===dialog && !dialog.open) dialog.showModal();
});
document.addEventListener('htmx:responseError',event=>{
  notice(event.detail.xhr.status===403?'Откройте панель заново из Telegram.':'Не удалось открыть карточку. Обновите список.');
});
document.addEventListener('htmx:sendError',()=>notice('Сервер недоступен.'));
document.addEventListener('click',event=>{
  const target=event.target.closest('[data-act]');
  if(target)run(()=>act(target.dataset.act));
});
document.addEventListener('keydown',event=>{
  if(event.target.matches('circle') && event.key==='Enter')run(()=>act(event.target.dataset.act));
});
document.addEventListener('change',event=>{
  const el=event.target;
  if(el.id==='group'){
    const id=el.value;
    el.value=data.group;
    run(()=>act('group:'+id));
  } else if(el.id==='day'){
    if(el.value && leave()){selectedDay=el.value;dirty=false;render()}else el.value=selectedDay;
  } else if(el.matches('.check input')){
    if(el.checked)roster.add(+el.value);else roster.delete(+el.value);
    count();
  } else if(el.id==='period'){period=+el.value;render()}
});
document.addEventListener('input',event=>{
  if(event.target.id!=='search')return;
  const query=event.target.value.trim().toLowerCase();
  let visible=0;
  document.querySelectorAll('tr[data-name]').forEach(row=>{
    row.hidden=!row.dataset.name.toLowerCase().includes(query);
    if(!row.hidden)visible++;
  });
  if($('#noRows'))$('#noRows').hidden=visible>0;
});
window.addEventListener('beforeunload',event=>{
  if(dirty){event.preventDefault();event.returnValue=true}
});
run(()=>load());
