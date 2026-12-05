"""Lot 7 : guides Google Agenda, Zen Agenda, Planity, Treatwell (et iCal), publiés ; connecteurs
passés « disponible ». Planity et Treatwell se lisent par leur flux iCal (DECISIONS.md, D13)."""
from django.db import migrations
from django.utils import timezone

CHAMP_ICAL = {'cle': 'url_ical', 'libelle': 'Adresse secrète iCal', 'type': 'secret'}

COMMUN_TITRE = ("Titre de l'événement : « Nom Prénom — Prestation » (le tiret long ou un tiret entouré d'espaces "
                "sépare le client de la prestation). Adresse du client dans « Lieu ». Téléphone ou email du client "
                "dans la description : l'app retrouve ainsi la bonne fiche.")
VERIFIER = ("Réglages › Connexions : l'état passe à « Connectée » et la date de dernière synchro s'affiche. Les "
            "nouveaux rendez-vous apparaissent dans « À traiter » (à qualifier). L'historique des exécutions "
            "affiche ce qui a été importé, déplacé ou supprimé.")
PROBLEMES_COMMUNS = ("**Client en double** : qualifiez le RDV en choisissant la bonne fiche, puis fusionnez ; "
                     "mettez le téléphone dans la description des prochains RDV. **Événement personnel importé** : "
                     "« Ignorer » avec « toujours comme ça » crée une règle qui l'ignorera à l'avenir. **Conflit** : "
                     "le RDV a été modifié dans l'app et dans l'agenda ; choisissez quelle version garder (rien "
                     "n'est écrasé sans vous). **Événement récurrent** : seule la première occurrence est lue ; "
                     "créez plutôt un événement par rendez-vous.")

