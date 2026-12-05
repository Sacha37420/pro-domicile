# Décisions — pro-domicile

Journal des arbitrages pris pendant la réalisation, quand le cahier des charges, la feuille de route
ou les règles du lab laissaient un choix ou se contredisaient. Une ligne par décision, la plus
récente en bas. Chaque décision dit **quoi**, **pourquoi**, et **ce qu'il faudrait faire pour la
revoir**. Ce fichier ne remplace pas `FEUILLE_DE_ROUTE.md` : il en explique les choix.

## D1 — Feuille de route réécrite dans l'ordre fonctionnel (2026-12-05)

- **Quoi.** Les lots 2 à 24 générés (« modèles 1/7 … pages … recette ») sont remplacés par les lots
  2 à 18, dans l'ordre que demande le cahier (§ 1). Chaque tâche et chaque test nommé généré est
  conservé (230 classes de test, vérifié par script), rangé dans le lot qui le livre. Une classe de
  test d'API qui couvre des routes de plusieurs lots apparaît dans chacun, avec les routes de ce lot.
- **Pourquoi.** Le cahier l'exige avant le lot 2. La numérotation « 3 bis / ter / quater » du cahier
  n'est pas lisible par la machine du lab (`## Lot <N>` attend un entier) : les lots sont numérotés
  de suite, la correspondance est écrite en tête de la feuille de route. Le « 2 socle » du cahier,
  trop gros pour un seul lot, est coupé en trois (données, rendez-vous, interface).
- **Rangements notables.** Annulation et issue de l'avance avec les paiements (lot 5) ; synthèse
  client au lot 5 (elle a besoin des paiements) ; « Ordre de rapprochement » au lot 15 (il n'est
  complet qu'avec le code de référence) ; « Trajet de nuit et lendemain de soirée » avec les risques
  (lot 11, il a besoin des soirées) ; « Risques hors TVA et hors charges » avec la rentabilité
  (lot 13) ; diagnostic par connexion avec l'aide (lot 17), comme le dit le cahier.

## D2 — Tâches de fond sans Celery ni Redis (2026-12-05)

- **Quoi.** Les tâches `async` et `scheduled` passent par une file en base (`TacheFond`) et une
  commande `python manage.py worker`, lancée dans le conteneur backend à côté de gunicorn.
  La concurrence `one_per:<Modèle>` est tenue par un verrou en base sur (tâche, objet).
- **Pourquoi.** La feuille générée proposait Celery + Redis : deux conteneurs de plus que ceux que le
  lab a créés (`pro-domicile-backend`, `pro-domicile-frontend`), que le contrôle de
  `docker-compose.yml` pourrait refuser, pour un volume de tâches faible. La file en base est
  testable sans service extérieur (« la file est simulée dans les tests » : les tests lancent les
  tâches en direct).
- **Pour revoir.** Ajouter un service `worker` dans `docker-compose.yml` qui lance la même commande,
  si le lab l'accepte ; rien d'autre ne change.

## D3 — Agendas Google et Outlook synchronisés à la demande de l'utilisateur (2026-12-05)

- **Quoi.** oauth-hub ne délivre le jeton Google ou Microsoft qu'**au nom de l'utilisateur
  connecté**, sur présentation de son jeton Keycloak, et le lab interdit de garder ce jeton. La
  synchronisation Google/Outlook est donc lancée par l'utilisateur (bouton « Synchroniser », et à
  l'ouverture de l'agenda et de l'accueil), dans sa requête. La tâche planifiée `sync_agendas`
  (toutes les 15 min) ne traite que les agendas iCal, qui n'ont pas besoin de jeton.
- **Pour revoir.** Un compte de service oauth-hub capable de délivrer un jeton hors session
  permettrait la synchronisation planifiée ; il n'existe pas aujourd'hui.

## D4 — Fichiers par le compte de service storage (2026-12-05)

- **Quoi.** Le cahier demande `storage` en mode `service_account` (dépôts depuis le webhook, sans
  utilisateur). L'app utilise le client compagnon `pro-domicile-admin` (fichier
  `.keycloak-service-account-roles`) et un partage par professionnel, préfixé `pro-domicile-`.
  Tant que le lab n'a pas déclaré ce préfixe côté storage (`KEYCLOAK_SERVICE_WRITE_PREFIXES`), un
  dépôt échoue avec un message lisible fixe ; l'opération métier (facture émise…) n'est pas perdue
  et le PDF peut être régénéré.
- **À faire par un humain.** Ticket au lab pour déclarer `pro-domicile-admin:pro-domicile-` (lot 18).

## D5 — Vérification des pages « dans le navigateur » (2026-12-05)

- **Quoi.** L'agent qui réalise les lots n'a ni navigateur ni compte membre du lab. Une page est
  vérifiée par : `npm run build` sans erreur, essai construit (`preview_deploy`) et servi, et les
  tests d'API qui alimentent la page. Le parcours à la main avec un compte membre, en thème clair et
  sombre, à 900 px et en dessous, reste à faire par le développeur ; chaque lot le note sous
  « Vérifié le » au lieu de le cocher.

