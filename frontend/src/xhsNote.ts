import catalog from '../../backend/trueintent/xhs_goals.json'
export const {goals,entries}=catalog
export type Goal=keyof typeof goals
export type Entry=keyof typeof entries
export type Page={text:string,file?:File,info?:Cover}
export type Decision={objective:Goal,entry:Entry,label:string,entry_label:string,metric:string,guard:string,entry_check:string,
  state:'keep'|'general'|'verify'|'need_evidence'|'edit',first:string,source:string,location:string,keep:string,reader:string,
  suggested:{objective:Goal,entry:Entry,reason:string},concern:string,concern_found:boolean}
export type PageCheck={number:number,action:string,reason:string,evidence:string}
export const areas={title:'标题',cover:'封面',opening:'开头',body:'正文'}
export const categories:Record<string,string>={promise:'承诺依据',condition:'适用条件',substance:'实用细节',hype:'夸大表述',opening:'信息顺序',search:'搜索匹配',layout:'信息层次',audience:'读者场景',action:'互动引导',image:'图片可读性',pages:'内页检查'}
export type Note={title:string,cover_text:string,body:string,audience:string,goal:Goal,keywords:string,guard:Goal|'',entry:Entry,intent:string,concern:string,query:string}
export type Finding={code:string,area:keyof typeof areas,category:string,severity:'risk'|'tip',evidence:string,advice:string,location?:string}
export type Cover={width:number,height:number,sha256:string,ocr_status:string,ocr_text:string,ocr_reason:string|null,
  lines:{text:string,thumbnail_height_px:number,contrast:number|null,confidence:number}[],findings:Omit<Finding,'area'|'category'>[]}
export type Report={decision:Decision,protected:string[],pages:PageCheck[],findings:Finding[],opening:string,useful:string[],audience_signals:string[],list_size:number,
  terms:{term:string,pages:number[],places:(keyof typeof areas)[]}[],claims:{field:keyof typeof areas,claim:string,status:string,quote:string,location?:string}[],
  drafts:{outline:string,cover_plan:string,titles:string[],cover:string,lead:string,closing:string}}
export type Reading={model:string,expectation:string,hesitation:string,verdict:'met'|'partial'|'unmet'|'unknown',quote:string,reason:string,
  title:string,cover_text:string,opening:string}
export type Snapshot={note:Note,data:Report,image:Cover|null,file:File|null,pages:Page[],assetHashes:string[]}
export const empty:Note={title:'',cover_text:'',body:'',audience:'',goal:'general',keywords:'',guard:'',entry:'unknown',intent:'',concern:'',query:''}
export const example:Note={...empty,entry:'feed',
  title:'租房空调怎么选？闭眼入这3款',
  cover_text:'全员到手\n1999 元',
  audience:'第一次租房的上班族',keywords:'租房空调，安装费',goal:'save',
  body:'第一次租房买空调，我把两台机器的报价放在一起，才发现安装费差了不少。\n\n① 先量卧室面积，再看外机位。我的卧室朝西，下午晒得久。\n② 核对安装费。A 款只含标准安装，加长管另计。B 款的报价包含加长管。\n③ 确认领券资格。仅限会员领券后 A 款才是 1999 元，普通价 2299 元。B 款是 2199 元。\n\n#租房空调 #安装费'
}
export const tech:Note={...empty,goal:'save',entry:'search',query:'千问4重复操作怎么排查',keywords:'千问4，历史思考',audience:'本地运行千问4的开发者',
  title:'千问4越聊越笨？先查历史思考',cover_text:'又重复查文件了？',
  body:'千问 4 为什么又重复查同一张表？我用两轮对话重现了问题。\n\n先检查客户端是否保留历史思考，再核对模板。图 2 是开关位置，图 3 解释两个设置的区别。\n\n你用哪个框架，在哪一步出现重复？'}
export const techPages:Page[]=[{text:'先检查客户端有没有保留上一轮历史思考。'},{text:'保留历史与调整当前思考深度是两个设置。'}]
export const shop:Note={...empty,goal:'consult',entry:'search',query:'双人陶艺体验多少钱',audience:'比较周末活动的两个人',
  title:'陶艺体验，双人共168元',cover_text:'一起做个早餐碗',keywords:'陶艺体验',
  body:'陶艺体验每人168元，两个人一起是336元。费用含泥料与烧制。\n成品需要另约时间到店取件。可以留言询问周末还有哪些时间可以预约。'}
