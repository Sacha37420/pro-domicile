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

## D11 — Paiements : journal chaîné, rapprochement noté, factures minimales (2026-12-05)

- **Chaîne d'empreintes.** Il y a une chaîne par professionnel, ordonnée par `id`.
  - L'empreinte vaut `sha256(empreinte précédente ␞ champs immuables)`. Les champs sont séparés
    par `␟`, la date est en UTC ISO et les montants ont 2 décimales.
  - Un verrou consultatif PostgreSQL (`pg_advisory_xact_lock`) sérialise les écritures d'un même
    professionnel.
  - L'immuabilité est tenue par le modèle et par son QuerySet : `save`, `delete`, `update` et
    `delete` en masse sont refusés, sauf la mise à jour du seul `statut`. La réponse est un 409
    avec un message clair.
- **Correction.** C'est un nouveau paiement de signe inverse lié par `corrige`. Il est refusé
  s'il est de même signe ou si le cumul des corrections dépasse le paiement d'origine. Il suit
  les affectations validées du paiement corrigé, au prorata (y compris vers un RDV clôturé).
- **Ordre de rapprochement.**
  - Il suit le cahier des charges : lien direct (métadonnées) → saisie depuis le RDV → code de
    référence (un seul RDV trouvé) → score.
  - Poids du score :
    - fenêtre 0,2 ;
    - pour une avance : montant = avance attendue +0,5, email du payeur +0,3 ;
    - pour un solde : montant = reste +0,7 (ou ±5 % du reste +0,4), nom du payeur +0,1.
  - Affectation automatique si un seul candidat est ≥ 0,9 et qu'aucun autre ne l'atteint. Sinon,
    jusqu'à 3 suggestions ≥ 0,3, jamais validées.
  - Un RDV rejeté n'est plus reproposé pour ce paiement.
  - Ces poids sont un premier réglage : à recalibrer sur données réelles (lot de calibrage).
- **Pas de lien `connexion` sur `Paiement` pour l'instant.** Il arrivera avec le lot des
  connexions (Stripe/SumUp), qui crée le modèle `Connexion`.
- **Annulation venue de l'agenda.**
  - Aucune issue n'est décidée à la place de l'utilisateur : « À traiter » signale l'annulation
    sans issue si une avance était payée.
  - Pour la décider, on crée l'annulation par `POST /api/annulations/`. Cette route est ouverte
    pour cela, et seulement pour un RDV déjà annulé sans décision.
  - L'annulation par l'app passe par `POST /api/rdv/{id}/annuler/`. Si l'issue est invalide,
    rien n'est écrit (le RDV reste dans son état).
- **Factures.**
  - Le PDF est minimal : une page, police standard WinAnsi, généré sans dépendance.
  - L'email part **sans pièce jointe** : le PDF reste dans storage (envoi : voir D27).
  - Une route `GET /api/factures/{id}/pdf/`, derrière l'authentification, relit le PDF dans
    storage. Le navigateur ne parle qu'à l'API, le jeton passe en en-tête.
  - Si storage est indisponible à l'émission, le numéro reste attribué (pas de trou) et le
    message est rendu (voir D4).
- **Marge de la fiche client (provisoire).** Marge = CA des RDV clôturés − commissions des
  canaux − frais de paiement affectés. Le coût matière et le temps s'ajoutent au lot de
  rentabilité ; le libellé de la marge le dit.
- **Contenus d'aide.** Les guides des paiements manuels et les articles sont rédigés sans seuil
  chiffré qui change avec la loi (franchise, barèmes). Ces valeurs viendront des lots fiscaux,
  avec leur source officielle. Références légales citées : art. 1590 du Code civil, art. L214-1
  du Code de la consommation, art. 293 B du CGI, art. 9 du RGPD.

## Choix mineurs du lot 5 (2026-12-05)

- **« À traiter ».** C'est une page à part (`/a-traiter`), avec un filtre par type. Le compteur
  de la navigation y mène, et non plus vers « Aujourd'hui ».
- **Navigation.** Elle a 4 nouvelles entrées : Encaissements, Rapprochement, Réservations
  payées, Factures. Factures n'est montrée que si le module est actif, et la route est gardée
  par `moduleActif('factures')`.
- **Clôture, étape 3.** Trois choix : pas de paiement maintenant, saisir le paiement (moyen,
  montant prérempli au reste à payer), ou rattacher un paiement déjà reçu (candidats de l'API).
  La facture est proposée à l'étape 4 si le module est actif.
- **Annulation sur la page du RDV.** Le bouton ouvre un formulaire : qui annule, issue proposée
  (et pourquoi : nature, délai), issue modifiable, n° du nouveau RDV pour un report, motif.
  L'annulation est aussi possible depuis « à qualifier ».
- **Contrainte `affectation_score_0_1`** ajoutée en base, comme l'exige la feuille de route.

## D12 — Imports : sources, articles et formats lus (2026-12-05)

- **Articles.** Le modèle `Article` arrive avec le module stock. D'ici là :
  - un import d'articles se dépose et le gabarit se télécharge ;
  - l'analyse s'arrête sur un message lisible (« module stock pas encore disponible ») ;
  - le lot stock inscrit sa gestion d'import dans `services/imports.GESTIONS['articles']` et son
    export dans `EXPORTS_SUPPLEMENTAIRES['articles']`.
- **Historique d'agenda.** La source lit le point d'extension `crochets.EVENEMENTS_AGENDA`, que
  le lot agenda alimente. Tant qu'aucun agenda n'est relié, l'analyse le dit (« Aucun agenda
  relié… »). Règle appliquée : titre normalisé revenu au moins 3 fois sur 365 jours, avec sa
  durée la plus fréquente.
- **Exports de plateformes.** Les formats de Planity, Treatwell et Wecasa ne sont pas publiés.
  Leurs fichiers sont lus comme des tableaux (CSV ou xlsx) et les colonnes sont reconnues par
  synonymes (« Nom du service », « Tarif », « Durée »…). L'utilisateur corrige la correspondance
  si besoin, puis elle est mémorisée.
- **Formats lus.**
  - CSV : séparateur `;`, `,` ou tabulation, détecté sur la première ligne ; encodage UTF-8,
    sinon Windows-1252.
  - Excel : `.xlsx`, avec la dépendance `openpyxl` ajoutée à l'image. L'ancien `.xls` est refusé
    avec un message clair.
  - vCard : versions 2.1 à 4.0.
  - Texte collé : comme un CSV.
- **Valeurs françaises acceptées.**
  - Prix : « 55,00 € », « 1 234,50 ».
  - Durée : « 1h30 », « 01:30 », « 45 min ». Une durée vide donne 30 min (D8).
  - TVA : « 5,5 % », « 0,2 ». Une TVA vide donne 20.
- **Variante.** Une ligne avec une variante ajoute la variante à la prestation du même nom, et
  crée la prestation si elle n'existe pas.
- **Client sans nom mais avec un prénom.** Le prénom devient le nom.
- **Doublons dans le fichier lui-même.** La seconde ligne passe en erreur (« doublon de la
  ligne n »).
- **Mise à jour d'un doublon.** Elle reprend le prix, la durée et la TVA d'une prestation (prix
  et durée pour une variante). Pour un client, elle reprend les champs non vides (nom, prénom,
  téléphone, email, notes) et ajoute l'adresse si elle est nouvelle. Le rapport garde les
  valeurs d'avant.
- **Annulation.** Elle est refusée si un élément créé a servi : prestation ou variante dans une
  ligne de RDV (et les autres utilisations déclarées par les lots suivants), client avec des RDV
  ou des factures.
- **Routes ajoutées.**
  - `/api/correspondances-memorisees/` : CRUD du propriétaire, exigé par les tests de droits.
  - `PATCH` / `DELETE` sur un import : un import appliqué ne se supprime pas, il s'annule.
