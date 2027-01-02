'use strict';
const $ = selector => document.querySelector(selector);
const content = $('#content');
const dialog = $('#dialog');
const tg = window.Telegram?.WebApp;
tg?.ready();
tg?.expand();
const key = new URLSearchParams(location.hash.slice(1)).get('key');
if (key) {
  sessionStorage.setItem('panelKey', key);
  history.replaceState(null, '', location.pathname);
}
const headers = tg ? {'X-Telegram-Data': tg.initData} : {'X-Panel-Key': sessionStorage.getItem('panelKey') || ''};
const icons = {
  home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  students:'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12.5 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M16 3.5a4 4 0 0 1 0 7.2 M18 14a5 5 0 0 1 4 5v2',
  journal:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2 M7 3v4 M17 3v4 M3 10h18 M9 15l2 2 4-4',
  labs:'M5 4h3m8 0h3a1 1 0 0 1 1 1v16H4V4h1 M8 2h8v5H8z M8 12h8 M8 16h6',
  works:'M2 7V5a1 1 0 0 1 1-1h6l3 3h9a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z M2 10h20',
  groups:'m12 3 10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5',
  export:'M12 3v12 M7 10l5 5 5-5 M4 15v5h16v-5', right:'m9 6 6 6-6 6', left:'m15 6-6 6 6 6',
  moon:'M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4',
  refresh:'M20 11a8 8 0 1 0-2 7 M20 4v7h-7',
  plus:'M12 4v16 M4 12h16', close:'M6 6l12 12M6 18 18 6', trend:'M3 18l7-7 4 4 7-9 M15 6h6v6',
  check:'M5 12l4 4L19 6', file:'M14 2H5v20h14V7zm0 0v6h5 M9 12h6m-6 4h5'
};
const icon = (id, size=20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[id]}"/></svg>`;
const esc = value => String(value).replace(/[&<>"']/g, x => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const button = (action, text, glyph='', style='btn') => `<button class="${style}" data-act="${action}">${glyph?icon(glyph,17):''}${text}</button>`;
const months = 'янв фев мар апр май июн июл авг сен окт ноя дек'.split(' ');
const dateText = day => day.slice(0,10).split('-').reverse().join('.');
const format = (day, options) => new Date(day+'T12:00:00').toLocaleDateString('ru-RU',options);
const pad = n => String(n).padStart(2,'0');
const percent = n => n == null ? '—' : n.toLocaleString('ru-RU')+'%';
const empty = text => `<div class="empty">${text}</div>`;
let data, group, page='home', selectedDay, month, filterDay='', roster, dirty=false, busy=false, period=10, timeout;
function notice(message){
  $('#toast').textContent=message;
  $('#toast').hidden=false;
  clearTimeout(timeout);
  timeout=setTimeout(()=>$('#toast').hidden=true,3500);
}
function setTheme(dark){
  document.documentElement.classList.toggle('dark',dark);
  $('#theme').innerHTML=icon(dark?'sun':'moon');
}
setTheme((localStorage.getItem('theme') || tg?.colorScheme || (matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'))==='dark');
$('[data-act=refresh]').innerHTML=icon('refresh');
async function api(url, payload){
  const options = {headers:{...headers},cache:'no-store'};
  if(payload){
    options.method='POST';
    if(payload instanceof File){
      options.headers['Content-Type']=payload.type || 'application/octet-stream';
      options.body=payload;
    }else{
      options.headers['Content-Type']='application/json';
      options.body=JSON.stringify(payload);
    }
  }
  options.redirect='error';
  const response=await fetch('/api/'+url,options);
  if(!response.ok){
    const body=await response.json().catch(()=>({}));
    throw new Error(body.error || 'Не удалось получить данные. Проверьте подключение.');
  }
  if(response.headers.get('Content-Type').includes('application/json')) return response.json();
  const link=document.createElement('a');
  link.href=URL.createObjectURL(await response.blob());
  link.download=response.headers.get('Content-Disposition').split('filename=')[1].split('"').join('');
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
}
function title(name,sub,action=''){
  return `<div class="title"><div><h1>${name}</h1><p>${sub}</p></div>${action}</div>`;
}
async function run(fn){
  if(busy) return;
  busy=true;
  document.body.setAttribute('aria-busy','true');
  try{await fn()}
  catch(error){
    const message=error.message==='Failed to fetch'?'Сервер недоступен. Проверьте подключение.':error.message;
    if($('#error') && (dialog.open || $('#signup'))) $('#error').textContent=message;
    else if(!data) content.innerHTML=`<section class="card empty"><h2>Панель недоступна</h2><p>${esc(message)}</p>${button('refresh','Повторить попытку','refresh')}</section>`;
    else notice(message);
  }finally{busy=false;document.body.removeAttribute('aria-busy')}
}

function demoLink(isStudent){
  $('#demo').innerHTML=data.demo
    ? '<a title="Деморежим. Сменить роль" href="'+(isStudent?'/':'/student')+'">'+(isStudent?'Преподаватель':'Студент')+icon('right',13)+'</a>'
    : '';
}
