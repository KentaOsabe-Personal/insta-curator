import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { hasPendingExtraction, withExtraction } from './extractions'
import { isAbortError } from './httpClient'
import { deleteSaved, listSaved, updateSaved } from './savedApi'
import SavedCard from './SavedCard'
import SearchBox, { SearchSummary } from './SearchBox'
import { SAVED_STATUS_LABEL } from './savedDto'
import type { SavedPatch, SavedPost } from './savedDto'
import { keepsInSavedList } from './savedPosts'
import type { SavedStatusFilter } from './savedPosts'
import type { Tab } from './tabsDto'

type Props = {
  tabs: Tab[]
  /** 左の欄の先頭に出すもの（取得の進み具合など）。 */
  sidebarHeader: ReactNode
  /** 抽出が進むたびに増える。変わったら、表示中のカードの抽出結果を読み込み直す。 */
  extractionVersion: number
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '予期しないエラーが発生しました。'
}

const STATUS_FILTERS: { value: SavedStatusFilter; label: string }[] = [
  { value: 'want', label: SAVED_STATUS_LABEL.want },
  { value: 'done', label: SAVED_STATUS_LABEL.done },
  { value: 'all', label: 'すべて' },
]

/**
 * 保存一覧。開くたびに作り直し、絞り込みは「すべてのタブ」「気になる」、検索語なしから始める。
 * 左の欄（絞り込み）と右の一覧の 2 つを、親のグリッドにそのまま並べる。
 */
export default function SavedPage({ tabs, sidebarHeader, extractionVersion }: Props) {
  const [tabId, setTabId] = useState<number | null>(null)
  const [status, setStatus] = useState<SavedStatusFilter>('want')
  const [query, setQuery] = useState('')
  const [savedPosts, setSavedPosts] = useState<SavedPost[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  // 開いた時点の版は、一覧の読み込みに含まれているので読み込み直さない。
  const handledExtractionVersionRef = useRef(extractionVersion)
  const savedPostsRef = useRef<SavedPost[]>([])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    listSaved({ tabId, status, query }, controller.signal)
      .then((loaded) => {
        setSavedPosts(loaded)
        setError('')
      })
      .catch((caught: unknown) => {
        if (!isAbortError(caught)) {
          setError(errorMessage(caught))
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })
    return () => controller.abort()
  }, [tabId, status, query])

  useEffect(() => {
    savedPostsRef.current = savedPosts
  }, [savedPosts])

  // 抽出が進んだら、表示中のカードの抽出結果だけを読み込み直す（書きかけのメモなどはそのまま）。
  useEffect(() => {
    if (extractionVersion === handledExtractionVersionRef.current) {
      return
    }
    handledExtractionVersionRef.current = extractionVersion
    if (!hasPendingExtraction(savedPostsRef.current.map((saved) => saved.post))) {
      return
    }
    const controller = new AbortController()
    listSaved({ tabId, status, query }, controller.signal)
      .then((loaded) => {
        const fresh = new Map(loaded.map((saved) => [saved.post.mediaId, saved.post.extraction]))
        setSavedPosts((current) =>
          current.map((saved) => {
            const post = withExtraction(saved.post, fresh)
            return post === saved.post ? saved : { ...saved, post }
          }),
        )
      })
      .catch(() => {
        // 読み込み直せなくても、次に抽出が進んだときにまた読み込む。
      })
    return () => controller.abort()
  }, [extractionVersion, tabId, status, query])

  const handleUpdate = async (saved: SavedPost, patch: SavedPatch) => {
    const updated = await updateSaved(saved.id, patch)
    setSavedPosts((current) =>
      keepsInSavedList(updated.status, status)
        ? current.map((item) => (item.id === updated.id ? updated : item))
        : current.filter((item) => item.id !== updated.id),
    )
  }

  const handleUnsave = async (saved: SavedPost) => {
    await deleteSaved(saved.id)
    setSavedPosts((current) => current.filter((item) => item.id !== saved.id))
  }

  const tabFilters: { value: number | null; label: string }[] = [
    { value: null, label: 'すべて' },
    ...tabs.map((tab) => ({ value: tab.id, label: tab.name })),
  ]
  const tabNames = new Map(tabs.map((tab) => [tab.id, tab.name]))

  return (
    <>
      {/* PC ではサイドバーを画面の高さに収め、投稿とは別にスクロールできるようにする（下端に 1rem の余白）。 */}
      <div className="space-y-3 md:sticky md:top-15 md:max-h-[calc(100dvh-4.75rem)] md:self-start md:overflow-y-auto">
        {sidebarHeader}
        <section
          aria-labelledby="saved-filters-heading"
          className="space-y-4 rounded-xl border border-line bg-panel p-4"
        >
          <h2 id="saved-filters-heading" className="font-bold">
            絞り込み
          </h2>
          <FilterGroup label="タブ" options={tabFilters} value={tabId} onChange={setTabId} />
          <FilterGroup label="状態" options={STATUS_FILTERS} value={status} onChange={setStatus} />
        </section>
      </div>

      <section aria-labelledby="saved-heading" aria-busy={loading}>
        <h2 id="saved-heading" className="mb-4 text-lg font-bold">
          保存済み
          <span className="ml-2 text-sm font-normal text-muted">{savedPosts.length}件</span>
        </h2>

        <div className="mb-4 space-y-2">
          <SearchBox key={query} query={query} onSearch={(value) => setQuery(value.trim())} />
          <SearchSummary query={query} noun="保存" onClear={() => setQuery('')} />
        </div>

        {error && (
          <p role="alert" className="mb-4 rounded-md bg-danger-soft p-3 text-sm text-danger">
            保存一覧を読み込めませんでした: {error}
          </p>
        )}

        {loading && savedPosts.length === 0 ? (
          <p role="status" className="text-sm text-muted">
            読み込み中…
          </p>
        ) : savedPosts.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line p-8 text-center text-sm text-muted">
            {query
              ? `「${query}」に当たる保存はありません。`
              : status === 'all' && tabId === null
                ? 'まだ保存した投稿がありません。投稿一覧のカードの ☆ を押すと、ここに保存されます。'
                : '条件に合う保存はありません。'}
          </p>
        ) : (
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {savedPosts.map((saved) => (
              <li key={saved.id}>
                <SavedCard
                  saved={saved}
                  tabName={saved.tabId === null ? null : (tabNames.get(saved.tabId) ?? null)}
                  onUpdate={(patch) => handleUpdate(saved, patch)}
                  onUnsave={() => handleUnsave(saved)}
                />
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  )
}

type FilterGroupProps<T> = {
  label: string
  options: { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
}

function FilterGroup<T>({ label, options, value, onChange }: FilterGroupProps<T>) {
  return (
    <div role="group" aria-label={label}>
      <p className="mb-1 text-xs text-muted">{label}</p>
      <div className="flex flex-wrap gap-1">
        {options.map((option) => (
          <button
            key={String(option.value)}
            type="button"
            onClick={() => onChange(option.value)}
            aria-pressed={option.value === value}
            className="rounded-full border border-line px-3 py-1 text-sm hover:bg-accent-soft aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:font-semibold aria-pressed:text-on-fill"
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  )
}
