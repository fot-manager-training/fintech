/* Local, deterministic simulation. No model, registry or company-site requests. */
(function (g) {
  'use strict';
  const BASE = {NameAnalyst:1.8, WebAnalyst:2, RegistryAnalyst:0.7, Arbiter:1.8};
  const FIN = ['платёжный шлюз','платежный шлюз','эквайр','процессинг','финтех','fintech','payment gateway','антифрод','antifraud','скоринг','scoring','kyc','aml','bnpl','необанк','neobank','цифровой банк','онлайн-кредит','краудлендинг','крипто','crypto','блокчейн','blockchain','электронный кошел','инвестиционная платформа','insurtech','open banking'];
  const MONEY = ['платёж','платеж','payment','банк','bank','кредит','страхов','инвест','брокер','финансов','займ','денежн'];
  const TECH = ['платформ','программ','автоматизац','api','sdk','цифров','онлайн','мобильн','технолог','алгоритм','сервис'];
  const OTHER = ['строитель','логистик','медицин','образован','ресторан','пекар','мебел','туризм','грузоперевоз','сельск','бухгалтер','erp','производств'];
  const FIN_CODES = ['64.19','64.92','64.99','66.11','66.12','66.19'];
  const IT_CODES = ['62.01','62.02','63.11','58.29'];
  const KEY = 'fintech-emulation-v1';
  const low = s => String(s ?? '').toLowerCase().replace(/ё/g,'е');
  const find = (s, words) => words.filter(w => {
    const text=low(s), word=low(w); let pos=text.indexOf(word);
    while(pos>=0) {
      const before=text.slice(Math.max(0,pos-35),pos);
      const after=text.slice(pos+word.length,pos+word.length+24);
      if (!/(?:не|без|нет)\s+(?:\S+\s+){0,2}$/u.test(before) && !/^\S*\s+(?:не\s+(?:разраб|предостав|использ)|отсутств)/u.test(after)) return true;
      pos=text.indexOf(word,pos+word.length);
    }
    return false;
  });
  const emptyState = () => ({agents:{}, codes:{}});
  let state=emptyState();
  try { const s=JSON.parse(g.localStorage?.getItem(KEY)||'null'); if(s?.agents && s?.codes) state=s; } catch (_) {}
  function persist() { try { g.localStorage?.setItem(KEY,JSON.stringify(state)); } catch (_) { /* Session still works when storage is disabled. */ } }
  function stats() { return Object.fromEntries(Object.entries(BASE).map(([name,base])=>{
    const s=state.agents[name]||{total:0,correct:0}; const accuracy=s.total?s.correct/s.total:null;
    return [name,{...s,accuracy,adapted:s.total>=10,base_weight:base,adaptive_weight:s.total>=10?base*(0.5+accuracy):base}];
  })); }
  const aliases = {
    software_name:['software_name','название по','наименование по','название продукта','наименование программного обеспечения'],
    company_name:['company_name','компания','название компании','наименование компании','организация','наименование (фио) правообладателя','правообладатель','сокращенное наименование','название','name','фирма'],
    inn:['inn','инн','tax_id'], website:['website','сайт','адрес сайта','url','сайт с документацией'],
    okved:['okved','оквэд','код оквэд','оквэд правообладателя','код продукта'],
    software_class:['software_class','класс по','класс программного обеспечения'],product_code:['product_code','код продукции','окпд','код окпд'],
    activity_text:['activity_text','description','описание','описание деятельности','деятельность','вид деятельности','activity'],
    site_text:['site_text','текст сайта','текст с сайта','описание сайта']
  };
  function normalize(input) {
    const out=Object.fromEntries(Object.keys(aliases).map(k=>[k,'']));
    if(typeof input==='string') {out.company_name=input.trim();out.activity_text=input.trim();return out;}
    for (const [k,v] of Object.entries(input||{})) {
      const key=low(k).trim().replace(/^\uFEFF/,'');
      const field=Object.keys(aliases).find(f=>aliases[f].some(a=>low(a)===key)) || Object.keys(aliases).find(f=>aliases[f].some(a=>a.length>4 && key.includes(low(a))));
      if(field && !out[field] && v!=null) out[field]=String(v).trim();
    }
    return out;
  }
  function evidence(text) {
    const strong=find(text,FIN), money=find(text,MONEY), tech=find(text,TECH), other=find(text,OTHER);
    const incidental=/(?:принима\S*|доступна|доступны)\s+(?:\S+\s+){0,2}(?:оплат|платеж)|оплата\s+(?:банковск|карт)/u.test(low(text));
    const positive=strong.length>0 || (money.length>0 && tech.length>0 && !incidental);
    return {strong,money,tech,other,positive,incidental};
  }
  function vote(text, kind) {
    const e=evidence(text); let verdict='Не FinTech',confidence=0.45,reason='Недостаточно признаков финансового технологического продукта.';
    if(e.positive) {verdict='FinTech';confidence=Math.min(0.9,0.72+e.strong.length*0.04+(e.tech.length?0.04:0));reason='Финансовый продукт: '+[...e.strong,...e.money,...e.tech].slice(0,7).join(', ')+'.';}
    else if(e.other.length || e.incidental) {confidence=0.82;reason=e.incidental?'Приём оплаты сам по себе не делает компанию финтехом.':'Основная деятельность: '+e.other.join(', ')+'.';}
    else if(e.money.length) {confidence=0.55;reason='Есть финансовые термины, но технологический продукт не подтверждён.';}
    return {verdict,confidence,reasons:[reason],decision_path:'emulation_'+kind,criteria_details:{company_name_keywords:[...e.strong,...e.money],fintech_keywords:e.strong,non_fintech_signals:e.other,llm_reasoning:'Эмуляция: '+reason}};
  }
  function classify(input) {
    const data=normalize(input), votes={},abstained={}, criteria={};
    const nameText=[data.company_name,data.software_name].join(' ');
    const nameEvidence=evidence(nameText);
    if(nameText.trim() && (nameEvidence.positive || nameEvidence.money.length || nameEvidence.other.length)) {
      votes.NameAnalyst=vote(nameText,'name');
      votes.NameAnalyst.criteria_details.software_name_keywords=find(data.software_name,[...FIN,...MONEY]);
    } else abstained.NameAnalyst={reasons:['В названии нет отраслевых признаков; агент воздержался.']};
    if(data.site_text) {votes.WebAnalyst=vote(data.site_text,'web');votes.WebAnalyst.reasons.unshift('Анализ предоставленного текста сайта; сайт не загружался.');}
    else abstained.WebAnalyst={reasons:['Текст сайта не предоставлен. В эмуляции сайт не загружается; адрес не подтверждает деятельность.']};
    const code=data.okved.slice(0,5), regText=[data.activity_text,data.software_class].join(' ');
    if(code || regText.trim()) {
      const v=vote(regText,'registry'); const financial=FIN_CODES.includes(code);const it=IT_CODES.includes(code);
      if(!evidence(regText).positive && (financial||low(data.software_class).includes('12.11'))) {
        v.verdict='FinTech';v.confidence=0.58;v.reasons=['Финансовый реестровый признак; без описания технологии этого недостаточно для подтверждения.'];
      }
      v.criteria_details={...v.criteria_details,okved_code:code,okved_match:financial?'exact':it?'it':null,software_class:data.software_class,class_match:low(data.software_class).includes('12.11')?'strong':null,activity_keywords:find(regText,FIN)};
      votes.RegistryAnalyst=v;
    } else abstained.RegistryAnalyst={reasons:['Коды, класс ПО и описание деятельности не указаны.']};
    const initial=Object.values(votes), conflict=new Set(initial.map(v=>v.verdict)).size>1;
    const needArbiter=conflict || initial.length===0 || Math.max(...initial.map(v=>v.confidence))<0.8;
    const context=[data.company_name,data.software_name,data.activity_text,data.site_text].join(' ');
    if(needArbiter) {
      votes.Arbiter=vote(context,'arbiter');
      votes.Arbiter.reasons.unshift(conflict?'Арбитр сопоставил противоречивые признаки.':'Арбитр проверил неполные данные.');
    }
    const weights=stats(); let ft=0,nft=0;
    for(const [name,v] of Object.entries(votes)) {(v.verdict==='FinTech'?()=>ft+=v.confidence*weights[name].adaptive_weight:()=>nft+=v.confidence*weights[name].adaptive_weight)(); criteria[name]=v.criteria_details;}
    let total=ft+nft,gap=total?Math.abs(ft-nft)/total:0, winner=ft>nft?'FinTech':'Не FinTech';
    const supporters=Object.entries(votes).filter(([,v])=>v.verdict===winner);
    let confidence=supporters.length? supporters.reduce((s,[n,v])=>s+v.confidence*weights[n].adaptive_weight,0)/supporters.reduce((s,[n])=>s+weights[n].adaptive_weight,0):0.3;
    const debate=conflict && gap<0.3;
    const revisions=[];
    if(debate) {
      for(const [name,v] of Object.entries(votes)) {
        const counter=Object.entries(votes).filter(([,other])=>other.verdict!==v.verdict).map(([other])=>other);
        if(!counter.length) continue;
        const before=v.confidence;
        v.confidence=Math.round(Math.max(0.3,before-0.08)*100)/100;
        v.reasons.push('Дебаты: '+counter.join(', ')+' дали противоположную оценку; уверенность снижена до '+Math.round(v.confidence*100)+'%.');
        revisions.push({agent:name,before,after:v.confidence,counter_agents:counter});
      }
      ft=0;nft=0;
      for(const [name,v] of Object.entries(votes)) {if(v.verdict==='FinTech')ft+=v.confidence*weights[name].adaptive_weight;else nft+=v.confidence*weights[name].adaptive_weight;}
      total=ft+nft;gap=total?Math.abs(ft-nft)/total:0;winner=ft>nft?'FinTech':'Не FinTech';
      const supporting=Object.entries(votes).filter(([,v])=>v.verdict===winner);
      confidence=supporting.reduce((s,[n,v])=>s+v.confidence*weights[n].adaptive_weight,0)/supporting.reduce((s,[n])=>s+weights[n].adaptive_weight,0);
    }
    const notes=[];
    if(conflict) {confidence=Math.min(confidence,0.55+gap*0.3);notes.push('Агенты расходятся: уверенность снижена.');}
    const e=evidence(context);
    if(!e.positive && !e.other.length && !e.incidental) {confidence=Math.min(confidence,0.55);notes.push('Данных недостаточно для подтверждённого решения.');}
    if(data.website && !data.site_text) notes.push('Сайт не проверялся: для WebAnalyst добавьте столбец «Текст сайта».');
    const prior=state.codes[code];
    if(prior?.total>=5) {
      const p=prior.fintech/prior.total; const adjustment=(winner==='FinTech'?p-0.5:0.5-p)*0.16;
      confidence=Math.min(confidence<0.6?0.59:0.95,Math.max(0.1,confidence+adjustment));notes.push('Учтена подтверждённая пользователем история кода.');
    }
    confidence=Math.round(confidence*100)/100;
    const segment=confidence<0.6?'Требует проверки':winner;
    const reasons=Object.values(votes).flatMap(v=>v.reasons).concat(notes);
    return {company_info:data,segment,confidence,verdict:winner,risk_level:confidence>=0.8?'low':confidence>=0.6?'medium':'high',reasons,justification:reasons.join(' '),voting_details:votes,abstained_details:abstained,all_criteria:criteria,recommended_products:segment==='FinTech'?['Рассмотреть финтех-решения после проверки профиля компании']:[],simulation:true,decision_path:debate?'emulation_debate':'emulation_consensus',gap,debate_performed:debate,debate_revisions:revisions,arbiter_used:needArbiter};
  }
  function feedback(body) {
    if(!['FinTech','Не FinTech'].includes(body.correct_verdict)) throw Error('Некорректный вердикт обратной связи');
    for(const [name,v] of Object.entries(body.voting_details||{})) if(name in BASE) {
      const s=state.agents[name] ||= {total:0,correct:0};s.total++;if(v.verdict===body.correct_verdict)s.correct++;
    }
    const code=normalize(body.company_info).okved.slice(0,5);
    if(code) {const s=state.codes[code] ||= {total:0,fintech:0};s.total++;if(body.correct_verdict==='FinTech')s.fintech++;}
    persist(); return {ok:true,stats:stats()};
  }
  function memory() {return {ok:true,okved_stats:Object.fromEntries(Object.entries(state.codes).map(([k,s])=>[k,{...s,fintech_ratio:s.fintech/s.total,active:s.total>=5}])),reference:{fintech_okved:Object.fromEntries(FIN_CODES.map(c=>[c,'Финансовая деятельность, требуется технологический контекст'])),fintech_class_po:{'12.11':'ПО для финансовой деятельности'},learned_okved:{},learned_class_po:{}}};}
  async function readFile(file) {
    if(!file || !file.size) throw Error('Файл пустой');if(file.size>5*1024*1024)throw Error('Максимальный размер — 5 МБ');
    const ext=file.name.split('.').pop().toLowerCase();if(!['txt','csv','xls','xlsx'].includes(ext))throw Error('Поддерживаются XLSX, XLS, CSV и TXT');
    const buffer=await file.arrayBuffer(); let rows;
    if(ext==='txt'||ext==='csv') {
      let text;try{text=new TextDecoder('utf-8',{fatal:true}).decode(buffer);}catch(_){text=new TextDecoder('windows-1251').decode(buffer);}
      text=text.replace(/^\uFEFF/,'').trim();if(!text)throw Error('Файл пустой');
      if(ext==='txt') rows=[text];else {
        const wb=g.XLSX.read(text,{type:'string',raw:true});rows=g.XLSX.utils.sheet_to_json(wb.Sheets[wb.SheetNames[0]],{defval:'',raw:false});
      }
    } else {
      const wb=g.XLSX.read(new Uint8Array(buffer),{type:'array',cellText:true,cellFormula:false,cellHTML:false});
      rows=g.XLSX.utils.sheet_to_json(wb.Sheets[wb.SheetNames[0]],{defval:'',raw:false});
    }
    if(!rows.length)throw Error('Нет строк с данными');if(rows.length>50)throw Error('Максимум 50 строк с данными');
    const normalized=rows.map(normalize);
    if(normalized.some(r=>!Object.values(r).some(Boolean)))throw Error('Не распознаны заголовки. Используйте столбцы «Компания», «Название ПО», «Описание», «ОКВЭД», «Текст сайта».');
    return normalized;
  }
  function exportWorkbook(results) {
    const rows=results.map(r=>({'Компания':r.company_info.company_name,'Название ПО':r.company_info.software_name,'ИНН':r.company_info.inn,'Сайт':r.company_info.website,'ОКВЭД':r.company_info.okved,'Сегмент':r.segment,'Уверенность, %':Math.round(r.confidence*100),'Обоснование':r.justification,'Режим':'Эмуляция','Голосование':Object.entries(r.voting_details).map(([n,v])=>`${n}: ${v.verdict} (${Math.round(v.confidence*100)}%)`).join('; ')}));
    const wb=g.XLSX.utils.book_new();g.XLSX.utils.book_append_sheet(wb,g.XLSX.utils.json_to_sheet(rows),'Результаты');
    return new Blob([g.XLSX.write(wb,{type:'array',bookType:'xlsx'})],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  }
  async function api(url,options={}) {
    const body=options.body?JSON.parse(options.body):{};
    if(url.endsWith('/download'))return {ok:true,headers:new Headers({'Content-Disposition':'attachment; filename=fintech_results.xlsx'}),blob:async()=>exportWorkbook(body.results)};
    let result;if(url.endsWith('/feedback'))result=feedback(body);else if(url.endsWith('/weights'))result={ok:true,stats:stats()};else if(url.endsWith('/memory'))result=memory();else throw Error('Неизвестная локальная операция');
    return {ok:true,json:async()=>result};
  }
  g.FintechClassifier={normalize,classify,readFile,exportWorkbook,feedback,stats,memory,api};
})(globalThis);
