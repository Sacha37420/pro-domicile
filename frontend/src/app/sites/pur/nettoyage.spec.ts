/**
 * Nettoyage I4, joué sous Node avec jsdom : `bash tests-node.sh` (dossier frontend).
 * La table `cas-nettoyage.json` est la liste commune (mêmes entrées, même verdict que le serveur).
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import createDOMPurify from 'dompurify';
import { JSDOM } from 'jsdom';
import cas from './cas-nettoyage.json';
import { creerNettoyeur, declarationPermise, desechapperCss, filtrerCss, filtrerDeclarations, iframePermise, urlPermise } from './nettoyage';

const fenetre = new JSDOM('<!DOCTYPE html><body></body>').window;
const n = creerNettoyeur(createDOMPurify(fenetre as unknown as Window & typeof globalThis));

for (const c of cas.cas) {
  test(`HTML — ${c.nom}`, () => {
    const { html } = n.html(c.entree);
    for (const g of c.garde) assert.ok(html.includes(g), `« ${g} » devait rester dans : ${html}`);
    for (const r of c.retire) assert.ok(!html.includes(r), `« ${r} » devait disparaître de : ${html}`);
  });
}

for (const c of cas.css) {
  test(`CSS — ${c.nom}`, () => {
    const { css } = n.css(c.entree);
    for (const g of c.garde) assert.ok(css.includes(g), `« ${g} » devait rester dans : ${css}`);
    for (const r of c.retire) assert.ok(!css.includes(r), `« ${r} » devait disparaître de : ${css}`);
  });
}

test('hors brouillon, data-gjs-* est retiré', () => {
  assert.equal(n.html('<div data-gjs-type="text">x</div>', false).html, '<div>x</div>');
});

test('ce qui est retiré est listé', () => {
  const r = n.html('<p onclick="x()">a</p><script>b</script>');
  assert.ok(r.retire.includes('onclick'), r.retire.join(','));
  assert.ok(r.retire.includes('<script>'), r.retire.join(','));
});

test("l'état d'un appel ne déborde pas sur le suivant", () => {
  n.html('<p onclick="x()">a</p>');
  assert.deepEqual(n.html('<p>b</p>').retire, []);
});

test('urlPermise : table des schémas', () => {
  const oui: [string, string][] = [
    ['https://x.fr', 'src'], ['http://x.fr', 'href'], ['mailto:a@b.fr', 'href'], ['tel:+33', 'href'], ['#a', 'href'],
    ['page.html', 'href'], ['assets/a.png', 'src'], ['/racine.png', 'src'],
    ['media:0F8FAD5B-D9CB-469F-A165-70867728950E', 'src'],
  ];
  const non: [string, string][] = [
    ['http://x.fr/a.png', 'src'], ['javascript:alert(1)', 'href'], [' JaVaScRiPt:alert(1)', 'href'], ['data:text/html,x', 'href'],
    ['blob:https://x/1', 'src'], ['vbscript:x', 'href'], ['//evil/x', 'src'], ['../x', 'href'], ['a/%2e%2e/b', 'href'],
    ['a\\b', 'href'], ['media:x', 'src'], ['', 'href'], ['ftp://x', 'href'], ['https:\\\\evil', 'href'],
  ];
  for (const [u, a] of oui) assert.equal(urlPermise(u, a), true, u);
  for (const [u, a] of non) assert.equal(urlPermise(u, a), false, u);
});

test('iframe : trois préfixes seulement', () => {
  assert.equal(iframePermise('https://www.youtube.com/embed/x'), true);
  assert.equal(iframePermise('https://www.youtube.com/watch?v=x'), false);
  assert.equal(iframePermise('https://player.vimeo.com/video/1/../../evil'), false);
});

test('déclarations CSS', () => {
  assert.equal(declarationPermise('color', 'red'), 'color:red');
  assert.equal(declarationPermise('scroll-behavior', 'smooth'), 'scroll-behavior:smooth');
  assert.equal(declarationPermise('background', 'url(https://x.fr/a.png) no-repeat'), 'background:url(https://x.fr/a.png) no-repeat');
  assert.equal(declarationPermise('background', 'url(http://x.fr/a.png)'), null);
  assert.equal(declarationPermise('background', 'url(a.png), url(javascript:x)'), null);
  assert.equal(declarationPermise('color', 'red</style>'), null);
  assert.equal(declarationPermise('font-family', '"Georgia", serif'), 'font-family:"Georgia", serif');
  assert.equal(declarationPermise('co lor', 'red'), null);
  assert.equal(declarationPermise('background', '\\75rl(https://x.fr/a.png)'), null);
  assert.equal(desechapperCss('\\75 rl('), 'url(');
});

test('CSS : accolades orphelines et règle non fermée', () => {
  assert.equal(filtrerCss('}.a{color:red'), '.a{color:red}');
  assert.equal(filtrerCss('/* x */.a{color:red/* y */}'), '.a{color:red}');
  assert.equal(filtrerCss('@namespace x url(y);@page{margin:0}.a{color:red}'), '.a{color:red}');
});

// ─── Table commune du serveur (PB, `backend/api/tests/nettoyage_cas.json`, copiée telle quelle) ──
import casPb from './nettoyage_cas_pb.json';

for (const c of casPb.cas) {
  test(`table PB — ${c.contexte} — ${c.nom}`, () => {
    let sortie: string;
    let retire: string[];
    if (c.contexte === 'html') ({ html: sortie, retire } = n.html(c.entree));
    else if (c.contexte === 'css') ({ css: sortie, retire } = n.css(c.entree));
    else { retire = []; sortie = filtrerDeclarations(c.entree, retire); }
    const bas = sortie.toLowerCase();
    for (const g of c.doit_contenir) assert.ok(bas.includes(g.toLowerCase()), `« ${g} » devait rester dans : ${sortie}`);
    for (const r of c.ne_doit_pas_contenir) assert.ok(!bas.includes(r.toLowerCase()), `« ${r} » devait disparaître de : ${sortie}`);
    assert.equal(retire.length > 0 ? 'retire' : 'garde', c.verdict, `verdict (retiré : ${retire.join(', ')}) — sortie : ${sortie}`);
  });
}