GUIDES = {
    'google_agenda': {
        'a_quoi_ca_sert': "Retrouver dans l'app les rendez-vous que vous notez dans Google Agenda : chaque nouvel "
                          "événement devient un rendez-vous « à qualifier », que vous complétez en un geste "
                          "(prestation, client). Les déplacements et suppressions sont repris, avec une trace.",
        'avant_de_commencer': "Un agenda Google **dédié à l'activité** (créez-en un dans Google Agenda : « Autres "
                              "agendas › Créer un agenda »), pour ne pas importer vos événements personnels. "
                              "L'app lit l'agenda sans garder votre mot de passe ni votre jeton Google : le lien "
                              "passe par le service de connexion du lab.",
        'brancher': "1. **Réglages › Connexions › Ajouter › Google Agenda**. 2. Cliquez « Relier Google » si l'app "
                    "le demande et acceptez l'accès en lecture à vos agendas. 3. « Tester » : la liste de vos "
                    "agendas s'affiche ; cochez celui de l'activité et enregistrez. 4. « Synchroniser » : la "
                    "première fois, les 12 derniers mois sont repris. Ensuite, synchronisez quand vous ouvrez "
                    "l'app (bouton « Synchroniser l'agenda » de l'accueil).",
        'quoi_saisir_pour_l_affectation': COMMUN_TITRE,
        'verifier': VERIFIER,
        'problemes_frequents': "**« Reliez votre compte Google »** : le lien a expiré ou n'a jamais été fait ; "
                               "cliquez « Relier Google ». **Aucun agenda coché** : « Tester » puis cochez l'agenda "
                               "de l'activité. " + PROBLEMES_COMMUNS,
    },
    'zen_agenda': {
        'a_quoi_ca_sert': "Zen Agenda n'offre pas d'accès direct : ses rendez-vous arrivent dans l'app en passant "
                          "par un agenda Google que Zen Agenda tient à jour.",
        'avant_de_commencer': "Un compte Google. Dans Zen Agenda, activez la **synchronisation vers Google Agenda** "
                              "et choisissez (ou créez) un agenda Google réservé à cette synchronisation.",
        'brancher': "1. Dans Zen Agenda : réglages › synchronisation Google › activez-la vers l'agenda dédié. 2. "
                    "Dans l'app : **Réglages › Connexions › Ajouter › Zen Agenda (via Google)**, « Relier Google » "
                    "si demandé. 3. « Tester », cochez l'agenda tenu par Zen Agenda, enregistrez. 4. « Synchroniser ».",
        'quoi_saisir_pour_l_affectation': "Gardez dans Zen Agenda le nom du client et la prestation dans le titre "
                                          "(« Nom Prénom — Prestation ») et l'adresse du client. **Ne modifiez pas "
                                          "ces rendez-vous dans Google** : toujours dans Zen Agenda, sinon la "
                                          "synchronisation suivante de Zen les remettra comme avant.",
        'verifier': VERIFIER,
        'problemes_frequents': "**Rien n'arrive** : vérifiez dans Google Agenda que l'agenda tenu par Zen se "
                               "remplit ; sinon la synchronisation côté Zen Agenda est coupée. " + PROBLEMES_COMMUNS,
    },
    'planity': {
        'a_quoi_ca_sert': "Retrouver dans l'app les rendez-vous pris sur Planity, sans ressaisie.",
        'avant_de_commencer': "Planity n'offre pas d'accès direct aux applications. Deux chemins : l'**export vers "
                              "Google Agenda** proposé par Planity (puis le connecteur Google Agenda de l'app), ou le "
                              "**lien d'abonnement iCal** de votre agenda Planity (adresse secrète en https:// ou "
                              "webcal://), à coller ici.",
        'brancher': "1. Dans Planity : réglages de l'agenda › synchronisation ou export › copiez le lien d'abonnement "
                    "(iCal / ICS). 2. Dans l'app : **Réglages › Connexions › Ajouter › Planity**, collez l'adresse "
                    "secrète, enregistrez (elle n'est plus jamais réaffichée). 3. « Tester ». Les 12 derniers mois "
                    "sont repris en tâche de fond, puis l'agenda est relu tous les quarts d'heure.",
        'quoi_saisir_pour_l_affectation': "Les titres viennent de Planity (nom de la prestation de la plateforme). "
                                          "Qualifiez le premier RDV de chaque prestation avec « toujours comme ça » : "
                                          "la règle d'import reliera ensuite automatiquement ce nom à votre "
                                          "prestation.",
        'verifier': VERIFIER,
        'problemes_frequents': "**Adresse refusée** : elle doit commencer par https:// ou webcal:// ; **L'agenda ne "
                               "répond pas** : le lien a peut-être été régénéré dans Planity, recopiez-le. "
                               + PROBLEMES_COMMUNS,
    },
    'treatwell': {
        'a_quoi_ca_sert': "Retrouver dans l'app les rendez-vous pris sur Treatwell, sans ressaisie.",
        'avant_de_commencer': "Treatwell n'offre pas d'accès direct aux applications. Deux chemins : la "
                              "**synchronisation vers Google Agenda** proposée par Treatwell Connect (puis le "
                              "connecteur Google Agenda), ou le **lien d'abonnement iCal** de votre agenda Treatwell, "
                              "à coller ici.",
        'brancher': "1. Dans Treatwell Connect : paramètres du calendrier › synchronisation › copiez le lien iCal. 2. "
                    "Dans l'app : **Réglages › Connexions › Ajouter › Treatwell**, collez l'adresse secrète, "
                    "enregistrez. 3. « Tester ». Les 12 derniers mois sont repris en tâche de fond, puis l'agenda "
                    "est relu tous les quarts d'heure.",
        'quoi_saisir_pour_l_affectation': "Les titres viennent de Treatwell. Qualifiez le premier RDV de chaque "
                                          "prestation avec « toujours comme ça » : la règle d'import fera le reste.",
        'verifier': VERIFIER,
        'problemes_frequents': "**Adresse refusée** : https:// ou webcal:// seulement. **Commission** : la "
                               "commission Treatwell se règle sur le canal de vente « Treatwell ». " + PROBLEMES_COMMUNS,
    },
    'ical': {
        'a_quoi_ca_sert': "Lire n'importe quel agenda qui publie un lien d'abonnement iCal (Apple Calendrier "
                          "partagé, Proton, logiciels de réservation…). Lecture seule.",
        'avant_de_commencer': "Un agenda dédié à l'activité et son **adresse secrète iCal** (https:// ou webcal://). "
                              "Cette adresse donne accès à tout l'agenda : l'app la garde chiffrée et ne la "
                              "réaffiche jamais.",
        'brancher': "1. Copiez l'adresse secrète iCal de l'agenda. 2. **Réglages › Connexions › Ajouter › iCal**, "
                    "collez-la, enregistrez. 3. « Tester ». Reprise des 12 derniers mois en tâche de fond, puis "
                    "relecture tous les quarts d'heure.",
        'quoi_saisir_pour_l_affectation': COMMUN_TITRE,
        'verifier': VERIFIER,
        'problemes_frequents': "**Adresse refusée** : elle doit viser un service public en https:// (ou webcal://). "
                               + PROBLEMES_COMMUNS,
    },
}


def charger(apps, schema_editor):
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    for slug, contenu in GUIDES.items():
        c = TypeConnecteur.objects.filter(slug=slug).first()
        guide = ArticleAide.objects.filter(slug=f"guide-{slug.replace('_', '-')}").first()
        if guide is not None:
            guide.sections = [{**s, 'contenu': contenu.get(s['id']) or s.get('contenu', '')} for s in guide.sections]
            guide.publie, guide.version, guide.mis_a_jour_le = True, guide.version + 1, maintenant
            guide.save()
        if c is not None:
            if slug in ('planity', 'treatwell'):
                c.champs_configuration = [CHAMP_ICAL]
            c.statut = 'disponible'
            c.save(update_fields=['statut', 'champs_configuration'])


class Migration(migrations.Migration):
    dependencies = [('api', '0009_connexions')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
