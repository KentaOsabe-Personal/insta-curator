import { useEffect, useRef, useState } from 'react'
import type { PointerEvent } from 'react'
import TabDialog from './TabDialog'
import type { TabDialogState } from './TabDialog'
import TabMenu from './TabMenu'
import { insertionIndex, moveTo, orderTabs, sameOrder } from './tabOrder'
import type { Tab } from './tabsDto'

type Props = {
  tabs: Tab[]
  selectedTabId: number | null
  /** 保存一覧を開いているか。開いている間は、どのタブも選択中として扱わない。 */
  savedOpen: boolean
  onSelect: (tabId: number) => void
  onOpenSaved: () => void
  onCreate: (name: string) => Promise<void>
  onRename: (tab: Tab, name: string) => Promise<void>
  onDelete: (tab: Tab) => Promise<void>
  /** すべてのタブの id を、並べたい順に渡す。 */
  onReorder: (tabIds: number[]) => Promise<void>
}

// スマホでタブを長押ししたとみなすまでの時間（ms）と、長押しをやめたとみなす指のずれ（px）
const LONG_PRESS_MS = 500
const LONG_PRESS_SLOP = 10
// マウスでこれより動かしたらドラッグを始める（px）。これより小さい動きはクリックとして扱う。
const MOUSE_DRAG_THRESHOLD = 5
// ドラッグ中に、タブの行の端からこの幅（px）に入ったら、行を横にスクロールする。1 フレームに動かす量（px）
const EDGE_SCROLL_ZONE = 40
const EDGE_SCROLL_STEP = 6

type Menu = { tab: Tab; anchor: DOMRect }

/** タブを押している間の状態。ウィンドウのイベントから読むので、state ではなく ref に置く。 */
type Press = {
  tab: Tab
  button: HTMLElement
  pointerId: number
  touch: boolean
  startX: number
  lastX: number
  startY: number
  /** ドラッグを始めてよいか。マウスはすぐ、タッチは長押しのあと。 */
  armed: boolean
  dragging: boolean
  initialOrder: number[]
  order: number[]
  timer: number | null
  frame: number | null
  stop: () => void
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'タブを並べ替えられませんでした。'
}

