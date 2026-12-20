/** 表示テーマの選択。auto は端末の設定（ライト／ダーク）に合わせる。 */
export type Theme = 'auto' | 'light' | 'dark'

// index.html の先頭のスクリプトも、最初の描画の前に同じキー・値・属性を使う。片方を変えたら、もう片方も変える。
const STORAGE_KEY = 'insta-curator:theme'
const THEME_ATTRIBUTE = 'data-theme'

/** 保存した選択を返す。値が無い、知らない値、読めないときは auto にする。 */
export function loadTheme(): Theme {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    return stored === 'light' || stored === 'dark' ? stored : 'auto'
  } catch {
    return 'auto'
  }
}

/**
 * 選択を画面に反映し、この端末（ブラウザ）に保存する。
 * auto では属性を外すだけにする。端末の設定に合わせるのは CSS（index.css の color-scheme）が行う。
 */
export function selectTheme(theme: Theme): void {
  if (theme === 'auto') {
    document.documentElement.removeAttribute(THEME_ATTRIBUTE)
  } else {
    document.documentElement.setAttribute(THEME_ATTRIBUTE, theme)
  }
  try {
    window.localStorage.setItem(STORAGE_KEY, theme)
  } catch {
    // 保存できなくても、開いている間は選んだ配色で表示できるので無視する。
  }
}
