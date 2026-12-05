"""Lot 17 : articles de l'aide en contexte (DECISIONS.md D23) — « Pourquoi un paiement n'est pas
affecté » (une section par raison, ancres des éléments « À traiter » et du diagnostic) et « Les écrans
de l'app » (une section par écran, ancres du bouton « ? »). Idempotent."""
from django.db import migrations
from django.utils import timezone

RAPPROCHEMENT = [
    ('comment-ca-marche', 'Comment l’app affecte un paiement',
     "Chaque paiement reçu est rattaché à un rendez-vous, dans cet ordre :\n"
     "1. **Lien de paiement de l'app** : le paiement porte le rendez-vous, il s'affecte seul.\n"
     "2. **Saisi depuis l'écran du rendez-vous** (ou de la clôture) : il s'affecte au rendez-vous ouvert.\n"
     "3. **Code de référence** du rendez-vous (6 caractères) trouvé dans le libellé, la description ou la "
     "note, même avec des espaces, des tirets ou en minuscules.\n"
     "4. **Score** : date, montant et payeur. Un seul rendez-vous très probable est affecté ; sinon l'app "
     "propose des suggestions à valider dans **Rapprochement**.\n\n"
     "Ce qui reste non affecté apparaît dans **À traiter**, avec la raison et un lien vers la section "
     "ci-dessous qui la corrige. **Réglages › Connexions › Diagnostic** montre, pour chaque source, la part "
     "affectée automatiquement sur 30 jours."),
    ('sans-code', 'Paiement sans code de référence',
     "Le paiement ne porte ni lien de l'app ni code, et le score ne suffit pas à trancher.\n"
     "- **Virement, Lydia, PayPal** : donnez le code au client (bouton « Copier le code » de la clôture) et "
     "demandez-lui de le mettre dans le libellé ou le message.\n"
     "- **SumUp** : saisissez le code dans la description du paiement sur le terminal.\n"
     "- **Stripe** : envoyez un lien de paiement depuis le rendez-vous (il porte le rendez-vous).\n"
     "Pour ce paiement : **Rapprochement › Affecter** et choisissez le rendez-vous."),
    ('montant-different', 'Montant différent de ce qui est dû',
     "Un rendez-vous existe à cette date, mais le montant ne correspond ni à l'avance attendue ni au reste à "
     "payer (remise oubliée, prestation ajoutée, paiement en plusieurs fois).\n"
     "- Corrigez les lignes du rendez-vous (remise, prestation) avant la clôture.\n"
     "- Un paiement en plusieurs fois s'affecte en plusieurs parts : **Rapprochement › Affecter**, montant "
     "partiel."),
    ('plusieurs-candidats', 'Plusieurs rendez-vous possibles',
     "Plusieurs rendez-vous ont la même date et le même montant (ou plusieurs codes sont dans le libellé) : "
     "l'app ne choisit jamais à votre place.\n"
     "- Validez la bonne suggestion dans **Rapprochement**, rejetez les autres.\n"
     "- Pour la suite : un code de référence par paiement, ou un lien de paiement par rendez-vous."),
    ('payeur-inconnu', 'Payeur non reconnu',
     "Le montant correspond, mais le payeur (nom ou email) ne ressemble pas au client du rendez-vous : un "
     "proche a payé, ou la fiche client n'a pas d'email.\n"
     "- Complétez l'email et le nom de la fiche client.\n"
     "- Si un proche paie souvent, notez-le dans la fiche client et affectez à la main."),
    ('hors-fenetre', 'Aucun rendez-vous à cette date',
     "Aucun rendez-vous n'est dans la fenêtre du paiement : pour une avance, dans les 60 jours qui suivent ; "
     "pour un solde, pendant le rendez-vous ou dans les 2 heures après.\n"
     "- Le rendez-vous n'existe pas encore dans l'app : créez-le (ou synchronisez l'agenda), puis "
     "« Rapprocher » à nouveau.\n"
     "- Le paiement est arrivé plus tard (virement lent) : affectez-le à la main."),
    ('rdv-mal-titre', 'Rendez-vous d’agenda mal titré',
     "L'app retrouve le client et la prestation dans le titre de l'événement : « Nom Prénom — Prestation » "
     "(tiret long, ou tiret entouré d'espaces). Adresse dans « Lieu », téléphone ou email dans la "
     "description.\n"
     "- Qualifiez le rendez-vous à la main ; avec « toujours comme ça », l'app retient la prestation pour ce "
     "titre.\n"
     "- Corrigez le titre des prochains événements dans votre agenda."),
]