export default function TabBar(props: Props) {
  // window.prompt / confirm はアプリ内ブラウザなどで無効化されていることがあるため、すべて画面内で入力・確認する。
  const [dialog, setDialog] = useState<TabDialogState | null>(null)
  const [menu, setMenu] = useState<Menu | null>(null)
  // ドラッグ中の並び（指を離すまでは画面上だけで並べ替える）と、持ち上げているタブ
  const [dragOrder, setDragOrder] = useState<number[] | null>(null)
  const [liftedTabId, setLiftedTabId] = useState<number | null>(null)
  const pressRef = useRef<Press | null>(null)
  // ドラッグや長押しのあと、指（マウス）を離したときのクリックでタブが切り替わらないようにする。
  const suppressClickRef = useRef(false)

  // タブが多くて横スクロールしているとき、選んだタブ（新しく作ったタブを含む）が隠れないように寄せる。
  const navRef = useRef<HTMLElement>(null)
  const addButtonRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const active = navRef.current?.querySelector('[aria-current="page"]')
    active?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [props.selectedTabId, props.savedOpen, props.tabs])

  // タッチでドラッグしている間は、タブの行やページがスクロールしないようにする。
  // React の onTouchMove は passive で preventDefault できないため、自分で登録する。
  useEffect(() => {
    const nav = navRef.current
    if (!nav) {
      return
    }
    const preventScroll = (event: TouchEvent) => {
      if (pressRef.current?.armed) {
        event.preventDefault()
      }
    }
    nav.addEventListener('touchmove', preventScroll, { passive: false })
    return () => nav.removeEventListener('touchmove', preventScroll)
  }, [])

  // 押している途中で画面から消えたときに、あとからメニューが開いたりしないようにする。
  useEffect(() => () => pressRef.current?.stop(), [])

  const openMenu = (tab: Tab, button: HTMLElement) => {
    setMenu({ tab, anchor: button.getBoundingClientRect() })
  }

  // 指（マウス）の位置から、ドラッグ中のタブを入れる位置を決めて並べ直す。
  const updateOrder = (press: Press) => {
    const buttons = navRef.current?.querySelectorAll<HTMLElement>('[data-tab-id]') ?? []
    const centers = [...buttons]
      .filter((button) => Number(button.dataset.tabId) !== press.tab.id)
      .map((button) => {
        const rect = button.getBoundingClientRect()
        return rect.left + rect.width / 2
      })
    const next = moveTo(press.order, press.tab.id, insertionIndex(centers, press.lastX))
    if (!sameOrder(next, press.order)) {
      press.order = next
      setDragOrder(next)
    }
  }

  // ドラッグ中、指（マウス）がタブの行の端にあれば行を横にスクロールし、その位置で並べ直す。
  const scrollAtEdge = (press: Press) => {
    const nav = navRef.current
    if (nav && press.dragging) {
      const rect = nav.getBoundingClientRect()
      // 右端の＋はスクロールの右端に貼り付いているので、その左を行の端とみなす。
      const right = addButtonRef.current?.getBoundingClientRect().left ?? rect.right
      if (press.lastX < rect.left + EDGE_SCROLL_ZONE) {
        nav.scrollLeft -= EDGE_SCROLL_STEP
        updateOrder(press)
      } else if (press.lastX > right - EDGE_SCROLL_ZONE) {
        nav.scrollLeft += EDGE_SCROLL_STEP
        updateOrder(press)
      }
    }
    press.frame = window.requestAnimationFrame(() => scrollAtEdge(press))
  }

  const startDrag = (press: Press) => {
    press.dragging = true
    setLiftedTabId(press.tab.id)
    setDragOrder(press.order)
    if (!press.touch) {
      // マウスがタブの行から外れても、離すまでドラッグを続ける。
      press.button.setPointerCapture(press.pointerId)
    }
    press.frame = window.requestAnimationFrame(() => scrollAtEdge(press))
  }

  // PC の右クリックは contextmenu で受ける。iOS の Safari は長押しで contextmenu を出さないので、
  // タッチ（とペン）は押している時間を自分で測る。長押しのあと動かせばドラッグ、動かさずに離せばメニューを開く。
  const startPress = (event: PointerEvent<HTMLButtonElement>, tab: Tab) => {
    pressRef.current?.stop()
    suppressClickRef.current = false
    const touch = event.pointerType !== 'mouse'
    if (!touch && event.button !== 0) {
      return
    }
    const onMove = (moveEvent: globalThis.PointerEvent) => {
      if (moveEvent.pointerId !== press.pointerId) {
        return
      }
      press.lastX = moveEvent.clientX
      const distance = Math.hypot(
        moveEvent.clientX - press.startX,
        moveEvent.clientY - press.startY,
      )
      if (!press.armed) {
        // 長押しの前に指が動いたら、行のスクロールとして扱う。
        if (distance > LONG_PRESS_SLOP) {
          press.stop()
        }
        return
      }
      if (!press.dragging && distance > (touch ? LONG_PRESS_SLOP : MOUSE_DRAG_THRESHOLD)) {
        startDrag(press)
      }
      if (press.dragging) {
        updateOrder(press)
      }
    }
    const onUp = (upEvent: globalThis.PointerEvent) => {
      if (upEvent.pointerId !== press.pointerId) {
        return
      }
      if (press.dragging) {
        suppressClick()
        if (!sameOrder(press.order, press.initialOrder)) {
          props.onReorder(press.order).catch((error: unknown) => {
            setDialog({ kind: 'notice', message: errorMessage(error) })
          })
        }
      } else if (press.touch && press.armed) {
        suppressClick()
        openMenu(press.tab, press.button)
      }
      press.stop()
    }
    const onCancel = (cancelEvent: globalThis.PointerEvent) => {
      if (cancelEvent.pointerId === press.pointerId) {
        press.stop()
      }
    }
    const press: Press = {
      tab,
      button: event.currentTarget,
      pointerId: event.pointerId,
      touch,
      startX: event.clientX,
      lastX: event.clientX,
      startY: event.clientY,
      armed: !touch,
      dragging: false,
      initialOrder: props.tabs.map((item) => item.id),
      order: props.tabs.map((item) => item.id),
      timer: null,
      frame: null,
      stop: () => {
        if (press.timer !== null) {
          window.clearTimeout(press.timer)
        }
        if (press.frame !== null) {
          window.cancelAnimationFrame(press.frame)
        }
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onUp)
        window.removeEventListener('pointercancel', onCancel)
        if (pressRef.current === press) {
          pressRef.current = null
        }
        // 並べ替えは App が先に画面へ反映するので、ドラッグ中の並びはすぐに捨ててよい。
        setDragOrder(null)
        setLiftedTabId(null)
      },
    }
    if (touch) {
      press.timer = window.setTimeout(() => {
        press.timer = null
        press.armed = true
        // 長押しが効いたことを、タブを持ち上げた見た目で伝える。
        setLiftedTabId(tab.id)
      }, LONG_PRESS_MS)
    }
    pressRef.current = press
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', onCancel)
  }

  // 離したあとに続けて届くクリックだけを無視する。クリックが届かなかったときに、次の操作まで残さない。
  const suppressClick = () => {
    suppressClickRef.current = true
    window.setTimeout(() => {
      suppressClickRef.current = false
    }, 0)
  }

  const requestDelete = (tab: Tab) => {
    if (tab.accountCount > 0) {
      setDialog({
        kind: 'notice',
        message: `「${tab.name}」にはアカウントが登録されているため削除できません。先にアカウントを外してください。`,
      })
    } else if (props.tabs.length <= 1) {
      setDialog({ kind: 'notice', message: '最後のタブは削除できません。' })
    } else {
      setDialog({ kind: 'confirmingDelete', tab })
    }
  }

  // 選択中の印は、スマホ（画面下部）ではバーの上端、PC（画面上部）では下端に付ける。
  const tabClass = (active: boolean) =>
    `shrink-0 border-y-2 border-transparent px-3 text-sm whitespace-nowrap focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
      active
        ? 'border-t-accent font-semibold text-accent md:border-t-transparent md:border-b-accent'
        : 'text-muted hover:text-ink'
    }`

  // タブの切り替えは下までスクロールしたあとでも使うため、タブの行は常に画面に出しておく。
  // スマホでは親指の届く画面下部に固定し（App 側で、その高さぶん下に余白を取る）、PC では画面上部に固定する。
  // 上部に固定する行は、ページ全体の高さを持つ親の直下に置かないと途中で一緒に流れてしまう。
  // TabBar はこの行だけを描き、ダイアログとメニューは最前面に出るので、親の直下に置ける。
  // PC での高さは h-11 で固定する（サイドバーの md:top-15 はこの高さに合わせている）。
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-panel pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] md:sticky md:top-0 md:bottom-auto md:border-t-0 md:border-b md:p-0">
      <div className="mx-auto flex h-12 max-w-6xl items-stretch gap-2 px-4 md:h-11">
        <nav
          ref={navRef}
          aria-label="タブ"
          className="flex min-w-0 flex-1 items-stretch gap-1 overflow-x-auto [scrollbar-width:none]"
        >
          {(dragOrder ? orderTabs(props.tabs, dragOrder) : props.tabs).map((tab) => {
            const active = !props.savedOpen && tab.id === props.selectedTabId
            const lifted = tab.id === liftedTabId
            return (
              <button
                key={tab.id}
                type="button"
                data-tab-id={tab.id}
                title="ドラッグで並べ替え・右クリックでタブ名の変更・削除"
                onClick={() => {
                  if (suppressClickRef.current) {
                    suppressClickRef.current = false
                    return
                  }
                  props.onSelect(tab.id)
                }}
                onContextMenu={(event) => {
                  event.preventDefault()
                  // Android は長押しでも contextmenu を出す。タッチの長押しは startPress の側で扱う。
                  if (pressRef.current?.touch) {
                    return
                  }
                  openMenu(tab, event.currentTarget)
                }}
                onPointerDown={(event) => startPress(event, tab)}
                aria-current={active ? 'page' : undefined}
                // 長押しで文字の選択や iOS のリンクメニューが出ないようにする。
                // 選んだタブへ横スクロールで寄せるとき、右端の＋に隠れないよう余白（scroll-mr）を取る。
                className={`scroll-mr-12 select-none [-webkit-touch-callout:none] ${tabClass(active)} ${
                  lifted ? 'rounded-md bg-accent-soft shadow-md' : ''
                } ${dragOrder ? 'cursor-grabbing' : ''}`}
              >
                {tab.name}
                <span className="ml-1 text-xs text-muted">{tab.accountCount}</span>
              </button>
            )
          })}
          {/* タブの右に置く。タブが多くて入りきらないときは、横スクロールの右端に貼り付けて常に見せる。 */}
          <button
            ref={addButtonRef}
            type="button"
            onClick={() => setDialog({ kind: 'creating' })}
            aria-label="タブを追加"
            title="タブを追加"
            className="sticky right-0 shrink-0 bg-panel px-3 text-lg leading-none text-accent hover:text-accent-strong focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            ＋
          </button>
        </nav>
        <button
          type="button"
          onClick={props.onOpenSaved}
          aria-current={props.savedOpen ? 'page' : undefined}
          className={`border-l border-l-line pl-3 ${tabClass(props.savedOpen)}`}
        >
          <span aria-hidden="true">★ </span>保存済み
        </button>
      </div>

      {menu && (
        <TabMenu
          tab={menu.tab}
          anchor={menu.anchor}
          onRename={() => {
            setMenu(null)
            setDialog({ kind: 'renaming', tab: menu.tab })
          }}
          onDelete={() => {
            setMenu(null)
            requestDelete(menu.tab)
          }}
          onClose={() => setMenu(null)}
        />
      )}
      {dialog && (
        <TabDialog
          state={dialog}
          onClose={() => setDialog(null)}
          onCreate={props.onCreate}
          onRename={props.onRename}
          onDelete={props.onDelete}
        />
      )}
    </div>
  )
}
