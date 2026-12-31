import { useState } from 'react'
import { api } from './types'
import type { ReviewReport } from './JourneyReport'

type Frozen = {feature_family:string;binding_id:string;feature_available_at:string;plan:{variant_id:string}}
type Bundle = {ready:boolean;issues:unknown[];manifest:unknown;inputs_csv:string;features_csv:string}
function download(text:string,name:string){
  const url=URL.createObjectURL(new Blob([text],{type:name.endsWith('csv')?'text/csv;charset=utf-8':'application/json'}))
  const a=document.createElement('a')
  a.href=url
  a.download=name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),10000)
}

export default function JourneyBinding({ r }: { r: ReviewReport }) {
  const [plan, setPlan] = useState({
    campaign_id: '',
    experiment_id: '',
    variant_id: '',
    sku_id: r.steps[0].sku_id || '',
    audience_id: '',
    measurement_start: '',
    measurement_end: '',
    use_frozen_weights: false,
  })
  const [note, setNote] = useState('')
  const [targets,setTargets]=useState('[]')
  const [legacy,setLegacy]=useState<Frozen[]>([])
  const [zone,setZone]=useState(Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai')
  const [bundle,setBundle]=useState<Bundle>()
  function populate(items:Frozen[]){
    setLegacy(items.filter(b=>b.feature_family==="journey_v2"))
    setBundle(undefined)
    setTargets(JSON.stringify(items.map(b=>({binding_id:b.binding_id,evidence_at:b.feature_available_at,source_ref:'',
      product_title:'',product_description:'',final_price_fen:null,channel:'',traffic_source:'',attribution_window:''})),null,2))
  }
  async function prepare(){
    try{
      setBundle(undefined)
      const payload={legacy_bindings:legacy,targets:JSON.parse(targets),timezone:zone,feature_family:'journey_v3'}
      const send=(preflight_only:boolean)=>api<Bundle>('/api/journey/feature-export',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify({...payload,preflight_only})})
      const check=await send(true)
      if(!check.ready){setNote(JSON.stringify(check.issues,null,2));return}
      setNote('已核对绑定、预测行与时间。下方可下载同批材料。')
      setBundle(await send(false))
    }catch(e){setNote(String(e))}
  }
  const labels = {
    campaign_id: '活动',
    experiment_id: '实验',
    variant_id: '版本',
    sku_id: 'SKU',
    audience_id: '人群',
    measurement_start: '统计开始',
    measurement_end: '统计截止',
  }
  async function bind() {
    try {
      const b = await api<Frozen>('/api/journey/bind/' + r.id, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...plan,
          measurement_start: new Date(plan.measurement_start).toISOString(),
          measurement_end: new Date(plan.measurement_end).toISOString(),
        }),
      })
      populate([b])
      const url = URL.createObjectURL(new Blob([JSON.stringify(b, null, 2)], { type: 'application/json' }))
      const link = document.createElement('a')
      link.href = url
      link.download = 'journey-features.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
      setNote('已冻结。导入时使用此文件中的业务 ID、绑定 ID 和快照 ID。')
    } catch (e) {
      setNote(String(e))
    }
  }
  async function reconcile(file: File) {
    try {
      const data = await api('/api/journey/reconcile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: await file.text(),
      })
      setNote(JSON.stringify(data, null, 2))
    } catch (e) {
      setNote(String(e))
    }
  }
  return (
    <details>
      <summary>关联待投方案与业务回流</summary>
      <p>仅导入脱敏汇总数据。缺失指标保留为空。合成演示仅供复算。</p>
      <div className="grid two">
        {Object.entries(labels).map(([k, label]) => (
          <label key={k}>
            {label}
            <input
              type={k.startsWith('measurement') ? 'datetime-local' : 'text'}
              value={String(plan[k as keyof typeof plan])}
              onChange={(e) => setPlan({ ...plan, [k]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <label className="check-inline">
        <input
          type="checkbox"
          checked={plan.use_frozen_weights}
          onChange={(e) => setPlan({ ...plan, use_frozen_weights: e.target.checked })}
        />
        多情景使用原面板冻结权重
      </label>
      <button onClick={() => void bind()}>绑定并导出事前特征</button>
      <details>
        <summary>导出业务特征 · journey_v3</summary>
        <p>载入本机冻结的单条或多条绑定，或 v2 原始绑定文件，按原始事前记录补齐商品、价格（分）、渠道、统计归因窗口、依据及时间。训练时按预测输入原顺序附加真实结果。</p>
        <label>导入已有绑定 JSON
          <input type="file" multiple accept=".json" onChange={async e=>{
            try{
              const items=await Promise.all(Array.from(e.target.files||[]).map(async f=>JSON.parse(await f.text())))
              populate(items.flat())
            }catch(err){setNote(String(err))}
          }}/>
        </label>
        <label>商家时区<input value={zone} onChange={e=>{setZone(e.target.value);setBundle(undefined)}}/></label>
        <label>事前补充资料 JSON<textarea rows={12} value={targets} onChange={e=>{setTargets(e.target.value);setBundle(undefined)}}/></label>
        <button onClick={()=>void prepare()}>核对并导出业务特征</button>
        {bundle&&<>
          <p>请将预测输入与特征 CSV 原样配对导入业务预测。</p>
          <button onClick={()=>download(bundle.inputs_csv,'inputs.csv')}>下载预测输入</button>
          <button onClick={()=>download(bundle.features_csv,'features-journey_v3.csv')}>下载特征 CSV</button>
          <button onClick={()=>download(JSON.stringify(bundle.manifest,null,2),'manifest.json')}>下载映射清单</button>
          <pre>{JSON.stringify(bundle.manifest,null,2)}</pre>
        </>}
      </details>
      <label>
        导入关联结果 JSON
        <input
          type="file"
          accept=".json"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) void reconcile(file)
          }}
        />
      </label>
      <pre>{note}</pre>
    </details>
  )
}