- **Comptable.** Il n'a aucun accès aux imports, aux exports, ni aux correspondances (« owner »
  seul dans la spécification).
- **Aperçu.** Il est paginé par 100 lignes. Une ligne en doublon sans décision explicite est
  ignorée (défaut de la spécification).

## D13 — Agendas : oauth-hub, iCal, résolution des clients, conflits (2026-12-05)

- **Secrets des connexions.**
  - Clé d'API, secret de webhook et URL iCal sont chiffrés en base (Fernet, clé dérivée de
    `SECRET_KEY` par HKDF, `api/chiffrement.py`) ; aucun coffre n'existe dans le lab pour cela.
  - L'API rend seulement `secrets_renseignes` (oui/non). Une clé saisie n'est jamais réaffichée.
  - Conséquence : changer `SECRET_KEY` rend les secrets illisibles. Il faut alors les ressaisir.
- **Google (et Zen Agenda via Google).**
  - Le jeton Google est demandé à **oauth-hub** à chaque lecture, avec le jeton Keycloak de
    l'utilisateur, et n'est jamais stocké.
  - La lecture se fait donc **dans la requête de l'utilisateur** (D3) : bouton « Synchroniser
    l'agenda » de l'accueil ou de Réglages › Connexions. La tâche planifiée `sync_agendas` ne
    lit pas Google.
  - La synchro est incrémentale (`syncToken` par agenda). Un jeton périmé déclenche une
    relecture de 30 jours.
  - `oauth-hub` est ajouté aux dépendances (`lab-module.json`). L'autorisation du client
    `pro-domicile` dans oauth-hub reste une action humaine (lot 18).
- **Planity, Treatwell, iCal.**
  - Ces plateformes n'offrent pas d'accès direct : elles se lisent par leur lien d'abonnement
    iCal (champ `url_ical`), ou par Google si la plateforme exporte vers Google.
  - Lecture par le serveur, toutes les 15 min (`sync_agendas`), plus une reprise de 12 mois à la
    création (`reprise_historique`).
- **Protection de l'adresse iCal.** L'adresse est fournie par l'utilisateur et lue par le serveur :
  - HTTPS seulement (`webcal://` est lu comme `https://`) ;
  - pas d'identifiants dans l'URL ;
  - l'hôte ne doit résoudre que vers des adresses publiques (sinon refus) ;
  - redirections suivies à la main, chacune revérifiée, 3 au plus ;
  - 5 Mo au plus.
  - Aucune exception `requests` n'est journalisée ni rendue : les messages sont fixes (`MSG`).
- **Lecture iCal.**
  - Les événements « journée entière » sont ignorés : ce ne sont pas des RDV.
  - Les récurrences (`RRULE`) ne sont pas développées : seule la 1re occurrence est lue. Les
    guides conseillent un événement par RDV.
