"""Module stock : CUMP, validation d'un achat, sorties de stock à la clôture (et leur inverse à la
réouverture), inventaire, coût de revient, alerte de seuil. Rien ne tourne si le module est désactivé
(les données déjà saisies restent). Voir DECISIONS.md, D15."""
from collections import OrderedDict
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from ..erreurs import Conflit
from ..models import Achat, Article, LigneAchat, LigneRecette, MouvementStock, ProfilPro, RendezVous
from . import a_traiter, crochets

ZERO = Decimal('0')
CENT = Decimal('0.01')
Q6 = Decimal('0.000001')
Q3 = Decimal('0.001')
MSG_MODULE_INACTIF = ('Le module stock est désactivé dans vos réglages : réactivez-le pour gérer vos articles, '
                      'achats et inventaires (vos données sont conservées).')


def arrondi(v: Decimal, pas=CENT) -> Decimal:
    return Decimal(v).quantize(pas, rounding=ROUND_HALF_UP)


# ── Module ───────────────────────────────────────────────────────────────────
def module_actif(owner_email: str) -> bool:
    """Règle « Modules stock et déplacements activables » (sans profil : réglages par défaut, actif)."""
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    return profil is None or profil.module_actif('stock')


def exiger_module(owner_email: str) -> None:
    if not module_actif(owner_email):
        raise PermissionDenied(MSG_MODULE_INACTIF)


# ── Quantité en stock et CUMP ────────────────────────────────────────────────
def etat(mouvements) -> tuple[Decimal, Decimal]:
    """(quantité en stock, CUMP HT par unité d'usage) depuis les mouvements, dans l'ordre du journal.
    Une entrée (quantité positive) recalcule le CUMP ; une sortie se fait au CUMP, qui ne change pas.
    Stock vide ou négatif : la prochaine entrée fixe le CUMP à son propre coût."""
    q, c = ZERO, ZERO
    for m in sorted(mouvements, key=lambda m: (m.date, m.pk or 0)):
        if m.quantite > 0:
            c = m.cout_unitaire_ht if q <= 0 else (q * c + m.quantite * m.cout_unitaire_ht) / (q + m.quantite)
        q += m.quantite
    return q, arrondi(c, Q6)


def etat_article(article: Article) -> tuple[Decimal, Decimal]:
    cache = getattr(article, '_prefetched_objects_cache', {}).get('mouvements')
    return etat(cache if cache is not None else article.mouvements.all())


def mouvement(article: Article, type_: str, quantite: Decimal, cout=None, **kw) -> MouvementStock:
    """Écrit un mouvement au coût donné, sinon au CUMP du moment."""
    if cout is None:
        cout = etat_article(article)[1]
    return MouvementStock.objects.create(owner_email=article.owner_email, article=article, type=type_,
                                         quantite=arrondi(quantite, Q3), cout_unitaire_ht=arrondi(cout, Q6),
                                         date=kw.pop('date', None) or timezone.now(), **kw)


# ── Achats ───────────────────────────────────────────────────────────────────
def recalculer_totaux(achat: Achat) -> Achat:
    lignes = list(achat.lignes.all())
    achat.total_ht = sum((ligne.montant_ht() for ligne in lignes), ZERO)
    achat.total_tva = sum((ligne.montant_tva() for ligne in lignes), ZERO)
    achat.total_ttc = achat.total_ht + achat.total_tva
    achat.save(update_fields=['total_ht', 'total_tva', 'total_ttc'])
    return achat


def exiger_brouillon(achat: Achat) -> None:
    if achat.statut != 'brouillon':
        raise Conflit('Cet achat est validé : il ne se modifie plus. Une erreur se corrige par un mouvement '
                      'de stock (perte, retour) ou un inventaire.', statut=achat.statut)


