// Names of the events pages send each other. Kept apart from the pages so the
// menu can listen without loading a page's code (pages load when opened).
export const PROBLEMS_CHANGED = 'bookend:problems-changed';
export const UPDATES_CHANGED = 'bookend:updates-changed';
// Told to the "Setup not finished" strip whenever a setup step or the reminder changes.
export const SETUP_CHANGED = 'bookend:setup-changed';
