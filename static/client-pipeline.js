/* Client workflow: supplied payment data → enrichment → DKK 360 → routing. */
(function(g) {
  'use strict';
  const classifier=g.FintechClassifier;
  const clean=s=>String(s??'').toLowerCase().replace(/ё/g,'е').replace(/[^a-zа-я0-9]/g,'');
  const FIELDS={
    inn:['ИНН','inn','ИНН компании','ИНН клиента','ИНН/КПП'],
    company_name:['Наименование','Компания','Название компании','Наименование компании','Наименование клиента','Наименование организации','Юридическое наименование','company_name','name','Организация','Наименование (ФИО) правообладателя'],
    epk_segment:['ЕПК сегмент','Сегмент ЕПК','ЕПК','Сегмент клиента','Клиентский сегмент','epk_segment'],
    okved:['ОКВЭД','Код ОКВЭД','Основной ОКВЭД','ОКВЭД основной','ОКВЭД правообладателя','okved','Код продукта'],
    unique_fl:['Уникальные ФЛ','Количество уникальных ФЛ','Кол-во уникальных ФЛ','Уникальных плательщиков ФЛ','unique_fl'],
    payments_fl:['Платежи ФЛ','Количество платежей ФЛ','Кол-во платежей ФЛ','payments_fl'],
    unique_ul:['Уникальные ЮЛ','Количество уникальных ЮЛ','Кол-во уникальных ЮЛ','Уникальных плательщиков ЮЛ','unique_ul'],
    payments_ul:['Платежи ЮЛ','Количество платежей ЮЛ','Кол-во платежей ЮЛ','payments_ul'],
    unique_total:['Всего уникальных','Всего уникальных плательщиков','Количество уникальных плательщиков','Уникальные плательщики','Уникальные контрагенты','unique_total'],
    sber_share:['Доля Сбера','Доля Сбер','Доля Сбербанка','Доля Сбера, %','sber_share'],
    payment_volume:['Объем платежей','Объём платежей, руб.','Объем платежей, руб','Сумма платежей','Общий объем платежей','payment_volume'],
    website:['Сайт','Адрес сайта','Сайт компании','Официальный сайт','website','url','Сайт с документацией'],
    brief:['Краткая справка','Краткая справка о компании','Справка','brief'],
    business_model:['Бизнес-модель','Бизнес модель','business_model'],
    services:['Основные сервисы','Сервисы','Основные услуги','Продукты компании','services'],
    potential_products:['Потенциальные тех-ие продукты','Потенциальные тех-е продукты','Потенциальные технологические продукты','Потенциальные продукты','potential_products'],
    justification:['Обоснование','Обоснование решения','justification'],
    expected_effect:['Ожидаемый эффект','Эффект','expected_effect'],
    sber_solution:['Решение Сбера','Решения Сбера','Сбер решение','Потенциальные финтех-решения Сбера','sber_solution'],
    solution_description:['Краткое описание решения','Описание решения','solution_description'],
    official_document:['Официальная документация','Официальная документа','Документация','Ссылка на документацию','official_document'],
    leads:['Генерация лидов','Лиды','lead_generation'],gmv:['GMV','GMV, руб.','GMV, руб','GMV, млн ₽','GMV, млрд ₽','GMV, тыс ₽','Оборот GMV','gmv'],
    frequency:['Частотность','Частота платежей','Частота','frequency'],
    revenue:['Выручка','Выручка, млн ₽','Выручка, руб.','revenue'],revenue_comment:['Выручка (комментарий)','Комментарий к выручке','revenue_comment'],
    activity_text:['Описание','Описание деятельности','Деятельность','activity_text','description','Вид деятельности'],
    software_name:['Название ПО','Наименование ПО','Название продукта','software_name'],
    software_class:['Класс ПО','software_class'],product_code:['Код продукции','ОКПД','product_code'],
    site_text:['Текст сайта','Текст с сайта','site_text']
  };
  const EXACT=new Map();for(const [field,names] of Object.entries(FIELDS))for(const name of names)EXACT.set(clean(name),field);
  function fieldFor(header) {
    const key=clean(header);if(!key)return null;if(EXACT.has(key))return EXACT.get(key);
    // Allow units or report dates after meaningful headers. Avoid ambiguous short matches.
    const matches=Object.entries(FIELDS).flatMap(([field,names])=>names.filter(n=>clean(n).length>=8 && key.startsWith(clean(n))).map(n=>({field,length:clean(n).length})));
    matches.sort((a,b)=>b.length-a.length);return matches[0]?.field||null;
  }
  function amount(value) {
    if(value===null||value===undefined||value==='')return null;
    if(typeof value==='number')return Number.isFinite(value)&&value>=0?value:null;
    let s=String(value).trim().toLowerCase();if(/^(?:нет|н\/д|nan|null|—|-)$/.test(s)||/^[−–-]/.test(s))return null;
    const multiplier=/млрд|billion|\bbn\b/.test(s)?1e9:/млн|million|\bmln\b/.test(s)?1e6:/тыс|thousand|\bk\b/.test(s)?1e3:1;
    s=s.replace(/\s|\u00a0|\u202f/g,'').replace(/[^\d.,-]/g,'');
    if(s.includes(',')&&s.includes('.')) {const comma=s.lastIndexOf(',');const dot=s.lastIndexOf('.');s=comma>dot?s.replace(/\./g,'').replace(',','.'):s.replace(/,/g,'');}
    else if(s.includes(','))s=s.replace(',','.');
    if(!/^\d+(?:\.\d+)?$/.test(s))return null;
    const n=Number(s)*multiplier;return Number.isFinite(n)?n:null;
  }
  function normalize(input) {
    if(input && typeof input==='object' && typeof input.source_fields==='object' && typeof input.input_headers==='object')return {...input,source_fields:{...input.source_fields},input_headers:{...input.input_headers}};
    const out=classifier.normalize(input);out.source_fields={};out.input_headers={};
    if(typeof input==='string')return out;
    for(const key of Object.keys(FIELDS))if(!(key in out))out[key]='';
    for(const [header,value] of Object.entries(input||{})) {
      if(['source_fields','input_headers'].includes(header))continue;
      out.source_fields[header]=value;
      const field=fieldFor(header);
      if(field && value!==null && value!==undefined && String(value).trim()!=='') {
        out[field]=typeof value==='number'?value:String(value).trim();out.input_headers[field]=header;
      }
    }
    for(const field of ['inn','company_name','website','okved','activity_text','software_name','software_class','product_code','site_text'])out[field]=String(out[field]??'');
    if(!out.activity_text)out.activity_text=[out.brief,out.business_model,out.services].filter(Boolean).join('. ');
    return out;
  }
  const PAYMENT_COLUMNS=[['inn','ИНН'],['company_name','Наименование'],['epk_segment','ЕПК сегмент'],['okved','ОКВЭД'],['unique_fl','Уникальные ФЛ'],['payments_fl','Платежи ФЛ'],['unique_ul','Уникальные ЮЛ'],['payments_ul','Платежи ЮЛ'],['unique_total','Всего уникальных'],['sber_share','Доля Сбера'],['payment_volume','Объем платежей']];
  const ENRICH_COLUMNS=[['website','Сайт'],['brief','Краткая справка'],['business_model','Бизнес-модель'],['services','Основные сервисы'],['potential_products','Потенциальные тех-ие продукты'],['justification','Обоснование'],['expected_effect','Ожидаемый эффект'],['sber_solution','Решение Сбера'],['solution_description','Краткое описание решения'],['official_document','Официальная документация']];
  const DKK_COLUMNS=[['leads','Генерация лидов'],['gmv','GMV'],['frequency','Частотность']];
  function seedFor(data) {
    let hash=2166136261;for(const ch of String(data.inn||data.company_name||'company')){hash^=ch.charCodeAt(0);hash=Math.imul(hash,16777619);}return hash>>>0;
  }
  function numeric(data,field) {
    let value=amount(data[field]);const header=data.input_headers?.[field]||'';
    if(value!==null && /млн|млрд|тыс/i.test(header) && !/млн|млрд|тыс/i.test(String(data[field])))value*=/млрд/i.test(header)?1e9:/млн/i.test(header)?1e6:1e3;
    return value;
  }
  function fillSynthetic(input) {
    const data={...input,input_headers:{...input.input_headers},synthetic_fields:{...input.synthetic_fields}};
    const seed=seedFor(data),fraction=(offset,max)=>((seed>>>offset)%(max||100));
    const add=(field,value)=>{data[field]=value;data.synthetic_fields[field]=true;data.input_headers[field]=field;};
    const missing=field=>data[field]===null||data[field]===undefined||/^(?:|нет|нет данных|н\/д|н\.д\.|nan|null|—|-|неизвестно|отсутствует)$/i.test(String(data[field]).trim());
    if(missing('inn'))add('inn','СИНТ-'+String(seed).padStart(10,'0'));
    if(missing('company_name'))add('company_name','Компания '+String(seed).slice(-5));
    if(missing('okved'))add('okved',['62.01','62.02','63.11','64.99','66.19','61.10'][seed%6]);
    let gmv=numeric(data,'gmv'),volume=numeric(data,'payment_volume');const revenue=numeric(data,'revenue');
    if(gmv===null && missing('gmv')){
      gmv=volume!==null?Math.round(volume*(1+fraction(4,20)/100)):revenue!==null?Math.round(revenue*(0.7+fraction(3,80)/100)):Math.round((180+fraction(2,2400))*1000000);
      add('gmv',gmv);
    }
    if(volume===null && missing('payment_volume')){volume=gmv!==null?Math.round(gmv*(0.65+fraction(7,30)/100)):Math.round((100+fraction(3,1500))*1000000);add('payment_volume',volume);}
    const defaultTotal=gmv>800000000?140+fraction(6,1400):20+fraction(6,70);
    let total=amount(data.unique_total),fl=amount(data.unique_fl),ul=amount(data.unique_ul);
    if(total===null && missing('unique_total')){
      if(fl!==null&&ul!==null){total=fl+ul;data.unique_total=total;data.calculated_total=true;}
      else {total=Math.max(defaultTotal,(fl||0)+(ul||0));add('unique_total',total);}
    }
    if(fl===null&&missing('unique_fl')){fl=ul!==null?Math.max(0,(total||0)-ul):Math.floor((total||defaultTotal)*(0.4+fraction(4,40)/100));add('unique_fl',fl);}
    if(ul===null&&missing('unique_ul')){ul=Math.max(0,(total||defaultTotal)-(fl||0));add('unique_ul',ul);}
    if(missing('payments_fl'))add('payments_fl',(fl||0)*(2+fraction(7,20)));
    if(missing('payments_ul'))add('payments_ul',(ul||0)*(2+fraction(9,12)));
    if(missing('sber_share'))add('sber_share',(12+fraction(5,68))+'%');
    if(missing('epk_segment'))add('epk_segment',gmv>800000000?'КСБ':'ММБ');
    if(missing('frequency')&&total>0)add('frequency',Math.round(((amount(data.payments_fl)||0)+(amount(data.payments_ul)||0))/total*100)/100);
    if(missing('website'))add('website','https://company-'+String(seed)+'.example');
    if(missing('official_document'))add('official_document','https://company-'+String(seed)+'.example/docs');
    if(missing('brief'))add('brief','Синтетическая справка: '+data.company_name+' — технологическая компания; профиль сформирован для сценария обработки.');
    if(missing('business_model'))add('business_model','B2B · синтетический профиль');
    if(missing('services'))add('services',data.activity_text||'Разработка и сопровождение цифровых сервисов · синтетический профиль');
    return data;
  }
  function paymentStage(data) {
    data=fillSynthetic(data);
    const payment={};const notes=[];
    for(const [key] of PAYMENT_COLUMNS)payment[key]=data[key]??'';
    for(const key of ['unique_fl','payments_fl','unique_ul','payments_ul','unique_total','payment_volume'])payment[key]=amount(data[key]);
    payment.revenue=amount(data.revenue);payment.revenue_comment=data.revenue_comment||'';
    if(payment.revenue!==null) {
      const h=data.input_headers?.revenue||'';
      if(/млн|млрд|тыс/i.test(h)&&!/млн|млрд|тыс/i.test(String(data.revenue)))payment.revenue*= /млрд/i.test(h)?1e9:/млн/i.test(h)?1e6:1e3;
      notes.push('Выручка сохранена отдельно и не подменяет GMV или объём платежей.');
    }
    for(const key of ['unique_fl','payments_fl','unique_ul','payments_ul','unique_total'])if(payment[key]!==null&&!Number.isInteger(payment[key])){payment[key]=null;notes.push('Некорректное дробное количество: '+key);}
    // Headers explicitly specifying millions/thousands apply to bare numeric cells, too.
    const volumeHeader=data.input_headers?.payment_volume||'';
    if(payment.payment_volume!==null && /млн|млрд|тыс/i.test(volumeHeader) && !/млн|млрд|тыс/i.test(String(data.payment_volume))) {
      payment.payment_volume*= /млрд/i.test(volumeHeader)?1e9:/млн/i.test(volumeHeader)?1e6:1e3;
    }
    if(payment.unique_total===null && payment.unique_fl!==null && payment.unique_ul!==null) {
      payment.unique_total=payment.unique_fl+payment.unique_ul;notes.push('Всего уникальных = ФЛ + ЮЛ.');
    }
    const okved=String(data.okved||'').trim().match(/^(\d{2})/);
    const eligible=okved?Number(okved[1])>=61&&Number(okved[1])<=66:null;
    if(eligible===false)notes.push('ОКВЭД вне целевого диапазона 61–66.');
    if(eligible===null)notes.push('ОКВЭД не указан или не распознан.');
    const sources=Object.fromEntries(PAYMENT_COLUMNS.map(([key])=>[key,data.synthetic_fields[key]?'Синтетические данные':'Исходный файл']));
    if(data.calculated_total)sources.unique_total='Расчёт: уникальные ФЛ + ЮЛ';
    if(Object.keys(data.synthetic_fields).length)notes.push('Недостающие поля дополнены синтетическими данными; значения воспроизводимы по ИНН. Ссылки .example — синтетические.');
    return {company_info:data,payment,notes,eligible,sources,synthetic_fields:data.synthetic_fields,simulation:true};
  }
  function enrichmentStage(record) {
    const data=record.company_info;const result=classifier.classify(data);record.classification=result;
    const body=[data.activity_text,data.brief,data.services,data.software_name].filter(Boolean).join(' ');
    const hasContext=body.trim().length>0;const financial=result.segment==='FinTech';
    const hypothesis=financial?'Платёжные интеграции и автоматизация финансовых процессов':record.payment.unique_total>100?'Автоматизация массовых расчётов и сверки платежей':'Проверить потребность в цифровых финансовых сервисах';
    const defaultSolution=financial?'Гипотеза: банковские API, эквайринг и СБП':'Гипотеза: расчётное обслуживание и автоматизация сверок';
    const values={
      website:'',brief:hasContext?'По загруженным данным: '+body.slice(0,420):'Нет сведений для справки',
      business_model:/b2b|для бизнеса|для компаний|корпоратив/i.test(body)?'Гипотеза: B2B':/b2c|для физических лиц|для частных лиц/i.test(body)?'Гипотеза: B2C':'Требует уточнения',
      services:data.activity_text||'Не указаны в исходных данных',potential_products:'Гипотеза: '+hypothesis,
      justification:result.justification,expected_effect:'Гипотеза: сокращение ручных операций и упрощение контроля расчётов; эффект требует оценки',
      sber_solution:defaultSolution,solution_description:'Подбор и проверка применимости банковских сервисов под подтверждённую бизнес-модель',official_document:''
    };
    record.enrichment={};
    for(const [key] of ENRICH_COLUMNS) {
      const supplied=data[key]!==undefined&&data[key]!==null&&String(data[key]).trim()!=='';
      record.enrichment[key]=supplied?data[key]:values[key];
      record.sources[key]=data.synthetic_fields?.[key]?'Синтетические данные':supplied?'Исходный файл':key==='website'||key==='official_document'?'Нет данных':'Расчётная гипотеза';
    }
    record.notes.push('Справка и рекомендации основаны на загруженных данных. Новые сведения из интернета не добавляются.');
    return record;
  }
  function dkkStage(record) {
    const data=record.company_info,p=record.payment;
    let gmv=amount(data.gmv),frequency=amount(data.frequency);const sources={};
    if(gmv!==null) {
      const h=data.input_headers?.gmv||'';
      if(/млн|млрд|тыс/i.test(h)&&!/млн|млрд|тыс/i.test(String(data.gmv)))gmv*= /млрд/i.test(h)?1e9:/млн/i.test(h)?1e6:1e3;
      sources.gmv=data.synthetic_fields?.gmv?'Синтетические данные':'Исходный файл';
    } else if(p.payment_volume!==null) {gmv=p.payment_volume;sources.gmv='Оценка по объёму платежей';record.notes.push('GMV оценён по объёму платежей и требует подтверждения.');}
    else sources.gmv='Нет данных';
    if(frequency!==null)sources.frequency=data.synthetic_fields?.frequency?'Расчёт по дополненным данным':'Исходный файл';
    else if(p.payments_fl!==null&&p.payments_ul!==null&&p.unique_total>0) {
      frequency=Math.round((p.payments_fl+p.payments_ul)/p.unique_total*100)/100;sources.frequency='Платежи / уникальные плательщики за период файла';
    } else sources.frequency='Нет данных';
    sources.leads=data.leads?'Исходный файл':'Сценарий генерации лидов';record.dkk={leads:data.leads||'Ожидает сегментации',gmv,frequency};record.sources={...record.sources,...sources};return record;
  }
  function routeStage(record) {
    const gmv=record.dkk.gmv,unique=record.payment.unique_total;let segment='Требует проверки',owner='',support='',reason='';
    if(record.eligible===false)reason='ОКВЭД вне диапазона 61–66';
    else if(record.eligible===null)reason='Нужно уточнить ОКВЭД';
    else if(gmv===null||unique===null)reason='Не хватает GMV или числа уникальных плательщиков';
    else if(gmv>800000000&&unique>100) {segment='КСБ';owner='Руководитель проекта CSM КСБ';support='Наблюдатель CSM ММБ';reason='GMV > 800 млн ₽ и > 100 уникальных плательщиков';}
    else if(gmv<=800000000&&unique<100) {segment='ММБ';owner='Руководитель проекта CSM ММБ';support='Эксперт/наставник CSM КСБ';reason='GMV ≤ 800 млн ₽ и < 100 уникальных плательщиков';}
    else reason=unique===100?'Ровно 100 уникальных плательщиков: граница не определена схемой':'GMV и число плательщиков указывают на разные сегменты';
    const synthetic=Boolean(record.synthetic_fields.gmv||record.synthetic_fields.okved||record.synthetic_fields.unique_total);
    const estimated=record.sources.gmv==='Оценка по объёму платежей'||Boolean(record.synthetic_fields.gmv);
    const status=segment==='Требует проверки'?'Требует проверки':synthetic?'Сценарная маршрутизация':estimated?'Подтвердить оценку GMV':'Готов к передаче';
    record.routing={segment,owner,support,reason,estimated,synthetic,status};if(!record.company_info.leads)record.dkk.leads=status;return record;
  }
  function processOne(input) {return routeStage(dkkStage(enrichmentStage(paymentStage(normalize(input)))));}
  const STAGES=[
    {id:'intake',name:'Приём данных',duration:4000,fields:['Проверка формата','Поиск строки заголовков','Сопоставление колонок'],run:normalize},
    {id:'payments',name:'Платежная аналитика',duration:12000,fields:PAYMENT_COLUMNS.map(x=>x[1]),run:paymentStage},
    {id:'enrichment',name:'ГигаПарсинг',duration:26000,fields:ENRICH_COLUMNS.map(x=>x[1]),run:enrichmentStage},
    {id:'dkk',name:'ДКК 360',duration:3000,fields:DKK_COLUMNS.map(x=>x[1]),run:dkkStage},
    {id:'routing',name:'Сегментация',duration:2000,fields:['Порог 800 млн ₽','Уникальные плательщики','КСБ / ММБ / проверка','Ответственный и сопровождение'],run:routeStage},
    {id:'export',name:'Итоговый Excel',duration:6000,fields:['Объединение результатов','Отдельные листы команд','Проверка полноты'],run:r=>r}
  ];
  async function run(rows,{onProgress=()=>{},signal,wait=ms=>new Promise(r=>setTimeout(r,ms))}={}) {
    let records=rows;const extra=Math.min(30000,rows.length*150);let elapsed=0;
    const total=STAGES.reduce((s,x)=>s+x.duration+(['dkk','routing'].includes(x.id)?0:extra/STAGES.length),0);
    for(let i=0;i<STAGES.length;i++) {
      const stage=STAGES[i],duration=stage.duration+(['dkk','routing'].includes(stage.id)?0:extra/STAGES.length),ticks=24;const output=[];
      for(let tick=0;tick<ticks;tick++) {
        if(signal?.aborted)throw new Error('Обработка остановлена');
        const target=Math.floor((tick+1)*records.length/ticks);
        while(output.length<target)output.push(stage.run(records[output.length]));
        onProgress({stage:i,id:stage.id,name:stage.name,stageProgress:(tick+1)/ticks,progress:Math.min(99,Math.floor((elapsed+duration*(tick+1)/ticks)/total*100)),processed:output.length,total:rows.length,company:(rows[Math.min(output.length,rows.length-1)]?.company_name||rows[Math.min(output.length,rows.length-1)]?.inn||''),fields:stage.fields,duration:total});
        await wait(duration/ticks);
      }
      elapsed+=duration;records=output;
    }
    if(signal?.aborted)throw new Error('Обработка остановлена');
    onProgress({stage:STAGES.length,id:'complete',progress:100,processed:rows.length,total:rows.length});return records;
  }
  function rowsFromSheet(sheet) {
    const matrix=g.XLSX.utils.sheet_to_json(sheet,{header:1,defval:'',raw:true,blankrows:false});
    let best=-1,bestScore=0;
    for(let i=0;i<Math.min(matrix.length,35);i++) {
      const fields=matrix[i].map(fieldFor).filter(Boolean);const set=new Set(fields);
      const score=set.size+(set.has('company_name')?3:0)+(set.has('inn')?3:0);
      if((set.has('company_name')||set.has('inn'))&&score>bestScore){best=i;bestScore=score;}
    }
    if(best<0)throw Error('Не распознаны заголовки. Нужен столбец «Наименование», «Компания» или «ИНН».');
    const headers=matrix[best].map((h,i)=>String(h||'Колонка '+(i+1)).trim());
    const rows=matrix.slice(best+1).filter(row=>row.some(v=>v!==''&&v!==null&&v!==undefined)).map(row=>{
      const item={};headers.forEach((h,i)=>{let key=h;let n=2;while(Object.hasOwn(item,key))key=h+' ('+(n++)+')';item[key]=row[i]??'';});return normalize(item);
    }).filter(row=>row.company_name||row.inn);
    return rows;
  }
  async function readFile(file) {
    if(!file?.size)throw Error('Файл пустой');if(file.size>5*1024*1024)throw Error('Максимальный размер — 5 МБ');
    const ext=file.name.split('.').pop().toLowerCase();if(!['xlsx','xls','csv','txt'].includes(ext))throw Error('Поддерживаются XLSX, XLS, CSV и TXT');
    const bytes=await file.arrayBuffer();let rows;
    const signature=new Uint8Array(bytes).slice(0,4);
    if(ext==='xlsx' && !(signature[0]===0x50&&signature[1]===0x4b&&signature[2]===3&&signature[3]===4))throw Error('Содержимое файла не соответствует XLSX');
    if(ext==='xls' && !(signature[0]===0xd0&&signature[1]===0xcf&&signature[2]===0x11&&signature[3]===0xe0))throw Error('Содержимое файла не соответствует XLS');
    if(ext==='txt'||ext==='csv') {
      let text;try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch(_){text=new TextDecoder('windows-1251').decode(bytes);}
      text=text.replace(/^\uFEFF/,'').trim();if(!text)throw Error('Файл пустой');
      if(ext==='txt')rows=[normalize(text)];else {const wb=g.XLSX.read(text,{type:'string',raw:true});rows=rowsFromSheet(wb.Sheets[wb.SheetNames[0]]);}
    } else {const wb=g.XLSX.read(new Uint8Array(bytes),{type:'array',cellFormula:false,cellHTML:false});rows=rowsFromSheet(wb.Sheets[wb.SheetNames[0]]);}
    if(!rows.length)throw Error('Нет строк с компаниями');if(rows.length>1000)throw Error('Максимум 1 000 компаний в одном файле');
    return rows;
  }
  const pick=(data,columns)=>Object.fromEntries(columns.map(([key,label])=>[label,data[key]??'']));
  function exportWorkbook(records) {
    const wb=g.XLSX.utils.book_new();
    const rows=records.map(r=>({...pick(r.payment,PAYMENT_COLUMNS),'Выручка, руб.':r.payment.revenue??'','Выручка (комментарий)':r.payment.revenue_comment,...pick(r.enrichment,ENRICH_COLUMNS),...pick(r.dkk,DKK_COLUMNS),'Источник GMV':r.sources.gmv,'Источник частотности':r.sources.frequency,'Синтетические поля':Object.keys(r.synthetic_fields).map(key=>PAYMENT_COLUMNS.concat(ENRICH_COLUMNS,DKK_COLUMNS).find(x=>x[0]===key)?.[1]||key).join('; '),'Сегмент маршрутизации':r.routing.segment,'Статус лида':r.routing.status,'Ответственный':r.routing.owner,'Сопровождение':r.routing.support,'Условие маршрутизации':r.routing.reason,'Финтех-профиль':r.classification.segment,'Примечания':r.notes.join(' ')}));
    const add=(name,rows)=>{const sheet=g.XLSX.utils.json_to_sheet(rows);sheet['!cols']=Array(40).fill({wch:26});sheet['!autofilter']={ref:sheet['!ref']||'A1'};g.XLSX.utils.book_append_sheet(wb,sheet,name);};
    add('Итог',rows);add('Платежная аналитика',records.map(r=>pick(r.payment,PAYMENT_COLUMNS)));
    add('ГигаПарсинг',records.map(r=>({'ИНН':r.payment.inn,'Наименование':r.payment.company_name,...pick(r.enrichment,ENRICH_COLUMNS)})));
    add('ДКК 360',records.map(r=>({'ИНН':r.payment.inn,'Наименование':r.payment.company_name,...pick(r.dkk,DKK_COLUMNS),'Источник GMV':r.sources.gmv,'Источник частотности':r.sources.frequency,'Сегмент':r.routing.segment,'Ответственный':r.routing.owner,'Сопровождение':r.routing.support,'Статус лида':r.routing.status,'Основание':r.routing.reason})));
    add('Источники полей',records.flatMap(r=>Object.entries(r.sources).map(([field,source])=>({'ИНН':r.payment.inn,'Наименование':r.payment.company_name,'Поле':PAYMENT_COLUMNS.concat(ENRICH_COLUMNS,DKK_COLUMNS).find(x=>x[0]===field)?.[1]||field,'Источник':source}))));
    add('Исходные данные',records.map(r=>r.company_info.source_fields||{}));
    return new Blob([g.XLSX.write(wb,{type:'array',bookType:'xlsx'})],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  }
  g.ClientPipeline={normalize,amount,fieldFor,readFile,paymentStage,enrichmentStage,dkkStage,routeStage,processOne,run,exportWorkbook,stages:STAGES,paymentColumns:PAYMENT_COLUMNS,enrichmentColumns:ENRICH_COLUMNS,dkkColumns:DKK_COLUMNS};
})(globalThis);
