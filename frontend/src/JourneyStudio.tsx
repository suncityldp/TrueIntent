import JourneyReport, { type Report, type Draft } from './JourneyReport'
import FrameReview from './FrameReview'
import { useEffect, useState } from 'react'
import { extractVideoFramesInBrowser } from './MobileCapturePage'
import {
  api,
  type AppPlatform,
  type GroundTruthLedger,
  type JourneyPreset,
  type JourneyStageType,
  type JourneyStep,
  type MaterialRecord,
  type MobileCaptureSession,
  type Persona,
  type ProviderConfig,
} from './types'

type Props = {
  presets: JourneyPreset[]
  personas: Persona[]
  provider: ProviderConfig
  onOpenModelDrawer: () => void
}

const PLATFORM_OPTIONS: { value: AppPlatform; label: string }[] = [
  { value: 'douyin', label: '抖音商城 App' },
  { value: 'taobao', label: '淘宝 App' },
  { value: 'tmall', label: '天猫 App' },
  { value: 'pdd', label: '拼多多 App' },
  { value: 'jd', label: '京东 App' },
  { value: 'xiaohongshu', label: '小红书 App' },
  { value: 'other', label: '其他移动端 App' },
]

const STAGE_OPTIONS: { value: JourneyStageType; label: string }[] = [
  { value: 'entry_feed', label: '入口卡片 / 直播间口播卡' },
  { value: 'pdp_above_fold', label: '商详首屏' },
  { value: 'pdp_scroll', label: '商详下滑卖点/参数' },
  { value: 'coupon_or_subsidy_modal', label: '领券 / 国补核验弹窗' },
  { value: 'sku_picker', label: '选规格 / SKU 弹窗' },
  { value: 'cart_or_bundle', label: '加购 / 凑单提示' },
  { value: 'checkout_confirm', label: '提交订单结算确认页' },
  { value: 'other', label: '其他交互步骤' },
]

function defaultSteps(): JourneyStep[] {
  return [1,2].map(step_index=>({
    step_index, step_id: crypto.randomUUID(), stage_type:'other', user_action_taken:'浏览当前页',
    elapsed_seconds:null,material_id:null,visible_price_text:'',visible_summary:'',
  }))
}

type Preview = { current:unknown; consumers:unknown[]; image:string|null; system:string }

