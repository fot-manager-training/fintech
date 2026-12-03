'use strict';
const P=globalThis.ClientPipeline;
const $=id=>document.getElementById(id);
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const showValue=value=>value===null||value===undefined||value===''?'Нет данных':typeof value==='number'?value.toLocaleString('ru-RU',{maximumFractionDigits:2}):String(value);
let selectedFile=null,lastResults=null,runSignal=null,filter='all',page=1;
const pageSize=20;
function showError(message){$('err-text').textContent=message;$('err-banner').hidden=false;}
function selectFile(file){
  $('err-banner').hidden=true;
  if(!file)return;
  if(!/\.(xlsx|xls|csv|txt)$/i.test(file.name)){showError('Выберите XLSX, XLS, CSV или TXT.');return;}
  if(!file.size||file.size>5*1024*1024){showError('Нужен непустой файл размером до 5 МБ.');return;}
  selectedFile=file;$('selected-file').hidden=false;$('strip-name').textContent=file.name;
  $('strip-meta').textContent=(file.size/1024).toFixed(1)+' КБ';$('btn-submit').disabled=false;
}
function resetTeams(){$('process-scheme').dataset.stage='idle';$('branch-ksb-count').textContent='';$('branch-mmb-count').textContent='';for(const id of ['payments','enrichment','dkk','routing']){$('team-'+id).classList.remove('active','done');$('status-'+id).textContent='Ожидание';}}
function progress(update){$('process-scheme').dataset.stage=update.id;
  $('progress-track').setAttribute('aria-valuenow',String(update.progress));$('progress-fill').style.width=update.progress+'%';$('progress-pct').textContent=update.progress+'%';
  if(update.id==='complete')return;
  $('proc-title').textContent=update.name;$('proc-hint').textContent='Этап '+(update.stage+1)+' из '+P.stages.length;
  $('process-count').textContent=update.processed+' / '+update.total+' компаний на этапе';
  $('current-company').textContent=update.company||'Проверка структуры файла';
  const stageMap={payments:1,enrichment:2,dkk:3,routing:4};
  for(const [id,index] of Object.entries(stageMap)){
    const active=update.stage===index,done=update.stage>index;
    $('team-'+id).classList.toggle('active',active);$('team-'+id).classList.toggle('done',done);
    $('status-'+id).textContent=done?'Готово':active?'В работе · '+Math.round(update.stageProgress*100)+'%':'Ожидание';
    const fields=id==='payments'?P.paymentColumns.map(x=>x[1]):id==='enrichment'?P.enrichmentColumns.map(x=>x[1]):id==='dkk'?P.dkkColumns.map(x=>x[1]):['GMV','Уникальные плательщики','КСБ / ММБ','Ответственный'];
    $('fields-'+id).innerHTML=fields.map((text,i)=>'<span class="field-tag '+(active&&i===Math.floor(update.stageProgress*fields.length)?'current':active&&i<update.stageProgress*fields.length?'checked':'')+'">'+esc(text)+'</span>').join('');
  }
}
async function submit(){
  if(!selectedFile||runSignal)return;
  runSignal={aborted:false};lastResults=null;filter='all';page=1;resetTeams();
  $('err-banner').hidden=true;$('upload-zone').hidden=true;$('results-zone').hidden=true;$('proc-zone').hidden=false;
  $('proc-title').textContent='Читаем файл';$('proc-hint').textContent='Проверка структуры и столбцов';
  $('progress-fill').style.width='0%';$('progress-pct').textContent='0%';$('current-company').textContent='';
  $('btn-submit').disabled=true;
  try{
    const rows=await P.readFile(selectedFile);
    lastResults=await P.run(rows,{onProgress:progress,signal:runSignal});
    $('results-zone').hidden=false;renderResults();
  }catch(error){$('upload-zone').hidden=false;showError(error.message||'Не удалось обработать файл.');resetTeams();}
  finally{runSignal=null;$('proc-zone').hidden=true;$('btn-submit').disabled=!selectedFile;}
}
function dataGroup(title,values,columns,sources={}){
  return '<div class="data-group"><h4>'+esc(title)+'</h4><dl>'+columns.map(([key,label])=>'<div class="data-row"><dt>'+esc(label)+'</dt><dd>'+esc(showValue(values[key]))+(sources[key]?'<span class="source">'+esc(sources[key])+'</span>':'')+'</dd></div>').join('')+'</dl></div>';
}
function clientCard(record,index){
  const r=record.routing,p=record.payment,d=record.dkk;
  const cls=r.segment==='КСБ'?'ksb':r.segment==='ММБ'?'mmb':'review';
  return '<article class="client"><div class="client-top"><div><h3>'+esc(p.company_name||'Компания без названия')+'</h3><div class="client-id">ИНН '+esc(p.inn||'не указан')+' · ОКВЭД '+esc(p.okved||'не указан')+'</div></div><span class="pill '+cls+'">'+esc(r.segment)+'</span></div>'+
    '<div class="client-numbers"><div><small>GMV</small><b>'+esc(showValue(d.gmv))+(d.gmv!==null?' ₽':'')+'</b>'+(record.synthetic_fields.gmv?'<em>синтетика</em>':r.estimated?'<em>оценка</em>':'')+'</div><div><small>Уникальных плательщиков</small><b>'+esc(showValue(p.unique_total))+'</b></div><div><small>Частотность за период</small><b>'+esc(showValue(d.frequency))+'</b></div><div><small>Статус лида</small><b>'+esc(r.status)+'</b></div></div>'+
    '<div class="client-routing">'+esc(r.reason)+(r.owner?'<br><strong>'+esc(r.owner)+'</strong><br>'+esc(r.support):'')+'</div>'+
    '<details><summary>Поля команд и обоснование'+(Object.keys(record.synthetic_fields).length?' · есть синтетика':'')+'</summary><div class="detail-content">'+
    dataGroup('Платежная аналитика',p,P.paymentColumns.concat(p.revenue!==null?[['revenue','Выручка, руб.'],['revenue_comment','Комментарий к выручке']]:[]),record.sources)+dataGroup('ГигаПарсинг',record.enrichment,P.enrichmentColumns,record.sources)+dataGroup('ДКК 360',d,P.dkkColumns,record.sources)+
    '<div class="data-group"><h4>Оценка профиля</h4><p class="muted">'+esc(record.classification.segment)+' · '+esc(record.classification.justification)+'</p></div>'+
    '<p class="muted">'+esc(record.notes.join(' '))+'</p></div></details></article>';
}
function renderResults(){
  if(!lastResults)return;
  const count=type=>lastResults.filter(r=>r.routing.segment===type).length;
  $('branch-ksb-count').textContent=count('КСБ')+' компаний';$('branch-mmb-count').textContent=count('ММБ')+' компаний';
  $('summary').innerHTML=[['Всего компаний',lastResults.length],['КСБ',count('КСБ')],['ММБ',count('ММБ')],['На проверку',count('Требует проверки')]].map(([label,n])=>'<div class="metric"><strong>'+n+'</strong><span>'+label+'</span></div>').join('');
  const query=$('search').value.toLowerCase();
  const records=lastResults.filter(r=>(filter==='all'||r.routing.segment===filter)&&[r.payment.company_name,r.payment.inn].join(' ').toLowerCase().includes(query));
  const pages=Math.max(1,Math.ceil(records.length/pageSize));page=Math.min(page,pages);
  $('res-list').innerHTML=records.slice((page-1)*pageSize,page*pageSize).map(clientCard).join('')||'<div class="empty-result">Нет компаний по выбранному фильтру</div>';
  $('page-label').textContent=page+' / '+pages;$('btn-prev').disabled=page===1;$('btn-next').disabled=page===pages;
  $('res-meta').textContent=records.length+' из '+lastResults.length+' компаний';
  for(const button of document.querySelectorAll('[data-filter]'))button.classList.toggle('selected',button.dataset.filter===filter);
}
function exampleFile(){
  const rows=[
  {
    "ИНН": "7838017968",
    "Наименование": "ООО «Газинформсервис»",
    "Сайт": "https://www.gaz-is.ru"
  },
  {
    "ИНН": "7722639751",
    "Наименование": "ООО «МСП Факторинг»",
    "Сайт": "https://f-msp.ru"
  },
  {
    "ИНН": "9725175237",
    "Наименование": "АО «Интелион Дата» / Intelion",
    "Сайт": "https://intelionmine.ru"
  },
  {
    "ИНН": "7810962785",
    "Наименование": "АО «Селектел» / Selectel",
    "Сайт": "https://selectel.ru"
  },
  {
    "ИНН": "7802131219",
    "Наименование": "ООО «Интерлизинг»",
    "Сайт": "https://www.ileasing.ru"
  }
];
  const wb=XLSX.utils.book_new();XLSX.utils.book_append_sheet(wb,XLSX.utils.json_to_sheet(rows),'Компании');
  return new File([XLSX.write(wb,{type:'array',bookType:'xlsx'})],'Компании_5_ИНН.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}
$('file-input').addEventListener('change',()=>selectFile($('file-input').files[0]));
for(const name of ['dragenter','dragover'])$('dropzone').addEventListener(name,e=>{e.preventDefault();$('dropzone').classList.add('over');});
for(const name of ['dragleave','drop'])$('dropzone').addEventListener(name,e=>{e.preventDefault();$('dropzone').classList.remove('over');});
$('dropzone').addEventListener('drop',e=>selectFile(e.dataTransfer.files[0]));
$('btn-example').addEventListener('click',()=>selectFile(exampleFile()));
$('btn-remove').addEventListener('click',()=>{selectedFile=null;$('selected-file').hidden=true;$('file-input').value='';$('btn-submit').disabled=true;});
$('btn-submit').addEventListener('click',submit);
$('btn-cancel').addEventListener('click',()=>{if(runSignal)runSignal.aborted=true;});
$('btn-reset').addEventListener('click',()=>{lastResults=null;$('results-zone').hidden=true;$('upload-zone').hidden=false;resetTeams();});
$('btn-prev').addEventListener('click',()=>{page--;renderResults();});$('btn-next').addEventListener('click',()=>{page++;renderResults();});
$('search').addEventListener('input',()=>{page=1;renderResults();});
for(const button of document.querySelectorAll('[data-filter]'))button.addEventListener('click',()=>{filter=button.dataset.filter;page=1;renderResults();});
$('btn-copy').addEventListener('click',async()=>{if(!lastResults)return;try{await navigator.clipboard.writeText(JSON.stringify(lastResults,null,2));$('btn-copy').textContent='Скопировано';setTimeout(()=>$('btn-copy').textContent='JSON',2000);}catch(_){showError('Не удалось скопировать JSON. Разрешите доступ к буферу обмена.');$('upload-zone').hidden=false;}});
$('btn-download').addEventListener('click',()=>{
  if(!lastResults)return;const button=$('btn-download');button.disabled=true;
  try{const blob=P.exportWorkbook(lastResults),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='Финтех_итог_'+new Date().toISOString().slice(0,10)+'.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
  catch(error){showError('Не удалось сформировать Excel: '+error.message);$('upload-zone').hidden=false;}
  finally{button.disabled=false;}
});
resetTeams();
