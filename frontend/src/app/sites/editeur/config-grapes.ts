/**
 * Réglages de GrapesJS pour l'éditeur de sites : écrans, gestionnaire de styles en français
 * (toutes les bases du contrat I5), blocs, actions du texte enrichi.
 *
 * Les couleurs écrites ici (bouton, dégradé) sont du CONTENU des sites des utilisateurs, pas de
 * l'interface de l'app : l'interface n'utilise que les tokens Foyer (`editeur.scss`).
 */

/** Écrans : la règle CSS d'un écran est `@media (max-width: <widthMedia>)` (I3 : « ecran »). */
export const ECRANS = [
  { id: 'ordinateur', name: 'Ordinateur', width: '' },
  { id: 'tablette', name: 'Tablette', width: '768px', widthMedia: '992px' },
  { id: 'mobile', name: 'Mobile', width: '375px', widthMedia: '480px' },
] as const;

export const MEDIA_ECRAN: Record<'tablette' | 'mobile', string> = {
  tablette: '(max-width: 992px)',
  mobile: '(max-width: 480px)',
};

const POLICES = [
  ['', 'Par défaut'],
  ['Arial, Helvetica, sans-serif', 'Arial'],
  ['Verdana, Geneva, sans-serif', 'Verdana'],
  ['"Trebuchet MS", Helvetica, sans-serif', 'Trebuchet'],
  ['Georgia, serif', 'Georgia'],
  ['"Times New Roman", Times, serif', 'Times'],
  ['"Courier New", Courier, monospace', 'Courier'],
  ['system-ui, sans-serif', 'Police du système'],
  ['serif', 'Avec empattements'],
  ['sans-serif', 'Sans empattements'],
].map(([id, label]) => ({ id, label }));

const opts = (liste: [string, string][]) => liste.map(([id, label]) => ({ id, label }));
const UNITES = ['px', '%', 'em', 'rem', 'vw', 'vh'];

