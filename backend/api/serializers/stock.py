"""Sérialiseurs du module stock. Quantité en stock et CUMP sont rendus, jamais écrits ; un achat
validé, ses lignes et les mouvements ne se modifient pas."""
import re

from rest_framework import serializers

from ..models import Achat, Article, Fournisseur, LigneAchat, LigneRecette, MouvementStock, Prestation, VariantePrestation
from ..services import stock as svc
from .base import ProSerializer


class FournisseurSerializer(ProSerializer):
    pays = serializers.CharField(max_length=2, required=False, default='FR')

    class Meta:
        model = Fournisseur
        fields = ['id', 'nom', 'email', 'site', 'pays']

    def validate_pays(self, v):
        v = (v or 'FR').strip().upper()
        if not re.fullmatch(r'[A-Z]{2}', v):
            raise serializers.ValidationError('Code pays à deux lettres attendu (FR, BE, DE…).')
        return v

    def validate_nom(self, v):
        v = v.strip()
        acces = self.context.get('acces')
        if acces is not None:
            doublon = Fournisseur.objects.filter(owner_email=acces.owner_email, nom__iexact=v)
            if self.instance is not None:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError('Un fournisseur porte déjà ce nom.')
        return v


class ArticleSerializer(ProSerializer):
    quantite_en_stock = serializers.SerializerMethodField()
    cump_ht = serializers.SerializerMethodField()
    sous_seuil = serializers.SerializerMethodField()

    class Meta:
        model = Article
        fields = ['id', 'nom', 'reference', 'unite_usage', 'unite_achat', 'facteur_conversion', 'seuil_alerte',
                  'taux_tva_achat', 'actif', 'import_origine', 'quantite_en_stock', 'cump_ht', 'sous_seuil']
        read_only_fields = ['import_origine']

    def _etat(self, obj):
        if not hasattr(obj, '_etat_stock'):
            obj._etat_stock = svc.etat_article(obj)
        return obj._etat_stock

    def get_quantite_en_stock(self, obj):
        return str(self._etat(obj)[0])

    def get_cump_ht(self, obj):
        return str(self._etat(obj)[1])

    def get_sous_seuil(self, obj):
        return obj.seuil_alerte is not None and self._etat(obj)[0] < obj.seuil_alerte

    def validate_facteur_conversion(self, v):
        if v <= 0:
            raise serializers.ValidationError('Le facteur de conversion est positif (ex. flacon de 500 ml → 500).')
        if self.instance is not None and v != self.instance.facteur_conversion and self.instance.lignes_achat.exists():
            raise serializers.ValidationError(
                'Cet article a déjà des achats : changer son facteur fausserait le stock. Créez un nouvel article.')
        return v

    def validate_unite_usage(self, v):
        if self.instance is not None and v != self.instance.unite_usage and self.instance.mouvements.exists():
            raise serializers.ValidationError(
                'Cet article a déjà des mouvements de stock : son unité d’usage ne change plus.')
        return v

    def validate_nom(self, v):
        v = v.strip()
        acces = self.context.get('acces')
        if acces is not None:
            doublon = Article.objects.filter(owner_email=acces.owner_email, nom__iexact=v)
            if self.instance is not None:
                doublon = doublon.exclude(pk=self.instance.pk)
            if doublon.exists():
                raise serializers.ValidationError('Un article porte déjà ce nom.')
        return v


class LigneAchatSerializer(ProSerializer):
    liens_possedes = {'achat': 'owner_email', 'article': 'owner_email'}
    article_nom = serializers.CharField(source='article.nom', read_only=True)
    unite_achat = serializers.CharField(source='article.unite_achat', read_only=True)
    montant_ht = serializers.SerializerMethodField()

    class Meta:
        model = LigneAchat
        fields = ['id', 'achat', 'article', 'article_nom', 'unite_achat', 'quantite_achat', 'prix_unitaire_ht',
                  'taux_tva', 'tva_recuperable_pct', 'montant_ht']

    def get_montant_ht(self, obj):
        return str(obj.montant_ht())

    def validate_quantite_achat(self, v):
        if v <= 0:
            raise serializers.ValidationError('La quantité achetée est positive.')
        return v

    def validate(self, attrs):
        achat = attrs.get('achat', getattr(self.instance, 'achat', None))
        if self.instance is not None and 'achat' in attrs and attrs['achat'] != self.instance.achat:
            raise serializers.ValidationError({'achat': 'Une ligne ne change pas d’achat.'})
        if achat is not None:
            svc.exiger_brouillon(achat)
        article = attrs.get('article')
        if article is not None and self.instance is None and 'taux_tva' not in self.initial_data:
            attrs['taux_tva'] = article.taux_tva_achat
        return attrs


