"""Données de départ, idempotentes : ne recrée ni n'écrase rien d'existant.

- Règle « Listes communes initiales » : métiers et prestations modèles (esthéticienne, masseuse).
- Règle « Catalogue de connecteurs et articles de départ » : connecteurs (tous « bientôt » : un
  connecteur ne passe « disponible » qu'au lot qui le livre, avec son guide complet) et articles de
  départ (non publiés tant qu'ils ne sont pas rédigés). La section « quoi saisir pour
  l'affectation » de chaque guide reprend le cahier des charges.
"""
from django.db import migrations
from django.utils import timezone

METIERS = [
    # slug, nom, données de santé possibles
    ('estheticienne', 'Esthéticienne', True),
    ('coiffeuse', 'Coiffeuse', False),
    ('prothesiste-ongulaire', 'Prothésiste ongulaire', False),
    ('maquilleuse', 'Maquilleuse', False),
    ('masseuse', 'Masseuse (bien-être)', True),
    ('socio-estheticienne', 'Socio-esthéticienne', True),
    ('autre', 'Autre', False),
]

MODELAGES = [
    ('Modelage bien-être du dos (30 min)', 30),
    ('Modelage bien-être du corps (60 min)', 60),
    ('Modelage bien-être du corps (90 min)', 90),
    ('Modelage visage et crâne', None),
    ('Modelage des pieds', None),
]
MODELES = {
    'estheticienne': [(n, None) for n in [
        'Épilation sourcils', 'Épilation lèvre', 'Épilation aisselles', 'Épilation maillot',
        'Épilation demi-jambes', 'Épilation jambes entières', 'Soin du visage', 'Manucure',
        'Beauté des pieds', 'Pose de vernis semi-permanent', 'Rehaussement de cils', 'Teinture de cils',
    ]] + MODELAGES,
    'masseuse': MODELAGES,
}

CHAMP_CLE = {'cle': 'cle_api', 'libelle': "Clé d'API", 'type': 'secret'}
CHAMP_WEBHOOK = {'cle': 'secret_webhook', 'libelle': 'Secret de signature du webhook', 'type': 'secret'}
CHAMP_ICAL = {'cle': 'url_ical', 'libelle': 'Adresse secrète iCal', 'type': 'secret'}
CHAMP_AGENDAS = {'cle': 'agendas_selectionnes', 'libelle': 'Agendas à lire', 'type': 'agendas'}
CHAMP_ECRITURE = {'cle': 'agenda_ecriture', 'libelle': "Agenda d'écriture", 'type': 'agenda'}

# slug, nom, catégorie, ordre, capacités, champs de configuration, moyens d'affectation, « quoi saisir »
CONNECTEURS = [
    ('stripe', 'Stripe', 'paiement', 10, {'lit_paiements': True, 'recoit_webhook': True},
     [CHAMP_CLE, CHAMP_WEBHOOK], ['lien_direct', 'code_reference', 'score_auto'],
     "Toujours envoyer le lien de paiement depuis le RDV, jamais un lien créé dans Stripe. Acomptes et "
     "bons cadeaux : un lien de paiement distinct pour les acomptes et un par bon cadeau, déclarés dans "
     "l'app ; ajouter au lien d'acompte le champ « date du rendez-vous »."),
    ('sumup', 'SumUp', 'paiement', 20, {'lit_paiements': True}, [CHAMP_CLE],
     ['code_reference', 'score_auto'],
     "Taper le code du RDV dans la description de l'encaissement (bouton « copier » sur l'écran de "
     "clôture) ; un seul compte pour l'activité ; encaisser pendant le RDV ou juste après."),
    ('virement', 'Virement', 'paiement', 30, {}, [], ['code_reference', 'saisie_depuis_rdv'],
     "Le client met le code du RDV dans le libellé du virement (il est présent sur la facture et la "
     "confirmation)."),
    ('lydia', 'Lydia / Sumeria', 'paiement', 40, {}, [], ['code_reference', 'saisie_depuis_rdv'],
     "Le code du RDV dans le message du paiement, ou saisie depuis l'écran du RDV."),
    ('paypal', 'PayPal', 'paiement', 50, {}, [], ['code_reference', 'saisie_depuis_rdv'],
     "Le code du RDV dans le message du paiement, ou saisie depuis l'écran du RDV."),
    ('especes', 'Espèces', 'paiement', 60, {}, [], ['saisie_depuis_rdv'],
     "Saisir le paiement depuis l'écran de clôture du RDV."),
    ('cheque', 'Chèque', 'paiement', 70, {}, [], ['saisie_depuis_rdv'],
     "Saisir le paiement depuis l'écran de clôture du RDV."),
    ('google_agenda', 'Google Agenda', 'agenda', 110, {'lit_agenda': True, 'ecrit_agenda': True},
     [CHAMP_AGENDAS, CHAMP_ECRITURE], [],
     "Un agenda dédié à l'activité ; titre « Nom Prénom — Prestation » ; adresse dans Lieu ; téléphone "
     "ou email dans la description."),
    ('outlook', 'Outlook', 'agenda', 120, {'lit_agenda': True, 'ecrit_agenda': True},
     [CHAMP_AGENDAS, CHAMP_ECRITURE], [],
     "Un agenda dédié à l'activité ; titre « Nom Prénom — Prestation » ; adresse dans Lieu ; téléphone "
     "ou email dans la description."),
    ('zen_agenda', 'Zen Agenda (via Google)', 'agenda', 130, {'lit_agenda': True}, [CHAMP_AGENDAS], [],
     "Activer la synchronisation de Zen Agenda vers un agenda Google dédié à l'activité et le désigner "
     "dans l'app ; ne pas modifier ces RDV dans Google, toujours dans Zen Agenda."),
    ('ical', 'iCal', 'agenda', 140, {'lit_agenda': True}, [CHAMP_ICAL], [],
     "Un agenda dédié à l'activité ; titre « Nom Prénom — Prestation » ; adresse dans Lieu."),
    ('planity', 'Planity', 'agenda', 150, {'lit_agenda': True}, [], [],
     "Export vers Google Agenda ou flux iCal ; relier une fois chaque nom de prestation de la plateforme "
     "(règle d'import mémorisée)."),
    ('treatwell', 'Treatwell', 'agenda', 160, {'lit_agenda': True}, [], [],
     "Export vers Google Agenda ou flux iCal ; relier une fois chaque nom de prestation de la plateforme "
     "(règle d'import mémorisée)."),
    ('wecasa', 'Wecasa', 'import', 210, {'importe_fichier': True}, [], ['score_auto', 'manuelle'],
     "Importer ou saisir chaque relevé de versement."),
    ('import_fichier', 'Import de fichier', 'import', 220, {'importe_fichier': True}, [], [],
     "Un fichier par objet (prestations, clients ou articles) ; partir du gabarit téléchargeable."),
]

