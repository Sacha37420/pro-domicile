"""Lot 8 : guides Stripe, SumUp et Wecasa, publiés ; connecteurs passés « disponible »."""
from django.db import migrations
from django.utils import timezone

GUIDES = {
    'stripe': {
        'a_quoi_ca_sert': "Les paiements en ligne (acomptes, arrhes, bons cadeaux, soldes) arrivent seuls dans "
                          "l'app, frais Stripe compris, et sont rattachés au bon rendez-vous. Les remboursements "
                          "faits dans Stripe apparaissent comme des paiements de signe inverse.",
        'avant_de_commencer': "Un compte Stripe actif. Dans Stripe, créez une **clé restreinte** en lecture "
                              "(Développeurs › Clés API › Créer une clé restreinte : lecture sur Charges, "
                              "PaymentIntents, Checkout Sessions, Balance). L'app la garde chiffrée et ne la "
                              "réaffiche jamais.",
        'brancher': "1. **Réglages › Connexions › Ajouter › Stripe** : collez la clé restreinte, enregistrez. 2. "
                    "Copiez l'**adresse de webhook** affichée. 3. Dans Stripe : Développeurs › Webhooks › Ajouter "
                    "un endpoint, collez l'adresse, choisissez les événements `checkout.session.completed`, "
                    "`charge.succeeded` et `charge.refunded`. 4. Copiez le **secret de signature** (whsec_…) de "
                    "l'endpoint et collez-le dans l'app (Configurer). 5. « Tester ». Les 12 derniers mois sont "
                    "repris en tâche de fond ; l'app rattrape ensuite chaque heure ce que le webhook aurait manqué.",
        'quoi_saisir_pour_l_affectation': "Envoyez toujours le lien de paiement depuis le RDV, jamais un lien "
                                          "créé dans Stripe. Pour les acomptes : un lien de paiement dédié, déclaré "
                                          "« acompte » dans l'app, avec le champ personnalisé « date du rendez-vous ». "
                                          "Pour les bons cadeaux : un lien (ou un produit) par bon, déclaré "
                                          "« bon_cadeau » : la vente crée le bon, jamais une affectation à un RDV.",
        'verifier': "Encaissements : le paiement apparaît avec ses frais. « À traiter » propose les rattachements "
                    "incertains. Réglages › Connexions : état « Connectée » et dernière synchro.",
        'problemes_frequents': "**Signature refusée (400 dans Stripe)** : le secret whsec_ saisi n'est pas celui de "
                               "cet endpoint ; recopiez-le. **Adresse compromise** : « Régénérer l'adresse » (l'ancienne "
                               "cesse aussitôt de fonctionner) puis mettez à jour l'endpoint dans Stripe. **Frais à 0** : "
                               "la clé restreinte n'a pas la lecture des Balance transactions. **Clé refusée** : clé "
                               "révoquée ou en mode test.",
    },
    'sumup': {
        'a_quoi_ca_sert': "Les encaissements faits au terminal SumUp pendant ou juste après le RDV arrivent seuls "
                          "et sont rattachés au rendez-vous (montant proche du reste à payer, heure du RDV).",
        'avant_de_commencer': "Un compte SumUp. Créez une **clé d'API** personnelle (SumUp › Réglages › Développeurs, "
                              "ou le portail développeur SumUp). Un seul compte SumUp pour l'activité.",
        'brancher': "1. **Réglages › Connexions › Ajouter › SumUp** : collez la clé, enregistrez. 2. « Tester ». "
                    "Les 12 derniers mois sont repris en tâche de fond ; ensuite l'app lit les transactions tous "
                    "les quarts d'heure.",
        'quoi_saisir_pour_l_affectation': "Tapez le **code du RDV** dans la description de l'encaissement (bouton "
                                          "« copier » sur l'écran de clôture) : le rattachement est alors certain. "
                                          "Sans code, encaissez pendant le RDV ou dans les 2 heures qui suivent sa fin.",
        'verifier': "Encaissements : chaque transaction réussie apparaît (moyen « terminal »). Les rattachements "
                    "incertains sont proposés dans « À traiter ».",
        'problemes_frequents': "**Clé refusée** : clé révoquée ; créez-en une nouvelle. **Paiement non rattaché** : "
                               "deux RDV au même moment, ou montant différent du reste à payer ; choisissez dans "
                               "Rapprochement. **Frais** : SumUp ne les donne pas transaction par transaction ; "
                               "saisissez-les en charge mensuelle.",
    },
    'wecasa': {
        'a_quoi_ca_sert': "Les versements de la plateforme arrivent en un seul virement pour plusieurs RDV : l'app "
                          "les répartit sur les rendez-vous du canal, commission comprise, et compare chaque année "
                          "son total à l'attestation de la plateforme.",
        'avant_de_commencer': "Un canal de vente « Wecasa » de type **plateforme** (Réglages › Canaux de vente), "
                              "avec sa commission. Le relevé des versements exporté depuis votre espace "
                              "professionnel (CSV ou Excel).",
        'brancher': "1. **Réglages › Connexions › Importer un relevé** : choisissez le canal, déposez le relevé. "
                    "2. Chaque versement devient un paiement « versement de plateforme » (un relevé réimporté ne "
                    "crée pas de doublon). 3. Validez la répartition proposée dans Rapprochement. 4. En début "
                    "d'année : **Encaissements › Attestations**, saisissez le montant de l'attestation annuelle.",
        'quoi_saisir_pour_l_affectation': "Colonnes lues : date, montant (ou brut), commission, net, référence, "
                                          "début et fin de période. Mettez le canal Wecasa sur chaque RDV pris par "
                                          "la plateforme : la répartition ne propose que les RDV de ce canal.",
        'verifier': "Rapprochement : chaque versement est réparti, la commission en frais de chaque RDV. "
                    "Attestations : l'écart entre l'attestation et l'app est affiché.",
        'problemes_frequents': "**Relevé illisible** : il faut au moins les colonnes date et montant (ou net). "
                               "**Écart à l'attestation** : un RDV sans canal Wecasa, ou un versement non importé. "
                               "**Versement sans RDV proposé** : la période du relevé ne couvre pas les RDV, ou ils "
                               "sont déjà payés.",
    },
}


def charger(apps, schema_editor):
    TypeConnecteur = apps.get_model('api', 'TypeConnecteur')
    ArticleAide = apps.get_model('api', 'ArticleAide')
    maintenant = timezone.now()
    for slug, contenu in GUIDES.items():
        guide = ArticleAide.objects.filter(slug=f'guide-{slug}').first()
        if guide is not None:
            guide.sections = [{**s, 'contenu': contenu.get(s['id']) or s.get('contenu', '')} for s in guide.sections]
            guide.publie, guide.version, guide.mis_a_jour_le = True, guide.version + 1, maintenant
            guide.save()
        TypeConnecteur.objects.filter(slug=slug).update(statut='disponible')


class Migration(migrations.Migration):
    dependencies = [('api', '0011_bons_webhooks')]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
