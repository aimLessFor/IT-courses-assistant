 'use strict';
const pages = {home:'Обзор',labs:'Задания',journal:'Журнал',works:'Материалы'};
let filter='all';
const done = lab => lab.attempts.length > 0;
const overdue = lab => !done(lab) && lab.deadline < data.today;
const clock = value => dateText(value)+' · '+value.slice(11,16);

async function load(course=data?.course){
  data=await api('student/state'+(course?'?course='+encodeURIComponent(course):''));
  demoLink(true);
  $('#mode').textContent=data.demo?'Демонстрация':'Telegram';
  $('#groupPicker').textContent=data.registered?data.group+' · '+data.course:'ИТ-курсы';
  if(data.courses?.length>1){
    $('#groupPicker').innerHTML=`<span>${esc(data.group)}</span><select id="course" aria-label="Дисциплина">${data.courses.map(c=>`<option ${c===data.course?'selected':''}>${esc(c)}</option>`).join('')}</select>`;
    $('#course').onchange=event=>{
      const next=event.target.value;
      event.target.value=data.course;
      filter='all';
      run(()=>load(next));
    };
  }
  render();
}
function render(){
  if(!data.registered){
    $('#nav').innerHTML='';
    content.innerHTML=`<section class="card signup">
      <span class="symbol">${icon('students')}</span><h1>Регистрация</h1>
      <p>Введите данные из списка преподавателя. Кабинет будет привязан к вашему аккаунту Telegram.</p>
      <form id="signup">
        <label>Группа<input name="group" placeholder="09-615" maxlength="24" required></label>
        <label>Фамилия, имя и отчество<input name="name" placeholder="Иванов Иван Иванович" maxlength="100" required></label>
        <p id="error" role="alert"></p>
        <button class="btn" type="submit">Зарегистрироваться</button>
      </form></section>`;
    return;
  }
  $('#nav').innerHTML=Object.entries(pages).map(([id,name])=>
    `<button data-act="page:${id}" ${page===id?'aria-current="page"':''}>${icon(id)}${name}</button>`).join('');
  content.innerHTML=({home,labs,journal,works})[page]();
}

function task(lab){
  const first=lab.attempts.at(-1);
  const status=first?first.result+(first.grade?' · '+first.grade:''):overdue(lab)?'Срок прошёл':
    lab.deadline===data.today?'Сегодня':'К сдаче';
  const color=first?.result==='Зачтено'?'green':overdue(lab)||first?.result==='На доработку'?'orange':'blue';
  return `<button class="task" data-act="task:${lab.number}">
    <span class="symbol ${color}">${icon(first?'check':'file')}</span>
    <span class="taskName">${esc(lab.title)}<small>${lab.number} · до ${dateText(lab.deadline)}</small></span>
    <span class="badge ${color}">${status}</span>${icon('right',16)}</button>`;
}
function home(){
  const pending=data.labs.filter(l=>!done(l));
  const upcoming=pending.filter(l=>!overdue(l));
  const next=upcoming[0] || pending[0];
  const total=data.labs.length;
  const count=total-pending.length;
  const rate=total?Math.round(count*100/total):0;
  const recent=data.labs.filter(done).sort((a,b)=>
    b.attempts[b.attempts.length-1].time.localeCompare(a.attempts[a.attempts.length-1].time));
  return title(esc(data.name),data.demo?'Демонстрация · кабинет студента':'Личный кабинет студента')+
    `<div class="grid intro">
      <section class="card progress">
        <div><h2>Сдано работ</h2><strong>${count} из ${total}</strong>
        <span>${pending.length?'Осталось сдать — '+pending.length:total?'Все задания сданы':'Заданий пока нет'}</span></div>
        <svg viewBox="0 0 100 100" aria-label="Прогресс ${rate}%"><circle cx="50" cy="50" r="42" stroke="#ffffff40" />
          <circle cx="50" cy="50" r="42" pathLength="100" stroke="white" stroke-dasharray="${rate} 100" transform="rotate(-90 50 50)"/>
          <text x="50" y="56" text-anchor="middle" fill="white">${rate}%</text></svg>
      </section>
      <button class="card score" data-act="page:journal"><span class="row"><span>Посещаемость</span>${icon('right',18)}</span>
        <strong>${percent(data.rate)}</strong><small>Посещено — ${data.visits} · пропущено — ${data.missed}</small></button>
    </div>
    <div class="grid split"><section class="card">
       <div class="row"><h2>Осталось сдать</h2>${button('page:labs','Все задания','right','link')}</div>
       ${[...upcoming,...pending.filter(overdue)].slice(0,4).map(task).join('') || empty(total?'Все задания сданы.':'Преподаватель ещё не добавил задания.')}
       ${next?button('task:'+next.number,'Сдать '+next.number,'file'):''}
    </section>
    <section class="card"><div class="row"><h2>Материалы</h2>${button('page:works','Все','right','link')}</div>
    ${data.materials.slice(0,1).map(material).join('')||empty('Здесь появятся сообщения преподавателя.')}</section></div>
    ${recent.length?'<section class="card"><h2>Последние работы</h2>'+recent.slice(0,3).map(task).join('')+'</section>':''}`;
}
function labs(){
  const cases={all:'Все',pending:'К сдаче',late:'Просрочено',done:'Сдано',revise:'На доработку'};
  const list=data.labs.filter(l=>({all:true,pending:!done(l),late:overdue(l),done:done(l),revise:l.attempts.at(-1)?.result==='На доработку'})[filter]);
  return title('Задания','Откройте задание, чтобы сдать работу или посмотреть попытки.')+
    `<div class="filters">${Object.entries(cases).map(([id,text])=>button('filter:'+id,text,'',filter===id?'btn':'secondary')).join('')}</div>
    <section class="card">${list.map(task).join('')||empty('Нет заданий по этому фильтру.')}</section>`;
}
function journal(){
  return title('Мой журнал','Посещаемость · '+percent(data.rate))+
    `<section class="card"><h2>Посещено — ${data.visits} · пропущено — ${data.missed}</h2>
    ${data.marks.map(m=>`<div class="task">${icon('journal')}<span class="taskName">${dateText(m.day)}</span>
      <span class="badge ${m.present?'green':'orange'}">${m.present?'Присутствие':'Пропуск'}</span></div>`).join('')||empty('Занятий пока нет.')}</section>`;
}
function material(m){
  const body=esc(m.body).replace(/https?:\/\/[^\s<>]+/gi, url=>`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`);
  return `<article><small>${clock(m.time)}</small><h3>${esc(m.title)}</h3><p>${body}</p>
    ${m.attachment?button('material:'+m.id,'Получить файл в Telegram','export','link'):''}</article>`;
}
function works(){
  return title('Материалы','Сообщения преподавателя, доставленные вам в Telegram')+
    '<section class="card">'+(data.materials.map(material).join('')||empty('Сообщений пока нет.'))+'</section>';
}

