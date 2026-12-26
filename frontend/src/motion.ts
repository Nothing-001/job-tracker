// How the website moves. A page or a dialog fades in, which the "motion" part of index.css does alone. What goes is kept here for
// the moment it takes to fade out, and in a list what stays glides to its new place. Both are refs: <div ref={glides}>. Nothing
// waits for them: React has finished, and everything can be pressed, before anything moves.
import { useState } from 'react'
import type { RefCallback } from 'react'

const HOW = { duration: 240, easing: 'cubic-bezier(.2, .8, .2, 1)' } // as --in and --ease in index.css
/** The device asks for less movement (on Windows, "Animation effects" is off): things still fade, but don't travel. */
const lessMovement = window.matchMedia('(prefers-reduced-motion: reduce)')

let shown = false // the phone has shown the way back itself, as it does while you swipe: the page is then there already
window.addEventListener(
  'popstate',
  (e) => {
    shown = e.hasUAVisualTransition
    requestAnimationFrame(() => (shown = false))
  },
  true, // before the router hears of it
)

type Scrolled = [part: Element, left: number, top: number]
/** What scrolls by itself, and how far it was: taken out of the page, it would be back at its start. */
const scrolledIn = (node: Element) =>
  [...node.querySelectorAll('.modal, .tabs, .filter-row, .board')].map((part): Scrolled => [part, part.scrollLeft, part.scrollTop])

/** Puts something React has just taken away back, out of reach, until the animation of [data-leaving] is over. */
function leave(node: HTMLElement, where: Element, style: Partial<CSSStyleDeclaration>, scrolled: Scrolled[] = []) {
  if (shown || document.hidden) return
  Object.assign(node.style, style)
  node.dataset.leaving = ''
  node.inert = true
  node.ariaHidden = 'true'
  where.append(node)
  const over = () => node.remove()
  // with the next frame: now, it would have the browser lay everything out an extra time
  requestAnimationFrame(() => {
    for (const [part, left, top] of scrolled) part.scrollTo({ left, top, behavior: 'instant' })
    void Promise.all(node.getAnimations().map((a) => a.finished)).then(over, over)
  })
}

/** The page you leave stays until the next one has something to show, instead of an empty screen, but not for long. */
function hold(pages: HTMLElement) {
  const until = performance.now() + 150
  pages.dataset.held = ''
  const look = () => {
    const waiting = pages.querySelector(':scope > :not([data-leaving]) .on-its-way')
    if (waiting && performance.now() < until) requestAnimationFrame(look)
    else delete pages.dataset.held
  }
  look()
}

/**
 * What takes the parts out that aren't on the screen, so a long list needn't be drawn again just to fade. The rest stays in its
 * place. `by` is how far it has moved already.
 */
function trimming(node: Element, by: number): (() => void)[] {
  return ([...node.children] as HTMLElement[]).flatMap((part) => {
    const box = part.getBoundingClientRect()
    const [top, bottom] = [box.top - by, box.bottom - by]
    if (top >= window.innerHeight) return () => part.remove()
    if (bottom >= 0) return top < 0 || bottom > window.innerHeight ? trimming(part, by) : []
    const height = `${part.offsetHeight}px`
    return () => {
      part.replaceChildren()
      part.style.height = height
    }
  })
}

interface Place {
  top: number
  left: number
  width: number
  height: number
}
const placed = new WeakMap<Element, Map<HTMLElement, Place>>() // where the parts of each list stand in it
const going = new Set<Element>() // what's being taken away now; what's inside goes with it

