import { isBackendDownError } from './httpClient'

export type StartupInput<Status, Tab> = {
  loadStatus: () => Promise<Status>
  loadTabs: () => Promise<Tab[]>
  /** 前回開いていたタブ。記憶がなければ null。 */
  storedTabId: number | null
}

export type StartupEvents<Status, Tab> = {
  onStatus: (status: Status) => void
  onStatusError: (error: unknown) => void
  /** initialTabId は最初に開くタブ（pickInitialTabId）。 */
  onTabs: (tabs: Tab[], initialTabId: number | null) => void
  onTabsError: (error: unknown) => void
  /** バックエンドが動いていない。多くても 1 回だけ呼び、このあとはほかの知らせを出さない。 */
  onBackendDown: () => void
  /** 起動時の自動取得を始める。多くても 1 回だけ呼ぶ。 */
  startFetch: () => void
}

/** 最初に開くタブ。前回のタブがなければ先頭、タブが 1 つもなければ null。 */
export function pickInitialTabId(
  tabs: { id: number }[],
  storedTabId: number | null,
): number | null {
  return (tabs.find((tab) => tab.id === storedTabId) ?? tabs[0])?.id ?? null
}

/**
 * ページを開いたときの手順。状態とタブを同時に読み込み、どちらも相手を待たずに知らせる。
 * 状態の API は Instagram 側の応答を待つので、タブと投稿の表示をそれに待たせない。
 * 自動取得は、タブの読み込みが終わったら始める（バックエンドが動いていないときを除く）。
 */
export async function runStartup<Status, Tab extends { id: number }>(
  { loadStatus, loadTabs, storedTabId }: StartupInput<Status, Tab>,
  events: StartupEvents<Status, Tab>,
): Promise<void> {
  let backendDown = false

  /** 読み込みの結果を知らせる。先に動いていないと分かっていれば、成功も失敗も知らせない。 */
  const load = async <T>(
    request: () => Promise<T>,
    onLoaded: (value: T) => void,
    onError: (error: unknown) => void,
  ): Promise<void> => {
    let value: T
    try {
      value = await request()
    } catch (error) {
      if (backendDown) {
        return
      }
      if (isBackendDownError(error)) {
        backendDown = true
        events.onBackendDown()
      } else {
        onError(error)
      }
      return
    }
    if (!backendDown) {
      onLoaded(value)
    }
  }

  await Promise.all([
    load(loadStatus, events.onStatus, events.onStatusError),
    load(
      loadTabs,
      (tabs) => {
        events.onTabs(tabs, pickInitialTabId(tabs, storedTabId))
        events.startFetch()
      },
      (error) => {
        events.onTabsError(error)
        events.startFetch()
      },
    ),
  ])
}
