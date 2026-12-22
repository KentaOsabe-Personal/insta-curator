import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  createAccount,
  fetchAccountPosts,
  fetchAllAccounts,
  listAccounts,
  lookupAccount,
  updateAccount,
} from './accountsApi'
import type { Account } from './accountsDto'
import AccountsPanel from './AccountsPanel'
import { extractUntilDone, hasPendingExtraction, withExtraction } from './extractions'
import { runExtractions } from './extractionsApi'
import { describeFetchState, fetchReducer, initialFetchState } from './fetchState'
import type { FetchTrigger } from './fetchState'
import { BACKEND_DOWN_MESSAGE, isAbortError } from './httpClient'
import { markTabSeen } from './newPosts'
import PostFeed from './PostFeed'
import { listPosts } from './postsApi'
import type { Post } from './postsDto'
import { deleteSaved, savePost } from './savedApi'
import SavedPage from './SavedPage'
import { toSavedMark } from './savedPosts'
import { pickInitialTabId, runStartup } from './startup'
import { describeTokenWarning, getStatus } from './statusApi'
import type { AppStatus } from './statusApi'
import type { StoryFetchTarget } from './storiesApi'
import TabBar from './TabBar'
import { orderTabs } from './tabOrder'
import {
  createTab,
  deleteTab,
  listTabs,
  removeAccountFromTab,
  renameTab,
  reorderTabs,
} from './tabsApi'
import type { Tab } from './tabsDto'
import ThemeSelect from './ThemeSelect'
import { useStories } from './useStories'

const SELECTED_TAB_STORAGE_KEY = 'insta-curator:selectedTabId'
// 一覧の API が 1 回に返す最大件数。抽出結果を読み込み直すときは、表示中の件数分（この上限まで）を読む。
const MAX_POSTS_PER_REQUEST = 200

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '予期しないエラーが発生しました。'
}

function loadStoredTabId(): number | null {
  try {
    const stored = Number(window.localStorage.getItem(SELECTED_TAB_STORAGE_KEY))
    return Number.isInteger(stored) && stored > 0 ? stored : null
  } catch {
    return null
  }
}

function storeTabId(tabId: number): void {
  try {
    window.localStorage.setItem(SELECTED_TAB_STORAGE_KEY, String(tabId))
  } catch {
    // 保存できなくても、次回は先頭のタブを開くだけなので無視する。
  }
}

