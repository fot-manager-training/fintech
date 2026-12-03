const fs = require('node:fs/promises');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {Blob, File} = require('node:buffer');
const {TextDecoder, TextEncoder} = require('node:util');

async function run() {
  const root=path.resolve(__dirname,'..');
  const saved={}; let networkCalls=0, checks=0;
  const c=vm.createContext({console, Blob, File, TextDecoder, TextEncoder,
    setTimeout:fn=>{queueMicrotask(fn);return 1;},clearTimeout(){},setInterval(){return 1;},clearInterval(){},
    localStorage:{getItem:k=>saved[k]||null,setItem:(k,v)=>saved[k]=v},
    fetch(){networkCalls++;throw Error('Network forbidden in simulation');}});
  vm.runInContext(await fs.readFile(root+'/static/vendor/xlsx.full.min.js','utf8'),c);
  const engine=await fs.readFile(root+'/static/demo-engine.js','utf8');vm.runInContext(engine,c);
  const d=c.FintechDemo, x=c.XLSX;
  const eq=(actual,expected)=>{assert.equal(actual,expected);checks++;};
  eq(d.classify({company_name:'Пэй',software_name:'Платёжный шлюз',activity_text:'API для эквайринга'}).segment,'FinTech');
  eq(d.classify({company_name:'Строительная компания',activity_text:'Строительство жилых домов',okved:'41.20'}).segment,'Не FinTech');
  eq(d.classify({company_name:'Компания Альфа',okved:'62.01'}).segment,'Требует проверки');
  eq(d.classify({company_name:'Традиционный банк',okved:'64.19'}).segment,'Требует проверки');
  eq(d.classify({company_name:'Кафе',activity_text:'Ресторан, принимаем оплату картой'}).segment,'Не FinTech');
  eq(d.classify({company_name:'Альфа',website:'https://pay.example'}).segment,'Требует проверки');
  const noSite=d.classify({company_name:'Альфа',website:'http://127.0.0.1/secret'});
  eq(Boolean(noSite.voting_details.WebAnalyst),false);eq(Boolean(noSite.abstained_details.WebAnalyst),true);
  eq(d.classify({company_name:'Альфа',site_text:'Платёжный шлюз с API и антифрод'}).segment,'FinTech');
  eq(d.normalize({'Наименование ПО':'Шлюз','Компания':'Альфа','ИНН':'0012345678','Текст сайта':'Текст'}).inn,'0012345678');
  eq(d.classify('Не разрабатываем платежный шлюз').segment,'Требует проверки');
  const mixed=d.classify({company_name:'Fintech',activity_text:'Строительство домов',site_text:'Строительство домов'});
  eq(mixed.arbiter_used,true);eq(mixed.debate_performed,true);eq(mixed.debate_revisions.length>0,true);
  eq(mixed.segment,'Требует проверки');
  const csv=await fs.readFile(root+'/examples/companies.csv');
  const file=(bytes,name)=>new File([bytes],name);
  const rows=await d.readFile(file(csv,'пример.csv'));eq(rows.length,3);eq(rows[0].company_name,'Демо Пэй');
  eq(rows.map(r=>d.classify(r).segment).join('|'),'FinTech|Не FinTech|Требует проверки');
  const wb=x.utils.book_new();x.utils.book_append_sheet(wb,x.utils.json_to_sheet([{'Компания':'Альфа','ИНН':'0012345678','Описание':'Платёжный шлюз с API'}]),'Компании');
  for(const bookType of ['xlsx','biff8']) {
    const bytes=x.write(wb,{type:'array',bookType});const parsed=await d.readFile(file(bytes,bookType==='xlsx'?'test.xlsx':'test.xls'));
    eq(parsed[0].inn,'0012345678');eq(parsed[0].company_name,'Альфа');
  }
  const cp1251=Uint8Array.from(Array.from('Компания;Описание\nАльфа;Строительство домов').map(ch=>ch.charCodeAt(0)>=0x410&&ch.charCodeAt(0)<=0x44f?ch.charCodeAt(0)-0x410+0xc0:ch.charCodeAt(0)));
  eq((await d.readFile(file(cp1251,'cp1251.csv')))[0].company_name,'Альфа');
  eq((await d.readFile(file('Платёжный шлюз','company.txt'))).length,1);
  await assert.rejects(d.readFile(file('','empty.csv')),/пустой/);checks++;
  await assert.rejects(d.readFile(file('x'.repeat(5*1024*1024+1),'large.txt')),/5 МБ/);checks++;
  await assert.rejects(d.readFile(file('Компания\n'+Array(51).fill('Альфа').join('\n'),'many.csv')),/50 строк/);checks++;
  await assert.rejects(d.readFile(file('Unknown\nValue','unknown.csv')),/заголовки/);checks++;
  const result=d.classify(rows[0]), output=await d.exportWorkbook([result]).arrayBuffer();
  const exported=x.read(new Uint8Array(output),{type:'array'}); const exportedRows=x.utils.sheet_to_json(exported.Sheets['Результаты']);
  eq(exportedRows[0]['Компания'],'Демо Пэй');eq(exportedRows[0]['Режим'],'Эмуляция');
  eq(Object.values(d.stats()).every(s=>s.total===0),true);
  for(let i=0;i<10;i++)d.feedback({voting_details:result.voting_details,company_info:result.company_info,correct_verdict:'FinTech'});
  eq(d.stats().NameAnalyst.adapted,true);eq(d.stats().NameAnalyst.correct,10);
  eq(d.memory().okved_stats['62.01'].total,10);
  vm.runInContext(engine,c);eq(c.FintechDemo.stats().NameAnalyst.total,10);
  eq(networkCalls,0);

  // Exercise the real inline UI with a minimal DOM: upload → results → feedback → reset.
  const elements=new Map();
  function element(id) {
    if(!elements.has(id))elements.set(id,{style:{},handlers:{},textContent:'',innerHTML:'',disabled:false,
      classList:{add(){},remove(){},toggle(){},contains(){return false;}},
      addEventListener(event,fn){this.handlers[event]=fn;},querySelector(){return element(id+'-status');},
      setAttribute(){},click(){},appendChild(){}});
    return elements.get(id);
  }
  c.document={getElementById:element,createElement:element,querySelectorAll:()=>[]};
  c.URL=URL; c.navigator={clipboard:{writeText:async()=>{}}};c.alert=message=>{throw Error(message);};
  c.FileReader=class {readAsArrayBuffer(blob){blob.arrayBuffer().then(result=>this.onload({target:{result}}));}};
  const html=await fs.readFile(root+'/index.html','utf8');
  eq(/\{\{|XMLHttpRequest|fetch\(/.test(html),false);
  const inline=html.split('<script>')[1].split('</script>')[0];vm.runInContext(inline,c);
  c.testFile=file(csv,'companies.csv');vm.runInContext('selectedFile = testFile',c);
  await element('btn-submit').handlers.click();
  eq(vm.runInContext('lastResults.length',c),3);
  eq(element('res-list').innerHTML.includes('Демо Пэй'),true);
  await vm.runInContext('sendFeedback(0,true)',c);
  eq(element('fb-row-0').innerHTML.includes('Подтверждено'),true);
  await element('btn-reset').handlers.click();eq(vm.runInContext('lastResults',c),null);
  eq(networkCalls,0);
  console.log(`PASS: ${checks} checks (classification, conflicts, files, export, feedback, UI; zero network requests)`);
  return checks;
}
module.exports=run;
if(require.main===module)run().catch(error=>{console.error(error);process.exitCode=1;});
