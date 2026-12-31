# Cahier des charges — Pro à domicile

Spécification App Builder n° 24, état du 2026-12-04T21:57:30+01:00.
Empreinte de la spécification : sha256:4cc828cc194671161513b1969f9cb31b171632a7362ec35e7d8faded0c170378.

Ce document est généré depuis la spécification ; il se lit avant tout lot de la feuille de route. En cas d'écart entre ce texte et une règle du lab (`CLAUDE.md` du projet), la règle du lab l'emporte.

## 1. Objet

Application pour les professionnels indépendants qui travaillent au domicile de leurs clients, sur rendez-vous (esthéticienne, coiffeuse, masseuse…). Le RENDEZ-VOUS est le pivot : l'utilisateur ne fait qu'un geste par RDV, le clôturer (prestations faites, produits consommés pré-remplis, paiement rattaché, avance de réservation déduite) ; stock, TVA et rentabilité en découlent. L'app centralise les paiements (plusieurs sources) et l'agenda, et calcule automatiquement : à quel RDV correspond chaque paiement, les frais kilométriques (y compris des risques probabilistes), le stock et le coût matière de chaque prestation, le bilan de TVA et la rentabilité réelle. Règle d'accès par défaut : toutes les données appartiennent à leur professionnel (owner) ; le comptable lit par partage (shared, lecture seule). ORDRE DES LOTS VOULU (fonctionnel) — avant d'ouvrir le Lot 2, l'agent de développement réécrit FEUILLE_DE_ROUTE.md dans cet ordre, au format exigé par le lab, en rangeant dans chaque lot les modèles, endpoints, règles, jobs, pages et tests qui le concernent : 2 socle, avec catégories, variantes, historique des prix, archivage et duplication des prestations, plus le catalogue de connecteurs et le modèle des articles d'aide (sans page d'aide) ; 3 paiements manuels, affectation, À traiter v1, factures, avec les guides complets Espèces, Chèque, Virement, Lydia/Sumeria, PayPal et les articles « Premiers pas » et « Comprendre les chiffres » ; 3 bis imports (prestations d'abord, puis clients et articles) et export, avec le guide Import de fichier ; 3 ter Google Agenda en lecture, règles d'import, reprise 12 mois, avec les guides Google Agenda, Zen Agenda, Planity, Treatwell ; 3 quater Stripe en lecture, SumUp, fenêtres de rapprochement, bons cadeaux, Wecasa, avec leurs guides ; 4 stock ; 5 déplacements ; 6 risques ; 7 TVA ; 8 charges et rentabilité ; 9 liens Stripe depuis le RDV ; 10 rapprochement par code de référence et diagnostic des sources ; 11 écriture d'agenda, Outlook, iCal, avec leurs guides ; 12 aide évolutive : page d'aide, recherche, aide en contexte, diagnostic par connexion (qui n'a de sens qu'après les lots 9 à 11). Chaque lot qui livre un connecteur rédige son guide complet (6 sections) et le passe « disponible ».

- Nom du projet dans le lab : `pro-domicile`
- Type d'app : Django + Angular

## 2. Accès et cloisonnement

Groupes autorisés : `pro-domicile`.
Être connecté au lab ne donne accès à rien : deux verrous, à ne jamais retirer.
1. Le flow Keycloak du client refuse à la connexion qui n'est dans aucun de ces groupes (posé par le lab).
2. L'API vérifie elle-même le client émetteur du jeton (`azp`) et les groupes (`api/authentication.py` du gabarit).

### Rôles de l'app

- `admins` (groupe Keycloak) — Administrateur (groupe Keycloak admins) : seul à modifier les listes communes (métiers, prestations modèles, barème kilométrique). Ne voit pas pour autant les données des professionnels.
- `comptable` (rôle sur un objet, porté par `PartageComptable`) — Comptable invité par un professionnel : lecture seule sur les données de ce professionnel, sans accès aux notes clients, aux fiches santé ni aux réglages de connexion.

### Routes publiques

- `POST /api/webhooks/stripe/{jeton}/` — Appelé par Stripe, pas par un utilisateur ; chaque professionnel a son propre compte Stripe, donc son propre secret de signature.

## 3. Règles métier

