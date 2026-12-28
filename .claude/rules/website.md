---
paths:
  - "frontend/**"
---

# The website

- **Website pages** load, poll and act with the hooks in `frontend/src/hooks.ts`: `useLoad` and `usePolling` drop answers
  that arrive after you've moved on and keep one polling loop; `useAction` is what a button does (`run`: once however
  often it's pressed, with what went wrong shown; `runIf` asks first, and a question's usual answer is a red Delete).
  `npm run lint` fails on an error toast written by hand. A form is `useForm` with `Box`, `Choice`, `Check` and `FormEnd`
  from `components/form.tsx`: `<Box label="Notes" {...field('notes', orNull)} />`. A line of a card is `Row`, a number in a
  strip `Figure` (`components/ui.tsx`), and "3 jobs" or "a · b" come from `plural` and `joined` in `util.ts`. A page of
  settings is `useSaved` with a `SaveBar` (`components/settings/`): it sends only what changed, shows Save once something has,
  and asks before you leave it unsaved. Its place in the menu is a line of `MENU` in `pages/Settings.tsx`. On or off is a
  `Switch`, several things in one box a `ListBox`. Discover's lists are sorted, filtered and counted
  on the server (`services/listing.py`), a page at a time; what narrows them is one object (`Chosen` in `types.ts`), drawn by
  `Filters.tsx`. What takes a job off its tab goes through `movingOff` (`useJobPages.ts`): a list that was asked for before still has
  the job, and put it back when its answer came late.
- **A text says what's true now, and only where it helps** (Kush, 29 Dec: "remove outdated things and not necessary things"). How to set
  something up shows until it's set up, what a button already says isn't said again, and what an empty page says points to the next step.
  When a rule changes, look for the words about it: "decides which jobs the AI reviews first" stood on the Rate tab for five days after #79.
- **Pages stay short** (Kush, 24 Dec: long pages full of boxes are messy). A long part is a `Fold` (`ui.tsx`): one line that
  says what it holds, made only when it's opened. What you press stays where it is when something opens. What a phone shows
  differently is in the `max-width: 640px` block of `index.css`; its menu is a bar with the first `IN_BAR` pages (`Sidebar.tsx`).
- **How the website moves** (Kush, 26 Dec: "there are no transitions, it feels weird, especially on mobile"). `motion.ts` has two
  refs: `ref={fades}` for what's taken away as a whole (a page, a dialog, a list), which is put back for the 0.12 s it takes to
  fade, and `ref={glides}` for a list or a page's root, whose rows fade in and out and close the gap. Pages come from the side, or
  fade, by the `data-way` around them (`useWay`). The times and distances are in the "motion" part of `index.css`. What a page
  lists or counts is asked with `kept` (`kept.ts`), so it's there at once when you come back; never a form's values, which could be
  out of date, and nothing may act on a kept answer as if it were news: it can be hours old (Discover announced a check that had
  long ended). A tab, a search or a sorting is `useHere`, so that Back finds it.
  Learned on the way: a permanent `position`, `isolation` or layer in a page makes Windows draw its text less sharply (compare
  screenshots of pages at rest, before and after); an animation that keeps its last frame holds what's fixed to the screen; only
  what's on the screen may be drawn again to fade, or a phone drops frames; React's `<ViewTransition>` doesn't animate the Back
  button and covers the phone's bar. With "less movement" (`--travel: 0`) things still fade; Windows' animation effects were
  off on Kush's laptop from 25 to 27 Dec. In tests, what's fading out is `inert` and hidden from `getByRole`, not from other locators.
- **A page opens with few, small calls**, because it's often opened over the phone link: the numbers around the pages come
  from `/api/overview/…` (`services/overview.py`), counted on the server, and the sources report (half a megabyte) only
  goes to the Sources tab and the job search settings. The app draws the last signed-in account straight away
  (`auth.tsx`) and fetches the opened page's code along with its own (`App.tsx`, instead of React's `lazy`, which holds
  a page back for 300 ms).
