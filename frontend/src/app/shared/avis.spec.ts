import { test } from 'node:test';
import assert from 'node:assert/strict';
import { avis, bilanFacture, bilanLien } from './avis';

const O = 'https://lab.example.org';
const ECHEC = { message: 'Aucun compte.', manage_url: '/oauth-hub/email', manage_label: 'Régler' };

test('avis : lien suivi seulement sous /oauth-hub/', () => {
  assert.deepEqual(avis('Non.', ECHEC, O), { texte: 'Non.', lien: { href: `${O}/oauth-hub/email`, libelle: 'Régler' } });
  for (const manage_url of [undefined, null, 3, 'https://ailleurs.example/oauth-hub/', '/oauth-hub/../storage/', 'javascript:x']) {
    assert.equal(avis('Non.', { manage_url }, O).lien, null);
  }
  assert.equal(avis('Non.', null, O).lien, null);
});

test('facture : « envoyée » seulement si le serveur le dit', () => {
  const r = { numero: 'F-1', statut: 'emise', message: '' };
  assert.deepEqual(bilanFacture(r, false, O), { fait: 'Facture F-1 émise.', avis: null });
  assert.deepEqual(bilanFacture({ ...r, statut: 'envoyee' }, true, O), { fait: 'Facture F-1 envoyée.', avis: null });
  const b = bilanFacture({ ...r, ...ECHEC }, true, O);
  assert.equal(b.fait, '');
  assert.equal(b.avis?.texte, 'Facture F-1 émise, mais pas envoyée. Aucun compte.');
  assert.ok(b.avis?.lien);
  const pdf = bilanFacture({ ...r, message: 'PDF non déposé.' }, false, O);
  assert.deepEqual(pdf, { fait: 'Facture F-1 émise.', avis: { texte: 'PDF non déposé.', lien: null } });
});

test('lien de paiement : créé, envoyé, ou créé sans être envoyé', () => {
  assert.equal(bilanLien({ envoye_le: '2026-12-31' }, true, O).fait, 'Lien créé et envoyé au client.');
  assert.equal(bilanLien({ envoye_le: null }, false, O).avis, null);
  const b = bilanLien({ envoye_le: null, ...ECHEC }, true, O);
  assert.equal(b.fait, '');
  assert.equal(b.avis?.texte, 'Lien créé, mais pas envoyé au client. Aucun compte.');
  assert.ok(b.avis?.lien);
});
