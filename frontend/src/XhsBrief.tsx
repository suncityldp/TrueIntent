import {useEffect,useState} from 'react'
import {request} from './creatorApi'
import {goals,entries,type Entry,type Goal,type Note,type Page,type Report} from './xhsNote'

const options=Object.entries(goals)
export function Brief({note:n,edit}:{note:Note,edit:(patch:Partial<Note>)=>void}){
  return <>
    <div className="xn-fields">
      <label>主要目标<select aria-label="主要目标" value={n.goal} onChange={e=>edit({goal:e.target.value as Goal,guard:n.guard===e.target.value?'':n.guard})}>
        {options.map(([k,v])=><option value={k} key={k}>{v}</option>)}
      </select></label>
      <label>流量入口<select value={n.entry} onChange={e=>edit({entry:e.target.value as Entry})}>
        {Object.entries(entries).map(([k,v])=><option value={k} key={k}>{v}</option>)}
      </select></label>
    </div>
    {n.entry==='search'&&<label>实际查询词<input placeholder="读者会输入的问题，如双人陶艺多少钱" maxLength={100} value={n.query} onChange={e=>edit({query:e.target.value})}/></label>}
    <div className="xn-fields">
      <label>目标读者<input placeholder="谁在什么情境下阅读" maxLength={160} value={n.audience} onChange={e=>edit({audience:e.target.value})}/></label>
      <label>搜索词<input placeholder="主词在前，逗号分隔" maxLength={420} value={n.keywords} onChange={e=>edit({keywords:e.target.value})}/></label>
    </div>
    <details className="xn-more">
      <summary>运营意图、读者顾虑与保护指标{n.guard?' · '+goals[n.guard]:''}</summary>
      <label>运营意图<input maxLength={240} placeholder="希望搜索来的两个人看完价格再问档期" value={n.intent} onChange={e=>edit({intent:e.target.value})}/></label>
      <label>主要顾虑<input maxLength={160} placeholder="担心封面标的是单人价" value={n.concern} onChange={e=>edit({concern:e.target.value})}/></label>
      <label>不希望牺牲的结果<select value={n.guard} onChange={e=>edit({guard:e.target.value as Goal|''})}>
        <option value="">未指定</option>
        {options.filter(([k])=>k!==n.goal&&k!=='general').map(([k,v])=><option value={k} key={k}>{v}</option>)}
      </select></label>
      <small>诊断后会根据意图提示可选目标，由你确认。不会自动锁定。</small>
    </details>
  </>
}

export function Decision({data,apply,note}:{data:Report,apply:(patch:Partial<Note>)=>void,note:Note}){
  const d=data.decision
  const names={keep:'建议保留',edit:'优先修改',verify:'先核对事实',general:'通用检查',need_evidence:'先补材料'}
  const rec=d.suggested
  const enabled=note.intent.trim()&&((rec.objective!=='general'&&rec.objective!==note.goal)||(rec.entry!=='unknown'&&rec.entry!==note.entry))
  return <section className="xn-block xn-decision">
    <div className="xn-badges"><span>{d.label}</span><span>{d.entry_label}</span></div>
    <h3>{d.reader}</h3>
    <p><b>{names[d.state]}</b>　{d.first}</p>
    {!!d.source&&<blockquote>{d.location}　{d.source}</blockquote>}
    {d.keep&&<p><b>值得保留</b>　{d.keep}</p>}
    {d.concern&&<p><b>主要顾虑</b>　{d.concern}。{d.concern_found?'找到了相近表述，请检查是否正面回答。':'没有定位到相近表述，建议补一条能回答它的依据。'}</p>}
    <p><b>入口检查</b>　{d.entry_check}</p>
    <div className="xn-metric"><small>发布后核对 · 尚无观测值</small><strong>{d.metric}</strong>
      {d.guard&&<p>同时保护　{d.guard}</p>}</div>
    {enabled&&<div className="xn-proposal"><p>{rec.reason}{rec.entry!=='unknown'?'入口建议为'+entries[rec.entry]+'。':''}</p>
      <button onClick={()=>{
        const goal=rec.objective==='general'?note.goal:rec.objective
        apply({goal,entry:rec.entry==='unknown'?note.entry:rec.entry,guard:goal===note.guard?'':note.guard})
      }}>采用目标建议并复检</button>
    </div>}
  </section>
}

