import {useEffect,useRef,useState} from 'react'
import type {ProviderConfig} from './types'
import {request} from './creatorApi'
import {download} from './audit'
import {goals,areas,categories,claimLabels,difference,empty,example,tech,shop,techPages,findings,assets,outcomeDraft,postNote,reducedImage,summary,verdicts,
  type Page,type Cover,type Finding,type Note,type Reading,type Snapshot} from './xhsNote'
import {Brief,Decision,Pages} from './XhsBrief'
import XhsPanel,{type PanelFeedback} from './XhsPanel'
import XhsOutcomes from './XhsOutcomes'
import './xhs.css'
import './xhs-editor.css'

const ocrMessage:Record<string,string>={
  not_installed:'未安装本地文字识别组件，可手填封面大字。',
  version_mismatch:'本地识别组件版本不匹配，本次仅测量图片。',
  invalid_model:'本地识别文件校验未通过，本次仅测量图片。',
  no_text_detected:'没有检测到可读文字。',low_confidence:'识别置信度不足，请对照原图手填。',
  timeout:'本地文字识别超时，请重试或手填。'
}
function FindingList({items}:{items:Finding[]}){
  return <div className="xn-findings">{items.map((f,i)=>
    <article key={i} className={f.severity}>
      <b>{f.location||areas[f.area]} · {categories[f.category]}</b>
      <span>{f.severity==='risk'?'优先核实':'可以优化'}</span>
      <blockquote>{f.evidence}</blockquote>
      <div>{f.advice}</div>
    </article>
  )}</div>
}

