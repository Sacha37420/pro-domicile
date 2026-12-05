/** Styles communs des pages de liste (stock, déplacements…) (identité Foyer : tokens seulement, rupture à 900 px, cibles de 44 px). */
export const STYLES_PAGES = `
.page { max-width: 1100px; }
.bloc { margin-bottom: var(--space-4); overflow-x: auto; }
.entete { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.actions { display: flex; gap: var(--space-2); align-items: center; flex-wrap: wrap; }
.actions select, .actions input { min-height: 44px; }
.titre-carte { font-size: var(--text-lg); margin-bottom: var(--space-3); }
.grille-form { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-3); margin-bottom: var(--space-4); }
.pleine { grid-column: 1 / -1; }
.mute { color: var(--text-mute); font-size: var(--text-sm); }
.mono { font-variant-numeric: tabular-nums; }
.nowrap { white-space: nowrap; }
.btn { min-height: 44px; }
td input, td select { min-height: 44px; max-width: 9rem; }
.case { display: flex; align-items: center; gap: var(--space-2); min-height: 44px; }
@media (max-width: 899px) { .grille-form { grid-template-columns: 1fr; } }
`;
