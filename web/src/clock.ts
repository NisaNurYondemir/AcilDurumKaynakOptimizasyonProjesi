/** Oynatma saati. Harita buna doğrudan abone olur; böylece her karede bütün
 *  React ağacını (paneller, tablolar) yeniden çizmek gerekmez. */
export class Clock {
  t = 0
  private subs = new Set<() => void>()

  set(t: number) {
    this.t = t
    for (const f of this.subs) f()
  }

  subscribe(f: () => void): () => void {
    this.subs.add(f)
    return () => {
      this.subs.delete(f)
    }
  }
}
