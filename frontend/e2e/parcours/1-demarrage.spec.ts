import { test, expect } from '@playwright/test';
import { ouvrir, surveiller } from './outils';

test.use({ timezoneId: 'Europe/Paris', locale: 'fr-FR' });

// Premier fichier à dessein (« 1- ») : le compte est neuf à chaque passage, pas à chaque test.
test('une esthéticienne qui arrive règle son activité en quatre étapes et retrouve ses prestations', async ({ page }) => {
  const surveillance = surveiller(page);
  // Quelle que soit la page demandée, un compte neuf passe d'abord par l'assistant.
  await ouvrir(page, 'agenda');
  await expect(page).toHaveURL(/\/demarrage$/);
  const suivant = page.getByRole('button', { name: 'Suivant' });

  // Garde-fou : pas d'étape 2 sans métier.
  await expect(page.getByRole('radio', { name: 'Esthéticienne', exact: true })).toBeVisible();
  await suivant.click();
  await expect(page.getByRole('alert')).toHaveText('Choisissez votre métier principal.');
  await page.getByRole('radio', { name: 'Esthéticienne', exact: true }).check();
  await suivant.click();

  await expect(page.getByRole('heading', { name: 'Quelles prestations proposez-vous ?' })).toBeVisible();
  await expect(page.getByRole('checkbox', { name: /^Soin du visage/ })).toBeChecked();
  await page.getByRole('checkbox', { name: /^Modelage des pieds/ }).uncheck();
  await suivant.click();

  await expect(page.getByRole('heading', { name: "L'essentiel" })).toBeVisible();
  await page.getByLabel('Demandez-vous une avance ?').selectOption({ label: 'Oui, un pourcentage' });
  await page.getByLabel('Pourcentage (%)').fill('30');
  await page.getByLabel('Nature').selectOption({ label: 'Acompte' });
  await suivant.click();

  await expect(page.getByRole('heading', { name: 'Vos connexions' })).toBeVisible();
  await expect(page.getByRole('listitem').filter({ hasText: 'Google Agenda' }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Terminer' }).click();
  await expect(page).toHaveURL(/\/aujourdhui$/);

  // Les prestations cochées sont devenues les siennes, pas celle qui a été décochée.
  await ouvrir(page, 'prestations');
  await expect(page.getByRole('link', { name: 'Soin du visage', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Modelage des pieds', exact: true })).toHaveCount(0);

  // L'assistant ne se représente plus.
  await ouvrir(page, 'agenda');
  await expect(page.getByRole('heading', { name: 'Agenda', exact: true })).toBeVisible();
  surveillance.verifier();
});
