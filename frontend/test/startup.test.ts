import { ApiError } from '../src/httpClient'
import { runStartup } from '../src/startup'

type Status = { mode: string }
type Tab = { id: number }

const status: Status = { mode: 'graph' }
const tabs: Tab[] = [{ id: 1 }, { id: 2 }, { id: 3 }]
const backendDown = new ApiError('動いていない', 503, 'backendDown')
const otherError = new ApiError('サーバーのエラー', 500, 'http')

/** 応答が返る順をテストから決められるように、あとから成功・失敗させる読み込み。 */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((onResolve, onReject) => {
    resolve = onResolve
    reject = onReject
  })
  return { promise, resolve, reject }
}

/** 返った応答の処理が終わるまで待つ。 */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

function start(storedTabId: number | null = null) {
  const statusLoad = deferred<Status>()
  const tabsLoad = deferred<Tab[]>()
  const events = {
    onStatus: vi.fn(),
    onTabs: vi.fn(),
    onBackendDown: vi.fn(),
    onStatusError: vi.fn(),
    onTabsError: vi.fn(),
    startFetch: vi.fn(),
  }
  void runStartup(
    { loadStatus: () => statusLoad.promise, loadTabs: () => tabsLoad.promise, storedTabId },
    events,
  )
  return { statusLoad, tabsLoad, events }
}

describe('runStartup', () => {
  // テストケース: 状態の応答がまだ返らないうちに、タブが読めた
  // 期待値: 状態を待たずに、タブの選択と自動取得に進む
  it('selects a tab and starts fetching without waiting for the status', async () => {
    const { tabsLoad, events } = start(2)
    tabsLoad.resolve(tabs)
    await settle()
    expect(events.onTabs).toHaveBeenCalledExactlyOnceWith(tabs, 2)
    expect(events.startFetch).toHaveBeenCalledTimes(1)
    expect(events.onStatus).not.toHaveBeenCalled()
  })

  // テストケース: 前回のタブが記憶にない、もう無い、タブが 1 つも無い
  // 期待値: 先頭のタブを選ぶ。タブが無ければ何も選ばない
  it.each([
    { storedTabId: null, loaded: tabs, expected: 1 },
    { storedTabId: 99, loaded: tabs, expected: 1 },
    { storedTabId: 2, loaded: [], expected: null },
  ])(
    'falls back to the first tab (stored: $storedTabId, expected: $expected)',
    async ({ storedTabId, loaded, expected }) => {
      const { tabsLoad, events } = start(storedTabId)
      tabsLoad.resolve(loaded)
      await settle()
      expect(events.onTabs).toHaveBeenCalledExactlyOnceWith(loaded, expected)
    },
  )

  // テストケース: タブの応答がまだ返らないうちに、状態が読めた
  // 期待値: タブを待たずに状態が反映され、自動取得はまだ始まらない
  it('reports the status without waiting for the tabs', async () => {
    const { statusLoad, events } = start()
    statusLoad.resolve(status)
    await settle()
    expect(events.onStatus).toHaveBeenCalledExactlyOnceWith(status)
    expect(events.onTabs).not.toHaveBeenCalled()
    expect(events.startFetch).not.toHaveBeenCalled()
  })

  // テストケース: 状態だけが「バックエンドが動いていない」で失敗する
  // 期待値: 動いていないと 1 回だけ知らせ、ほかのエラーは知らせない
  it('reports backend down when only the status says so', async () => {
    const { statusLoad, tabsLoad, events } = start()
    tabsLoad.resolve(tabs)
    await settle()
    statusLoad.reject(backendDown)
    await settle()
    expect(events.onBackendDown).toHaveBeenCalledTimes(1)
    expect(events.onStatusError).not.toHaveBeenCalled()
  })

  // テストケース: 状態だけがほかの理由で失敗し、そのあとタブが読める
  // 期待値: 状態の失敗を知らせ、タブの選択と自動取得には進む
  it('keeps going when the status fails for another reason', async () => {
    const { statusLoad, tabsLoad, events } = start()
    statusLoad.reject(otherError)
    await settle()
    expect(events.onStatusError).toHaveBeenCalledExactlyOnceWith(otherError)
    tabsLoad.resolve(tabs)
    await settle()
    expect(events.onTabs).toHaveBeenCalledExactlyOnceWith(tabs, 1)
    expect(events.startFetch).toHaveBeenCalledTimes(1)
    expect(events.onBackendDown).not.toHaveBeenCalled()
  })

  // テストケース: タブだけが「バックエンドが動いていない」で失敗する
  // 期待値: 動いていないと 1 回だけ知らせ、自動取得を始めない
  it('does not start fetching when the tabs say the backend is down', async () => {
    const { statusLoad, tabsLoad, events } = start()
    statusLoad.resolve(status)
    tabsLoad.reject(backendDown)
    await settle()
    expect(events.onBackendDown).toHaveBeenCalledTimes(1)
    expect(events.onTabsError).not.toHaveBeenCalled()
    expect(events.startFetch).not.toHaveBeenCalled()
  })

  // テストケース: タブだけがほかの理由で失敗する
  // 期待値: タブの失敗を知らせ、自動取得は今までどおり始める
  it('reports a tabs failure and still starts fetching', async () => {
    const { statusLoad, tabsLoad, events } = start()
    statusLoad.resolve(status)
    tabsLoad.reject(otherError)
    await settle()
    expect(events.onTabsError).toHaveBeenCalledExactlyOnceWith(otherError)
    expect(events.startFetch).toHaveBeenCalledTimes(1)
    expect(events.onBackendDown).not.toHaveBeenCalled()
  })

  // テストケース: 片方が「バックエンドが動いていない」で失敗したあとに、もう片方が同じ失敗・ほかの失敗・成功で返る
  // 期待値: 動いていないと 1 回だけ知らせ、自動取得もほかの知らせも起こさない
  it.each([
    { first: 'status', rest: 'down' },
    { first: 'status', rest: 'error' },
    { first: 'status', rest: 'success' },
    { first: 'tabs', rest: 'down' },
    { first: 'tabs', rest: 'error' },
    { first: 'tabs', rest: 'success' },
  ])('reports only backend down ($first is down, then $rest)', async ({ first, rest }) => {
    const { statusLoad, tabsLoad, events } = start()
    const [downLoad, restLoad] =
      first === 'status' ? [statusLoad, tabsLoad] : [tabsLoad, statusLoad]
    downLoad.reject(backendDown)
    await settle()
    if (rest === 'success') {
      statusLoad.resolve(status)
      tabsLoad.resolve(tabs)
    } else {
      restLoad.reject(rest === 'down' ? backendDown : otherError)
    }
    await settle()
    const { onBackendDown, ...others } = events
    expect(onBackendDown).toHaveBeenCalledTimes(1)
    for (const event of Object.values(others)) {
      expect(event).not.toHaveBeenCalled()
    }
  })
})
