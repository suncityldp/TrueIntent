import { useEffect, useState } from 'react'
import { api, type JourneyStep } from './types'

type Box={text:string;confidence:number;normalized:number[][];height_px:number;contrast:number|null;visibility:string}
type Result={boxes:Box[];status:string;reason?:string;revision:number;pairs:{benefit:number;condition:number;score:number|null;code:string|null}[];history:{texts:string[]}[]}
const visibility:Record<string,string>={outside:'首屏外',partial:'跨越首屏',visible:'首屏可见',unknown:'视口未知'}
export default function OcrReview({step,remove}:{step:JourneyStep;remove:()=>void}){
  const [report,setReport]=useState<Result>()
  const [confirmed,setConfirmed]=useState(false)
  const [message,setMessage]=useState('')
  const [height,setHeight]=useState('')
  const [origin,setOrigin]=useState('0')
  const [busy,setBusy]=useState(false)
  const [benefit,setBenefit]=useState(0)
  const [condition,setCondition]=useState(1)
  const url='/api/materials/images/'+step.material_id
  useEffect(()=>{
    const ctrl=new AbortController()
    api<{host:string;available:boolean;fallback:string}>('/api/materials/ocr-local/status',{signal:ctrl.signal}).then(s=>setMessage(s.host+' · '+(s.available?'中文识别可用':s.fallback))).catch(e=>{if(!ctrl.signal.aborted)setMessage(String(e))})
    return ()=>ctrl.abort()
  },[])
  async function audit(corrections:Record<string,string>={},links:number[][]=[]){
    setBusy(true)
    try{
      const ref=await api<{sha256:string;model_id:string}>(url)
      if(ref.model_id!=='redacted')throw Error('请先在上方遮挡私密区域并预览，识别仅使用脱敏派生图')
      const data=await api<Result>('/api/materials/ocr-local',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({material_id:step.material_id,sha256:ref.sha256,reviewed:confirmed,viewport_height:height?Number(height):null,scroll_origin:Number(origin),offset_ms:step.timestamp_ms,frame_id:step.frame_id,revision:report?.revision||0,corrections,links})})
      if(data.status!=='recognized'){setReport(undefined);setMessage('本次未识别，可人工标框 · '+data.reason);return}
      setReport(data);setMessage('服务端 CPU · '+data.boxes.length+' 个文字框 · 校对版 '+data.revision)
    }catch(e){setReport(undefined);setMessage(String(e))}
    finally{setBusy(false)}
  }
  async function erase(){
    if(!window.confirm('删除此帧和本地识别记录后，依赖此图的历史任务无法重新看图。继续吗？'))return
    try{await api(url,{method:'DELETE'});remove()}catch(e){setMessage(String(e))}
  }
  return <details><summary>本地 OCR 与首屏检查</summary>
    <p role="status">{message}</p><p>仅供审计，校对文字不会自动送给模拟顾客。处理主机 {location.hostname}</p>
    <label>有效视口高（原图像素）<input type="number" min={1} placeholder="未知" value={height} onChange={e=>{setHeight(e.target.value);setReport(undefined)}}/></label>
    <label>首屏原点（像素）<input type="number" min={0} value={origin} onChange={e=>{setOrigin(e.target.value);setReport(undefined)}}/></label>
    <label className="check-inline"><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)}/>已检查脱敏图，允许服务端离线识别</label>
    <button disabled={!confirmed||busy} type="button" onClick={()=>audit()}>{busy?'正在识别…':'识别并复核'}</button>
    <button type="button" onClick={erase}>删除本帧与识别记录</button>
    {report&&<>
      <div style={{position:'relative'}}>
        <img style={{width:'100%',display:'block'}} alt="脱敏审计图" src={url+'/raw'}/>
        <svg aria-label="识别框" viewBox="0 0 100 100" preserveAspectRatio="none" style={{position:'absolute',inset:0,width:'100%',height:'100%'}}>
          {report.boxes.map((b,i)=><polygon key={i} points={b.normalized.map(([x,y])=>x*100+','+y*100).join(' ')} fill="none" stroke="#b94404" strokeWidth=".32"><title>{i+1} {b.text}</title></polygon>)}
        </svg>
      </div>
      {report.boxes.map((box,i)=><div key={report.revision+'-'+i}>
        <label>框 {i+1} · {visibility[box.visibility]} · {box.height_px.toFixed(1)} px · 对比度 {box.contrast?.toFixed(2)??'未知'} · 置信度 {Math.round(box.confidence*100)}%
          <input defaultValue={box.text} disabled={busy||!confirmed} onBlur={e=>{if(e.target.value!==box.text)void audit({[i]:e.target.value})}}/>
        </label>
        <button type="button" onClick={()=>setBenefit(i)}>选作利益点</button><button type="button" onClick={()=>setCondition(i)}>选作条件</button>
      </div>)}
      {report.boxes.length>1&&<button type="button" disabled={!confirmed||busy||benefit===condition} onClick={()=>audit({},[[benefit,condition]])}>关联框 {benefit+1} 和 {condition+1}</button>}
      {report.pairs.map((p,i)=><p key={i}>利益框 {p.benefit+1} 与条件框 {p.condition+1} · S {p.score?.toFixed(4)??'未知'} · {p.code?'微字疑点，需人工复核':'请核对适用范围与位置'}</p>)}
      {report.history.length>0&&<button type="button" disabled={!confirmed||busy} onClick={()=>audit(Object.fromEntries(report.history.at(-1)!.texts.map((t,i)=>[i,t])))}>恢复上一版文字并复测</button>}
    </>}
  </details>
}
