/**
 * Exécuteur des outils de l'assistant (I3) sur un faux éditeur, sous Node : `bash tests-node.sh`.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import createDOMPurify from 'dompurify';
import { JSDOM } from 'jsdom';
import { creerNettoyeur } from './nettoyage';
import { AppelOutil, OUTILS, executerOutil, executerReponse, libelleAppel } from './outils';
import { FauxEditeur } from './faux-editeur';

const n = creerNettoyeur(createDOMPurify(new JSDOM('').window as unknown as Window & typeof globalThis));
const IMG = '0f8fad5b-d9cb-469f-a165-70867728950e';
const VID = '1f8fad5b-d9cb-469f-a165-70867728950e';
const AUD = '2f8fad5b-d9cb-469f-a165-70867728950e';
const PDF = '3f8fad5b-d9cb-469f-a165-70867728950e';
const medias = [
  { id: IMG, nom: 'salon-coiffure.jpg', mime: 'image/jpeg' },
  { id: VID, nom: 'demo.mp4', mime: 'video/mp4' },
  { id: AUD, nom: 'voix.mp3', mime: 'audio/mpeg' },
  { id: PDF, nom: 'tarifs.pdf', mime: 'application/pdf' },
];
let k = 0;
const appel = (name: string, args: Record<string, unknown> | string): AppelOutil => ({ id: `c${++k}`, name, arguments: args });
const run = (ed: FauxEditeur, name: string, args: Record<string, unknown> | string) => executerOutil(ed, n, appel(name, args));

test('la liste des outils est celle du contrat', () => {
  assert.deepEqual([...OUTILS], ['ajouter', 'remplacer', 'modifier_texte', 'modifier_style', 'modifier_attributs',
    'deplacer', 'supprimer', 'inserer_media', 'page', 'meta']);
});

test('chaque outil, avec une cible inconnue ⇒ {ok:false}', () => {
  const ed = new FauxEditeur(medias);
  const cas: [string, Record<string, unknown>][] = [
    ['ajouter', { html: '<p>x</p>', cible: 'inconnu', position: 'fin' }],
    ['remplacer', { cible: 'inconnu', html: '<p>x</p>' }],
    ['modifier_texte', { cible: 'inconnu', texte: 'x' }],
    ['modifier_style', { cible: 'inconnu', styles: { color: 'red' }, ecran: 'tous' }],
    ['modifier_attributs', { cible: 'inconnu', attributs: { title: 'x' } }],
    ['deplacer', { cible: 'inconnu', vers: 'section', position: 'fin' }],
    ['deplacer', { cible: 'para', vers: 'inconnu', position: 'fin' }],
    ['supprimer', { cible: 'inconnu' }],
    ['inserer_media', { media_id: IMG, cible: 'inconnu', position: 'fin' }],
  ];
  for (const [nom, a] of cas) {
    const r = run(ed, nom, a);
    assert.equal(r.ok, false, nom);
    assert.match(r.erreur ?? '', /inconnue|n'existe pas/, nom);
  }
  assert.deepEqual(ed.journal, [], "rien n'a été joué");
});

test('outil inconnu ⇒ {ok:false}', () => {
  const r = run(new FauxEditeur(), 'executer_script', { code: 'x' });
  assert.deepEqual(r, { ok: false, erreur: 'Outil inconnu : « executer_script ».' });
});

test('ajouter : nettoyé, positions, null ⇒ fin de page', () => {
  const ed = new FauxEditeur();
  const r = run(ed, 'ajouter', { html: '<p onclick="x()">Bonjour<script>alert(1)</script></p>', cible: null, position: 'fin' });
  assert.equal(r.ok, true);
  assert.ok(r.id);
  assert.equal(ed.journal[0], 'inserer null fin <p>Bonjour</p>');
  assert.equal(ed.racine.enfants.at(-1)!.id, r.id);
  assert.equal(run(ed, 'ajouter', { html: '<p>a</p>', cible: 'para', position: 'avant' }).ok, true);
  assert.equal(ed.racine.enfants[1].enfants[0].tag, 'fragment');
  assert.equal(run(ed, 'ajouter', { html: '<p>a</p>', cible: 'section', position: 'debut' }).ok, true);
  assert.equal(run(ed, 'ajouter', { html: '<p>a</p>', cible: 'image', position: 'fin' }).ok, false, 'img ne contient rien');
  assert.equal(run(ed, 'ajouter', { html: '<p>a</p>', cible: 'racine', position: 'avant' }).ok, false);
  assert.equal(run(ed, 'ajouter', { html: '<p>a</p>', cible: 'para', position: 'dessus' }).ok, false);
  assert.equal(run(ed, 'ajouter', { html: '<script>alert(1)</script>', cible: null }).ok, false, 'vide après nettoyage');
  assert.equal(run(ed, 'ajouter', { cible: null }).ok, false);
});

test('arguments reçus en chaîne JSON', () => {
  const ed = new FauxEditeur();
  assert.equal(run(ed, 'ajouter', JSON.stringify({ html: '<p>a</p>', cible: null, position: 'fin' })).ok, true);
  assert.equal(run(ed, 'ajouter', '{pas du json').ok, false);
});

test('remplacer', () => {
  const ed = new FauxEditeur();
  const r = run(ed, 'remplacer', { cible: 'titre', html: '<h2>Nouveau</h2><img src=x onerror=alert(1)>' });
  assert.equal(r.ok, true);
  assert.equal(ed.journal[0], 'remplacer titre <h2>Nouveau</h2><img src="x">');
  assert.equal(ed.existe('titre'), false);
  assert.equal(run(ed, 'remplacer', { cible: 'racine', html: '<p>x</p>' }).ok, false);
});

test('modifier_texte : texte brut', () => {
  const ed = new FauxEditeur();
  assert.deepEqual(run(ed, 'modifier_texte', { cible: 'titre', texte: '<b>Salon</b>' }), { ok: true, id: 'titre' });
  assert.equal(ed.journal[0], 'texte titre <b>Salon</b>', 'le port reçoit le texte, il l\'échappe lui-même');
  assert.equal(run(ed, 'modifier_texte', { cible: 'image', texte: 'x' }).ok, false);
  assert.equal(run(ed, 'modifier_texte', { cible: 'titre' }).ok, false);
});

test('modifier_style : écrans, valeurs nettoyées, refus', () => {
  const ed = new FauxEditeur();
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { display: 'grid', 'grid-template-columns': 'repeat(3, 1fr)', gap: '16px', 'z-index': 4 }, ecran: 'tous' }).ok, true);
  assert.deepEqual(ed.styles['tous#section'], { display: 'grid', 'grid-template-columns': 'repeat(3, 1fr)', gap: '16px', 'z-index': '4' });
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { 'font-size': '14px' }, ecran: 'mobile' }).ok, true);
  assert.deepEqual(ed.styles['mobile#section'], { 'font-size': '14px' });
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { color: null } }).ok, true, 'null retire la propriété');
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { 'background-image': `url(media:${IMG})` } }).ok, true);
  const refus = run(ed, 'modifier_style', { cible: 'section', styles: { color: 'red', background: 'url(javascript:alert(1))' } });
  assert.equal(refus.ok, false);
  assert.match(refus.erreur!, /background/);
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { width: 'expression(1)' } }).ok, false);
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: { color: 'red' }, ecran: 'montre' }).ok, false);
  assert.equal(run(ed, 'modifier_style', { cible: 'section', styles: 'color:red' }).ok, false);
});

test('modifier_attributs : liste fermée, URL vérifiées, noopener', () => {
  const ed = new FauxEditeur();
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { alt: 'Salon', width: '300', src: `media:${IMG}` } }).ok, true);
  assert.deepEqual(ed.racine.enfants[2].attrs, { src: `media:${IMG}`, alt: 'Salon', width: '300' });
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { onerror: 'x' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { style: 'color:red' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { src: 'javascript:alert(1)' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { src: 'http://x.fr/a.png' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'para', attributs: { href: 'http://x.fr/' } }).ok, true, 'http pour href');
  assert.equal(run(ed, 'modifier_attributs', { cible: 'para', attributs: { target: '_blank' } }).ok, true);
  assert.equal(ed.racine.enfants[1].enfants[0].attrs['rel'], 'noopener');
  assert.equal(run(ed, 'modifier_attributs', { cible: 'cadre', attributs: { src: 'https://evil.example/' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'cadre', attributs: { src: 'https://player.vimeo.com/video/1' } }).ok, true);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { controls: true, loop: false } }).ok, true);
  assert.equal(ed.racine.enfants[2].attrs['controls'], '');
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { alt: null } }).ok, true);
  assert.equal('alt' in ed.racine.enfants[2].attrs, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { class: 'a"><script>' } }).ok, false);
  assert.equal(run(ed, 'modifier_attributs', { cible: 'image', attributs: { width: '10em' } }).ok, false);
});

test('deplacer', () => {
  const ed = new FauxEditeur();
  assert.equal(run(ed, 'deplacer', { cible: 'titre', vers: 'para', position: 'apres' }).ok, true);
  assert.deepEqual(ed.racine.enfants[0].enfants.map(e => e.id), ['para', 'titre']);
  assert.equal(run(ed, 'deplacer', { cible: 'section', vers: 'para', position: 'fin' }).ok, false, 'dans lui-même');
  assert.equal(run(ed, 'deplacer', { cible: 'racine', vers: 'para', position: 'fin' }).ok, false);
  assert.equal(run(ed, 'deplacer', { cible: 'para', vers: 'image', position: 'debut' }).ok, false);
});

test('supprimer', () => {
  const ed = new FauxEditeur();
  assert.deepEqual(run(ed, 'supprimer', { cible: 'para' }), { ok: true });
  assert.equal(ed.existe('para'), false);
  assert.equal(run(ed, 'supprimer', { cible: 'racine' }).ok, false);
});

test('inserer_media : image, vidéo, audio, PDF ; média inconnu', () => {
  const ed = new FauxEditeur(medias);
  assert.equal(run(ed, 'inserer_media', { media_id: IMG, cible: null, position: 'fin', alt: 'Le salon' }).ok, true);
  assert.equal(ed.journal.at(-1), `inserer null fin <img src="media:${IMG}" alt="Le salon" style="max-width:100%;height:auto">`);
  run(ed, 'inserer_media', { media_id: VID, cible: 'section', position: 'debut' });
  assert.equal(ed.journal.at(-1), `inserer section debut <video src="media:${VID}" controls="" style="max-width:100%"></video>`);
  run(ed, 'inserer_media', { media_id: AUD, cible: 'para', position: 'apres' });
  assert.equal(ed.journal.at(-1), `inserer para apres <audio src="media:${AUD}" controls=""></audio>`);
  run(ed, 'inserer_media', { media_id: PDF, cible: null });
  assert.equal(ed.journal.at(-1), `inserer null fin <a href="media:${PDF}" target="_blank" rel="noopener">tarifs (PDF)</a>`);
  assert.equal(run(ed, 'inserer_media', { media_id: IMG, alt: '"><script>alert(1)</script>' }).ok, true);
  assert.ok(!ed.journal.at(-1)!.includes('<script>'));
  const inconnu = run(ed, 'inserer_media', { media_id: '9f8fad5b-d9cb-469f-a165-70867728950e', cible: null });
  assert.equal(inconnu.ok, false);
  assert.match(inconnu.erreur!, /Média inconnu/);
  assert.equal(run(ed, 'inserer_media', { cible: null }).ok, false);
});

test('page : creer, ouvrir, renommer', () => {
  const ed = new FauxEditeur();
  assert.deepEqual(run(ed, 'page', { action: 'creer', chemin: 'tarifs.html', titre: 'Tarifs' }), { ok: true, id: 'tarifs.html' });
  assert.equal(run(ed, 'page', { action: 'creer', chemin: 'tarifs.html' }).ok, false, 'existe déjà');
  assert.equal(run(ed, 'page', { action: 'creer', chemin: '../x.html' }).ok, false);
  assert.equal(run(ed, 'page', { action: 'creer', chemin: 'Tarifs.HTML' }).ok, false);
  assert.equal(run(ed, 'page', { action: 'ouvrir', chemin: 'tarifs.html' }).ok, true);
  assert.equal(ed.courante, 'tarifs.html');
  assert.equal(run(ed, 'page', { action: 'ouvrir', chemin: 'absente.html' }).ok, false);
  assert.equal(run(ed, 'page', { action: 'renommer', chemin: 'tarifs.html', titre: 'Nos tarifs' }).ok, true);
  assert.equal(ed.pagesListe['tarifs.html'], 'Nos tarifs');
  assert.equal(run(ed, 'page', { action: 'renommer', chemin: 'tarifs.html' }).ok, false);
  assert.equal(run(ed, 'page', { action: 'supprimer', chemin: 'tarifs.html' }).ok, false);
  for (let i = ed.pages().length; i < 30; i++) ed.creerPage(`p${i}.html`, 'x');
  assert.equal(run(ed, 'page', { action: 'creer', chemin: 'trop.html' }).ok, false, '30 pages au plus');
});

test('meta', () => {
  const ed = new FauxEditeur();
  assert.equal(run(ed, 'meta', { titre: 'Coiffure à domicile', description: 'Lyon et alentours', langue: 'fr' }).ok, true);
  assert.deepEqual(ed.metas, { titre: 'Coiffure à domicile', description: 'Lyon et alentours', langue: 'fr' });
  assert.equal(run(ed, 'meta', { titre: 'x'.repeat(121) }).ok, false);
  assert.equal(run(ed, 'meta', { description: 'x'.repeat(301) }).ok, false);
  assert.equal(run(ed, 'meta', { langue: 'français' }).ok, false);
  assert.equal(run(ed, 'meta', {}).ok, false);
});

test("une erreur n'arrête pas les appels suivants d'une réponse", () => {
  const ed = new FauxEditeur();
  const res = executerReponse(ed, n, [
    appel('supprimer', { cible: 'inconnu' }),
    appel('modifier_texte', { cible: 'titre', texte: 'Salon' }),
  ]);
  assert.deepEqual(res.map(r => r.ok), [false, true]);
});

test('une exception imprévue du port devient {ok:false}', () => {
  const ed = new FauxEditeur();
  ed.supprimer = () => { throw new TypeError('boum'); };
  assert.deepEqual(run(ed, 'supprimer', { cible: 'para' }), { ok: false, erreur: "L'éditeur a refusé cette action." });
});

test('libellés lisibles', () => {
  assert.equal(libelleAppel(appel('modifier_style', { cible: 'a', ecran: 'mobile' })), 'Style modifié (a) — mobile');
  assert.equal(libelleAppel(appel('page', { action: 'creer', chemin: 'x.html' })), 'Page créée : x.html');
});
