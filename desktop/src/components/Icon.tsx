/**
 * A few line icons in the spirit of SF Symbols, drawn on a 16px grid with
 * the current text colour, so toolbar buttons can be icons instead of words.
 * Every button that uses one still carries an accessible name.
 */
const PATHS = {
  compose: "M11.5 2.5l2 2L7 11l-2.6.6L5 9z M3 4.5h4 M3 4.5v9h9v-4",
  sidebarRight: "M2.5 3.5h11v9h-11z M10 3.5v9",
  gear: "M8 5.6a2.4 2.4 0 1 0 0 4.8a2.4 2.4 0 1 0 0-4.8z M8 1.8v1.6 M8 12.6v1.6 M1.8 8h1.6 M12.6 8h1.6 M3.6 3.6l1.1 1.1 M11.3 11.3l1.1 1.1 M3.6 12.4l1.1-1.1 M11.3 4.7l1.1-1.1",
  refresh: "M13 8a5 5 0 1 1-1.5-3.6 M13 2.5v3h-3",
  compare: "M2.5 3.5h4.5v9H2.5z M9 3.5h4.5v9H9z",
  expand: "M9.5 2.5h4v4 M13.5 2.5L9 7 M6.5 13.5h-4v-4 M2.5 13.5L7 9",
  arrowUp: "M8 13V3.5 M4 7.5l4-4 4 4",
  back: "M10 3L5 8l5 5",
  share: "M8 10V2.5 M5 5.2l3-2.9 3 2.9 M5.5 7H4v6.5h8V7h-1.5",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 16 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor"
      strokeWidth={1.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={PATHS[name]} />
    </svg>
  );
}
