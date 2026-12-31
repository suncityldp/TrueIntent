import {createRoot} from 'react-dom/client'
import {useEffect,useState} from 'react'
import './style.css'
import './workspace.css'
import './creator.css'
import Xhs from './Xhs'
import {bindSidebar} from './creatorApi'
import type {ProviderConfig} from './types'
import './xhs-sidebar.css'

const host = window.parent.document
const input = (id:string) => host.getElementById(id) as HTMLInputElement
const server = new URLSearchParams(location.search).get('server') || ''
bindSidebar(server)
function config():ProviderConfig {
  return {
    base_url:input('baseUrl').value.trim(), chat_model:input('chatModel').value.trim(),
    api_key:input('apiKey').value, enable_vision:input('xhsVision').checked,
    embedding_model:'',embedding_base_url:'',embedding_api_key:'',embedding_prefix:'',
    temperature:0.7, max_concurrency:1, request_timeout_seconds:120,call_budget:null
  }
}

function Sidebar(){
  const [provider,setProvider]=useState(config)
  const [draft,setDraft]=useState<{title:string,body:string,revision:number}>()
  useEffect(()=>{
    const refresh=()=>setProvider(config())
    const inputs=['chatModel','baseUrl','apiKey','xhsVision'].map(input)
    inputs.forEach(el=>el.addEventListener('input',refresh))
    const read=(ev:Event)=>{
      const {title,body}=(ev as CustomEvent).detail
      if(typeof title!=='string'||typeof body!=='string'||title.length>180||body.length>20000)return
      const root=document.getElementById('root')!
      if(root.querySelector('.xn-input fieldset:disabled,.xn fieldset:disabled'))return
      const dirty=root.querySelector('.xn-decision,.xo,.xn-preview img') ||
        Array.from(root.querySelectorAll<HTMLInputElement>('input:not([type=checkbox]):not([type=radio]),textarea')).some(el=>el.value.trim())
      if(dirty&&!window.confirm('替换当前草稿并结束本轮对比？未保存的修改将丢失。'))return
      ev.preventDefault()
      setDraft(prev=>({title,body,revision:(prev?.revision||0)+1}))
      window.scrollTo(0,0)
    }
    document.addEventListener('xhs-read',read)
    return ()=>{
      document.removeEventListener('xhs-read',read)
      inputs.forEach(el=>el.removeEventListener('input',refresh))
    }
  },[])
  return <Xhs key={draft?.revision} provider={provider} initialDraft={draft}/>
}

createRoot(document.getElementById('root')!).render(<Sidebar/>)