@transaction.atomic
def valider(achat: Achat) -> dict:
    """Règle « Validation d'un achat » : une entrée de stock par ligne (quantité d'achat × facteur,
    coût unitaire HT = prix HT ÷ facteur), CUMP recalculé, achat figé."""
    achat = Achat.objects.select_for_update().get(pk=achat.pk)
    exiger_module(achat.owner_email)
    exiger_brouillon(achat)
    lignes = list(achat.lignes.select_related('article'))
    if not lignes:
        raise ValidationError({'lignes': 'Ajoutez au moins une ligne (article, quantité, prix) avant de valider.'})
    faits = []
    for ligne in lignes:
        a = ligne.article
        faits.append(mouvement(a, 'entree_achat', ligne.quantite_achat * a.facteur_conversion,
                               cout=ligne.prix_unitaire_ht / a.facteur_conversion, achat=achat,
                               commentaire=commentaire_achat(achat)))
    recalculer_totaux(achat)
    achat.statut = 'valide'
    achat.save(update_fields=['statut'])
    return {'id': achat.pk, 'statut': achat.statut,
            'mouvements': [{'id': m.pk, 'article': m.article_id, 'quantite': m.quantite,
                            'cout_unitaire_ht': m.cout_unitaire_ht} for m in faits]}


def commentaire_achat(achat: Achat) -> str:
    texte = f'Achat du {achat.date:%d/%m/%Y}'
    if achat.numero_facture_fournisseur:
        texte += f' — facture {achat.numero_facture_fournisseur}'
    return texte[:255]


# ── Sorties de stock à la clôture ────────────────────────────────────────────
def recettes_applicables(prestation_id: int, variante_id):
    """Lignes de recette d'une prestation : celles sans variante, plus celles de la variante faite."""
    return [r for r in LigneRecette.objects.filter(prestation_id=prestation_id).select_related('article')
            if r.variante_id is None or r.variante_id == variante_id]


def proposer_sorties(rdv: RendezVous) -> list[dict]:
    """Sorties proposées : recette de chaque prestation × quantité de la ligne, regroupées par article."""
    total: OrderedDict = OrderedDict()
    for ligne in rdv.lignes.all():
        for r in recettes_applicables(ligne.prestation_id, ligne.variante_id):
            if not r.article.actif:
                continue
            item = total.setdefault(r.article_id, {'article': r.article_id, 'article_nom': r.article.nom,
                                                   'unite_usage': r.article.unite_usage, 'quantite': ZERO})
            item['quantite'] += r.quantite * ligne.quantite
    for item in total.values():
        item['quantite'] = arrondi(item['quantite'], Q3)
    return list(total.values())


def sorties_proposees(rdv: RendezVous) -> dict:
    exiger_module(rdv.owner_email)
    return {'sorties': proposer_sorties(rdv)}


def preparer_cloture(rdv: RendezVous, donnees: dict) -> None:
    if module_actif(rdv.owner_email):
        donnees['sorties_stock'] = proposer_sorties(rdv)


def lire_sorties(rdv: RendezVous, sorties) -> list[tuple[Article, Decimal]]:
    if not isinstance(sorties, list):
        raise ValidationError({'sorties_stock': 'Attendu : la liste des produits consommés ({article, quantite}).'})
    lues = []
    for item in sorties:
        if not isinstance(item, dict) or not item.get('article'):
            raise ValidationError({'sorties_stock': 'Chaque produit consommé indique son article et sa quantité.'})
        article = Article.objects.filter(pk=item['article'], owner_email=rdv.owner_email).first()
        if article is None:
            raise ValidationError({'sorties_stock': 'Article introuvable.'})
        try:
            q = Decimal(str(item.get('quantite')).replace(',', '.'))
            if not q.is_finite():  # « NaN », « Infinity » : un refus, pas une erreur 500
                raise ValueError
        except Exception:
            raise ValidationError({'sorties_stock': f'Quantité invalide pour « {article.nom} ».'})
        if q < 0:
            raise ValidationError({'sorties_stock': f'Quantité négative pour « {article.nom} ».'})
        if q > 0:
            lues.append((article, q))
    return lues


