import type { Account } from './accountsDto'
import { countNewPosts, isNewPost } from './newPosts'
import PostCard from './PostCard'
import type { Post } from './postsDto'
import SearchBox, { SearchSummary } from './SearchBox'
import type { SeenStories } from './stories'
import type { Story, StoryAccount } from './storiesDto'
import StoryRow from './StoryRow'

type Props = {
  posts: Post[]
  accounts: Account[]
  /** 表示中のタブの、公開中のストーリーがあるアカウント。 */
  storyAccounts: StoryAccount[]
  seenStories: SeenStories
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
  onStorySeen: (story: Story) => void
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

      {/* 検索中は、探しものの邪魔にならないように出さない。 */}
      {props.query === '' && (
        <StoryRow
          accounts={props.storyAccounts.filter(
            (account) =>
              props.selectedAccountId === null || account.accountId === props.selectedAccountId,
          )}
          seen={props.seenStories}
          onSeen={props.onStorySeen}
        />
      )}

      <div className="mb-4 space-y-2">
        <SearchBox key={props.query} query={props.query} onSearch={props.onSearch} />
        <SearchSummary query={props.query} noun="投稿" onClear={() => props.onSearch('')} />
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
            ? `「${props.query}」に当たる投稿はありません。`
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
