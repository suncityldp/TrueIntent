import {useEffect,useRef,useState} from 'react'
import {request,creatorUrl} from './creatorApi'
import {download} from './audit'
import {entries,goals,reducedImage,type Snapshot} from './xhsNote'
import type {ProviderConfig} from './types'

type Estimate={fingerprint:string,factor:string,max_calls:number,max_images:number,budget_ok:boolean}
type Vote={order:string,pick:string|null,reason:string}
type Path={
  variant:string,status:string,expectation:string,hesitation:string,action:string,retelling:string,error:string,
  steps:{stage:string,decision:string,reason:string,quote:string,verified:boolean}[]
}
export type PanelFeedback={method:string,prediction:"A"|"B"|null,reason:string}
type Report=Estimate&{
  calls:number,images:number,model:string,mode:string,reason:string,pick:string|null,guard_note:string,
  summary:{valid:number,reversed:number,abstained:number,incomplete:number,insufficient:number},
  results:{persona:string,status:string,pick:string|null,reason:string,paths:Path[],votes:Vote[],
    cross:{factor:string,fixed:string,pick:string|null,status:string,votes:Vote[]}[]}[]
}
const status:Record<string,string>={stable:'换序一致',insufficient:'证据不足',abstained:'未选版',incomplete:'未完成',reversed:'换序反转',single:'单篇',completed:'读完',skipped:'划走',stopped:'中途停下'}
const factors:Record<string,string>={single:'单篇',cover:'只换封面',title:'只换标题',body:'只换正文或内页',bundle:'整套对照'}
function Votes({items}:{items:Vote[]}){
  return <>{items.map((v,i)=><p key={i}>{v.order} → {v.pick||'弃权'}　{v.reason}</p>)}</>
}
function PanelResult({result:r}:{result:Report}){
  return <div className="xn-output">
    <section className="xn-block">
      <div className="xn-between"><h3>{r.pick?'优先验证 '+r.pick:r.factor==='single'?'逐页试读记录':'暂缓选版'}</h3>
        <button onClick={()=>download('模拟读者记录.json',JSON.stringify(r,null,2),'application/json')}>导出试读记录</button></div>
      <p>{r.reason}</p><p>{r.guard_note}</p>
      {r.factor!=='single'&&<p>一致 {r.summary.valid} · 反转 {r.summary.reversed} · 弃权 {r.summary.abstained} · 依据不足 {r.summary.insufficient} · 未完成 {r.summary.incomplete}</p>}
      <small>{r.model} · {r.calls} 次模型请求，附图 {r.images} 次。结果用于提出假设，不能推算真人点击率或转化率。</small>
    </section>
    {r.results.map((row,i)=><section className="xn-block xn-person" key={i}>
      <div className="xn-badges"><span>读者 {i+1}</span><span>{status[row.status]} {row.pick}</span></div>
      <h3>{row.persona}</h3><p>{row.reason}</p>
      {row.paths.map(p=><details key={p.variant} open>
        <summary>{p.variant} · {status[p.status]||p.status} {p.action&&' · '+p.action}</summary>
        <p>想确认　{p.expectation||'未回答'}</p><p>顾虑　{p.hesitation||'未回答'}</p>
        {p.steps.map((s,j)=><div className="xn-step" key={j}>
          <b>{s.stage} · {s.decision}</b><p>{s.reason}</p>
          {s.quote&&<blockquote>{s.verified?'已定位':'未核实'}　{s.quote}</blockquote>}
        </div>)}
        {p.retelling&&<p><b>读者复述</b>　{p.retelling}</p>}
        {p.error&&<p className="xn-error">{p.error}</p>}
      </details>)}
      {!!row.votes.length&&<details><summary>换序判断</summary><Votes items={row.votes}/></details>}
      {row.cross.map(c=><details key={c.factor+c.fixed}><summary>固定 {c.fixed} 的{c.factor==='title'?'封面':'标题'} · {factors[c.factor]} · {status[c.status]} {c.pick}</summary><Votes items={c.votes}/></details>)}
    </section>)}
  </div>
}