- **Client d'un événement.**
  - Titre « Nom Prénom — Prestation » (tiret long, ou tiret entouré d'espaces).
  - Le client est cherché par nom (dans les deux ordres, accents ignorés), puis par email ou par
    téléphone trouvés dans la description.
  - Sinon, un client est créé avec la source `agenda`. Le lieu devient une adresse du client
    (réutilisée si elle est déjà connue).
- **Règles d'import.**
  - Le motif est cherché **dans** le titre, accents et casse ignorés.
  - `agenda_source` vaut l'identifiant de l'agenda Google, le connecteur iCal (`planity`…) ou
    `*` pour tous les agendas.
  - « Toujours comme ça » mémorise la partie « prestation » du titre, sinon le titre entier.
- **Qualifier.**
  - Le RDV peut aussi corriger le client et l'adresse devinés, même quand l'agenda externe fait
    foi : c'est la qualification de l'import.
  - « Toujours » exige une prestation.
- **Changements venus de l'agenda.** Un événement déplacé ou supprimé est reflété avec une trace,
  sauf dans deux cas qui créent un **conflit** :
  1. le RDV est clôturé : il n'est jamais modifié ;
  2. le RDV a été modifié dans l'app depuis la dernière synchro, alors que l'app fait foi et que
     le RDV n'est plus « à qualifier ».
  - Quand l'agenda externe fait foi, l'app ne peut plus modifier les horaires, le client ni
    l'adresse (règle tenue au `PATCH`) : l'agenda gagne donc sans conflit.
  - « Garder l'app » ne réécrit jamais l'agenda (pas d'écriture avant le lot 11). La version de
    l'agenda est notée comme vue : le même conflit ne revient pas.
- **Outlook.** Il reste « bientôt » (lot écriture d'agenda / Outlook).
- **Routes en plus.**
  - `GET /api/connexions/{id}/agendas/` : choisir les agendas Google à lire.
  - `POST /api/connexions/{id}/reprise/` : relire 12 mois.
  - `/api/executions-synchro/` et `/api/traces-agenda/` : lecture seule.
- **Traces et conflits.** Ils ne se créent jamais par un `POST` : la synchronisation les crée
  pour le propriétaire. Les tests de droits « création » le vérifient ainsi.
- **Source « historique d'agenda » des imports (lot 6).** Elle lit les titres des RDV déjà
  importés des agendas. « Aucun agenda relié » s'affiche quand le professionnel n'a aucune
  connexion d'agenda.

## D14 — Stripe, SumUp, bons cadeaux, plateformes (2026-12-05)

- **Webhook Stripe : la seule route publique.**
  - Elle est appelée par Stripe. La connexion est désignée par le jeton de l'adresse (au moins
    43 caractères, `secrets.token_urlsafe(32)`). La signature `Stripe-Signature` est vérifiée en
    HMAC-SHA256 avec le secret de webhook de cette connexion, avec 5 min de tolérance.
  - Réponses :
    - jeton inconnu, ou connexion qui n'est pas Stripe : 404, corps vide ;
    - signature invalide : 400, rien n'est écrit ;
    - événement déjà reçu : 200, ignoré.
  - Le jeton n'apparaît dans aucun journal : un filtre masque `/webhooks/stripe/<jeton>` dans
    `django.request` et `django.server` (`api/journal.py`).
- **Événements Stripe traités.**
  - `checkout.session.completed` (liens de paiement), `charge.succeeded`, `charge.refunded`.
  - Les événements portant sur un même paiement ne créent qu'un Paiement : il est identifié par
    le `payment_intent` (sinon par la charge).
  - Un remboursement devient un paiement de signe inverse, qui corrige le paiement d'origine.
    Celui-ci passe « remboursé » quand il est remboursé en totalité.
- **Frais Stripe.**
  - Ils sont lus dans la *balance transaction* de la charge. Le webhook ne la contient pas : l'app
    la demande à Stripe si une clé d'API est réglée.
  - Sans clé, les frais valent 0 et le paiement porte `frais_inconnus`. Le paiement est immuable,
    ses frais ne seront pas complétés ensuite.
  - La clé conseillée par le guide est une clé **restreinte en lecture**.
- **Nature d'un paiement Stripe.** Elle se décide dans cet ordre :
  1. le champ `nature` des métadonnées ;
  2. le lien de paiement ou le produit déclaré dans la connexion (`bon_cadeau`, `acompte`,
     `arrhes` ou `solde`) ;
  3. sinon, une avance, de la nature par défaut du profil (arrhes par défaut). Un paiement en
     ligne non déclaré précède le RDV.
- **Date du rendez-vous.** Le champ personnalisé « date du rendez-vous » du lien Stripe (JJ/MM/AAAA)
  ajoute 0,3 au score du RDV de ce jour-là. Il n'y a pas de date de création sur `RendezVous` :
  la fenêtre d'une avance reste « 60 jours avant le début ».
- **SumUp.**
  - Lecture de `GET /v0.1/me/transactions/history` toutes les 15 min : seules les transactions
    `SUCCESSFUL` de type `PAYMENT`, en nature « solde », moyen « terminal ».
  - SumUp ne donne pas les frais transaction par transaction : ils valent 0 (`frais_inconnus`),
    et le guide conseille de les saisir en charge.
- **Rattrapage Stripe** (`sync_stripe`, toutes les heures). Il liste les charges depuis la
  dernière synchro moins 1 h (2 jours la première fois). La reprise couvre 12 mois.
- **Bons cadeaux.**
  - Code de 8 caractères (sans 0, O, 1, I), valable 1 an par défaut, nature TVA par défaut du profil.
  - Le PDF est produit par le générateur maison et déposé dans storage. Si storage ne répond pas,
    le bon est enregistré avec un avertissement, et le PDF est retenté à la lecture.
  - Une vente saisie hors Stripe crée le paiement « vente de bon cadeau » (champ `moyen_paiement`).
  - Un bon s'utilise **à la clôture** (`bons: [{bon, montant}]`), ou par `/api/utilisations-bons/`
    sur un RDV non clôturé. Il est déduit du reste à payer avant le rattachement des paiements.
  - L'annulation rembourse le solde (paiement de signe inverse, rattaché à la vente s'il y en a une).
  - Un bon « prestation » empêche de supprimer sa prestation : la contrainte de la spécification
    rendrait le `SET_NULL` impossible.
  - Les états « expiré » et « annulé » ne se modifient plus. La TVA d'un bon expiré suit le profil
    (`traitement_tva_bon_expire`) : elle est lue par le bilan de TVA (lot TVA).
- **Relevé de plateforme.**
  - Colonnes reconnues par synonymes : date, montant (ou brut), commission, net, référence, début
    et fin de période. Il faut au moins la date et un montant.
  - Un versement donne un paiement : brut = brut du relevé, frais = commission. L'identifiant est
    la référence, sinon une empreinte de (canal, date, montants) : un relevé réimporté ne crée pas
    de doublon.
  - La répartition propose une suggestion par RDV du canal sur la période, non encore payé
    (clôturé compris), avec sa commission en frais. Rien n'est validé sans l'utilisateur.
    Valider une part de versement sur un RDV clôturé est permis.
- **Comparaison annuelle.**
  - Encaissé de l'app = paiements de l'année portant ce canal, ou affectés à ses RDV, hors
    ventes de bons.
  - Écart = montant déclaré − encaissé.
  - Une attestation n'est acceptée que pour un canal de type plateforme.
- **Routes en plus.**
  - `/api/utilisations-bons/` (CRUD) et `/api/evenements-webhook/` (lecture) : exigées par les
    tests de droits.
  - `GET /api/bons-cadeaux/{id}/pdf/` et `GET /api/attestations-plateforme/{id}/fichier/` : le
    fichier est relu par le serveur dans storage.
- **Diagnostic des sources.** La route `GET /api/connexions/{id}/diagnostic/` du service
  `connexions` arrive avec le lot du diagnostic des sources.

## D15 — Stock : CUMP, sorties à la clôture, coût de revient (lot 9)

- **Calculé, jamais stocké.**
  - La quantité en stock et le CUMP se calculent depuis le journal des mouvements, dans l'ordre
    (date d'écriture, puis identifiant).
  - Une entrée (quantité positive) recalcule le CUMP. Une sortie se fait au CUMP du moment, qui ne
    change pas.
  - Stock vide ou négatif : la prochaine entrée fixe le CUMP à son propre coût.
  - Le coût unitaire garde 6 décimales (0,025 € le ml) et les quantités 3.
- **Date des entrées d'achat.** Une entrée porte l'instant de la validation, pas la date de la
  facture : valider un achat ancien ne réécrit pas le coût des sorties déjà faites.
- **Stock négatif permis.** Il arrive quand un achat n'est pas encore saisi. Il apparaît sous le
  seuil dans « À traiter ».
- **Achat.**
  - Le fournisseur est facultatif (achat en magasin).
  - Les totaux sont recalculés par le serveur à chaque ligne ajoutée, modifiée ou retirée.
  - Le statut ne s'écrit jamais directement (400) : seule l'action « valider » le change.
  - Un achat validé, ses lignes et sa suppression sont refusés (409).
  - Une ligne prend par défaut le taux de TVA de l'article.
  - Pièce : PDF, JPEG, PNG ou HEIC, 10 Mo au plus, déposée dans storage et relue par le serveur
    (`GET /api/achats/{id}/piece/`).
- **Article.**
  - Il ne se supprime pas dès qu'il a des achats, des mouvements ou une recette (409 : décochez
    « actif »).
  - Son facteur ne change plus après un achat, et son unité d'usage plus après un mouvement : le
    stock passé deviendrait faux.
- **Mouvements saisis à la main** (`POST /api/mouvements-stock/`, exigé par les tests de droits).
  - Seuls perte, retour et ajustement sont acceptés. Les entrées viennent des achats validés, les
    sorties des clôtures.
  - Une perte est toujours une sortie, au CUMP du moment.
  - Ni modification ni suppression (405).
- **Recette.**
  - La spécification impose une ligne par (prestation, article).
  - Une ligne avec une variante ne vaut que pour cette variante ; sans variante, pour toute la
    prestation.
  - Conséquence : un article ne peut pas avoir deux quantités selon la variante (écart noté).
- **Clôture.**
  - `sorties_stock` absent ou nul : les sorties sont recalculées sur les prestations définitives.
  - Une liste est prise telle quelle (vide : rien ne sort).
  - L'écran n'envoie la liste que si l'utilisateur l'a corrigée.
  - Réouverture : un mouvement « retour » par article, au coût de la sortie. Une nouvelle clôture
    ressort donc sans double compte.
- **Module stock désactivé.**
  - Toutes les routes du module (dont recettes, inventaire, sorties proposées) répondent 403,
    avec un message.
  - Ni sortie à la clôture, ni retour à la réouverture, ni alerte de seuil.
  - Le coût de revient reste lisible, sans les matières.
  - L'import d'articles reste possible : c'est de la saisie, pas un calcul.
- **Coût matière selon le régime.**
  - Le coût est Σ quantité de recette × CUMP HT, plus la part de TVA d'achat qui reste un coût.
  - En franchise, toute la TVA d'achat est un coût. Au réel, seule la part non récupérable
    (100 − % récupérable) en est un.
  - Cette part est la moyenne, pondérée par le HT, des lignes d'achats validés de l'article. Sans
    achat validé, on prend le taux de l'article en franchise et 0 au réel.
  - Le temps est rendu en minutes. Son coût passe par le point d'extension `COUT_TEMPS`, que
    remplira le lot charges et rentabilité.
- **Import d'articles** (lot imports, débloqué ici).
  - Colonnes : nom, référence, unité (= unité d'achat), TVA.
  - Unité d'usage reconnue (ml, g, pièce, cm, dose), sinon « pièce », avec un facteur de 1.
  - Le prix du fichier n'entre pas en stock.
  - L'annulation est refusée si un article créé a servi.
  - Export : prix = CUMP × facteur × (1 + TVA).
- **Autoliquidation.** Le pays du fournisseur est saisi et montré. Son effet sur le bilan de TVA
  arrive au lot TVA.

## D16 — Déplacements : barème officiel, tournée, coût certain (lot 10)

- **Barème officiel chargé** (migration 0015, recopiée le 2026-12-05).
  - Source : BOFiP BOI-BAREME-000001-20230720, la version en vigueur, qui porte les barèmes
    « revenus 2022 » (URL dans chaque ligne).
  - service-public.gouv.fr (fiche F1989, vérifiée le 15 avril 2026) ne cite que l'arrêté du
    27 mars 2023. Aucun barème plus récent n'a été trouvé sur les pages officielles lues : ces
    lignes sont donc chargées avec l'année 2022.
  - Les lignes couvrent :
    - voitures : 3 CV et moins, 4, 5, 6, 7 CV et plus ; tranches jusqu'à 5 000, 5 001 à 20 000,
      plus de 20 000 km ;
    - motocyclettes : 1 ou 2 CV, 3 à 5 CV, plus de 5 CV ; tranches jusqu'à 3 000, 3 001 à 6 000,
      plus de 6 000 km ;
    - cyclomoteurs : mêmes tranches qu'une moto.
  - Majoration de 20 % pour un véhicule électrique.
  - La migration est idempotente : une ligne déjà présente n'est jamais remplacée.
- **Barème en vigueur (écart à la lettre de la spécification).**
  - La spécification dit « la ligne de l'année ». Or le barème officiel reste applicable tant
    qu'aucun texte plus récent ne le remplace.
  - Le barème d'une année est donc le plus récent dont l'année est ≤ celle du trajet. Une ligne
    saisie par un administrateur pour une année plus récente l'emporte aussitôt.
  - « À traiter » signale seulement l'absence de toute ligne applicable : coût au barème non
    calculé.
  - **À confirmer par le développeur** : s'il veut l'alerte dès qu'il manque la ligne de l'année
    en cours, il suffit de restreindre `ligne_bareme` à `annee=annee`.
- **Genre.**
  - Voiture particulière et utilitaire → barème « voiture ». Deux-roues → barème
    « motocyclette » (le cyclomoteur reste saisissable dans le barème).
- **Coût certain.**
  - Barème : km × (a × D + b) ÷ D × (1 + majoration si électrique), D = km annuels estimés.
  - Coût réel : km × (conso × prix ÷ 100 + entretien + pneus) + (assurance + amortissement) × km ÷ D,
    selon la formule de la spécification. La part d'usage pro et la TVA récupérable sur l'énergie
    sont gardées pour le lot TVA.
  - Le temps de trajet × le coût horaire du profil est ajouté au coût certain (règle de la
    spécification ; 0 si le coût horaire n'est pas renseigné).
  - Sans véhicule : seul le temps est compté.
  - Le coût réel exige consommation et prix de l'énergie (400 sinon).
- **Véhicule par défaut.** Le premier véhicule créé l'est d'office. À défaut de marqueur, la
  tournée prend le plus ancien.
- **Tournée.**
  - Elle prend les RDV non annulés, non ignorés et qualifiés, par heure de début.
  - Un RDV sans adresse localisée est sauté, et signalé dans « À traiter » pour les 7 jours à
    venir.
  - Départ d'un segment = début du RDV − durée du trajet. Départ du retour = fin du dernier RDV.
  - Les trajets d'un RDV clôturé (et le retour quand le dernier RDV est clôturé) restent figés.
    Un trajet figé ne se corrige pas à la main (409).
  - Des km saisis à la main sont gardés tant que le segment (origine, destination) ne change pas.
  - Un marqueur `retour` est ajouté à `Trajet` : sinon, un trajet dont le RDV a été supprimé
    (SET_NULL) se confondrait avec le retour.
- **Déclenchement.**
  - Un signal sur RendezVous lance `calculer_trajets` (après la validation de la transaction)
    quand le début, la fin, l'adresse ou le statut changent. Pour un déplacement, l'ancien et le
    nouveau jour sont recalculés ; la clôture n'en lance pas.
  - Le géocodage d'une adresse relance les tournées de ses RDV à venir.
  - `geocoder_adresse` avec `profil` géocode l'adresse de départ, enregistrée dans Réglages.
- **IGN.**
  - Géocodage : `data.geopf.fr/geocodage/search`, score ≥ 0,5, sinon « adresse introuvable ».
  - Itinéraire : `data.geopf.fr/navigation/itineraire`, ressource bdtopo-osrm, voiture, le plus
    rapide.
  - Sans clé. Débit limité à environ 8 appels par seconde et par processus.
  - Échec : message fixe, sans l'URL (qui porte l'adresse). La tâche échoue de façon visible et
    les anciens trajets restent.
- **Préparé pour le lot risques.** Points d'extension `COUT_RISQUE` et `LENDEMAIN_DE_SOIREE`.
  D'ici là, le coût de risque vaut 0 et « lendemain de soirée » vaut faux.
- **Service Angular `deplacements`.** Il porte les routes de ce lot. Celles des risques (risques,
  incidents, soirées, simulation, mensuel) s'y ajoutent au lot risques.

## D17 — Lot 11 : risques des déplacements

- **Risques modèles.** Les cinq risques du cahier sont créés désactivés, avec une probabilité et des
  montants à 0. Ils sont créés à la création du profil (`APRES_CREATION_PROFIL`), et la migration
  `0017` les ajoute aux profils qui existent déjà.
  - Aucune valeur par défaut n'est inventée : le cahier les fait « confirmer par le
    professionnel ». **À régler par le développeur ou le professionnel.**
  - Unités d'exposition choisies :
    - PV de stationnement et fourrière : par RDV en zone urbaine ;
    - excès de vitesse : par 100 km ;
    - sinistre : par 1 000 km ;
    - conduite après une soirée : par trajet le lendemain d'une soirée.
- **Activation.** Un risque ne s'active que si sa probabilité est > 0 et qu'au moins un de ses
  coûts (montant moyen, jours d'immobilisation ou hausse d'assurance) est > 0. Sinon : 400, avec
  un message clair. Un risque nouvellement créé l'est désactivé dans l'interface.
- **Conditions.** `conditions` accepte `{"jours": [0-6], "heures": [début, fin], "zones": [...]}`,
  chaque clé étant facultative.
  - 0 = lundi. Une plage horaire peut passer minuit.
  - Zones : urbaine, periurbaine, rurale. La zone est celle de l'adresse du RDV d'arrivée.
  - Toute autre clé est refusée.
- **Exposition.**
  - 1 par trajet ; km ÷ 100 ou ÷ 1 000 ;
  - 1 si le RDV d'arrivée est en zone urbaine (le retour n'a pas de RDV d'arrivée : 0) ;
  - 1 si le trajet est de nuit (plage du profil) ;
  - 1 s'il part avant midi le lendemain d'une soirée déclarée. Une soirée finie après minuit vaut
    pour la matinée du même jour civil.
- **Trajets annuels** (pour répartir la hausse d'assurance). Ils sont extrapolés des 12 derniers
  mois : n × 365 ÷ durée observée, avec une durée d'au moins 30 jours. Sans historique, la hausse
  d'assurance n'est pas répartie (0).
- **Recalibrage.**
  - La période observée commence au plus tard entre la création du risque et il y a un an.
  - b = expositions observées × 365 ÷ jours observés (30 jours au moins) ; a = p × b.
  - p' est borné à [0, 1] et arrondi à 6 décimales.
  - La proposition est rendue par `POST /api/incidents/` et n'est appliquée que par
    `recalibrer`.
- **Risque mensuel.** Il porte sur les trajets du mois déjà chiffrés (tournées calculées), passés
  ou prévus. Sa formule est 1 − Π(1 − p × exposition), par risque et au total, avec une exposition
  plafonnée à 1 par trajet pour rester une probabilité. Le simulateur suit le même calcul sur des
  paramètres modifiés et n'écrit rien.
- **Rechiffrage.** Toute modification d'un risque ou d'une soirée rechiffre les trajets à partir
  d'aujourd'hui (après validation de la transaction), sans rappeler l'itinéraire IGN : les km
  restent, seuls les coûts changent. Les trajets figés (RDV clôturés) ne bougent pas.
- **Accès.**
  - Risques, incidents et soirées : le professionnel seul. Le comptable reçoit 404, même avec un
    partage, car ce sont des données de comportement.
  - Les routes sont fermées (404) si le module `risques` est désactivé dans le profil.
  - Un incident ne se modifie ni ne se supprime (lecture et création seulement). Sa pièce passe
    par storage.
- **Accueil.** Le bouton « Soirée » déclare une soirée finie maintenant, puis recharge l'accueil.
  Le sous-titre de la tournée affiche le coût de déplacement et le coût de risque attendu.

## D18 — Lot 12 : TVA

- **Seuils de franchise : source officielle.**
  - Fiche `entreprendre.service-public.gouv.fr/vosdroits/F21746` (DILA), « Vérifié le 01 janvier
    2026 » : « Pour l'année 2026, les seuils de franchise en base de TVA française applicables
    restent inchangés », et le seuil unique de 25 000 € de la loi de finances pour 2025 « a été
    abandonné ».
  - Valeurs chargées pour 2026 :
    - prestations de services : 37 500 € (seuil), 41 250 € (seuil majoré) ;
    - ventes : 85 000 € et 93 500 €.
  - Le BOFiP et la page impots.gouv.fr consultés ont répondu 404 : seule la fiche service-public
    a été lue. **À confirmer par le développeur** si une source de rang supérieur est exigée.
  - Les seuils d'avocats et d'auteurs ne sont pas chargés (hors du cœur de cible).
  - Chargement : migration `0019`, plus la commande `charger_seuils_tva`, idempotente : une ligne
    corrigée par un administrateur n'est jamais remplacée.
  - 2027 n'est pas publié : au 1er janvier, l'alerte « seuil de l'année absent » s'affichera
    jusqu'à ce qu'un administrateur le saisisse (Listes communes).
- **Nature d'activité.** Le cahier parle de « la nature d'activité du profil » sans champ
  correspondant. Ajout de `ProfilPro.nature_activite_tva` (prestations de services par défaut),
  réglable dans Réglages.
- **CA de l'année** (suivi du seuil) : paiements encaissés de l'année civile, hors utilisations de
  bons (la vente est déjà comptée) et hors pourboires. Les remboursements de signe négatif
  viennent en déduction.
- **Éléments datés et corrections.**
  - Le calcul part d'éléments datés :
    - part de paiement affectée et encaissée ;
    - vente de bon à usage unique, utilisation de bon à usages multiples, bon expiré ;
    - frais Stripe/SumUp ;
    - achat validé.
  - Une période figée garde dans son instantané la contribution de chaque élément.
  - Un élément d'une période figée qui apparaît, change ou disparaît ensuite (affectation tardive,
    paiement passé « remboursé », avance devenue hors champ) n'y est jamais recalculé. La
    différence va sur la première période non figée qui suit, marquée « correction », avec une
    mention.
  - Un élément daté avant la première période existante est ignoré : il a été déclaré hors de
    l'app.
- **Collectée.**
  - Ventilation par taux au prorata des lignes du RDV ; le dernier taux absorbe l'arrondi.
  - Un RDV sans ligne chiffrée est compté au taux normal, signalé dans la décomposition.
  - Ne comptent pas : paiements non affectés, en attente, affectations non validées, pourboires,
    paiements « utilisation de bon » (l'`UtilisationBon` fait foi), ventes de bons à usages
    multiples.
  - Bon à usage unique : TVA à la vente, au taux de la prestation offerte, sinon 20 %.
  - Bon expiré « soumis » : TVA sur le solde restant le lendemain de l'échéance. Un bon à usage
    unique expiré ne change rien : sa TVA a été payée à la vente.
  - Avance conservée « hors champ » (réglage du profil) : sa part sort de la TVA collectée.
- **Déductible et autoliquidation.**
  - Achats validés : TVA × part récupérable de chaque ligne.
  - Immobilisations : aucun modèle n'en porte encore, donc 0 (ligne gardée pour la suite).
  - Fournisseur hors de France : TVA due et déductible au même taux (autoliquidation).
  - Frais Stripe/SumUp : autoliquidés au taux normal de 20 %, comme le dit le cahier (« charge
    soumise à autoliquidation »). **À valider avec le comptable** : selon le contrat, certains
    frais de paiement sont exonérés.
- **Crédit.** Le crédit d'une période (déductible > brute) est reporté sur la suivante, s'il a été
  calculé.
- **Cases.**
  - CA3 : repères des lignes du formulaire 3310-CA3 (08, 9B, 09, 16, 19, 20, 22, 23, 25, 28 ;
    bases A1, A3/B2, E2).
  - CA12 : libellés seulement, sans numéro, pour ne pas en inventer.
  - L'app ne dépose rien et n'appelle aucun service fiscal.
- **Périodes.**
  - Périodicité du profil ; à défaut, mensuelle au réel normal et annuelle au réel simplifié.
    Formulaire : CA12 si annuelle, sinon CA3.
  - La tâche quotidienne crée la période du jour et comble les trous depuis la dernière ; elle
    est idempotente.
  - Une période ouverte ou calculée se modifie ou se supprime ; recalée, elle repasse
    « ouverte ».
  - Les périodes ne se chevauchent pas. Une période déclarée ou payée est figée : 409.
- **Accès.** En franchise : 403 lisible sur les périodes ; module TVA désactivé : 403. Le suivi du
  seuil reste ouvert, et l'entrée de navigation devient « Seuil de franchise ». Le comptable lit
  les périodes, sans agir.

## D19 — Lot 13 : charges et rentabilité

- **Montants.**
  - Au réel, tout est HT : la TVA récupérable n'est pas un coût. En franchise, tout est TTC : le
    professionnel garde tout, et toute TVA payée est un coût.
  - Une charge fixe se saisit au montant de la facture (TTC), et sa TVA est retirée au réel.
- **Marge = argent.**
  - Le temps n'est pas un coût dans la marge : il sert au taux horaire réel, marge ÷ heures
    (RDV + trajets).
  - Le coût d'un trajet entre donc sans sa part de temps valorisé (coût certain − minutes × coût
    horaire). Sinon le temps serait compté deux fois.
- **Coût de revient d'un RDV.** Matières + commission du canal + frais de paiement affectés +
  trajets + coût de risque + part des charges fixes + cotisations à taux.
  - Matières : sorties de stock du RDV au CUMP, plus la TVA d'achat qui reste un coût.
  - Commission du canal : HT au réel, au taux de TVA de la commission.
  - Trajets : sa part du retour comprise (D16).
  - Coût de risque : professionnel seulement.
  - Part des charges fixes : charges du mois × (minutes du RDV + trajets) ÷ minutes de tous les
    RDV clôturés du mois.
  - Seuls les RDV clôturés comptent.
- **Charges ramenées au mois.**
  - Trimestrielle ÷ 3, annuelle ÷ 12.
  - Ponctuelle : le mois de sa date seulement, et la date est exigée.
  - Matériel amorti : montant ÷ (années × 12), à partir du mois de `date_debut`, puis 0 à la fin
    de l'amortissement ; sans date, toujours.
  - Cotisations à taux : taux × CA du mois. Le taux n'est permis que pour les cotisations.
  - Une charge exige un montant ou un taux.
  - `date_debut` future : rien avant.
  - La contrainte `charge_amortissement_duree` exige explicitement une durée non nulle : un CHECK
    SQL laisse passer NULL.
- **Amendes et risques jamais en charges.** Un libellé de charge qui évoque une amende, un PV, une
  contravention, une fourrière ou une franchise de sinistre est refusé (400). Le message renvoie
  aux incidents. Les risques n'apparaissent ni dans la TVA (D18) ni dans les charges.
- **Totaux.**
  - Marge nette = CA − coûts variables − charges fixes de tous les mois de la période − cotisations
    à taux. Les charges d'un mois sans RDV restent dues.
  - Seuil de rentabilité mensuel = charges fixes mensuelles moyennes ÷ (taux de marge sur coûts
    variables − taux des cotisations). Il est aussi exprimé en RDV par mois : charges ÷ marge
    moyenne par RDV, arrondi au-dessus.
- **Axes.**
  - Prestation : CA de chaque ligne ; coût et temps au prorata du CA des lignes.
  - Client, zone (zone de l'adresse ; « inconnue » sans adresse), jour de la semaine, mois.
  - Période par défaut : du début du mois d'il y a 12 mois à aujourd'hui. Chaque ligne liste ses
    RDV (50 au plus), chacun avec « Expliquer la marge ».
- **Simulateur.**
  - Il porte sur les RDV clôturés de la période qui contiennent la prestation.
  - Le nouveau prix TTC remplace celui de ces lignes ; la commission et les cotisations à taux
    suivent. Le temps et les charges fixes ne bougent pas.
  - Il n'écrit rien.
- **`COUT_TEMPS`** (coût de revient d'une prestation, laissé ouvert au lot 9) : charges fixes des
  12 derniers mois ÷ minutes travaillées × minutes de la prestation. Rien tant qu'il n'y a ni
  charge ni RDV clôturé.
- **Fiche client.** La marge provisoire (D11) devient la somme des marges des RDV clôturés du
  client.
- **Explications** (`/api/explications/{calcul}/{id}/`).
  - Calculs expliqués, par objet :
    - RDV : `cout_de_revient_rdv`, `marge_rdv`, `reste_a_payer` ;
    - trajet : `cout_trajet`, `cout_risque_trajet` ;
    - période de TVA : `tva_periode` ;
    - année : `ca_annuel_vs_seuil` ;
    - prestation : `cout_matiere_prestation`, `cout_de_revient` ;
    - article : `cump_ht`, `quantite_en_stock` ;
    - bon : `solde_restant_bon` ;
    - mois `AAAAMM` : `charges_fixes_mensuelles`, `taux_horaire_reel`, `seuil_de_rentabilite`,
      `risque_mensuel`.
  - Non couverts, car leur réponse porte déjà sa raison : `dans_delai_sans_frais`,
    `ecart_attestation`, `recalibrage_risque` (rendu à la déclaration d'incident),
    `diagnostic_connexion`, `simulation_prix`.
  - Un calcul inconnu ou l'objet d'un autre professionnel : 404. Les calculs de risque sont fermés
    au comptable (404).
  - Les termes de `marge_rdv` et `cout_de_revient_rdv` retombent sur le total (testé).
- **Comptable.** Il lit les charges, la rentabilité (sans coûts de risque, `avec_risque: false`)
  et les explications non liées au risque. Il n'écrit rien.
- **Graphique « Marge par axe ».** Une seule série (la marge), en barres horizontales du jeton
  `--accent`. Une marge négative part d'un zéro central, en `--text-mute`. Pas de légende (une
  seule série), une valeur au bout de chaque barre, et une info-bulle (CA, coût, marge %) au
  survol et au focus. Le tableau « Détail » sert de vue tabulaire.

## D20 — Lot 14 : liens Stripe depuis le RDV

- **Forme du lien.** On utilise un Stripe Payment Link à usage unique
  (`restrictions[completed_sessions][limit]=1`), avec la page de confirmation hébergée par Stripe.
  Pas de Checkout Session :
  - elle expire au bout de 24 h au plus, alors qu'une avance se relance jusqu'à 48 h avant ;
  - elle exige une URL de retour, et l'app n'a aucune page publique (tout est derrière Keycloak).
- **Création.** Un prix est d'abord créé (`POST /v1/prices`, nom « Arrhes — RDV du … (réf. CODE) »),
  puis le lien.
  - Métadonnées `rendez_vous_id`, `code` et `nature` sur le lien et sur le paiement
    (`payment_intent_data[metadata]`).
  - La nature et son explication (arrhes : art. 1590 du Code civil ; acompte : engagement ferme)
    sont écrites sur la page de paiement (`custom_text`) et sur la confirmation.
  - Chaque appel porte une clé d'idempotence. En cas d'erreur, un message fixe est rendu, jamais
    l'URL ni le corps de la réponse.
- **Clé Stripe.** Les liens exigent l'écriture sur « Prices » et « Payment Links », alors que la clé
  du lot 8 est en lecture (D14). Une clé sans ces droits (403) donne un message qui dit quels droits
  ajouter. **Action du développeur ou du professionnel** : étendre la clé restreinte.
- **Lien enregistré** : modèle `LienPaiement` ajouté (RDV, nature, montant, identifiant Stripe, URL,
  envoyé le).
  - Au paiement, le lien enregistré fournit le RDV et la nature, même si Stripe ne recopiait pas
    les métadonnées du lien sur la session.
  - L'affectation en lien direct, certaine et validée, passe ensuite par le rapprochement existant
    (lot 5).
  - « Renvoyer » renvoie le même lien par email, sans en créer un autre.
- **Montants.**
  - Par défaut : l'avance restante (demandée − payée), à la nature du RDV, sinon celle du profil,
    sinon arrhes. Pour le solde : le reste à payer.
  - Montant ≤ 0 ou supérieur au reste à payer : 400.
  - RDV clôturé, annulé, non honoré ou ignoré : 409. Stripe non connecté : 409.
  - Le comptable peut lire les liens, mais ne les crée pas.
- **Email.** Envoyé par oauth-hub (voir D27), au client du RDV, avec le lien, la nature et son explication.
  Un client sans email : 400 (« copiez le lien »).
- **Relance.** « À traiter » (calculé à chaque lecture) montre les avances non payées à moins de
  `delai_relance_avance_heures`, avec un bouton « Renvoyer le lien », ou « Envoyer un lien » s'il
  n'y en a pas encore. La tâche quotidienne `avances_non_payees` les recense et garde leur nombre
  dans son message : elle n'envoie rien d'elle-même, car la relance reste un geste du
  professionnel.

## D21 — Lot 15 : code de référence et diagnostic des sources

- **Ordre et code tolérant déjà tenus.** L'ordre de rapprochement (lien direct, saisie depuis le
  RDV, code de référence, score) et la comparaison du code après normalisation (espaces, tirets,
  ponctuation, casse) existaient depuis le lot 5. Le lot 15 les fixe par des tests nommés :
  - un code trouvé dans le libellé, la description ou une note de métadonnées ;
  - le code d'un autre professionnel ignoré ;
  - deux codes dans le même libellé ne tranchent pas : on passe au score.
- **Diagnostic des sources** (`GET /api/diagnostic-sources/?du=&au=`). Fenêtre par défaut : les
  90 derniers jours.
  - Il porte sur les paiements encaissés affectables de la période.
  - Un paiement qui a plusieurs affectations validées compte une seule fois, pour sa première
    méthode dans l'ordre de rapprochement.
  - Les paiements non affectés sont classés « en suggestion » ou « sans candidat ».
  - Un conseil propre à la source s'affiche quand moins de la moitié de ses paiements s'affectent
    automatiquement (lien, saisie, code ou score).
- **Écran de clôture.** Il affiche le code de référence du RDV, avec un bouton « Copier le code »
  (presse-papiers) à transmettre au client pour un virement ou un paiement SumUp. Le code est
  ajouté à la réponse `GET /api/rdv/{id}/cloture/`.

## D22 — Lot 16 : écriture d'agenda, Outlook, iCal

- **Exécution de `ecrire_agenda`.** oauth-hub ne délivre le jeton Google ou Microsoft qu'au nom de
  l'utilisateur connecté, et le jeton ne se garde pas (D3). Le worker ne peut donc pas écrire seul.
  - La requête qui crée, déplace, qualifie, annule ou supprime un RDV, ou qui résout un conflit en
    gardant l'app, met seulement la tâche en file (concurrence : une par RDV).
  - La tâche est exécutée hors de cette requête par `POST /api/agenda/ecrire/` (nouvelle route,
    authentifiée, réservée au professionnel). L'interface l'appelle juste après chaque changement ;
    `POST /api/agenda/synchroniser/` l'appelle aussi. Le jeton passe en mémoire, il n'est jamais écrit.
  - Ces tâches portent le drapeau `session` : le worker ne les prend jamais.
  - Une modification faite alors que l'app est fermée (par exemple un import) est écrite à la
    prochaine ouverture.
  - **Pour revoir** : avec un compte de service oauth-hub, le worker pourrait écrire seul.
- **Quels RDV.**
  - Un RDV créé dans l'app est écrit dès sa création, même « à qualifier » (statut par défaut d'un
    RDV saisi), sauf s'il est ignoré.
  - Un RDV importé de l'agenda d'écriture lui-même n'y voit réécrire que ses heures (déplacement) ou
    sa suppression (annulation), jamais son texte.
  - Un RDV importé d'un autre agenda (iCal, Planity…) n'est pas recopié, pour éviter un doublon.
  - Si l'agenda externe fait foi, rien n'est mis en file : l'app n'écrit jamais. iCal est en lecture
    seule.
  - Si deux connexions ont un agenda d'écriture, seule la première dans l'ordre des connecteurs
    (Google, puis Outlook) écrit.
- **Contenu de l'événement.**
  - Titre « Nom Prénom — Prestations », la convention que la lecture sait relire.
  - Lieu : l'adresse du RDV.
  - Description : le code de référence et le téléphone du client. L'agenda est celui du
    professionnel, et le guide demandait déjà le téléphone dans la description.
  - Une annulation ou une suppression retire l'événement. Un événement supprimé de l'agenda entre
    deux écritures est recréé (seulement pour un RDV de l'app).
- **Pas de double à la relecture.** Un RDV écrit garde la source « app », avec l'identifiant de
  l'événement, l'agenda et l'etag. La lecture reconnaît l'événement (source, ou app avec le même
  agenda) ; un etag identique vaut « inchangé ».
- **Échec.** Il est enregistré et visible, jamais silencieux :
  - la tâche passe « échouée », avec un message fixe sans URL ;
  - la connexion passe « en erreur » ou « à reconnecter » ;
  - « À traiter » affiche « Rendez-vous non écrit dans l'agenda ».
  - La synchronisation suivante remet en attente la dernière écriture échouée de chaque RDV.
- **Outlook.**
  - Lecture par Microsoft Graph : agendas `/me/calendars`, synchro incrémentale
    `calendarView/delta` (deltaLink gardé par agenda, comme le syncToken Google), suppressions
    reprises (`@removed`), événements sur la journée entière ignorés, heures demandées en UTC.
  - Un lien de page qui ne vise pas `graph.microsoft.com/v1.0` est refusé : le jeton n'y part pas.
  - Le jeton Microsoft vient d'oauth-hub, fournisseur `OAUTH_HUB_SLUG_MICROSOFT` (par défaut
    `microsoft`, réglable par `env_set`).
  - Le connecteur passe « disponible » et son guide est publié (migration 0022).
- **iCal.** Le guide est complété : lecture seule, où trouver l'adresse secrète, délais des flux.
  Les guides Google et Outlook expliquent l'agenda d'écriture et « quel agenda fait foi ».
- **Actions humaines.**
  - oauth-hub doit proposer un fournisseur Microsoft et, pour Google comme pour Microsoft, une
    portée en écriture sur les agendas (`calendar.events` ; `Calendars.ReadWrite`).
  - L'app doit figurer dans les « Apps autorisées » d'oauth-hub (déjà noté en D3).

## D23 — Lot 17 : aide évolutive

- **Markdown assaini, rendu par le serveur, sans dépendance.**
  - Tout le texte est échappé d'abord. Viennent ensuite paragraphes, listes `-` et `1.`, titres `##`,
    gras, italique, code et liens.
  - Liens admis : `http(s)`, `mailto`, internes `/aide/<slug>#<ancre>` et `#<ancre>`. Un autre lien
    reste du texte.
  - Liens externes : `target="_blank" rel="noopener noreferrer"`. Liens internes : classe
    `lien-interne` ; la page les suit par le routeur, sans recharger.
  - À l'écriture (POST/PATCH), un texte qui contient une balise dangereuse (`script`, `iframe`,
    `svg`, `img`…), un attribut `on…=` ou un lien `javascript:`, `data:` ou `vbscript:` est refusé
    avec un message clair, même s'il serait échappé au rendu.
  - Ancres : minuscules, chiffres, `-` et `_`, uniques dans l'article.
  - L'interface place les ancres elle-même (`[id]`) et n'insère que le HTML rendu par le serveur, que
    le nettoyeur d'Angular repasse.
- **Recherche.** Insensible à la casse et aux accents, sur le titre, les mots-clés, les titres et
  les contenus des sections. Chaque mot doit être trouvé ; classement : titre, puis mots-clés, puis
  le reste. Faite en Python sur les articles publiés (quelques dizaines), puis paginée.
- **Ordre de la page d'aide** (`GET /api/aide/`).
  - D'abord les connecteurs que le professionnel a reliés (une connexion existe, quel que soit son
    état), puis les autres disponibles, puis « bientôt » ; les connecteurs retirés sont masqués.
  - Ensuite les articles par catégorie, dans l'ordre des catégories du modèle, sans les guides (ils
    sont avec leur connecteur).
  - Les brouillons ne sont visibles que des administrateurs.
