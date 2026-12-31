import {useRef,useState} from 'react'
import {fields,initial,person,post,prepare,profiles,readyToRecord,type Field,type Form,type Quote,type Report,type RequestData} from './offer'
import {Plan,Results} from './OfferResults'
import './offer.css'

type Assessment={request:RequestData,report:Report}
function Editor({form,set,plan,run}:{form:Form,set:(patch:Partial<Form>)=>void,plan:()=>void,run:()=>void}){
  const used=profiles.some(p=>Object.values(form.receipts[p]).some(Boolean))
  const ready=readyToRecord(form)
  function update(p:string,patch:Partial<Form['receipts'][string]>){
    set({receipts:{...form.receipts,[p]:{...form.receipts[p],...patch}},confirmed:form.demo})
  }
  return <>
    <label className="oc-label">同款商品的完整价格段
      <textarea value={form.text} maxLength={4000} rows={3} placeholder="普通价2999元；会员价2499元；会员且领券到手价2299元" onChange={e=>set({text:e.target.value})}/>
    </label>
    <p>每档写清条件和一次性人民币总价，用分号分开。同一组适用多档时取最低明示价。</p>
    <button onClick={plan} disabled={!form.text.trim()}>先看要核哪些人</button>
    <details key={String(form.demo)} open={!form.demo}>
      <summary>同款交易范围{used?' · 已锁定':''}</summary>
      <div className="oc-fields">
        <label>页面编号<input maxLength={200} disabled={used} value={form.source} onChange={e=>set({source:e.target.value})}/></label>
        <label>核查时间（本地）<input type="datetime-local" disabled={used} value={form.asOf} onChange={e=>set({asOf:e.target.value})}/></label>
        {(Object.keys(fields) as Field[]).map(k=><label key={k}>{fields[k]}
          <input disabled={used} type={k==='quantity'?'number':'text'} min={1} maxLength={200} value={form.scope[k]}
            onChange={e=>set({scope:{...form.scope,[k]:e.target.value}})}/>
        </label>)}
      </div>
      {used&&<p>凭证与交易范围绑定。先清空各行凭证才能更换范围。</p>}
    </details>
    <h3>逐组填入独立收银凭证</h3>
    <p>核查时间应晚于或等于取证时间，未取证的组整行留空。只填脱敏编号，不填写姓名、订单链接或密钥。</p>
    {!ready&&<p className="oc-warn">请先填全同款交易范围，再录入实付。</p>}
    <div className="oc-receipts">
      {profiles.map(p=>{
        const item=form.receipts[p]
        return <div key={p} className="oc-receipt">
          <div className="oc-pair"><b>{person(p)}</b>
            {Object.values(item).some(Boolean)&&<button aria-label={'清空 '+person(p)} onClick={()=>update(p,{amount:'',ref:'',at:''})}>清空</button>}</div>
          <div className="oc-inputs">
            <input disabled={!ready} inputMode="decimal" maxLength={18} placeholder="实付 ¥" aria-label={p+' 实付元'} value={item.amount} onChange={e=>update(p,{amount:e.target.value})}/>
            <input disabled={!ready} maxLength={200} placeholder="凭证编号" aria-label={p+' 凭证编号'} value={item.ref} onChange={e=>update(p,{ref:e.target.value})}/>
            <input disabled={!ready} type="datetime-local" aria-label={p+' 取证时间'} value={item.at} onChange={e=>update(p,{at:e.target.value})}/>
          </div>
        </div>
      })}
    </div>
    {form.demo?<p>演示凭证仅供体验，修改后仍属模拟数据。</p>:<label className="oc-confirm">
      <input type="checkbox" checked={form.confirmed} onChange={e=>set({confirmed:e.target.checked})}/>已逐张确认同款、同一交易范围与对应资格，填入独立收银总额，无未列出的附加条件。
    </label>}
    <button className="primary" disabled={!form.text.trim()} onClick={run}>核对宣传价与实付</button>
  </>
}

