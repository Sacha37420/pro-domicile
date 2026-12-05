"""Lot 5 : guides complets des paiements manuels (connecteurs passés « disponible ») et articles d'aide.

Contenu rédigé sans seuil chiffré susceptible de changer (TVA, barèmes) : ces valeurs viennent des
réglages et des lots dédiés, avec leur source officielle (DECISIONS.md)."""
from django.db import migrations
from django.utils import timezone

COMMUN_MANUEL = {
    'verifier': "Après la saisie, le paiement apparaît dans **Encaissements** avec son empreinte de chaînage, et "
                "le rendez-vous indique le montant payé et le reste à payer. Le bouton « Vérifier la chaîne » "
                "confirme qu'aucun paiement n'a été modifié depuis sa saisie.",
}

GUIDES = {
    'especes': {
        'a_quoi_ca_sert': "Enregistrer l'argent liquide reçu d'un client, pour que le rendez-vous soit soldé, que "
                          "la TVA à l'encaissement et la rentabilité en tiennent compte, et que le journal reste "
                          "complet.",
        'avant_de_commencer': "Rien à brancher. Gardez une trace de chaque encaissement (le reçu remis au client "
                              "ou un carnet) : un paiement saisi ne se modifie plus.",
        'brancher': "Aucun branchement : ce moyen est toujours disponible. Il apparaît à l'étape « 3. Paiement » "
                    "de la clôture et dans **Encaissements › Saisir un paiement**.",
        'verifier': COMMUN_MANUEL['verifier'],
        'problemes_frequents': "**Montant erroné** : saisissez une correction (paiement de signe inverse lié au "
                               "paiement d'origine), puis le bon montant. **Paiement saisi sans RDV** : il apparaît "
                               "dans « À traiter » ; associez-le depuis **Rapprochement**.",
    },
    'cheque': {
        'a_quoi_ca_sert': "Enregistrer un chèque reçu, pour solder le rendez-vous et suivre ce qui est encaissé.",
        'avant_de_commencer': "Notez au dos du chèque le code du rendez-vous : vous le retrouverez au moment de la "
                              "remise en banque.",
        'brancher': "Aucun branchement. Saisissez le chèque à la clôture du RDV (étape « 3. Paiement »).",
        'verifier': COMMUN_MANUEL['verifier'],
        'problemes_frequents': "**Chèque rejeté** : saisissez une correction de signe inverse liée au chèque ; le "
                               "RDV redevient « reste à payer ». **Date** : indiquez la date de réception du chèque.",
    },
    'virement': {
        'a_quoi_ca_sert': "Retrouver les virements reçus et les rattacher automatiquement au bon rendez-vous grâce "
                          "au code de référence.",
        'avant_de_commencer': "Le code du rendez-vous (6 caractères) figure sur la confirmation et la facture : "
                              "demandez au client de le recopier dans le libellé du virement.",
        'brancher': "Aucun branchement bancaire : saisissez le virement dans **Encaissements** dès qu'il apparaît "
                    "sur votre compte, en recopiant son libellé.",
        'verifier': COMMUN_MANUEL['verifier'] + " Si le libellé contient le code, l'affectation est faite seule ; "
                    "sinon une suggestion attend dans « À traiter ».",
        'problemes_frequents': "**Code absent du libellé** : l'app propose les RDV dont le montant, la date et le "
                               "nom correspondent ; validez ou associez à la main. **Virement groupé pour plusieurs "
                               "RDV** : associez-le à chaque RDV avec sa part depuis **Rapprochement**.",
    },
    'lydia': {
        'a_quoi_ca_sert': "Enregistrer les paiements reçus par Lydia ou Sumeria et les rattacher au rendez-vous.",
        'avant_de_commencer': "Demandez au client d'écrire le code du rendez-vous dans le message du paiement.",
        'brancher': "Aucun branchement : saisissez le paiement depuis l'écran du RDV ou dans **Encaissements**, en "
                    "recopiant le message.",
        'verifier': COMMUN_MANUEL['verifier'],
        'problemes_frequents': "**Message sans code** : l'app propose les RDV correspondants dans « À traiter ». "
                               "**Paiement remboursé** : saisissez une correction de signe inverse.",
    },
    'paypal': {
        'a_quoi_ca_sert': "Enregistrer les paiements PayPal et les rattacher au rendez-vous.",
        'avant_de_commencer': "Demandez au client d'écrire le code du rendez-vous dans la note du paiement. Notez "
                              "les frais PayPal : ils réduisent votre marge.",
        'brancher': "Aucun branchement : saisissez le paiement depuis l'écran du RDV ou dans **Encaissements**.",
        'verifier': COMMUN_MANUEL['verifier'],
        'problemes_frequents': "**Frais prélevés** : saisissez le montant payé par le client ; la commission se "
                               "renseigne à l'affectation. **Litige ou remboursement** : correction de signe inverse.",
    },
}