- **Aide en contexte.**
  - Deux articles ajoutés (migration 0024) : « Pourquoi un paiement n'est pas affecté » (une
    section par raison, plus « rdv-mal-titre ») et « Les écrans de l'app » (une section par écran).
  - La table écran → ancre est servie par `GET /api/aide/` (`ecrans`). Le bouton « ? », placé dans
    la barre de l'app (bandeau latéral et barre mobile) plutôt que répété sur chaque page, ouvre
    l'ancre de l'écran courant (le plus long préfixe gagne).
  - « À traiter » : un paiement non affecté porte l'ancre de sa raison, une suggestion celle de
    « plusieurs candidats », un RDV importé à qualifier celle du « RDV mal titré ».
- **Raison d'un échec** (calculée, jamais stockée), testée dans cet ordre :
  - plusieurs suggestions ouvertes ou plusieurs codes : `plusieurs_candidats` ;
  - aucun RDV dans la fenêtre : `hors_fenetre` ;
  - aucun candidat au bon montant : `montant_different` ;
  - deux candidats à égalité : `plusieurs_candidats` ;
  - payeur ni par email ni par nom : `payeur_inconnu` ;
  - sinon : `sans_code`.
- **Diagnostic par connexion** (`GET /api/connexions/{id}/diagnostic/`).
  - Il porte sur les 30 derniers jours, pour la source de la connexion : Stripe, SumUp et Wecasa
    (relevé) par leur source ; virement, Lydia, PayPal, espèces et chèque par la saisie manuelle de
    ce moyen.
  - Une connexion d'agenda rend 0 paiement et son guide.
  - Il est réservé au professionnel (le comptable ne voit pas les connexions).
