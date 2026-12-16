import { useEffect, useRef, useState } from 'react'

const paths = {
  creator: 'M3 4h18v16H3z M10 8l6 4-6 4z',
  review: 'M3 3h7v9H3z M14 3h7v5h-7z M3 16h7v5H3z M14 12h7v9h-7z',
  ab: 'M4 4h16v16H4z M12 4v16 M7 12h2 M15 12h2',
  shelf: 'M3 10v10h18V10 M2 10l3-6h14l3 6c0 4-5 4-5 0 0 4-5 4-5 0 0 4-5 4-5 0 0 4-5 4-5 0 M9 20v-5h6v5',
  compliance: 'M12 2l9 4v6c-1 5-5 8-9 10-4-2-8-5-9-10V6z M8 12l3 3 5-6',
  concept: 'M4 3h9l9 9-10 10-9-9V3z M8 8h.1',
  journey: 'M5 7a2 2 0 1 0 0-4 2 2 0 1 0 0 4 M7 5h9a3.5 3.5 0 0 1 0 7H8a3.5 3.5 0 0 0 0 7h9 M17 16l3 3-3 3',
  history: 'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
  data: 'M20 6a8 3 0 1 1-16 0 8 3 0 1 1 16 0 M4 6v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0',
  research: 'M3 4h6l3 2 3-2h6v15h-6l-3 2-3-2H3z M12 6v15',
  settings: 'M4 7h9m4 0h3M4 17h3m4 0h9M17 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  upload: 'M12 15V3m-5 5 5-5 5 5M4 14v6h16v-6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  menu: 'M3 5h18M3 12h18M3 19h18',
  close: 'M6 6l12 12M18 6 6 18',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l4 2',
  arrow: 'M9 5l7 7-7 7',
  check: 'M5 12l4 4 10-10',
  layers: 'M2 7l10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
}
export function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={paths[name]} />
    </svg>
  )
}
const sections = [
  ['工作空间', ['review', 'creator', 'history']],
  ['营销实验', ['ab', 'shelf', 'compliance', 'concept', 'journey']],
  ['数据与研究', ['data', 'research']],
] as const
export const labels = {
  review: '方案决策台',
  creator: '内容运营',
  history: '历史记录',
  ab: '文案与海报 A/B',
  shelf: '竞品货架',
  compliance: '促销承诺核查',
  concept: '新品与定价',
  journey: '购买链路 · 逐屏盲测',
  data: '真实数据校准',
  research: '实验与基准',
}
export type Page = keyof typeof labels
export function Navigation({
  page,
  go,
  model,
  settings,
}: {
  page: Page
  go: (key: Page) => void
  model: string
  settings: () => void
}) {
  const [open, setOpen] = useState(false)
  const toggle = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    function close(e: KeyboardEvent) {
      if (e.key === 'Escape' && open) {
        setOpen(false)
        toggle.current?.focus()
      }
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [open])
  return (
    <>
      {open && <button aria-label="关闭导航" className="nav-shade" onClick={() => setOpen(false)} />}
      <aside className={'ti-nav' + (open ? ' visible' : '')}>
        <div className="ti-brand">
          <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden>
            <rect width="32" height="32" rx="9" fill="#5946ef" />
            <path fill="#fff" d="M6 8h21l-3 5h-6l-6 12H6l6-12H3z" />
            <path fill="#c7bfff" d="M20 15h5l-5 10h-5z" />
          </svg>
          TrueIntent
        </div>
        <nav aria-label="主工作区">
          {sections.map(([section, items]) => (
            <div key={section}>
              <small>{section}</small>
              {items.map((key) => (
                <button
                  key={key}
                  aria-current={key === page ? 'page' : undefined}
                  onClick={() => {
                    go(key)
                    setOpen(false)
                  }}
                >
                  <Icon name={key} />
                  {labels[key]}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <button
          className="ti-settings"
          onClick={() => {
            setOpen(false)
            settings()
          }}
        >
          <Icon name="settings" />
          模型设置
        </button>
      </aside>
      <header className="ti-bar">
        <button
          className="ti-menu"
          ref={toggle}
          aria-label="打开导航"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <Icon name="menu" />
        </button>
        <span>{sections.find(([, items]) => items.some((k) => k === page))?.[0]}</span>
        <Icon name="arrow" />
        <strong>{labels[page]}</strong>
        <button className="ti-model" onClick={settings}>
          <i className={model ? 'configured' : ''} />
          {model || '配置模型连接'}
          <Icon name="settings" />
        </button>
      </header>
    </>
  )
}