class AchatSerializer(ProSerializer):
    liens_possedes = {'fournisseur': 'owner_email'}
    fournisseur_nom = serializers.CharField(source='fournisseur.nom', read_only=True, default=None)
    lignes = LigneAchatSerializer(many=True, read_only=True)
    a_une_piece = serializers.SerializerMethodField()

    class Meta:
        model = Achat
        fields = ['id', 'date', 'numero_facture_fournisseur', 'fournisseur', 'fournisseur_nom', 'total_ht',
                  'total_tva', 'total_ttc', 'piece', 'a_une_piece', 'paye_le', 'statut', 'lignes']
        read_only_fields = ['total_ht', 'total_tva', 'total_ttc', 'piece', 'statut']

    def get_a_une_piece(self, obj):
        return bool(obj.piece)

    def validate(self, attrs):
        if 'statut' in self.initial_data and (self.instance is None or self.initial_data['statut'] != self.instance.statut):
            raise serializers.ValidationError(
                {'statut': 'Le statut d’un achat ne se modifie pas : il passe à « validé » par l’action Valider.'})
        if self.instance is not None:
            svc.exiger_brouillon(self.instance)
        return attrs


class MouvementStockSerializer(ProSerializer):
    """Saisie à la main : perte, retour ou ajustement seulement (les entrées viennent des achats, les
    sorties des clôtures). Une perte est toujours une sortie ; le coût est le CUMP du moment."""

    TYPES_MANUELS = ('perte', 'retour', 'ajustement_inventaire')
    liens_possedes = {'article': 'owner_email'}
    article_nom = serializers.CharField(source='article.nom', read_only=True)
    unite_usage = serializers.CharField(source='article.unite_usage', read_only=True)
    date = serializers.DateTimeField(required=False)

    class Meta:
        model = MouvementStock
        fields = ['id', 'type', 'quantite', 'cout_unitaire_ht', 'date', 'commentaire', 'article', 'article_nom',
                  'unite_usage', 'achat', 'rendez_vous']
        read_only_fields = ['cout_unitaire_ht', 'achat', 'rendez_vous']

    def validate_type(self, v):
        if v not in self.TYPES_MANUELS:
            raise serializers.ValidationError(
                'À la main : perte, retour ou ajustement. Les entrées viennent des achats validés, les sorties des clôtures.')
        return v

    def validate_quantite(self, v):
        if v == 0:
            raise serializers.ValidationError('La quantité n’est pas nulle.')
        return v

    def validate(self, attrs):
        if attrs.get('type') == 'perte':
            attrs['quantite'] = -abs(attrs['quantite'])
        return attrs


class LigneRecetteSerializer(ProSerializer):
    liens_possedes = {'prestation': 'owner_email', 'article': 'owner_email', 'variante': 'prestation__owner_email'}
    prestation = serializers.PrimaryKeyRelatedField(queryset=Prestation.objects.all())
    variante = serializers.PrimaryKeyRelatedField(queryset=VariantePrestation.objects.all(), required=False,
                                                  allow_null=True)
    article_nom = serializers.CharField(source='article.nom', read_only=True)
    unite_usage = serializers.CharField(source='article.unite_usage', read_only=True)
    variante_libelle = serializers.CharField(source='variante.libelle', read_only=True, default=None)

    class Meta:
        model = LigneRecette
        fields = ['id', 'prestation', 'variante', 'variante_libelle', 'article', 'article_nom', 'unite_usage',
                  'quantite']
        validators = []  # doublon vérifié dans validate(), avec un message lisible

    def validate_quantite(self, v):
        if v <= 0:
            raise serializers.ValidationError('La quantité consommée est positive.')
        return v

    def validate(self, attrs):
        prestation = attrs.get('prestation', getattr(self.instance, 'prestation', None))
        variante = attrs.get('variante', getattr(self.instance, 'variante', None))
        article = attrs.get('article', getattr(self.instance, 'article', None))
        if self.instance is not None and 'prestation' in attrs and attrs['prestation'] != self.instance.prestation:
            raise serializers.ValidationError({'prestation': 'Une ligne de recette ne change pas de prestation.'})
        if variante is not None and variante.prestation_id != prestation.pk:
            raise serializers.ValidationError({'variante': 'Cette variante n’est pas une variante de la prestation.'})
        doublon = LigneRecette.objects.filter(prestation=prestation, article=article)
        if self.instance is not None:
            doublon = doublon.exclude(pk=self.instance.pk)
        if doublon.exists():
            raise serializers.ValidationError({'article': 'Cet article est déjà dans la recette de la prestation.'})
        return attrs
