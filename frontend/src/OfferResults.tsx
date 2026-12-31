import {useState} from 'react'
import {person,profiles,labels,type Report,type Quote,type Row,type RequestData} from './offer'
import {money,download} from './audit'

const state={unknown:'待补证',conflict:'实付冲突',not_targeted:'未向此组报价',consistent:'未见低报',understated:'低报'}

// Retain the existing discounts as well as the advertised totals when fixing checkout.
function checkoutChecklist(data:Report,request:RequestData){
  const s=request.scope
  const lines=[
    (data.synthetic?'【合成演示】':'')+'收银复核单 · 保留当前宣传承诺',
    [s.platform,s.shop,s.product_id,s.sku_id,s.specs,s.quantity+'件',s.region,s.channel,s.service,s.period].join(' / '),
    '页面 '+request.source_ref+'　核查时点 '+request.observed_at,
    '原文 '+request.copy_text,
    '每组用相同商品、数量、区域、渠道、服务与活动时段复现。修复后重新取证，检查各组优惠是否保留。按单个订单列差额，不推算顾客人数或总损失。',
  ]
  for(const row of data.rows){
    if(row.promised_fen==null)continue
    const promises=data.clauses.filter(c=>c.profiles.includes(row.profile)&&c.amount_fen===row.promised_fen)
    lines.push('',person(row.profile)+'　'+state[row.status],
      '适用报价 '+promises.map(c=>c.clause).join(' / '),
      '凭证 '+(row.refs.join('、')||'缺少')+'　实付 '+money(row.amount_fen))
    if(row.amount_fen===null)lines.push('先补证，核查能否按 '+money(row.promised_fen)+' 成交')
    else lines.push((row.gap_fen?'至少还应减 '+money(row.gap_fen)+'，':'保留现有优惠，')+
      '复测应付不高于 '+money(Math.min(row.promised_fen,row.amount_fen)))
    lines.push('复测凭证 __________　实付 __________')
  }
  return lines.join('\r\n')
}
function Prices({quote,profile}:{quote:Quote,profile:string}){
  const matched=quote.clauses.filter(c=>c.profiles.includes(profile))
  return <div className="oc-origin">
    {matched.length===0?'原文未向这组人报价':<>适用原文　{matched.map(c=>c.clause).join(' / ')}{matched.length>1?'（取最低价）':''}</>}
  </div>
}

export function Plan({quote}:{quote:Quote}){
  return quote.unresolved?<p role="alert" className="oc-warn">{quote.unresolved}</p>:<>
    <h3>需要 {Object.keys(quote.promised_by_profile).length} 组凭证</h3>
    <p>以下仅解析了宣传承诺，尚未核实收银结果。可以先录入一组。</p>
    {profiles.map(p=>quote.promised_by_profile[p]!=null&&
      <div className="oc-pair" key={p}><span>{person(p)}</span><strong>{money(quote.promised_by_profile[p])}</strong></div>)}
    {!!quote.ignored?.length&&<p>未计入商品价　{quote.ignored.join('、')}</p>}
  </>
}

function Cash({row}:{row:Row}){
  return <>
    <div className="oc-figures">
      <div>承诺最低价<b>{money(row.promised_fen)}</b></div>
      <div>收银实付<b>{money(row.amount_fen)}</b></div>
      <div>比承诺多付<b className={row.gap_fen?'oc-red':''}>{money(row.gap_fen)}</b></div>
    </div>
    {!!row.refs.length&&<p>凭证　{row.refs.join('、')}</p>}
    {row.alternatives.length>0&&<div className="oc-routes">
      <b>同一会员身份下，其他已核实的结算结果</b>
      {row.alternatives.map(x=><div key={x.profile}>
        {x.add.map(a=>a==='coupon'?'领券':'交旧').join('并')}后付 {money(x.amount_fen)}，现金少付 {money(x.delta_fen)}
      </div>)}
      <small>是否有券、旧机是否符合条件需另核实。交旧还要交出旧机，现金差额未扣旧机价值。</small>
    </div>}
  </>
}