def effets_cloture(rdv: RendezVous, corps: dict, resultat: dict, acces) -> None:
    """Règle « Sorties de stock à la clôture » : `sorties_stock` absent ou nul → la proposition
    (recalculée sur les lignes définitives) ; une liste → telle quelle (vide : rien ne sort)."""
    if not module_actif(rdv.owner_email):
        return
    sorties = corps.get('sorties_stock')
    lues = ([(Article.objects.get(pk=s['article']), s['quantite']) for s in proposer_sorties(rdv)]
            if sorties is None else lire_sorties(rdv, sorties))
    faits = [mouvement(article, 'sortie_rdv', -q, rendez_vous=rdv,
                       commentaire=f'Rendez-vous {rdv.code_reference or rdv.pk}'[:255]).pk
             for article, q in lues]
    if faits:
        resultat['sorties_stock'] = faits


def effets_reouverture(rdv: RendezVous, acces) -> None:
    """Réouverture : un mouvement inverse (retour) par article sorti, au coût de la sortie."""
    if not module_actif(rdv.owner_email):
        return
    par_article: dict = {}
    for m in rdv.mouvements_stock.filter(type__in=['sortie_rdv', 'retour']).select_related('article'):
        q, valeur, article = par_article.get(m.article_id, (ZERO, ZERO, m.article))
        par_article[m.article_id] = (q + m.quantite, valeur + m.quantite * m.cout_unitaire_ht, article)
    for q, valeur, article in par_article.values():
        if q < 0:
            mouvement(article, 'retour', -q, cout=valeur / q, rendez_vous=rdv,
                      commentaire=f'Réouverture du rendez-vous {rdv.code_reference or rdv.pk}'[:255])


# ── Inventaire ───────────────────────────────────────────────────────────────
@transaction.atomic
def inventaire(owner_email: str, comptages) -> dict:
    """Un mouvement « ajustement_inventaire » de l'écart (compté − en stock) par article compté."""
    exiger_module(owner_email)
    if not isinstance(comptages, list) or not comptages:
        raise ValidationError({'comptages': 'Attendu : la liste des articles comptés ({article, quantite}).'})
    faits = []
    for item in comptages:
        if not isinstance(item, dict) or not item.get('article'):
            raise ValidationError({'comptages': 'Chaque comptage indique son article et la quantité comptée.'})
        article = Article.objects.select_for_update().filter(pk=item['article'], owner_email=owner_email).first()
        if article is None:
            raise ValidationError({'comptages': 'Article introuvable.'})
        brut = item.get('quantite', item.get('quantite_comptee'))
        try:
            compte = Decimal(str(brut).replace(',', '.'))
            if not compte.is_finite():
                raise ValueError
        except Exception:
            raise ValidationError({'comptages': f'Quantité comptée invalide pour « {article.nom} ».'})
        if compte < 0:
            raise ValidationError({'comptages': f'Quantité comptée négative pour « {article.nom} ».'})
        en_stock, _ = etat_article(article)
        ecart = arrondi(compte - en_stock, Q3)
        if ecart != 0:
            m = mouvement(article, 'ajustement_inventaire', ecart, commentaire='Inventaire')
            faits.append({'id': m.pk, 'article': article.pk, 'avant': en_stock, 'compte': compte, 'ecart': ecart})
    return {'mouvements': faits}


