// Where you've been in this tab, for the "back" links on the pages: when the page before this one is the one such a link leads to,
// it goes a step back instead of opening it anew. You're then where you left it, and Back on the phone doesn't bring you here again.

const trail: string[] = [] // an address for each step of the browser's history (react-router numbers them)
const step = (): number => (window.history.state as { idx?: number } | null)?.idx ?? 0

export const noteAddress = (address: string) => {
  trail[step()] = address
}
export const cameFrom = (address: string) => trail[step() - 1] === address
