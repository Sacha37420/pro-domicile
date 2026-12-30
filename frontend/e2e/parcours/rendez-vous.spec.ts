import { test, expect, type Page } from '@playwright/test';
import { type Appel, jour, ouvrirAvecApi } from './api';
import { ouvrir, surveiller, unique } from './outils';

test.use({ timezoneId: 'Europe/Paris', locale: 'fr-FR' });

/** Valeur affichée en face d'un intitulé (listes « Attendu TTC : 45,00 € »). */
const valeur = (page: Page, intitule: string) =>
  page.locator('dt').filter({ hasText: new RegExp(`^\\s*${intitule}\\s*$`) }).locator('xpath=following-sibling::dd[1]');
const statut = (page: Page) => page.locator('.page-header .badge');

/** Assistant de démarrage passé, avance de 30 % en arrhes : idempotent, chaque test le refait. */
const profil = (api: Appel) => api('PUT', 'profil/', {
  etape_assistant: 4, avance_mode_defaut: 'pourcentage', avance_valeur_defaut: '30', avance_nature_defaut: 'arrhes',
});

async function rendezVous(api: Appel, delta: number, prix: string, champs: object = {}) {
  const prestation = unique('Soin');
  const client = await api('POST', 'clients/', { prenom: 'Alice', nom: unique('Cliente') });
  const p = await api('POST', 'prestations/', { nom: prestation, duree_minutes: 60, prix_ttc: prix, taux_tva: '20' });
  const rdv = await api<{ id: number; code_reference: string }>('POST', 'rdv/', {
    client: client.id, debut: `${jour(delta)}T14:00:00+01:00`, prestations: [{ prestation: p.id }], qualifier: true, ...champs,
  });
  return { ...rdv, prestation };
}

test('un nouveau client prend rendez-vous : la fin, le montant et l’avance se calculent seuls', async ({ page }) => {
  const surveillance = surveiller(page);
  const api = await ouvrirAvecApi(page);
  await profil(api);
  const nom = unique('Martin');
  const prestation = unique('Coupe');

  await ouvrir(page, 'clients');
  await page.getByRole('button', { name: 'Nouveau client' }).click();
  await page.getByLabel('Prénom', { exact: true }).fill('Jeanne');
  await page.getByLabel('Nom', { exact: true }).fill(nom);
  await page.getByRole('button', { name: 'Créer', exact: true }).click();
  await expect(page.getByRole('heading', { name: `Jeanne ${nom}` })).toBeVisible();

  await ouvrir(page, 'prestations');
  await page.getByRole('button', { name: 'Nouvelle prestation' }).click();
  await page.getByLabel('Nom', { exact: true }).fill(prestation);
  await page.getByLabel('Durée (min)').fill('60');
  await page.getByLabel('Prix TTC (€)').fill('45');
  await page.getByRole('button', { name: 'Créer', exact: true }).click();
  await expect(page.getByRole('heading', { name: prestation })).toBeVisible();

  await ouvrir(page, 'agenda');
  await page.getByRole('button', { name: 'Nouveau rendez-vous', exact: true }).click();
  await page.getByLabel('Client', { exact: true }).selectOption({ label: `Jeanne ${nom}` });
  await page.getByLabel('Prestation', { exact: true }).selectOption({ label: `${prestation} (60 min)` });
  await page.getByLabel('Début', { exact: true }).fill(`${jour(1)}T10:00`);
  await page.getByRole('button', { name: 'Enregistrer', exact: true }).click();

  // La fin découle de la durée, l'avance du profil : 30 % de 45 €.
  await expect(page).toHaveURL(/\/rdv\/\d+$/);
  await expect(page.getByLabel('Fin', { exact: true })).toHaveValue(`${jour(1)}T11:00`);
  await expect(valeur(page, 'Attendu TTC')).toHaveText('45,00 €');
  await expect(valeur(page, 'Avance demandée')).toHaveText('13,50 € arrhes');

  // Saisi par le professionnel, il est qualifié d'emblée : aucun second geste.
  await expect(statut(page)).toHaveText('Prévu');
  await expect(page.getByRole('button', { name: 'Qualifier', exact: true })).toHaveCount(0);

  // Relu du serveur, pas gardé par l'écran.
  await page.reload();
  await expect(page.getByRole('heading', { name: `Jeanne ${nom}` })).toBeVisible();
  await expect(statut(page)).toHaveText('Prévu');
  await expect(page.getByRole('row').filter({ hasText: prestation })).toContainText('45,00 €');
  await expect(valeur(page, 'Avance demandée')).toHaveText('13,50 € arrhes');

  // Il peut aussi remettre la qualification à plus tard, puis la faire depuis la fiche.
  await ouvrir(page, 'agenda');
  await page.getByRole('button', { name: 'Nouveau rendez-vous', exact: true }).click();
  await page.getByLabel('Client', { exact: true }).selectOption({ label: `Jeanne ${nom}` });
  await page.getByLabel('Prestation', { exact: true }).selectOption({ label: `${prestation} (60 min)` });
  await page.getByLabel('Début', { exact: true }).fill(`${jour(3)}T10:00`);
  await page.getByLabel('Statut', { exact: true }).selectOption({ label: 'À qualifier plus tard' });
  await page.getByRole('button', { name: 'Enregistrer', exact: true }).click();
  await expect(page).toHaveURL(/\/rdv\/\d+$/);
  await expect(statut(page)).toHaveText('À qualifier');
  await page.getByRole('button', { name: 'Qualifier', exact: true }).click();
  await expect(statut(page)).toHaveText('Prévu');
  await page.reload();
  await expect(statut(page)).toHaveText('Prévu');
  surveillance.verifier();
});