SECTIONS_GUIDE = [
    ('a_quoi_ca_sert', 'À quoi ça sert'),
    ('avant_de_commencer', 'Avant de commencer'),
    ('brancher', 'Brancher'),
    ('quoi_saisir_pour_l_affectation', "Quoi saisir pour l'affectation"),
    ('verifier', 'Vérifier'),
    ('problemes_frequents', 'Problèmes fréquents'),
]

ARTICLES = [
    ('premiers-pas', 'Premiers pas', 'premiers_pas', 'démarrage assistant profil'),
    ('arrhes-ou-acompte', 'Arrhes ou acompte', 'comprendre_les_chiffres', 'avance réservation annulation'),
    ('tva-a-l-encaissement', "TVA à l'encaissement", 'comprendre_les_chiffres', 'tva exigibilité encaissement'),
    ('cout-de-revient-d-une-prestation', "Coût de revient d'une prestation", 'comprendre_les_chiffres',
     'coût matière marge'),
    ('risques-sur-les-trajets', 'Risques sur les trajets', 'comprendre_les_chiffres', 'risque amende trajet'),
    ('donnees-de-sante-et-consentement', 'Données de santé et consentement', 'faq', 'santé consentement rgpd'),
    ('importer-ses-prestations', 'Importer ses prestations', 'premiers_pas', 'import csv excel'),
]


def charger(apps, schema_editor):
    Metier = apps.get_model('api', 'Metier')
    ModelePrestation = apps.get_model('api', 'ModelePrestation')
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()

    metiers = {}
    for ordre, (slug, nom, sante) in enumerate(METIERS, start=1):
        metiers[slug], _ = Metier.objects.get_or_create(
            slug=slug, defaults={'nom': nom, 'donnees_sante_possibles': sante, 'ordre_affichage': ordre})
    for slug, modeles in MODELES.items():
        for nom, duree in modeles:
            ModelePrestation.objects.get_or_create(metier=metiers[slug], nom=nom,
                                                   defaults={'duree_minutes': duree, 'taux_tva': '20'})

    for slug, titre, categorie, mots in ARTICLES:
        ArticleAide.objects.get_or_create(slug=slug, defaults={
            'titre': titre, 'categorie': categorie, 'mots_cles': mots, 'mis_a_jour_le': maintenant,
            'publie': False, 'sections': [{'id': 'a-rediger', 'titre': titre, 'contenu': ''}]})

    for slug, nom, cat, ordre, capacites, champs, moyens, quoi_saisir in CONNECTEURS:
        connecteur, _ = TypeConnecteur.objects.get_or_create(slug=slug, defaults={
            'nom': nom, 'categorie': cat, 'statut': 'bientot', 'ordre': ordre, 'capacites': capacites,
            'champs_configuration': champs, 'moyens_affectation': moyens})
        sections = [{'id': sid, 'titre': titre, 'contenu': quoi_saisir if sid == 'quoi_saisir_pour_l_affectation' else ''}
                    for sid, titre in SECTIONS_GUIDE]
        guide, _ = ArticleAide.objects.get_or_create(slug=f"guide-{slug.replace('_', '-')}", defaults={
            'titre': f'Guide : {nom}', 'categorie': 'connecteur', 'mots_cles': nom.lower(),
            'mis_a_jour_le': maintenant, 'publie': False, 'sections': sections, 'connecteur': connecteur})
        if connecteur.guide_id is None:
            connecteur.guide = guide
            connecteur.save(update_fields=['guide'])


class Migration(migrations.Migration):
    dependencies = [('api', '0003_socle')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