## D6 — Tests lancés en local sur PostgreSQL 16 (2026-12-05)

- **Quoi.** Pendant le développement, la suite backend tourne sur un PostgreSQL 16 embarqué
  (paquet `pgserver`, hors du dépôt), même moteur qu'en service. Le verdict qui fait foi reste celui
  du déploiement (`deploy` lance les tests avant la mise en service).

## D7 — Accès du comptable par l'en-tête `X-Professionnel` (2026-12-05)

- **Quoi.** Un comptable peut suivre plusieurs professionnels. Il choisit celui qu'il lit en
  envoyant l'en-tête `X-Professionnel: <email du professionnel>`. Le serveur vérifie qu'un
  `PartageComptable` actif existe pour ce couple ; sinon il répond 404 (« Aucun partage actif de ce
  professionnel avec vous. »). Le premier accès renseigne `accepte_le`. L'accès est en lecture
  seule : toute écriture est refusée (403), et les champs réservés au propriétaire sont masqués.
- **Pourquoi.** Le cahier dit seulement que le comptable lit ce que le partage lui ouvre. L'en-tête
  évite d'ajouter l'identifiant du professionnel dans chaque URL et laisse les routes identiques
  pour le professionnel et son comptable.

## D8 — Durée par défaut à la copie d'un modèle (2026-12-05)

- **Quoi.** Une prestation copiée d'un modèle sans durée prend 30 minutes
  (`services/profil.py`, `DUREE_PAR_DEFAUT`). La durée reste modifiable ensuite.
- **Pourquoi.** La durée est requise et doit être positive, et certains modèles du cahier n'en ont
  pas.

## Choix mineurs du lot 2 (2026-12-05)

- Copier des modèles déjà copiés ne crée pas de doublon : ils sont rendus dans `ignores`.
- `PUT /api/profil/` crée le profil (201) ou le met à jour **partiellement** (200).
  `GET /api/profil/` rend 404 tant qu'il n'existe pas : c'est le signal du parcours de démarrage.
- Les modèles `Import` et `CorrespondanceMemorisee` sont créés dès le lot 2, parce que `Client`
  pointe vers `Import`. Leur comportement arrive au lot 6.
- `DELETE /api/connecteurs/{id}/` et le CRUD de `/api/aide/articles/` existent dès le lot 2, parce
  que les tests d'accès les exigent. La recherche, le rendu et l'ordre des articles arrivent au
  lot 17.
- Le géocodage d'une adresse est mis en file (tâche `geocoder_adresse`) seulement quand cette tâche
  existe (lot 10). Jusque-là, l'adresse est enregistrée sans coordonnées.

## D9 — Clôture et accueil branchés par points d'extension (2026-12-05)

- **Quoi.** La clôture (lot 3) annonce des effets qui appartiennent à des lots plus tardifs :
  paiements et avance payée (lot 5), sorties de stock (lot 9), bons cadeaux, facture (lot 5), et
  l'accueil annonce km et temps de route (lot 10) et l'encaissé (lot 5). Le lot 3 livre la clôture
  complète côté RDV : transaction unique, lignes définitives, passage implicite par « effectué »,
  calcul du reste à payer. Les autres effets passent par des points d'extension
  (`services/crochets.py` : `AVANCE_PAYEE`, `PAYE_RDV`, `CLOTURE_PREPARER`, `CLOTURE_EFFETS`,
  `REOUVERTURE_EFFETS`, `ANNULATION_EFFETS`, `ENCAISSE_JOUR`, `TOURNEE`), que chaque lot remplit.
  Tant qu'un lot n'est pas livré, ses valeurs sont à zéro ou vides (`facture: null`,
  `sorties_stock: []`, `km: 0`). Elles ne sont jamais inventées.
- **Pourquoi.** Respecter l'ordre des lots sans coder deux fois la clôture, et garder « tout ou
  rien » : un effet qui échoue annule toute la clôture.

## Choix mineurs du lot 3 (2026-12-05)

- **Avance à la création.** Elle est calculée à partir des prestations envoyées avec la création
  (`prestations: [...]`). Pour chaque ligne dont la prestation porte une avance : un montant fixe,
  ou un pourcentage du montant de la ligne. Si aucune ne porte d'avance, on prend le défaut du
  profil, en montant ou en pourcentage du total. Si le module « avances » est inactif, elle vaut 0.
  Une `avance_demandee` envoyée explicitement l'emporte. Elle n'est pas recalculée quand on ajoute
  une ligne plus tard ; elle reste modifiable jusqu'à la clôture.
- **Nature de l'avance.** Elle est reprise du profil, « arrhes » par défaut (présomption légale),
  et vide quand l'avance vaut 0.
- **Fin facultative à la création** quand des prestations sont données : la fin vaut le début plus
  la durée des lignes (celle de la variante, si la ligne en a une).
