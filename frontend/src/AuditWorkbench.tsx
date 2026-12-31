/// <reference types="vite/client" />
import {useEffect,useRef,useState} from 'react'
import pages from '../../examples/audit/pages.csv?raw'
import proofs from '../../examples/audit/proofs.csv?raw'
import pageHeader from '../../examples/audit/pages-template.csv?raw'
import proofHeader from '../../examples/audit/proofs-template.csv?raw'
import {download, issues, money, nextStep, priority, reason, statuses, statusLabels, workOrder, type Batch, type Entry, type Row, type Status} from './audit'
import './audit.css'

type Filter='all'|Status|'repair'
const mb=1024*1024
function restore(b:Batch){
  return {batch_id:b.batch_id, source:b.source, edits:b.edits}
}
async function fromFiles(list:File[]){
  if(list.length>200)throw Error('一次最多导入 200 份文件')
  if(list.reduce((n,f)=>n+f.size,0)>(list.length===1?35:16)*mb)throw Error('文件过大，请拆分批次')
  const files=await Promise.all(list.map(async f=>({name:f.name,text:await f.text()})))
  if(files.length===1){
    // Stored verdicts are never rendered. The server recomputes the typed inputs.
    const saved=tryRead(files[0].text)
    if(saved?.batch_version===1 && saved.source && saved.batch_id)return restore(saved)
  }
  return {files}
}
function tryRead(text:string){
  try{return JSON.parse(text)}catch{return null} // per-file diagnostics come from the API
}
async function fromTables(a:File,b:File|null){
  if(a.size>4*mb||(b&&b.size>4*mb))throw Error('每张表最多 4 MiB')
  return {pages_csv:await a.text(),proofs_csv:b?await b.text():null}
}

function RowDetail({row,entry,edit,review,busy}:{row:Row;entry:Entry;edit?:string;review:(draft:string)=>void;busy:boolean}){
  const r=row
  const initial=edit??r.repair?.text??entry.payload.candidate_copy??''
  const [draft,setDraft]=useState(initial)
  const dirty=draft!==initial
  const s=entry.payload.scope
  return <aside className="au-detail" aria-label="核查明细">
    <div className="au-between"><span className={'au-tag '+r.status}>{statusLabels[r.status]}</span><small>原序号 {r.index}{r.synthetic?' · 合成演示':''}</small></div>
    <h3>{r.label}</h3>
    <div className="au-meta">{[r.platform,s?.shop,r.sku,s?.specs,s?.region,s?.eligibility].filter(Boolean).join(' / ')}</div>
    {r.text&&<blockquote>{r.text}</blockquote>}
    {entry.payload.candidate_copy&&<p>原候选稿　{entry.payload.candidate_copy}</p>}
    {r.duplicate_of&&<p>与第 {r.duplicate_of} 条输入相同，保留两条记录。</p>}
    <div className="au-values">
      <span>宣传价<b>{money(r.advertised_fen)}</b></span>
      <span>{r.verified_fen!==null?'独立核价':'规则试算'}<b>{money(r.verified_fen??r.calculated_fen)}</b></span>
      <span>应付减宣传<b className={(r.gap_fen??0)>0?'au-red':''}>{money(r.gap_fen)}</b></span>
    </div>
    <h4>{issues(r)}</h4>
    <p>{nextStep(r)}</p>
    {r.result?.condition_checks?.map((c,i)=><div key={i}>{c.status==='disclosed'?'✓ 已披露':'⚠ 请补充'}　{c.text}</div>)}
    {(entry.payload.evidence||[]).map((e,i)=><div className="au-proof" key={i}>{reason(e.source_kind)} · {e.evidence_id} · {money(e.amount_fen)}<br/>{e.mandatory_conditions?.join('，')}</div>)}
    {r.result?.scenarios?.map(v=><p key={v.scenario_id}>情景 {v.scenario_id}　即付 {money(v.checkout_pay_now_fen)} · 累计 {money(v.total_cost_to_use_fen)}</p>)}
    {r.kind==='scan'&&r.retest&&<section className="au-editor">
      <h4>{dirty?'已修改 · 尚未复检':r.repair?'修订稿复检通过 · 供人工终审':'修订稿尚不可用'}</h4>
      {!dirty&&r.retest.reasons.length>0&&<p role="status">{r.retest.reasons.map(reason).join(' · ')}</p>}
      {!dirty&&r.repair&&<p>新稿价差 {money(r.repair.gap_fen)}，原页面结论保留。</p>}
      <textarea aria-label="编辑修订稿" rows={3} maxLength={10000} value={draft} disabled={busy} onChange={e=>setDraft(e.target.value)}/>
      <div className="au-actions">
        <button id="audit-recheck" type="button" onClick={()=>review(draft)} disabled={busy||!draft.trim()}>按原凭证复检</button>
        {edit!==undefined&&<button type="button" disabled={busy} onClick={()=>review('')}>恢复自动建议</button>}
      </div>
      <small>仅保存复检结果。切换行或导出时不包含尚未复检的编辑。</small>
    </section>}
    <details><summary>原始输入与逐项依据</summary><pre>{JSON.stringify({input:entry.payload,result:r.result,repair:r.repair},null,2)}</pre></details>
  </aside>
}

