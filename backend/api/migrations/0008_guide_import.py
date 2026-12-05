"""Lot 6 : guide du connecteur « Import de fichier » et article « Importer ses prestations », publiés."""
from django.db import migrations
from django.utils import timezone

GUIDE = {
    'a_quoi_ca_sert': "Reprendre en une fois vos prestations, vos clients (et plus tard vos articles) depuis un "
                      "tableur, un copier-coller, vos contacts (vCard), l'export d'une plateforme (Planity, Treatwell, "
                      "Wecasa) ou un export de Pro Domicile. Rien n'est écrit avant que vous cliquiez « Appliquer ».",
    'avant_de_commencer': "Un fichier par objet : prestations, clients ou articles. Le plus simple est de partir du "
                          "**gabarit** téléchargeable (Imports › Nouvel import) : une ligne d'en-têtes, une ligne par "
                          "élément. Formats lus : CSV (séparateur ; , ou tabulation), Excel .xlsx, vCard, texte collé. "
                          "10 Mo au plus.",
    'brancher': "1. **Imports › Nouvel import** : choisissez l'objet et la source. 2. Déposez le fichier ou collez le "
                "tableau. 3. L'analyse reconnaît les colonnes ; corrigez la correspondance si besoin (elle est "
                "mémorisée pour la prochaine fois). 4. Vérifiez l'aperçu, décidez pour chaque doublon (créer, mettre à "
                "jour ou ignorer). 5. Appliquez.",
    'quoi_saisir_pour_l_affectation': "Colonnes des prestations : nom, variante, duree_minutes, prix_ttc, taux_tva "
                                      "(20, 10, 5,5 ou 0), categorie. Colonnes des clients : nom, prenom, telephone, "
                                      "email, adresse, code_postal, ville, notes. Une ligne avec une variante ajoute "
                                      "cette variante à la prestation du même nom.",
    'verifier': "Le rapport affiche ce qui a été créé, mis à jour, ignoré, et les lignes en erreur avec leur motif. "
                "L'historique des imports garde chaque import ; un import appliqué s'annule tant que rien de ce qu'il "
                "a créé n'a servi.",
    'problemes_frequents': "**Colonne non reconnue** : choisissez-la dans la correspondance. **Ligne en erreur** "
                           "(prix manquant, durée invalide, TVA hors liste, nom vide) : elle est ignorée, les autres "
                           "passent ; corrigez le fichier et réimportez-la. **Doublon** : par défaut il est ignoré ; "
                           "choisissez « mettre à jour » pour reprendre le prix et la durée du fichier. **Excel ancien "
                           "(.xls)** : enregistrez-le en .xlsx ou en CSV. **Annulation refusée** : un élément créé a "
                           "déjà servi (rendez-vous) ; la liste vous dit lequel.",
}

ARTICLE = [
    ('trois-facons', 'Trois façons de commencer', "**Les modèles de votre métier** : l'app propose les prestations "
     "courantes de votre métier, à ajuster. **Un fichier** : partez du gabarit CSV ou de l'export de votre ancien "
     "outil. **Votre agenda** : une fois votre agenda relié, l'app propose les titres de rendez-vous qui reviennent "
     "au moins 3 fois sur les 12 derniers mois, avec leur durée la plus fréquente."),
    ('apercu', 'Rien n’est écrit avant « Appliquer »', "Le dépôt, l'analyse et l'aperçu ne modifient rien. Vous voyez "
     "ligne par ligne ce qui sera créé, ce qui existe déjà (même nom, sans tenir compte des accents ni des "
     "majuscules) et ce qui est en erreur."),
    ('annuler', 'Se tromper sans risque', "Un import appliqué s'annule depuis l'historique tant qu'aucune prestation "
     "créée n'a servi dans un rendez-vous : les éléments créés sont retirés, les éléments mis à jour retrouvent "
     "leur valeur d'avant."),
    ('exporter', 'Exporter', "L'export produit exactement le même format que l'import : vous pouvez le modifier dans "
     "un tableur et le réimporter sans retouche. La fiche santé des clients n'est jamais exportée."),
]


def charger(apps, schema_editor):
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    guide = ArticleAide.objects.filter(slug='guide-import-fichier').first()
    connecteur = TypeConnecteur.objects.filter(slug='import_fichier').first()
    if guide is not None:
        guide.sections = [{**s, 'contenu': GUIDE.get(s['id']) or s.get('contenu', '')} for s in guide.sections]
        guide.publie, guide.version, guide.mis_a_jour_le = True, guide.version + 1, maintenant
        guide.save()
    if connecteur is not None:
        connecteur.statut = 'disponible'
        connecteur.save(update_fields=['statut'])
    article = ArticleAide.objects.filter(slug='importer-ses-prestations').first()
    if article is not None:
        article.sections = [{'id': i, 'titre': t, 'contenu': c} for i, t, c in ARTICLE]
        article.publie, article.version, article.mis_a_jour_le = True, article.version + 1, maintenant
        article.save()


class Migration(migrations.Migration):
    dependencies = [('api', '0007_guides_paiements_et_articles')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