# ── Coût de revient ──────────────────────────────────────────────────────────
def part_tva_cout(article: Article, franchise: bool) -> Decimal:
    """Part de la TVA d'achat qui est un coût, en fraction du HT. Franchise : toute la TVA ;
    réel : la part non récupérable. Moyenne pondérée (HT) des lignes d'achats validés de l'article ;
    sans achat validé, le taux par défaut de l'article (récupérable à 100 % au réel)."""
    lignes = list(LigneAchat.objects.filter(article=article, achat__statut='valide'))
    if not lignes:
        return Decimal(article.taux_tva_achat) / 100 if franchise else ZERO
    poids, somme = ZERO, ZERO
    for ligne in lignes:
        ht = ligne.quantite_achat * ligne.prix_unitaire_ht
        part = Decimal(ligne.taux_tva) / 100 * (1 if franchise else (1 - ligne.tva_recuperable_pct / 100))
        poids += ht
        somme += ht * part
    return somme / poids if poids else ZERO


def cout_de_revient(prestation, variante=None) -> dict:
    """Règle « Coût matière selon le régime » : Σ quantité de recette × CUMP HT, plus la TVA d'achat
    qui reste un coût (toute en franchise ; la part non récupérable au réel). Le temps est montré en
    minutes ; son coût arrive avec les charges (point d'extension COUT_TEMPS)."""
    profil = ProfilPro.objects.filter(owner_email=prestation.owner_email).first()
    franchise = (profil.regime_fiscal if profil else 'franchise_tva') == 'franchise_tva'
    actif = profil is None or profil.module_actif('stock')
    matieres, total = [], ZERO
    if actif:
        for r in recettes_applicables(prestation.pk, variante.pk if variante else None):
            _, cump = etat_article(r.article)
            ht = r.quantite * cump
            tva = ht * part_tva_cout(r.article, franchise)
            cout = arrondi(ht + tva)
            total += cout
            matieres.append({'article': r.article_id, 'nom': r.article.nom, 'quantite': r.quantite,
                             'unite_usage': r.article.unite_usage, 'cump_ht': cump, 'cout_ht': arrondi(ht),
                             'tva_non_recuperable': arrondi(tva), 'cout': cout,
                             'variante': r.variante_id})
    minutes = (variante or prestation).duree_minutes
    cout_temps = None
    for fn in crochets.COUT_TEMPS:
        v = fn(prestation, minutes)
        if v is not None:
            cout_temps = arrondi((cout_temps or ZERO) + Decimal(str(v)))
    if cout_temps is not None:
        total += cout_temps
    return {'total': arrondi(total),
            'detail': {'regime': 'franchise_tva' if franchise else 'reel', 'module_stock_actif': actif,
                       'matieres': matieres, 'cout_matieres': arrondi(sum((m['cout'] for m in matieres), ZERO)),
                       'temps': {'minutes': minutes, 'cout': cout_temps}}}


# ── À traiter : seuil de stock ───────────────────────────────────────────────
def articles_sous_seuil(owner_email: str):
    return (Article.objects.filter(owner_email=owner_email, actif=True, seuil_alerte__isnull=False)
            .annotate(en_stock=Coalesce(Sum('mouvements__quantite'),
                                        Value(ZERO, output_field=DecimalField(max_digits=12, decimal_places=3))))
            .filter(en_stock__lt=F('seuil_alerte')))


@a_traiter.fournisseur
def stock_sous_seuil(owner_email, profil):
    """Règle « Seuil de stock » : calculée à chaque lecture de « À traiter »."""
    return [{'type': 'stock_sous_seuil', 'gravite': 'info', 'module': 'stock', 'lien': '/stock/articles',
             'texte': f'Stock bas : {a.nom} — il reste {a.en_stock.normalize():f} {a.get_unite_usage_display()} '
                      f'(seuil {a.seuil_alerte.normalize():f}).'}
            for a in articles_sous_seuil(owner_email)]


crochets.CLOTURE_PREPARER.append(preparer_cloture)
crochets.CLOTURE_EFFETS.append(effets_cloture)
crochets.REOUVERTURE_EFFETS.append(effets_reouverture)


# ── Imports et exports d'articles (points d'extension du lot imports) ──────────
from . import imports as _imports  # noqa: E402