function Result({record,base,apply,reading}:{record:Snapshot,base:Snapshot|null,apply:(patch:Partial<Note>)=>void,reading:Reading|null}){
  const {note,data:d}=record
  const rows=findings(record).sort((a,b)=>Number(a.severity!=='risk')-Number(b.severity!=='risk'))
  const risks=rows.filter(f=>f.severity==='risk').length
  const diff=base&&difference(base,record)
  function variant(label:string,text:string,field:'title'|'cover_text'|'body'){
    if(!text||text===note[field])return null
    const next=field==='body'?text+'\n\n'+note.body:text
    return <div className="xn-variant" key={label+text}><div><small>{label}</small><div>{text}</div></div>
      {next.length<=20000&&<button onClick={()=>apply({[field]:next})}>{field==='body'?'加到开头':'采用'}并复检</button>}</div>
  }
  return <>
    <div className={'xn-summary '+(risks?'attention':'')}>
      <strong>{risks?risks+' 项需要优先核实':'本轮未发现优先核实项'}</strong>
      <p>{rows.length>risks&&`另有 ${rows.length-risks} 条检查提示。`}仅核对已提供的材料，无法证明商品效果或预测流量。</p>
    </div>
    <Decision data={d} apply={apply} note={note}/>
    {diff&&base&&<details open className="xn-diff">
      <summary>与原稿比较 · 不再提示 {diff.gone.length} 项，保留 {diff.kept.length} 项，新增 {diff.added.length} 项</summary>
      <p>原题　{base.note.title}</p>
      {note.goal!==base.note.goal&&<p>主要目标已变更，诊断建议按新目标更新。</p>}
      {diff.lost.map((text,i)=><p className="xn-lost" key={i}>原稿中的条件或事实已变化，请复核　{text}</p>)}
      {diff.gone.map((f,i)=><p key={i}>不再提示　{areas[f.area]} · {f.evidence}</p>)}
      {diff.added.map((f,i)=><p key={i}>新增　{areas[f.area]} · {f.evidence}</p>)}
      <small>不再提示也可能是删掉了原承诺。复检不证明哪版实际表现更好。</small>
    </details>}
    {reading&&<div className="xn-read">
      <h3>模拟读者 · {reading.model}</h3>
      <p><b>点开前想确认</b>　{reading.expectation}</p><p><b>犹豫的原因</b>　{reading.hesitation}</p>
      <h4>读完后 · {verdicts[reading.verdict]}</h4>
      {reading.quote&&<blockquote>{reading.quote}</blockquote>}<p>{reading.reason}</p>
      {variant('试读建议标题',reading.title,'title')}
      {variant('试读建议封面',reading.cover_text,'cover_text')}
      {variant('试读建议开头',reading.opening,'body')}
    </div>}
    <FindingList items={rows}/>
    {d.pages.length>0&&<section className="xn-block"><h3>内页逐图检查</h3>
      {d.pages.map(p=><div className="xn-proof" key={p.number}><b>图 {p.number} · {p.action}</b>
        <p>{p.evidence}</p><small>{p.reason}</small></div>)}</section>}
    <section className="xn-block">
      <h3>改稿备选</h3>
      <p><b>正文改法</b>　{d.drafts.outline}</p>
      <small>先核实事实和条件。每次采用一项，保留原稿并复检整篇。</small>
      {d.drafts.titles.map((s,i)=>variant('标题 '+(i+1),s,'title'))}
      <p><b>封面构图</b>　{d.drafts.cover_plan}</p>
      {variant('封面大字',d.drafts.cover,'cover_text')}
      {d.drafts.lead&&<div className="xn-variant"><div><small>可前移的正文原句 · 保留上下文</small><div>{d.drafts.lead}</div></div></div>}
      {d.drafts.closing&&<div className="xn-variant"><div><small>结尾建议</small><div>{d.drafts.closing}</div></div>
        {!note.body.includes(d.drafts.closing)&&note.body.length+2+d.drafts.closing.length<=20000&&<button onClick={()=>apply({body:note.body+'\n\n'+d.drafts.closing})}>追加并复检</button>}
      </div>}
      {record.image&&<small>修改封面大字不会改动图片，需换图后重新测量。</small>}
    </section>
    <section className="xn-block">
      <h3>点开之后，正文给了什么？</h3>
      <p>前 120 字</p><blockquote>{d.opening||'未提供话题之外的正文'}</blockquote>
      {d.audience_signals.length>0&&<p>与目标读者描述重合的词　{d.audience_signals.join('、')}</p>}
      {d.claims.map((c,i)=><div className="xn-proof" key={i}><b>{areas[c.field]} · {c.claim}</b>　{claimLabels[c.status]} {c.location}
        {!!c.quote&&<p>{c.quote}</p>}</div>)}
      {!!d.claims.length&&<small>数字与单位相同只说明出现过，仍需确认前提、对象与结果。</small>}
      {!!d.terms.length&&<h4>搜索词落点</h4>}
      {d.terms.map(t=><div key={t.term} className="xn-between"><span>{t.term}</span><b>{[...t.places.map(k=>areas[k]),...t.pages.map(n=>'图 '+n)].join(' · ')||'未出现'}</b></div>)}
      {!!d.useful.length&&<><h4>可用的正文细节</h4>{d.useful.map((s,i)=><p key={i}>{s}</p>)}</>}
    </section>
  </>
}