test('à la clôture, les arrhes reçues sont déduites et le rendez-vous est entièrement encaissé', async ({ page }) => {
  const surveillance = surveiller(page);
  const api = await ouvrirAvecApi(page);
  await profil(api);
  const rdv = await rendezVous(api, 0, '45.00');
  const code = rdv.code_reference;

  // Virement d'arrhes portant le code du RDV : l'app l'affecte seule, par sa tâche de fond.
  await ouvrir(page, 'encaissements');
  await page.getByRole('button', { name: 'Saisir un paiement' }).click();
  const saisie = page.getByRole('region', { name: 'Nouveau paiement' });
  await saisie.getByLabel('Moyen').selectOption({ label: 'Virement' });
  await saisie.getByLabel('Nature').selectOption({ label: 'Arrhes' });
  await saisie.getByLabel('Montant (€)').fill('13,50');
  await saisie.getByLabel('Libellé ou message (code du RDV)').fill(`Arrhes ${code}`);
  await saisie.getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.getByText('Paiement enregistré.')).toBeVisible();
  const arrhes = page.getByRole('row').filter({ hasText: `Arrhes ${code}` });
  await expect(async () => {
    await page.reload();
    await expect(arrhes).toContainText(`${code} (13,50 €)`, { timeout: 6_000 });
  }).toPass({ timeout: 20_000 });

  await ouvrir(page, `rdv/${rdv.id}`);
  await page.getByRole('link', { name: 'Clôturer', exact: true }).click();
  const suivant = page.getByRole('button', { name: 'Suivant' });
  await expect(page.getByRole('heading', { name: '1. Prestations faites' })).toBeVisible();
  await suivant.click();
  await expect(page.getByRole('heading', { name: '2. Produits consommés' })).toBeVisible();
  await suivant.click();
  await expect(valeur(page, 'Avance déjà payée')).toHaveText('13,50 €');
  await expect(valeur(page, 'Reste à payer')).toHaveText('31,50 €');
  await page.getByRole('radio', { name: /^Saisir le paiement reçu/ }).check();
  await suivant.click();
  await expect(valeur(page, 'Total TTC')).toHaveText('45,00 €');
  await expect(valeur(page, 'Payé à la clôture')).toHaveText('31,50 €');
  await expect(valeur(page, 'Reste à payer')).toHaveText('0,00 €');
  await page.getByRole('button', { name: 'Valider la clôture' }).click();

  await expect(page).toHaveURL(/\/aujourdhui$/);
  const etape = page.getByRole('link').filter({ hasText: code });
  await expect(etape).toContainText('Clôturé');
  await expect(etape).toContainText('45,00 €');

  // Relu du serveur : le journal porte les deux paiements, le rendez-vous est figé.
  await ouvrir(page, 'encaissements');
  const solde = page.getByRole('row').filter({ hasText: `Clôture du RDV ${code}` });
  await expect(solde).toContainText('Espèces');
  await expect(solde).toContainText(`${code} (31,50 €)`);
  await ouvrir(page, `rdv/${rdv.id}`);
  await expect(statut(page)).toHaveText('Clôturé');
  await expect(valeur(page, 'Avance payée')).toHaveText('13,50 €');
  await expect(page.getByLabel('Début', { exact: true })).toBeDisabled();
  surveillance.verifier();
});