/** Secteurs du gestionnaire de styles, dans l'ordre où une débutante les cherche. */
export const SECTEURS = [
  {
    name: 'Texte',
    open: true,
    properties: [
      { property: 'font-family', type: 'select', label: 'Police', options: POLICES },
      { property: 'font-size', type: 'number', label: 'Taille', units: ['px', 'em', 'rem', '%'], min: 0 },
      { property: 'font-weight', type: 'select', label: 'Graisse', options: opts([['', 'Par défaut'], ['300', 'Fin'], ['400', 'Normal'], ['600', 'Demi-gras'], ['700', 'Gras'], ['800', 'Très gras']]) },
      { property: 'font-style', type: 'radio', label: 'Style', options: opts([['normal', 'Droit'], ['italic', 'Italique']]) },
      { property: 'color', type: 'color', label: 'Couleur du texte' },
      { property: 'line-height', type: 'number', label: 'Interligne', units: ['', 'px', 'em'], min: 0, step: 0.1 },
      { property: 'letter-spacing', type: 'number', label: 'Espacement des lettres', units: ['px', 'em'], step: 0.1 },
      { property: 'text-align', type: 'radio', label: 'Alignement', options: opts([['left', 'Gauche'], ['center', 'Centre'], ['right', 'Droite'], ['justify', 'Justifié']]) },
      { property: 'text-decoration', type: 'radio', label: 'Soulignement', options: opts([['none', 'Aucun'], ['underline', 'Souligné'], ['line-through', 'Barré']]) },
      { property: 'text-transform', type: 'select', label: 'Casse', options: opts([['', 'Par défaut'], ['none', 'Telle quelle'], ['uppercase', 'MAJUSCULES'], ['capitalize', 'Première Lettre']]) },
    ],
  },
  {
    name: 'Disposition',
    open: false,
    properties: [
      { property: 'display', type: 'select', label: 'Affichage', options: opts([['', 'Par défaut'], ['block', 'Bloc'], ['inline-block', 'En ligne (bloc)'], ['flex', 'Rangée ou colonne (flex)'], ['grid', 'Grille'], ['none', 'Masqué']]) },
      { property: 'flex-direction', type: 'radio', label: 'Sens (flex)', options: opts([['row', 'Rangée'], ['column', 'Colonne']]) },
      { property: 'flex-wrap', type: 'radio', label: 'Retour à la ligne (flex)', options: opts([['nowrap', 'Non'], ['wrap', 'Oui']]) },
      { property: 'justify-content', type: 'select', label: 'Répartition', options: opts([['', 'Par défaut'], ['flex-start', 'Au début'], ['center', 'Au centre'], ['flex-end', 'À la fin'], ['space-between', 'Espacés'], ['space-around', 'Espacés autour']]) },
      { property: 'align-items', type: 'select', label: 'Alignement vertical', options: opts([['', 'Par défaut'], ['flex-start', 'En haut'], ['center', 'Au centre'], ['flex-end', 'En bas'], ['stretch', 'Étirés']]) },
      { property: 'grid-template-columns', type: 'select', label: 'Colonnes (grille)', options: opts([['', 'Par défaut'], ['1fr', '1 colonne'], ['1fr 1fr', '2 colonnes'], ['repeat(3, 1fr)', '3 colonnes'], ['repeat(4, 1fr)', '4 colonnes'], ['1fr 2fr', '1/3 – 2/3'], ['2fr 1fr', '2/3 – 1/3'], ['repeat(auto-fit, minmax(220px, 1fr))', 'Automatique']]) },
      { property: 'gap', type: 'number', label: 'Écart entre éléments', units: UNITES, min: 0 },
      { property: 'flex', type: 'select', label: 'Part de la place (flex)', options: opts([['', 'Par défaut'], ['1', 'Égale'], ['2', 'Double'], ['0 0 auto', 'Selon le contenu']]) },
    ],
  },
  {
    name: 'Taille',
    open: false,
    properties: [
      { property: 'width', type: 'number', label: 'Largeur', units: UNITES, min: 0 },
      { property: 'height', type: 'number', label: 'Hauteur', units: UNITES, min: 0 },
      { property: 'min-width', type: 'number', label: 'Largeur min.', units: UNITES, min: 0 },
      { property: 'max-width', type: 'number', label: 'Largeur max.', units: UNITES, min: 0 },
      { property: 'min-height', type: 'number', label: 'Hauteur min.', units: UNITES, min: 0 },
      { property: 'max-height', type: 'number', label: 'Hauteur max.', units: UNITES, min: 0 },
    ],
  },
  {
    name: 'Espacements',
    open: false,
    properties: [
      { property: 'margin', label: 'Marge extérieure' },
      { property: 'padding', label: 'Marge intérieure' },
    ],
  },
  {
    name: 'Position',
    open: false,
    properties: [
      { property: 'position', type: 'select', label: 'Positionnement', options: opts([['static', 'Dans le flux'], ['relative', 'Relatif'], ['absolute', 'Absolu'], ['fixed', 'Fixe (reste à l\'écran)'], ['sticky', 'Collant']]) },
      { property: 'top', type: 'number', label: 'Haut', units: UNITES },
      { property: 'right', type: 'number', label: 'Droite', units: UNITES },
      { property: 'bottom', type: 'number', label: 'Bas', units: UNITES },
      { property: 'left', type: 'number', label: 'Gauche', units: UNITES },
      { property: 'z-index', type: 'number', label: 'Superposition (z-index)', units: [''], step: 1 },
      { property: 'float', type: 'radio', label: 'Habillage', options: opts([['none', 'Aucun'], ['left', 'À gauche'], ['right', 'À droite']]) },
    ],
  },
  {
    name: 'Fond et bordures',
    open: false,
    properties: [
      { property: 'background-color', type: 'color', label: 'Couleur de fond' },
      // `background` : pile image (médias du site) / couleur / dégradé (extension grapesjs-style-bg).
      { property: 'background', label: 'Image ou dégradé de fond' },
      { property: 'border', label: 'Bordure' },
      { property: 'border-radius', label: 'Coins arrondis' },
      { property: 'box-shadow', label: 'Ombre' },
      { property: 'opacity', type: 'slider', label: 'Opacité', min: 0, max: 1, step: 0.05, default: '1' },
    ],
  },
];

const ICONE = (chemin: string) =>
  `<svg viewBox="0 0 24 24" width="32" height="32" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${chemin}</svg>`;