/** For a page, a dialog or a list: when it's taken away it fades out, where it was on the screen. */
export const fades: RefCallback<HTMLElement> = (node) => {
  if (!node) return
  node.dataset.fades = ''
  return () => {
    const where = node.parentElement
    const { top, left, width } = node.getBoundingClientRect()
    const { opacity } = getComputedStyle(node) // it may not have come in all the way yet
    if (!where || width === 0 || opacity === '0' || [...going].some((whole) => whole.contains(node))) return
    const zoom = node.currentCSSZoom ?? 1 // a big screen shows everything larger
    // What stood above it may be gone already. The list it's in knows where it was.
    const place = placed.get(where)?.get(node)
    const by = place ? top - where.getBoundingClientRect().top - (where.clientTop + place.top) * zoom : 0
    const [trim, scrolled] = [trimming(node, by), scrolledIn(node)]
    const px = (n: number) => `${n / zoom}px`
    going.add(node)
    queueMicrotask(() => {
      going.delete(node)
      if (node.isConnected) return
      trim.forEach((cut) => cut())
      leave(node, where, { position: 'fixed', top: px(top - by), left: px(left), width: px(width), opacity }, scrolled)
      if ('way' in where.dataset) hold(where)
    })
  }
}

/**
 * For a list, or a page's parts under each other: one that comes later fades in, one that goes fades out, and the others glide to
 * their new places, also when one of them opens and pushes the rest down.
 */
export const glides: RefCallback<HTMLElement> = (list) => {
  if (!list) return
  const gone = fades(list)
  /** The corner that stays where it is when the list grows: the messages hang on the bottom right of the screen. */
  const corner = () => (list.matches('.toasts') ? [list.offsetHeight, list.offsetWidth] : [0, 0])
  const note = () => {
    const rows = ([...list.children] as HTMLElement[]).filter((row) => !row.inert)
    const within = rows[0]?.offsetParent !== list // the browser counts from an element further out
    const [down, right] = corner()
    const top = down + (within ? list.offsetTop + list.clientTop : 0)
    const left = right + (within ? list.offsetLeft + list.clientLeft : 0)
    const places = new Map(rows.map((row) => [row, { top: row.offsetTop - top, left: row.offsetLeft - left, width: row.offsetWidth, height: row.offsetHeight }]))
    placed.set(list, places)
    return places
  }
  const changed = new MutationObserver((changes) => {
    const before = placed.get(list) ?? new Map<HTMLElement, Place>()
    const places = note()
    const [down, right] = corner()
    const from = list.getBoundingClientRect().top + down
    const seen = ({ top, height }: Place) => from + top < window.innerHeight && from + top + height > 0
    const taken = changes.flatMap((c) => (c.target === list ? ([...c.removedNodes] as HTMLElement[]) : []))
    for (const row of taken) {
      const was = before.get(row)
      if (!was || row.isConnected || 'fades' in row.dataset || !seen(was)) continue
      list.dataset.holding = ''
      leave(row, list, { position: 'absolute', top: `${was.top + down}px`, left: `${was.left + right}px`, width: `${was.width}px` })
    }
    if (!list.querySelector(':scope > [data-leaving]')) delete list.dataset.holding
    for (const [row, now] of places) {
      const was = before.get(row)
      if (!was) {
        if (seen(now) && !row.matches('.on-its-way')) row.animate({ opacity: [0, 1] }, HOW) // a placeholder waits a moment (index.css)
        continue
      }
      const by = was.top - now.top
      if (by === 0 || lessMovement.matches || Math.abs(by) > window.innerHeight || !(seen(was) || seen(now))) continue
      row.animate({ transform: [`translateY(${by}px)`, 'none'] }, { ...HOW, composite: 'add' })
    }
  })
  const resized = new ResizeObserver(note) // for what changes without the list changing: a turned phone, a wrapped line
  changed.observe(list, { childList: true, subtree: true, attributeFilter: ['class', 'open'] })
  resized.observe(list)
  return () => {
    changed.disconnect()
    resized.disconnect()
    gone?.()
  }
}

/**
 * How what's on the screen changed: 'in' to something it leads to, 'out' of that again, or 'across' to something beside it. Given
 * to the element around it as data-way, it decides where the new one comes from and the old one goes.
 */
export function useWay(at: string, depth: number) {
  const [last, setLast] = useState({ at, depth, way: '' })
  if (last.at !== at) setLast({ at, depth, way: shown ? '' : depth > last.depth ? 'in' : depth < last.depth ? 'out' : 'across' })
  return last.way
}