test('un rendez-vous clôturé ne se corrige qu’après réouverture motivée, et le montant est recalculé', async ({ page }) => {
  const surveillance = surveiller(page);
  const api = await ouvrirAvecApi(page);
  await profil(api);
  const rdv = await rendezVous(api, 2, '60.00');
  await api('POST', `rdv/${rdv.id}/cloturer/`, { paiement: null });

  await ouvrir(page, `rdv/${rdv.id}`);
  await expect(statut(page)).toHaveText('Clôturé');
  const remise = page.getByLabel(`Remise ${rdv.prestation}`);
  await expect(remise).toBeDisabled();
  await page.getByRole('button', { name: 'Rouvrir', exact: true }).click();
  await expect(page.getByRole('alert')).toHaveText('Le motif de la réouverture est obligatoire.');
  await expect(statut(page)).toHaveText('Clôturé');

  const motif = unique('Geste commercial oublié');
  await page.getByLabel(/^Motif \(obligatoire/).fill(motif);
  await page.getByRole('button', { name: 'Rouvrir', exact: true }).click();
  await expect(statut(page)).toHaveText('Effectué');
  await expect(page.getByRole('region', { name: 'Réouvertures' })).toContainText(motif);

  const ligne = page.getByRole('row').filter({ hasText: rdv.prestation });
  await remise.fill('60.01');
  await ligne.getByRole('button', { name: 'Enregistrer' }).click();
  await expect(page.getByRole('alert')).toContainText('La remise dépasse le montant de la ligne.');
  await remise.fill('5');
  await ligne.getByRole('button', { name: 'Enregistrer' }).click();
  await expect(valeur(page, 'Attendu TTC')).toHaveText('55,00 €');

  await page.reload();
  await expect(statut(page)).toHaveText('Effectué');
  await expect(valeur(page, 'Attendu TTC')).toHaveText('55,00 €');
  await expect(page.getByRole('region', { name: 'Réouvertures' })).toContainText(motif);
  surveillance.verifier();
});

test('quand le professionnel annule, les arrhes reçues sont restituées au double', async ({ page }) => {
  const surveillance = surveiller(page);
  const api = await ouvrirAvecApi(page);
  await profil(api);
  const rdv = await rendezVous(api, 5, '80.00', { avance_demandee: '20.00', nature_avance: 'arrhes' });
  await api('POST', 'paiements/manuel/', {
    moyen: 'especes', nature: 'arrhes', montant_brut: '20.00', date_encaissement: new Date().toISOString(), rendez_vous: rdv.id,
  });

  await ouvrir(page, `rdv/${rdv.id}`);
  await expect(valeur(page, 'Avance payée')).toHaveText('20,00 €');
  await page.getByRole('button', { name: 'Annuler le rendez-vous' }).click();
  const annulation = page.getByRole('region', { name: 'Annuler le rendez-vous' });
  const sort = annulation.getByLabel("Sort de l'avance");
  const confirmer = annulation.getByRole('button', { name: /^Confirmer/ });

  // Le client annule plus de 48 h avant : remboursement simple, le double est refusé.
  await expect(annulation).toContainText('Issue proposée : Remboursée');
  await expect(sort).toHaveValue('remboursee');
  await sort.selectOption({ label: 'Restituée au double' });
  await confirmer.click();
  await expect(page.getByRole('alert')).toContainText('La restitution au double ne vaut que si le professionnel annule.');

  await annulation.getByRole('radio', { name: 'Moi (le professionnel)' }).check();
  await expect(annulation).toContainText('Issue proposée : Restituée au double');
  await expect(sort).toHaveValue('restituee_au_double');
  await confirmer.click();
  await expect(statut(page)).toHaveText('Annulé');

  await page.reload();
  await expect(statut(page)).toHaveText('Annulé');
  await expect(page.getByText(/Annulé à l'initiative du professionnel/)).toContainText('avance restituée au double (20,00 €)');
  await ouvrir(page, 'reservations-payees');
  await expect(page.getByRole('row').filter({ hasText: rdv.code_reference })).toContainText('Restituées au double');
  surveillance.verifier();
});

test('un client annule avant que le rendez-vous soit qualifié : l’annulation est acceptée', async ({ page }) => {
  const surveillance = surveiller(page);
  const api = await ouvrirAvecApi(page);
  await profil(api);
  const rdv = await rendezVous(api, 6, '50.00', { qualifier: false });

  await ouvrir(page, `rdv/${rdv.id}`);
  await expect(statut(page)).toHaveText('À qualifier');
  await page.getByRole('button', { name: 'Annuler le rendez-vous' }).click();
  const annulation = page.getByRole('region', { name: 'Annuler le rendez-vous' });
  await annulation.getByRole('radio', { name: 'Le client' }).check();
  await annulation.getByRole('button', { name: /^Confirmer/ }).click();
  await expect(statut(page)).toHaveText('Annulé');

  await page.reload();
  await expect(statut(page)).toHaveText('Annulé');
  await expect(page.getByText(/Annulé à l'initiative du client/)).toBeVisible();
  surveillance.verifier();
});
