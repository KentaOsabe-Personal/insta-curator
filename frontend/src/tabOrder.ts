/**
 * ドラッグしているタブを入れる位置。ドラッグ中のタブを除いた各タブの中心の x 座標（左から順）のうち、
 * 指（マウス）より左にあるものの数を返す。
 */
export function insertionIndex(centers: number[], x: number): number {
  return centers.filter((center) => center < x).length
}

/** タブの id の並びから draggedId を抜き、ほかのタブの中で index 番目に入れ直した並びを返す。 */
export function moveTo(ids: number[], draggedId: number, index: number): number[] {
  const others = ids.filter((id) => id !== draggedId)
  const at = Math.max(0, Math.min(index, others.length))
  return [...others.slice(0, at), draggedId, ...others.slice(at)]
}

export function sameOrder(a: number[], b: number[]): boolean {
  return a.length === b.length && a.every((id, index) => id === b[index])
}

/**
 * タブを id の並びのとおりに並べる。並びにないタブ（ドラッグ中に増えたタブなど）は元の順で末尾に置き、
 * もうないタブの id は無視する。
 */
export function orderTabs<T extends { id: number }>(tabs: T[], ids: number[]): T[] {
  const byId = new Map(tabs.map((tab) => [tab.id, tab]))
  const ordered = ids.flatMap((id) => byId.get(id) ?? [])
  const listed = new Set(ids)
  return [...ordered, ...tabs.filter((tab) => !listed.has(tab.id))]
}
