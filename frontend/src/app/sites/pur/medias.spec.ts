/**
 * Références `media:<uuid>` ⇄ `blob:` (I5), sous Node : `bash tests-node.sh`.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TableMedias, htmlMedia, refsMedias } from './medias';

const A = '0f8fad5b-d9cb-469f-a165-70867728950e';
const B = '1f8fad5b-d9cb-469f-a165-70867728950e';
const BA = 'blob:https://lab.example.org/6f1c1c4e-0000-4000-8000-000000000001';
const BB = 'blob:https://lab.example.org/6f1c1c4e-0000-4000-8000-000000000002';

test('refsMedias : uniques, minuscules, dans l’ordre', () => {
  const t = `<img src="media:${A}"><div style="background:url(media:${B.toUpperCase()})"></div><a href="media:${A}">x</a> media:pas-un-uuid`;
  assert.deepEqual(refsMedias(t), [A, B]);
  assert.deepEqual(refsMedias(''), []);
});

test('aller-retour HTML, CSS et JSON du projet', () => {
  const t = new TableMedias();
  t.poser(A, BA);
  t.poser(B, BB);
  const html = `<img src="media:${A}"><video src="media:${B}" poster="media:${A}"></video>`;
  const css = `#i1{background-image:url("media:${A}")}#i2{background:url(media:${B}) no-repeat}`;
  const projet = JSON.stringify({ pages: [{ component: { attributes: { src: `media:${A}` } } }], styles: css });
  for (const texte of [html, css, projet]) {
    const affiche = t.versBlob(texte);
    assert.ok(!affiche.includes('media:'), affiche);
    const { texte: retour, inconnues } = t.versMedia(affiche);
    assert.equal(retour, texte);
    assert.equal(inconnues, 0);
  }
  assert.equal(t.versBlob(`<img src="media:${A}">`), `<img src="${BA}">`);
  assert.equal(t.versBlob(`url(${'media:' + A})`), `url(${BA})`);
});

test('média non chargé : la référence reste media:', () => {
  const t = new TableMedias();
  assert.equal(t.versBlob(`<img src="media:${A}">`), `<img src="media:${A}">`);
});

test('blob: inconnue retirée à l’enregistrement', () => {
  const t = new TableMedias();
  t.poser(A, BA);
  const r = t.versMedia(`<img src="blob:https://evil/x"><img src="${BA}"><i style="background:url(blob:https://lab/y)"></i>`);
  assert.equal(r.texte, `<img src=""><img src="media:${A}"><i style="background:url()"></i>`);
  assert.equal(r.inconnues, 2);
});

test('oublier rend la blob: à révoquer et ne la reconnaît plus', () => {
  const t = new TableMedias();
  t.poser(A, BA);
  assert.equal(t.oublier(A), BA);
  assert.equal(t.versMedia(BA).texte, '');
  assert.equal(t.connu(A), false);
});

test('reposer un média remplace son ancienne blob:', () => {
  const t = new TableMedias();
  t.poser(A, BA);
  t.poser(A, BB);
  assert.equal(t.id(BA), undefined);
  assert.equal(t.id(BB), A);
});

test('htmlMedia par type', () => {
  assert.equal(htmlMedia({ id: A, nom: 'mon_salon.webp', mime: 'image/webp' }), `<img src="media:${A}" alt="mon salon" style="max-width:100%;height:auto">`);
  assert.match(htmlMedia({ id: A, nom: 'v.webm', mime: 'video/webm' })!, /^<video src="media:/);
  assert.match(htmlMedia({ id: A, nom: 'a.ogg', mime: 'audio/ogg' })!, /^<audio src="media:/);
  assert.match(htmlMedia({ id: A, nom: 'Tarifs.pdf', mime: 'application/pdf' })!, />Tarifs \(PDF\)<\/a>$/);
  assert.equal(htmlMedia({ id: A, nom: 'x.svg', mime: 'image/svg+xml' })?.startsWith('<img'), true, 'le serveur refuse le SVG ; le nettoyage garde la balise img');
  assert.equal(htmlMedia({ id: A, nom: 'x.zip', mime: 'application/zip' }), null);
  assert.equal(htmlMedia({ id: A, nom: 'x.jpg', mime: 'image/jpeg' }, '<b>"x"</b>'), `<img src="media:${A}" alt="&lt;b&gt;&quot;x&quot;&lt;/b&gt;" style="max-width:100%;height:auto">`);
});
