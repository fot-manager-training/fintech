const fs=require('node:fs/promises');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {Blob,File}=require('node:buffer');
const {TextDecoder,TextEncoder}=require('node:util');
async function run(){
  const root=path.resolve(__dirname,'..');let checks=0,network=0;
  const c=vm.createContext({console,Blob,File,TextDecoder,TextEncoder,setTimeout:fn=>{queueMicrotask(fn);return 1;},clearTimeout(){},fetch(){network++;throw Error('Network forbidden');}});
  for(const file of ['vendor/xlsx.full.min.js','demo-engine.js','client-pipeline.js'])vm.runInContext(await fs.readFile(root+'/static/'+file,'utf8'),c);
  const P=c.ClientPipeline,X=c.XLSX,eq=(a,b)=>{assert.equal(a,b);checks++;};
  const input=(gmv,unique,more={})=>({'ИНН':'0012345678','Наименование':'Демо','ОКВЭД':'62.01','GMV':gmv,'Всего уникальных':unique,...more});
  for(const [amount,unique,segment] of [[900e6,150,'КСБ'],[800e6,99,'ММБ'],[799e6,40,'ММБ'],[800e6,101,'Требует проверки'],[900e6,99,'Требует проверки'],[900e6,100,'Требует проверки']])eq(P.processOne(input(amount,unique)).routing.segment,segment);
  eq(P.processOne(input(900e6,200,{'ОКВЭД':'41.20'})).routing.segment,'Требует проверки');
  eq(P.processOne(input(0,0)).dkk.gmv,0);
  eq(P.amount('1 234,56 млн ₽'),1234560000);eq(P.amount('0,8 млрд'),800000000);eq(P.amount('12\u00a0345,67'),12345.67);eq(P.amount('1,234.56'),1234.56);eq(P.amount('−10'),null);eq(P.amount('нет'),null);
  const original={'ИНН':'0012345678','Наименование':'Альфа','Выручка, млн ₽':1000,'Выручка (комментарий)':'Комментарий','Сайт':'https://example.org','Краткая справка':'Исходная справка','Бизнес-модель':'B2B','Основные сервисы':'Исходный сервис','Потенциальные финтех-решения Сбера':'Исходное решение','Обоснование':'Исходное обоснование','Ожидаемый эффект':'Исходный эффект','Дополнительное поле':'Сохранить'};
  const a=P.processOne(original),b=P.processOne(original);
  eq(a.payment.revenue,1e9);eq(a.company_info.inn,'0012345678');
  eq(a.enrichment.brief,original['Краткая справка']);eq(a.enrichment.sber_solution,original['Потенциальные финтех-решения Сбера']);eq(a.enrichment.expected_effect,original['Ожидаемый эффект']);
  eq(a.company_info.source_fields['Дополнительное поле'],'Сохранить');
  eq(a.dkk.gmv,b.dkk.gmv);eq(a.payment.unique_total,b.payment.unique_total);eq(a.synthetic_fields.gmv,true);eq(a.sources.gmv,'Синтетические данные');eq(a.sources.brief,'Исходный файл');eq(a.routing.status,'Сценарная маршрутизация');
  eq(Object.hasOwn(original,'GMV'),false);eq(a.company_info.source_fields['GMV'],undefined);eq(a.enrichment.official_document.endsWith('.example/docs'),true);
  const provided=P.processOne(input(123456789,45,{'Доля Сбера':'0%','Объем платежей':0,'Уникальные ФЛ':0,'Платежи ФЛ':0,'Уникальные ЮЛ':45,'Платежи ЮЛ':90,'Частотность':2,'Официальная документация':'https://example.org/docs','Генерация лидов':'Исходный лид'}));
  eq(provided.dkk.gmv,123456789);eq(provided.payment.payment_volume,0);eq(provided.payment.unique_fl,0);eq(provided.payment.sber_share,'0%');eq(provided.enrichment.official_document,'https://example.org/docs');eq(provided.dkk.leads,'Исходный лид');eq(provided.synthetic_fields.gmv,undefined);
  const units=P.processOne({'ИНН':'1234567890','Компания':'Бета','ОКВЭД':'62.01','GMV, млн ₽':950,'Объем платежей, млн ₽':900,'Всего уникальных':200});
  eq(units.dkk.gmv,950e6);eq(units.payment.payment_volume,900e6);
  const calculated=P.processOne({'ИНН':'1234567890','Компания':'Бета','ОКВЭД':'62.01','GMV':900e6,'Уникальные ФЛ':200,'Уникальные ЮЛ':50});
  eq(calculated.payment.unique_total,250);eq(calculated.synthetic_fields.unique_total,undefined);eq(calculated.sources.unique_total,'Расчёт: уникальные ФЛ + ЮЛ');
  const file=(bytes,name)=>new File([bytes],name);
  const rows105=Array.from({length:105},(_,i)=>({...original,'ИНН':String(1000000000+i),'Наименование':'Компания '+i}));
  const wb=X.utils.book_new();X.utils.book_append_sheet(wb,X.utils.json_to_sheet(rows105),'Компании 1-105');
  for(const bookType of ['xlsx','biff8']){
    const data=X.write(wb,{type:'array',bookType});const rows=await P.readFile(file(data,bookType==='xlsx'?'test.xlsx':'test.xls'));eq(rows.length,105);eq(rows[104].company_name,'Компания 104');eq(rows[0].sber_solution,'Исходное решение');
  }
  const csv='\uFEFFИНН;Наименование;ОКВЭД;GMV;Всего уникальных\n0012345678;Тест;62.01;900000000;150';
  const csvRows=await P.readFile(file(csv,'test.csv'));eq(csvRows[0].inn,'0012345678');eq(P.processOne(csvRows[0]).routing.segment,'КСБ');
  const cp1251=Uint8Array.from(Array.from('ИНН;Наименование\n0012345678;Альфа').map(ch=>ch.charCodeAt(0)>=0x410&&ch.charCodeAt(0)<=0x44f?ch.charCodeAt(0)-0x410+0xc0:ch.charCodeAt(0)));
  eq((await P.readFile(file(cp1251,'cp.csv')))[0].company_name,'Альфа');
  const multi=X.utils.book_new();X.utils.book_append_sheet(multi,X.utils.aoa_to_sheet([['Команда платежной аналитики'],['Отчёт за период'],['ИНН','Наименование','GMV','Всего уникальных','ОКВЭД'],['0012345678','Альфа',900e6,150,'62.01']]),'Лист');
  eq((await P.readFile(file(X.write(multi,{type:'array',bookType:'xlsx'}),'multi.xlsx')))[0].company_name,'Альфа');
  await assert.rejects(P.readFile(file('','empty.csv')),/пустой/);checks++;
  await assert.rejects(P.readFile(file('x'.repeat(5*1024*1024+1),'big.txt')),/5 МБ/);checks++;
  await assert.rejects(P.readFile(file('wrong','wrong.xlsx')),/XLSX/);checks++;
  await assert.rejects(P.readFile(file('Unknown\nValue','unknown.csv')),/заголовки/);checks++;
  await assert.rejects(P.readFile(file('Компания\n'+Array(1001).fill('Альфа').join('\n'),'many.csv')),/1 000/);checks++;
  const stages=new Set(),duration=[],updates=[];
  const processed=await P.run(rows105.map(P.normalize),{wait:async ms=>duration.push(ms),onProgress:u=>{stages.add(u.id);updates.push(u);}});
  eq(processed.length,105);eq(stages.size,7);eq(updates.at(-1).progress,100);eq(Math.round(duration.reduce((s,n)=>s+n,0)),87750);eq(updates.every((u,i)=>i===0||u.progress>=updates[i-1].progress),true);
  const signal={aborted:false};await assert.rejects(P.run(csvRows,{signal,wait:async()=>{signal.aborted=true;}}),/остановлена/);checks++;
  const exported=X.read(new Uint8Array(await P.exportWorkbook(processed).arrayBuffer()),{type:'array'});
  eq(exported.SheetNames.join('|'),'Итог|Платежная аналитика|ГигаПарсинг|ДКК 360|Источники полей|Исходные данные');
  eq(X.utils.sheet_to_json(exported.Sheets['Итог']).length,105);eq(X.utils.sheet_to_json(exported.Sheets['Исходные данные'])[0]['Дополнительное поле'],'Сохранить');eq(X.utils.sheet_to_json(exported.Sheets['Итог'])[0]['Источник GMV'],'Синтетические данные');
  eq(network,0);
  // Execute the real browser controller with a minimal DOM and instant timers.
  const elements=new Map();function el(id){if(!elements.has(id))elements.set(id,{style:{},handlers:{},textContent:'',innerHTML:'',value:'',hidden:false,disabled:false,dataset:{},classList:{add(){},remove(){},toggle(){}},addEventListener(e,fn){this.handlers[e]=fn;},setAttribute(){},click(){}});return elements.get(id);}
  const filters=['all','КСБ','ММБ','Требует проверки'].map(f=>{const e=el('filter-'+f);e.dataset.filter=f;return e;});
  c.document={getElementById:el,querySelectorAll:()=>filters,createElement:()=>({click(){}})};
  c.URL={createObjectURL:()=> 'blob:test',revokeObjectURL(){}};c.navigator={clipboard:{writeText:async()=>{}}};
  const html=await fs.readFile(root+'/index.html','utf8');eq(html.includes('<h1>Финтех</h1>'),true);eq(/без токенов|Режим:|FinTech Multiagent Classifier|Мультиагентная система с LLM/.test(html),false);
  vm.runInContext(await fs.readFile(root+'/static/client-ui.js','utf8'),c);c.testFile=file(csv,'test.csv');vm.runInContext('selectedFile=testFile',c);
  await el('btn-submit').handlers.click();eq(vm.runInContext('lastResults.length',c),1);eq(el('results-zone').hidden,false);eq(el('proc-zone').hidden,true);eq(el('res-list').innerHTML.includes('Тест'),true);eq(el('res-list').innerHTML.includes('КСБ'),true);eq(el('progress-pct').textContent,'100%');
  await el('btn-download').handlers.click();await el('btn-reset').handlers.click();eq(vm.runInContext('lastResults',c),null);eq(el('upload-zone').hidden,false);
  const css=await fs.readFile(root+'/static/client-ui.css','utf8');eq(css.includes('#proc-zone{display:block'),true);eq(css.includes('#results-zone{display:block}'),true);
  eq(network,0);console.log(`PASS: ${checks} workflow checks (105 rows, synthetic provenance, routing, XLSX, stages, cancellation and UI)`);return checks;
}
module.exports=run;if(require.main===module)run().catch(error=>{console.error(error);process.exitCode=1;});
