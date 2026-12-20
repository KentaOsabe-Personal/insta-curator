import { loadTheme, selectTheme } from '../src/theme'

describe('theme', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  // テストケース: 保存した値が無い、知らない値が入っている
  // 期待値: 「自動」になる
  it('falls back to auto when nothing valid is stored', () => {
    expect(loadTheme()).toBe('auto')
    window.localStorage.setItem('insta-curator:theme', 'sepia')
    expect(loadTheme()).toBe('auto')
  })

  // テストケース: 「ライト」「ダーク」を選ぶ
  // 期待値: html に属性が付き、次に読み込むと同じ選択になる
  it.each(['light', 'dark'] as const)('applies %s and remembers it', (theme) => {
    selectTheme(theme)
    expect(document.documentElement.getAttribute('data-theme')).toBe(theme)
    expect(window.localStorage.getItem('insta-curator:theme')).toBe(theme)
    expect(loadTheme()).toBe(theme)
  })

  // テストケース: 「ダーク」に固定したあとで「自動」に戻す
  // 期待値: 属性が外れ（端末の設定に合わせるのは CSS）、次に読み込んでも「自動」になる
  it('removes the attribute when going back to auto', () => {
    selectTheme('dark')
    selectTheme('auto')
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(loadTheme()).toBe('auto')
  })

  // テストケース: localStorage の読み書きが失敗する
  // 期待値: 例外にならず、読み込みは「自動」になり、選んだ配色は画面に反映される
  it('still applies the theme when storage is unavailable', () => {
    const fail = () => {
      throw new Error('storage unavailable')
    }
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(fail)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(fail)
    expect(loadTheme()).toBe('auto')
    expect(() => selectTheme('dark')).not.toThrow()
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
  })
})