ECRANS = [
    ('accueil', 'Aujourd’hui', "Vos rendez-vous du jour, l'attendu et l'encaissé, les kilomètres et le temps de "
     "route, et le nombre d'éléments à traiter. **Synchroniser l'agenda** relit vos agendas reliés et termine "
     "l'écriture de vos rendez-vous dans l'agenda quand l'app fait foi."),
    ('agenda', 'Agenda', "Vos rendez-vous par jour et par semaine. Un rendez-vous importé « à qualifier » "
     "attend un client et une prestation. Un conflit (modifié dans l'app et dans l'agenda) se résout sur la "
     "fiche du rendez-vous."),
    ('a-traiter', 'À traiter', "Tout ce qui attend un geste : rendez-vous à qualifier ou à clôturer, paiements "
     "non affectés, suggestions à valider, avances à relancer, connexions en erreur. Chaque élément dû à une "
     "saisie porte un lien vers l'aide qui l'explique."),
    ('rendez-vous', 'Rendez-vous et clôture', "La fiche du rendez-vous : lignes, avance, lien de paiement, "
     "code de référence, historique de l'agenda. **Clôturer** rattache les paiements, sort le stock, utilise "
     "les bons cadeaux et émet la facture ; un rendez-vous clôturé ne se modifie plus (il se rouvre avec un "
     "motif)."),
    ('clients', 'Clients', "Fiches clients, adresses, synthèse (chiffre d'affaires, marge, avances). Le "
     "consentement est demandé pour toute donnée de santé ; un doublon se fusionne."),
    ('prestations', 'Prestations', "Votre catalogue : prix, durée, TVA, variantes, consommation de produits. "
     "« Expliquer » détaille le coût de revient."),
    ('stock', 'Stock', "Articles, achats (avec leur TVA), mouvements et inventaire. Un article sous son seuil "
     "apparaît dans « À traiter »."),
    ('encaissements', 'Encaissements', "Tous les paiements reçus, quelle qu'en soit la source, et les "
     "réservations payées en ligne. Un paiement ne se modifie jamais : une erreur se corrige par un paiement "
     "inverse."),
    ('factures', 'Factures', "Factures émises à la clôture, numérotées sans trou, avec leur PDF. Une facture ne "
     "se modifie pas : on émet un avoir."),
    ('deplacements', 'Déplacements', "Véhicules, barème kilométrique, trajets calculés entre vos rendez-vous et "
     "leur coût certain ; les risques sont à part (Risques)."),
    ('rentabilite', 'Rentabilité', "Marge par prestation, client, zone, jour ou mois ; charges fixes, seuil de "
     "rentabilité, taux horaire réel et simulateur de prix. Chaque chiffre a son « Expliquer »."),
    ('reglages', 'Réglages', "Profil, régime fiscal et TVA, modules, délais (annulation, relance des avances), "
     "quel agenda fait foi, partage avec le comptable."),
    ('connexions', 'Connexions', "Vos agendas (Google, Outlook, iCal, Planity, Treatwell) et sources de paiement "
     "(Stripe, SumUp…). Chaque connexion a son guide, un bouton « Tester » et un **diagnostic** sur 30 jours : "
     "part affectée automatiquement par méthode et raisons des échecs, avec l'aide qui corrige chacune."),
    ('administration', 'Administration', "Réservé aux administrateurs : listes communes (métiers, modèles de "
     "prestations, barèmes, seuils de TVA, connecteurs) et articles d'aide."),
    ('aide', 'Aide', "Les guides de vos connecteurs d'abord, puis les autres, puis les articles par catégorie. "
     "La recherche ignore les accents et les majuscules. Le bouton « ? » de chaque écran ouvre la section qui "
     "le concerne."),
]

ARTICLES = [
    ('pourquoi-un-paiement-n-est-pas-affecte', "Pourquoi un paiement n'est pas affecté", 'depannage',
     'paiement affectation rapprochement code référence virement suggestion', RAPPROCHEMENT),
    ('les-ecrans-de-l-app', "Les écrans de l'app", 'premiers_pas', 'écran page navigation aide', ECRANS),
]


def charger(apps, schema_editor):
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    for slug, titre, categorie, mots, sections in ARTICLES:
        contenu = [{'id': i, 'titre': t, 'contenu': c} for i, t, c in sections]
        a = ArticleAide.objects.filter(slug=slug).first()
        if a is None:
            ArticleAide.objects.create(slug=slug, titre=titre, categorie=categorie, mots_cles=mots, sections=contenu,
                                       publie=True, mis_a_jour_le=maintenant)
        else:
            a.titre, a.categorie, a.mots_cles, a.sections, a.publie = titre, categorie, mots, contenu, True
            a.version, a.mis_a_jour_le = a.version + 1, maintenant
            a.save()


class Migration(migrations.Migration):
    dependencies = [('api', '0023_illustrations_aide')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