- **Listes communes initiales** (nature side_effect ; porte sur `Metier` ; tenue par `GET /api/metiers/`, `GET /api/modeles-prestation/`) — Une migration de données crée les métiers (esthéticienne, coiffeuse, prothésiste ongulaire, maquilleuse, masseuse (bien-être), socio-esthéticienne, autre ; « données de santé possibles » vrai pour esthéticienne, masseuse et socio-esthéticienne) et les prestations modèles d'esthéticienne et de masseuse (voir ModelePrestation). Idempotente : ne recrée ni n'écrase rien d'existant.
- **Listes communes réservées aux administrateurs** (nature access ; porte sur `Metier` ; tenue par `POST /api/metiers/`, `PATCH /api/metiers/{id}/`, `DELETE /api/metiers/{id}/`, `POST /api/modeles-prestation/`, `PATCH /api/modeles-prestation/{id}/`, `POST /api/bareme-km/`, `POST /api/seuils-tva/`, `POST /api/connecteurs/`, `PATCH /api/connecteurs/{id}/`, `POST /api/aide/articles/`, `PATCH /api/aide/articles/{slug}/`) — Seul le groupe admins crée, modifie ou supprime Metier et ModelePrestation (et plus tard le barème kilométrique). Un administrateur ne voit pas pour autant les données des professionnels (aucune portée élargie sur les modèles owner).
- **Canaux créés au démarrage** (nature side_effect ; porte sur `ProfilPro` ; tenue par `PUT /api/profil/`) — À la création du profil, créer pour ce professionnel les canaux direct (type direct, commission 0), Zen Agenda en ligne (agenda_en_ligne) et Wecasa (plateforme, plateforme_reverse), s'ils n'existent pas.
- **Choisir un métier propose les prestations modèles** (nature side_effect ; porte sur `ProfilPro` ; tenue par `GET /api/profil/prestations-proposees/`, `PUT /api/profil/`) — Choisir ou changer de métier (principal ou secondaire) PROPOSE les prestations modèles de ce métier à cocher ; rien n'est créé sans coche, aucune prestation existante n'est modifiée ni supprimée.
- **Prestation copiée depuis un modèle** (nature invariant ; porte sur `Prestation` ; tenue par `POST /api/prestations/depuis-modeles/`, `PUT /api/profil/`) — Une prestation créée depuis un modèle copie nom, durée, taux de TVA et prix indicatif ; elle appartient ensuite au professionnel et reste modifiable. Modifier ou supprimer le modèle ne la change jamais (modele_origine passe à vide si le modèle disparaît).
- **Code de référence du RDV** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/rdv/`) — À la création, générer un code de 6 caractères tirés de l'alphabet sans O, 0, I, 1, unique par professionnel (nouveau tirage en cas de collision). Jamais modifiable ensuite.
- **Chevauchement de RDV signalé** (nature validation ; porte sur `RendezVous` ; tenue par `POST /api/rdv/`, `PATCH /api/rdv/{id}/`) — Un RDV qui chevauche un autre RDV non annulé du même professionnel est accepté, mais la réponse porte un avertissement listant les RDV en conflit (pas de blocage).
- **RDV clôturé figé** (nature invariant ; porte sur `RendezVous` ; tenue par `PATCH /api/rdv/{id}/`, `DELETE /api/rdv/{id}/`, `POST /api/rdv/{id}/lignes/`, `PATCH /api/lignes-rdv/{id}/`, `DELETE /api/lignes-rdv/{id}/`, `POST /api/rdv/{id}/rouvrir/`) — Un RDV au statut cloture ne se modifie plus (ni lui, ni ses lignes) : toute modification est refusée. Seule l'action rouvrir est possible ; elle crée une ReouvertureRdv (motif obligatoire, état avant réouverture) et ramène le RDV à effectue.
- **Agenda externe qui fait foi** (nature validation ; porte sur `RendezVous` ; tenue par `POST /api/agenda/synchroniser/`, `POST /api/conflits-agenda/{id}/resoudre/`, `PATCH /api/rdv/{id}/`) — Si le profil indique agenda_qui_fait_foi = agenda_externe, l'app ne crée, ne déplace ni ne supprime aucun RDV dans l'agenda synchronisé : pour un RDV de source externe, début, fin, client et adresse viennent de l'agenda ; l'app n'enrichit que ses propres champs (lignes, canal, avance, statut, commentaire).
- **Identifiant externe unique par source** (nature invariant ; porte sur `RendezVous` ; tenue par `POST /api/agenda/synchroniser/`, `POST /api/webhooks/stripe/{jeton}/`, `POST /api/imports/releve-plateforme/`) — Pour un même professionnel, un couple (source, identifiant externe) ne correspond qu'à un seul RDV ; un import ré-joué met à jour au lieu de dupliquer.
- **Avance du RDV** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/rdv/`, `GET /api/rdv/{id}/cloture/`) — À la création, l'avance demandée vient de la prestation si elle en porte une (montant ou pourcentage du prix), sinon du profil (avance_mode_defaut / avance_valeur_defaut) ; la nature (arrhes/acompte) est reprise du profil. Modifiable tant que le RDV n'est pas clôturé ; l'avance payée est déduite à la clôture.
- **Prix et TVA figés sur la ligne** (nature invariant ; porte sur `LigneRdv` ; tenue par `POST /api/rdv/{id}/lignes/`, `PATCH /api/prestations/{id}/`) — Le prix unitaire TTC (prix du canal du RDV s'il est renseigné, sinon prix de la prestation) et le taux de TVA sont copiés à l'ajout de la ligne ; changer ensuite la prestation ou le prix canal ne modifie pas les lignes existantes.
- **Fiche santé conditionnelle** (nature validation ; porte sur `FicheSante` ; tenue par `PUT /api/clients/{id}/fiche-sante/`) — Une fiche santé ne peut être créée que si le métier principal ou un métier secondaire du profil a « données de santé possibles », et seulement avec un consentement explicite daté ; sans consentement, aucune donnée de santé n'est acceptée.
- **Fiche santé jamais partagée ni exportée** (nature access ; porte sur `FicheSante` ; tenue par `GET /api/clients/{id}/fiche-sante/`, `GET /api/clients/{id}/`) — La fiche santé n'est jamais lue par le comptable, n'apparaît dans aucun export ni aucune réponse d'API autre que la sienne, et est supprimée avec le client.
- **Notes client sans données de santé** (nature validation ; porte sur `Client` ; tenue par `POST /api/clients/`, `PATCH /api/clients/{id}/`) — Le formulaire client affiche près du champ notes l'avertissement : « Ne notez pas ici de données de santé (allergies, contre-indications…) : utilisez la fiche santé. »
- **Comptable en lecture seule** (nature access ; porte sur `PartageComptable` ; tenue par `GET /api/clients/`, `PATCH /api/clients/{id}/`, `GET /api/connexions/`, `POST /api/rdv/`) — Le comptable invité lit les données du professionnel qui l'a invité (partage actif) et rien d'autre ; toute écriture lui est refusée ; il ne voit ni les notes clients, ni les fiches santé, ni les instructions d'accès, ni le commentaire des RDV, ni les réglages de connexion.
- **Une seule adresse par défaut** (nature invariant ; porte sur `AdresseClient` ; tenue par `POST /api/clients/{id}/adresses/`, `PATCH /api/adresses/{id}/`) — Marquer une adresse « par défaut » retire ce marqueur des autres adresses du même client.
- **Clôture en un seul geste** (nature side_effect ; porte sur `RendezVous` ; tenue par `GET /api/rdv/{id}/cloture/`, `POST /api/rdv/{id}/cloturer/`) — La clôture est possible directement depuis prevu, confirme ou effectue : depuis prevu ou confirme, le RDV passe implicitement par effectue (même transaction), puis cloture. Un seul geste de l'utilisateur : prestations faites, produits consommés pré-remplis, paiement rattaché, avance déduite.
- **Une seule forme de paiement** (nature invariant ; porte sur `Paiement` ; tenue par `POST /api/webhooks/stripe/{jeton}/`, `POST /api/paiements/manuel/`) — Toute source (Stripe, SumUp, relevé Wecasa, saisie manuelle…) écrit dans le même modèle Paiement par un adaptateur ; affectation, TVA et rentabilité ne lisent que Paiement et Affectation, jamais la source.
- **Paiement immuable et chaîné** (nature invariant ; porte sur `Paiement` ; tenue par `POST /api/paiements/manuel/`, `POST /api/webhooks/stripe/{jeton}/`) — Un paiement ne se modifie ni ne se supprime : une correction est un nouveau paiement de signe inverse (relation corrige). Seul le statut évolue, par l'adaptateur de sa source. Chaque paiement porte l'empreinte hash(empreinte précédente + champs immuables) ; une vérification signale toute rupture de chaîne.
- **Liens de paiement générés depuis le RDV** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/rdv/{id}/lien-paiement/`, `POST /api/webhooks/stripe/{jeton}/`) — Les liens Stripe (avance de réservation, solde) sont créés depuis le RDV avec son identifiant et son code dans les métadonnées : le paiement reçu est affecté en lien_direct, certain, validé.
- **Ordre de rapprochement** (nature invariant ; porte sur `Affectation` ; tenue par `POST /api/webhooks/stripe/{jeton}/`, `POST /api/paiements/manuel/`) — Pour chaque paiement entrant, dans cet ordre : 1) identifiant du RDV dans les métadonnées (lien_direct) ; 2) paiement saisi depuis l'écran d'un RDV (saisie_depuis_rdv) ; 3) code de référence du RDV trouvé dans la description, la note ou le libellé (en ignorant espaces, tirets et casse) (code_reference) ; 4) score. Chaque affectation garde sa méthode et sa raison.
- **Rapprochement par score** (nature side_effect ; porte sur `Affectation` ; tenue par `POST /api/webhooks/stripe/{jeton}/`, `POST /api/paiements/manuel/`) — Sans lien ni code, des RDV candidats sont notés avec une fenêtre propre à la nature : acompte/arrhes (Stripe) : de la création du RDV (ou 60 jours avant) à son début, montant = avance attendue, email du payeur = email de la cliente, champ personnalisé « date du rendez-vous » du lien Stripe s'il existe ; solde sur place (SumUp) : du début du RDV à 2 h après sa fin, montant proche du reste à payer (total − avances − bons utilisés), critère le plus fort même sans payeur connu ; versement de plateforme : RDV du canal non encore payés sur la période du relevé.
- **Seuil d'affectation automatique** (nature validation ; porte sur `Affectation` ; tenue par `POST /api/affectations/{id}/valider/`, `POST /api/affectations/{id}/rejeter/`) — Score ≥ 0,9 et un seul candidat : affectation automatique (score_auto, validée). Sinon : suggestion dans « À traiter », jamais validée en silence ; seul l'utilisateur la valide ou la rejette.
- **Somme affectée bornée** (nature validation ; porte sur `Affectation` ; tenue par `POST /api/affectations/{id}/valider/`, `POST /api/paiements/manuel/`) — La somme des affectations validées d'un paiement ne dépasse jamais son montant ; une affectation vers un RDV clôturé est refusée.
- **Vente de bon cadeau jamais affectée à un RDV** (nature side_effect ; porte sur `BonCadeau` ; tenue par `POST /api/webhooks/stripe/{jeton}/`) — Un paiement Stripe reconnu comme vente de bon cadeau (produit ou lien déclaré « bon_cadeau » dans la connexion) n'est jamais affecté à un RDV : il crée ou alimente un BonCadeau (origine stripe, paiement_vente).
- **Avance et TVA comptée une fois** (nature invariant ; porte sur `Paiement` ; tenue par `POST /api/periodes-tva/{id}/calculer/`, `POST /api/rdv/{id}/cloturer/`) — L'avance de réservation (arrhes ou acompte) est un paiement : TVA due à son encaissement. Au solde, l'avance est déduite du reste à payer et de la TVA : la TVA n'est jamais comptée deux fois.
- **Nature de l'avance affichée** (nature validation ; porte sur `RendezVous` ; tenue par `POST /api/rdv/{id}/lien-paiement/`, `POST /api/factures/{id}/emettre/`) — La nature (arrhes ou acompte) est écrite sur le lien de paiement, la confirmation et la facture. Sans choix, ce sont des arrhes (présomption légale).
- **Issue proposée à l'annulation** (nature side_effect ; porte sur `Annulation` ; tenue par `GET /api/rdv/{id}/annulation-proposee/`, `POST /api/rdv/{id}/annuler/`) — À l'annulation, l'app propose l'issue de l'avance selon sa nature et le délai : dans le délai sans frais → remboursée ; hors délai → conservée ; le pro annule des arrhes → restituée au double. L'utilisateur confirme ou change. Report : l'affectation de l'avance passe au nouveau RDV, sans nouveau paiement.
- **TVA de l'avance conservée paramétrable** (nature invariant ; porte sur `ProfilPro` ; tenue par `POST /api/periodes-tva/{id}/calculer/`, `POST /api/rdv/{id}/annuler/`) — Le traitement TVA d'une avance conservée suit ProfilPro.traitement_tva_avance_conservee (à valider avec le comptable) ; celui d'un bon expiré suit traitement_tva_bon_expire.
- **Relance des avances non payées** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/rdv/{id}/lien-paiement/`) — Une avance demandée et non payée delai_relance_avance_heures (48 h par défaut) avant le début du RDV apparaît dans « À traiter », avec un bouton pour renvoyer le lien de paiement par email.
- **Frais de prestataire** (nature invariant ; porte sur `Paiement` ; tenue par `POST /api/periodes-tva/{id}/calculer/`, `POST /api/webhooks/stripe/{jeton}/`) — Les frais Stripe/SumUp sont un coût du RDV (au prorata des affectations) et, au régime réel, une charge soumise à autoliquidation de TVA dans le bilan de TVA.
- **Bon cadeau : TVA et usage** (nature invariant ; porte sur `BonCadeau` ; tenue par `POST /api/bons-cadeaux/`, `POST /api/rdv/{id}/cloturer/`, `POST /api/periodes-tva/{id}/calculer/`) — Vente → TVA selon nature_tva (usage_unique : TVA à la vente ; usages_multiples : TVA à l'utilisation). Utilisation sur un RDV → moyen de paiement du RDV (UtilisationBon), pas un nouvel encaissement ; jamais plus que le solde restant. Expiré → traitement du profil. Alerte 30 jours avant l'expiration d'un bon non entièrement utilisé.
- **Facture émise figée** (nature invariant ; porte sur `Facture` ; tenue par `POST /api/factures/{id}/emettre/`) — Le numéro est attribué à l'émission, dans une séquence continue sans trou par professionnel. Une facture émise ne se modifie plus : toute correction passe par un avoir (type avoir, facture_origine). Tout endpoint de facture est refusé si le module factures est désactivé.
- **Webhook idempotent** (nature invariant ; porte sur `EvenementWebhook` ; tenue par `POST /api/webhooks/stripe/{jeton}/`) — Un événement de webhook déjà reçu (même fournisseur, même identifiant) est ignoré et répond 200 ; une signature invalide répond 400 sans rien écrire.
- **Secrets de connexion jamais rendus** (nature access ; porte sur `Connexion` ; tenue par `GET /api/connexions/`, `PATCH /api/connexions/{id}/`) — Clé d'API, secret de webhook et URL iCal ne sont jamais renvoyés par l'API ni écrits dans un journal ; le message d'erreur stocké est un texte fixe et lisible choisi dans une liste, jamais une exception brute.
- **Reprise d'historique** (nature side_effect ; porte sur `Connexion` ; tenue par `POST /api/connexions/`, `POST /api/agenda/synchroniser/`) — À la première connexion Stripe ou SumUp, importer les paiements des 12 derniers mois (tâche reprise_historique), sans doublon grâce à l'identifiant externe, puis rapprocher.
- **Comparaison annuelle des plateformes** (nature validation ; porte sur `AttestationPlateforme` ; tenue par `GET /api/attestations-plateforme/`, `POST /api/attestations-plateforme/`) — Chaque année, pour chaque canal de type plateforme, l'app compare son total encaissé à l'attestation saisie et affiche l'écart.
- **Répartition d'un versement de plateforme** (nature side_effect ; porte sur `Affectation` ; tenue par `POST /api/paiements/manuel/`, `POST /api/affectations/{id}/valider/`) — Un paiement de nature versement_plateforme (saisi ou importé d'un relevé CSV) est réparti par un écran : RDV du canal sur la période, non encore payés ; chaque Affectation porte la part du RDV et sa commission en frais_affectes.
- **Adresse de webhook par connexion** (nature invariant ; porte sur `Connexion` ; tenue par `POST /api/webhooks/stripe/{jeton}/`) — Chaque connexion Stripe reçoit à sa création un jeton aléatoire (au moins 32 caractères, unique) qui forme son adresse de webhook /api/webhooks/stripe/{jeton}/, affichée au professionnel pour qu'il la colle dans Stripe. Le jeton peut être régénéré (l'ancienne adresse cesse aussitôt de fonctionner). Un jeton inconnu répond 404 sans détail ; le jeton n'est jamais écrit dans les journaux.
- **Modules stock et déplacements activables** (nature access ; porte sur `ProfilPro` ; tenue par `POST /api/achats/{id}/valider/`, `POST /api/trajets/recalculer/`) — Si ProfilPro.modules_actives.stock (ou .deplacements) est faux, les endpoints du module répondent 403 et aucun calcul du module ne tourne ; les données déjà saisies sont conservées.
- **Validation d'un achat** (nature side_effect ; porte sur `Achat` ; tenue par `POST /api/achats/{id}/valider/`) — Valider un achat crée une entrée de stock par ligne (quantité d'achat × facteur de conversion, coût unitaire HT = prix HT ÷ facteur) et recalcule le CUMP ; un achat validé est figé.
- **Sorties de stock à la clôture** (nature side_effect ; porte sur `MouvementStock` ; tenue par `GET /api/rdv/{id}/sorties-stock-proposees/`, `POST /api/rdv/{id}/cloturer/`) — Clôturer un RDV propose les sorties de stock d'après la recette des prestations (modifiables avant validation), puis crée les mouvements sortie_rdv au CUMP du moment. Réouverture du RDV : mouvements inverses.
- **Seuil de stock** (nature side_effect ; porte sur `Article` ; tenue par `POST /api/achats/{id}/valider/`) — Quand la quantité en stock d'un article passe sous son seuil d'alerte, une ligne apparaît dans « À traiter ».
- **Coût matière selon le régime** (nature invariant ; porte sur `Prestation` ; tenue par `GET /api/prestations/{id}/cout-de-revient/`) — Coût matière = Σ quantité de recette × CUMP HT ; au réel la TVA déductible est exclue, en franchise de TVA la TVA d'achat est un coût et s'ajoute (au prorata de la TVA récupérable de l'achat).
- **Autoliquidation sur achat étranger** (nature invariant ; porte sur `Achat` ; tenue par `POST /api/achats/{id}/valider/`) — Un achat auprès d'un fournisseur dont le pays n'est pas FR est soumis à l'autoliquidation de TVA au régime réel (TVA due et déductible dans le bilan de TVA).
- **Tournée et attribution des trajets** (nature side_effect ; porte sur `Trajet` ; tenue par `POST /api/trajets/recalculer/`) — Les trajets d'une journée se chaînent domicile → RDV1 → RDV2 → … → domicile (RDV non annulés, par heure de début). Chaque segment est attribué au RDV d'arrivée ; le retour au domicile est réparti entre les RDV du jour selon methode_repartition_retour (dernier RDV ou au prorata des km aller).
- **Coût certain : barème OU coût réel** (nature invariant ; porte sur `Vehicule` ; tenue par `POST /api/trajets/recalculer/`) — Coût certain d'un trajet selon la méthode du véhicule, jamais les deux : barème fiscal = km × (a × D + b) ÷ D, avec D = km annuels estimés et la ligne BaremeKm de l'année, du genre, de la puissance et de la tranche de D (majoration électrique comprise) ; coût réel = km × (consommation × prix énergie ÷ 100 + entretien/km + pneus/km) + (assurance + amortissement) × km ÷ D. Le temps de trajet est valorisé au coût horaire du profil.
- **Coût de risque attendu** (nature invariant ; porte sur `Trajet` ; tenue par `POST /api/trajets/recalculer/`) — Coût de risque attendu = Σ sur les risques actifs applicables (conditions de jours, plages horaires, zones) de probabilité × exposition × (montant moyen + jours d'immobilisation × CA journalier moyen + hausse d'assurance annuelle ÷ nombre de trajets annuels). Exposition selon l'unité : 1 par trajet, km/100, km/1000, 1 si RDV en zone urbaine, 1 si trajet de nuit, 1 si lendemain de soirée.
- **Risque mensuel** (nature invariant ; porte sur `Risque` ; tenue par `GET /api/risques/mensuel/`) — Probabilité d'au moins un incident sur les trajets prévus du mois = 1 − Π(1 − p_i), affichée par risque et au total.
- **Recalibrage d'un risque** (nature validation ; porte sur `Risque` ; tenue par `POST /api/incidents/`, `POST /api/risques/{id}/recalibrer/`) — Après chaque incident, proposer p' = (incidents + a) ÷ (expositions + b), avec b = expositions d'une année (poids d'un an) et a = probabilité déclarée × b. Jamais appliqué sans accord explicite de l'utilisateur.
- **Risques hors TVA et hors charges** (nature invariant ; porte sur `Risque` ; tenue par `POST /api/incidents/`) — Les amendes, incidents et coûts de risque n'entrent JAMAIS dans la TVA ni dans les charges déductibles : ils ne servent qu'à la rentabilité réelle.
- **Risques modèles désactivés** (nature side_effect ; porte sur `ProfilPro` ; tenue par `PUT /api/profil/`, `PATCH /api/risques/{id}/`) — À la création du profil, créer pour le professionnel les risques modèles désactivés : PV de stationnement, excès de vitesse, fourrière, sinistre avec franchise, conduite après une soirée (amende + suspension de permis + hausse d'assurance). Probabilités et montants à faire confirmer par le professionnel avant activation.
- **Trajet de nuit et lendemain de soirée** (nature side_effect ; porte sur `Trajet` ; tenue par `POST /api/soirees/`, `POST /api/trajets/recalculer/`) — Un trajet est de nuit si son départ est entre heure_debut_nuit et heure_fin_nuit du profil ; il est « lendemain de soirée » s'il part avant midi le lendemain d'une SoireeDeclaree.
- **Barème jamais codé en dur** (nature invariant ; porte sur `BaremeKm` ; tenue par `POST /api/trajets/recalculer/`) — Aucune valeur de barème kilométrique n'est écrite dans le code : tout vient de BaremeKm. Sans ligne applicable pour l'année, le coût barème n'est pas calculé et une alerte apparaît dans « À traiter ».
- **Un seul véhicule par défaut** (nature invariant ; porte sur `Vehicule` ; tenue par `POST /api/vehicules/`, `PATCH /api/vehicules/{id}/`) — Marquer un véhicule « par défaut » retire ce marqueur des autres ; les trajets utilisent le véhicule par défaut.
- **Barème officiel chargé au démarrage** (nature side_effect ; porte sur `BaremeKm` ; tenue par `POST /api/trajets/recalculer/`) — Une migration de données charge, à l'installation, le barème kilométrique fiscal officiel le plus récent (voitures par puissance 3 CV et moins à 7 CV et plus, tranches ≤ 5 000 / 5 001–20 000 / > 20 000 km ; motos et cyclomoteurs, tranches ≤ 3 000 / 3 001–6 000 / > 6 000 km ; majoration pour véhicule électrique). Les valeurs sont recopiées depuis la publication officielle de l'administration fiscale (BOFiP, BOI-BAREME-000001, ou impots.gouv.fr) au moment du développement, jamais de mémoire : chaque ligne porte l'URL de sa source et la date de publication, et le test de la migration vérifie que toutes les tranches et puissances sont présentes. Idempotente : ne remplace jamais une ligne déjà saisie ou corrigée par un administrateur. Les barèmes des années suivantes sont saisis par un administrateur. La règle « Barème jamais codé en dur » reste valable : la logique de calcul ne contient aucune valeur, seule la migration de données les porte.
- **Agendas connectés par oauth-hub** (nature access ; porte sur `Connexion` ; tenue par `POST /api/connexions/`, `POST /api/agenda/synchroniser/`, `POST /api/connexions/{id}/tester/`) — Google Agenda et Outlook se connectent par le service oauth-hub du lab : l'app ne stocke jamais leur jeton, elle le demande à chaque synchronisation. Zenchef/Planity non intégrés : l'agenda Zen passe par Google. iCal : lecture seule par une URL secrète (Connexion.url_ical), jamais d'écriture.
- **Événements importés à qualifier** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/agenda/synchroniser/`, `POST /api/rdv/{id}/qualifier/`, `POST /api/rdv/{id}/ignorer/`) — Un événement importé devient un RDV au statut a_qualifier (source = l'agenda, identifiant_externe = id de l'événement), sauf si une RegleImport active de cet agenda correspond au titre : elle le qualifie (prestation) ou l'ignore. Les RDV à qualifier entrent dans « À traiter ». Qualifier ou ignorer avec « toujours comme ça » crée la RegleImport.
- **Écriture vers l'agenda quand l'app fait foi** (nature side_effect ; porte sur `RendezVous` ; tenue par `POST /api/rdv/`, `PATCH /api/rdv/{id}/`, `POST /api/rdv/{id}/annuler/`, `POST /api/conflits-agenda/{id}/resoudre/`) — Si ProfilPro.agenda_qui_fait_foi = app : création, déplacement et annulation d'un RDV sont écrits dans l'agenda d'écriture (Connexion.agenda_ecriture) par le job ecrire_agenda. Si agenda_externe : l'app n'écrit JAMAIS dans l'agenda, elle lit et enrichit seulement.
- **Suppressions et déplacements reflétés avec trace** (nature side_effect ; porte sur `TraceAgenda` ; tenue par `POST /api/agenda/synchroniser/`) — Quand l'agenda externe fait foi, un événement supprimé ou déplacé dans l'agenda est reflété sur le RDV (annulé ou déplacé) et une TraceAgenda garde l'avant et l'après. Un RDV clôturé n'est jamais modifié : la différence devient un ConflitAgenda.
- **Conflits d'agenda jamais silencieux** (nature invariant ; porte sur `ConflitAgenda` ; tenue par `POST /api/agenda/synchroniser/`, `POST /api/conflits-agenda/{id}/resoudre/`, `GET /api/a-traiter/`) — Une modification des deux côtés depuis la dernière synchro (modifie_dans_app_le et etag_externe changés) crée un ConflitAgenda visible dans « À traiter » ; rien n'est écrasé sans choix de l'utilisateur.
- **TVA collectée depuis les paiements** (nature invariant ; porte sur `PeriodeTVA` ; tenue par `POST /api/periodes-tva/{id}/calculer/`) — TVA collectée d'une période = paiements AFFECTÉS et ENCAISSÉS dans la période (exigibilité sur les encaissements pour les prestations), ventilés par taux au prorata des lignes du RDV ; l'avance est comptée à son encaissement et déduite du solde, jamais deux fois. Une vente de bon cadeau suit Bon cadeau : TVA et usage. Les amendes et coûts de risque n'y entrent jamais.
- **TVA déductible et autoliquidation** (nature invariant ; porte sur `PeriodeTVA` ; tenue par `POST /api/periodes-tva/{id}/calculer/`) — TVA déductible = achats VALIDÉS de la période × taux × part récupérable de chaque ligne, immobilisations à part ; frais des prestataires de paiement étrangers et achats à des fournisseurs étrangers autoliquidés (collectée et déductible du même montant). Crédit de la période précédente reporté.
- **Période déclarée jamais recalculée** (nature invariant ; porte sur `PeriodeTVA` ; tenue par `POST /api/periodes-tva/{id}/calculer/`, `POST /api/periodes-tva/{id}/declarer/`) — Une période déclarée ou payée est figée avec l'instantané de son calcul ; une correction (paiement affecté plus tard, achat validé en retard) s'impute sur la période ouverte suivante, avec mention.
- **Montants à reporter, sans dépôt** (nature validation ; porte sur `PeriodeTVA` ; tenue par `GET /api/periodes-tva/{id}/`, `POST /api/periodes-tva/{id}/declarer/`) — L'app affiche les montants à reporter case par case sur la CA3 (réel normal) ou la CA12 (réel simplifié) ; elle ne dépose rien auprès de l'administration et ne se connecte à aucun service fiscal.
- **Seuils de franchise jamais codés en dur** (nature invariant ; porte sur `SeuilTVA` ; tenue par `GET /api/tva/seuil-franchise/`, `GET /api/seuils-tva/`, `GET /api/a-traiter/`) — Les seuils de franchise en base sont lus dans SeuilTVA de l'année (nature d'activité du profil), jamais en dur. Le seuil de l'année est chargé depuis la source officielle au démarrage (commande idempotente ; source et date gardées) ; s'il manque, une alerte « seuil de l'année absent » apparaît. Alerte quand le CA de l'année atteint alerte_seuil_franchise_pct du seuil.
- **Module TVA masqué en franchise** (nature access ; porte sur `PeriodeTVA` ; tenue par `GET /api/periodes-tva/`, `POST /api/periodes-tva/{id}/calculer/`) — En franchise en base (ProfilPro.regime_fiscal), la page TVA est masquée et les endpoints de périodes refusent (403 lisible) ; seul le suivi du seuil de franchise reste affiché.
- **Charges fixes ramenées au mois** (nature invariant ; porte sur `ChargeFixe` ; tenue par `GET /api/rentabilite/`, `POST /api/charges-fixes/`, `PATCH /api/charges-fixes/{id}/`) — Chaque charge active est ramenée à un montant mensuel selon sa périodicité ; un investissement est amorti sur duree_amortissement_annees ; les cotisations à taux sont taux_ca_pct × CA du mois. Les coûts de risque et les amendes ne sont jamais des charges fixes.
- **Chaque chiffre est explicable** (nature invariant ; porte sur `RendezVous` ; tenue par `GET /api/explications/{calcul}/{id}/`) — Tout chiffre calculé affiché (coût de revient, marge, coût de trajet, coût de risque, TVA d'une période, coût matière, taux horaire réel, seuil de rentabilité) a sa décomposition via GET /api/explications/{calcul}/{id}/ : formule, termes, valeurs, sources. Un calcul sans explication est refusé à la recette.
- **Liste « À traiter » unique** (nature side_effect ; porte sur `RendezVous` ; tenue par `GET /api/a-traiter/`, `GET /api/aujourdhui/`) — « À traiter » est calculée à chaque lecture, jamais stockée : RDV à qualifier, RDV passés non clôturés, paiements non affectés, suggestions à valider, avances non payées, annulations sans issue, stock sous le seuil, période TVA à calculer ou déclarer, connexion en erreur, recalibrage proposé, conflit d'agenda, bon proche de l'expiration, seuil de franchise approché. Chaque élément : type, gravité, texte, lien. Les éléments des modules inactifs n'y apparaissent pas.
- **Pages des modules inactifs masquées** (nature access ; porte sur `ProfilPro` ; tenue par `GET /api/profil/`, `POST /api/achats/`, `POST /api/risques/`, `POST /api/factures/`) — Les pages et entrées de navigation des modules non activés (ProfilPro.modules_actives : stock, deplacements, risques, factures…) sont masquées ; leurs endpoints d'écriture refusent avec un message lisible.
- **Un professionnel ne voit que ses données** (nature access ; porte sur `RendezVous` ; tenue par `GET /api/clients/`, `GET /api/clients/{id}/`, `GET /api/rdv/`, `GET /api/paiements/`, `GET /api/clients/{id}/fiche-sante/`) — Toutes les données d'un professionnel (clients, RDV, paiements, stock, trajets, TVA, charges, connexions) sont invisibles d'un autre professionnel : 404 en lecture, refus en écriture. Le comptable ne voit que ce que le partage actif lui ouvre.
- **Tests sans appel externe** (nature validation ; porte sur `Connexion` ; tenue par `POST /api/webhooks/stripe/{jeton}/`, `POST /api/agenda/synchroniser/`, `POST /api/trajets/recalculer/`, `POST /api/connexions/{id}/tester/`) — Aucun test n'appelle réellement Stripe, SumUp, Google, Microsoft ou l'IGN : chaque client d'API est remplacé par un double ; un appel réseau sortant pendant les tests fait échouer la suite.
- **Tests d'acceptation exigés** (nature validation ; porte sur `RendezVous` ; tenue par `POST /api/paiements/manuel/`, `GET /api/paiements/verifier-chaine/`, `POST /api/periodes-tva/{id}/calculer/`, `POST /api/rdv/{id}/annuler/`, `GET /api/rdv/{id}/annulation-proposee/`, `POST /api/incidents/`, `POST /api/trajets/recalculer/`, `GET /api/clients/`, `GET /api/clients/{id}/fiche-sante/`, `PUT /api/clients/{id}/fiche-sante/`, `PUT /api/profil/`, `GET /api/rdv/`, `POST /api/webhooks/stripe/{jeton}/`, `POST /api/rdv/`, `POST /api/rdv/{id}/cloturer/`, `POST /api/affectations/`, `GET /api/imports/{id}/apercu/`, `POST /api/imports/{id}/annuler/`, `DELETE /api/prestations/{id}/`, `PATCH /api/prestations/{id}/`, `POST /api/connecteurs/`, `GET /api/aide/articles/{slug}/`) — Tests d'acceptation exigés (chacun est un test nommé) :
  1. Un paiement n'est jamais modifié ni supprimé (POST /api/paiements/manuel/).
  2. Le chaînage détecte un paiement supprimé (GET /api/paiements/verifier-chaine/).
  3. Une période de TVA déclarée ne change plus (POST /api/periodes-tva/{id}/calculer/).
  4. L'avance n'est comptée qu'une fois dans la TVA (POST /api/periodes-tva/{id}/calculer/).
  5. Un report déplace l'avance sans nouveau paiement (POST /api/rdv/{id}/annuler/).
  6. Des arrhes annulées par le professionnel proposent la restitution au double (GET /api/rdv/{id}/annulation-proposee/).
  7. Une amende n'entre ni dans la TVA ni dans les charges (POST /api/incidents/).
  8. Coût de risque sur un cas calculé à la main (POST /api/trajets/recalculer/).
  9. Le comptable ne lit ni les notes ni la fiche santé (GET /api/clients/, GET /api/clients/{id}/fiche-sante/).
  10. Pas de fiche santé sans consentement (PUT /api/clients/{id}/fiche-sante/).
  11. Changer de métier n'écrase aucune prestation (PUT /api/profil/).
  12. Un autre professionnel ne voit rien (GET /api/rdv/).
  13. Le webhook refuse une fausse signature (POST /api/webhooks/stripe/{jeton}/).
  14. Avec agenda_externe, aucune écriture vers Google Agenda (POST /api/rdv/).
  15. Un acompte payé 3 semaines avant est rapproché (POST /api/webhooks/stripe/{jeton}/).
  16. Un paiement SumUp pendant le RDV, au reste à payer, est rapproché (POST /api/paiements/manuel/ côté synchro).
  17. Une vente de bon cadeau n'est affectée à aucun RDV (POST /api/webhooks/stripe/{jeton}/).
  18. Un bon utilisé deux fois a le bon solde (POST /api/rdv/{id}/cloturer/).
  19. Un versement Wecasa réparti sur plusieurs RDV porte la commission de chacun (POST /api/affectations/).
  20. Aucun appel réel à Stripe, SumUp, Google ou IGN dans les tests (voir Tests sans appel externe).
  21. Le code de référence est reconnu malgré espaces, tirets et casse (POST /api/paiements/manuel/).
  22. L'ordre de rapprochement (métadonnées > saisie depuis le RDV > code > score) est respecté (POST /api/webhooks/stripe/{jeton}/).
  23. Un import ne crée rien avant « appliquer » (GET /api/imports/{id}/apercu/).
  24. Un import annulé ne supprime pas une prestation déjà utilisée (POST /api/imports/{id}/annuler/).
  25. Une prestation utilisée ne se supprime pas (DELETE /api/prestations/{id}/).
  26. Un changement de prix ne modifie aucun RDV passé (PATCH /api/prestations/{id}/).
  27. Un connecteur disponible sans section obligatoire est refusé (POST /api/connecteurs/).
  28. Le markdown d'aide n'exécute pas de HTML (GET /api/aide/articles/{slug}/).
- **Prestation utilisée archivée, jamais supprimée** (nature invariant ; porte sur `Prestation` ; tenue par `DELETE /api/prestations/{id}/`, `DELETE /api/variantes/{id}/`, `POST /api/prestations/{id}/archiver/`) — Une prestation ou une variante déjà utilisée dans une ligne de RDV ne se supprime pas (409 avec proposition d'archiver) : elle s'archive (archivee = vrai), disparaît des choix et reste dans l'historique, les statistiques et les exports. Supprimer une variante jamais utilisée supprime aussi sa recette propre.
- **Duplication d'une prestation** (nature side_effect ; porte sur `Prestation` ; tenue par `POST /api/prestations/{id}/dupliquer/`) — Dupliquer copie la prestation (nom suivi de « (copie) »), ses variantes, sa recette (y compris les recettes propres des variantes) et ses prix par canal ; l'historique de prix de la copie démarre à la duplication.
- **Changement de prix historisé** (nature side_effect ; porte sur `HistoriquePrix` ; tenue par `PATCH /api/prestations/{id}/`, `PATCH /api/variantes/{id}/`) — Tout changement de prix TTC ou de taux de TVA d'une prestation ou d'une variante crée une ligne HistoriquePrix (date d'effet, modifié par). L'app demande si les RDV futurs déjà pris (non clôturés) doivent suivre ; défaut : non. Les RDV passés et clôturés ne changent jamais (prix figé sur la ligne).
- **Variante sur la ligne de RDV** (nature invariant ; porte sur `LigneRdv` ; tenue par `POST /api/rdv/{id}/lignes/`, `GET /api/rdv/{id}/sorties-stock-proposees/`, `GET /api/rdv/{id}/cloture/`) — Si une ligne de RDV porte une variante, la durée et le prix viennent de la variante (puis prix par canal s'il existe) ; les produits consommés viennent de la recette propre de la variante, sinon de celle de la prestation. Une variante archivée ou inactive ne peut plus être choisie.
- **Import sans écriture avant « appliquer »** (nature invariant ; porte sur `Import` ; tenue par `POST /api/imports/`, `POST /api/imports/{id}/analyser/`, `PUT /api/imports/{id}/correspondance/`, `GET /api/imports/{id}/apercu/`, `POST /api/imports/{id}/appliquer/`) — Dépôt, analyse, correspondance et aperçu n'écrivent aucune donnée métier (prestations, clients, articles) : seul « appliquer » écrit, en une transaction. Chaque élément créé garde import_origine ; le rapport garde l'état avant de chaque élément mis à jour.
- **Détection des colonnes et correspondance mémorisée** (nature side_effect ; porte sur `CorrespondanceMemorisee` ; tenue par `POST /api/imports/{id}/analyser/`, `PUT /api/imports/{id}/correspondance/`) — L'analyse détecte les colonnes (nom, durée, prix, TVA, catégorie, variante ; pour les clients nom, prénom, téléphone, email, adresse ; pour les articles nom, référence, unité, prix, TVA) d'après les en-têtes et les valeurs. La correspondance validée est mémorisée par source et objet et reprise d'office au prochain import de la même source.
- **Doublons par nom normalisé** (nature validation ; porte sur `Import` ; tenue par `GET /api/imports/{id}/apercu/`, `POST /api/imports/{id}/appliquer/`) — Deux éléments sont en doublon s'ils ont le même nom normalisé (casse, accents et espaces ignorés ; pour un client, nom + prénom, ou téléphone ou email). Pour chaque doublon l'utilisateur choisit créer, mettre à jour ou ignorer ; défaut : ignorer.
- **Erreurs bloquantes par ligne** (nature validation ; porte sur `Import` ; tenue par `GET /api/imports/{id}/apercu/`, `POST /api/imports/{id}/appliquer/`) — Une ligne en erreur (prix manquant ou négatif, durée invalide, TVA hors de la liste 20 / 10 / 5,5 / 0, nom vide) est signalée avec son motif et ignorée à l'application ; elle ne bloque jamais les autres lignes.
- **Sources d'import particulières** (nature side_effect ; porte sur `Import` ; tenue par `POST /api/imports/{id}/analyser/`) — historique_agenda : propose comme prestations les titres d'événements qui reviennent au moins 3 fois sur les 12 derniers mois (avec leur durée la plus fréquente). modeles_metier : les prestations modèles des métiers du profil. vcard : contacts en clients. export_plateforme : export Planity / Treatwell / Wecasa. export_pro_domicile : réimport d'un export de l'app.
- **Annulation d'un import** (nature invariant ; porte sur `Import` ; tenue par `POST /api/imports/{id}/annuler/`) — Un import appliqué ne s'annule que si aucun élément qu'il a créé n'a servi (ligne de RDV, recette, achat, mouvement de stock, RDV pour un client) ; sinon refus (409) qui liste les éléments utilisés. L'annulation supprime les éléments créés et restaure les éléments mis à jour d'après le rapport.
- **Gabarit et export au format de l'import** (nature invariant ; porte sur `Import` ; tenue par `GET /api/imports/gabarit/{objet}/`, `GET /api/exports/{objet}/`) — Un gabarit CSV est téléchargeable par objet ; l'export produit exactement le format de l'import (mêmes colonnes, mêmes valeurs de TVA), réimportable sans retouche. La fiche santé n'est jamais exportée.
- **Markdown d'aide assaini** (nature invariant ; porte sur `ArticleAide` ; tenue par `POST /api/aide/articles/`, `PATCH /api/aide/articles/{slug}/`, `GET /api/aide/articles/{slug}/`) — Le markdown des articles est rendu sans HTML brut (balises échappées ou retirées, aucun script ni attribut d'événement) ; les liens externes s'ouvrent dans un nouvel onglet avec rel="noopener noreferrer". Chaque section a un identifiant d'ancre unique dans l'article.
- **Ordre de la page d'aide** (nature side_effect ; porte sur `ArticleAide` ; tenue par `GET /api/aide/`, `GET /api/aide/articles/`) — La page d'aide montre d'abord les guides des connecteurs déjà connectés par l'utilisateur, puis ceux des autres connecteurs disponibles, puis « bientôt », puis les autres articles par catégorie. Recherche plein texte, sommaire, ancres. Seuls les articles publiés sont visibles des non-administrateurs.
- **Aide en contexte** (nature side_effect ; porte sur `ArticleAide` ; tenue par `GET /api/a-traiter/`, `GET /api/connexions/{id}/diagnostic/`) — Chaque écran a un bouton « ? » qui ouvre l'ancre d'aide qui le concerne. Chaque élément de « À traiter » dû à un défaut de saisie (paiement sans code, montant différent, plusieurs candidats, payeur inconnu, hors fenêtre, RDV mal titré) porte l'ancre de l'aide qui l'explique.
- **Connecteur disponible : guide complet exigé** (nature validation ; porte sur `TypeConnecteur` ; tenue par `POST /api/connecteurs/`, `PATCH /api/connecteurs/{id}/`, `PATCH /api/aide/articles/{slug}/`) — Un connecteur au statut disponible doit avoir un guide (ArticleAide publié, catégorie connecteur) dont les sections obligatoires a_quoi_ca_sert, avant_de_commencer, brancher, quoi_saisir_pour_l_affectation, verifier et problemes_frequents existent et ne sont pas vides ; sinon l'enregistrement est refusé avec la liste des sections manquantes. Vider une de ces sections est aussi refusé.
- **Catalogue de connecteurs et articles de départ** (nature side_effect ; porte sur `TypeConnecteur` ; tenue par `GET /api/connecteurs/`, `GET /api/aide/articles/`, `GET /api/aide/`) — Une migration de données idempotente crée le catalogue de connecteurs et les articles de départ (rien d'existant n'est écrasé).
  Connecteurs : Stripe, SumUp, Virement, Lydia/Sumeria, PayPal, Espèces, Chèque (paiement) ; Google Agenda, Outlook, Zen Agenda (via Google), iCal, Planity, Treatwell (agenda) ; Wecasa, Import de fichier (import). Un connecteur reste « bientôt » tant que son guide n'est pas complet ou que son lot n'est pas livré (Outlook et iCal : lot 11).
  Section quoi_saisir_pour_l_affectation de chaque guide :
  - Stripe : toujours envoyer le lien depuis le RDV, jamais un lien créé dans Stripe. Acomptes et bons cadeaux : un lien de paiement distinct pour les acomptes et un par bon cadeau, déclarés dans l'app ; ajouter au lien d'acompte le champ « date du rendez-vous ».
  - SumUp : taper le code du RDV dans la description de l'encaissement (bouton « copier » sur l'écran de clôture) ; un seul compte pour l'activité ; encaisser pendant le RDV ou juste après.
  - Virement : le client met le code du RDV dans le libellé (présent sur la facture et la confirmation).
  - Lydia/Sumeria, PayPal : code dans le message, ou saisie depuis l'écran du RDV.
  - Espèces, chèque : saisir depuis l'écran de clôture du RDV.
  - Google Agenda / Outlook : agenda dédié à l'activité ; titre « Nom Prénom — Prestation » ; adresse dans Lieu ; téléphone ou email dans la description.
  - Zen Agenda : activer sa synchronisation vers un agenda Google dédié à l'activité et le désigner dans l'app ; ne pas modifier ces RDV dans Google, toujours dans Zen Agenda.
  - Wecasa : importer ou saisir chaque relevé de versement.
  - Planity, Treatwell : export vers Google Agenda ou flux iCal ; relier une fois chaque nom de prestation de la plateforme (règle d'import mémorisée).
  Le guide complet (les 6 sections obligatoires) de chaque connecteur est rédigé dans le lot qui livre ce connecteur, qui le passe alors « disponible » : Espèces, Chèque, Virement, Lydia/Sumeria, PayPal au lot 3 ; Import de fichier au lot 3 bis ; Google Agenda, Zen Agenda, Planity, Treatwell au lot 3 ter ; Stripe, SumUp, Wecasa au lot 3 quater ; Outlook, iCal au lot 11. Le catalogue et les articles existent dès le lot 2 ; la page d'aide arrive au lot 12.
  Articles de départ : Premiers pas ; Arrhes ou acompte ; TVA à l'encaissement ; Coût de revient d'une prestation ; Risques sur les trajets ; Données de santé et consentement ; Importer ses prestations ; un guide par connecteur ci-dessus. « Premiers pas » et les articles « Comprendre les chiffres » peuvent être livrés dès le lot 3.
- **Diagnostic par connexion** (nature side_effect ; porte sur `Connexion` ; tenue par `GET /api/connexions/{id}/diagnostic/`) — Pour chaque connexion, sur 30 jours : nombre de paiements, part affectée automatiquement par méthode (lien, saisie, code, score) et raisons des échecs (sans_code, montant_different, plusieurs_candidats, payeur_inconnu, hors_fenetre), chacune avec l'ancre de l'aide qui la corrige. Calculé, jamais stocké.
- **Connexion d'un connecteur disponible** (nature validation ; porte sur `Connexion` ; tenue par `POST /api/connexions/`, `PATCH /api/connexions/{id}/`) — Une connexion ne se crée que pour un TypeConnecteur disponible ; les champs demandés sont ceux de champs_configuration ; ses capacités décident des jobs qui la lisent (lit_paiements, recoit_webhook, lit_agenda, ecrit_agenda, importe_fichier).
- **Code de référence tolérant** (nature invariant ; porte sur `Paiement` ; tenue par `POST /api/paiements/manuel/`, `POST /api/webhooks/stripe/{jeton}/`) — Le code de référence d'un RDV est reconnu dans un libellé, une description ou un message malgré les espaces, tirets et la casse (comparaison après normalisation).

## 4. Modèle de données

### Metier

Liste commune des métiers. Données initiales (ordre d'affichage) : esthéticienne (santé possible), coiffeuse, prothésiste ongulaire, maquilleuse, masseuse (bien-être) (santé possible), socio-esthéticienne (santé possible), autre.

- Nature : reference
- `nom` (string, requis, 80 caractères au plus)
- `slug` (string, requis, unique, 80 caractères au plus, motif `^[a-z0-9-]+$`)
- `actif` (bool, requis, défaut `True`)
- `donnees_sante_possibles` (bool, requis, défaut `False`)
- `modules_par_defaut` (json, requis, défaut `{}`)
- `ordre_affichage` (int, requis, défaut `0`, minimum 0)
- contrainte : unique sur `slug` (nom `metier_slug_unique`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Liste commune lue par tous ; seuls les administrateurs la modifient.

### ModelePrestation

Prestations modèles par métier, proposées à cocher. Données initiales (TVA 20 %) — esthéticienne : épilation sourcils, épilation lèvre, épilation aisselles, épilation maillot, épilation demi-jambes, épilation jambes entières, soin du visage, manucure, beauté des pieds, pose de vernis semi-permanent, rehaussement de cils, teinture de cils, modelage bien-être du dos (30 min), modelage bien-être du corps (60 min), modelage bien-être du corps (90 min), modelage visage et crâne, modelage des pieds. Masseuse (bien-être) : les cinq mêmes modelages. Durées non précisées et prix indicatifs : à compléter par un administrateur.

- Nature : reference
- `nom` (string, requis, 120 caractères au plus)
- `duree_minutes` (int, facultatif, minimum 1)
- `taux_tva` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `prix_indicatif_min` (decimal, facultatif, minimum 0)
- `prix_indicatif_max` (decimal, facultatif, minimum 0)
- `recette_suggeree` (json, requis, défaut `[]`)
- relation `metier` → `Metier` (plusieurs vers un, à la suppression : CASCADE, accès inverse `prestations_modeles`)
- contrainte : unique sur `metier`, `nom` (nom `modele_prestation_unique_par_metier`)
- contrainte : check sur `prix_indicatif_min`, `prix_indicatif_max` : `prix_indicatif_min <= prix_indicatif_max` (nom `modele_prestation_prix_coherents`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Liste commune lue par tous ; seuls les administrateurs la modifient.

### PartageComptable

Invitation d'un comptable par un professionnel (partage nominatif, lecture seule sur toutes ses données hors notes clients, fiches santé et réglages de connexion). Porte le rôle d'objet « comptable ».

- Nature : entity
- `email_comptable` (email, requis)
- `invite_le` (datetime, requis)
- `accepte_le` (datetime, facultatif)
- `actif` (bool, requis, défaut `True`)
- contrainte : unique sur `owner_email`, `email_comptable` (nom `partage_comptable_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; manage_shares : owner ; raison : Le professionnel gère ses invitations ; le comptable voit celles qui le concernent.

### ProfilPro

Réglages du professionnel (une ligne par professionnel) : métiers, identité légale, régime et exigibilité de TVA, point de départ des trajets, valorisation du temps, modules activés, politique de réservation, agenda qui fait foi, assistant de démarrage.

- Nature : singleton
- `raison_sociale` (string, facultatif, 160 caractères au plus)
- `siret` (string, facultatif, 14 caractères au plus, motif `^[0-9]{14}$`)
- `regime_fiscal` (enum, requis, défaut `franchise_tva`, valeurs : franchise_tva, reel_simplifie, reel_normal)
- `exigibilite_tva` (enum, requis, défaut `encaissements`, valeurs : encaissements, debits)
- `periodicite_declaration` (enum, facultatif, valeurs : mensuelle, trimestrielle, annuelle)
- `adresse_depart` (string, facultatif, 255 caractères au plus)
- `latitude_depart` (decimal, facultatif, minimum -90, maximum 90)
- `longitude_depart` (decimal, facultatif, minimum -180, maximum 180)
- `ca_journalier_moyen` (decimal, facultatif, minimum 0)
- `cout_horaire_temps` (decimal, facultatif, minimum 0)
- `modules_actives` (json, requis, défaut `{'stock': True, 'deplacements': True, 'risques': True, 'tva': True, 'avances': True}`)
- `avance_nature_defaut` (enum, requis, défaut `arrhes`, valeurs : arrhes, acompte)
- `avance_mode_defaut` (enum, facultatif, défaut `montant`, valeurs : montant, pourcentage)
- `avance_valeur_defaut` (decimal, facultatif, minimum 0)
- `delai_annulation_heures` (int, requis, défaut `48`, minimum 0)
- `conditions_reservation` (text, facultatif)
- `agenda_qui_fait_foi` (enum, requis, défaut `app`, valeurs : app, agenda_externe)
- `module_factures_actif` (bool, requis, défaut `False`)
- `etape_assistant` (int, requis, défaut `0`, minimum 0)
- `delai_relance_avance_heures` (int, requis, défaut `48`, minimum 1)
- `traitement_tva_avance_conservee` (enum, requis, défaut `soumise_tva`, valeurs : soumise_tva, hors_champ_tva)
- `traitement_tva_bon_expire` (enum, requis, défaut `soumise_tva`, valeurs : soumise_tva, hors_champ_tva)
- `bon_cadeau_nature_tva_defaut` (enum, requis, défaut `usages_multiples`, valeurs : usage_unique, usages_multiples)
- `prefixe_facture` (string, facultatif, 20 caractères au plus)
- `methode_repartition_retour` (enum, requis, défaut `prorata`, valeurs : dernier_rdv, prorata)
- `heure_debut_nuit` (int, requis, défaut `21`, minimum 0, maximum 23)
- `heure_fin_nuit` (int, requis, défaut `6`, minimum 0, maximum 23)
- `alerte_seuil_franchise_pct` (decimal, requis, défaut `90`, minimum 0, maximum 100)
- relation `metier_principal` → `Metier` (plusieurs vers un, à la suppression : PROTECT, accès inverse `profils_principaux`)
- relation `metiers_secondaires` → `Metier` (plusieurs vers plusieurs, accès inverse `profils_secondaires`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; `agenda_qui_fait_foi` masqué sauf pour owner ; `etape_assistant` masqué sauf pour owner ; raison : Données du professionnel ; le comptable lit l'identité légale et fiscale, pas les réglages de connexion.

### Client

Client du professionnel. Le champ notes ne doit pas contenir de données de santé (avertissement affiché ; elles vont dans FicheSante).

- Nature : entity
- `nom` (string, requis, 120 caractères au plus)
- `prenom` (string, facultatif, 120 caractères au plus)
- `telephone` (string, facultatif, 30 caractères au plus)
- `email` (email, facultatif)
- `notes` (text, facultatif)
- `consentement_rgpd` (datetime, facultatif)
- `source` (string, facultatif, 80 caractères au plus)
- `archive` (bool, requis, défaut `False`)
- relation `import_origine` → `Import` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `clients_crees`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; `notes` masqué sauf pour owner ; raison : Appartient au professionnel ; le comptable lit sans les notes clients.

### FicheSante

Données de santé d'un client (une fiche au plus par client). N'existe que si un métier du profil a « données de santé possibles ». Consentement explicite obligatoire avant toute saisie. Jamais lue par le comptable, jamais exportée, supprimée avec le client.

- Nature : entity
- `contre_indications` (text, facultatif)
- `allergies` (text, facultatif)
- `consentement_explicite` (datetime, requis)
- `mis_a_jour_le` (datetime, facultatif)
- relation `client` → `Client` (un vers un, à la suppression : CASCADE, accès inverse `fiche_sante`)
- Accès : portée parent ; suit la relation `client` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Données de santé : réservées au seul professionnel, aucun partage, aucun export.

### AdresseClient

Adresse d'intervention d'un client (plusieurs possibles, une seule par défaut). La zone sert au calcul des risques de stationnement.

- Nature : entity
- `libelle` (string, facultatif, 80 caractères au plus)
- `adresse` (string, requis, 255 caractères au plus)
- `code_postal` (string, facultatif, 10 caractères au plus)
- `ville` (string, facultatif, 120 caractères au plus)
- `latitude` (decimal, facultatif, minimum -90, maximum 90)
- `longitude` (decimal, facultatif, minimum -180, maximum 180)
- `zone` (enum, facultatif, valeurs : urbaine, periurbaine, rurale)
- `instructions_acces` (text, facultatif)
- `par_defaut` (bool, requis, défaut `False`)
- relation `client` → `Client` (plusieurs vers un, à la suppression : CASCADE, accès inverse `adresses`)
- Accès : portée parent ; suit la relation `client` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; `instructions_acces` masqué sauf pour owner ; raison : Suit le client ; le comptable lit (justification des frais kilométriques) sans les instructions d'accès.

### Prestation

Prestation du professionnel, créée librement ou copiée depuis un modèle (elle devient alors la sienne, modifiable). Peut porter sa propre avance (montant ou pourcentage) qui remplace celle du profil. Coût de revient calculé, non stocké.

- Nature : entity
- `nom` (string, requis, 120 caractères au plus)
- `duree_minutes` (int, requis, minimum 1)
- `prix_ttc` (decimal, requis, minimum 0)
- `taux_tva` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `active` (bool, requis, défaut `True`)
- `avance_mode` (enum, facultatif, valeurs : montant, pourcentage)
- `avance_valeur` (decimal, facultatif, minimum 0)
- `archivee` (bool, requis, défaut `False`)
- relation `modele_origine` → `ModelePrestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `prestations_copiees`)
- relation `categorie` → `CategoriePrestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `prestations`)
- relation `import_origine` → `Import` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `prestations_creees`)
- contrainte : check sur `prix_ttc` : `prix_ttc >= 0` (nom `prestation_prix_positif`)
- contrainte : check sur `duree_minutes` : `duree_minutes > 0` (nom `prestation_duree_positive`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Catalogue propre au professionnel ; lecture par le comptable.

### CanalVente

Canal par lequel arrive un RDV, propre à chaque professionnel. Canaux créés au démarrage : direct (type direct, sans commission), Zen Agenda en ligne (agenda_en_ligne), Wecasa (plateforme, plateforme_reverse) — commissions à renseigner par le professionnel. La règle de reconnaissance (agenda source, mot du titre ou de la description) attribue le canal aux RDV importés.

- Nature : reference
- `nom` (string, requis, 80 caractères au plus)
- `type` (enum, requis, défaut `direct`, valeurs : direct, agenda_en_ligne, plateforme)
- `commission_pourcentage` (decimal, requis, défaut `0`, minimum 0, maximum 100)
- `commission_fixe` (decimal, requis, défaut `0`, minimum 0)
- `taux_tva_commission` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `mode_encaissement` (enum, requis, défaut `cliente_paie_la_pro`, valeurs : cliente_paie_la_pro, plateforme_reverse)
- `delai_versement_jours` (int, requis, défaut `0`, minimum 0)
- `regle_reconnaissance` (json, requis, défaut `{}`)
- contrainte : unique sur `owner_email`, `nom` (nom `canal_nom_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Liste propre au professionnel ; lecture par le comptable (commissions).

### PrixCanal

Prix TTC d'une prestation sur un canal de vente. Prix vide = prix de la prestation. (Le lien vers VariantePrestation sera ajouté quand ce modèle existera : prestation OU variante.)

- Nature : join
- `prix_ttc` (decimal, facultatif, minimum 0)
- relation `prestation` → `Prestation` (plusieurs vers un, à la suppression : CASCADE, accès inverse `prix_canaux`)
- relation `canal` → `CanalVente` (plusieurs vers un, à la suppression : CASCADE, accès inverse `prix_prestations`)
- contrainte : unique sur `prestation`, `canal` (nom `prix_canal_unique`)
- Accès : portée parent ; suit la relation `prestation` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit la prestation.

### RendezVous

Pivot de l'application. Un seul geste par RDV : la clôture (prestations faites, produits consommés pré-remplis, paiement rattaché, avance déduite) ; stock, TVA et rentabilité en découlent. Calculés, non stockés : montant attendu TTC, avance payée, commission attendue. Code de référence de 6 caractères (alphabet sans O/0/I/1) généré à la création, affiché sur la confirmation, la facture et l'écran de clôture.

- Nature : entity
- `debut` (datetime, requis)
- `fin` (datetime, requis)
- `statut` (enum, requis, défaut `a_qualifier`, valeurs : a_qualifier, prevu, confirme, effectue, cloture, annule, non_honore, ignore)
- `source` (enum, requis, défaut `app`, valeurs : app, google, outlook, ical, autre)
- `identifiant_externe` (string, facultatif, 255 caractères au plus)
- `agenda_externe` (string, facultatif, 255 caractères au plus)
- `code_reference` (string, requis, 6 caractères au plus, motif `^[A-HJ-NP-Z2-9]{6}$`)
- `avance_demandee` (decimal, requis, défaut `0`, minimum 0)
- `nature_avance` (enum, facultatif, valeurs : arrhes, acompte)
- `commentaire` (text, facultatif)
- `etag_externe` (string, facultatif, 255 caractères au plus)
- `synchronise_le` (datetime, facultatif)
- `modifie_dans_app_le` (datetime, facultatif)
- relation `client` → `Client` (plusieurs vers un, à la suppression : PROTECT, accès inverse `rendez_vous`)
- relation `adresse` → `AdresseClient` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `rendez_vous`)
- relation `canal` → `CanalVente` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `rendez_vous`)
- contrainte : unique sur `owner_email`, `code_reference` (nom `rdv_code_reference_unique`)
- contrainte : unique sur `owner_email`, `source`, `identifiant_externe` : `identifiant_externe IS NOT NULL` (nom `rdv_identifiant_externe_unique_par_source`)
- contrainte : check sur `debut`, `fin` : `fin > debut` (nom `rdv_fin_apres_debut`)
- contrainte : check sur `avance_demandee` : `avance_demandee >= 0` (nom `rdv_avance_positive`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; `commentaire` masqué sauf pour owner ; raison : Appartient au professionnel ; le comptable lit sans le commentaire.
- Cycle de vie : états de `statut` : a_qualifier, prevu, confirme, effectue, cloture, annule, non_honore, ignore (initial `a_qualifier`)
  - transition a_qualifier → prevu par owner (action `POST /api/rdv/{id}/qualifier/`)
  - transition a_qualifier → ignore par owner (action `POST /api/rdv/{id}/ignorer/`) ; effets : RegleImport:creer_si_toujours
  - transition prevu → confirme par owner (action `POST /api/rdv/{id}/confirmer/`)
  - transition confirme → effectue par owner (action `POST /api/rdv/{id}/effectuer/`)
  - transition prevu, confirme, effectue → cloture par owner (action `POST /api/rdv/{id}/cloturer/`) ; effets : passage_implicite:effectue, stock:sortie_produits_consommes, paiement:rattacher, avance:deduire, bon_cadeau:utiliser
  - transition a_qualifier, prevu, confirme → annule par owner (action `POST /api/rdv/{id}/annuler/`) ; effets : Annulation:creer
  - transition a_qualifier, prevu, confirme → annule par owner (action `job:sync_agendas`) ; effets : TraceAgenda:supprime, Annulation:creer_si_avance
  - transition prevu, confirme → non_honore par owner (action `POST /api/rdv/{id}/non-honore/`)
  - transition cloture → effectue par owner (action `POST /api/rdv/{id}/rouvrir/`) ; effets : log:ReouvertureRdv
  - gelé (plus aucune modification) dans : `cloture`

### LigneRdv

Prestation d'un RDV. Prix unitaire TTC et taux de TVA figés au moment du RDV (copiés de la prestation, ou du prix canal s'il existe). Figée quand le RDV est clôturé.

- Nature : join
- `quantite` (int, requis, défaut `1`, minimum 1)
- `prix_unitaire_ttc` (decimal, requis, minimum 0)
- `remise` (decimal, requis, défaut `0`, minimum 0)
- `taux_tva` (enum, requis, valeurs : 20, 10, 5.5, 0)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : CASCADE, accès inverse `lignes`)
- relation `prestation` → `Prestation` (plusieurs vers un, à la suppression : PROTECT, accès inverse `lignes_rdv`)
- relation `variante` → `VariantePrestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `lignes_rdv`)
- contrainte : check sur `quantite` : `quantite >= 1` (nom `ligne_quantite_positive`)
- contrainte : check sur `remise` : `remise >= 0` (nom `ligne_remise_positive`)
- Accès : portée parent ; suit la relation `rendez_vous` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit le rendez-vous.

### Connexion

Connexion d'une source de paiement ou d'agenda. Clé d'API, secret de webhook et URL iCal sont des secrets chiffrés, jamais rendus par l'API (seul « renseigné : oui/non » est visible). Le dernier message d'erreur est un texte fixe et lisible choisi dans une liste, jamais une exception brute (qui pourrait contenir une URL ou une clé). Invisible du comptable (réglages de connexion).

- Nature : entity
- `liens_stripe_declares` (json, requis, défaut `{}`)
- `etat` (enum, requis, défaut `non_connectee`, valeurs : non_connectee, connectee, erreur, a_reconnecter)
- `cle_api` (secret, facultatif) — secret chiffré au coffre (portée user), jamais rendu par l'API (seul le fait qu'il soit renseigné l'est)
- `secret_webhook` (secret, facultatif) — secret chiffré au coffre (portée user), jamais rendu par l'API (seul le fait qu'il soit renseigné l'est)
- `url_ical` (secret, facultatif) — secret chiffré au coffre (portée user), jamais rendu par l'API (seul le fait qu'il soit renseigné l'est)
- `derniere_synchro` (datetime, facultatif)
- `historique_importe_le` (datetime, facultatif)
- `dernier_message_erreur` (string, facultatif, 255 caractères au plus)
- `jeton_webhook` (string, facultatif, unique, 64 caractères au plus, motif `^[A-Za-z0-9_-]{32,64}$`)
- `agendas_selectionnes` (json, requis, défaut `[]`)
- `agenda_ecriture` (string, facultatif, 255 caractères au plus)
- relation `type` → `TypeConnecteur` (plusieurs vers un, à la suppression : PROTECT, accès inverse `connexions`)
- contrainte : unique sur `owner_email`, `type` (nom `connexion_unique_par_type`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Réglages de connexion : professionnel seul, jamais le comptable.

### ReouvertureRdv

Trace de chaque réouverture d'un RDV clôturé (journal jamais modifié) : qui, quand, pourquoi, et l'état du RDV et de ses lignes au moment de la clôture.

- Nature : log
- `motif` (text, requis)
- `rouvert_le` (datetime, requis)
- `rouvert_par` (email, requis)
- `etat_avant_reouverture` (json, requis)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : CASCADE, accès inverse `reouvertures`)
- Accès : portée parent ; suit la relation `rendez_vous` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; raison : Traçabilité visible du comptable ; jamais modifiée ni supprimée.

### Paiement

Paiement reçu, quelle qu'en soit la source : chaque source écrit ici par un adaptateur ; affectation, TVA et rentabilité ne savent pas d'où vient l'argent. Journal : on ne modifie ni ne supprime jamais un paiement ; une correction est un nouveau paiement de signe inverse (relation corrige). Seul le statut peut évoluer, et uniquement par l'adaptateur de la source (en_attente → encaisse/echoue, encaisse → rembourse). Chaînage : empreinte = hash(empreinte du paiement précédent du professionnel + champs immuables de celui-ci), pour prouver qu'aucun paiement n'a été retiré.

- Nature : log
- `source` (enum, requis, valeurs : stripe, sumup, wecasa_releve, zen_agenda, manuel)
- `identifiant_externe` (string, requis, 255 caractères au plus)
- `nature` (enum, requis, valeurs : arrhes, acompte, solde, vente_bon_cadeau, utilisation_bon_cadeau, versement_plateforme, remboursement, pourboire, autre)
- `statut` (enum, requis, défaut `encaisse`, valeurs : en_attente, encaisse, rembourse, echoue)
- `montant_brut` (decimal, requis)
- `frais_prestataire` (decimal, requis, défaut `0`)
- `net` (decimal, requis)
- `devise` (string, requis, 3 caractères au plus, défaut `EUR`, motif `^[A-Z]{3}$`)
- `date_encaissement` (datetime, requis)
- `libelle` (string, facultatif, 500 caractères au plus)
- `payeur_nom` (string, facultatif, 160 caractères au plus)
- `payeur_email` (email, facultatif)
- `payeur_telephone` (string, facultatif, 30 caractères au plus)
- `moyen` (enum, requis, valeurs : carte_en_ligne, terminal, especes, cheque, virement, lydia, paypal, autre)
- `metadonnees_brutes` (json, requis, défaut `{}`)
- `empreinte_chainage` (string, requis, 64 caractères au plus, motif `^[0-9a-f]{64}$`)
- relation `connexion` → `Connexion` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `paiements`)
- relation `canal` → `CanalVente` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `paiements`)
- relation `corrige` → `Paiement` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `corrections`)
- contrainte : unique sur `owner_email`, `source`, `identifiant_externe` (nom `paiement_identifiant_externe_unique_par_source`)
- contrainte : check sur `montant_brut`, `frais_prestataire`, `net` : `net = montant_brut - frais_prestataire` (nom `paiement_net_coherent`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; raison : Argent du professionnel ; le comptable lit ; jamais modifié ni supprimé.

### Affectation

Affectation (part) d'un paiement à un RDV. Un paiement peut être réparti sur plusieurs RDV (forfait, versement de plateforme), un RDV payé par plusieurs paiements (avance + solde). Garde la méthode et la raison, pour le diagnostic par source. Pour un versement de plateforme : montant = part du RDV, frais_affectes = commission de ce RDV.

- Nature : join
- `montant_affecte` (decimal, requis)
- `frais_affectes` (decimal, requis, défaut `0`)
- `methode` (enum, requis, valeurs : lien_direct, saisie_depuis_rdv, code_reference, score_auto, manuelle)
- `raison` (string, requis, 255 caractères au plus)
- `score` (decimal, facultatif, minimum 0, maximum 1)
- `validee` (bool, requis, défaut `False`)
- `validee_le` (datetime, facultatif)
- `rejetee_le` (datetime, facultatif)
- relation `paiement` → `Paiement` (plusieurs vers un, à la suppression : PROTECT, accès inverse `affectations`)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : PROTECT, accès inverse `affectations`)
- contrainte : unique sur `paiement`, `rendez_vous` (nom `affectation_unique`)
- contrainte : check sur `score` : `score IS NULL OR (score >= 0 AND score <= 1)` (nom `affectation_score_0_1`)
- Accès : portée parent ; suit la relation `paiement` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit le paiement ; le comptable lit.