function PageThumb({file}:{file:File}){
  const [src,setSrc]=useState('')
  useEffect(()=>{const url=URL.createObjectURL(file);setSrc(url);return()=>URL.revokeObjectURL(url)},[file])
  return <img src={src} alt="内页预览"/>
}

export function Pages({pages,change,run}:{pages:Page[],change:(value:Page[])=>void,run:(text:string,fn:()=>Promise<void>)=>void}){
  const [confirmed,setConfirmed]=useState(false)
  const [warning,setWarning]=useState('')
  const pending=pages.some(p=>p.file&&!p.info)
  const replace=(index:number,patch:Partial<Page>)=>change(pages.map((p,i)=>index===i?{...p,...patch}:p))
  function move(index:number,step:number){
    const reordered=pages.slice()
    reordered.splice(index+step,0,...reordered.splice(index,1))
    change(reordered)
  }
  function add(files:File[]){
    setWarning('')
    if(files.some(f=>!['image/jpeg','image/png','image/webp'].includes(f.type)||f.size>10*1024*1024)||pages.length+files.length>12){
      setWarning('最多 12 张内页，每张需为 10 MiB 以内的 JPEG、PNG 或 WebP。')
      return
    }
    setConfirmed(false);change([...pages,...files.map(file=>({file,text:''}))])
  }
  async function scan(){
    if(!confirmed)return
    const next=pages.slice()
    for(const [index,p] of pages.entries()){
      if(!p.file||p.info)continue
      const data=new FormData()
      data.append('file',p.file);data.append('redacted','true')
      try{next[index]={...p,info:await request('xhs/cover',data)}}
      catch(e){throw Error('图 '+(index+2)+' 读取失败。'+(e instanceof Error?e.message:'请核对格式'))}
      change(next.slice())
    }
    setConfirmed(false)
  }
  return <details className="xn-more xn-pages">
    <summary>轮播内页 · {pages.length}/12</summary>
    <p>封面为图 1。按实际顺序添加图片或逐页粘贴文字。本机读图后请核对识别结果，只有确认填写的文字会参与文案诊断。</p>
    <div className="r-buttons">
      <label className="xn-upload">选择内页图片<input type="file" aria-label="选择内页图片" multiple accept="image/jpeg,image/png,image/webp" onChange={e=>{add(Array.from(e.target.files||[]));e.target.value=''}}/></label>
      <button disabled={pages.length>=12} onClick={()=>change([...pages,{text:''}])}>添加文字页</button>
    </div>
    {warning&&<p role="alert">{warning}</p>}
    {pending&&<><label className="xn-check"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>已移除全部内页的个人信息</label>
      <button disabled={!confirmed} onClick={()=>run('正在逐页读取内页…',scan)}>本地读取内页</button></>}
    {pages.map((page,i)=><div key={i} className="xn-page">
      <div className="xn-between"><b>图 {i+2}</b><div className="r-buttons">
        <button disabled={!i} onClick={()=>move(i,-1)}>上移</button>
        <button disabled={i===pages.length-1} onClick={()=>move(i,1)}>下移</button>
        <button onClick={()=>change(pages.filter((_,j)=>j!==i))}>移除此页</button>
      </div></div>
      <div className="xn-page-edit">{page.file&&<PageThumb file={page.file}/>}
        <textarea rows={3} aria-label={'图 '+(i+2)+' 文字'} maxLength={1500} value={page.text} placeholder="填写或确认内页文字" onChange={e=>replace(i,{text:e.target.value})}/></div>
      {page.info?.ocr_text&&page.text!==page.info.ocr_text&&<><p>识别待核　{page.info.ocr_text}</p>
        <button disabled={page.info.ocr_text.length>1500} onClick={()=>replace(i,{text:page.info!.ocr_text})}>核对后填入图 {i+2}</button></>}
      {page.info&&!page.info.ocr_text&&<small>未取得可靠文字，可手动录入。</small>}
      {page.info?.findings.map(f=><p key={f.code}>{f.evidence} {f.advice}</p>)}
    </div>)}
  </details>
}