- **Illustrations.**
  - Elles vont dans un espace storage commun à l'aide (pseudo-propriétaire
    `aide-commune@pro-domicile`, même préfixe `pro-domicile-` : D4), pas dans l'espace d'un
    professionnel.
  - Le type est vérifié sur les premiers octets (PNG, JPEG, WebP, GIF ; pas de SVG), 5 Mo au plus.
  - Lecture par `GET /api/aide/illustrations/{id}/fichier/`, jeton en en-tête. Une illustration
    d'un brouillon n'est lue que par les administrateurs.
  - À la suppression d'un article, ses fichiers sont retirés autant que possible ; un échec du
    stockage laisse un fichier sans lien, sans conséquence.
  - Le dépôt dépend du ticket storage de D4.

## D24 — Lot 19 : sites publiés sur GitHub Pages (backend)

Choix laissés ouverts par le contrat du chantier `pro-domicile-pages` (v1, § 8), tranchés ici.

- **Modèles.** `Site` (brouillon : projet GrapesJS en JSON, version), `PageSite` (une ligne par page :
  métadonnées, HTML et CSS **déjà nettoyés**), `MediaSite` (métadonnées ; octets dans storage,
  `sites/<site>/<media>`). Migration `0025_sites`. Identifiants UUID.
  - `Site.depot_github_id` : identifiant GitHub du dépôt créé par l'app. Sans lui, un dépôt créé
    dont le premier commit a échoué (il n'a encore que le README, pas de marqueur) était ensuite
    refusé comme « étranger » (constaté en test). Changer le nom du dépôt l'oublie.
  - `Site.publication_depuis` : verrou de publication, périmé au bout de 5 minutes (processus tué).
- **Vues** : `api/views/sites.py` (APIView, pas de ViewSet : réponses exactes du contrat) ;
  publication `api/services/github_pages.py` ; assistant `api/services/pages_assistant.py` ;
  nettoyage `api/services/nettoyage.py`.
- **Nettoyage : `nh3==0.3.8`** (MIT, publié le 2026-11-17) pour le HTML, filtre CSS maison.
  - Le HTML passe deux fois dans `nh3` : la première avec un filtre d'attributs (URL, CSS des
    `style`, iframe YouTube/Vimeo), puis les réécritures (`<button>` → `<a class="bouton">`,
    `rel="noopener"`), puis une seconde passe avec la liste finale : ce qui sort a toujours été
    validé par `nh3`.
  - CSS : déclaration par déclaration ; at-règles gardées : `@media`, `@font-face`, `@keyframes`,
    `@supports` (le reste, dont `@import`, `@charset`, `@namespace`, retiré). Une déclaration est
    retirée si elle contient un échappement `\`, `<`, `expression(`, `javascript:`, `image-set(`,
    ou une `url()` non permise ; les commentaires sont supprimés **sans espace** (« expr/**/ession(»
    reste visible comme `expression(`).
  - URL relatives refusées en plus de `..` : `//hôte`, `\`, `%2e%2e`. Mo = 1 048 576 octets.
  - `nettoye[].retire` : libellés courts (`<script>`, `attribut onclick`, `href : adresse refusée`,
    `css : @import`, `<button> → lien « bouton »`…). La réponse ne liste que les pages où quelque
    chose a été retiré.
  - Table de cas commune au frontend : `api/tests/nettoyage_cas.json` (39 cas).
- **`nom_publie`** : nom de fichier sans accents, minuscules, `[a-z0-9-]`, 60 caractères, extension
  tirée du type **reconnu sur les octets** ; vide ⇒ `media` ; collision ⇒ `-2`, `-3`…
  Un type déclaré par le navigateur qui contredit les octets est refusé ; `application/octet-stream`
  prend le type des octets. Au-delà de 25 Mo : 413 ; au-delà de la limite du type : 400 `trop_gros`.
- **Publication.**
  - Branche : celle par défaut du dépôt (`main` pour un dépôt créé avec les réglages GitHub par
    défaut), pour le commit comme pour Pages.
  - Ordre : verrou → pages et médias cités vérifiés (sans réseau) → jeton GitHub (oauth-hub) →
    GitHub. Le budget de 90 s court depuis le début ; la mise à jour de la branche est la dernière
    écriture. L'activation de Pages, après le commit, a son propre délai et n'échoue jamais.
  - `fichiers` = entrées du commit (écrites ou supprimées) ; `inchanges` = fichiers identiques au
    dépôt. Rien de changé ⇒ aucun commit, `commit` = tête actuelle.
  - Dépôt existant sans notre marqueur (ou marqueur d'un autre site), privé, renommé (301), ou nom
    déjà pris (422 à la création) ⇒ `depot_etranger`.
  - Toute erreur de publication (sauf `publication_en_cours`) passe le site à `etat: "erreur"` et
    remplit `erreur` ; le site publié reste en ligne.
  - Codes ajoutés au contrat (amendement PB-01) : `oauth_hub_indisponible` (502) et
    `oauth_hub_non_autorise` (403) sur `publier/`, `stockage_indisponible` (502) sur `publier/`,
    `POST medias/`, `DELETE medias/{mid}/` et `DELETE sites/{id}/`.
- **`github/etat/`** : `connect_url` est rendu même quand le compte est relié (pour en changer).
- **Assistant.** Invite système dans `pages_assistant.INVITE` ; le contexte de la page (HTML, sélection,
  médias) part dans un second message système. Arguments facultatifs complétés avant d'être rendus
  (`cible: null`, `position: "fin"`, `ecran: "tous"`) : le frontend reçoit toujours la forme entière.
  Une action est retirée si son nom est hors liste, si ses arguments ne suivent pas le schéma, si
  son HTML est vide après nettoyage, si elle cite un média absent du site, ou si un style ou une
  adresse est refusé par le nettoyage. Le HTML gardé est rendu nettoyé.
- **Taille des requêtes** : `DATA_UPLOAD_MAX_MEMORY_SIZE` = 50 Mo (un brouillon de 30 pages tient
  dans une requête).

## D25 — Qualifier un RDV à la saisie (2026-12-29, décision du professionnel)

- `POST /api/rdv/` accepte `qualifier` (booléen, facultatif). Vrai : le RDV passe de « à qualifier » à
  « prévu » dans la même transaction, par la même transition que `POST /api/rdv/{id}/qualifier/`.
  Absent ou faux : il reste « à qualifier », comme avant.
- Le formulaire de l'agenda propose « Prévu » (présélectionné) ou « À qualifier plus tard ».
- `PATCH` avec `qualifier` est refusé (400). Les RDV importés d'un agenda ne changent pas.

## D26 — Annuler un RDV « à qualifier » (2026-12-30, décision du professionnel)

- `POST /api/rdv/{id}/annuler/` est permis depuis « à qualifier », avec les mêmes effets que depuis
  « prévu » : annulation enregistrée, sort de l'avance, événement retiré de l'agenda quand l'app fait
  foi. L'écran le proposait déjà (D10), le serveur répondait 409.
- « Ignorer » reste le geste pour un événement importé qui n'est pas un rendez-vous.

## D27 — Emails envoyés par oauth-hub (2026-12-31, décision du professionnel)

- Jusqu'ici aucun compte d'envoi n'était réglé : les emails restaient dans le journal du conteneur, et la
  facture passait quand même à « envoyée ».
- **Compte d'envoi** : celui de la personne connectée, réglé dans oauth-hub (« Mon email ») ; sinon celui
  du propriétaire de l'app, sinon le compte de repli du lab. L'app n'a plus aucun réglage SMTP
  (`api/lab_mail.py`, copie identique du gabarit du lab).
- **Ce que voit le client** : la raison sociale comme nom d'expéditeur (« Pro Domicile » si elle est vide),
  et ses réponses vont à l'email du professionnel (`services/emails.py`).
- **Un échec d'envoi n'annule rien et se voit.**
  - Facture : elle reste « émise », numéro et PDF gardés ; `POST /api/factures/{id}/emettre/` répond 200
    avec la raison dans `message`. « Envoyer par email » permet de réessayer.
  - Lien de paiement créé : 201, le lien est rendu, `envoye_le` vide, raison dans `message`.
  - Renvoi d'un lien : 502 (504 si oauth-hub n'a pas répondu à temps), `{"code": "mail_error", "detail"}`.
  - `manage_url` et `manage_label` accompagnent la raison quand elle se corrige dans oauth-hub ; l'écran
    en fait un lien, suivi seulement sous `/oauth-hub/`.
- **Rien n'est annulé en base après un effet externe.** Émission en trois temps, chacun validé avant le
  suivant : numéro, PDF dans storage, email. Le lien Stripe est enregistré avant l'envoi. À la clôture qui
  facture, le PDF n'est déposé qu'une fois la clôture validée.
- Un client sans email est refusé (400) avant tout effet : la facture reste en brouillon.