ARTICLES = {
    'premiers-pas': [
        ('votre-profil', 'Votre profil', "L'assistant de démarrage demande votre métier, votre régime fiscal, "
         "votre adresse de départ et vos prestations. Tout se modifie ensuite dans **Réglages**."),
        ('vos-rdv', 'Vos rendez-vous', "Créez un RDV depuis **Agenda**, ou laissez l'app lire votre agenda "
         "(lots suivants). Chaque RDV a un code de 6 caractères à transmettre au client pour ses paiements."),
        ('cloturer', 'Clôturer', "Après le RDV, la clôture fixe ce qui a été fait, enregistre le paiement et "
         "fige les chiffres. Un RDV clôturé se rouvre, avec une trace."),
        ('a-traiter', 'À traiter', "La page **À traiter** rassemble ce qui attend votre décision : RDV à qualifier "
         "ou à clôturer, paiements non rattachés, suggestions, avances non payées, annulations sans issue."),
    ],
    'arrhes-ou-acompte': [
        ('difference', 'La différence', "Les **arrhes** permettent à chacun de se dédire : le client qui annule "
         "les perd, le professionnel qui annule les rend au double (article 1590 du Code civil). L'**acompte** "
         "engage les deux parties : le contrat est ferme, le client reste redevable du prix."),
        ('presomption', 'Sans précision, ce sont des arrhes', "Entre un professionnel et un consommateur, une somme "
         "versée d'avance est présumée être des arrhes, sauf stipulation contraire (article L214-1 du Code de la "
         "consommation). L'app écrit donc « arrhes » par défaut sur le lien de paiement, la confirmation et la "
         "facture."),
        ('dans-l-app', "Dans l'app", "Choisissez la nature de l'avance dans **Réglages** ou sur chaque RDV. À "
         "l'annulation, l'app propose l'issue (remboursée, conservée, reportée, restituée au double) selon la "
         "nature, l'initiative et votre délai d'annulation ; vous confirmez."),
    ],
    'tva-a-l-encaissement': [
        ('principe', 'Le principe', "Pour les prestations de services, la TVA est due à l'encaissement du prix, "
         "pas à la date de la facture ni du RDV. C'est pourquoi l'app part des paiements reçus, et non des RDV."),
        ('avances', 'Et les avances ?', "Une avance encaissée rend la TVA exigible sur la part encaissée."),
        ('franchise', 'Franchise en base', "En franchise en base, vous ne facturez pas de TVA : la mention « TVA "
         "non applicable, art. 293 B du CGI » figure sur vos factures. Les seuils de la franchise évoluent : "
         "l'app les affiche avec leur source officielle dans le suivi fiscal."),
    ],
    'cout-de-revient-d-une-prestation': [
        ('composantes', 'Ce qui compose le coût', "Le coût de revient d'une prestation additionne les produits "
         "consommés, le trajet (distance et temps), les commissions des plateformes et les frais de paiement."),
        ('marge', 'La marge', "Marge = montant encaissé hors TVA − coût de revient. La fiche client et le "
         "tableau de bord la montrent par RDV, par client et par prestation."),
        ('affiner', 'Affiner', "Plus vos prestations et vos produits sont renseignés, plus la marge est juste. "
         "Les valeurs manquantes sont signalées, jamais inventées."),
    ],
    'risques-sur-les-trajets': [
        ('stationnement', 'Stationnement et amendes', "Les amendes de stationnement restent à votre charge et ne "
         "sont pas déductibles. Notez-les dans vos frais pour mesurer le coût réel d'un secteur."),
        ('temps', 'Le temps de trajet', "Le temps passé sur la route n'est pas facturé mais il compte : l'app "
         "l'intègre au coût de revient de chaque RDV."),
        ('assurance', 'Assurance', "Vérifiez que votre assurance automobile couvre l'usage professionnel."),
    ],
    'donnees-de-sante-et-consentement': [
        ('quand', 'Quand est-ce une donnée de santé ?', "Allergies, contre-indications, pathologies : ce sont "
         "des données de santé, protégées par le RGPD (article 9)."),
        ('consentement', 'Le consentement', "Ne les enregistrez qu'avec le consentement explicite du client, "
         "daté dans sa fiche. Sans consentement, la fiche santé reste fermée."),
        ('droits', 'Les droits du client', "Le client peut demander à consulter, corriger ou effacer ses données. "
         "La fiche client permet de retirer le consentement et d'effacer la fiche santé."),
    ],
}

def charger(apps, schema_editor):
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    for slug, contenus in GUIDES.items():
        connecteur = TypeConnecteur.objects.filter(slug=slug).first()
        guide = ArticleAide.objects.filter(slug=f'guide-{slug}').first()
        if connecteur is None or guide is None:
            continue
        sections = []
        for s in guide.sections:
            contenu = contenus.get(s['id']) or s.get('contenu', '')
            sections.append({**s, 'contenu': contenu})
        guide.sections = sections
        guide.publie = True
        guide.version = guide.version + 1
        guide.mis_a_jour_le = maintenant
        guide.save()
        connecteur.statut = 'disponible'
        connecteur.save(update_fields=['statut'])
    for slug, sections in ARTICLES.items():
        a = ArticleAide.objects.filter(slug=slug).first()
        if a is None:
            continue
        a.sections = [{'id': i, 'titre': t, 'contenu': c} for i, t, c in sections]
        a.publie = True
        a.version = a.version + 1
        a.mis_a_jour_le = maintenant
        a.save()


class Migration(migrations.Migration):
    dependencies = [('api', '0006_paiements')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