export function postNote(note:Note,pages:Page[]=[]){
  const {goal,entry,guard,intent,concern,query,...content}=note
  return {...content,keywords:note.keywords.split(/[,，、\n]+/).map(w=>w.trim()).filter(Boolean),brief:{version:2,objective:goal,entry,guard:guard||null,intent,concern,query:entry==='search'?query:''},pages:pages.map(p=>p.text)}
}
export async function assets(cover:Cover|null,pages:Page[]){
  if(!cover&&!pages.length)return []
  return [cover?.sha256||'',...await Promise.all(pages.map(async p=>{
    if(!crypto.subtle)throw Error('请从本机 127.0.0.1 打开工作台，才能记录内页版本')
    const bytes=new TextEncoder().encode(JSON.stringify([p.text,p.info?.sha256||'']))
    const digest=await crypto.subtle.digest('SHA-256',bytes)
    return [...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,'0')).join('')
  }))]
}
export function outcomeDraft(s:Snapshot|null){
  const {title,body,cover_text,entry,goal,audience}=s?.note||empty
  return {title,body,cover_text,entry,goal,audience,assetHashes:s?.assetHashes||[]}
}
export const imageFindings=(cover:Cover|null):Finding[]=>(cover?.findings??[]).map(f=>({...f,area:'cover',category:'image'}))
export const findings=(record:Snapshot)=>[...record.data.findings,...imageFindings(record.image)]
export const verdicts={met:'有原文支持',partial:'部分兑现',unmet:'存在落差',unknown:'依据不足'}
export const claimLabels:Record<string,string>={page:'内页出现',late:'出现较晚',early:'首段出现',missing:'缺少同单位依据',listed:'按序号核对',examples:'并列示例待核对'}
export function difference(before:Snapshot,now:Snapshot){
  const a=findings(before),b=findings(now)
  const only=(x:Finding[],y:Finding[])=>x.filter(item=>!y.some(f=>f.code===item.code))
  const lost=before.data.protected.filter(s=>![now.note.body,...now.pages.map(p=>p.text)].some(t=>t.includes(s)))
  return {lost,gone:only(a,b),added:only(b,a),kept:b.filter(item=>a.some(f=>f.code===item.code))}
}
export async function reducedImage(file:File){
  const bitmap=await createImageBitmap(file)
  try{
    const scale=Math.min(1280/Math.max(bitmap.width,bitmap.height),1)
    const canvas=document.createElement('canvas')
    canvas.width=Math.round(bitmap.width*scale)
    canvas.height=Math.round(bitmap.height*scale)
    const context=canvas.getContext('2d')
    if(!context)throw Error('当前浏览器无法压缩封面')
    context.fillStyle='#fff'
    context.fillRect(0,0,canvas.width,canvas.height)
    context.drawImage(bitmap,0,0,canvas.width,canvas.height)
    const jpg=canvas.toDataURL('image/jpeg',.82)
    if(jpg.length>1500000)throw Error('封面压缩后仍太大，请降低分辨率再试')
    return jpg
  }finally{bitmap.close()}
}
export function summary(s:Snapshot,reading:Reading|null,base:Snapshot|null){
  const {note:n,data:r,image}=s
  const lines=['小红书图文笔记 · 发布前检查','目标　'+goals[n.goal],'读者　'+(n.audience||'未指定'),'关键词　'+n.keywords,
    '',n.title,'封面大字　'+(n.cover_text||'未录入'),n.body,'','逐项建议']
  const d=r.decision
  lines.push('流量入口　'+entries[n.entry]+(n.entry==='search'?'　'+n.query:''),'读者任务　'+d.reader,'先处理　'+d.first,
    '原文依据　'+d.location+' '+d.source,'建议保留　'+d.keep,'入口检查　'+d.entry_check,'发布后观察　'+d.metric,'同时保护　'+(d.guard||'未指定'))
  for(const [i,page] of r.pages.entries())lines.push('图 '+page.number+'　'+page.action+'　'+page.reason,s.pages[i].text,s.pages[i].info?.sha256||'')
  for(const f of findings(s))lines.push([f.severity==='risk'?'优先核实':'可以优化',f.location||areas[f.area],categories[f.category],f.evidence,f.advice].join('　'))
  if(!findings(s).length)lines.push('本轮规则未提示问题，仍请核实原始素材。')
  if(image)lines.push('原图 SHA-256　'+image.sha256,'识别文字（需人工核对）　'+(image.ocr_text||'未识别'))
  for(const c of r.claims)lines.push([areas[c.field],c.claim,claimLabels[c.status],c.quote].join('　'))
  lines.push('','正文改法',r.drafts.outline,'封面构图',r.drafts.cover_plan,'','备选标题',...r.drafts.titles,'封面建议　'+r.drafts.cover,'开头素材　'+r.drafts.lead,'结尾建议　'+r.drafts.closing)
  if(base){
    const diff=difference(base,s)
    for(const fact of diff.lost)lines.push('原稿条件或事实有变化，请复核　'+fact)
    lines.push('','与原稿比较　原稿标题 '+base.note.title,'不再提示 '+diff.gone.length+' 项，保留 '+diff.kept.length+' 项，新增 '+diff.added.length+' 项')
  }
  if(reading)lines.push('','模拟读者试读　'+reading.model,reading.expectation,reading.hesitation,verdicts[reading.verdict],reading.quote,reading.reason,reading.title,reading.cover_text,reading.opening)
  return lines.concat('','结果用于编辑自查，不代表平台推荐、实际读者反馈或流量预测。').join('\r\n')
}
