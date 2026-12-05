"""Lot 16 : guide Outlook publié et connecteur passé « disponible » ; guide iCal complété (lecture seule,
jamais écrit) ; guides Google Agenda et Outlook : écriture des RDV quand l'app fait foi (DECISIONS.md, D22)."""
from django.db import migrations
from django.utils import timezone

COMMUN_TITRE = ("Titre de l'événement : « Nom Prénom — Prestation » (le tiret long ou un tiret entouré d'espaces "
                "sépare le client de la prestation). Adresse du client dans « Lieu ». Téléphone ou email du client "
                "dans la description : l'app retrouve ainsi la bonne fiche. Les rendez-vous que l'app écrit "
                "suivent la même convention et portent le code de référence du RDV dans la description.")
QUI_FAIT_FOI = ("**Quel agenda fait foi ?** (Réglages › Profil) — **L'app** : vos rendez-vous créés, déplacés ou "
                "annulés dans l'app sont écrits dans l'« agenda d'écriture » choisi sur la connexion ; l'agenda "
                "reste lu pour reprendre ce que vous y notez. **L'agenda externe** : l'app ne l'écrit jamais, elle "
                "le lit et l'enrichit seulement.")
VERIFIER = ("Réglages › Connexions : l'état passe à « Connectée » et la date de dernière synchro s'affiche. Les "
            "nouveaux rendez-vous apparaissent dans « À traiter » (à qualifier). L'historique des exécutions "
            "affiche ce qui a été importé, déplacé ou supprimé. Si l'app fait foi : créez un RDV d'essai dans "
            "l'app, il apparaît dans l'agenda d'écriture en quelques secondes ; annulez-le, il en disparaît.")
PROBLEMES_COMMUNS = ("**Client en double** : qualifiez le RDV en choisissant la bonne fiche, puis fusionnez ; "
                     "mettez le téléphone dans la description des prochains RDV. **Événement personnel importé** : "
                     "« Ignorer » avec « toujours comme ça » crée une règle qui l'ignorera à l'avenir. **Conflit** : "
                     "le RDV a été modifié dans l'app et dans l'agenda ; choisissez quelle version garder (rien "
                     "n'est écrasé sans vous). **Événement récurrent** : seule la première occurrence est lue ; "
                     "créez plutôt un événement par rendez-vous.")
ECRITURE_PROBLEMES = ("**« Rendez-vous non écrit dans l'agenda »** (À traiter) : le compte relié ne peut pas "
                      "modifier l'agenda d'écriture, ou la session a expiré ; corrigez puis « Synchroniser » : "
                      "l'écriture est retentée. L'app n'écrit qu'avec votre session ouverte : une modification faite "
                      "app fermée est écrite à la prochaine ouverture.")