export default function OfferCheck(){
  const dialog=useRef<HTMLDialogElement>(null)
  const panel=useRef<HTMLElement>(null)
  const upload=useRef<HTMLInputElement>(null)
  const [manual,setManual]=useState(()=>initial())
  const [demo,setDemo]=useState<Form|null>(null)
  const [imported,setImported]=useState(false)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [plan,setPlan]=useState<Quote|null>(null)
  const [result,setResult]=useState<Assessment|null>(null)
  const form=demo||manual
  function clear(){
    setResult(null);setPlan(null);setError('');setImported(false)
  }
  function patch(values:Partial<Form>){
    clear()
    if(demo)setDemo({...demo,...values})
    else setManual({...manual,...values})
  }
  async function perform(action:()=>Promise<void>,candidate=false){
    if(busy)return
    setBusy(true);setError('')
    try{
      await action()
      requestAnimationFrame(()=>{
        if(candidate)dialog.current?.querySelector('#oc-verdict')?.scrollIntoView({block:'nearest'})
        else if(panel.current){
          panel.current.scrollTop=0
          if(window.matchMedia('(max-width: 900px)').matches)panel.current.scrollIntoView({block:'start'})
          else dialog.current?.scrollTo({top:0})
        }
      })
    }catch(e){
      setError(e instanceof Error?e.message:'核价未完成')
      dialog.current?.scrollTo({top:0})
    }finally{setBusy(false)}
  }
  async function check(request:RequestData,restore=false){
    const report=await post<Report>(request)
    setResult({request,report})
    setImported(restore);setPlan(null)
  }
  function example(){
    const next=initial(true)
    clear();setDemo(next)
    void perform(()=>check(prepare(next)))
  }
  function load(file:File){
    void perform(async()=>{
      if(file.size>2*1024*1024)throw Error('文件请限制在 2 MiB 以内')
      let request
      try{request=JSON.parse(await file.text())?.request}catch{throw Error('无法读取，请使用导出的核价 JSON 文件')}
      if(request?.offer_version!==1)throw Error('请导入分人群核价记录')
      await check(request,true)
    })
  }
  const synthetic=imported?result?.report.synthetic:form.demo
  return <>
    <button id="oc-open" onClick={()=>dialog.current?.showModal()}>分人群核价</button>
    <dialog ref={dialog} className="oc" aria-labelledby="oc-title">
      <header>
        <div><h2 id="oc-title">分人群核价</h2><small>{synthetic?'合成演示 · 不能作为实际核价依据':imported?'导入重算 · 已忽略文件中的旧结论':'同一商品 · 会员、领券与交旧资格'}</small></div>
        <button onClick={()=>dialog.current?.close()}>关闭</button>
      </header>
      <fieldset disabled={busy}>
        <div className="oc-tools oc-actions">
          <button aria-pressed={!demo&&!imported} onClick={()=>{setDemo(null);clear()}}>录入实价</button>
          <button onClick={example}>试用会员价案例</button>
          <button onClick={()=>upload.current?.click()}>导入记录重算</button>
          <input id="oc-file" type="file" hidden ref={upload} accept=".json" onChange={e=>{const f=e.target.files?.[0];if(f)load(f);e.target.value=''}}/>
          {busy&&<b role="status">正在核对…</b>}
        </div>
        {error&&<div className="oc-warn" role="alert">{error}</div>}
        <div className="oc-layout">
          <section className="oc-editor">
            {imported&&result?<>
              <h3>已导入的价格段</h3><p>{result.request.copy_text}</p>
              <div className="oc-pair"><span>页面</span>{result.request.source_ref}</div>
              {(Object.keys(fields) as Field[]).map(k=><div className="oc-pair" key={k}><span>{fields[k]}</span>{result.request.scope[k]}</div>)}
              <p>已按原始范围、凭证和资格重新计算。可在核价结果中修改价格段并再次复检。</p>
            </>:<Editor form={form} set={patch}
                plan={()=>{clear();void perform(async()=>setPlan(await post<Quote>({copy_text:form.text},true)))}}
                run={()=>{clear();void perform(()=>check(prepare(form)))}}/>}
          </section>
          <section className="oc-panel" ref={panel} aria-label="核价结果">
            {result?<Results key={result.report.analysis_id} data={result.report} request={result.request} busy={busy}
              retest={copy=>void perform(()=>check({...result.request,candidate_copy:copy},imported),true)}/>:
              plan?<Plan quote={plan}/>:<div className="oc-start">
                <h3>会员领券后，真能按宣传价买到吗？</h3>
                <p>先贴价格段，查看每一档承诺给了谁。录入收银凭证后，可查出哪组顾客多付了多少钱，比较其他已核实的支付方式。</p>
                <p>缺少凭证时，保留已查到的差额。补齐后可生成价格段并复检，检查是否漏人或抬高了优惠价。</p>
                <button className="primary" onClick={example}>查看 200 元差额示例</button>
              </div>}
          </section>
        </div>
      </fieldset>
    </dialog>
  </>
}