export default function Xhs({provider,initialDraft}:{provider:ProviderConfig,initialDraft?:Pick<Note,'title'|'body'>}){
  const [note,setNote]=useState<Note>(()=>initialDraft?{...empty,title:initialDraft.title,body:initialDraft.body}:empty)
  const [pages,setPages]=useState<Page[]>([])
  const [view,setView]=useState('edit')
  const [loaded,setLoaded]=useState(false)
  const [feedback,setFeedback]=useState<PanelFeedback|null>(null)
  const [panelBusy,setPanelBusy]=useState(false)
  const [demo,setDemo]=useState(false)
  const [file,setFile]=useState<File|null>(null)
  const [url,setUrl]=useState('')
  const [cover,setCover]=useState<Cover|null>(null)
  const [redacted,setRedacted]=useState(false)
  const [busy,setBusy]=useState('')
  const [error,setError]=useState('')
  const [current,setCurrent]=useState<Snapshot|null>(null)
  const [base,setBase]=useState<Snapshot|null>(null)
  const [reading,setReading]=useState<Reading|null>(null)
  const [consent,setConsent]=useState(false)
  const [sendPic,setSendPic]=useState(false)
  const [square,setSquare]=useState(false)
  const panel=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const src=file?URL.createObjectURL(file):''
    setUrl(src)
    return ()=>{if(src)URL.revokeObjectURL(src)}
  },[file])
  useEffect(()=>{setReading(null);setConsent(false);setSendPic(false)},[provider])
  function update(next:Note){
    setNote(next);setFeedback(null);setError('');setCurrent(null);setReading(null);setConsent(false)
  }
  function choose(next:File|null){
    if(next&&(!['image/jpeg','image/png','image/webp'].includes(next.type)||next.size>10*1024*1024)){
      setError('请选用 10 MiB 以内的 JPEG、PNG 或 WebP 静态封面')
      return
    }
    if(cover?.ocr_text&&note.cover_text===cover.ocr_text)update({...note,cover_text:''})
    else update(note)
    setFile(next);setCover(null);setRedacted(false);setSendPic(false)
  }
  const edit=(patch:Partial<Note>)=>update({...note,...patch})
  const ready=!!note.title.trim()&&!!note.body.trim()
  async function run(name:string,fn:()=>Promise<void>){
    if(busy)return
    setBusy(name);setError('')
    try{await fn()}catch(e){setError(e instanceof Error?e.message:'处理失败，请检查材料');requestAnimationFrame(()=>panel.current?.scrollIntoView({block:'start'}))}
    finally{setBusy('')}
  }
  async function inspect(){
    if(!file||!redacted)throw Error('请先选择并确认已脱敏的封面')
    const data=new FormData()
    data.append('file',file);data.append('redacted','true')
    const info:Cover=await request('xhs/cover',data)
    setCover(info)
    return info
  }
  function evaluate(next:Note,inner=pages){
    void run('正在核对标题与正文…',async()=>{
      update(next)
      if(file&&!redacted)throw Error('请先确认封面已脱敏')
      const image=file?(cover||await inspect()):null
      if(image?.ocr_text&&!next.cover_text.trim()){
        setError('已识别封面文字，请先核对并填入封面大字，或手动录入修正后的文字。')
        return
      }
      if(inner.some(p=>p.file&&!p.info))throw Error('请先确认脱敏并本地读取内页图片')
      const data=await request('xhs',JSON.stringify(postNote(next,inner)))
      const record={note:next,data,image,file,pages:inner,assetHashes:await assets(image,inner)}
      setCurrent(record);setBase(old=>old||record)
      requestAnimationFrame(()=>panel.current?.scrollIntoView({block:'start'}))
    })
  }
  function read(){
    void run('模拟读者试读中…',async()=>{
      setReading(null)
      if(!consent||!current||sendPic&&!redacted)return
      const image=sendPic&&file?await reducedImage(file):null
      const {base_url,api_key,chat_model,request_timeout_seconds,call_budget,enable_vision,temperature}=provider
      const cfg={base_url,api_key,chat_model,request_timeout_seconds,call_budget,enable_vision,temperature}
      setReading(await request('xhs/reader',JSON.stringify({consent:true,provider:cfg,note:postNote(note),image})))
      setConsent(false)
      requestAnimationFrame(()=>panel.current?.scrollIntoView({block:'start'}))
    })
  }
  const diff=base&&current&&base!==current?base:null
  let host='未配置服务'
  try{host=new URL(provider.base_url).host}catch{/* The API validates the configured address. */}
  function loadSample(value:Note,inner:Page[]=[]){
    setDemo(true);setPages(inner);setBase(null);evaluate(value,inner)
  }
  const initial=!note.title&&!note.body&&!file&&!note.cover_text&&!note.keywords&&!note.audience&&!note.intent&&!pages.length&&!base
  const material=outcomeDraft(current)
  const changed=diff&&current&&(diff.note.title!==note.title||diff.note.cover_text!==note.cover_text||diff.note.body!==note.body||
    diff.assetHashes.join('|')!==current.assetHashes.join('|'))?diff:null
  const draft={...outcomeDraft(changed||current),goal:material.goal,entry:material.entry,audience:material.audience,
    guard:current?.note.guard?goals[current.note.guard]:'',...(changed?feedback:null)}
  return <div className="xn">
    <div className="xn-top"><div><h2>小红书笔记诊断</h2><p>按读者任务改稿，发布后用真实结果复盘。</p></div>
      <div className="xn-switch">
        {Object.entries({edit:'笔记诊断',panel:'读者盲测',outcomes:'图文复盘'}).map(([key,label])=>
          <button key={key} disabled={!!busy||panelBusy} aria-pressed={view===key} onClick={()=>{setView(key);if(key==='outcomes')setLoaded(true)}}>{label}</button>)}
      </div>
    </div>
    <div hidden={view!=='panel'}>
      {current?<XhsPanel base={changed} current={current} provider={provider} working={setPanelBusy} feedback={setFeedback}/>:<div className="xn-block">
        <h3>先选择这次试读的稿件</h3><p>完成单篇诊断即可试读。改一处再复检，可让相同读者比较两个版本。</p>
        <button onClick={()=>setView('edit')}>回到笔记诊断</button></div>}
    </div>
    <div hidden={view!=='outcomes'}>
      {loaded&&<XhsOutcomes draft={draft} alternative={changed?material:undefined}/>}
    </div>
    <div hidden={view!=='edit'}>
    <div className="xn-tools r-buttons">
      {demo&&<small>演示稿 · 可编辑</small>}
      {initial&&<>
        <small>从示例开始</small>
        <button disabled={!!busy} onClick={()=>loadSample(example)}>试用租房空调示例</button>
        <button disabled={!!busy} onClick={()=>loadSample(tech,techPages)}>知识轮播</button>
        <button disabled={!!busy} onClick={()=>loadSample(shop)}>陶艺体验</button>
      </>}
      {demo&&<button disabled={!!busy} onClick={()=>{choose(null);update(empty);setPages([]);setBase(null);setDemo(false)}}>退出示例</button>}
      {current&&<button disabled={!!busy} onClick={()=>download('小红书笔记诊断.txt',summary(current,reading,diff),'text/plain;charset=utf-8')}>导出诊断与改稿</button>}
      {base&&<button disabled={!!busy} onClick={()=>{setBase(null);setCurrent(null);setReading(null);setConsent(false)}}>结束本轮对比</button>}
    </div>
    <fieldset disabled={!!busy}>
      <div className="xn-layout">
        <section className="xn-input">
          <Brief note={note} edit={edit}/>
          <label>笔记标题<input placeholder="读者刷到的那句话" maxLength={180} value={note.title} onChange={e=>edit({title:e.target.value})}/></label>
          <div className="xn-preview">
            <div>
              <div className={'xn-photo'+(square?' square':'')}>
                {url?<img src={url} alt="封面缩略预览"/>:<strong>{note.cover_text||'封面大字预览'}</strong>}
              </div>
              <b>{note.title||'笔记标题预览'}</b>
              <small>模拟卡片 · 宽 180 px</small>
              {url&&<label className="xn-check"><input type="checkbox" checked={square} onChange={e=>setSquare(e.target.checked)}/>居中方裁预览</label>}
            </div>
            <div>
              <label>封面大字
                <textarea aria-label="封面大字" rows={3} maxLength={1500} placeholder="手填，或上传图片识别" value={note.cover_text} onChange={e=>edit({cover_text:e.target.value})}/>
              </label>
              <label className="xn-upload">{file?'更换封面':'选择封面图片'}<input type="file" aria-label="选择封面图片" accept="image/jpeg,image/png,image/webp" onChange={e=>{if(e.target.files?.[0])choose(e.target.files[0]);e.target.value=''}}/></label>
              {file?<><p>{file.name}</p><label className="xn-check"><input type="checkbox" checked={redacted} onChange={e=>{update(note);setRedacted(e.target.checked);setSendPic(false)}}/>已移除个人信息</label>
                <div className="r-buttons"><button disabled={!redacted} onClick={()=>void run('正在本地识别封面…',async()=>{update(note);await inspect()})}>本地读图</button><button onClick={()=>choose(null)}>移除</button></div></>:
                <p>图片可选。支持 JPEG、PNG 和 WebP，最大 10 MiB。手填只分析文字。</p>}
            </div>
          </div>
          {cover&&<div className="xn-image">
            <h3>图片检查 · {cover.width} × {cover.height}</h3>
            {cover.ocr_reason&&<p>{ocrMessage[cover.ocr_reason]||"本次未能读取文字，请重试或手填。"}（{cover.ocr_reason}）</p>}
            {cover.lines.length>0?<><p>按宽 180 px 估计文字框高度，复杂背景可能无法估计对比度。</p>
              {cover.lines.map((line,i)=><div key={i} className="xn-between"><span>{line.text}</span><small>{line.thumbnail_height_px} px · {line.contrast==null?'对比未知':line.contrast+' : 1'}</small></div>)}
              {note.cover_text!==cover.ocr_text&&<><p>手填稿与图片识别结果不同。文字诊断以手填稿为准，请核实图片是否同步。</p>
              <button disabled={cover.ocr_text.length>1500} onClick={()=>edit({cover_text:cover.ocr_text})}>确认并填入识别文字</button></>}
              </>:<p>无可靠识别文字。可手填封面大字或保留纯视觉封面。</p>}
            {cover.findings.map(item=><p key={item.code}>{item.evidence} {item.advice}</p>)}
          </div>}
          <Pages pages={pages} change={next=>{setPages(next);update(note)}} run={run}/>
          <label>正文与话题<textarea aria-label="正文与话题" rows={8} maxLength={20000} placeholder="粘贴笔记正文，保留分段、适用条件和话题标签" value={note.body} onChange={e=>edit({body:e.target.value})}/></label>
          <div className="r-buttons">
            <button className="r-primary" disabled={!ready||!!file&&!redacted} onClick={()=>evaluate(note)}>{base?'复检当前稿':'开始诊断'}</button>
            {base&&base!==current&&<button onClick={()=>{update(base.note);setCover(base.image);setFile(base.file);setPages(base.pages);setSendPic(false);setRedacted(!!base.file)}}>恢复原稿</button>}
          </div>
          <small>基础检查在当前服务完成，不调用聊天模型。刷新页面前请导出结果。</small>
        </section>
        <section className="xn-output" ref={panel} aria-label="笔记诊断结果">
          {busy&&<div className="xn-summary" role="status">{busy}</div>}
          {error&&<div className="xn-error" role="alert">{error}</div>}
          {current?<Result record={current} base={diff} apply={patch=>evaluate({...note,...patch})} reading={reading}/>:
            <div className="xn-block xn-guide"><h3>{base?'改好后，和原稿再比一次':'这篇笔记能回答读者的问题吗？'}</h3>
              <h4>01　刷到时，看懂卖点</h4><p>对照标题和封面，检查关键词、缩略字高和裁切。上传图片后才会检查实际排版。</p>
              <h4>02　点开后，找到依据</h4><p>检查数字、价格条件、清单和资料承诺，在正文里标出对应证据。</p>
              <h4>03　改一处，看变化</h4><p>试用不同标题、封面大字与结尾，逐项看哪些提示消失、保留或新增。</p>
              {base&&<details><summary>查看原稿</summary><b>{base.note.title}</b><p>{base.note.cover_text}</p><p>{base.note.body}</p></details>}
            </div>}
          {current&&<button onClick={()=>setView("panel")}>逐页试读与换序对照</button>}
          {current&&!pages.length&&<section className="xn-block xn-ai">
            <h3>模拟读者试读 · 可选</h3>
            <p>先只看标题、封面大字和读者描述，再给正文核对期待。使用当前选定模型，发起两次请求。</p>
            {!provider.chat_model.trim()||!provider.base_url.trim()?<small>要试读，请先在模型设置中选择模型。基础诊断无需配置。</small>:<>
              {file&&redacted&&provider.enable_vision&&<label className="xn-check"><input type="checkbox" checked={sendPic} onChange={e=>{setSendPic(e.target.checked);setConsent(false)}}/>第一轮一并发送压缩封面图</label>}
              <label className="xn-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>确认将已脱敏的笔记{sendPic?'和封面图':'文字'}发送给 {host} 的 {provider.chat_model}。可能产生模型费用。</label>
              <button disabled={!consent} onClick={read}>开始两阶段试读</button>
            </>}
          </section>}
        </section>
      </div>
    </fieldset>
    </div>
  </div>
}
