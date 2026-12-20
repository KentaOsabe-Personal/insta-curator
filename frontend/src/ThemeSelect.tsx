import { useState } from 'react'
import { loadTheme, selectTheme } from './theme'
import type { Theme } from './theme'

/** ヘッダーに置く、表示テーマ（自動／ライト／ダーク）の切り替え。 */
export default function ThemeSelect() {
  const [theme, setTheme] = useState(loadTheme)

  return (
    <select
      aria-label="表示テーマ"
      title="表示テーマ"
      value={theme}
      onChange={(event) => {
        const next = event.target.value as Theme
        selectTheme(next)
        setTheme(next)
      }}
      className="shrink-0 rounded-md border border-line bg-panel px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-accent"
    >
      <option value="auto">自動</option>
      <option value="light">ライト</option>
      <option value="dark">ダーク</option>
    </select>
  )
}