function openTask(number){
  const lab=data.labs.find(l=>l.number===number);
  const history=lab.attempts.map((a,i)=>`<li>Попытка ${i+1} · ${a.late?'Опоздание':'В срок'}<small>${clock(a.time)} · ${esc(a.result)}${a.grade?' · оценка '+a.grade:''}</small>${a.comment?`<p class="feedback">${esc(a.comment)}</p>`:''}</li>`);
  dialog.innerHTML=`<div class="row"><h2>${esc(lab.title)}</h2><button class="icon" data-act="close" aria-label="Закрыть">${icon('close')}</button></div>
    <p>${lab.number} · до ${dateText(lab.deadline)} включительно</p>
    ${overdue(lab)?'<p class="warning">Срок прошёл. Работа будет принята с опозданием.</p>':''}
    ${history.length?'<h3>История сдачи</h3><ul>'+history.reverse().join('')+'</ul><small>Новая попытка сохранится отдельно.</small>':''}
    <form id="submit" data-number="${lab.number}">
      <label>Имя архива<input id="filename" value="${esc(lab.filename)}" readonly></label>
      <button type="button" class="link" data-act="copy">Скопировать имя</button>
      <label>Способ сдачи<select name="method"><option value="file">ZIP до 10 МБ</option>${data.demo?'':'<option value="link">Ссылка на ZIP до 20 МБ</option>'}</select></label>
      <input type="file" name="archive" accept=".zip" aria-label="Архив работы" required>
      <input type="url" name="link" aria-label="Ссылка на архив" placeholder="https://…" disabled hidden>
      <p id="error" role="alert"></p><button class="btn" type="submit">${done(lab)?'Сдать новую версию':'Сдать работу'}</button>
    </form>`;
  dialog.showModal();
}
document.addEventListener('change',event=>{
  if(event.target.name!=='method')return;
  const file=event.target.value==='file';
  const {archive,link}=event.target.form.elements;
  archive.disabled=archive.hidden=!file;
  link.disabled=link.hidden=file;
  link.required=!file;
  $('#error').textContent='';
});
document.addEventListener('submit',event=>{
  event.preventDefault();
  const form=event.target;
  run(async()=>{
    $('#error').textContent='';
    let result;
    if(form.id==='signup'){
      result=await api('student/register',Object.fromEntries(new FormData(form)));
    }else{
      const path='student/submit/'+form.dataset.number+'?course='+encodeURIComponent(data.course);
      if(form.elements.method.value==='file'){
        const file=form.elements.archive.files[0];
        if(!file || file.size>10*1024*1024)throw new Error('Выберите ZIP до 10 МБ.');
        result=await api(path+'&filename='+encodeURIComponent(file.name),file);
      }else result=await api(path,{link:form.elements.link.value.trim()});
      dialog.close();
      filter='all';
    }
    notice(result.message);
    await load();
  });
});
document.addEventListener('click',event=>{
  const target=event.target.closest('[data-act]');
  if(!target)return;
  run(async()=>{
    const [action,value]=target.dataset.act.split(':');
    switch(action){
      case 'refresh': await load();notice('Данные обновлены');break;
      case 'page': page=value;filter='all';render();window.scrollTo(0,0);break;
      case 'filter': filter=value;render();break;
      case 'task': openTask(value);break;
      case 'close': dialog.close();break;
      case 'copy':
        const name=$('#filename');
        name.select();
        try{await navigator.clipboard.writeText(name.value);target.textContent='Скопировано'}
        catch{target.textContent=document.execCommand('copy')?'Скопировано':'Выделено для копирования'}
        break;
      case 'material': notice((await api('student/material/'+value,{})).message);break;
      case 'theme':
        const dark=!document.documentElement.classList.contains('dark');
        localStorage.setItem('theme',dark?'dark':'light');setTheme(dark);break;
    }
  });
});
run(load);