class GestionArticles(_imports.Gestion):
    """Import d'articles : nom, référence, unité (d'achat), taux de TVA. Le prix du fichier n'entre
    pas en stock (le stock et le CUMP viennent des achats validés) : il est seulement montré dans
    l'aperçu. Unité d'usage reconnue (ml, g, pièce, cm, dose) sinon « pièce », facteur 1 (D15)."""

    objet = 'articles'
    UNITES = {'ml': 'ml', 'g': 'g', 'piece': 'piece', 'pieces': 'piece', 'cm': 'cm', 'dose': 'dose', 'doses': 'dose'}

    def valider(self, v):
        """Rend les mêmes clés qu'elle lit (l'aperçu est relu à l'application)."""
        erreurs, d = [], {}
        d['nom'] = v.get('nom', '').strip()[:160]
        if not d['nom']:
            erreurs.append('nom vide')
        d['reference'] = v.get('reference', '').strip()[:80]
        d['unite'] = v.get('unite', '').strip()[:80] or 'unité'
        d['prix'] = ''
        try:
            prix = _imports.lire_prix(v.get('prix'))
            if prix is not None and prix < 0:
                erreurs.append('prix négatif')
            d['prix'] = str(prix) if prix is not None else ''
        except ValueError as exc:
            erreurs.append(str(exc))
        try:
            d['taux_tva'] = _imports.lire_tva(v.get('taux_tva')) or '20'
        except ValueError as exc:
            erreurs.append(str(exc))
        return d, erreurs

    def champs(self, d) -> dict:
        return {'reference': d['reference'], 'unite_achat': d['unite'], 'taux_tva_achat': d['taux_tva']}

    def doublons(self, owner):
        return {_imports.normaliser(a.nom): a for a in Article.objects.filter(owner_email=owner)}

    def doublon(self, index, d):
        return index.get(_imports.normaliser(d['nom']))

    def creer(self, owner, imp, d, rapport):
        a = Article.objects.create(owner_email=owner, nom=d['nom'], **self.champs(d),
                                   unite_usage=self.UNITES.get(_imports.normaliser(d['unite']), 'piece'),
                                   facteur_conversion=Decimal('1'), import_origine=imp)
        rapport['crees'].setdefault('article', []).append(a.pk)
        return a

    def mettre_a_jour(self, obj, d, rapport):
        nouveaux = self.champs(d)
        rapport['mis_a_jour'].append({'modele': 'article', 'id': obj.pk, 'avant': {k: getattr(obj, k) for k in nouveaux}})
        for k, v in nouveaux.items():
            if v:
                setattr(obj, k, v)
        obj.save(update_fields=list(nouveaux))
        return obj


def articles_utilises(rapport: dict) -> list[str]:
    return [f'Article « {a.nom} » : a des achats, des mouvements ou une recette'
            for a in Article.objects.filter(pk__in=rapport.get('crees', {}).get('article', []))
            if a.mouvements.exists() or a.lignes_achat.exists() or a.recettes.exists()]


def exporter_articles(owner_email: str) -> list[list]:
    """Même format que le gabarit ; prix = CUMP ramené à l'unité d'achat, TVA comprise."""
    lignes = []
    for a in Article.objects.filter(owner_email=owner_email).prefetch_related('mouvements').order_by('nom'):
        _, cump = etat_article(a)
        prix = arrondi(cump * a.facteur_conversion * (1 + Decimal(a.taux_tva_achat) / 100)) if cump else ''
        lignes.append([a.nom, a.reference, a.unite_achat, str(prix), a.taux_tva_achat])
    return lignes


_imports.GESTIONS['articles'] = GestionArticles()
_imports.MODELES['article'] = Article
_imports.UTILISATIONS_IMPORT.append(articles_utilises)
_imports.EXPORTS_SUPPLEMENTAIRES.setdefault('articles', []).append(exporter_articles)