async function material(s:Snapshot,send:boolean){
  const {title,body,cover_text}=s.note
  const image=send&&s.file?await reducedImage(s.file):null
  const pages=[]
  for(const page of s.pages)pages.push({text:page.text,image:send&&page.file?await reducedImage(page.file):null})
  return {title,body,cover_text,image,pages}
}

export default function XhsPanel({current,base,provider,working,feedback}:{current:Snapshot,base:Snapshot|null,provider:ProviderConfig,working:(b:boolean)=>void,feedback:(v:PanelFeedback|null)=>void}){
  const {note}=current
  const [compare,setCompare]=useState(!!base)
  const [people,setPeople]=useState([note.audience||'第一次接触这个主题，想判断是否适合自己的读者'])
  const [mode,setMode]=useState<'assisted'|'natural'>('assisted')
  const [send,setSend]=useState(false)
  const [cross,setCross]=useState(false)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [allow,setAllow]=useState(false)
  const [estimate,setEstimate]=useState<Estimate|null>(null)
  const [result,setResult]=useState<Report|null>(null)
  const [query,setQuery]=useState(note.query)
  const abort=useRef<AbortController|null>(null)
  const revision=useRef(0)
  const {base_url,api_key,chat_model,request_timeout_seconds,call_budget,enable_vision,temperature}=provider
  const configured=!!base_url.trim()&&!!chat_model.trim()
  let host='未配置'
  try{host=new URL(base_url).host}catch{/* checked by backend */}
  function reset(){revision.current++;feedback(null);setEstimate(null);setAllow(false);setResult(null);setError('')}
  useEffect(()=>{
    reset();setSend(false);setMode('assisted')
    return ()=>{revision.current++;abort.current?.abort()}
  },[base_url,api_key,chat_model,request_timeout_seconds,call_budget,enable_vision,temperature])
  const a=compare&&base?base:current
  const b=compare&&base?current:null
  async function run(execute:boolean){
    if(busy||execute&&(!estimate||!configured||!allow||!estimate.budget_ok))return
    const token=revision.current
    setBusy(true);working(true);feedback(null);setError('');setResult(null);setAllow(false)
    try{
      const config=configured?{base_url,api_key:execute?api_key:'',chat_model,request_timeout_seconds,call_budget,enable_vision,temperature}:null
      const payload={a:await material(a,send),b:b?await material(b,send):null,
        mode,cross:!!b&&cross,provider:config,personas:people,entry:note.entry,goal:note.goal,guard:note.guard||null,
        query:note.entry==='search'?query:''}
      if(token!==revision.current)return
      if(!execute){
        const estimateData=await request('xhs/panel/estimate',JSON.stringify(payload))
        if(token===revision.current)setEstimate(estimateData)
      }else{
        abort.current=new AbortController()
        const res=await fetch(creatorUrl('xhs/panel/run'),{redirect:'error',method:'POST',headers:{'Content-Type':'application/json'},
          signal:abort.current.signal,body:JSON.stringify({...payload,consent:true,fingerprint:estimate!.fingerprint})})
        const value=await res.json()
        if(!res.ok)throw Error(typeof value.detail==='string'?value.detail:'试读失败，请核对材料和模型配置')
        if(token===revision.current){setResult(value);if(b&&query===note.query)feedback({method:`模拟试读 · ${value.model}`.slice(0,160),prediction:value.pick,reason:value.reason.slice(0,300)})}
      }
    }catch(e){if(token===revision.current)setError(e instanceof Error&&e.name==='AbortError'?'已取消，已发出的模型请求可能产生费用。':e instanceof Error?e.message:'试读失败')}
    finally{setBusy(false);working(false);abort.current=null}
  }
  return <div className="xn-layout">
    <div className="xn-input">
      <h3>读者任务</h3>
      <p>{goals[note.goal]} · {entries[note.entry]}。第一轮只开放卡片与读者任务，不展示运营目标、后续内容或偏好答案。</p>
      <fieldset disabled={busy} onChange={reset}>
        {base?<label className="xn-check"><input type="checkbox" checked={compare} onChange={e=>{setCompare(e.target.checked);setCross(false)}}/>对照原稿 A 与当前稿 B</label>:<small>先在诊断中修改并复检，即可换序对照原稿。</small>}
        {[a,...(b?[b]:[])].map((s,i)=><details className="xn-more" key={i}><summary>{i?'B':'A'}　{s.note.title} · {s.pages.length} 张内页</summary>
          <p>封面　{s.note.cover_text||'无文字'}</p><p>{s.note.body}</p>
          {s.pages.map((page,j)=><p key={j}>图 {j+2}　{page.text||'仅图片'}</p>)}</details>)}
        {b&&<label className="xn-check"><input type="checkbox" checked={cross} onChange={e=>setCross(e.target.checked)}/>固定标题或封面，交叉排查两者的作用</label>}
        {note.entry==='search'&&<label>试读查询词<input value={query} maxLength={160} onChange={e=>setQuery(e.target.value)}/></label>}
        {people.map((p,i)=><div className="xn-person-edit" key={i}>
          <label>模拟读者 {i+1}<textarea aria-label={'模拟读者 '+(i+1)} maxLength={300} rows={2} placeholder="来做什么？担心什么？不要填写想要的结论。" value={p} onChange={e=>setPeople(people.map((v,j)=>i===j?e.target.value:v))}/></label>
          {people.length>1&&<button onClick={()=>{reset();setPeople(people.filter((_,j)=>i!==j))}}>移除</button>}
        </div>)}
        <button disabled={people.length>=4} onClick={()=>{reset();setPeople([...people,''])}}>添加读者</button>
        <small>每人独立阅读，可在任一页退出。至少两位换序后都稳定同向，才建议优先验证某版。</small>
        <label>阅读方式<select value={mode} onChange={e=>{const m=e.target.value as typeof mode;setMode(m);setSend(m==='natural')}}>
          <option value="assisted">文字辅助 · 使用已核对的图片文字</option>
          <option value="natural">自然看图 · 不提供图片抄录</option>
        </select></label>
        <label className="xn-check"><input type="checkbox" disabled={mode==='natural'} checked={send} onChange={e=>setSend(e.target.checked)}/>将已脱敏封面和内页压缩图纳入试读</label>
        {send&&<small>以实际图片为准。编辑封面大字后请换图，避免把旧图当作改稿。自然看图要求每一页都有图片。</small>}
        <button disabled={people.some(s=>!s.trim())} onClick={()=>run(false)}>预估调用量</button>
      </fieldset>
      {estimate&&<div className="xn-image"><b>{factors[estimate.factor]} · 最多 {estimate.max_calls} 次模型请求，附图 {estimate.max_images} 次</b>
        <p>仅本地预估。实际费用由服务商与用量决定。{!estimate.budget_ok?'超出调用预算，请减少读者或材料。':''}</p>
        {configured?<><label className="xn-check"><input type="checkbox" disabled={busy||!estimate.budget_ok} checked={allow} onChange={e=>setAllow(e.target.checked)}/>
          确认本次向 {host} 的 {chat_model} 发送已脱敏的{b?'两版':'单篇'}文字、读者任务{send?'与压缩图片':''}，可能产生费用。</label>
          <button className="r-primary" disabled={busy||!allow||!estimate.budget_ok} onClick={()=>run(true)}>开始逐页试读</button></>:<p>请先在模型设置中选择模型，重新预估后才能开始。</p>}
      </div>}
      {busy&&<div role="status">处理中… <button onClick={()=>{revision.current++;abort.current?.abort();setError('已取消，已发出的请求可能产生费用。')}}>取消</button></div>}
      {error&&<div className="xn-error" role="alert">{error}</div>}
    </div>
    {result?<PanelResult result={result}/>:<div className="xn-block xn-guide">
      <h3>每位读者都可以选择不点开</h3>
      <h4>01　刷到卡片</h4><p>查看第一反应与犹豫的原因，封面为图 1。</p>
      <h4>02　读首段、内页和余文</h4><p>按顺序记录在哪里停下、复述了哪些事实，核对引用是否出自当前页。</p>
      <h4>03　交换顺序复查</h4><p>对照相同读者在两版的选择，分开显示个人偏好、反转与无法判断。模拟结果不能替代真人测试。</p>
    </div>}
  </div>
}