### Annulation

Annulation d'un RDV et sort de son avance. L'app propose l'issue selon la nature de l'avance et le délai, l'utilisateur confirme. « dans le délai sans frais » est calculé (date d'annulation vs début du RDV − délai du profil). restituee_au_double : seulement pour des arrhes quand le pro annule. Reportée : nouveau RDV obligatoire, l'affectation passe au nouveau RDV sans nouveau paiement.

- Nature : entity
- `date` (datetime, requis)
- `initiative` (enum, requis, valeurs : client, pro)
- `issue_avance` (enum, requis, valeurs : remboursee, conservee, reportee, restituee_au_double)
- `montant_concerne` (decimal, requis, défaut `0`, minimum 0)
- `motif` (text, facultatif)
- relation `rendez_vous` → `RendezVous` (un vers un, à la suppression : CASCADE, accès inverse `annulation`)
- relation `nouveau_rdv` → `RendezVous` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `reports_recus`)
- contrainte : check sur `issue_avance`, `nouveau_rdv` : `issue_avance <> 'reportee' OR nouveau_rdv IS NOT NULL` (nom `annulation_report_avec_nouveau_rdv`)
- contrainte : check sur `issue_avance`, `initiative` : `issue_avance <> 'restituee_au_double' OR initiative = 'pro'` (nom `annulation_double_si_pro`)
- Accès : portée parent ; suit la relation `rendez_vous` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit le RDV ; le comptable lit.

