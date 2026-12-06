import { useState } from 'react'
import type { Account } from './accountsDto'
import { countNewPosts, isNewPost } from './newPosts'
import PostCard from './PostCard'
import type { Post } from './postsDto'

type Props = {
  posts: Post[]
  accounts: Account[]
  selectedAccountId: number | null
  newSince: string | null
  loading: boolean
  error: string
  query: string
  hasMore: boolean
  loadingMore: boolean
  onSelectAccount: (accountId: number | null) => void
  onSearch: (query: string) => void
  onSearchHashtag: (hashtag: string) => void
  onLoadMore: () => void
  onSave: (post: Post) => Promise<void>
  onUnsave: (post: Post) => Promise<void>
}

type SearchBoxProps = {
  query: string
  onSearch: (query: string) => void
}

/** 確定した検索語が外から変わったとき（ハッシュタグのクリックなど）は、key で作り直して入力欄を合わせる。 */
function SearchBox({ query, onSearch }: SearchBoxProps) {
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
        <span className="sr-only">キャプションを検索</span>
        <input
          type="search"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="キャプションを検索（#タグも可）"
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

export default function PostFeed(props: Props) {
  const selected = props.accounts.find((account) => account.id === props.selectedAccountId)
  const heading = selected ? `@${selected.username} の投稿` : '新着の投稿'
  const newCount = countNewPosts(props.posts, props.newSince)

  return (
    <section aria-labelledby="feed-heading" aria-busy={props.loading}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 id="feed-heading" className="text-lg font-bold">
          {heading}
          <span className="ml-2 text-sm font-normal text-muted">
            {props.posts.length}
            {props.hasMore ? '件以上' : '件'}
          </span>
          {newCount > 0 && (
            <span className="ml-2 text-sm font-semibold text-accent">（NEW {newCount}件）</span>
          )}
        </h2>
        <label className="text-sm">
          <span className="sr-only">表示するアカウント</span>
          <select
            value={props.selectedAccountId ?? ''}
            onChange={(event) =>
              props.onSelectAccount(event.target.value === '' ? null : Number(event.target.value))
            }
            className="rounded-md border border-line bg-panel px-2 py-1"
          >
            <option value="">すべてのアカウント</option>
            {props.accounts
              .filter((account) => account.isActive)
              .map((account) => (
                <option key={account.id} value={account.id}>
                  @{account.username}
                </option>
              ))}
          </select>
        </label>
      </div>

      <div className="mb-4 space-y-2">
        <SearchBox key={props.query} query={props.query} onSearch={props.onSearch} />
        {props.query && (
          <p className="flex items-center gap-2 text-sm">
            <span>
              「<strong className="break-all">{props.query}</strong>」を含む投稿
            </span>
            <button
              type="button"
              onClick={() => props.onSearch('')}
              className="text-muted hover:underline"
            >
              検索をクリア
            </button>
          </p>
        )}
      </div>

      {props.error && (
        <p role="alert" className="mb-4 rounded-md bg-danger-soft p-3 text-sm text-danger">
          投稿を読み込めませんでした: {props.error}
        </p>
      )}

      {props.loading && props.posts.length === 0 ? (
        <p role="status" className="text-sm text-muted">
          読み込み中…
        </p>
      ) : props.posts.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line p-8 text-center text-sm text-muted">
          {props.query
            ? `「${props.query}」を含む投稿はありません。`
            : 'まだ投稿がありません。左のフォームからアカウントを登録すると、ここに最新の投稿が並びます。'}
        </p>
      ) : (
        <>
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {props.posts.map((post) => (
              <li key={post.id}>
                <PostCard
                  post={post}
                  isNew={isNewPost(post, props.newSince)}
                  onSelectAccount={() => props.onSelectAccount(post.accountId)}
                  onSearchHashtag={props.onSearchHashtag}
                  onSave={() => props.onSave(post)}
                  onUnsave={() => props.onUnsave(post)}
                />
              </li>
            ))}
          </ul>
          {props.hasMore && (
            <div className="mt-6 text-center">
              <button
                type="button"
                onClick={props.onLoadMore}
                disabled={props.loadingMore}
                className="rounded-full border border-line bg-panel px-6 py-2 text-sm font-semibold hover:bg-accent-soft disabled:cursor-not-allowed disabled:opacity-60"
              >
                {props.loadingMore ? '読み込み中…' : 'もっと見る'}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