- **`remise`** est un montant en euros sur la ligne. Elle ne peut pas dépasser prix × quantité.
- **Prix canal.** Le prix du canal l'emporte aussi sur une variante, comme le dit le cahier
  (« puis prix par canal s'il existe »). Comme `PrixCanal` porte sur la prestation, toutes les
  variantes ont alors le même prix sur ce canal.
- **Chevauchement.** Un RDV « annulé » ou « ignoré » n'est pas compté. Un RDV « non honoré » l'est.
- **Clôture sans prestation refusée** (400) : un RDV clôturé sans ligne fausserait le chiffre
  d'affaires, la TVA et la rentabilité.
- **Statut.** Il ne se modifie jamais par `PATCH` (400, avec un renvoi vers les actions). Une
  action lancée depuis un mauvais état rend 409, avec les états de départ possibles.
- **Qualifier.** `POST /api/rdv/{id}/qualifier/` accepte en option `prestation` et `variante`, qui
  ajoutent une ligne. La règle « toujours comme ça » (RegleImport) arrive avec l'agenda (lot 16).
- **Annulation par l'agenda.** La transition `a_qualifier/prevu/confirme → annule` du job
  `sync_agendas` existe dans le service (`annuler_par_agenda`). Elle n'a pas de route : le job
  arrive au lot 16.
- **Réouvertures.** Elles se lisent par `GET /api/rdv/{id}/reouvertures/` et se créent uniquement
  par `POST /api/rdv/{id}/rouvrir/`. Aucune route ne les modifie ni ne les supprime.
- **« À traiter ».** La liste est calculée par des fournisseurs (`services/a_traiter.py`). Le
  lot 3 fournit « RDV à qualifier » et « RDV passé non clôturé ». La route `/api/a-traiter/` et
  les autres éléments arrivent au lot 5. L'accueil n'en donne que le nombre.

## D10 — Interface du socle : périmètre au lot 4 (2026-12-05)

- **Quoi.** Les tâches du lot 4 citent des services et des composants qui reposent sur des lots
  plus tardifs : le service `paiements` et les routes paiements/affectations (lot 5), le lien de
  paiement (lot 14), le barème km (lot 10), les seuils de TVA (lot 12), les recettes et le coût de
  revient (lots 9 et 13), les connexions et clés (lots 6, 14, 16), la synthèse client et la carte
  « Paiements rattachés » (lot 5), le formulaire d'annulation détaillé (lot 5) et la soirée
  déclarée (lot 11). Le lot 4 livre les services typés pour **toutes les routes qui existent**.
  Chaque lot suivant ajoute ses méthodes à son service et ses composants à la page concernée.
  En attendant, la page affiche une mention neutre (« apparaîtra avec le module… »), jamais
  une donnée inventée.
- **Pourquoi.** Une méthode qui appelle une route inexistante renverrait 404 dans l'interface.

## Choix mineurs du lot 4 (2026-12-05)

- **Assistant de démarrage.** Il compte 4 étapes (métier, prestations, essentiel, connexions).
  Il est terminé quand `etape_assistant` ≥ 4. Chaque étape enregistre le profil, l'assistant
  reprend là où on s'était arrêté, et `etape_assistant` ne recule jamais. Tant qu'il n'est pas
  terminé (ou qu'il n'y a pas de profil), toute page redirige vers `/demarrage`. Le comptable
  n'y est pas renvoyé.
- **Comptable.** Le sélecteur « Données lues » de la navigation liste les partages actifs qui me
  désignent. Choisir un professionnel pose l'en-tête `X-Professionnel` sur chaque appel (D7) et
  passe toute l'interface en lecture seule : boutons d'écriture masqués, champs désactivés, pas
  de clôture. L'email choisi est gardé dans le `sessionStorage` de l'onglet (ce n'est pas un
  secret). L'en-tête est autorisé dans la configuration CORS (`CORS_ALLOW_HEADERS`).
- **Agenda.** Vue semaine en grille horaire de 7 h à 21 h au-dessus de 900 px, vue jour
  en dessous. Un clic sur un créneau ouvre la création, pré-remplie à cette heure. Un
  chevauchement est affiché comme avertissement, sans blocage.
- **Prix.** Changer le prix d'une prestation ou d'une variante demande si les RDV futurs
  doivent suivre (OK = oui ; par défaut, non).
- **Clôture.** L'assistant a 4 étapes : prestations, produits, paiement, récapitulatif. Les
  étapes « produits » et « paiement » affichent ce que l'API propose (vide tant que les lots 9
  et 5 ne sont pas livrés). En cas d'erreur, l'assistant revient à l'étape du champ fautif
  (`lignes` → 1, `sorties_stock` → 2, `paiement`/`bons` → 3) ; sinon il reste à l'étape 4.
- Les pages d'exemple du gabarit (`home`, `profile`) sont retirées ; `/` mène à `/aujourdhui`.