### BonCadeau

Bon cadeau vendu par le professionnel. Vente → TVA selon sa nature (usage unique : TVA à la vente ; usages multiples : TVA à l'utilisation) ; utilisation sur un RDV → moyen de paiement du RDV (pas un nouvel encaissement) ; expiration → traitement TVA paramétrable dans le profil. Solde restant calculé (montant initial − utilisations). PDF déposé dans le service storage.

- Nature : entity
- `code` (string, requis, 12 caractères au plus, motif `^[A-HJ-NP-Z2-9]{6,12}$`)
- `acheteur_nom` (string, requis, 160 caractères au plus)
- `acheteur_email` (email, facultatif)
- `beneficiaire_nom` (string, facultatif, 160 caractères au plus)
- `beneficiaire_email` (email, facultatif)
- `type` (enum, requis, défaut `montant`, valeurs : montant, prestation)
- `montant_initial` (decimal, requis, minimum 0)
- `vendu_le` (date, requis)
- `valable_jusqu_au` (date, requis)
- `nature_tva` (enum, requis, valeurs : usage_unique, usages_multiples)
- `statut` (enum, requis, défaut `actif`, valeurs : actif, partiellement_utilise, utilise, expire, annule)
- `pdf` (storage_file, facultatif, 5242880 octets au plus, types acceptés : application/pdf) — chemin d'un fichier déposé dans le service storage
- `origine` (enum, requis, défaut `saisi`, valeurs : stripe, zen_agenda, saisi)
- relation `prestation_offerte` → `Prestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `bons_cadeaux`)
- relation `paiement_vente` → `Paiement` (un vers un, à la suppression : SET_NULL, accès inverse `bon_cadeau_vendu`)
- contrainte : unique sur `owner_email`, `code` (nom `bon_code_unique`)
- contrainte : check sur `type`, `prestation_offerte` : `type <> 'prestation' OR prestation_offerte IS NOT NULL` (nom `bon_prestation_si_type_prestation`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.
- Cycle de vie : états de `statut` : actif, partiellement_utilise, utilise, expire, annule (initial `actif`)
  - transition actif → partiellement_utilise par owner (action `POST /api/rdv/{id}/cloturer/`) ; effets : UtilisationBon:creer
  - transition actif, partiellement_utilise → utilise par owner (action `POST /api/rdv/{id}/cloturer/`) ; effets : UtilisationBon:creer
  - transition actif, partiellement_utilise → expire par owner (action `job:bons_cadeaux_echeances`) ; effets : tva:traitement_bon_expire
  - transition actif, partiellement_utilise → annule par owner (action `POST /api/bons-cadeaux/{id}/annuler/`) ; effets : Paiement:remboursement_signe_inverse
  - gelé (plus aucune modification) dans : `utilise`, `expire`, `annule`

### UtilisationBon

Utilisation d'un bon cadeau sur un RDV (moyen de paiement du RDV, pas un encaissement).

- Nature : join
- `montant_utilise` (decimal, requis)
- `date` (date, requis)
- relation `bon` → `BonCadeau` (plusieurs vers un, à la suppression : PROTECT, accès inverse `utilisations`)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : PROTECT, accès inverse `bons_utilises`)
- contrainte : check sur `montant_utilise` : `montant_utilise > 0` (nom `utilisation_montant_positif`)
- Accès : portée parent ; suit la relation `bon` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit le bon ; le comptable lit.

### Facture

Facture ou avoir — module désactivable (ProfilPro.module_factures_actif). Numéro attribué à l'émission dans une séquence continue sans trou par professionnel (préfixe du profil + année + compteur). Une facture émise ne se modifie plus : on fait un avoir (relation facture_origine). Mentions : nature de l'avance (arrhes/acompte), code de référence du RDV, mentions légales. PDF déposé dans le service storage.

- Nature : entity
- `numero` (string, facultatif, 40 caractères au plus)
- `type` (enum, requis, défaut `facture`, valeurs : facture, avoir)
- `date` (date, requis)
- `totaux_par_taux` (json, requis, défaut `{}`)
- `total_ttc` (decimal, requis, défaut `0`)
- `mentions` (json, requis, défaut `{}`)
- `pdf` (storage_file, facultatif, 5242880 octets au plus, types acceptés : application/pdf) — chemin d'un fichier déposé dans le service storage
- `statut` (enum, requis, défaut `brouillon`, valeurs : brouillon, emise, envoyee, payee)
- relation `client` → `Client` (plusieurs vers un, à la suppression : PROTECT, accès inverse `factures`)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `factures`)
- relation `facture_origine` → `Facture` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `avoirs`)
- contrainte : unique sur `owner_email`, `numero` : `numero IS NOT NULL` (nom `facture_numero_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.
- Cycle de vie : états de `statut` : brouillon, emise, envoyee, payee (initial `brouillon`)
  - transition brouillon → emise par owner (action `POST /api/factures/{id}/emettre/`) ; effets : numero:attribuer, storage:pdf, email:si_demande
  - transition emise → envoyee par owner (action `POST /api/factures/{id}/emettre/`) ; effets : email:client
  - transition emise, envoyee → payee par owner (action `job:rapprocher`)
  - gelé (plus aucune modification) dans : `emise`, `envoyee`, `payee`

### EvenementWebhook

Événement de webhook reçu (Stripe…), pour l'idempotence : un identifiant d'événement déjà traité est ignoré. Ne contient aucune donnée de carte.

- Nature : log
- `fournisseur` (enum, requis, valeurs : stripe, sumup)
- `identifiant_evenement` (string, requis, 255 caractères au plus)
- `type_evenement` (string, requis, 120 caractères au plus)
- `recu_le` (datetime, requis)
- `traite` (bool, requis, défaut `False`)
- contrainte : unique sur `fournisseur`, `identifiant_evenement` (nom `evenement_webhook_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; raison : Diagnostic technique de connexion : professionnel seul.

### ExecutionSynchro

Exécution d'une synchronisation ou d'une reprise d'historique (suivi des tâches de fond) : statut, progression, nombre importé, message lisible.

- Nature : log
- `type` (enum, requis, valeurs : synchro, reprise_historique, import_releve)
- `debut` (datetime, requis)
- `fin` (datetime, facultatif)
- `status` (enum, requis, défaut `en_cours`, valeurs : en_cours, reussie, echouee)
- `progress` (int, requis, défaut `0`, minimum 0, maximum 100)
- `nombre_importes` (int, requis, défaut `0`, minimum 0)
- `message` (string, facultatif, 255 caractères au plus)
- relation `connexion` → `Connexion` (plusieurs vers un, à la suppression : CASCADE, accès inverse `executions`)
- Accès : portée parent ; suit la relation `connexion` ; read : owner ; raison : Diagnostic de connexion : professionnel seul.

### AttestationPlateforme

Attestation annuelle d'une plateforme (ex. Wecasa) : l'app compare chaque année son total encaissé par canal au montant déclaré par la plateforme et affiche l'écart.

- Nature : entity
- `annee` (int, requis, minimum 2000)
- `montant_declare` (decimal, requis, minimum 0)
- `document` (storage_file, facultatif, 10485760 octets au plus, types acceptés : application/pdf, image/jpeg, image/png) — chemin d'un fichier déposé dans le service storage
- relation `canal` → `CanalVente` (plusieurs vers un, à la suppression : PROTECT, accès inverse `attestations`)
- contrainte : unique sur `owner_email`, `canal`, `annee` (nom `attestation_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.

### Fournisseur

Fournisseur de produits (module stock). Le pays sert à l'autoliquidation de TVA sur les achats hors de France.

- Nature : entity
- `nom` (string, requis, 160 caractères au plus)
- `email` (email, facultatif)
- `site` (url, facultatif)
- `pays` (string, requis, 2 caractères au plus, défaut `FR`, motif `^[A-Z]{2}$`)
- contrainte : unique sur `owner_email`, `nom` (nom `fournisseur_nom_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.

### Article

Produit consommable suivi en stock (module stock). Quantité en stock et CUMP hors taxes par unité d'usage sont calculés depuis les mouvements, jamais saisis. Facteur de conversion = unités d'usage par unité d'achat (ex. flacon 500 ml → 500).

- Nature : entity
- `nom` (string, requis, 160 caractères au plus)
- `reference` (string, facultatif, 80 caractères au plus)
- `unite_usage` (enum, requis, valeurs : ml, g, piece, cm, dose)
- `unite_achat` (string, requis, 80 caractères au plus)
- `facteur_conversion` (decimal, requis, minimum 0)
- `seuil_alerte` (decimal, facultatif, minimum 0)
- `taux_tva_achat` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `actif` (bool, requis, défaut `True`)
- relation `import_origine` → `Import` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `articles_crees`)
- contrainte : unique sur `owner_email`, `nom` (nom `article_nom_unique`)
- contrainte : check sur `facteur_conversion` : `facteur_conversion > 0` (nom `article_facteur_positif`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit (valorisation du stock).

### Achat

Facture d'achat fournisseur (module stock). Valider l'achat crée les entrées de stock et recalcule le CUMP ; un achat validé ne se modifie plus. Pièce (photo ou PDF) déposée dans le service storage.

- Nature : entity
- `date` (date, requis)
- `numero_facture_fournisseur` (string, facultatif, 80 caractères au plus)
- `total_ht` (decimal, requis, défaut `0`)
- `total_tva` (decimal, requis, défaut `0`)
- `total_ttc` (decimal, requis, défaut `0`)
- `piece` (storage_file, facultatif, 10485760 octets au plus, types acceptés : application/pdf, image/jpeg, image/png, image/heic) — chemin d'un fichier déposé dans le service storage
- `paye_le` (date, facultatif)
- `statut` (enum, requis, défaut `brouillon`, valeurs : brouillon, valide)
- relation `fournisseur` → `Fournisseur` (plusieurs vers un, à la suppression : PROTECT, accès inverse `achats`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit (pièces d'achat).
- Cycle de vie : états de `statut` : brouillon, valide (initial `brouillon`)
  - transition brouillon → valide par owner (action `POST /api/achats/{id}/valider/`) ; effets : MouvementStock:entree_achat, cump:recalculer
  - gelé (plus aucune modification) dans : `valide`

### LigneAchat

Ligne d'une facture d'achat : article, quantité en unités d'achat, prix unitaire HT, taux de TVA et part de TVA récupérable.

- Nature : join
- `quantite_achat` (decimal, requis)
- `prix_unitaire_ht` (decimal, requis, minimum 0)
- `taux_tva` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `tva_recuperable_pct` (decimal, requis, défaut `100`, minimum 0, maximum 100)
- relation `achat` → `Achat` (plusieurs vers un, à la suppression : CASCADE, accès inverse `lignes`)
- relation `article` → `Article` (plusieurs vers un, à la suppression : PROTECT, accès inverse `lignes_achat`)
- contrainte : check sur `quantite_achat` : `quantite_achat > 0` (nom `ligne_achat_quantite_positive`)
- contrainte : check sur `tva_recuperable_pct` : `tva_recuperable_pct >= 0 AND tva_recuperable_pct <= 100` (nom `ligne_achat_tva_recup_0_100`)
- Accès : portée parent ; suit la relation `achat` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit l'achat.

### MouvementStock

Mouvement de stock (journal, jamais modifié) : quantité signée en unité d'usage et coût unitaire HT au moment du mouvement. Origine : un achat, un RDV ou un inventaire (ajustement). Une erreur se corrige par un mouvement inverse.

- Nature : log
- `type` (enum, requis, valeurs : entree_achat, sortie_rdv, ajustement_inventaire, perte, retour)
- `quantite` (decimal, requis)
- `cout_unitaire_ht` (decimal, requis, minimum 0)
- `date` (datetime, requis)
- `commentaire` (string, facultatif, 255 caractères au plus)
- relation `article` → `Article` (plusieurs vers un, à la suppression : PROTECT, accès inverse `mouvements`)
- relation `achat` → `Achat` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `mouvements`)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `mouvements_stock`)
- contrainte : check sur `quantite` : `quantite <> 0` (nom `mouvement_quantite_non_nulle`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; raison : Journal du professionnel ; le comptable lit ; jamais modifié ni supprimé.

### LigneRecette

Recette d'une prestation : quantité d'un article consommée par prestation, en unité d'usage. Sert aux sorties de stock proposées à la clôture et au coût matière.

- Nature : join
- `quantite` (decimal, requis)
- relation `prestation` → `Prestation` (plusieurs vers un, à la suppression : CASCADE, accès inverse `recette`)
- relation `article` → `Article` (plusieurs vers un, à la suppression : PROTECT, accès inverse `recettes`)
- relation `variante` → `VariantePrestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `recette`)
- contrainte : unique sur `prestation`, `article` (nom `ligne_recette_unique`)
- contrainte : check sur `quantite` : `quantite > 0` (nom `ligne_recette_quantite_positive`)
- Accès : portée parent ; suit la relation `prestation` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit la prestation.

### Vehicule

Véhicule du professionnel (module déplacements). Méthode de coût : barème fiscal (BaremeKm) OU coût réel (consommation, énergie, entretien, pneus, assurance, amortissement, au prorata des km annuels et de la part professionnelle) — jamais les deux. Un seul véhicule par défaut.

- Nature : entity
- `nom` (string, requis, 80 caractères au plus)
- `energie` (enum, requis, valeurs : essence, gazole, electrique, hybride, gpl)
- `genre` (enum, requis, défaut `voiture_particuliere`, valeurs : voiture_particuliere, utilitaire, deux_roues)
- `puissance_fiscale` (int, requis, minimum 1)
- `methode_cout` (enum, requis, défaut `bareme_fiscal`, valeurs : bareme_fiscal, cout_reel)
- `consommation_100km` (decimal, facultatif, minimum 0)
- `prix_energie` (decimal, facultatif, minimum 0)
- `entretien_par_km` (decimal, facultatif, minimum 0)
- `pneus_par_km` (decimal, facultatif, minimum 0)
- `assurance_annuelle` (decimal, facultatif, minimum 0)
- `amortissement_annuel` (decimal, facultatif, minimum 0)
- `km_annuels_estimes` (int, requis, défaut `15000`, minimum 1)
- `part_usage_pro_pct` (decimal, requis, défaut `100`, minimum 0, maximum 100)
- `tva_recuperable_energie_pct` (decimal, requis, défaut `80`, minimum 0, maximum 100)
- `par_defaut` (bool, requis, défaut `False`)
- contrainte : check sur `part_usage_pro_pct` : `part_usage_pro_pct >= 0 AND part_usage_pro_pct <= 100` (nom `vehicule_part_pro_0_100`)
- contrainte : check sur `tva_recuperable_energie_pct` : `tva_recuperable_energie_pct >= 0 AND tva_recuperable_energie_pct <= 100` (nom `vehicule_tva_energie_0_100`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit (frais kilométriques).

### BaremeKm

Barème kilométrique fiscal, liste commune éditée par un administrateur : pour une année, un genre de véhicule, une plage de puissance fiscale et une tranche de distance annuelle, coût annuel = a × d + b (d = km annuels). Majoration pour véhicule électrique éventuelle portée par la ligne. Aucune valeur codée en dur dans l'application.

- Nature : reference
- `annee` (int, requis, minimum 2000)
- `genre` (enum, requis, défaut `voiture`, valeurs : voiture, deux_roues_moto, cyclomoteur)
- `puissance_min` (int, requis, minimum 0)
- `puissance_max` (int, facultatif, minimum 0)
- `km_min` (int, requis, minimum 0)
- `km_max` (int, facultatif, minimum 0)
- `coefficient_a` (decimal, requis, minimum 0)
- `constante_b` (decimal, requis, défaut `0`)
- `majoration_electrique_pct` (decimal, requis, défaut `0`, minimum 0)
- `source` (url, requis)
- `publie_le` (date, facultatif)
- contrainte : unique sur `annee`, `genre`, `puissance_min`, `km_min` (nom `bareme_ligne_unique`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Liste commune lue par tous ; seuls les administrateurs la modifient.

### Trajet

Segment de tournée calculé : domicile → RDV1 → RDV2 → … → domicile. Chaque segment est attribué à son RDV d'arrivée ; le retour au domicile (rdv_arrivee vide) est réparti entre les RDV du jour selon ProfilPro.methode_repartition_retour. « de nuit » et « lendemain de soirée » sont calculés à la création du trajet. Coût certain et coût de risque attendu sont figés par le calcul (recalculés tant que le RDV n'est pas clôturé).

- Nature : entity
- `date` (date, requis)
- `depart_le` (datetime, requis)
- `origine_latitude` (decimal, requis, minimum -90, maximum 90)
- `origine_longitude` (decimal, requis, minimum -180, maximum 180)
- `destination_latitude` (decimal, requis, minimum -90, maximum 90)
- `destination_longitude` (decimal, requis, minimum -180, maximum 180)
- `km` (decimal, requis, minimum 0)
- `duree_minutes` (int, requis, minimum 0)
- `methode` (enum, requis, défaut `itineraire_api`, valeurs : itineraire_api, saisie)
- `de_nuit` (bool, requis, défaut `False`)
- `lendemain_de_soiree` (bool, requis, défaut `False`)
- `cout_certain` (decimal, requis, défaut `0`, minimum 0)
- `cout_risque_attendu` (decimal, requis, défaut `0`, minimum 0)
- relation `rdv_arrivee` → `RendezVous` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `trajets`)
- relation `vehicule` → `Vehicule` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `trajets`)
- contrainte : check sur `km` : `km >= 0` (nom `trajet_km_positif`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit (justification des frais kilométriques).

### Risque

Risque probabiliste lié aux déplacements, propre au professionnel. Risques modèles créés désactivés au démarrage : PV de stationnement, excès de vitesse, fourrière, sinistre avec franchise, conduite après une soirée (amende + suspension de permis + hausse d'assurance). Ne sert qu'à la rentabilité réelle, jamais à la TVA ni aux charges déductibles.

- Nature : reference
- `libelle` (string, requis, 120 caractères au plus)
- `categorie` (enum, requis, valeurs : stationnement, vitesse, fourriere, sinistre, comportement, autre)
- `unite_exposition` (enum, requis, valeurs : par_trajet, par_100_km, par_1000_km, par_rdv_en_zone_urbaine, par_trajet_de_nuit, par_trajet_lendemain_de_soiree)
- `probabilite` (decimal, requis, minimum 0, maximum 1)
- `montant_moyen` (decimal, requis, défaut `0`, minimum 0)
- `jours_immobilisation` (decimal, requis, défaut `0`, minimum 0)
- `hausse_assurance_annuelle` (decimal, requis, défaut `0`, minimum 0)
- `conditions` (json, requis, défaut `{}`)
- `actif` (bool, requis, défaut `False`)
- contrainte : check sur `probabilite` : `probabilite >= 0 AND probabilite <= 1` (nom `risque_probabilite_0_1`)
- contrainte : unique sur `owner_email`, `libelle` (nom `risque_libelle_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Donnée personnelle sensible (comportement) : professionnel seul.

### Incident

Incident réellement survenu (amende, fourrière, sinistre…), jamais modifié. Déclenche une proposition de recalibrage de la probabilité du risque. N'entre jamais dans la TVA ni dans les charges déductibles.

- Nature : log
- `date` (datetime, requis)
- `montant_reel` (decimal, requis, défaut `0`, minimum 0)
- `jours_immobilisation_reels` (decimal, requis, défaut `0`, minimum 0)
- `piece` (storage_file, facultatif, 10485760 octets au plus, types acceptés : application/pdf, image/jpeg, image/png, image/heic) — chemin d'un fichier déposé dans le service storage
- `commentaire` (text, facultatif)
- relation `risque` → `Risque` (plusieurs vers un, à la suppression : PROTECT, accès inverse `incidents`)
- relation `trajet` → `Trajet` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `incidents`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; create : owner ; raison : Donnée personnelle sensible : professionnel seul ; jamais modifié.

### SoireeDeclaree

Soirée déclarée en un geste depuis l'accueil (date et heure de fin). Les trajets du lendemain matin sont marqués « lendemain de soirée » (exposition du risque comportement).

- Nature : entity
- `fin_le` (datetime, requis)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Donnée personnelle sensible : professionnel seul, jamais le comptable.

### RegleImport

Règle d'import d'agenda, créée quand l'utilisateur ignore ou qualifie un événement « toujours comme ça » : pour un agenda source et un motif de titre, ignorer l'événement ou le qualifier avec une prestation par défaut.

- Nature : entity
- `agenda_source` (string, requis, 255 caractères au plus)
- `motif_titre` (string, requis, 160 caractères au plus)
- `action` (enum, requis, valeurs : ignorer, qualifier_avec_prestation)
- `active` (bool, requis, défaut `True`)
- relation `prestation_defaut` → `Prestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `regles_import`)
- contrainte : unique sur `owner_email`, `agenda_source`, `motif_titre` (nom `regle_import_unique`)
- Accès : portée owner ; champ propriétaire `owner_email` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Réglage de connexion : professionnel seul.

### TraceAgenda

Trace de chaque changement venu de l'agenda externe sur un RDV (créé, déplacé, supprimé) ou d'un conflit résolu : état avant et après. Jamais modifiée.

- Nature : log
- `type` (enum, requis, valeurs : cree, deplace, supprime, conflit_resolu)
- `avant` (json, requis, défaut `{}`)
- `apres` (json, requis, défaut `{}`)
- `date` (datetime, requis)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : CASCADE, accès inverse `traces_agenda`)
- Accès : portée parent ; suit la relation `rendez_vous` ; read : owner ; create : owner ; raison : Diagnostic de synchronisation : professionnel seul.

### ConflitAgenda

Conflit de synchronisation : le RDV a été modifié dans l'app ET dans l'agenda externe depuis la dernière synchronisation. Va dans « À traiter » ; jamais résolu en silence : l'utilisateur garde la version de l'app ou celle de l'agenda.

- Nature : entity
- `detecte_le` (datetime, requis)
- `version_app` (json, requis)
- `version_agenda` (json, requis)
- `choix` (enum, facultatif, valeurs : garder_app, garder_agenda)
- `resolu_le` (datetime, facultatif)
- relation `rendez_vous` → `RendezVous` (plusieurs vers un, à la suppression : CASCADE, accès inverse `conflits_agenda`)
- Accès : portée parent ; suit la relation `rendez_vous` ; read : owner ; create : owner ; update : owner ; raison : Professionnel seul.

### PeriodeTVA

Période de déclaration de TVA (module masqué en franchise). Calculée depuis les paiements affectés et encaissés (TVA collectée par taux), les achats validés et les frais de prestataires (TVA déductible et autoliquidée). Rend les montants à reporter sur la CA3 (mensuelle, trimestrielle) ou la CA12 (annuelle) sans prétendre la déposer. Déclarée : verrouillée, une correction passe sur la période suivante.

- Nature : entity
- `debut` (date, requis)
- `fin` (date, requis)
- `statut` (enum, requis, défaut `ouverte`, valeurs : ouverte, calculee, declaree, payee)
- `formulaire` (enum, requis, valeurs : CA3, CA12)
- `tva_collectee_par_taux` (json, requis, défaut `{}`)
- `tva_deductible_biens_services` (decimal, requis, défaut `0`)
- `tva_deductible_immobilisations` (decimal, requis, défaut `0`)
- `tva_autoliquidee` (decimal, requis, défaut `0`)
- `credit_reporte` (decimal, requis, défaut `0`)
- `montant_du` (decimal, requis, défaut `0`)
- `instantane_calcul` (json, requis, défaut `{}`)
- `declaree_le` (datetime, facultatif)
- `payee_le` (date, facultatif)
- contrainte : unique sur `owner_email`, `debut` (nom `periode_tva_unique`)
- contrainte : check sur `debut`, `fin` : `fin >= debut` (nom `periode_tva_dates`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.
- Cycle de vie : états de `statut` : ouverte, calculee, declaree, payee (initial `ouverte`)
  - transition ouverte, calculee → calculee par owner (action `POST /api/periodes-tva/{id}/calculer/`) ; effets : instantane:enregistrer
  - transition calculee → declaree par owner (action `POST /api/periodes-tva/{id}/declarer/`) ; effets : periode:verrouiller
  - transition declaree → payee par owner (action `POST /api/periodes-tva/{id}/payer/`)
  - gelé (plus aucune modification) dans : `declaree`, `payee`

### SeuilTVA

Seuils de franchise en base de TVA par année et nature d'activité, liste commune éditée par un administrateur ; jamais codés en dur. Chargés à l'installation depuis la source officielle (même principe que le barème kilométrique).

- Nature : reference
- `annee` (int, requis, minimum 2000)
- `nature_activite` (enum, requis, défaut `prestations_services`, valeurs : prestations_services, ventes)
- `seuil_franchise` (decimal, requis, minimum 0)
- `seuil_majore` (decimal, facultatif, minimum 0)
- `source` (url, requis)
- contrainte : unique sur `annee`, `nature_activite` (nom `seuil_tva_unique`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Liste commune lue par tous ; seuls les administrateurs la modifient.

### ChargeFixe

Charge fixe du professionnel (assurance, téléphone, logiciel, cotisations, formation, loyer, matériel amorti…). Matériel amorti : montant réparti sur la durée d'amortissement. Cotisations en micro-entreprise : soit un montant, soit un taux du CA. Répartie sur les RDV au prorata du temps pour la rentabilité.

- Nature : entity
- `libelle` (string, requis, 160 caractères au plus)
- `categorie` (enum, requis, valeurs : assurance, telephone, logiciel, cotisations, formation, loyer, materiel_amorti, autre)
- `montant` (decimal, facultatif, minimum 0)
- `taux_ca_pct` (decimal, facultatif, minimum 0, maximum 100)
- `periodicite` (enum, requis, défaut `mensuelle`, valeurs : mensuelle, trimestrielle, annuelle, ponctuelle)
- `taux_tva` (enum, requis, défaut `20`, valeurs : 20, 10, 5.5, 0)
- `active` (bool, requis, défaut `True`)
- `duree_amortissement_annees` (int, facultatif, minimum 1)
- `date_debut` (date, facultatif)
- contrainte : check sur `categorie`, `duree_amortissement_annees` : `categorie <> 'materiel_amorti' OR duree_amortissement_annees >= 1` (nom `charge_amortissement_duree`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Appartient au professionnel ; le comptable lit.

### CategoriePrestation

Catégorie de prestations du professionnel (ex. Soins visage, Épilation).

- Nature : reference
- `nom` (string, requis, 80 caractères au plus)
- `ordre` (int, requis, défaut `0`, minimum 0)
- relation `import_origine` → `Import` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `categories_creees`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Liste propre au professionnel ; lecture par le comptable.

### VariantePrestation

Variante d'une prestation (ex. « 30 min », « 60 min ») avec sa durée, son prix et, au besoin, sa propre recette.

- Nature : entity
- `libelle` (string, requis, 60 caractères au plus)
- `duree_minutes` (int, requis, minimum 1)
- `prix_ttc` (decimal, requis, minimum 0)
- `active` (bool, requis, défaut `True`)
- `archivee` (bool, requis, défaut `False`)
- relation `prestation` → `Prestation` (plusieurs vers un, à la suppression : CASCADE, accès inverse `variantes`)
- relation `import_origine` → `Import` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `variantes_creees`)
- Accès : portée parent ; suit la relation `prestation` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; update : owner ; delete : owner ; raison : Suit la prestation.

### HistoriquePrix

Journal des prix d'une prestation ou d'une variante : une ligne par changement de prix ou de TVA.

- Nature : log
- `prix_ttc` (decimal, requis, minimum 0)
- `taux_tva` (enum, requis, valeurs : 20, 10, 5.5, 0)
- `date_effet` (datetime, requis)
- `modifie_par` (email, requis)
- `rdv_futurs_mis_a_jour` (bool, requis, défaut `False`)
- relation `prestation` → `Prestation` (plusieurs vers un, à la suppression : CASCADE, accès inverse `historique_prix`)
- relation `variante` → `VariantePrestation` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `historique_prix`)
- Accès : portée parent ; suit la relation `prestation` ; partages par `PartageComptable` ; read : owner, share:comptable ; create : owner ; raison : Journal visible du comptable ; jamais modifié ni supprimé.

### Import

Import de prestations, clients ou articles : dépôt, analyse, correspondance des colonnes, aperçu, application, annulation.

- Nature : entity
- `objet` (enum, requis, valeurs : prestations, clients, articles)
- `source` (enum, requis, valeurs : csv, excel, copier_coller, modeles_metier, historique_agenda, export_plateforme, vcard, export_pro_domicile)
- `fichier` (storage_file, facultatif, 10485760 octets au plus, types acceptés : text/csv, application/vnd.openxmlformats-officedocument.spreadsheetml.sheet, application/vnd.ms-excel, text/vcard, text/plain) — chemin d'un fichier déposé dans le service storage
- `contenu_colle` (text, facultatif)
- `correspondance` (json, requis, défaut `{}`)
- `apercu` (json, requis, défaut `{}`)
- `statut` (enum, requis, défaut `depose`, valeurs : depose, analyse, a_valider, applique, annule)
- `rapport` (json, requis, défaut `{}`)
- `cree_le` (datetime, requis)
- `applique_le` (datetime, facultatif)
- `annule_le` (datetime, facultatif)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Imports du professionnel seul.
- Cycle de vie : états de `statut` : depose, analyse, a_valider, applique, annule (initial `depose`)
  - transition depose, a_valider → analyse par owner (action `POST /api/imports/{id}/analyser/`)
  - transition analyse → a_valider par owner (action `job:analyser_import`)
  - transition a_valider → analyse par owner (action `PUT /api/imports/{id}/correspondance/`)
  - transition a_valider → applique par owner (action `POST /api/imports/{id}/appliquer/`)
  - transition depose, a_valider, applique → annule par owner (action `POST /api/imports/{id}/annuler/`)
  - gelé (plus aucune modification) dans : `annule`

### CorrespondanceMemorisee

Correspondance des colonnes retenue pour une source et un objet ; reprise au prochain import de la même source.

- Nature : reference
- `source` (enum, requis, valeurs : csv, excel, copier_coller, modeles_metier, historique_agenda, export_plateforme, vcard, export_pro_domicile)
- `objet` (enum, requis, valeurs : prestations, clients, articles)
- `correspondance` (json, requis)
- contrainte : unique sur `owner_email`, `source`, `objet` (nom `une_correspondance_par_source_et_objet`)
- Accès : portée owner ; champ propriétaire `owner_email` ; partages par `PartageComptable` ; read : owner ; create : owner ; update : owner ; delete : owner ; raison : Réglage d'import du professionnel seul.

### TypeConnecteur

Catalogue commun des connecteurs (paiement, agenda, import) : capacités, champs de configuration, moyens d'affectation, guide d'aide.

- Nature : reference
- `slug` (string, requis, unique, 60 caractères au plus, motif `^[a-z0-9_]+$`)
- `nom` (string, requis, 80 caractères au plus)
- `categorie` (enum, requis, valeurs : paiement, agenda, import, autre)
- `statut` (enum, requis, défaut `bientot`, valeurs : disponible, bientot, retire)
- `capacites` (json, requis, défaut `{}`)
- `champs_configuration` (json, requis, défaut `[]`)
- `moyens_affectation` (json, requis, défaut `[]`)
- `ordre` (int, requis, défaut `0`)
- relation `guide` → `ArticleAide` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `connecteurs_guides`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Catalogue commun lu par tous ; seuls les administrateurs le modifient.

### ArticleAide

Article de l'aide (premiers pas, guide de connecteur, comprendre les chiffres, FAQ, dépannage) en sections markdown ordonnées avec ancres.

- Nature : reference
- `slug` (string, requis, unique, 80 caractères au plus, motif `^[a-z0-9-]+$`)
- `titre` (string, requis, 150 caractères au plus)
- `categorie` (enum, requis, valeurs : premiers_pas, connecteur, comprendre_les_chiffres, faq, depannage)
- `sections` (json, requis, défaut `[]`)
- `mots_cles` (string, facultatif, 300 caractères au plus)
- `version` (int, requis, défaut `1`, minimum 1)
- `mis_a_jour_le` (datetime, requis)
- `publie` (bool, requis, défaut `False`)
- relation `connecteur` → `TypeConnecteur` (plusieurs vers un, à la suppression : SET_NULL, accès inverse `articles`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Aide commune lue par tous (comptable compris) ; seuls les administrateurs l'écrivent. Un article non publié n'est lu que par les administrateurs.

### IllustrationAide

Illustration d'un article d'aide (fichier déposé dans le service storage).

- Nature : entity
- `fichier` (storage_file, requis, 5242880 octets au plus, types acceptés : image/png, image/jpeg, image/webp, image/gif) — chemin d'un fichier déposé dans le service storage
- `legende` (string, facultatif, 200 caractères au plus)
- `ordre` (int, requis, défaut `0`)
- relation `article` → `ArticleAide` (plusieurs vers un, à la suppression : CASCADE, accès inverse `illustrations`)
- Accès : portée global ; read : member ; create : group:admins ; update : group:admins ; delete : group:admins ; raison : Suit l'aide commune.

Ne jamais modéliser utilisateurs, rôles ou permissions : ils viennent de Keycloak (jeton).

## 5. API

### webhooks

Points d'entrée appelés par les prestataires de paiement (pas par un utilisateur).

- `POST /api/webhooks/stripe/{jeton}/` — traitement propre sur `Paiement` : Reçoit les événements Stripe d'UNE connexion, identifiée par le jeton de l'adresse (une adresse par connexion, que le professionnel colle dans Stripe). Jeton inconnu ou connexion non Stripe → 404 sans détail. Vérifie la signature avec le secret de webhook de cette connexion, ignore un identifiant d'événement déjà traité (idempotent), écrit le Paiement par l'adaptateur Stripe pour le professionnel de la connexion, puis lance le rapprochement. 400 si signature invalide. — ROUTE PUBLIQUE (sans jeton) ; authentification hmac_signature, appelant stripe, clé : Connexion.secret_webhook de la connexion désignée par Connexion.jeton_webhook (jeton de l'adresse) (Appelé par Stripe, pas par un utilisateur ; chaque professionnel a son propre compte Stripe, donc son propre secret de signature.) ; corps reçu : id (string), data (json), type (string) ; réponse : recu (bool) ; étapes : db_query (Trouver la Connexion stripe par jeton_webhook ; sinon 404) → auth_check (Vérifier l'en-tête Stripe-Signature (HMAC, tolérance d'horodatage) avec le secret de cette connexion ; sinon 400) → db_query (Événement déjà dans EvenementWebhook ? alors répondre 200 sans rien faire) → db_write (Enregistrer l'événement, écrire ou mettre à jour le statut du Paiement (adaptateur Stripe) pour le propriétaire de la connexion, chaîner l'empreinte) → enqueue_job (Lancer rapprocher pour ce paiement) → serialize (200 {recu: true})

### rendez_vous

Actions sur un rendez-vous liées à l'argent.

- `POST /api/rdv/{id}/lien-paiement/` — traitement propre sur `RendezVous` : Crée un lien de paiement Stripe pour ce RDV (avance ou solde), avec l'identifiant et le code de référence du RDV dans les métadonnées ; la nature (arrhes/acompte, arrhes par défaut) est écrite sur la page de paiement. Refusé si le RDV est clôturé ou annulé, ou sans connexion Stripe connectée. — corps reçu : nature (enum), montant (decimal), envoyer_email (bool) ; réponse : url (url), nature (enum), montant (decimal) ; étapes : auth_check (Propriétaire du RDV) → validate (Statut ni cloture ni annule ; montant > 0 ; nature arrhes|acompte|solde (défaut arrhes pour une avance)) → external_call (Stripe : créer le lien avec metadata rdv_id, code_reference, nature) → notify (Email au client si demandé) → serialize (URL du lien)
- `GET /api/rdv/` — liste sur `RendezVous` : Liste des rendez-vous. Pour l'agenda (semaine/jour) et les listes. — paramètres : du (date), au (date), statut (enum), client (int), page (int)
- `POST /api/rdv/` — création sur `RendezVous` : Création dans : rendez-vous.
- `GET /api/rdv/{id}/` — lecture sur `RendezVous` : Détail d'un élément : rendez-vous.
- `PATCH /api/rdv/{id}/` — modification sur `RendezVous` : Modification d'un élément : rendez-vous.
- `DELETE /api/rdv/{id}/` — suppression sur `RendezVous` : Suppression d'un élément : rendez-vous.
- `POST /api/rdv/{id}/lignes/` — création sur `LigneRdv` : Ajoute une prestation au RDV : prix (canal sinon prestation) et TVA figés. Refusé si le RDV est clôturé.
- `PATCH /api/lignes-rdv/{id}/` — modification sur `LigneRdv` : Modifie quantité ou remise d'une ligne. Refusé si le RDV est clôturé.
- `DELETE /api/lignes-rdv/{id}/` — suppression sur `LigneRdv` : Retire une ligne. Refusé si le RDV est clôturé.
- `POST /api/rdv/{id}/qualifier/` — traitement propre sur `RendezVous` : Qualifie un RDV importé : client, adresse, prestations ; option « toujours comme ça » qui crée une RegleImport. — corps reçu : toujours (bool)
- `POST /api/rdv/{id}/ignorer/` — traitement propre sur `RendezVous` : Ignore un événement importé (statut ignore) ; option « toujours comme ça » qui crée une RegleImport. — corps reçu : toujours (bool)
- `POST /api/rdv/{id}/confirmer/` — traitement propre sur `RendezVous` : Passe le RDV à confirmé.
- `POST /api/rdv/{id}/effectuer/` — traitement propre sur `RendezVous` : Marque le RDV effectué.
- `POST /api/rdv/{id}/non-honore/` — traitement propre sur `RendezVous` : Marque le RDV non honoré (client absent).
- `GET /api/rdv/{id}/cloture/` — traitement propre sur `RendezVous` : Prépare l'écran de clôture : lignes, sorties de stock proposées, avance payée, bons utilisables, reste à payer, paiements candidats. — réponse : lignes (json), avance_payee (decimal), reste_a_payer (decimal), sorties_stock (json), paiements_candidats (json)
- `POST /api/rdv/{id}/cloturer/` — traitement propre sur `RendezVous` : Clôture en un geste (depuis prevu, confirme ou effectue) : lignes définitives, sorties de stock, paiement saisi ou rattaché, bons utilisés, avance déduite, facture si le module est actif. Tout ou rien. — corps reçu : bons (json), lignes (json), facturer (bool), paiement (json), sorties_stock (json) ; réponse : statut (enum), facture (int), reste_a_payer (decimal) ; étapes : auth_check (Propriétaire) → validate (Statut prevu|confirme|effectue ; sommes cohérentes ; bons au solde suffisant) → db_write (Une transaction : lignes, MouvementStock sortie_rdv, Paiement/Affectation, UtilisationBon, statut cloture) → custom (Facture brouillon si module actif et demandé) → serialize (RDV clôturé)
- `POST /api/rdv/{id}/rouvrir/` — traitement propre sur `RendezVous` : Rouvre un RDV clôturé : motif obligatoire, ReouvertureRdv avec l'état avant, mouvements de stock inverses. — corps reçu : motif (string)
- `POST /api/rdv/{id}/annuler/` — traitement propre sur `Annulation` : Annule un RDV : l'app propose l'issue de l'avance (remboursée, conservée, reportée, restituée au double) ; l'utilisateur confirme. Report : l'affectation passe au nouveau RDV sans nouveau paiement. — corps reçu : motif (string), initiative (enum), nouveau_rdv (int), issue_avance (enum) ; réponse : annulation (int), issue_proposee (enum)
- `GET /api/rdv/{id}/annulation-proposee/` — traitement propre sur `Annulation` : Issue proposée de l'avance pour une annulation (selon nature, délai et initiative), sans rien écrire. — paramètres : initiative (enum, requis) ; réponse : montant (decimal), issue_proposee (enum), dans_delai_sans_frais (bool)
- `GET /api/reservations-payees/` — liste sur `Annulation` : Avances par état : à recevoir, reçues, conservées, remboursées, reportées. — paramètres : etat (enum), page (int)

### paiements

Saisie et consultation des paiements.

- `POST /api/paiements/manuel/` — création sur `Paiement` : Saisie d'un paiement espèces, chèque, virement, Lydia ou PayPal. Depuis l'écran d'un RDV (rendez_vous fourni), l'affectation est créée directement (méthode saisie_depuis_rdv). Une correction est un nouveau paiement de signe inverse pointant le paiement corrigé. — corps reçu : moyen (enum), nature (enum), corrige (int), libelle (string), rendez_vous (int), montant_brut (decimal), date_encaissement (datetime) ; réponse : id (int), affectations (json), empreinte_chainage (string) ; étapes : validate (moyen parmi especes, cheque, virement, lydia, paypal, autre ; montant non nul) → db_write (Créer le Paiement (source manuel, identifiant externe généré), chaîner l'empreinte) → db_write (Si rendez_vous fourni : créer l'Affectation validée) → enqueue_job (Sinon lancer rapprocher) → serialize (Paiement créé)
- `GET /api/paiements/` — liste sur `Paiement` : Liste des paiements du professionnel (ou du professionnel qui a invité le comptable). — paramètres : source (enum), nature (enum), statut (enum), non_affectes (bool), du (date), au (date), page (int)
- `GET /api/paiements/{id}/` — lecture sur `Paiement` : Détail d'un paiement et de ses affectations (méthode, raison, score).
- `GET /api/paiements/verifier-chaine/` — traitement propre sur `Paiement` : Vérifie le chaînage des empreintes de tous les paiements du professionnel et signale le premier maillon rompu. — réponse : intacte (bool), rupture_apres (int)

### affectations

Validation des rapprochements paiement ↔ RDV (« À traiter »).

- `GET /api/affectations/a-traiter/` — liste sur `Affectation` : Suggestions de rapprochement non validées seulement (sous-ensemble de GET /api/a-traiter/, utilisé par l'écran Rapprochement). — paramètres : page (int)
- `POST /api/affectations/{id}/valider/` — traitement propre sur `Affectation` : Valide une suggestion de rapprochement (validee, validee_le). Refusé si le RDV est clôturé ou si la somme affectée dépasse le montant du paiement. — réponse : id (int), validee (bool) ; étapes : auth_check (Propriétaire) → validate (Non déjà rejetée ; total affecté ≤ montant du paiement ; RDV non clôturé) → db_write (validee = vrai, validee_le = maintenant) → serialize (Affectation)
- `POST /api/affectations/{id}/rejeter/` — traitement propre sur `Affectation` : Rejette une suggestion : elle est marquée rejetee_le (gardée pour le diagnostic) et le paiement revient à « non affecté » ; le même RDV n'est plus reproposé pour ce paiement. — réponse : id (int) ; étapes : auth_check (Propriétaire) → validate (Non validée) → db_write (rejetee_le = maintenant) → serialize (Affectation)
- `POST /api/affectations/` — création sur `Affectation` : Affectation manuelle (méthode manuelle) ou répartition d'un versement de plateforme sur plusieurs RDV (part et commission de chacun).
- `GET /api/rapprochement/` — traitement propre sur `Affectation` : Écran de rapprochement : paiements non affectés à gauche, RDV candidats notés à droite (score, raisons). — paramètres : page (int) ; réponse : candidats (json), paiements (json)
- `GET /api/diagnostic-sources/` — traitement propre sur `Affectation` : Diagnostic par source : part des paiements affectés par méthode (lien, saisie, code, score, manuelle). — réponse : par_source (json)

### factures

Factures et avoirs (module désactivable).

- `POST /api/factures/{id}/emettre/` — traitement propre sur `Facture` : Émet une facture brouillon : attribue le numéro suivant de la séquence continue (verrou, sans trou), fige les totaux, génère le PDF dans storage, envoie l'email au client si demandé (statut envoyee). Refusé si le module factures est désactivé. — corps reçu : envoyer_email (bool) ; réponse : pdf (storage_file), numero (string), statut (enum) ; étapes : auth_check (Propriétaire) → validate (Module factures actif ; statut brouillon (ou emise pour un simple envoi)) → db_write (Numéro suivant sous verrou (select for update), statut emise) → custom (Générer le PDF et le déposer dans storage) → notify (Email au client avec le PDF si envoyer_email) → serialize (Facture)
- `GET /api/factures/` — liste sur `Facture` : Liste des factures. Modification refusée dès que la facture est émise. — paramètres : statut (enum), type (enum), page (int)
- `POST /api/factures/` — création sur `Facture` : Création dans : factures.
- `GET /api/factures/{id}/` — lecture sur `Facture` : Détail d'un élément : factures.
- `PATCH /api/factures/{id}/` — modification sur `Facture` : Modification d'un élément : factures.
- `POST /api/factures/{id}/avoir/` — traitement propre sur `Facture` : Crée l'avoir d'une facture émise (brouillon à émettre). — réponse : avoir (int)

### stock

Stock : achats, articles, mouvements (module activable).

- `POST /api/achats/{id}/valider/` — traitement propre sur `Achat` : Valide un achat brouillon : crée un MouvementStock entree_achat par ligne (quantité × facteur de conversion, coût unitaire HT = prix HT / facteur), recalcule le CUMP de chaque article, fige l'achat. Refusé si le module stock est désactivé ou si l'achat n'a aucune ligne. — réponse : id (int), statut (enum), mouvements (json) ; étapes : auth_check (Propriétaire) → validate (Module stock actif ; statut brouillon ; au moins une ligne) → db_write (Mouvements d'entrée, statut valide (une transaction)) → serialize (Achat et mouvements créés)
- `GET /api/rdv/{id}/sorties-stock-proposees/` — traitement propre sur `MouvementStock` : Sorties de stock proposées pour la clôture d'un RDV, d'après la recette de chaque prestation × quantité des lignes ; modifiables par l'utilisateur avant validation de la clôture (qui crée les mouvements sortie_rdv). — réponse : sorties (json) ; étapes : auth_check (Propriétaire du RDV) → db_query (Lignes du RDV × LigneRecette) → transform (Quantités en unité d'usage, coût au CUMP courant) → serialize (Liste {article, quantite, cout_unitaire_ht})
- `GET /api/fournisseurs/` — liste sur `Fournisseur` : Liste des fournisseurs. — paramètres : page (int)
- `POST /api/fournisseurs/` — création sur `Fournisseur` : Création dans : fournisseurs.
- `PATCH /api/fournisseurs/{id}/` — modification sur `Fournisseur` : Modification d'un élément : fournisseurs.
- `DELETE /api/fournisseurs/{id}/` — suppression sur `Fournisseur` : Suppression d'un élément : fournisseurs.
- `GET /api/articles/` — liste sur `Article` : Liste des articles. Avec quantité en stock et CUMP calculés. — paramètres : sous_seuil (bool), page (int)
- `POST /api/articles/` — création sur `Article` : Création dans : articles.
- `GET /api/articles/{id}/` — lecture sur `Article` : Détail d'un élément : articles.
- `PATCH /api/articles/{id}/` — modification sur `Article` : Modification d'un élément : articles.
- `DELETE /api/articles/{id}/` — suppression sur `Article` : Suppression d'un élément : articles.
- `GET /api/achats/` — liste sur `Achat` : Liste des achats. Modification et suppression refusées une fois validé. — paramètres : page (int)
- `POST /api/achats/` — création sur `Achat` : Création dans : achats.
- `GET /api/achats/{id}/` — lecture sur `Achat` : Détail d'un élément : achats.
- `PATCH /api/achats/{id}/` — modification sur `Achat` : Modification d'un élément : achats.
- `DELETE /api/achats/{id}/` — suppression sur `Achat` : Suppression d'un élément : achats.
- `POST /api/lignes-achat/` — création sur `LigneAchat` : Création dans : lignes d'achat.
- `PATCH /api/lignes-achat/{id}/` — modification sur `LigneAchat` : Modification d'un élément : lignes d'achat.
- `DELETE /api/lignes-achat/{id}/` — suppression sur `LigneAchat` : Suppression d'un élément : lignes d'achat.
- `GET /api/mouvements-stock/` — liste sur `MouvementStock` : Mouvements de stock. — paramètres : article (int), type (enum), page (int)
- `POST /api/inventaires/` — traitement propre sur `MouvementStock` : Saisie d'inventaire : pour chaque article compté, crée un mouvement ajustement_inventaire de l'écart. — corps reçu : comptages (json) ; réponse : mouvements (json)

### deplacements

Déplacements : trajets, véhicules, risques, incidents, soirées (module activable).

- `POST /api/trajets/recalculer/` — traitement propre sur `Trajet` : Recalcule les trajets d'une journée (tournée domicile → RDV → … → domicile) et lance la tâche calculer_trajets. — corps reçu : date (date) ; réponse : job (string) ; étapes : auth_check (Propriétaire) → validate (Module déplacements actif) → enqueue_job (calculer_trajets pour cette date) → serialize (Identifiant de tâche)
- `GET /api/risques/mensuel/` — traitement propre sur `Risque` : Risque mensuel : probabilité d'au moins un incident sur les trajets prévus du mois, 1 − Π(1 − p_i), par risque et au total. — paramètres : mois (string, requis) ; réponse : total (decimal), par_risque (json)
- `POST /api/incidents/` — création sur `Incident` : Déclare un incident ; la réponse propose la probabilité recalibrée du risque (sans l'appliquer). — corps reçu : date (datetime), piece (storage_file), risque (int), trajet (int), montant_reel (decimal), jours_immobilisation_reels (decimal) ; réponse : id (int), probabilite_actuelle (decimal), probabilite_proposee (decimal) ; étapes : validate (Risque du professionnel) → db_write (Créer l'Incident) → transform (Calculer recalibrage_risque) → serialize (Incident + proposition)
- `POST /api/risques/{id}/recalibrer/` — traitement propre sur `Risque` : Applique la probabilité recalibrée proposée, si l'utilisateur l'accepte. — corps reçu : probabilite (decimal) ; réponse : id (int), probabilite (decimal) ; étapes : auth_check (Propriétaire) → validate (0 ≤ probabilite ≤ 1) → db_write (Mettre à jour Risque.probabilite) → enqueue_job (calculer_trajets des RDV à venir) → serialize (Risque)
- `POST /api/soirees/` — création sur `SoireeDeclaree` : Déclare une soirée en un geste depuis l'accueil (heure de fin, par défaut maintenant) ; les trajets du lendemain matin sont recalculés comme « lendemain de soirée ». — corps reçu : fin_le (datetime) ; réponse : id (int) ; étapes : db_write (Créer la SoireeDeclaree) → enqueue_job (calculer_trajets du lendemain) → serialize (Soirée)
- `GET /api/vehicules/` — liste sur `Vehicule` : Liste des véhicules. — paramètres : page (int)
- `POST /api/vehicules/` — création sur `Vehicule` : Création dans : véhicules.
- `PATCH /api/vehicules/{id}/` — modification sur `Vehicule` : Modification d'un élément : véhicules.
- `DELETE /api/vehicules/{id}/` — suppression sur `Vehicule` : Suppression d'un élément : véhicules.
- `GET /api/trajets/` — liste sur `Trajet` : Trajets (tournées) avec coût certain et coût de risque. — paramètres : du (date), au (date), page (int)
- `PATCH /api/trajets/{id}/` — modification sur `Trajet` : Corrige les km d'un trajet à la main (méthode saisie).
- `GET /api/risques/` — liste sur `Risque` : Liste des risques. — paramètres : page (int)
- `POST /api/risques/` — création sur `Risque` : Création dans : risques.
- `PATCH /api/risques/{id}/` — modification sur `Risque` : Modification d'un élément : risques.
- `DELETE /api/risques/{id}/` — suppression sur `Risque` : Suppression d'un élément : risques.
- `POST /api/risques/simuler/` — traitement propre sur `Risque` : Simulateur : coût de risque et risque mensuel pour des paramètres modifiés, sans rien écrire. — corps reçu : mois (string), risques (json) ; réponse : cout_mensuel (decimal), probabilite_mensuelle (decimal)
- `GET /api/incidents/` — liste sur `Incident` : Incidents déclarés. — paramètres : page (int)

### referentiels

Listes communes : métiers, prestations modèles, barème kilométrique, seuils de TVA. Lecture pour tous, écriture réservée au groupe admins.

- `GET /api/metiers/` — liste sur `Metier` : Liste des métiers. — paramètres : page (int)
- `POST /api/metiers/` — création sur `Metier` : Création dans : métiers. — réservé aux groupes admins
- `GET /api/metiers/{id}/` — lecture sur `Metier` : Détail d'un élément : métiers.
- `PATCH /api/metiers/{id}/` — modification sur `Metier` : Modification d'un élément : métiers. — réservé aux groupes admins
- `DELETE /api/metiers/{id}/` — suppression sur `Metier` : Suppression d'un élément : métiers. — réservé aux groupes admins
- `GET /api/modeles-prestation/` — liste sur `ModelePrestation` : Liste des prestations modèles. — paramètres : metier (int), page (int)
- `POST /api/modeles-prestation/` — création sur `ModelePrestation` : Création dans : prestations modèles. — réservé aux groupes admins
- `GET /api/modeles-prestation/{id}/` — lecture sur `ModelePrestation` : Détail d'un élément : prestations modèles.
- `PATCH /api/modeles-prestation/{id}/` — modification sur `ModelePrestation` : Modification d'un élément : prestations modèles. — réservé aux groupes admins
- `DELETE /api/modeles-prestation/{id}/` — suppression sur `ModelePrestation` : Suppression d'un élément : prestations modèles. — réservé aux groupes admins
- `GET /api/bareme-km/` — liste sur `BaremeKm` : Liste des lignes du barème kilométrique. — paramètres : annee (int), page (int)
- `POST /api/bareme-km/` — création sur `BaremeKm` : Création dans : lignes du barème kilométrique. — réservé aux groupes admins
- `GET /api/bareme-km/{id}/` — lecture sur `BaremeKm` : Détail d'un élément : lignes du barème kilométrique.
- `PATCH /api/bareme-km/{id}/` — modification sur `BaremeKm` : Modification d'un élément : lignes du barème kilométrique. — réservé aux groupes admins
- `DELETE /api/bareme-km/{id}/` — suppression sur `BaremeKm` : Suppression d'un élément : lignes du barème kilométrique. — réservé aux groupes admins
- `GET /api/seuils-tva/` — liste sur `SeuilTVA` : Liste des seuils de TVA. — paramètres : annee (int), page (int)
- `POST /api/seuils-tva/` — création sur `SeuilTVA` : Création dans : seuils de TVA. — réservé aux groupes admins
- `GET /api/seuils-tva/{id}/` — lecture sur `SeuilTVA` : Détail d'un élément : seuils de TVA.
- `PATCH /api/seuils-tva/{id}/` — modification sur `SeuilTVA` : Modification d'un élément : seuils de TVA. — réservé aux groupes admins
- `DELETE /api/seuils-tva/{id}/` — suppression sur `SeuilTVA` : Suppression d'un élément : seuils de TVA. — réservé aux groupes admins

### profil

Profil du professionnel, assistant de démarrage, partage avec le comptable.

- `GET /api/profil/` — lecture sur `ProfilPro` : Profil du professionnel connecté (ou de celui qui a invité le comptable, sans les réglages de connexion).
- `PUT /api/profil/` — remplacement sur `ProfilPro` : Crée ou met à jour le profil. À la création : canaux de vente et risques modèles du professionnel. Changer de métier ne crée ni ne modifie aucune prestation.
- `GET /api/profil/prestations-proposees/` — traitement propre sur `ModelePrestation` : Prestations modèles des métiers du profil, à cocher ; marque celles déjà copiées (via modele_origine). N'écrit rien. — réponse : modeles (json)
- `GET /api/partages-comptable/` — liste sur `PartageComptable` : Liste des invitations de comptable. — paramètres : page (int)
- `POST /api/partages-comptable/` — création sur `PartageComptable` : Création dans : invitations de comptable.
- `PATCH /api/partages-comptable/{id}/` — modification sur `PartageComptable` : Modification d'un élément : invitations de comptable.
- `DELETE /api/partages-comptable/{id}/` — suppression sur `PartageComptable` : Suppression d'un élément : invitations de comptable.

### clients

Clients, adresses et fiches santé.

- `GET /api/clients/` — liste sur `Client` : Liste des clients. Le comptable ne reçoit jamais le champ notes. — paramètres : recherche (string), archive (bool), page (int)
- `POST /api/clients/` — création sur `Client` : Création dans : clients.
- `GET /api/clients/{id}/` — lecture sur `Client` : Détail d'un élément : clients.
- `PATCH /api/clients/{id}/` — modification sur `Client` : Modification d'un élément : clients.
- `DELETE /api/clients/{id}/` — suppression sur `Client` : Suppression d'un élément : clients.
- `GET /api/clients/{id}/synthese/` — traitement propre sur `Client` : Fiche client : historique des RDV, CA, marge, impayés. — réponse : ca (decimal), rdv (json), marge (decimal), impayes (decimal)
- `GET /api/clients/{id}/adresses/` — liste sur `AdresseClient` : Adresses d'un client.
- `POST /api/clients/{id}/adresses/` — création sur `AdresseClient` : Ajoute une adresse ; lance le géocodage ; une seule adresse par défaut.
- `PATCH /api/adresses/{id}/` — modification sur `AdresseClient` : Modifie une adresse ; regéocode si l'adresse change ; une seule par défaut.
- `DELETE /api/adresses/{id}/` — suppression sur `AdresseClient` : Supprime une adresse non utilisée par un RDV.
- `GET /api/clients/{id}/fiche-sante/` — lecture sur `FicheSante` : Fiche santé du client : professionnel seul (404 pour le comptable), jamais incluse dans un export.
- `PUT /api/clients/{id}/fiche-sante/` — remplacement sur `FicheSante` : Crée ou modifie la fiche santé : refusé sans consentement explicite daté, ou si aucun métier du profil n'a « données de santé possibles ».

### prestations

Prestations, prix par canal, recettes, canaux de vente.

- `GET /api/prestations/` — liste sur `Prestation` : Liste des prestations. — paramètres : active (bool), page (int)
- `POST /api/prestations/` — création sur `Prestation` : Création dans : prestations.
- `GET /api/prestations/{id}/` — lecture sur `Prestation` : Détail d'un élément : prestations.
- `PATCH /api/prestations/{id}/` — modification sur `Prestation` : Modifie une prestation. Un changement de prix ou de TVA crée une ligne d'historique ; rdv_futurs_suivent (défaut faux) dit si les RDV futurs non clôturés suivent ; les RDV passés ne changent jamais. — corps reçu : rdv_futurs_suivent (bool)
- `DELETE /api/prestations/{id}/` — suppression sur `Prestation` : Supprime une prestation jamais utilisée dans un RDV ; sinon refus (409) qui propose l'archivage.
- `POST /api/prestations/depuis-modeles/` — traitement propre sur `Prestation` : Crée les prestations cochées depuis des modèles (copie ; elles deviennent celles du professionnel). Ne modifie aucune prestation existante. — corps reçu : modeles (json) ; réponse : creees (json)
- `GET /api/prestations/{id}/cout-de-revient/` — traitement propre sur `Prestation` : Coût de revient en direct et sa décomposition (matières ligne à ligne, temps). — réponse : total (decimal), detail (json)
- `GET /api/prix-canal/` — liste sur `PrixCanal` : Liste des prix par canal. — paramètres : prestation (int), page (int)
- `POST /api/prix-canal/` — création sur `PrixCanal` : Création dans : prix par canal.
- `PATCH /api/prix-canal/{id}/` — modification sur `PrixCanal` : Modification d'un élément : prix par canal.
- `DELETE /api/prix-canal/{id}/` — suppression sur `PrixCanal` : Suppression d'un élément : prix par canal.
- `GET /api/recettes/` — liste sur `LigneRecette` : Liste des lignes de recette. — paramètres : prestation (int), page (int)
- `POST /api/recettes/` — création sur `LigneRecette` : Création dans : lignes de recette.
- `PATCH /api/recettes/{id}/` — modification sur `LigneRecette` : Modification d'un élément : lignes de recette.
- `DELETE /api/recettes/{id}/` — suppression sur `LigneRecette` : Suppression d'un élément : lignes de recette.
- `GET /api/canaux/` — liste sur `CanalVente` : Liste des canaux de vente. — paramètres : page (int)
- `POST /api/canaux/` — création sur `CanalVente` : Création dans : canaux de vente.
- `PATCH /api/canaux/{id}/` — modification sur `CanalVente` : Modification d'un élément : canaux de vente.
- `DELETE /api/canaux/{id}/` — suppression sur `CanalVente` : Suppression d'un élément : canaux de vente.
- `GET /api/categories-prestation/` — liste sur `CategoriePrestation` : Liste des catégories de prestations. — paramètres : page (int)
- `POST /api/categories-prestation/` — création sur `CategoriePrestation` : Création dans : catégories de prestations.
- `PATCH /api/categories-prestation/{id}/` — modification sur `CategoriePrestation` : Modification d'un élément : catégories de prestations.
- `DELETE /api/categories-prestation/{id}/` — suppression sur `CategoriePrestation` : Supprime une catégorie ; ses prestations deviennent sans catégorie.
- `GET /api/prestations/{id}/variantes/` — liste sur `VariantePrestation` : Variantes d'une prestation. — paramètres : archivee (bool)
- `POST /api/prestations/{id}/variantes/` — création sur `VariantePrestation` : Ajoute une variante ; crée sa première ligne d'historique de prix.
- `PATCH /api/variantes/{id}/` — modification sur `VariantePrestation` : Modifie une variante. Un changement de prix ou de TVA crée une ligne d'historique ; rdv_futurs_suivent (défaut faux) dit si les RDV futurs non clôturés suivent ; les RDV passés ne changent jamais. — corps reçu : rdv_futurs_suivent (bool)
- `DELETE /api/variantes/{id}/` — suppression sur `VariantePrestation` : Supprime une variante jamais utilisée (avec sa recette propre) ; sinon refus (409) qui propose l'archivage.
- `POST /api/prestations/{id}/dupliquer/` — traitement propre sur `Prestation` : Duplique une prestation avec ses variantes, sa recette et ses prix par canal ; la copie s'appelle « … (copie) ». — réponse : prestation (int)
- `POST /api/prestations/{id}/archiver/` — traitement propre sur `Prestation` : Archive (ou désarchive) une prestation : elle disparaît des choix mais reste dans l'historique. — corps reçu : archivee (bool)
- `GET /api/prestations/{id}/historique-prix/` — liste sur `HistoriquePrix` : Historique des prix de la prestation et de ses variantes. — paramètres : page (int)

### agenda

Synchronisation des agendas externes : règles d'import, conflits, synchro manuelle.

- `GET /api/regles-import/` — liste sur `RegleImport` : Liste des règles d'import. — paramètres : page (int)
- `POST /api/regles-import/` — création sur `RegleImport` : Création dans : règles d'import.
- `PATCH /api/regles-import/{id}/` — modification sur `RegleImport` : Modification d'un élément : règles d'import.
- `DELETE /api/regles-import/{id}/` — suppression sur `RegleImport` : Suppression d'un élément : règles d'import.
- `GET /api/conflits-agenda/` — liste sur `ConflitAgenda` : Conflits non résolus. — paramètres : page (int)
- `POST /api/conflits-agenda/{id}/resoudre/` — traitement propre sur `ConflitAgenda` : Résout un conflit en gardant la version de l'app ou de l'agenda ; trace l'opération ; avec agenda_externe, « garder_app » ne réécrit jamais l'agenda. — corps reçu : choix (enum)
- `POST /api/agenda/synchroniser/` — traitement propre sur `Connexion` : Lance tout de suite sync_agendas pour les connexions d'agenda du professionnel. — réponse : job (string)

### connexions

Connexions aux sources (Stripe, SumUp, Google, Outlook, iCal, relevés). Secrets jamais rendus.

- `GET /api/connexions/` — liste sur `Connexion` : Liste des connexions. Montre l'état, la dernière synchro et le message d'erreur lisible ; jamais les secrets. — paramètres : page (int)
- `POST /api/connexions/` — création sur `Connexion` : Création dans : connexions.
- `PATCH /api/connexions/{id}/` — modification sur `Connexion` : Modification d'un élément : connexions.
- `DELETE /api/connexions/{id}/` — suppression sur `Connexion` : Suppression d'un élément : connexions.
- `POST /api/connexions/{id}/regenerer-jeton-webhook/` — traitement propre sur `Connexion` : Génère un nouveau jeton d'adresse de webhook ; l'ancienne adresse cesse de fonctionner. — réponse : adresse_webhook (url)
- `POST /api/connexions/{id}/tester/` — traitement propre sur `Connexion` : Teste la connexion et met à jour son état avec un message lisible. — réponse : etat (enum), message (string)
- `POST /api/imports/releve-plateforme/` — traitement propre sur `Paiement` : Importe un relevé CSV de plateforme (Wecasa) : un Paiement versement_plateforme par versement, sans doublon. — corps reçu : canal (int), fichier (storage_file) ; réponse : ignores (int), importes (int)
- `GET /api/connexions/{id}/diagnostic/` — traitement propre sur `Connexion` : Diagnostic sur 30 jours : nombre de paiements, part affectée automatiquement par méthode, raisons des échecs (sans_code, montant_different, plusieurs_candidats, payeur_inconnu, hors_fenetre) avec l'ancre d'aide qui corrige chacune. — réponse : guide (string), echecs (json), paiements (int), par_methode (json)

### bons_cadeaux

Bons cadeaux et attestations des plateformes.

- `GET /api/bons-cadeaux/` — liste sur `BonCadeau` : Liste des bons cadeaux. — paramètres : statut (enum), page (int)
- `POST /api/bons-cadeaux/` — création sur `BonCadeau` : Création dans : bons cadeaux.
- `GET /api/bons-cadeaux/{id}/` — lecture sur `BonCadeau` : Détail d'un élément : bons cadeaux.
- `PATCH /api/bons-cadeaux/{id}/` — modification sur `BonCadeau` : Modification d'un élément : bons cadeaux.
- `POST /api/bons-cadeaux/{id}/annuler/` — traitement propre sur `BonCadeau` : Annule un bon et crée le remboursement (paiement de signe inverse).
- `GET /api/attestations-plateforme/` — liste sur `AttestationPlateforme` : Liste des attestations de plateforme. Chaque ligne porte l'écart avec le total encaissé par l'app sur l'année. — paramètres : page (int)
- `POST /api/attestations-plateforme/` — création sur `AttestationPlateforme` : Création dans : attestations de plateforme.
- `PATCH /api/attestations-plateforme/{id}/` — modification sur `AttestationPlateforme` : Modification d'un élément : attestations de plateforme.

### tva

TVA (module masqué en franchise) : périodes, calcul, déclaration.

- `GET /api/periodes-tva/` — liste sur `PeriodeTVA` : Périodes de TVA (créées selon la périodicité du profil). — paramètres : page (int)
- `GET /api/periodes-tva/{id}/` — lecture sur `PeriodeTVA` : Détail d'une période avec les cases à reporter sur la CA3 ou la CA12 et la décomposition.
- `POST /api/periodes-tva/{id}/calculer/` — traitement propre sur `PeriodeTVA` : Calcule la période : TVA collectée depuis les paiements affectés et encaissés (par taux, au prorata des lignes de RDV, avance déduite du solde), TVA déductible (achats validés × taux récupérable), autoliquidation (frais de prestataires, fournisseurs étrangers), crédit reporté. Refusé si la période est déclarée. — réponse : cases (json), instantane (json), montant_du (decimal)
- `POST /api/periodes-tva/{id}/declarer/` — traitement propre sur `PeriodeTVA` : Marque la période déclarée et la verrouille (déclarée le). Ne dépose rien auprès de l'administration.
- `POST /api/periodes-tva/{id}/payer/` — traitement propre sur `PeriodeTVA` : Marque la période payée. — corps reçu : payee_le (date)
- `GET /api/tva/seuil-franchise/` — traitement propre sur `SeuilTVA` : CA de l'année comparé au seuil de franchise de l'année ; alerte au-delà de alerte_seuil_franchise_pct. — réponse : seuil (decimal), alerte (bool), ca_annee (decimal), pourcentage (decimal)

### rentabilite

Charges fixes, rentabilité, simulateur et explication de chaque chiffre.

- `GET /api/charges-fixes/` — liste sur `ChargeFixe` : Liste des charges fixes. — paramètres : page (int)
- `POST /api/charges-fixes/` — création sur `ChargeFixe` : Création dans : charges fixes.
- `PATCH /api/charges-fixes/{id}/` — modification sur `ChargeFixe` : Modification d'un élément : charges fixes.
- `DELETE /api/charges-fixes/{id}/` — suppression sur `ChargeFixe` : Suppression d'un élément : charges fixes.
- `GET /api/rentabilite/` — traitement propre sur `RendezVous` : Rentabilité par prestation, client, zone, jour de la semaine ou mois : CA, coût de revient, marge, taux horaire réel (trajets inclus), seuil de rentabilité. — paramètres : axe (enum, requis), du (date), au (date) ; réponse : lignes (json), totaux (json)
- `POST /api/rentabilite/simulation-prix/` — traitement propre sur `Prestation` : Simule la marge si le prix d'une prestation change, sur l'historique de la période, sans rien écrire. — corps reçu : prestation (int), nouveau_prix (decimal) ; réponse : marge_simulee (decimal), marge_actuelle (decimal)
- `GET /api/explications/{calcul}/{id}/` — traitement propre sur `RendezVous` : Décomposition de tout chiffre affiché (cout_de_revient_rdv, marge_rdv, cout_trajet, cout_risque_trajet, tva_periode, cout_matiere_prestation…) : termes, valeurs, formule, sources. — réponse : total (decimal), termes (json), formule (string)

### accueil

Accueil et liste « À traiter ».

- `GET /api/aujourdhui/` — traitement propre sur `RendezVous` : Accueil : tournée du jour ordonnée (RDV, trajets, km, temps), encaissé / attendu, compteur « À traiter ». — réponse : km (decimal), attendu (decimal), tournee (json), encaisse (decimal), a_traiter (int), minutes_route (int)
- `GET /api/a-traiter/` — traitement propre sur `RendezVous` : Liste unique calculée : RDV à qualifier, RDV passés non clôturés, paiements non affectés, suggestions à valider, avances non payées à l'approche du RDV, annulations sans issue décidée, stock sous le seuil, période TVA à calculer ou déclarer, connexion en erreur, recalibrage proposé, conflits d'agenda, bons proches de l'expiration, seuil de franchise approché. Chaque élément : type, gravité, texte, lien vers l'écran qui le traite et, s'il vient d'un défaut de saisie, ancre de l'aide qui l'explique. — paramètres : type (enum) ; réponse : total (int), elements (json)

### imports

Imports (prestations, clients, articles) et exports au même format.

- `GET /api/imports/` — liste sur `Import` : Historique des imports. — paramètres : objet (enum), page (int)
- `POST /api/imports/` — création sur `Import` : Dépose un import (fichier ou texte collé, ou source sans fichier : modeles_metier, historique_agenda). N'écrit aucune donnée métier.
- `GET /api/imports/{id}/` — lecture sur `Import` : Détail d'un import et de son rapport.
- `POST /api/imports/{id}/analyser/` — traitement propre sur `Import` : Lance analyser_import : lecture, détection des colonnes (reprend la correspondance mémorisée), doublons, erreurs par ligne. — réponse : job (string)
- `PUT /api/imports/{id}/correspondance/` — traitement propre sur `Import` : Enregistre la correspondance des colonnes, la mémorise pour la source et relance l'analyse. — corps reçu : memoriser (bool), correspondance (json)
- `GET /api/imports/{id}/apercu/` — traitement propre sur `Import` : Aperçu ligne par ligne : action prévue (créer, mettre à jour, ignorer), doublon détecté, erreurs bloquantes. N'écrit rien. — paramètres : page (int) ; réponse : lignes (json), resume (json)
- `POST /api/imports/{id}/appliquer/` — traitement propre sur `Import` : Applique l'import en une transaction avec les décisions sur les doublons (créer / mettre à jour / ignorer) ; les lignes en erreur sont ignorées ; écrit le rapport. — corps reçu : decisions (json) ; réponse : rapport (json) ; étapes : auth_check (Propriétaire) → validate (Statut a_valider) → db_write (Une transaction : créations (import_origine), mises à jour (avant gardé dans le rapport)) → serialize (Rapport)
- `POST /api/imports/{id}/annuler/` — traitement propre sur `Import` : Annule un import : refusé (409) si un élément créé a servi (RDV, recette, achat…) ; sinon supprime les éléments créés et restaure les éléments mis à jour.
- `GET /api/imports/gabarit/{objet}/` — traitement propre sur `Import` : Gabarit CSV téléchargeable (en-têtes et une ligne d'exemple) pour prestations, clients ou articles. — réponse : csv (string)
- `GET /api/exports/{objet}/` — traitement propre sur `Import` : Export CSV de prestations, clients ou articles, exactement au format de l'import (réimportable sans retouche). Jamais la fiche santé. — réponse : csv (string)

### aide

Aide évolutive : catalogue de connecteurs, articles, diagnostic. Lecture pour tous, écriture réservée au groupe admins.

- `GET /api/aide/` — traitement propre sur `ArticleAide` : Accueil de l'aide ordonné : guides des connecteurs déjà connectés par l'utilisateur, puis autres disponibles, puis « bientôt », puis articles par catégorie. — réponse : bientot (json), articles (json), connectes (json), disponibles (json)
- `GET /api/aide/articles/` — liste sur `ArticleAide` : Liste et recherche plein texte des articles publiés (titre, mots-clés, sections). — paramètres : q (string), categorie (enum), page (int)
- `GET /api/aide/articles/{slug}/` — lecture sur `ArticleAide` : Article avec sommaire (ancres des sections) et markdown rendu assaini.
- `POST /api/aide/articles/` — création sur `ArticleAide` : Création dans : articles d'aide. — réservé aux groupes admins
- `PATCH /api/aide/articles/{slug}/` — modification sur `ArticleAide` : Modifie un article (version +1, mis_a_jour_le). Refusé s'il vide une section obligatoire du guide d'un connecteur disponible. — réservé aux groupes admins
- `DELETE /api/aide/articles/{slug}/` — suppression sur `ArticleAide` : Supprime un article qui n'est le guide d'aucun connecteur disponible. — réservé aux groupes admins
- `POST /api/aide/illustrations/` — création sur `IllustrationAide` : Dépose une illustration d'article (storage). — réservé aux groupes admins
- `DELETE /api/aide/illustrations/{id}/` — suppression sur `IllustrationAide` : Suppression d'un élément : illustrations d'aide. — réservé aux groupes admins
- `GET /api/connecteurs/` — liste sur `TypeConnecteur` : Catalogue des connecteurs (non retirés pour les membres). — paramètres : categorie (enum), statut (enum)
- `POST /api/connecteurs/` — création sur `TypeConnecteur` : Ajoute un connecteur. Refusé au statut disponible sans guide complet. — réservé aux groupes admins
- `PATCH /api/connecteurs/{id}/` — modification sur `TypeConnecteur` : Modifie un connecteur. Passage à disponible refusé sans guide complet. — réservé aux groupes admins

## 6. Interface

Identité « Foyer » du lab : aucune couleur en dur (tokens CSS de `src/styles.scss`), navigation verticale, rupture à 900 px, polices embarquées, cibles tactiles de 44 px.

### Services

- `paiements` — rendez_vous, paiements, affectations
- `factures` — factures
- `stock` — stock
- `deplacements` — deplacements
- `referentiels` — referentiels
- `profil` — profil
- `clients` — clients
- `prestations` — prestations
- `rendez_vous` — rendez_vous
- `agenda` — agenda
- `connexions` — connexions
- `bons_cadeaux` — bons_cadeaux
- `tva` — tva
- `rentabilite` — rentabilite
- `accueil` — accueil
- `imports` — imports
- `aide` — aide

### Page Aujourd'hui

- Route `/aujourdhui`, disposition dashboard ; services : deplacements, rendez_vous, accueil
- Composant : card « Tournée du jour » sur `RendezVous` (champs : debut, fin, statut, code_reference, avance_demandee)
  - action : Clôturer → Clôture du RDV
  - avec : client, adresse, trajet (km, minutes)
  - ordre : debut
  - source : GET /api/aujourdhui/ tournee
- Composant : card « Encaissé / attendu » sur `RendezVous`
  - source : GET /api/aujourdhui/ encaisse, attendu
- Composant : card « À traiter » sur `RendezVous`
  - lien : /a-traiter
  - source : GET /api/aujourdhui/ a_traiter
- Composant : form « J'ai fini une soirée » sur `SoireeDeclaree` (champs : fin_le)
  - bouton : Soirée
  - defaut : maintenant
  - submit : POST /api/soirees/
- Interaction « déclarer une soirée » (click) — Bouton « Soirée » : fin de soirée maintenant (modifiable).
- Pipeline « soirée » (déclenché par « déclarer une soirée ») — Marque le retour de nuit et le lendemain de soirée, puis recalcule les trajets. : trigger (type trigger ; Bouton Soirée) → service_call (type service_call ; declarerSoiree ; POST /api/soirees/) → service_call (type service_call ; aujourdhui ; GET /api/aujourdhui/) → state_update (type state_update ; Coûts de risque de la tournée à jour) → error (type error ; Message lisible)

### Page À traiter

- Route `/a-traiter`, disposition list ; services : paiements, rendez_vous, accueil
- Composant : table « À traiter » sur `RendezVous`
  - colonnes : type, gravité, texte, lien
  - filtres : type
  - source : GET /api/a-traiter/
  - tri : gravité
- Interaction « qualifier » (submit) — Qualifier un RDV importé (client, adresse, prestations, « toujours comme ça »).
- Pipeline « qualifier un RDV importé » (déclenché par « qualifier ») — Qualifie ou ignore un événement importé. : trigger (type trigger ; Qualifier) → service_call (type service_call ; qualifier ; POST /api/rdv/{id}/qualifier/) → service_call (type service_call ; aTraiter ; GET /api/a-traiter/) → state_update (type state_update ; Élément retiré de la liste) → error (type error ; Message lisible)

### Page Agenda

- Route `/agenda`, disposition canvas ; services : rendez_vous, agenda
- Composant : calendar « Agenda » sur `RendezVous` (champs : debut, fin, statut, code_reference, avance_demandee)
  - a_qualifier : mis en évidence
  - couleur : statut
  - creation : POST /api/rdv/
  - debut : debut
  - deplacement : PATCH /api/rdv/{id}/
  - fin : fin
  - source : GET /api/rdv/?du&au
  - vues : jour, semaine

### Page Fiche RDV

- Route `/rdv/:id`, disposition detail ; services : paiements, prestations, rendez_vous
- Composant : card « Rendez-vous » sur `RendezVous` (champs : debut, fin, statut, code_reference, avance_demandee, nature_avance, commentaire, source)
  - actions : confirmer, effectuer, non honoré, clôturer, annuler, rouvrir, lien de paiement, qualifier, ignorer
- Composant : table « Prestations » sur `LigneRdv` (champs : quantite, prix_unitaire_ttc, remise, taux_tva)
  - ajout : POST /api/rdv/{id}/lignes/
- Composant : table « Paiements rattachés » sur `Affectation` (champs : montant_affecte, methode, raison, score, validee)
- Composant : form « Annulation » sur `Annulation` (champs : initiative, issue_avance, motif)
  - proposition : GET /api/rdv/{id}/annulation-proposee/
  - submit : POST /api/rdv/{id}/annuler/

### Page Clôture du RDV

- Route `/rdv/:id/cloture`, disposition wizard ; services : paiements, rendez_vous, bons_cadeaux
- Composant : wizard « Clôturer » sur `RendezVous`
  - etapes : [{"champs":["quantite","prix_unitaire_ttc","remise"],"modele":"LigneRdv","titre":"1. Prestations faites"},{"champs":["quantite"],"modele":"MouvementStock","note":"pré-remplis depuis les recettes ; masquée si le module stock est inactif","titre":"2. Produits consommés"},{"champs":["moyen","montant_brut"],"modele":"Paiement","note":"avance déduite, bons utilisables, paiements candidats à rattacher, reste à payer","titre":"3. Paiement"},{"champs":["statut"],"modele":"RendezVous","note":"facture si le module est actif","titre":"4. Récapitulatif"}]
  - source : GET /api/rdv/{id}/cloture/
  - submit : POST /api/rdv/{id}/cloturer/
- Interaction « valider la clôture » (submit) — Envoie les 4 étapes en un seul appel.
- Pipeline « clôturer » (déclenché par « valider la clôture ») — Clôture en un geste, tout ou rien. : trigger (type trigger ; Valider à l'étape 4) → service_call (type service_call ; cloturer ; POST /api/rdv/{id}/cloturer/) → state_update (type state_update ; RDV clôturé, reste à payer, compteur À traiter) → navigate (type navigate ; Retour à Aujourd'hui) → error (type error ; Message lisible ; l'assistant reste à l'étape fautive)

### Page Clients

- Route `/clients`, disposition list ; services : clients
- Composant : table « Clients » sur `Client` (champs : nom, prenom, telephone, email, archive)
  - creation : POST /api/clients/
  - filtres : recherche, archive
  - pagination : true

### Page Fiche client

- Route `/clients/:id`, disposition detail ; services : clients, rendez_vous
- Composant : form « Client » sur `Client` (champs : nom, prenom, telephone, email, notes, consentement_rgpd, source, archive)
  - note : notes masquées pour le comptable
  - submit : PATCH /api/clients/{id}/
- Composant : card « Synthèse » sur `Client`
  - source : GET /api/clients/{id}/synthese/ (CA, marge, impayés)
- Composant : table « Adresses » sur `AdresseClient` (champs : libelle, adresse, code_postal, ville, zone, par_defaut)
  - ajout : POST /api/clients/{id}/adresses/
- Composant : table « Historique des RDV » sur `RendezVous` (champs : debut, fin, statut, code_reference, avance_demandee)
  - source : GET /api/rdv/?client
- Composant : form « Fiche santé » sur `FicheSante` (champs : contre_indications, allergies, consentement_explicite)
  - submit : PUT /api/clients/{id}/fiche-sante/
  - visible : professionnel seulement, si un métier du profil a données de santé possibles

### Page Encaissements

- Route `/encaissements`, disposition list ; services : paiements, bons_cadeaux
- Composant : table « Paiements » sur `Paiement` (champs : date_encaissement, source, nature, moyen, montant_brut, frais_prestataire, net, payeur_nom, statut)
  - filtres : source, nature, non affectés
  - pagination : true
- Composant : form « Paiement manuel » sur `Paiement` (champs : date_encaissement, moyen, montant_brut, nature, payeur_nom, libelle)
  - submit : POST /api/paiements/manuel/
- Composant : table « Bons cadeaux » sur `BonCadeau` (champs : code, acheteur_nom, beneficiaire_nom, montant_initial, valable_jusqu_au, statut)
  - calcul : solde_restant_bon
  - creation : POST /api/bons-cadeaux/
- Composant : table « Attestations de plateforme » sur `AttestationPlateforme` (champs : annee, montant_declare, document)
  - calcul : ecart_attestation

### Page Rapprochement

- Route `/rapprochement`, disposition mixed ; services : paiements
- Composant : table « Paiements non affectés » sur `Paiement` (champs : date_encaissement, source, montant_brut, payeur_nom, libelle)
  - colonne : gauche
  - source : GET /api/rapprochement/ paiements
- Composant : table « RDV candidats » sur `RendezVous` (champs : debut, fin, statut, code_reference, avance_demandee)
  - avec : score et raisons
  - colonne : droite
  - source : GET /api/rapprochement/ candidats
- Composant : table « Suggestions à valider » sur `Affectation` (champs : montant_affecte, methode, raison, score)
  - actions : valider, rejeter
  - source : GET /api/affectations/a-traiter/
- Composant : card « Diagnostic des sources » sur `Affectation`
  - source : GET /api/diagnostic-sources/
- Interaction « associer » (drag) — Glisser un paiement sur un RDV candidat (ou bouton Associer sur mobile).
- Pipeline « associer un paiement » (déclenché par « associer ») — Affectation manuelle d'un paiement à un RDV. : trigger (type trigger ; Dépôt ou bouton Associer) → service_call (type service_call ; affecter ; POST /api/affectations/) → state_update (type state_update ; Retire le paiement de la colonne gauche) → error (type error ; Somme affectée bornée : message lisible)

### Page Réservations payées

- Route `/reservations-payees`, disposition list ; services : rendez_vous
- Composant : table « Avances » sur `Annulation` (champs : date, initiative, issue_avance, montant_concerne)
  - filtres : etat : à recevoir, reçues, conservées, remboursées, reportées
  - source : GET /api/reservations-payees/

### Page Prestations

- Route `/prestations`, disposition list ; services : profil, prestations, imports
- Composant : table « Prestations » sur `Prestation` (champs : nom, duree_minutes, prix_ttc, taux_tva, active, archivee)
  - actions : dupliquer, archiver, historique des prix, variantes
  - aide : #prestations
  - calcul : cout_de_revient
  - creation : POST /api/prestations/
  - exporter : GET /api/exports/prestations/
  - filtres : archivee
  - groupement : catégorie
  - importer : /imports/nouveau?objet=prestations
- Composant : form « Ajouter depuis les modèles » sur `ModelePrestation` (champs : nom, duree_minutes, taux_tva)
  - source : GET /api/profil/prestations-proposees/
  - submit : POST /api/prestations/depuis-modeles/
- Composant : table « Catégories » sur `CategoriePrestation` (champs : nom, ordre)
  - creation : POST /api/categories-prestation/

### Page Fiche prestation

- Route `/prestations/:id`, disposition detail ; services : stock, prestations
- Composant : form « Prestation » sur `Prestation` (champs : nom, duree_minutes, prix_ttc, taux_tva, active, avance_mode, avance_valeur)
  - actions : dupliquer, archiver
  - submit : PATCH /api/prestations/{id}/
- Composant : table « Variantes » sur `VariantePrestation` (champs : libelle, duree_minutes, prix_ttc, active, archivee)
  - ajout : POST /api/prestations/{id}/variantes/
  - modification : PATCH /api/variantes/{id}/ (demande si les RDV futurs suivent)
- Composant : table « Prix par canal » sur `PrixCanal` (champs : prix_ttc)
  - ajout : POST /api/prix-canal/
- Composant : table « Recette (produits consommés) » sur `LigneRecette` (champs : quantite)
  - ajout : POST /api/recettes/
  - masque : si module stock inactif
- Composant : card « Coût de revient » sur `Prestation`
  - explication : GET /api/explications/cout_matiere_prestation/{id}/
  - source : GET /api/prestations/{id}/cout-de-revient/
- Composant : table « Historique des prix » sur `HistoriquePrix` (champs : date_effet, prix_ttc, taux_tva, modifie_par, rdv_futurs_mis_a_jour)
  - source : GET /api/prestations/{id}/historique-prix/

### Page Articles

- Route `/stock/articles`, disposition list ; services : stock
- Composant : table « Articles » sur `Article` (champs : nom, reference, unite_usage, seuil_alerte, taux_tva_achat, actif)
  - calculs : quantite_en_stock, cump_ht
  - creation : POST /api/articles/
  - filtres : sous_seuil

### Page Achats

- Route `/stock/achats`, disposition list ; services : stock
- Composant : table « Achats » sur `Achat` (champs : date, numero_facture_fournisseur, total_ht, total_tva, total_ttc, statut)
  - creation : POST /api/achats/
- Composant : table « Fournisseurs » sur `Fournisseur` (champs : nom, email, site, pays)
  - creation : POST /api/fournisseurs/

### Page Achat

- Route `/stock/achats/:id`, disposition form ; services : stock
- Composant : form « Achat » sur `Achat` (champs : date, numero_facture_fournisseur, paye_le, piece)
  - photo : piece : photo de la facture (storage_file, appareil photo sur mobile)
  - submit : PATCH /api/achats/{id}/
  - valider : POST /api/achats/{id}/valider/
- Composant : table « Lignes » sur `LigneAchat` (champs : quantite_achat, prix_unitaire_ht, taux_tva, tva_recuperable_pct)
  - ajout : POST /api/lignes-achat/

### Page Inventaire

- Route `/stock/inventaire`, disposition form ; services : stock
- Composant : form « Inventaire » sur `Article` (champs : nom)
  - saisie : quantité comptée par article ; écart affiché avant envoi
  - submit : POST /api/inventaires/

### Page Mouvements de stock

- Route `/stock/mouvements`, disposition list ; services : stock
- Composant : table « Mouvements » sur `MouvementStock` (champs : date, type, quantite, cout_unitaire_ht, commentaire)
  - filtres : article, type
  - pagination : true

### Page Trajets

- Route `/deplacements/trajets`, disposition list ; services : deplacements
- Composant : table « Trajets » sur `Trajet` (champs : date, km, duree_minutes, methode, de_nuit, lendemain_de_soiree, cout_certain, cout_risque_attendu)
  - correction : PATCH /api/trajets/{id}/
  - explication : cout_trajet, cout_risque_trajet
  - filtres : du, au

### Page Véhicules

- Route `/deplacements/vehicules`, disposition list ; services : deplacements
- Composant : table « Véhicules » sur `Vehicule` (champs : nom, energie, genre, puissance_fiscale, methode_cout, km_annuels_estimes, part_usage_pro_pct, par_defaut)
  - creation : POST /api/vehicules/

### Page Risques

- Route `/deplacements/risques`, disposition mixed ; services : deplacements
- Composant : table « Risques » sur `Risque` (champs : libelle, categorie, unite_exposition, probabilite, montant_moyen, jours_immobilisation, actif)
  - creation : POST /api/risques/
- Composant : card « Risque mensuel » sur `Risque`
  - source : GET /api/risques/mensuel/
- Composant : form « Simulateur » sur `Risque` (champs : probabilite, montant_moyen, jours_immobilisation)
  - note : n'écrit rien
  - submit : POST /api/risques/simuler/
- Composant : table « Incidents » sur `Incident` (champs : date, montant_reel, jours_immobilisation_reels, piece, commentaire)
  - creation : POST /api/incidents/
  - recalibrage : POST /api/risques/{id}/recalibrer/

### Page TVA

- Route `/tva`, disposition mixed ; services : tva
- Composant : table « Périodes » sur `PeriodeTVA` (champs : debut, fin, statut, formulaire, montant_du, declaree_le, payee_le)
  - actions : calculer, déclarer, payer
- Composant : card « Cases à reporter » sur `PeriodeTVA` (champs : tva_collectee_par_taux, tva_deductible_biens_services, tva_deductible_immobilisations, tva_autoliquidee, credit_reporte, montant_du)
  - explication : tva_periode
  - source : GET /api/periodes-tva/{id}/
- Composant : card « Seuil de franchise » sur `SeuilTVA` (champs : seuil_franchise)
  - note : seul élément affiché en franchise
  - source : GET /api/tva/seuil-franchise/

### Page Rentabilité

- Route `/rentabilite`, disposition dashboard ; services : rentabilite
- Composant : chart « Marge par axe » sur `RendezVous`
  - serie : CA, coût de revient
  - source : GET /api/rentabilite/?axe
  - x : axe (prestation, client, zone, jour_semaine, mois)
  - y : marge
- Composant : table « Détail » sur `RendezVous`
  - colonnes : libellé, RDV, CA HT, coût, marge, marge %, taux horaire réel
  - explication : GET /api/explications/{calcul}/{id}/
  - source : GET /api/rentabilite/ lignes
- Composant : card « Seuil de rentabilité et taux horaire réel » sur `RendezVous`
  - source : GET /api/rentabilite/ totaux
- Composant : form « Simulateur de prix » sur `Prestation` (champs : prix_ttc)
  - note : n'écrit rien
  - submit : POST /api/rentabilite/simulation-prix/
- Composant : table « Charges fixes » sur `ChargeFixe` (champs : libelle, categorie, montant, taux_ca_pct, periodicite, taux_tva, active, duree_amortissement_annees)
  - creation : POST /api/charges-fixes/

### Page Factures

- Route `/factures`, disposition list ; services : factures, clients
- Composant : table « Factures » sur `Facture` (champs : numero, type, date, total_ttc, statut, pdf)
  - actions : émettre, avoir, télécharger le PDF
  - filtres : statut, type

### Page Réglages

- Route `/reglages`, disposition settings ; services : deplacements, profil, prestations, agenda, connexions, aide
- Composant : form « Profil » sur `ProfilPro` (champs : raison_sociale, siret, regime_fiscal, exigibilite_tva, periodicite_declaration, adresse_depart, cout_horaire_temps, modules_actives, agenda_qui_fait_foi, module_factures_actif, avance_nature_defaut, avance_mode_defaut, avance_valeur_defaut, delai_annulation_heures, conditions_reservation, delai_relance_avance_heures, traitement_tva_avance_conservee, traitement_tva_bon_expire, bon_cadeau_nature_tva_defaut, prefixe_facture, heure_debut_nuit, heure_fin_nuit, alerte_seuil_franchise_pct)
  - submit : PUT /api/profil/
- Composant : table « Connexions » sur `Connexion` (champs : etat, derniere_synchro, dernier_message_erreur, agendas_selectionnes, agenda_ecriture)
  - actions : tester, régénérer l'adresse de webhook, synchroniser
  - ajout : choix parmi GET /api/connecteurs/?statut=disponible
  - diagnostic : GET /api/connexions/{id}/diagnostic/ (paiements, part affectée par méthode, échecs avec lien d'aide)
  - guide : lien vers le guide du connecteur
  - type : TypeConnecteur.nom
- Composant : secret_form « Clés de connexion » sur `Connexion` (champs : cle_api, secret_webhook, url_ical)
  - note : saisie seulement, jamais réaffichées
- Composant : table « Canaux de vente » sur `CanalVente` (champs : nom, type, commission_pourcentage, commission_fixe, mode_encaissement, delai_versement_jours)
- Composant : table « Règles d'import d'agenda » sur `RegleImport` (champs : agenda_source, motif_titre, action, active)
- Composant : share_manager « Comptable » sur `PartageComptable` (champs : email_comptable, actif, accepte_le)
  - share_model : PartageComptable

### Page Démarrage

- Route `/demarrage`, disposition wizard ; services : profil, prestations, connexions
- Composant : wizard « Démarrage » sur `ProfilPro`
  - etapes : [{"champs":["metiers"],"titre":"1. Métier"},{"source":"GET /api/profil/prestations-proposees/","submit":"POST /api/prestations/depuis-modeles/","titre":"2. Prestations proposées"},{"champs":["regime_fiscal","exigibilite_tva","periodicite_declaration"],"titre":"3. Régime fiscal"},{"champs":["adresse_depart"],"titre":"4. Adresse de départ et véhicule"},{"champs":["modules_actives","module_factures_actif"],"titre":"5. Modules"},{"note":"Stripe, SumUp, agenda ; reprise de 12 mois lancée","titre":"6. Connexions"}]
  - reprise : etape_assistant

### Page Listes communes

- Route `/admin/listes`, disposition list ; services : referentiels ; réservée aux rôles admins
- Composant : table « Métiers » sur `Metier` (champs : nom, slug, actif, donnees_sante_possibles, ordre_affichage)
- Composant : table « Prestations modèles » sur `ModelePrestation` (champs : nom, duree_minutes, taux_tva, prix_indicatif_min, prix_indicatif_max)
- Composant : table « Barème kilométrique » sur `BaremeKm` (champs : annee, genre, puissance_min, puissance_max, km_min, km_max, coefficient_a, constante_b, source)
- Composant : table « Seuils de TVA » sur `SeuilTVA` (champs : annee, nature_activite, seuil_franchise, seuil_majore, source)

### Page Aide

- Route `/aide`, disposition mixed ; services : aide
- Composant : form « Rechercher » sur `ArticleAide` (champs : titre)
  - plein_texte : true
  - source : GET /api/aide/articles/?q
- Composant : card « Mes connecteurs » sur `TypeConnecteur` (champs : nom, categorie, statut)
  - lien : guide
  - source : GET /api/aide/ connectes
- Composant : card « Autres connecteurs disponibles » sur `TypeConnecteur` (champs : nom, categorie)
  - source : GET /api/aide/ disponibles
- Composant : card « Bientôt » sur `TypeConnecteur` (champs : nom, categorie)
  - source : GET /api/aide/ bientot
- Composant : table « Articles » sur `ArticleAide` (champs : titre, categorie, mis_a_jour_le)
  - groupement : categorie
  - source : GET /api/aide/ articles

### Page Article d'aide

- Route `/aide/:slug`, disposition detail ; services : aide
- Composant : card « Sommaire » sur `ArticleAide` (champs : sections)
  - ancres : true
- Composant : markdown « Article » sur `ArticleAide` (champs : titre, sections, version, mis_a_jour_le)
  - ancre : #<identifiant de section>
  - assaini : true
  - liens_externes : nouvel onglet
  - source : GET /api/aide/articles/{slug}/
- Composant : form « Modifier (administrateurs) » sur `ArticleAide` (champs : titre, categorie, sections, mots_cles, publie)
  - submit : PATCH /api/aide/articles/{slug}/
  - visible : groupe admins

### Page Import

- Route `/imports/nouveau`, disposition wizard ; services : imports
- Composant : wizard « Importer » sur `Import`
  - etapes : [{"champs":["objet","source","fichier","contenu_colle"],"gabarit":"GET /api/imports/gabarit/{objet}/","submit":"POST /api/imports/ puis POST /api/imports/{id}/analyser/","titre":"1. Déposer"},{"champs":["correspondance"],"note":"pré-remplie par la détection ou la correspondance mémorisée","submit":"PUT /api/imports/{id}/correspondance/","titre":"2. Associer les colonnes"},{"note":"ligne par ligne ; choix créer / mettre à jour / ignorer pour chaque doublon ; erreurs par ligne","source":"GET /api/imports/{id}/apercu/","titre":"3. Aperçu et doublons"},{"submit":"POST /api/imports/{id}/appliquer/","titre":"4. Appliquer"},{"champs":["rapport"],"note":"créés, mis à jour, ignorés, erreurs par ligne","titre":"5. Rapport"}]
- Composant : job_progress « Analyse » sur `Import` (champs : statut)
  - job : analyser_import
- Interaction « appliquer » (submit) — Applique l'import après l'aperçu.
- Pipeline « appliquer l'import » (déclenché par « appliquer ») — Seule étape qui écrit des données. : trigger (type trigger ; Appliquer à l'étape 4) → service_call (type service_call ; appliquer ; POST /api/imports/{id}/appliquer/) → state_update (type state_update ; Rapport affiché (étape 5)) → error (type error ; Message lisible ; rien n'est écrit)

### Page Historique des imports

- Route `/imports`, disposition list ; services : imports
- Composant : table « Imports » sur `Import` (champs : cree_le, objet, source, statut, applique_le, annule_le)
  - actions : voir le rapport, annuler (POST /api/imports/{id}/annuler/)
  - creation : /imports/nouveau
  - filtres : objet
- Interaction « annuler » (click) — Annuler un import appliqué (confirmation).
- Pipeline « annuler un import » (déclenché par « annuler ») — Annulation refusée si un élément créé a servi. : trigger (type trigger ; Annuler) → service_call (type service_call ; annuler ; POST /api/imports/{id}/annuler/) → state_update (type state_update ; Statut annule) → error (type error ; 409 : liste des éléments déjà utilisés)

## 7. Tâches de fond, services du lab et API tierces

### Tâches de fond

- Tâche de fond `sync_stripe` (scheduled, déclenchée par `every:1h`, sur `Connexion`, suivie dans `ExecutionSynchro`, concurrence one_per:Connexion) : Rattrape les événements Stripe manqués par le webhook (paiements, remboursements) pour chaque connexion Stripe connectée.
- Tâche de fond `sync_sumup` (scheduled, déclenchée par `every:15min`, sur `Connexion`, suivie dans `ExecutionSynchro`, concurrence one_per:Connexion) : Importe les transactions SumUp récentes de chaque connexion SumUp connectée.
- Tâche de fond `reprise_historique` (async, déclenchée par `première connexion Stripe, SumUp ou d'agenda`, sur `Connexion`, suivie dans `ExecutionSynchro`, concurrence one_per:Connexion, lourde) : Importe les 12 derniers mois : paiements (Stripe, SumUp) puis rapprocher ; événements d'agenda (Google, Outlook, iCal) en RDV à qualifier, règles d'import appliquées.
- Tâche de fond `rapprocher` (async, déclenchée par `après chaque paiement entrant (webhook, synchro, saisie, import)`, sur `Paiement`, concurrence one_per:Paiement) : Applique l'ordre de rapprochement (lien, saisie depuis RDV, code de référence, score) et crée les affectations ou suggestions.
- Tâche de fond `avances_non_payees` (scheduled, déclenchée par `every:1d`, sur `RendezVous`) : Place dans « À traiter » les avances demandées non payées à moins de delai_relance_avance_heures du RDV.
- Tâche de fond `bons_cadeaux_echeances` (scheduled, déclenchée par `every:1d`, sur `BonCadeau`) : Alerte 30 jours avant l'expiration d'un bon non entièrement utilisé ; passe à expire les bons échus.
- Tâche de fond `calculer_trajets` (async, déclenchée par `après création, déplacement ou annulation d'un RDV ; recalcul demandé`, sur `RendezVous`, concurrence one_per:RendezVous) : Recalcule la tournée de la journée du RDV : trajets (km et durée via l'itinéraire IGN), coût certain, coût de risque attendu. Ne touche pas aux trajets de RDV clôturés.
- Tâche de fond `calculer_trajets_du_jour` (scheduled, déclenchée par `every:1d`, sur `Trajet`) : Chaque matin, recalcule les tournées de la journée de chaque professionnel ayant le module déplacements.
- Tâche de fond `geocoder_adresse` (async, déclenchée par `à l'enregistrement d'une adresse client ou de l'adresse de départ du profil`, sur `AdresseClient`, concurrence one_per:AdresseClient) : Géocode l'adresse (BAN, Géoplateforme IGN) et renseigne latitude et longitude ; en cas d'échec, message lisible et saisie manuelle possible.
- Tâche de fond `sync_agendas` (scheduled, déclenchée par `every:15min`, sur `Connexion`, suivie dans `ExecutionSynchro`, concurrence one_per:Connexion) : Pour chaque connexion d'agenda (Google, Outlook via oauth-hub ; iCal) : lit les événements des agendas sélectionnés, crée les RDV à qualifier, applique les règles d'import, reflète suppressions et déplacements (agenda externe qui fait foi) avec TraceAgenda, détecte les conflits. Aussi lancé par POST /api/agenda/synchroniser/.
- Tâche de fond `ecrire_agenda` (async, déclenchée par `création, déplacement ou annulation d'un RDV quand l'app fait foi`, sur `RendezVous`, concurrence one_per:RendezVous) : Écrit le RDV dans l'agenda d'écriture (Google ou Outlook) et garde etag_externe. Jamais lancé si agenda_externe fait foi ni pour iCal.
- Tâche de fond `ouvrir_periodes_tva` (scheduled, déclenchée par `every:1d`, sur `ProfilPro`) : Crée la période de TVA ouverte suivante selon ProfilPro.periodicite_declaration (hors franchise) et signale dans « À traiter » une période échue à calculer ou à déclarer.
- Tâche de fond `analyser_import` (async, déclenchée par `POST /api/imports/{id}/analyser/ ou PUT /api/imports/{id}/correspondance/`, sur `Import`, concurrence one_per:Import) : Lit le fichier (CSV, Excel, vCard, texte collé) ou la source (prestations modèles, historique d'agenda), détecte les colonnes, applique la correspondance, repère doublons et erreurs ligne par ligne, écrit Import.apercu et passe l'import à a_valider. N'écrit aucune donnée métier.

### Services du lab utilisés

- `storage` (mode service_account) — PDF des factures et des bons cadeaux, pièces d'attestation de plateforme (dépôt aussi depuis le webhook, sans utilisateur connecté).
- `email` — Envoi des factures au client, renvoi des liens de paiement d'avance.
- `oauth_hub` — Jetons Google Agenda et Microsoft Outlook du professionnel : demandés à chaque synchronisation, jamais stockés par l'app.

### API tierces

- **Stripe** (usage : Paiements en ligne : Checkout / Payment Links avec champs personnalisés, produits, remboursements, webhooks. ; authentification : user_key ; appelée depuis : backend) — Clé d'API du professionnel (Connexion.cle_api). Appelée par le backend (lien de paiement, remboursement) et par les tâches sync_stripe et reprise_historique.
- **SumUp** (usage : Transactions du terminal de paiement (soldes sur place). ; authentification : user_key ; appelée depuis : job) — Clé d'API du professionnel (Connexion.cle_api). Lue par sync_sumup et reprise_historique.
- **Géoplateforme IGN** (usage : Géocodage d'adresses (BAN) et calcul d'itinéraire (distance et durée) pour les trajets. ; authentification : none ; appelée depuis : job) — Géoplateforme IGN, sans clé. Appelée par geocoder_adresse et calculer_trajets ; respecter les limites de débit.
- **Google Agenda** (usage : Lire les événements des agendas choisis ; écrire les RDV quand l'app fait foi. ; authentification : oauth_hub ; appelée depuis : job) — Appelée par sync_agendas, ecrire_agenda et reprise_historique. Synchro incrémentale (syncToken) ; etag gardé pour détecter les conflits.
- **Microsoft Outlook** (usage : Lire et écrire les événements d'agenda Outlook (Microsoft Graph). ; authentification : oauth_hub ; appelée depuis : job) — Appelée par sync_agendas, ecrire_agenda et reprise_historique (lot 11).
- **Agenda iCal** (usage : Lire un agenda publié en iCal (lecture seule). ; authentification : none ; appelée depuis : job) — URL secrète du professionnel (Connexion.url_ical), lue par sync_agendas ; jamais d'écriture.

Une clé d'API se règle dans l'environnement du projet (lab-admin), jamais dans le dépôt ; une clé propre à un utilisateur est chiffrée au coffre et jamais rendue par l'API.

## 8. Extensions

### Imports et exports

- échange ?
- échange ?
- échange ?

### Calculs

- « montant_attendu_ttc »
- « avance_payee »
- « commission_attendue »
- « cout_de_revient »
- « reste_a_payer »
- « solde_restant_bon »
- « dans_delai_sans_frais »
- « ecart_attestation »
- « cout_matiere_prestation »
- « cout_trajet »
- « cout_risque_trajet »
- « risque_mensuel »
- « recalibrage_risque »
- « quantite_en_stock »
- « cump_ht »
- « cout_de_revient_rdv »
- « marge_rdv »
- « rentabilite »
- « taux_horaire_reel »
- « charges_fixes_mensuelles »
- « seuil_de_rentabilite »
- « simulation_prix »
- « tva_periode »
- « ca_annuel_vs_seuil »
- « diagnostic_connexion »

## 9. Fichiers et emails

Fichiers des utilisateurs : `BonCadeau.pdf`, `Facture.pdf`, `AttestationPlateforme.document`, `Achat.piece`, `Incident.piece`, `Import.fichier`, `IllustrationAide.fichier` — Tout fichier d'utilisateur passe par l'API du service storage du lab ; le modèle garde le chemin. Jamais de `FileField`, de volume média ni de blob en base.
Emails : l'app en envoie — par oauth-hub, avec le compte réglé par chacun dans oauth-hub (« Mon email »), rien dans le dépôt (DECISIONS.md, D27).

## 10. Ce que le lab fournit

Le projet est créé par le moteur du lab : dépôt GitHub, squelette, client Keycloak, base PostgreSQL (un schéma dans la base du propriétaire), chemins Caddy. On ne déploie qu'un commit poussé, après les tests backend.
- Conteneurs : pro-domicile-backend, pro-domicile-frontend
- Adresses : interface /pro-domicile ; API /pro-domicile-api
- Base : schéma pro_domicile

## 11. Feuille de route

Le Lot 1 (socle du gabarit) est livré par le lab. Lots à réaliser, dans l'ordre, un seul « en cours » à la fois :

- Lot 2 — Modèles de données (1/7)
- Lot 3 — Modèles de données (2/7)
- Lot 4 — Modèles de données (3/7)
- Lot 5 — Modèles de données (4/7)
- Lot 6 — Modèles de données (5/7)
- Lot 7 — Modèles de données (6/7)
- Lot 8 — Modèles de données (7/7)
- Lot 9 — API — webhooks, rendez_vous, paiements…
- Lot 10 — API — stock, deplacements
- Lot 11 — API — referentiels, profil, clients
- Lot 12 — API — prestations, agenda, connexions
- Lot 13 — API — bons_cadeaux, tva, rentabilite…
- Lot 14 — API — aide
- Lot 15 — Règles métier (1/4)
- Lot 16 — Règles métier (2/4)
- Lot 17 — Règles métier (3/4)
- Lot 18 — Règles métier (4/4)
- Lot 19 — Tâches de fond — sync_stripe, sync_sumup, reprise_historique…
- Lot 20 — Services d'accès à l'API — paiements, factures, stock…
- Lot 21 — Pages — Aujourd'hui, À traiter, Agenda…
- Lot 22 — Pages — Réglages, Démarrage, Listes communes…
- Lot 23 — Pipelines — Aujourd'hui, À traiter, Clôture du RDV…
- Lot 24 — Recette et mise en service
