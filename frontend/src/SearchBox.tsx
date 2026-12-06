import { useState } from 'react'

type Props = {
  query: string
  onSearch: (query: string) => void
}

/**
 * 投稿一覧と保存一覧の検索欄。キャプションと、抽出した場所の名前・エリア・ジャンルに当たる。
 * 確定した検索語が外から変わったとき（ハッシュタグのクリックなど）は、key で作り直して入力欄を合わせる。
 */
export default function SearchBox({ query, onSearch }: Props) {
  const [draft, setDraft] = useState(query)

  return (
    <form
      role="search"
      onSubmit={(event) => {
        event.preventDefault()
        onSearch(draft)
      }}
      className="flex gap-2"
    >
      <label className="flex-1">
        <span className="sr-only">キャプション・店名・エリア・ジャンルを検索</span>
        <input
          type="search"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="キャプション・店名・エリア・ジャンルで検索（#タグも可）"
          maxLength={100}
          className="w-full rounded-md border border-line bg-panel px-3 py-1.5 text-sm"
        />
      </label>
      <button
        type="submit"
        className="rounded-md border border-line bg-panel px-3 py-1.5 text-sm font-semibold hover:bg-accent-soft"
      >
        検索
      </button>
    </form>
  )
}

type SearchSummaryProps = {
  query: string
  /** 「「…」に当たる◯◯」の◯◯。 */
  noun: string
  onClear: () => void
}

/** 確定した検索語と、検索をクリアするボタン。検索語が空なら何も出さない。 */
export function SearchSummary({ query, noun, onClear }: SearchSummaryProps) {
  if (!query) {
    return null
  }
  return (
    <p className="flex items-center gap-2 text-sm">
      <span>
        「<strong className="break-all">{query}</strong>」に当たる{noun}
      </span>
      <button type="button" onClick={onClear} className="text-muted hover:underline">
        検索をクリア
      </button>
    </p>
  )
}