/** Blocs à glisser dans la page. Le bouton est un lien `a.bouton` (I4 : pas de `<button>`). */
export const BLOCS = [
  { id: 'section', label: 'Section', category: 'Mise en page', media: ICONE('<rect x="3" y="5" width="18" height="14" rx="1"/>'),
    content: '<section style="padding:48px 24px"><h2>Titre de la section</h2><p>Votre texte ici.</p></section>' },
  { id: 'colonnes-2', label: 'Deux colonnes', category: 'Mise en page', media: ICONE('<rect x="3" y="5" width="8" height="14"/><rect x="13" y="5" width="8" height="14"/>'),
    content: '<div style="display:flex;flex-wrap:wrap;gap:24px;padding:24px"><div style="flex:1;min-width:240px"><p>Colonne de gauche</p></div><div style="flex:1;min-width:240px"><p>Colonne de droite</p></div></div>' },
  { id: 'colonnes-3', label: 'Trois colonnes', category: 'Mise en page', media: ICONE('<rect x="2" y="5" width="6" height="14"/><rect x="9" y="5" width="6" height="14"/><rect x="16" y="5" width="6" height="14"/>'),
    content: '<div style="display:flex;flex-wrap:wrap;gap:24px;padding:24px"><div style="flex:1;min-width:180px"><p>Un</p></div><div style="flex:1;min-width:180px"><p>Deux</p></div><div style="flex:1;min-width:180px"><p>Trois</p></div></div>' },
  { id: 'grille', label: 'Grille', category: 'Mise en page', media: ICONE('<rect x="3" y="3" width="8" height="8"/><rect x="13" y="3" width="8" height="8"/><rect x="3" y="13" width="8" height="8"/><rect x="13" y="13" width="8" height="8"/>'),
    content: '<div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));gap:16px;padding:24px"><div style="padding:16px"><h3>Prestation</h3><p>Description</p></div><div style="padding:16px"><h3>Prestation</h3><p>Description</p></div><div style="padding:16px"><h3>Prestation</h3><p>Description</p></div></div>' },
  { id: 'separateur', label: 'Séparateur', category: 'Mise en page', media: ICONE('<line x1="3" y1="12" x2="21" y2="12"/>'), content: '<hr>' },
  { id: 'titre', label: 'Titre', category: 'Texte', media: ICONE('<path d="M6 4v16M18 4v16M6 12h12"/>'), content: '<h2>Votre titre</h2>' },
  { id: 'paragraphe', label: 'Paragraphe', category: 'Texte', media: ICONE('<path d="M4 6h16M4 10h16M4 14h16M4 18h10"/>'), content: '<p>Votre texte. Double-cliquez pour l\'écrire, sélectionnez un mot pour le mettre en gras ou en faire un lien.</p>' },
  { id: 'liste', label: 'Liste', category: 'Texte', media: ICONE('<circle cx="5" cy="7" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="17" r="1"/><path d="M9 7h11M9 12h11M9 17h11"/>'),
    content: '<ul><li>Premier point</li><li>Deuxième point</li><li>Troisième point</li></ul>' },
  { id: 'liste-numerotee', label: 'Liste numérotée', category: 'Texte', media: ICONE('<path d="M4 6h2v4M4 18h3l-3-3a1.5 1.5 0 1 1 3-1M10 7h10M10 12h10M10 17h10"/>'),
    content: '<ol><li>Étape un</li><li>Étape deux</li><li>Étape trois</li></ol>' },
  { id: 'citation', label: 'Citation', category: 'Texte', media: ICONE('<path d="M7 7h4v4H8l-1 4M15 7h4v4h-3l-1 4"/>'),
    content: '<blockquote style="margin:16px 0;padding:8px 16px;border-left:4px solid currentColor"><p>« Un avis de cliente. »</p><cite>Prénom</cite></blockquote>' },
  { id: 'tableau', label: 'Tableau', category: 'Texte', media: ICONE('<rect x="3" y="5" width="18" height="14"/><path d="M3 10h18M3 15h18M10 5v14"/>'),
    content: '<table style="width:100%;border-collapse:collapse"><thead><tr><th style="text-align:left;padding:8px;border-bottom:1px solid currentColor">Prestation</th><th style="text-align:left;padding:8px;border-bottom:1px solid currentColor">Prix</th></tr></thead><tbody><tr><td style="padding:8px">Coupe</td><td style="padding:8px">30 €</td></tr><tr><td style="padding:8px">Brushing</td><td style="padding:8px">25 €</td></tr></tbody></table>' },
  { id: 'lien', label: 'Lien', category: 'Texte', media: ICONE('<path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1"/>'),
    content: { type: 'link', content: 'Mon lien', attributes: { href: '#' } } },
  { id: 'bouton', label: 'Bouton', category: 'Texte', media: ICONE('<rect x="3" y="8" width="18" height="8" rx="4"/>'),
    content: '<a class="bouton" href="#" style="display:inline-block;padding:12px 24px;border-radius:999px;background-color:#2a6df4;color:#ffffff;text-decoration:none;font-weight:600">Prendre rendez-vous</a>' },
  { id: 'image', label: 'Image', category: 'Médias', media: ICONE('<rect x="3" y="5" width="18" height="14" rx="1"/><circle cx="9" cy="10" r="2"/><path d="M21 17l-6-6-8 8"/>'),
    content: { type: 'image', style: { 'max-width': '100%' }, activate: true } },
  { id: 'video-en-ligne', label: 'Vidéo YouTube ou Vimeo', category: 'Médias', media: ICONE('<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M10 9l5 3-5 3z"/>'),
    content: { type: 'video', provider: 'ytnc', videoId: '', style: { width: '100%', height: '360px' } } },
];

export const CANVAS_CSS = `
.gjs-selected { outline-offset: -2px; }
`;

/** Contenu d'un site neuf : un en-tête, une présentation, un contact (à modifier). */
export function pageDeDepart(nom: string): string {
  const n = nom.replace(/[<>&"]/g, '');
  return `<header style="padding:64px 24px;text-align:center"><h1>${n}</h1><p>Soins à domicile, sur rendez-vous.</p>`
    + '<a class="bouton" href="#contact" style="display:inline-block;padding:12px 24px;border-radius:999px;background-color:#2a6df4;color:#ffffff;text-decoration:none;font-weight:600">Prendre rendez-vous</a></header>'
    + '<section style="padding:48px 24px;max-width:960px;margin:0 auto"><h2>Mes prestations</h2><p>Présentez ici ce que vous proposez.</p></section>'
    + '<section id="contact" style="padding:48px 24px;max-width:960px;margin:0 auto"><h2>Contact</h2><p>Téléphone : …</p></section>';
}

