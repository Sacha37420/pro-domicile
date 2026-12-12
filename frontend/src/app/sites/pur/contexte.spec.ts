/**
 * `contexte.html` (I3) : id de chaque composant, 30 000 caractères au plus. Sous Node.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Noeud, contexteHtml, serialiser } from './contexte';

const page: Noeud[] = [
  { tag: 'h1', id: 'i1', attrs: { class: 'titre' }, enfants: ['Salon <Marie>'] },
  { tag: 'img', id: 'i2', attrs: { src: 'media:0f8fad5b-d9cb-469f-a165-70867728950e', alt: 'a"b' }, enfants: [] },
  { tag: 'video', id: 'i3', attrs: { controls: '' }, enfants: [] },
];

test('chaque composant porte son id, textes et attributs échappés', () => {
  assert.equal(contexteHtml(page),
    '<h1 id="i1" class="titre">Salon &lt;Marie&gt;</h1>\n<img id="i2" src="media:0f8fad5b-d9cb-469f-a165-70867728950e" alt="a&quot;b">\n<video id="i3" controls></video>');
});

test('un attribut id de la page ne remplace pas l’id d’éditeur', () => {
  assert.equal(serialiser({ tag: 'p', id: 'ccid', attrs: { id: 'autre' }, enfants: [] }), '<p id="ccid"></p>');
});

test('trop long : styles retirés puis textes raccourcis, ≤ 30 000', () => {
  const gros: Noeud[] = [];
  for (let i = 0; i < 300; i++) gros.push({ tag: 'p', id: `p${i}`, attrs: { style: 'color:red;'.repeat(5) }, enfants: ['mot '.repeat(40)] });
  const h = contexteHtml(gros);
  assert.ok(h.length <= 30000, String(h.length));
  assert.ok(h.includes('id="p299"'), 'tous les ids restent');
  assert.ok(!h.includes('style='));
});

test('énorme : coupé avec un commentaire, jamais au milieu d’une balise', () => {
  const gros: Noeud[] = [];
  for (let i = 0; i < 3000; i++) gros.push({ tag: 'div', id: `d${i}`, attrs: {}, enfants: [{ tag: 'span', id: `s${i}`, attrs: {}, enfants: ['x'] }] });
  const h = contexteHtml(gros);
  assert.ok(h.length <= 30000);
  assert.match(h, /<!-- page tronquée : \d+ caractères au total -->$/);
  const avant = h.slice(0, h.lastIndexOf('\n<!--'));
  assert.ok(avant.lastIndexOf('<') < avant.lastIndexOf('>'));
});