export default function AuditWorkbench(){
  const modal=useRef<HTMLDialogElement>(null)
  const form=useRef<HTMLFormElement>(null)
  const active=useRef<AbortController|null>(null)
  const [batch,setBatch]=useState<Batch>()
  const [query,setQuery]=useState('')
  const [filter,setFilter]=useState<Filter>('all')
  const [focus,setFocus]=useState<number>()
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [showImport,setShowImport]=useState(true)
  const [pageFile,setPageFile]=useState<File|null>(null)
  const [proofFile,setProofFile]=useState<File|null>(null)
  useEffect(()=>()=>active.current?.abort(),[])
  function cancel(){
    active.current?.abort()
    setBusy(false)
  }
  function reset(){
    cancel()
    setError('');setBatch(undefined);setQuery('');setFilter('all');setFocus(undefined)
    setPageFile(null);setProofFile(null);setShowImport(true);form.current?.reset()
  }
  async function run(body:object,recheck=false){
    cancel()
    const ctrl=new AbortController()
    active.current=ctrl
    setBusy(true);setError('')
    if(!recheck)setBatch(undefined)
    try{
      const input=await body
      if(ctrl.signal.aborted)return
      const res=await fetch('/api/compliance/batch',{method:'POST',signal:ctrl.signal,headers:{'Content-Type':'application/json'},body:JSON.stringify({batch_version:1,...input})})
      const data=await res.json()
      if(ctrl.signal.aborted)return
      if(!res.ok)throw Error(typeof data.detail==='string'?data.detail:'请使用本版模板或完整存档')
      setBatch(data)
      if(!recheck){
        setFilter('all');setQuery('');setFocus(undefined);setShowImport(false)
        form.current?.reset();setPageFile(null);setProofFile(null)
      }
    }catch(cause){
      if(!ctrl.signal.aborted)setError(cause instanceof Error?cause.message:'导入失败，请检查文件后重试')
    }finally{if(!ctrl.signal.aborted)setBusy(false)}
  }
  const summary=batch?.summary
  const rows=(batch?.rows||[]).filter(row=>
    (filter==='all'||(filter==='repair'?row.repair&&row.status!=='consistent':row.status===filter))&&
    [row.label,row.platform,row.sku,row.text,issues(row),...row.warnings].join(' ').toLowerCase().includes(query.trim().toLowerCase())
  ).sort(priority)
  const selected=rows.find(row=>row.index===focus)||rows[0]
  const pick=(f:Filter)=>{setFilter(f);setFocus(undefined)}
  const base='audit-'+batch?.batch_id.slice(0,10)
  function recheck(text:string){
    if(!batch||!selected)return
    const edits={...batch.edits}
    if(text)edits[selected.index]=text
    else delete edits[selected.index]
    if(filter==='repair'){setFilter('all');setFocus(selected.index)}
    void run({...restore(batch),edits},true)
  }
  return <>
    <button id="audit-open" type="button" onClick={()=>modal.current?.showModal()}>批量上架核查</button>
    <dialog ref={modal} className="au" aria-labelledby="audit-title" onClose={cancel}>
      <header className="au-between">
        <div><h2 id="audit-title">批量上架核查</h2><small>同款、同条件核价 · 原稿与修订稿分开检查</small></div>
        <div className="au-actions">
          {batch&&<><button type="button" onClick={()=>setShowImport(!showImport)}>{showImport?'收起导入':'导入新批次'}</button>
          <button type="button" onClick={reset}>清空</button></>}
          <button type="button" aria-label="关闭批量核查" onClick={()=>modal.current?.close()}>关闭</button>
        </div>
      </header>
      {showImport&&<div className="au-import">
        <div className="au-intro">
          <div><h3>把要改的页面排在前面</h3><p>一次核对最多 200 条。先核实收银差额，再检查条款和资格，最后导出逐件修改单。</p></div>
          <button type="button" id="audit-demo" className="primary" disabled={busy} onClick={()=>void run({pages_csv:pages,proofs_csv:proofs})}>试跑 24 条合成样例</button>
        </div>
        <div className="au-sources">
          <section>
            <h3>已有核对报告</h3>
            <p>可多选侧栏报告、工作台核价单或 v2 原始 JSON。单选本工具的批次存档可重算并恢复修订。</p>
            <label>选择 JSON，选完自动核查<input id="audit-json" type="file" multiple accept=".json" disabled={busy}
              onChange={e=>{const files=Array.from(e.target.files||[]);e.target.value='';if(files.length)void run(fromFiles(files))}}/></label>
          </section>
          <form ref={form} onSubmit={e=>{e.preventDefault();if(pageFile)void run(fromTables(pageFile,proofFile))}}>
            <h3>从运营表格开始</h3>
            <p>按完整交易范围匹配两张 UTF-8 CSV。缺少独立凭证时只做初筛。</p>
            <div className="au-actions">
              <button type="button" onClick={()=>download('pages.csv','\ufeff'+pageHeader)}>下载页面模板</button>
              <button type="button" onClick={()=>download('proofs.csv','\ufeff'+proofHeader)}>下载凭证模板</button>
            </div>
            <label>公开页面表<input type="file" accept=".csv" disabled={busy} onChange={e=>setPageFile(e.target.files?.[0]??null)}/></label>
            <label>独立凭证表（选填）<input type="file" accept=".csv" disabled={busy} onChange={e=>setProofFile(e.target.files?.[0]??null)}/></label>
            <button type="submit" disabled={busy||!pageFile}>核对两张表</button>
          </form>
        </div>
        <small>本机规则复核，无需模型。只用已脱敏的授权资料。新导入会替换当前结果，关闭窗口保留本页数据，刷新前请导出。</small>
      </div>}
      {busy&&<div role="status" className="au-notice">正在逐项重算…　<button onClick={cancel}>停止等待</button></div>}
      {error&&<div role="alert" className="au-notice">{error}</div>}
      {summary&&batch&&<div className="au-results">
        <div className="au-between">
          <div><b>{summary.total} 条输入 · {summary.unique} 份不同分析</b>
            <p>{summary.synthetic>0&&<strong className="au-red">含 {summary.synthetic} 条合成演示　</strong>}独立核价 {summary.verified} 条{summary.synthetic>0?'（非演示 '+summary.verified_real+' 条）':''} · 修订建议待终审 {summary.repaired} 条</p></div>
          <div className="au-actions">
            <button id="audit-export" type="button" disabled={busy} onClick={()=>download(base+'.json',JSON.stringify(batch),'application/json')}>导出完整存档</button>
            <button id="audit-orders" type="button" className="primary" disabled={busy} onClick={()=>download(base+'-修改单.csv',workOrder(batch))}>导出全批修改单</button>
          </div>
        </div>
        <div className="au-counts">{statuses.map(k=><button key={k} className={k} aria-pressed={filter===k} onClick={()=>pick(filter===k?'all':k)}><span>{statusLabels[k]}</span><strong>{summary[k]}</strong></button>)}</div>
        <div className="au-between au-tools">
          <div className="au-actions">
            <button aria-pressed={filter==='all'} onClick={()=>{pick('all');setQuery('')}}>全部</button>
            <button aria-pressed={filter==='repair'} onClick={()=>pick('repair')}>仅看可终审的修改</button>
            <small>{rows.length} 条匹配</small>
          </div>
          <input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="搜索 SKU、平台、问题或原文" aria-label="搜索核查结果"/>
        </div>
        {selected?<div className="au-split">
          <div className="au-list" aria-label="按风险排列的核查结果">
            {rows.map(r=><button type="button" key={r.index} data-audit-index={r.index} aria-pressed={r.index===selected.index} onClick={()=>setFocus(r.index)}>
              <span className={'au-tag '+r.status}>{statusLabels[r.status]}</span>
              <span><b>{r.label}　{r.sku}</b><small>{r.platform}　{issues(r)}</small></span>
              <span><b className={(r.gap_fen??0)>0?'au-red':''}>{money(r.gap_fen)}</b><small>{r.verified_fen!=null?'核实差额':r.calculated_fen!=null?'试算差额':'待复核'}</small></span>
            </button>)}
          </div>
          <RowDetail key={[batch.batch_id,selected.index,batch.edits[selected.index]].join('/')} row={selected} entry={batch.source[selected.index-1]} edit={batch.edits[selected.index]} busy={busy} review={recheck}/>
        </div>:<p>没有符合当前条件的记录。选择「全部」可重置筛选。</p>}
        <small>存档包含输入与核对依据，请妥善保管。核对一致仅代表本次规则检查，未自动发布。批次 {batch.batch_id.slice(0,12)}</small>
      </div>}
    </dialog>
  </>
}