export default function App() {
  const [status, setStatus] = useState<AppStatus | null>(null)
  // 起動時にバックエンドが動いていないと分かったか。分かったら、本体の代わりに一文だけを出す。
  const [backendDown, setBackendDown] = useState(false)
  const [tabs, setTabs] = useState<Tab[]>([])
  // 開くタブが決まらないまま、タブの読み込みに失敗したときのエラー。投稿の一覧の代わりに出す。
  const [tabsError, setTabsError] = useState('')
  const [selectedTabId, setSelectedTabId] = useState<number | null>(null)
  // 保存一覧を開いているか。記憶せず、次に開いたときは前回のタブの投稿一覧を開く。
  const [savedOpen, setSavedOpen] = useState(false)
  const [accounts, setAccounts] = useState<Account[]>([])
  const [accountsError, setAccountsError] = useState('')
  // アカウントを一度でも読み込めたか。あとから届いた状態の読み込みの失敗を、出すかどうかの判断に使う。
  const accountsLoadedRef = useRef(false)
  const [posts, setPosts] = useState<Post[]>([])
  const [postsLoading, setPostsLoading] = useState(true)
  const [postsError, setPostsError] = useState('')
  const [postsVersion, setPostsVersion] = useState(0)
  // キャプションの検索語と、続きを読み込むためのカーソル
  const [query, setQuery] = useState('')
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)
  // 一覧の条件（タブ・アカウント・検索語）が変わるたびに増やし、古い「もっと見る」の結果を捨てる。
  const feedGenerationRef = useRef(0)
  const [selectedAccountId, setSelectedAccountId] = useState<number | null>(null)
  // 表示中のタブを前回開いた時刻。これより後の投稿を新着として表示する。
  const [newSince, setNewSince] = useState<string | null>(null)
  const [fetchState, dispatchFetch] = useReducer(fetchReducer, initialFetchState)
  const fetchRunningRef = useRef(false)
  // 抽出の API を繰り返し呼んでいる間は true。取得が続いても、繰り返しを二重に始めない。
  const extractingRef = useRef(false)
  // 抽出が進むたびに増やし、表示中のカードの抽出結果を読み込み直す。
  const [extractionVersion, setExtractionVersion] = useState(0)
  const handledExtractionVersionRef = useRef(0)
  // 抽出結果を読み込み直すときに、表示中の投稿を参照する（effect の依存に入れず、一覧の読み込みと分ける）。
  const postsRef = useRef<Post[]>([])
  const startedRef = useRef(false)
  const { storyAccounts, seenStories, markStorySeen, refreshStories } = useStories(
    selectedTabId,
    postsVersion,
  )
  // 非同期処理の完了時点で表示中のタブを参照するため、state とは別に保持する。
  const selectedTabRef = useRef<number | null>(null)

  /** タブを読み込み直す。読み込めたらタブを、失敗したらエラーを出して null を返す。 */
  const reloadTabs = useCallback(async () => {
    try {
      const loaded = await listTabs()
      setTabs(loaded)
      setTabsError('')
      return loaded
    } catch (error) {
      // アカウントの欄はタブを選んでいるときだけ出るので、選ぶ前のエラーは別に出す。
      if (selectedTabRef.current === null) {
        setTabsError(errorMessage(error))
      } else {
        setAccountsError(errorMessage(error))
      }
      return null
    }
  }, [])

  const reloadAccounts = useCallback(async () => {
    const tabId = selectedTabRef.current
    if (tabId === null) {
      return
    }
    try {
      const loaded = await listAccounts(tabId)
      // 読み込み中に別のタブへ切り替えた場合は、古いタブの結果を捨てる。
      if (selectedTabRef.current === tabId) {
        accountsLoadedRef.current = true
        setAccounts(loaded)
        setAccountsError('')
      }
    } catch (error) {
      if (selectedTabRef.current === tabId) {
        setAccountsError(errorMessage(error))
      }
    }
  }, [])

  /** 表示するタブを切り替える。保存一覧を開いていれば、開いたままにする。 */
  const switchTab = useCallback((tabId: number) => {
    if (selectedTabRef.current === tabId) {
      return
    }
    selectedTabRef.current = tabId
    storeTabId(tabId)
    setNewSince(markTabSeen(tabId))
    setSelectedTabId(tabId)
    setSelectedAccountId(null)
    setAccounts([])
    setPosts([])
    setQuery('')
    setNextCursor(null)
  }, [])

  /** タブの投稿一覧を開く。保存一覧を開いていれば、選択済みのタブでも閉じて戻る。 */
  const selectTab = useCallback(
    (tabId: number) => {
      setSavedOpen(false)
      switchTab(tabId)
    },
    [switchTab],
  )

  // 未抽出の投稿の抽出を、残りが 0 になるか 1 回で 1 件も進まなくなるまで繰り返す。
  const runExtraction = useCallback(async () => {
    if (extractingRef.current) {
      return
    }
    extractingRef.current = true
    try {
      await extractUntilDone(runExtractions, (result) => {
        if (result.extracted > 0) {
          setExtractionVersion((version) => version + 1)
        }
      })
    } catch {
      // 抽出は一覧の表示を補うものなので、失敗しても画面には出さない。次の取得のあとに再開する。
    } finally {
      extractingRef.current = false
    }
  }, [])

  const runFetch = useCallback(
    async (trigger: FetchTrigger, target: StoryFetchTarget = {}) => {
      if (fetchRunningRef.current) {
        return
      }
      fetchRunningRef.current = true
      dispatchFetch({ type: 'start', trigger, accountId: target.accountId })
      try {
        const results =
          target.accountId === undefined
            ? await fetchAllAccounts(trigger === 'manual', target.tabId)
            : await fetchAccountPosts(target.accountId)
        dispatchFetch({ type: 'succeed', results })
      } catch (error) {
        dispatchFetch({ type: 'fail', message: errorMessage(error) })
      } finally {
        fetchRunningRef.current = false
        await reloadAccounts()
        setPostsVersion((version) => version + 1)
        // 取得の完了を待たせないよう、抽出とストーリーの取得は、投稿の取得のあとに裏で進める。
        void runExtraction()
        refreshStories(target)
      }
    },
    [reloadAccounts, runExtraction, refreshStories],
  )

  // 起動時: 状態とタブを同時に読み込み、全タブの自動取得（最近取得済みはスキップ）を1回だけ行う。
  useEffect(() => {
    if (startedRef.current) {
      return
    }
    startedRef.current = true
    void runStartup(
      { loadStatus: getStatus, loadTabs: listTabs, storedTabId: loadStoredTabId() },
      {
        onStatus: setStatus,
        onStatusError: (error) => {
          // アカウントを読み込めているなら、使うのに支障はないので出さない。
          // 先に出ているアカウントのエラーも、状態の失敗では上書きしない。
          if (!accountsLoadedRef.current) {
            setAccountsError((current) => current || errorMessage(error))
          }
        },
        onTabs: (loadedTabs, initialTabId) => {
          setTabs(loadedTabs)
          if (initialTabId !== null) {
            selectTab(initialTabId)
          }
        },
        onTabsError: (error) => setTabsError(errorMessage(error)),
        onBackendDown: () => setBackendDown(true),
        startFetch: () => {
          void (async () => {
            await runFetch('startup')
            const reloaded = await reloadTabs()
            // 最初の読み込みに失敗していたら、ここで読めたタブを開く。待つ間に開いた保存一覧は閉じない。
            if (reloaded !== null && selectedTabRef.current === null) {
              const tabId = pickInitialTabId(reloaded, loadStoredTabId())
              if (tabId !== null) {
                switchTab(tabId)
              }
            }
          })()
        },
      },
    )
  }, [reloadTabs, runFetch, selectTab, switchTab])

  useEffect(() => {
    void reloadAccounts()
  }, [selectedTabId, reloadAccounts])

  useEffect(() => {
    // 保存一覧を開いている間は読み込まず、戻ったときに読み込み直す（保存一覧での解除などを反映する）。
    if (selectedTabId === null || savedOpen) {
      return
    }
    const controller = new AbortController()
    feedGenerationRef.current += 1
    setPostsLoading(true)
    setLoadingMore(false)
    listPosts({ tabId: selectedTabId, accountId: selectedAccountId, query }, controller.signal)
      .then((page) => {
        setPosts(page.posts)
        setNextCursor(page.nextCursor)
        setPostsError('')
      })
      .catch((error: unknown) => {
        if (!isAbortError(error)) {
          setPostsError(errorMessage(error))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setPostsLoading(false)
        }
      })
    return () => controller.abort()
  }, [selectedTabId, selectedAccountId, query, postsVersion, savedOpen])

  useEffect(() => {
    postsRef.current = posts
  }, [posts])

  // 抽出が進んだら、表示中のカードの抽出結果だけを読み込み直す。一覧の並びと「もっと見る」の続きは保つ。
  useEffect(() => {
    if (extractionVersion === handledExtractionVersionRef.current) {
      return
    }
    handledExtractionVersionRef.current = extractionVersion
    const shown = postsRef.current
    if (selectedTabId === null || savedOpen || !hasPendingExtraction(shown)) {
      return
    }
    const generation = feedGenerationRef.current
    const controller = new AbortController()
    listPosts(
      {
        tabId: selectedTabId,
        accountId: selectedAccountId,
        query,
        limit: Math.min(Math.max(shown.length, 1), MAX_POSTS_PER_REQUEST),
      },
      controller.signal,
    )
      .then((page) => {
        // 読み込みの間に一覧の条件が変わっていたら、古い条件の結果は使わない。
        if (feedGenerationRef.current !== generation) {
          return
        }
        const fresh = new Map(page.posts.map((post) => [post.mediaId, post.extraction]))
        setPosts((current) => current.map((post) => withExtraction(post, fresh)))
      })
      .catch(() => {
        // 読み込み直せなくても、次に抽出が進んだときにまた読み込む。
      })
    return () => controller.abort()
  }, [extractionVersion, selectedTabId, selectedAccountId, query, savedOpen])

  const loadMorePosts = async () => {
    if (selectedTabId === null || nextCursor === null || loadingMore) {
      return
    }
    const generation = feedGenerationRef.current
    setLoadingMore(true)
    try {
      const page = await listPosts({
        tabId: selectedTabId,
        accountId: selectedAccountId,
        query,
        before: nextCursor,
      })
      if (feedGenerationRef.current === generation) {
        setPosts((current) => [...current, ...page.posts])
        setNextCursor(page.nextCursor)
        setPostsError('')
      }
    } catch (error) {
      if (feedGenerationRef.current === generation) {
        setPostsError(errorMessage(error))
      }
    } finally {
      if (feedGenerationRef.current === generation) {
        setLoadingMore(false)
      }
    }
  }

  const searchPosts = (value: string) => {
    setQuery(value.trim())
  }

  const searchHashtag = (hashtag: string) => {
    searchPosts(hashtag)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const setPostSaved = (postId: number, saved: Post['saved']) => {
    // 一覧全体は読み込み直さず、そのカードの印だけを変える。
    setPosts((current) => current.map((post) => (post.id === postId ? { ...post, saved } : post)))
  }

  const handleSave = async (post: Post) => {
    if (selectedTabId === null) {
      return
    }
    const saved = await savePost(post.id, selectedTabId)
    setPostSaved(post.id, toSavedMark(saved))
  }

  const handleUnsave = async (post: Post) => {
    if (post.saved === null) {
      return
    }
    await deleteSaved(post.saved.id)
    setPostSaved(post.id, null)
  }

  const handleLookup = async (username: string) => {
    if (selectedTabId === null) {
      throw new Error('タブを選択してください。')
    }
    return lookupAccount(username, selectedTabId)
  }

  const handleCreate = async (username: string, memo: string) => {
    if (selectedTabId === null) {
      return
    }
    const account = await createAccount(username, memo, selectedTabId)
    await Promise.all([reloadAccounts(), reloadTabs()])
    if (account.lastFetchedAt === null) {
      // 取得の進み具合はステータス欄に出るため、確認ダイアログは取得の完了を待たずに閉じる。
      void runFetch('account', { accountId: account.id })
    } else {
      // 他のタブで取得済みのアカウントは、手動取得せず取得済みの投稿を表示する（API 上限の節約）。
      setPostsVersion((version) => version + 1)
    }
  }

  const handleToggleActive = async (account: Account) => {
    try {
      await updateAccount(account.id, { isActive: !account.isActive })
      await reloadAccounts()
      setPostsVersion((version) => version + 1)
    } catch (error) {
      setAccountsError(errorMessage(error))
    }
  }

  const handleUpdateMemo = async (account: Account, memo: string) => {
    await updateAccount(account.id, { memo })
    await reloadAccounts()
  }

  const handleRemove = async (account: Account) => {
    if (selectedTabId === null) {
      return
    }
    await removeAccountFromTab(selectedTabId, account.id)
    if (selectedAccountId === account.id) {
      setSelectedAccountId(null)
    }
    await Promise.all([reloadAccounts(), reloadTabs()])
    setPostsVersion((version) => version + 1)
  }

  const handleCreateTab = async (name: string) => {
    const created = await createTab(name)
    await reloadTabs()
    selectTab(created.id)
  }

  const handleRenameTab = async (tab: Tab, name: string) => {
    await renameTab(tab.id, name)
    await reloadTabs()
  }

  const handleReorderTabs = async (tabIds: number[]) => {
    // 応答を待たずに並べ替えて見せる。失敗したら、サーバーの並びに戻してから知らせる。
    setTabs((current) => orderTabs(current, tabIds))
    try {
      await reorderTabs(tabIds)
    } catch (error) {
      await reloadTabs()
      throw error
    }
  }

  const handleDeleteTab = async (tab: Tab) => {
    await deleteTab(tab.id)
    const remaining = await listTabs()
    setTabs(remaining)
    // メニューからは表示中でないタブも削除できる。表示中のタブを消したときだけ、先頭のタブへ移る。
    if (selectedTabRef.current !== tab.id) {
      return
    }
    const next = remaining[0]
    if (next) {
      selectTab(next.id)
    }
  }

  if (backendDown) {
    return (
      <div className="min-h-screen">
        <AppHeader />
        <main className="mx-auto max-w-6xl px-4 py-6">
          <p role="alert" className="text-sm text-muted">
            {BACKEND_DOWN_MESSAGE}
          </p>
        </main>
      </div>
    )
  }

  const selectedTab = tabs.find((tab) => tab.id === selectedTabId) ?? null

  const fetching = fetchState.phase === 'running'
  const tokenWarning = describeTokenWarning(status?.token ?? null)
  const fetchMessage = describeFetchState(fetchState)
  const fetchErrors = fetchState.phase === 'done' ? fetchState.summary.errors : []
  const fetchStatus = (
    <>
      <div role="status" aria-live="polite" className="min-h-5 text-sm text-muted">
        {fetchMessage}
      </div>
      {fetchErrors.length > 0 && (
        <ul role="alert" className="space-y-1 rounded-lg bg-danger-soft p-3 text-sm text-danger">
          {fetchErrors.map((item) => (
            <li key={item.username} className="wrap-anywhere">
              {item.error.includes(`@${item.username}`)
                ? item.error
                : `@${item.username}: ${item.error}`}
            </li>
          ))}
        </ul>
      )}
    </>
  )

  return (
    <div className="min-h-screen pb-[calc(3rem+env(safe-area-inset-bottom))] md:pb-0">
      <AppHeader>
        <button
          type="button"
          onClick={() => void runFetch('manual', { tabId: selectedTabId ?? undefined })}
          disabled={fetching || selectedTabId === null}
          title="表示中のタブのアカウントを取得します"
          className="min-w-0 rounded-full bg-accent px-4 py-2 text-sm font-semibold wrap-anywhere text-on-fill hover:bg-accent-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-60"
        >
          {fetching ? '取得中…' : selectedTab ? `「${selectedTab.name}」を更新` : 'すべて更新'}
        </button>
      </AppHeader>

      <TabBar
        tabs={tabs}
        selectedTabId={selectedTabId}
        savedOpen={savedOpen}
        // 下までスクロールしてから切り替えても、新しい一覧は先頭から見せる。
        onSelect={(tabId) => {
          selectTab(tabId)
          window.scrollTo({ top: 0 })
        }}
        onOpenSaved={() => {
          setSavedOpen(true)
          window.scrollTo({ top: 0 })
        }}
        onCreate={handleCreateTab}
        onRename={handleRenameTab}
        onDelete={handleDeleteTab}
        onReorder={handleReorderTabs}
      />

      {status?.mode === 'fake' && (
        <div className="border-b border-line bg-accent-soft">
          <p className="mx-auto max-w-6xl px-4 py-2 text-sm">
            <strong>デモモード:</strong> IG_USER_ID / IG_ACCESS_TOKEN
            が未設定のため、ダミーの投稿を表示しています。
          </p>
        </div>
      )}

      {tokenWarning && (
        <div role="alert" className="border-b border-line bg-danger-soft">
          <p className="mx-auto max-w-6xl px-4 py-2 text-sm text-danger">{tokenWarning}</p>
        </div>
      )}

      <main className="mx-auto grid max-w-6xl grid-cols-1 gap-6 px-4 py-6 md:grid-cols-[320px_minmax(0,1fr)]">
        {savedOpen ? (
          <SavedPage
            tabs={tabs}
            sidebarHeader={fetchStatus}
            extractionVersion={extractionVersion}
          />
        ) : (
          <>
            {/* PC ではサイドバーを画面の高さに収め、投稿とは別にスクロールできるようにする（下端に 1rem の余白）。 */}
            <div className="space-y-3 md:sticky md:top-15 md:max-h-[calc(100dvh-4.75rem)] md:self-start md:overflow-y-auto">
              {fetchStatus}
              {selectedTab && (
                <AccountsPanel
                  tab={selectedTab}
                  tabs={tabs}
                  accounts={accounts}
                  error={accountsError}
                  selectedAccountId={selectedAccountId}
                  fetchingAccountId={fetchState.phase === 'running' ? fetchState.accountId : null}
                  fetching={fetching}
                  onSelect={setSelectedAccountId}
                  onLookup={handleLookup}
                  onCreate={handleCreate}
                  onToggleActive={handleToggleActive}
                  onUpdateMemo={handleUpdateMemo}
                  onRemove={handleRemove}
                  onFetch={(account) => void runFetch('account', { accountId: account.id })}
                />
              )}
            </div>

            {selectedTab === null && tabsError ? (
              <p
                role="alert"
                className="self-start rounded-md bg-danger-soft p-3 text-sm wrap-anywhere text-danger"
              >
                タブを読み込めませんでした: {tabsError}
              </p>
            ) : (
              <PostFeed
                posts={posts}
                accounts={accounts}
                storyAccounts={storyAccounts}
                seenStories={seenStories}
                selectedAccountId={selectedAccountId}
                newSince={newSince}
                loading={postsLoading}
                error={postsError}
                query={query}
                hasMore={nextCursor !== null}
                loadingMore={loadingMore}
                onSelectAccount={setSelectedAccountId}
                onSearch={searchPosts}
                onSearchHashtag={searchHashtag}
                onLoadMore={() => void loadMorePosts()}
                onSave={handleSave}
                onUnsave={handleUnsave}
                onStorySeen={markStorySeen}
              />
            )}
          </>
        )}
      </main>
    </div>
  )
}

/** 画面の上のヘッダー。`children` は表示テーマの左に並べる操作（バックエンドが動いていないときは無い）。 */
function AppHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="border-b border-line bg-panel">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div>
          <h1 className="text-xl font-bold">📌 insta-curator</h1>
          <p className="text-sm text-muted">選んだアカウントの投稿だけをまとめて見る</p>
        </div>
        {/* 長いタブ名の更新ボタンは中で折り返し、スマホの幅でも横にはみ出さないようにする。 */}
        <div className="flex max-w-full items-center gap-2">
          {children}
          <ThemeSelect />
        </div>
      </div>
    </header>
  )
}