GUIDES = {
    'outlook': {
        'a_quoi_ca_sert': "Relier votre agenda Outlook (Microsoft 365, Outlook.com) : chaque nouvel événement devient "
                          "un rendez-vous « à qualifier », les déplacements et suppressions sont repris avec une "
                          "trace ; et, si l'app fait foi, vos rendez-vous de l'app sont écrits dans Outlook.",
        'avant_de_commencer': "Un agenda Outlook **dédié à l'activité** (Outlook › Calendrier › « Ajouter un "
                              "calendrier » › « Créer un calendrier vide »), pour ne pas importer vos événements "
                              "personnels. L'app ne garde ni votre mot de passe ni votre jeton Microsoft : le lien "
                              "passe par le service de connexion du lab. " + QUI_FAIT_FOI,
        'brancher': "1. **Réglages › Connexions › Ajouter › Outlook**. 2. Cliquez « Relier Microsoft » si l'app le "
                    "demande et acceptez l'accès à vos calendriers. 3. « Tester » : la liste de vos calendriers "
                    "s'affiche ; cochez celui de l'activité (lecture) et choisissez-le comme **agenda d'écriture** "
                    "si l'app fait foi ; enregistrez. 4. « Synchroniser » : la première fois, les 12 derniers mois "
                    "sont repris. Ensuite, la synchronisation se fait à l'ouverture de l'accueil et de l'agenda.",
        'quoi_saisir_pour_l_affectation': COMMUN_TITRE,
        'verifier': VERIFIER,
        'problemes_frequents': "**« Reliez votre compte Microsoft »** : le lien a expiré ou n'a jamais été fait ; "
                               "cliquez « Relier Microsoft ». **Compte professionnel refusé** : l'administrateur de "
                               "votre Microsoft 365 doit autoriser l'accès aux calendriers. **Aucun calendrier "
                               "coché** : « Tester » puis cochez-le. " + ECRITURE_PROBLEMES + " " + PROBLEMES_COMMUNS,
    },
    'ical': {
        'a_quoi_ca_sert': "Lire n'importe quel agenda qui publie un lien d'abonnement iCal (Apple Calendrier "
                          "partagé, Proton, Infomaniak, logiciels de réservation…). **Lecture seule** : un lien iCal "
                          "ne permet pas d'écrire, l'app n'y écrit donc jamais, même quand elle fait foi.",
        'avant_de_commencer': "Un agenda dédié à l'activité et son **adresse secrète iCal** (https:// ou webcal://). "
                              "Cette adresse donne accès à tout l'agenda : l'app la garde chiffrée et ne la "
                              "réaffiche jamais. Où la trouver : Apple Calendrier › clic droit sur l'agenda › "
                              "Partager › « Agenda public » ; Proton Calendar › Paramètres › Partager par lien ; "
                              "Outlook.com › Paramètres › Calendriers partagés › Publier (lien ICS).",
        'brancher': "1. Copiez l'adresse secrète iCal de l'agenda. 2. **Réglages › Connexions › Ajouter › iCal**, "
                    "collez-la, enregistrez. 3. « Tester ». Reprise des 12 derniers mois en tâche de fond, puis "
                    "relecture tous les quarts d'heure (aucune session n'est nécessaire).",
        'quoi_saisir_pour_l_affectation': COMMUN_TITRE.split(' Les rendez-vous que')[0],
        'verifier': VERIFIER.split(' Si l\'app fait foi')[0],
        'problemes_frequents': "**Adresse refusée** : elle doit viser un service public en https:// (ou webcal://), "
                               "jamais une adresse du réseau local. **Mes RDV de l'app n'apparaissent pas dans cet "
                               "agenda** : normal, iCal est en lecture seule ; pour l'écriture, reliez Google Agenda "
                               "ou Outlook. **Délai** : certains services ne mettent à jour leur flux que toutes les "
                               "heures. " + PROBLEMES_COMMUNS,
    },
    'google_agenda': {
        'a_quoi_ca_sert': "Retrouver dans l'app les rendez-vous que vous notez dans Google Agenda : chaque nouvel "
                          "événement devient un rendez-vous « à qualifier », que vous complétez en un geste "
                          "(prestation, client). Les déplacements et suppressions sont repris, avec une trace. Si "
                          "l'app fait foi, vos rendez-vous de l'app sont écrits dans l'agenda d'écriture.",
        'brancher': "1. **Réglages › Connexions › Ajouter › Google Agenda**. 2. Cliquez « Relier Google » si l'app "
                    "le demande et acceptez l'accès à vos agendas. 3. « Tester » : la liste de vos agendas "
                    "s'affiche ; cochez celui de l'activité (lecture) et choisissez-le comme **agenda d'écriture** "
                    "si l'app fait foi ; enregistrez. 4. « Synchroniser » : la première fois, les 12 derniers mois "
                    "sont repris. Ensuite, synchronisez quand vous ouvrez l'app (bouton « Synchroniser l'agenda » "
                    "de l'accueil). " + QUI_FAIT_FOI,
    },
}


def charger(apps, schema_editor):
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    for slug, contenu in GUIDES.items():
        guide = ArticleAide.objects.filter(slug=f"guide-{slug.replace('_', '-')}").first()
        if guide is not None:
            guide.sections = [{**s, 'contenu': contenu.get(s['id']) or s.get('contenu', '')} for s in guide.sections]
            guide.publie, guide.version, guide.mis_a_jour_le = True, guide.version + 1, maintenant
            guide.save()
        c = TypeConnecteur.objects.filter(slug=slug).first()
        if c is not None and c.statut != 'disponible':
            c.statut = 'disponible'
            c.save(update_fields=['statut'])


class Migration(migrations.Migration):
    dependencies = [('api', '0021_liens_paiement')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