export default function JourneyStudio({ presets, personas, provider, onOpenModelDrawer }: Props) {
  const [activePresetId, setActivePresetId] = useState('custom')
  const [mode, setMode] = useState<'single' | 'compare'>('single')
  const [platform, setPlatform] = useState<AppPlatform>('other')
  const [journeyName, setJourneyName] = useState('购买链路')
  const [steps, setSteps] = useState<JourneyStep[]>(defaultSteps)
  const [platformB, setPlatformB] = useState<AppPlatform>('other')
  const [journeyBName, setJourneyBName] = useState('对照链路')
  const [stepsB, setStepsB] = useState<JourneyStep[]>(defaultSteps)
  const [importTarget, setImportTarget] = useState<'A' | 'B'>('A')
  const [useLedger, setUseLedger] = useState(false)
  const [trueNetPrice, setTrueNetPrice] = useState<number|''>('')
  const [trueListPrice, setTrueListPrice] = useState<number|''>('')
  const [conditionsText, setConditionsText] = useState('')
  const [useLedgerB, setUseLedgerB] = useState(false)
  const [trueNetPriceB, setTrueNetPriceB] = useState<number|''>('')
  const [trueListPriceB, setTrueListPriceB] = useState<number|''>('')
  const [conditionsTextB, setConditionsTextB] = useState('')
  const [preview,setPreview] = useState<{frames:Preview[]; reply:(ok:boolean)=>void}>()
  const [cautiousPrior, setCautiousPrior] = useState(true)

  const [qrOpen, setQrOpen] = useState(false)
  const [qrSession, setQrSession] = useState<MobileCaptureSession | null>(null)
  const [copiedUrl, setCopiedUrl] = useState(false)

  const [ingestBusy, setIngestBusy] = useState(false)
  const [ingestStatus, setIngestStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [recognizingStep, setRecognizingStep] = useState<number | null>(null)
  const [error, setError] = useState('')

  const [result, setResult] = useState<Report>()
  const [history, setHistory] = useState<{ id: string; journey_name: string; created_at: string }[]>([])
  const [progress, setProgress] = useState('')
  const [job, setJob] = useState('')
  const [quality, setQuality] = useState<string[]>([])
  const [confirmed, setConfirmed] = useState('')
  const [confirmedB, setConfirmedB] = useState('')
  const [panel, setPanel] = useState<Persona[]>()
  const [offline, setOffline] = useState(false)
  const [seed, setSeed] = useState(42)
  const [target, setTarget] = useState('')
  const [factor, setFactor] = useState('资格')
  const [parent, setParent] = useState('')
  const currentPanel = panel || personas
  useEffect(() => {
    setQuality([])
  }, [steps, stepsB, mode, provider, platform, platformB, offline])
  function show(r: Report) {
    setResult(r)
    setTarget('')
    window.history.replaceState(null, '', '?journey=' + r.id)
    setTimeout(() => document.getElementById('j-output')?.focus(), 50)
  }
  function restore(d: Draft) {
    setSteps(d.steps)
    setJourneyName(d.journey_name)
    setPlatform(d.app_platform)
    setCautiousPrior(d.cautious_prior)
    setPanel(d.personas)
    setSeed(d.seed)
    setUseLedger(!!d.ground_truth_ledger)
    setConfirmed(d.confirmed_sku || '')
    if (d.ground_truth_ledger) {
      setTrueNetPrice(d.ground_truth_ledger.true_net_price)
      setTrueListPrice(d.ground_truth_ledger.true_list_price)
      setConditionsText(d.ground_truth_ledger.mandatory_conditions.join('\n'))
    }
    setMode('single')
  }
  async function reopen(id: string) {
    try {
      const r = await api<Report>('/api/journey/' + id)
      show(r)
    } catch (e) {
      setError(String(e))
    }
  }
  useEffect(() => {
    const id = new URLSearchParams(location.search).get('journey')
    if (id) void reopen(id)
  }, [])
  useEffect(() => {
    void api<{ items: typeof history }>('/api/journey/history')
      .then((r) => setHistory(r.items))
      .catch((e) => setError(String(e)))
  }, [result])

  // Poll QR mobile capture session every 2.5s while drawer/card is open
  useEffect(() => {
    const sid = qrSession?.session_id || qrSession?.id
    const tok = qrSession?.owner_token || qrSession?.token
    if (!qrOpen || !sid || !tok) return
    const timer = window.setInterval(async () => {
      try {
        const latest = await api<MobileCaptureSession>(
          `/api/mobile-capture/sessions/${encodeURIComponent(sid)}`, { headers: { "X-Capture-Token": tok } },
        )
        setQrSession((prev) => (prev ? { ...prev, items: latest.items } : latest))
      } catch {
        // ignore transient polling error
      }
    }, 2500)
    return () => window.clearInterval(timer)
  }, [qrOpen, qrSession?.session_id, qrSession?.id, qrSession?.token])

  function applyPreset(p: JourneyPreset) {
    setActivePresetId(p.id)
    setPlatform(p.app_platform)
    setJourneyName(p.journey_name)
    setSteps(p.steps.map((s) => ({ ...s, step_id: s.step_id || crypto.randomUUID() })))
    if (p.ground_truth_ledger) {
      setUseLedger(true)
      setTrueNetPrice(p.ground_truth_ledger.true_net_price)
      setTrueListPrice(p.ground_truth_ledger.true_list_price)
      setConditionsText(p.ground_truth_ledger.mandatory_conditions.join('\n'))
    } else {
      setUseLedger(false)
    }
    setResult(undefined)
    setError('')
  }

  function applyCapturedItemsToTarget(
    items: (Partial<JourneyStep> & {
      material_id: string
      stage_type: JourneyStageType
      user_action_taken: string
      elapsed_seconds?: number | null
    })[],
    targetOverride?: 'A' | 'B',
  ) {
    if (items.length === 0) return
    const resolvedTarget: 'A' | 'B' = targetOverride ?? (mode === 'compare' ? importTarget : 'A')
    const mapped: JourneyStep[] = items.map((it, idx) => ({
      ...it,
      reviewed: false,
      step_id: it.step_id || it.material_id,
      step_index: idx + 1,
      stage_type: it.stage_type || 'other',
      user_action_taken: it.user_action_taken || `第 ${idx + 1} 步操作`,
      elapsed_seconds: it.elapsed_seconds ?? null,
      material_id: it.material_id,
      visible_price_text: '',
      visible_summary: '',
    }))
    setOffline(false)
    setPanel(undefined)
    setParent('')
    setResult(undefined)
    if (resolvedTarget === 'A') {
      setJourneyName('录屏逐屏盲测')
      setConfirmed('')
    } else setConfirmedB('')
    if (resolvedTarget === 'A') {
      setUseLedger(false); setTrueNetPrice(''); setTrueListPrice(''); setConditionsText('')
    } else {
      setUseLedgerB(false); setTrueNetPriceB(''); setTrueListPriceB(''); setConditionsTextB('')
    }
    setActivePresetId('custom')
    if (resolvedTarget === 'B') {
      setStepsB(mapped)
    } else {
      setSteps(mapped)
    }
    if (!provider.enable_vision) {
      setIngestStatus(
        `已导入 ${mapped.length} 步截图到链路 ${resolvedTarget}；建议在右上「配置模型连接」开启视觉读图（或点击每步「识图填词」）。`,
      )
    } else {
      setIngestStatus(`已导入 ${mapped.length} 个候选画面到链路 ${resolvedTarget}，请复核后运行。`)
    }
  }

  async function openQrSession() {
    setError('')
    setQrOpen(true)
    setCopiedUrl(false)
    try {
      const created = await api<MobileCaptureSession>('/api/mobile-capture/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_version: 2, app_platform: platform, journey_name: journeyName }),
      })
      setQrSession(created)
    } catch (cause) {
      setError(`创建扫码上传会话失败：${String(cause)}`)
    }
  }

  async function handleLocalVideo(file: File | undefined, targetOverride?: 'A' | 'B') {
    if (!file) return
    setIngestBusy(true)
    setError('')
    try {
      let res: {
        kept_count: number
        dropped_duplicate_count: number
        candidates: {
          material_id: string
          stage_type_guess: JourneyStageType
          user_action_guess: string
          elapsed_seconds?: number | null
        }[]
      }
      try {
        const { files, timestamps } = await extractVideoFramesInBrowser(file, {
          maxFrames: 90,
          maxWidth: 1080,
          onProgress: setIngestStatus,
        })
        setIngestStatus(`本地抽帧完成（${files.length} 帧），正在感知去重提取状态跃迁关键步...`)
        const form = new FormData()
        form.append('timestamps_json', JSON.stringify(timestamps))
        files.forEach((f) => form.append('files', f))
        res = await api('/api/materials/dedup-sequence', { method: 'POST', body: form })
      } catch {
        setIngestStatus('浏览器端解码受限，尝试使用本机 ffmpeg 拆帧...')
        const form = new FormData()
        form.append('file', file)
        res = await api('/api/materials/ingest-video', { method: 'POST', body: form })
      }
      applyCapturedItemsToTarget(
        res.candidates.map((s) => ({
          ...s,
          material_id: s.material_id,
          stage_type: s.stage_type_guess,
          user_action_taken: s.user_action_guess,
          elapsed_seconds: s.elapsed_seconds,
        })),
        targetOverride,
      )
    } catch (cause) {
      setError(String(cause))
      setIngestStatus('')
    } finally {
      setIngestBusy(false)
    }
  }

  async function handleLocalLongScreenshot(file: File | undefined, targetOverride?: 'A' | 'B') {
    if (!file) return
    setIngestBusy(true)
    setError('')
    setIngestStatus('正在按手机屏比与 12% 上下重叠切分长截图...')
    try {
      const form = new FormData()
      form.append('file', file)
      const res = await api<{
        slice_count: number
        slices: { material_id: string; stage_type_guess: JourneyStageType; user_action_guess: string }[]
      }>('/api/materials/slice-long', { method: 'POST', body: form })
      applyCapturedItemsToTarget(
        res.slices.map((s) => ({
          ...s,
          material_id: s.material_id,
          stage_type: s.stage_type_guess,
          user_action_taken: s.user_action_guess,
          elapsed_seconds: null,
        })),
        targetOverride,
      )
    } catch (cause) {
      setError(String(cause))
      setIngestStatus('')
    } finally {
      setIngestBusy(false)
    }
  }

  async function handleLocalMultiScreenshots(fileList: FileList | null, targetOverride?: 'A' | 'B') {
    if (!fileList || fileList.length === 0) return
    setIngestBusy(true)
    setError('')
    setIngestStatus(`正在导入并去重 ${fileList.length} 张 App 截图...`)
    try {
      const form = new FormData()
      Array.from(fileList).forEach((f) => form.append('files', f))
      const res = await api<{
        candidates: {
          material_id: string
          stage_type_guess: JourneyStageType
          user_action_guess: string
          elapsed_seconds?: number | null
        }[]
      }>('/api/materials/dedup-sequence', { method: 'POST', body: form })
      applyCapturedItemsToTarget(
        res.candidates.map((s) => ({
          ...s,
          material_id: s.material_id,
          stage_type: s.stage_type_guess,
          user_action_taken: s.user_action_guess,
          elapsed_seconds: s.elapsed_seconds,
        })),
        targetOverride,
      )
    } catch (cause) {
      setError(String(cause))
      setIngestStatus('')
    } finally {
      setIngestBusy(false)
    }
  }

  async function extractStepFromImage(which: 'A' | 'B', idx: number, materialId: string) {
    if (!provider.chat_model.trim()) {
      onOpenModelDrawer()
      setError('「识图填入本步」需要先在顶部配置支持视觉的多模态模型。')
      return
    }
    const frame=(which==='A'?steps:stepsB)[idx]
    if(!frame.reviewed) {setError('请先脱敏并确认当前图片');return}
    if(!window.confirm('将发送当前已确认的第 '+(idx+1)+' 屏图片到 '+provider.base_url.split('?')[0]+' · '+provider.chat_model+' 以提取文字。继续吗？'))return
    setRecognizingStep(idx)
    setError('')
    try {
      const rawRes = await fetch(`/api/materials/images/${materialId}/raw`)
      if (!rawRes.ok) throw new Error('无法读取该步骤原图')
      const blob = await rawRes.blob()
      const form = new FormData()
      form.append('file', new File([blob], `step_${idx + 1}.jpg`, { type: blob.type || 'image/jpeg' }))
      form.append('base_url', provider.base_url)
      form.append('model', provider.chat_model)
      form.append('api_key', provider.api_key)
      const extracted = await api<MaterialRecord>('/api/materials/images', { method: 'POST', body: form })
      const items = extracted.extraction?.items ?? []
      const priceItems = items.filter((it) => it.field_name === 'price' || it.field_name === 'promotion')
      const otherItems = items.filter((it) => it.field_name !== 'price')
      const priceTxt = priceItems.map((it) => it.value).join('；')
      const summaryTxt = otherItems.map((it) => `${it.value}（${it.evidence_text || it.region}）`).join('；')
      updateStep(which, idx, {
        text_source: 'ocr',
        reviewed: false,
        ...(priceTxt ? { visible_price_text: priceTxt } : {}),
        ...(summaryTxt ? { visible_summary: summaryTxt } : {}),
      })
    } catch (cause) {
      setError(`识图提取失败：${String(cause)}`)
    } finally {
      setRecognizingStep(null)
    }
  }

  function updateStep(which: 'A' | 'B', idx: number, patch: Partial<JourneyStep>) {
    setActivePresetId('custom')
    const setter = which === 'A' ? setSteps : setStepsB
    setter((prev) => prev.map((s, i) => (i === idx ? { ...s, revision: (s.revision ?? 1) + 1, ...patch } : s)))
  }

  function moveStep(which: 'A' | 'B', idx: number, dir: -1 | 1) {
    const setter = which === 'A' ? setSteps : setStepsB
    setter((prev) => {
      const target = idx + dir
      if (target < 0 || target >= prev.length) return prev
      const copy = prev.map((s) => ({ ...s }))
      const tmp = copy[idx]
      copy[idx] = copy[target]
      copy[target] = tmp
      return copy.map((s, i) => ({ ...s, step_index: i + 1 }))
    })
  }

  function removeStep(which: 'A' | 'B', idx: number) {
    updateStep(which, idx, { selected: false })
  }

  function addStep(which: 'A' | 'B') {
    const setter = which === 'A' ? setSteps : setStepsB
    setter((prev) => {
      if (prev.filter((s) => s.selected !== false).length >= 12) return prev
      return [
        ...prev,
        {
          step_index: prev.length + 1,
          step_id: crypto.randomUUID(),
          stage_type: 'other',
          user_action_taken: '浏览当前页',
          elapsed_seconds: null,
          material_id: null,
          visible_price_text: '',
          visible_summary: '',
        },
      ]
    })
  }

  function buildLedgerFor(which: 'A' | 'B'): GroundTruthLedger | null {
    const enabled = which === 'A' ? useLedger : useLedgerB
    if (!enabled) return null
    const listPrice = which === 'A' ? trueListPrice : trueListPriceB
    const netPrice = which === 'A' ? trueNetPrice : trueNetPriceB
    const conds = which === 'A' ? conditionsText : conditionsTextB
    if(listPrice===''||netPrice==='')throw Error(which+'版请补齐两项价格，或关闭简单账本')
    return {
      true_list_price: listPrice,
      true_net_price: netPrice,
      subsidy_cap_amount: null,
      mandatory_conditions: conds
        .split(/\n+/)
        .map((s) => s.trim())
        .filter(Boolean),
      included_services: [],
    }
  }

  function post<T>(path: string, body: unknown) {
    return api<T>('/api/journey/' + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }
  function hasInvalidScenario() {
    const invalid = document.querySelector<HTMLTextAreaElement>('.j-studio textarea:invalid')
    if (!invalid) return false
    const details = invalid.closest('details')
    if (details) details.open = true
    invalid.reportValidity()
    return true
  }

  async function runEvaluation() {
    if (hasInvalidScenario()) return
    setBusy(true)
    setError('')
    setProgress('检查当前画面与可见文字')
    try {
      const selected = (list: JourneyStep[]): JourneyStep[] =>
        list
          .filter((s) => s.selected !== false)
          .map((s, i) => ({
            ...s,
            step_index: i + 1,
            step_id: s.step_id || s.frame_id,
            expected_image_hash: null,
          }))
      const a = {
        id: 'A',
        name: journeyName,
        app_platform: platform,
        steps: selected(steps),
        ground_truth_ledger: buildLedgerFor('A'),
        confirmed_sku: confirmed || null,
      }
      const b = {
        id: 'B',
        name: journeyBName,
        app_platform: platformB,
        steps: selected(stepsB),
        ground_truth_ledger: buildLedgerFor('B'),
        confirmed_sku: confirmedB || null,
      }
      for (const v of mode === 'single' ? [a] : [a, b]) {
        if (v.steps.length < 1 || v.steps.length > 12)
          throw Error(v.id + ' 版请选取 1–12 屏。可补帧、分段或转单页体检。')
      }
      const conf = {
        report_schema_version: 3,
        personas: currentPanel,
        provider: offline || !provider.chat_model.trim() ? null : provider,
        cautious_prior: cautiousPrior,
        seed,
        host_mode: offline,
      }
      const body =
        mode === 'single'
          ? { ...conf, ...a, journey_name: journeyName }
          : {
              ...conf,
              journey_a: a,
              journey_b: b,
              target_step_id: target || null,
              factor,
              parent_id: parent || null,
            }
      const check = await post<{
        ready: boolean
        preview?: Preview[]
        steps: {
          variant_id: string
          step_index: number
          advice: string
          blocking: boolean
          image_hash: string | null
        }[]
      }>('preflight', body)
      setQuality(check.steps.map((q) => q.variant_id + ' · 第 ' + q.step_index + ' 屏 ' + q.advice))
      for (const q of check.steps)
        (q.variant_id === 'B' ? b : a).steps[q.step_index - 1].expected_image_hash = q.image_hash
      const issue = check.steps.find((q) => q.blocking)
      if (issue) {
        const list = issue.variant_id === 'B' ? stepsB : steps
        const idx = list.indexOf(list.filter((s) => s.selected !== false)[issue.step_index - 1])
        document.getElementById('frame' + issue.variant_id + idx)?.focus()
        throw Error(issue.variant_id + ' 第 ' + issue.step_index + ' 屏 ' + issue.advice)
      }
      if (offline) {
        show(await post<Report>('demo/run', body))
        return
      }
      if (!provider.chat_model.trim()) {
        onOpenModelDrawer()
        throw Error('请配置模型或打开离线示例')
      }
      if(!check.preview?.length)throw Error('无法生成待发清单')
      const confirmedSend=await new Promise<boolean>(reply=>setPreview({frames:check.preview!,reply}))
      setPreview(undefined)
      if(!confirmedSend)return
      const task = await post<{ id: string }>('jobs', body)
      setJob(task.id)
      for (;;) {
        const status = await api<{
          state: string
          events: number
          attempts: number
          total: number
          result_id: string
          error: string
        }>('/api/journey/jobs/' + task.id)
        if (status.state === 'finished') {
          await reopen(status.result_id)
          break
        }
        if (status.state==='cancelled')throw Error('任务已取消，未完成的回答不参与冻结')
        if (status.state === 'failed') throw Error(status.error)
        setProgress('已处理 ' + status.events + ' / 最多 ' + status.total + ' 屏次 · 请求尝试 ' + status.attempts)
        await new Promise((r) => setTimeout(r, 400))
      }
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
      setJob('')
      setProgress('')
    }
  }

  async function copyB() {
    if (!result || 'comparison' in result) return
    setError('')
    const a = result.snapshot.request
    restore(a)
    setParent(result.id)
    setOffline(!!result.demo)
    const event = a.steps.find((x) => x.step_id === target) ?? a.steps[0]
    if (!event.step_id) {
      setError('请先为流程确认事件 ID 并重测')
      return
    }
    setTarget(event.step_id)
    setPlatformB(a.app_platform)
    setJourneyBName(a.journey_name + ' · B')
    setUseLedgerB(!!a.ground_truth_ledger)
    setConfirmedB(a.confirmed_sku || '')
    if (a.ground_truth_ledger) {
      setTrueNetPriceB(a.ground_truth_ledger.true_net_price)
      setTrueListPriceB(a.ground_truth_ledger.true_list_price)
      setConditionsTextB(a.ground_truth_ledger.mandatory_conditions.join('\n'))
    }
    const b = structuredClone(a.steps)
    if (result.demo && factor === '资格' && event === a.steps[0]) {
      const d = await api<Draft>('/api/journey/demo?variant=B')
      b[0] = d.steps[0]
    } else {
      const rule = event.scenario
      const conditions = rule?.conditions as string[] | undefined
      const fees = rule?.fees as
        { name: string; amount: number; required?: boolean; included?: boolean }[] | undefined
      const suggestion =
        factor === '资格'
          ? (conditions || a.ground_truth_ledger?.mandatory_conditions)?.join('，')
          : factor === '规格' && rule?.unit_price != null
            ? (event.specification || event.sku_id) + ' 标价 ' + rule.unit_price + ' 元'
            : factor === '服务费'
              ? fees
                  ?.filter((x) => x.required && !x.included)
                  .map((x) => x.name + ' ' + x.amount + ' 元')
                  .join('，')
              : null
      if (!suggestion || (provider.enable_vision && event.material_id))
        setError('请补充已核实的披露文字或上传修订图。' + (suggestion || ''))
      else b[a.steps.indexOf(event)].visible_summary += ' ' + suggestion
    }
    setStepsB(b)
    setMode('compare')
    setTimeout(() => document.getElementById('frameB' + a.steps.indexOf(event))?.focus(), 50)
  }

  function renderTimeline(which: 'A' | 'B', list: JourneyStep[]) {
    return (
      <div className="journey-timeline">
        <p>
          {list.length} 个候选 · 已选 {list.filter((s) => s.selected !== false).length} 屏 · 待复核{' '}
          {list.filter((s) => s.selected !== false && s.reviewed === false).length} 屏
        </p>
        {list.some(
          (s, i) => i > 0 && s.timestamp_ms != null && (list[i - 1].timestamp_ms ?? 0) > s.timestamp_ms,
        ) && <p role="alert">已手工调整顺序，时间戳未按录屏递增。</p>}
        <div className="j-strip">
          {list.map((s, i) => (
            <button
              type="button"
              key={i}
              onClick={() =>
                s.selected === false
                  ? updateStep(which, i, { selected: true })
                  : document.getElementById('frame' + which + i)?.focus()
              }
            >
              {s.material_id && <img src={'/api/materials/images/' + s.material_id + '/raw'} alt="" />}
              {s.selected === false ? '恢复' : '查看'} #{i + 1}{' '}
              {s.timestamp_ms != null ? s.timestamp_ms / 1000 + 's' : ''}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => {
            const setter = which === 'A' ? setSteps : setStepsB
            setter((old) => old.map((s) => (s.selected === false ? s : { ...s, reviewed: true })))
          }}
        >
          确认已选画面和文字均已脱敏
        </button>
        {list.some((s) => s.regions?.length) && (
          <button
            type="button"
            onClick={async () => {
              try {
                const debounce = list.some((s) => s.regions?.some((r) => r.role === '动画'))
                const first = list.find((s) => s.material_id)
                const hits = await api<string[]>('/api/materials/focus', {
                  method: 'POST',
                  headers: { 'Content-Type': 'application/json' },
                  body: JSON.stringify({
                    material_ids: list.map((s) => s.material_id).filter(Boolean),
                    regions: list.flatMap((s) => s.regions || []),
                  }),
                })
                const setter = which === 'A' ? setSteps : setStepsB
                setter((prev) =>
                  prev.map((s) =>
                    s.material_id && hits.includes(s.material_id)
                      ? { ...s, selected: true, reason: '关注区变化', reviewed: false }
                      : debounce && s !== first && s.material_id && !s.locked && !s.regions?.length
                        ? { ...s, selected: false, reason: '动画或重复画面，可恢复' }
                        : s,
                  ),
                )
                setIngestStatus('关注区变化 ' + hits.length + ' 帧，请确认')
              } catch (e) {
                setError(String(e))
              }
            }}
          >
            {list.some((s) => s.regions?.some((r) => r.role === '动画'))
              ? '应用动画去抖并找回关注区变化'
              : '按关注区找回变化帧'}
          </button>
        )}
        {list.map((step, idx) =>
          step.selected === false ? null : (
            <div key={step.frame_id || idx} tabIndex={-1} id={'frame' + which + idx} className="journey-step-card">
              <small>
                {step.reason} {step.reviewed === false ? '· 待确认' : ''}
              </small>
              <details>
                <summary>后台核价情景 · 可选</summary>
                <label>核价 v2 请求 JSON（按角色 ID 或 * 作为键）
                  <textarea rows={3} defaultValue={step.quote_inputs?JSON.stringify(step.quote_inputs):''}
                    key={step.step_id + String(step.revision)}
                    onChange={e=>{
                      try{
                        const data=e.target.value.trim()?JSON.parse(e.target.value):undefined
                        if(data!==undefined&&(typeof data!=='object'||!data||Array.isArray(data)))throw Error()
                        e.target.setCustomValidity('')
                      }catch{e.target.setCustomValidity('请填写合法的核价对象')}}
                    }
                    onBlur={e=>{if(e.target.validity.valid)updateStep(which,idx,{quote_inputs:e.target.value.trim()?JSON.parse(e.target.value):undefined})}} />
                </label>
                <label>展示模式
                  <select value={step.reading_mode||'natural'} onChange={e=>updateStep(which,idx,{reading_mode:e.target.value as 'natural'|'assisted'})}>
                    <option value="natural">自然浏览 · 有图时不附抄录文字</option>
                    <option value="assisted">读屏辅助 · 附当前确认文字</option>
                  </select>
                </label>
                <p>简单账本仅用于试算。正式参照价须导入同款同条件的独立核价依据。</p>
                <label>
                  商品单价（元）
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    disabled={!step.sku_id}
                    placeholder="先确认下方 SKU"
                    value={String(step.scenario?.unit_price ?? '')}
                    onChange={(e) =>
                      updateStep(which, idx, {
                        scenario: e.target.value
                          ? { ...step.scenario, sku_id: step.sku_id, unit_price: e.target.value }
                          : null,
                      })
                    }
                  />
                </label>
                {step.scenario && (
                  <>
                    <label>
                      必要条件（每行一项）
                      <textarea
                        rows={2}
                        value={((step.scenario.conditions as string[]) || []).join('\n')}
                        onChange={(e) =>
                          updateStep(which, idx, {
                            scenario: { ...step.scenario, conditions: e.target.value.split('\n') },
                          })
                        }
                      />
                    </label>
                    <div className="action-row">
                      <button
                        type="button"
                        onClick={() =>
                          updateStep(which, idx, {
                            scenario: {
                              ...step.scenario,
                              rules: [
                                ...((step.scenario?.rules as unknown[]) || []),
                                {
                                  id: crypto.randomUUID(),
                                  kind: 'subsidy',
                                  eligibility: 'unknown',
                                  source_text: '',
                                  amount: '',
                                },
                              ],
                            },
                          })
                        }
                      >
                        新增优惠
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          updateStep(which, idx, {
                            scenario: {
                              ...step.scenario,
                              fees: [
                                ...((step.scenario?.fees as unknown[]) || []),
                                { id: crypto.randomUUID(), name: '', amount: '', required: true },
                              ],
                            },
                          })
                        }
                      >
                        新增费用
                      </button>
                    </div>
                    {(['rules', 'fees'] as const).map((key) => {
                      const rows = (step.scenario?.[key] as Record<string, unknown>[]) || []
                      return rows.map((row, i) => {
                        const set = (patch: Record<string, unknown> | null) =>
                          updateStep(which, idx, {
                            scenario: {
                              ...step.scenario,
                              [key]: patch
                                ? rows.map((x, n) => (n === i ? { ...x, ...patch } : x))
                                : rows.filter((_, n) => n !== i),
                            },
                          })
                        const name = key === 'rules' ? 'source_text' : 'name'
                        return (
                          <div className="grid two" key={String(row.id)}>
                            <label>
                              {key === 'rules' ? '优惠原文' : '服务名称'}
                              <input value={String(row[name])} onChange={(e) => set({ [name]: e.target.value })} />
                            </label>
                            {row.rate == null && (
                              <label>
                                金额
                                <input
                                  type="number"
                                  step="0.01"
                                  min="0"
                                  value={String(row.amount)}
                                  onChange={(e) => set({ amount: e.target.value })}
                                />
                              </label>
                            )}
                            {key === 'rules' ? (
                              <label>
                                默认资格
                                <select
                                  value={String(row.eligibility)}
                                  onChange={(e) => set({ eligibility: e.target.value })}
                                >
                                  <option value="unknown">待核实</option>
                                  <option value="eligible">满足</option>
                                  <option value="ineligible">不满足</option>
                                </select>
                              </label>
                            ) : (
                              <label className="check-inline">
                                <input
                                  type="checkbox"
                                  checked={!!row.required}
                                  onChange={(e) => set({ required: e.target.checked })}
                                />
                                必付服务
                              </label>
                            )}
                            <button onClick={() => set(null)}>删除此项</button>
                          </div>
                        )
                      })
                    })}
                    <button
                      onClick={() => {
                        const setter = which === 'A' ? setSteps : setStepsB
                        setter((prev) =>
                          prev.map((s) =>
                            s.sku_id === step.sku_id
                              ? { ...s, scenario: structuredClone(step.scenario), revision: (s.revision ?? 1) + 1 }
                              : s,
                          ),
                        )
                      }}
                    >
                      将账本应用到所有同款屏幕
                    </button>
                  </>
                )}
                <p>高级设置可编辑分组、互斥规则和费用适用条件。</p>
                <textarea
                  key={step.revision}
                  rows={7}
                  aria-label="核价情景"
                  placeholder='{"sku_id":"AC","unit_price":2999,"fees":[{"id":"f","name":"高空费","amount":200}]}'
                  defaultValue={step.scenario ? JSON.stringify(step.scenario, null, 2) : ''}
                  onBlur={(e) => {
                    try {
                      const scenario = e.target.value.trim() ? JSON.parse(e.target.value) : null
                      if (scenario !== null && (typeof scenario !== 'object' || Array.isArray(scenario)))
                        throw Error()
                      e.target.setCustomValidity('')
                      updateStep(which, idx, { scenario })
                      setError('')
                    } catch {
                      e.target.setCustomValidity('请填写有效的核价情景 JSON 对象')
                      setError('核价情景 JSON 格式错误')
                    }
                  }}
                />
              </details>
              {mode === 'compare' && (
                <label>
                  事件 ID（同一环节两版填相同 ID）
                  <input
                    value={step.step_id || ''}
                    onChange={(e) => updateStep(which, idx, { step_id: e.target.value })}
                  />
                </label>
              )}
              <FrameReview step={step} change={(patch) => updateStep(which, idx, patch)} fail={setError} />
              <div className="grid two">
                <label>
                  时刻（毫秒）
                  <input
                    type="number"
                    min="0"
                    value={step.timestamp_ms ?? ''}
                    onChange={(e) =>
                      updateStep(which, idx, { timestamp_ms: e.target.value === '' ? null : +e.target.value })
                    }
                  />
                </label>
                <label>
                  确认 SKU（变更将清空本屏结构化账本）
                  <input
                    value={step.sku_id || ''}
                    onChange={(e) => updateStep(which, idx, { sku_id: e.target.value, scenario: null })}
                  />
                </label>
                <label>
                  规格
                  <input
                    value={step.specification || ''}
                    onChange={(e) => updateStep(which, idx, { specification: e.target.value })}
                  />
                </label>
                <label>
                  件数
                  <input
                    type="number"
                    min="1"
                    value={step.quantity ?? 1}
                    onChange={(e) => updateStep(which, idx, { quantity: +e.target.value })}
                  />
                </label>
              </div>
              <label className="check-inline">
                <input
                  type="checkbox"
                  checked={!!step.locked}
                  onChange={(e) => updateStep(which, idx, { locked: e.target.checked })}
                />
                锁定人工文字
              </label>
              <div className="journey-step-head">
                <strong>第 {list.slice(0, idx + 1).filter((s) => s.selected !== false).length} 屏</strong>
                <div className="action-row">
                  {step.material_id && (
                    <button
                      type="button"
                      className="text-button"
                      disabled={recognizingStep !== null || step.reviewed === false || step.locked}
                      onClick={() => void extractStepFromImage(which, idx, step.material_id!)}
                    >
                      {recognizingStep === idx ? '识图中...' : '识图填词'}
                    </button>
                  )}
                  <button
                    type="button"
                    className="text-button"
                    disabled={idx === 0}
                    onClick={() => moveStep(which, idx, -1)}
                  >
                    上移
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    disabled={idx === list.length - 1}
                    onClick={() => moveStep(which, idx, 1)}
                  >
                    下移
                  </button>
                  <button type="button" className="text-button danger" onClick={() => removeStep(which, idx)}>
                    删去
                  </button>
                </div>
              </div>

              <div className={`journey-step-body${step.material_id ? ' has-thumb' : ''}`}>
                {step.material_id && (
                  <img
                    className="journey-thumb"
                    src={`/api/materials/images/${step.material_id}/raw`}
                    alt={`第 ${idx + 1} 步截图`}
                  />
                )}
                <div className="form-stack">
                  <div className="grid two">
                    <label>
                      页面环节
                      <select
                        value={step.stage_type}
                        onChange={(e) =>
                          updateStep(which, idx, { stage_type: e.target.value as JourneyStageType })
                        }
                      >
                        {STAGE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      本步触发操作（顾客点按什么进入此屏）
                      <input
                        value={step.user_action_taken}
                        onChange={(e) => updateStep(which, idx, { user_action_taken: e.target.value })}
                      />
                    </label>
                  </div>
                  <label>
                    本步肉眼可见价格/优惠提示
                    <input
                      value={step.visible_price_text}
                      onChange={(e) =>
                        updateStep(which, idx, { visible_price_text: e.target.value, text_source: 'manual' })
                      }
                      placeholder="例如：券后 ¥1999 起 / 1.5匹 ¥2799 / 实付 ¥2999"
                    />
                  </label>
                  <label>
                    画面范围
                    <select
                      value={step.coverage || 'screen'}
                      onChange={(e) => updateStep(which, idx, { coverage: e.target.value })}
                    >
                      <option value="screen">整屏</option>
                      <option value="partial">局部截图</option>
                    </select>
                  </label>
                  <label>
                    本步页面重点描述（如已传截图可简述或用「识图填词」）
                    <textarea
                      rows={2}
                      value={step.visible_summary}
                      onChange={(e) =>
                        updateStep(which, idx, { visible_summary: e.target.value, text_source: 'manual' })
                      }
                      placeholder="简述这一步弹窗或页面露出的主要卖点、限制或加价项"
                    />
                  </label>
                </div>
              </div>
            </div>
          ),
        )}
        <button
          type="button"
          className="subtle-button"
          disabled={list.filter((s) => s.selected !== false).length >= 12}
          onClick={() => addStep(which)}
        >
          + 补帧或添加页面
        </button>
      </div>
    )
  }

  return (
    <div className="form-stack j-studio">
      {preview&&<dialog ref={d=>{if(d&&!d.open)d.showModal()}} style={{maxWidth:'min(92vw, 720px)',maxHeight:'85vh',overflow:'auto'}}
          onCancel={()=>preview.reply(false)} aria-label="确认模型发送内容">
        <h3>核对待发内容</h3>
        <p>{provider.base_url.split('?')[0]} · {provider.chat_model}</p>
        <p>仅向该模型发送下列内容。每人后续步骤会附带其本人在此前已走过步骤的回答摘要。</p>
        {preview.frames.map((frame,i)=><article key={i}>
          <pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify({...frame,image:undefined},null,2)}</pre>
          {frame.image&&<img alt="当前待发画面" style={{maxWidth:'100%'}} src={'/api/materials/images/'+frame.image+'/raw'} />}
        </article>)}
        <button onClick={()=>preview.reply(false)}>取消</button>
        <button onClick={()=>preview.reply(true)}>确认向此模型发送</button>
      </dialog>}
      <div className="action-row">
        <button
          type="button"
          className="primary"
          onClick={async () => {
            try {
              const d = await api<Draft>('/api/journey/demo')
              restore(d)
              setOffline(true)
              setParent('')
              setResult(undefined)
              setError('')
            } catch (e) {
              setError(String(e))
            }
          }}
        >
          打开离线示例
        </button>
        <label>
          重开历史
          <select
            value=""
            onChange={(e) => {
              if (e.target.value) void reopen(e.target.value)
            }}
          >
            <option value="">选择报告</option>
            {history.map((r) => (
              <option key={r.id} value={r.id}>
                {r.created_at.slice(0, 19)} {r.journey_name}
              </option>
            ))}
          </select>
        </label>
        {panel && (
          <button
            onClick={() => {
              if(offline){
                setSteps(defaultSteps());setStepsB(defaultSteps());setUseLedger(false);setUseLedgerB(false)
                setTrueNetPrice('');setTrueNetPriceB('');setTrueListPrice('');setTrueListPriceB('')
                setConditionsText('');setConditionsTextB('');setResult(undefined);setMode('single')
                setConfirmed('');setConfirmedB('');setJourneyName('购买链路')
              }
              setPanel(undefined)
              setOffline(false)
              setParent('')
            }}
          >
            切换到工作台面板
          </button>
        )}
      </div>
      {offline && <strong className="j-tag">合成素材 · 固定模拟响应 · 仅演示计算</strong>}
      {presets.length > 0 && (
        <div className="preset-bar">
          <span className="muted-inline">链路样例：</span>
          <div className="segmented compact">
            {presets.map((p) => (
              <button
                key={p.id}
                type="button"
                className={activePresetId === p.id ? 'active' : ''}
                onClick={() => {
                  setOffline(false)
                  setPanel(undefined)
                  setParent('')
                  applyPreset(p)
                }}
              >
                {p.title}
              </button>
            ))}
          </div>
        </div>
      )}

      <section className="section-block">
        <div className="section-head">
          <div>
            <h2>录屏与复核</h2>
            <p className="muted-inline">
              上传后先核对缩略图。短暂出现的价格可能漏采，可手动补帧。识图前请先遮挡隐私。
            </p>
          </div>
          <button type="button" className="primary" onClick={() => void openQrSession()}>
            手机扫码传录屏 / 截图
          </button>
        </div>

        {qrOpen && qrSession && (
          <div className="qr-panel">
            <img
              className="qr-img"
              src={`data:image/svg+xml;utf8,${encodeURIComponent(qrSession.qr_svg || '')}`}
              alt="手机扫码上传二维码"
            />
            <div className="form-stack">
              <strong>用手机浏览器或微信扫一扫右侧二维码打开上传页（同一 Wi-Fi 下使用）</strong>
              <p className="muted-inline">
                扫码地址：<code>{qrSession.mobile_url}</code>
                {qrSession.lan_ip === '127.0.0.1' &&
                  '（未检测到局域网 IP；若手机打不开请改用 `.\\scripts\\start-trueintent.ps1 -Lan` 启动）'}
              </p>
              <div className="action-row">
                <button
                  type="button"
                  className="subtle-button"
                  onClick={() => {
                    void navigator.clipboard?.writeText(qrSession.mobile_url || '')
                    setCopiedUrl(true)
                  }}
                >
                  {copiedUrl ? '已复制手机网址' : '复制手机上传网址'}
                </button>
                {mode === 'compare' ? (
                  <>
                    <button
                      type="button"
                      className="primary"
                      disabled={!qrSession.items || qrSession.items.length === 0}
                      onClick={() => applyCapturedItemsToTarget(qrSession.items, 'A')}
                    >
                      导入到链路 A（{qrSession.items?.length ?? 0} 步）
                    </button>
                    <button
                      type="button"
                      className="primary"
                      disabled={!qrSession.items || qrSession.items.length === 0}
                      onClick={() => applyCapturedItemsToTarget(qrSession.items, 'B')}
                    >
                      导入到链路 B（{qrSession.items?.length ?? 0} 步）
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="primary"
                    disabled={!qrSession.items || qrSession.items.length === 0}
                    onClick={() => applyCapturedItemsToTarget(qrSession.items, 'A')}
                  >
                    导入手机已传步骤（{qrSession.items?.length ?? 0} 步）
                  </button>
                )}
                <button type="button" onClick={async()=>{
                  try{
                    await api('/api/mobile-capture/sessions/'+encodeURIComponent(qrSession.session_id||qrSession.id||''),{method:'DELETE',headers:{'X-Capture-Token':qrSession.owner_token||''}})
                    setQrOpen(false);setQrSession(null)
                  }catch(cause){setError(String(cause))}
                }}>撤销上传</button>
                <button type="button" className="text-button" onClick={() => setQrOpen(false)}>
                  收起扫码窗
                </button>
              </div>
              <small className="muted-inline">
                提醒：若本机仅用 127.0.0.1 启动后端，手机需与电脑同局域网并通过 <code>-Lan</code> 模式暴露 0.0.0.0
                端口。
              </small>
            </div>
          </div>
        )}

        <div className="local-ingest-bar">
          {mode === 'compare' && (
            <label className="inline-select">
              导入目标：
              <select value={importTarget} onChange={(e) => setImportTarget(e.target.value as 'A' | 'B')}>
                <option value="A">链路 A</option>
                <option value="B">链路 B</option>
              </select>
            </label>
          )}
          <label className="subtle-button file-btn">
            电脑选 App 录屏（自动抽关键帧）
            <input
              type="file"
              accept="video/*"
              disabled={ingestBusy}
              hidden
              onChange={(e) => {
                void handleLocalVideo(e.target.files?.[0])
                e.target.value = ''
              }}
            />
          </label>
          <label className="subtle-button file-btn">
            电脑选滚动长截图（自动切屏）
            <input
              type="file"
              accept="image/*"
              disabled={ingestBusy}
              hidden
              onChange={(e) => {
                void handleLocalLongScreenshot(e.target.files?.[0])
                e.target.value = ''
              }}
            />
          </label>
          <label className="subtle-button file-btn">
            电脑选多张截图（按序去重）
            <input
              type="file"
              accept="image/*"
              multiple
              disabled={ingestBusy}
              hidden
              onChange={(e) => {
                void handleLocalMultiScreenshots(e.target.files)
                e.target.value = ''
              }}
            />
          </label>
        </div>

        {ingestStatus && <div className="notice">{ingestStatus}</div>}
      </section>

      <section className="section-block">
        <div className="section-head">
          <div>
            <h2>交互步骤时间轴（严格防剧透：走到第 K 步绝不透传第 K+1 步）</h2>
          </div>
          <div className="segmented compact">
            <button type="button" className={mode === 'single' ? 'active' : ''} onClick={() => setMode('single')}>
              单条链路排雷
            </button>
            <button
              type="button"
              className={mode === 'compare' ? 'active' : ''}
              onClick={() => setMode('compare')}
            >
              双链路 A/B 对比
            </button>
          </div>
        </div>

        <div className="grid two">
          <label>
            {mode === 'compare' ? '链路 A 平台' : '目标 App 平台'}
            <select value={platform} onChange={(e) => setPlatform(e.target.value as AppPlatform)}>
              {PLATFORM_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            {mode === 'compare' ? '链路 A 名称' : '链路名称'}
            <input value={journeyName} onChange={(e) => setJourneyName(e.target.value)} />
          </label>
        </div>

        {renderTimeline('A', steps)}

        <details className="advanced-box">
          <summary className="collapse-summary">
            {mode === 'compare'
              ? '可选：链路 A 后台真实到手价与条件（仅事后对照）'
              : '可选：后台真实到手价与条件（仅事后对照预期落差，全程对模拟顾客保密）'}
          </summary>
          <label className="check-inline">
            <input type="checkbox" checked={useLedger} onChange={(e) => setUseLedger(e.target.checked)} />
            <span>启用最终实付价格与门槛事后审计</span>
          </label>
          {useLedger && (
            <div className="grid two">
              <label>
                真实无门槛/实际到手价（元）
                <input
                  type="number"
                  min="0"
                  value={trueNetPrice}
                  onChange={(e) => setTrueNetPrice(e.target.value===''?'':Number(e.target.value))}
                />
              </label>
              <label>
                官方划线价（元）
                <input
                  type="number"
                  min="0"
                  value={trueListPrice}
                  onChange={(e) => setTrueListPrice(e.target.value===''?'':Number(e.target.value))}
                />
              </label>
              <label className="span-two">
                强制前置条件（每行一条）
                <textarea rows={2} value={conditionsText} onChange={(e) => setConditionsText(e.target.value)} />
              </label>
            </div>
          )}
        </details>

        {mode === 'compare' && (
          <div className="advanced-box">
            <div className="grid two">
              <label>
                链路 B 平台
                <select value={platformB} onChange={(e) => setPlatformB(e.target.value as AppPlatform)}>
                  {PLATFORM_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                对比链路 B 名称
                <input value={journeyBName} onChange={(e) => setJourneyBName(e.target.value)} />
              </label>
            </div>
            <div className="local-ingest-bar">
              <label className="subtle-button file-btn">
                上传链路 B 录屏视频（自动抽帧）
                <input
                  type="file"
                  accept="video/*"
                  disabled={ingestBusy}
                  hidden
                  onChange={(e) => {
                    void handleLocalVideo(e.target.files?.[0], 'B')
                    e.target.value = ''
                  }}
                />
              </label>
              <label className="subtle-button file-btn">
                上传链路 B 滚动长截图
                <input
                  type="file"
                  accept="image/*"
                  disabled={ingestBusy}
                  hidden
                  onChange={(e) => {
                    void handleLocalLongScreenshot(e.target.files?.[0], 'B')
                    e.target.value = ''
                  }}
                />
              </label>
              <label className="subtle-button file-btn">
                上传链路 B 多张截图
                <input
                  type="file"
                  accept="image/*"
                  multiple
                  disabled={ingestBusy}
                  hidden
                  onChange={(e) => {
                    void handleLocalMultiScreenshots(e.target.files, 'B')
                    e.target.value = ''
                  }}
                />
              </label>
            </div>
            {renderTimeline('B', stepsB)}
            <details className="advanced-box">
              <summary className="collapse-summary">
                可选：链路 B 后台真实到手价与条件（跨平台真实底价可单独填写）
              </summary>
              <label className="check-inline">
                <input type="checkbox" checked={useLedgerB} onChange={(e) => setUseLedgerB(e.target.checked)} />
                <span>启用链路 B 最终实付价格与门槛事后审计</span>
              </label>
              {useLedgerB && (
                <div className="grid two">
                  <label>
                    链路 B 真实到手价（元）
                    <input
                      type="number"
                      min="0"
                      value={trueNetPriceB}
                      onChange={(e) => setTrueNetPriceB(e.target.value===''?'':Number(e.target.value))}
                    />
                  </label>
                  <label>
                    链路 B 官方划线价（元）
                    <input
                      type="number"
                      min="0"
                      value={trueListPriceB}
                      onChange={(e) => setTrueListPriceB(e.target.value===''?'':Number(e.target.value))}
                    />
                  </label>
                  <label className="span-two">
                    链路 B 强制前置条件（每行一条）
                    <textarea
                      rows={2}
                      value={conditionsTextB}
                      onChange={(e) => setConditionsTextB(e.target.value)}
                    />
                  </label>
                </div>
              )}
            </details>
          </div>
        )}

        {useLedger && (
          <label>
            确认简单账本适用全组的 SKU（留空仅作参考）
            <input value={confirmed} onChange={(e) => setConfirmed(e.target.value)} />
          </label>
        )}
        {mode === 'compare' && useLedgerB && (
          <label>
            确认 B 账本适用全组的 SKU
            <input value={confirmedB} onChange={(e) => setConfirmedB(e.target.value)} />
          </label>
        )}
        <p>
          {currentPanel.length} 位顾客 · {offline ? '离线固定响应' : provider.chat_model || '未选择模型'} ·{' '}
          {offline || provider.enable_vision ? '传入复核后的图片' : '仅送文字，未读图'}
        </p>
        {mode === 'compare' && (
          <p>
            变更清单 ·{' '}
            {stepsB
              .map((s, i) => (JSON.stringify(s) !== JSON.stringify(steps[i]) ? '第 ' + (i + 1) + ' 屏' : ''))
              .filter(Boolean)
              .join('、') || '未变更'}
            。{!provider.enable_vision && !offline && '纯文字复测不验证字号与布局。'}
          </p>
        )}
        <div className="run-bar">
          <label className="check-inline">
            <input type="checkbox" checked={cautiousPrior} onChange={(e) => setCautiousPrior(e.target.checked)} />
            <span>启用审慎消费先验</span>
          </label>
          <button type="button" className="primary" disabled={busy} onClick={() => void runEvaluation()}>
            {busy ? '正在逐屏模拟' : mode === 'compare' ? '检查并复测 A/B' : '检查并开始盲测'}
          </button>
        </div>
      </section>

      {job && <button onClick={() => void post('jobs/' + job + '/cancel', {})}>取消后续调度</button>}
      <div aria-live="polite">
        {progress}
        {quality.map((q) => (
          <div key={q}>{q}</div>
        ))}
      </div>
      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}
      <div id="j-output" tabIndex={-1}>
        {result && result.report_schema_version >= 2 && !('comparison' in result) && (
          <div className="action-row">
            <label>
              变更因素
              <select value={factor} onChange={(e) => setFactor(e.target.value)}>
                <option value="资格">提前披露资格</option>
                <option value="规格">写明主力规格价格</option>
                <option value="服务费">提前披露必付服务费</option>
                <option value="视觉">字号与位置</option>
              </select>
            </label>
            <label>
              目标屏
              <select value={target} onChange={(e) => setTarget(e.target.value)}>
                {result.steps.map((s) => (
                  <option key={s.step_index} value={s.step_id || ''}>
                    第 {s.step_index} 屏
                  </option>
                ))}
              </select>
            </label>
            <button disabled={busy} onClick={() => void copyB().catch((e) => setError(String(e)))}>
              复制为 B
            </button>
            <button
              onClick={() => {
                restore(result.snapshot.request)
                setOffline(!!result.demo)
                setParent(result.id)
                document.getElementById('frameA0')?.focus()
              }}
            >
              校正证据并重测
            </button>
            {parent === result.id && (
              <button
                onClick={async () => {
                  try {
                    if (hasInvalidScenario()) return
                    show(
                      await post<Report>(
                        'replay/' + result.id,
                        Object.fromEntries(
                          steps.filter((s) => s.step_id).map((s) => [s.step_id, s.scenario ?? null]),
                        ),
                      ),
                    )
                  } catch (e) {
                    setError(String(e))
                  }
                }}
              >
                仅重算账本
              </button>
            )}
          </div>
        )}
        {result && <JourneyReport key={result.id} result={result} />}
      </div>
    </div>
  )
}