export function Results({data,request,busy,retest}:{data:Report,request:RequestData,busy:boolean,retest:(copy:string)=>void}){
  const [focus,setFocus]=useState(data.affected[0]?.profile||data.missing[0]||Object.keys(data.promised_by_profile).sort()[0]||'000')
  const [draft,setDraft]=useState(request.candidate_copy||data.repair?.text||'')
  const row=data.rows.find(r=>r.profile===focus)!
  const candidate=draft===request.candidate_copy?data.candidate:null
  const save=()=>download('offer-'+data.analysis_id.slice(0,10)+'.json',JSON.stringify({request,report:data},null,2),'application/json')
  return <>
    <div className={'oc-decision '+data.decision} role="status">
      <strong>{data.decision==='understated'?data.affected.length+' 组多付，已核实最大差额 '+money(data.worst_gap_fen):
        data.decision==='consistent'?'已覆盖全部报价人群，未见低报':'证据不足，暂不能判定整页'}</strong>
      <p>{data.unresolved||('原稿覆盖 '+Object.keys(data.promised_by_profile).length+' 组，'+(data.missing.length?'还需核实 '+data.missing.length+' 组。':'已逐组核对。')+'组数不代表顾客人数。')}</p>
    </div>
    {data.problems.map((item,i)=><p className="oc-warn" key={i}>{person(item.profile)}　{item.reason}</p>)}
    {!!data.ignored?.length&&<p>未计入商品价　{data.ignored.join('、')}</p>}
    {!data.unresolved&&<>
      <h3>这位顾客能买到吗？</h3>
      <div className="oc-switches">{labels.map((pair,i)=><div key={i}>{pair.map((name,j)=>
        <button key={name} type="button" aria-pressed={focus[i]===String(j)} onClick={()=>setFocus(focus.substring(0,i)+j+focus.substring(i+1))}>{name}</button>)}</div>)}</div>
      <div className="oc-card" aria-live="polite">
        <strong>{row.status==='unknown'?'此组需补证':state[row.status]}</strong>
        <Prices quote={data} profile={focus}/>
        <Cash row={row}/>
      </div>
      {data.affected.length>0&&<div className="oc-help">
        <b>保留宣传承诺，先排查收银规则</b>
        {data.affected.map(({profile})=>{
          const target=data.rows.find(r=>r.profile===profile)!
          return <p key={profile}>{person(profile)}　至少还应减 {money(target.gap_fen)}，应付不高于 {money(target.promised_fen)}</p>
        })}
        <button type="button" onClick={()=>download('checkout-'+data.analysis_id.slice(0,10)+'.txt',checkoutChecklist(data,request),'text/plain;charset=utf-8')}>下载收银复核单</button>
      </div>}
      <h3>逐组核对</h3>
      <div className="oc-rows">{data.rows.map(r=>
        <button type="button" key={r.profile} className={'oc-line '+r.status} aria-pressed={focus===r.profile} onClick={()=>setFocus(r.profile)}>
          <span>{person(r.profile)}</span><b>{r.gap_fen?'多付 '+money(r.gap_fen):state[r.status]}</b>
        </button>)}</div>
      {data.missing.length>0?<div className="oc-warn">
        需补证　{data.missing.map(person).join('、')}。先核实这些组合，再复检整页。
      </div>:<>
        <h3>{data.repair?'若收银规则无误，修改价格段':'复检自拟价格段'}</h3>
        {data.repair&&<p>这份建议会提高低报人群的标价。请确认活动规则后再使用，已发现的实付差额仍需处理。</p>}
        <p>只替换价格段，保留原有商品、服务与活动说明。复检会检查人群是否增减、每组报价是否与实付逐分相同。</p>
        <textarea value={draft} aria-label="修改后的价格段" rows={4} maxLength={4000} disabled={busy} onChange={e=>setDraft(e.target.value)}/>
        <div className="oc-tools">
          <button type="button" className="primary" disabled={busy||!draft.trim()} onClick={()=>retest(draft)}>复检改稿</button>
          {data.repair&&draft!==data.repair.text&&<button disabled={busy} onClick={()=>setDraft(data.repair!.text)}>恢复建议稿</button>}
        </div>
        {candidate&&<div id="oc-verdict" className={candidate.verified?'oc-good':'oc-warn'} role="status">
          <b>{candidate.verified?'改稿复检通过，报价人群和各组实付均已核对':candidate.reason}</b>
          {!!candidate.removed.length&&<div>遗漏　{candidate.removed.map(person).join('、')}</div>}
          {!!candidate.added.length&&<div>新增　{candidate.added.map(person).join('、')}</div>}
          {!!candidate.mismatches.length&&<div>价格不符　{candidate.mismatches.map(person).join('、')}</div>}
        </div>}
      </>}
    </>}
    <button type="button" disabled={busy||!!request.candidate_copy&&draft!==request.candidate_copy} onClick={save}>导出核价记录</button>
    <p className="oc-fine">包含原始输入及上次提交的核查结果，仅在本机保存。重新导入时会重新计算。</p>
  </>
}
