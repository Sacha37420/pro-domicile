/**
 * Boucle de l'assistant (I3) : 8 tours au plus, résultats renvoyés en `role: "tool"`, historique
 * tronqué. Sous Node : `bash tests-node.sh`.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MessageIA, ReponseIA, lancerDemande, tronquer } from './boucle';
import { AppelOutil } from './outils';

const outil = (i: number): AppelOutil => ({ id: `appel-${i}`, name: 'supprimer', arguments: { cible: `x${i}` } });

test('sans appel d’outil : un tour, fin « reponse »', async () => {
  const envoyes: MessageIA[][] = [];
  const fin = await lancerDemande({
    historique: [],
    demande: 'Bonjour',
    appeler: async m => { envoyes.push(m); return { content: 'Bonjour !', tool_calls: [], finish_reason: 'stop' }; },
    appliquer: async () => { throw new Error('jamais'); },
  });
  assert.equal(fin.fin, 'reponse');
  assert.equal(fin.tours, 1);
  assert.deepEqual(envoyes[0], [{ role: 'user', content: 'Bonjour' }]);
  assert.deepEqual(fin.messages.at(-1), { role: 'assistant', content: 'Bonjour !' });
});

test('les résultats repartent en role: tool, un par appel, puis la boucle relance', async () => {
  const envoyes: MessageIA[][] = [];
  const reponses: ReponseIA[] = [
    { content: null, tool_calls: [outil(1), outil(2)], finish_reason: 'tool_calls' },
    { content: 'Fait.', tool_calls: [], finish_reason: 'stop' },
  ];
  const appliques: number[] = [];
  const fin = await lancerDemande({
    historique: [{ role: 'user', content: 'avant' }, { role: 'assistant', content: 'ok' }],
    demande: 'Supprime x1 et x2',
    appeler: async m => { envoyes.push(structuredClone(m)); return reponses.shift()!; },
    appliquer: async (appels, numero) => { appliques.push(numero); return [{ ok: true }, { ok: false, erreur: 'Cible inconnue' }]; },
  });
  assert.equal(fin.fin, 'reponse');
  assert.equal(fin.tours, 2);
  assert.deepEqual(appliques, [1], 'une réponse = un appel à appliquer (un pas d’annulation)');
  assert.deepEqual(envoyes[1].slice(-3), [
    { role: 'assistant', content: null, tool_calls: [outil(1), outil(2)] },
    { role: 'tool', tool_call_id: 'appel-1', content: '{"ok":true}' },
    { role: 'tool', tool_call_id: 'appel-2', content: '{"ok":false,"erreur":"Cible inconnue"}' },
  ]);
});

test('au plus 8 tours par demande', async () => {
  let appels = 0;
  let appliques = 0;
  const fin = await lancerDemande({
    historique: [],
    demande: 'Boucle sans fin',
    appeler: async () => { appels++; return { content: null, tool_calls: [outil(appels)], finish_reason: 'tool_calls' }; },
    appliquer: async () => { appliques++; return [{ ok: true }]; },
  });
  assert.equal(appels, 8);
  assert.equal(appliques, 8);
  assert.equal(fin.tours, 8);
  assert.equal(fin.fin, 'limite');
  assert.equal(fin.messages.filter(m => m.role === 'assistant').length, 8);
  assert.equal(fin.messages.at(-1)!.role, 'tool');
});

test('maxTours ne dépasse jamais 8', async () => {
  let appels = 0;
  await lancerDemande({
    historique: [], demande: 'x', maxTours: 50,
    appeler: async () => { appels++; return { content: null, tool_calls: [outil(appels)], finish_reason: 'tool_calls' }; },
    appliquer: async () => [{ ok: true }],
  });
  assert.equal(appels, 8);
});

test('arrêt demandé : les appels en attente ne sont pas joués', async () => {
  let stop = false;
  let appliques = 0;
  const fin = await lancerDemande({
    historique: [], demande: 'x',
    appeler: async () => { stop = true; return { content: null, tool_calls: [outil(1)], finish_reason: 'tool_calls' }; },
    appliquer: async () => { appliques++; return [{ ok: true }]; },
    arrete: () => stop,
  });
  assert.equal(fin.fin, 'arrete');
  assert.equal(appliques, 0);
  assert.deepEqual(fin.messages.at(-1), { role: 'tool', tool_call_id: 'appel-1', content: '{"ok":false,"erreur":"Arrêté par l\'utilisateur."}' });
});

test('erreur du serveur : fin « erreur », la conversation est rendue', async () => {
  const err = { status: 409, error: { code: 'ai_not_ready', detail: 'x' } };
  const fin = await lancerDemande({
    historique: [], demande: 'x',
    appeler: async () => { throw err; },
    appliquer: async () => [],
  });
  assert.equal(fin.fin, 'erreur');
  assert.equal(fin.erreur, err);
  assert.equal(fin.tours, 0);
});

test('tronquer : 40 messages au plus, commence par un message utilisateur', () => {
  const m: MessageIA[] = [];
  for (let i = 0; i < 30; i++) {
    m.push({ role: 'user', content: `q${i}` });
    m.push({ role: 'assistant', content: null, tool_calls: [outil(i)] });
    m.push({ role: 'tool', tool_call_id: `appel-${i}`, content: '{"ok":true}' });
  }
  const t = tronquer(m);
  assert.ok(t.length <= 40);
  assert.equal(t[0].role, 'user');
  assert.deepEqual(t.at(-1), m.at(-1));
});

test('tronquer : 60 000 caractères au plus', () => {
  const gros = 'x'.repeat(25000);
  const m: MessageIA[] = [
    { role: 'user', content: gros }, { role: 'assistant', content: gros },
    { role: 'user', content: gros }, { role: 'assistant', content: 'ok' }, { role: 'user', content: 'dernier' },
  ];
  const t = tronquer(m);
  assert.ok(t.reduce((s, x) => s + JSON.stringify(x).length, 0) <= 60000);
  assert.equal(t[0].role, 'user');
  assert.equal(t.at(-1)!.content, 'dernier');
});
