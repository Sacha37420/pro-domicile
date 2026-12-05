"""Sérialiseurs des imports et des correspondances mémorisées."""
from rest_framework import serializers

from ..models import CorrespondanceMemorisee, Import
from .base import ProSerializer


class ImportSerializer(ProSerializer):
    resume = serializers.SerializerMethodField()
    erreur = serializers.SerializerMethodField()

    class Meta:
        model = Import
        fields = ['id', 'objet', 'source', 'fichier', 'contenu_colle', 'correspondance', 'statut', 'rapport', 'cree_le',
                  'applique_le', 'annule_le', 'resume', 'erreur']
        read_only_fields = ['fichier', 'correspondance', 'statut', 'rapport', 'cree_le', 'applique_le', 'annule_le']

    def get_resume(self, obj):
        return (obj.apercu or {}).get('resume') or {}

    def get_erreur(self, obj):
        return (obj.apercu or {}).get('erreur') or ''

    def validate(self, attrs):
        if 'statut' in self.initial_data and (self.instance is None or self.initial_data['statut'] != self.instance.statut):
            raise serializers.ValidationError({'statut': 'Le statut change par les actions de l’import '
                                                         '(analyser, appliquer, annuler), jamais directement.'})
        if self.instance is not None:
            for champ in ('objet', 'source'):
                if champ in attrs and attrs[champ] != getattr(self.instance, champ):
                    raise serializers.ValidationError({champ: 'Ne change pas après le dépôt : déposez un nouvel import.'})
        return attrs


class CorrespondanceMemoriseeSerializer(ProSerializer):
    class Meta:
        model = CorrespondanceMemorisee
        fields = ['id', 'source', 'objet', 'correspondance']

    def validate_correspondance(self, v):
        if not isinstance(v, dict) or not all(isinstance(k, str) and isinstance(x, str) for k, x in v.items()):
            raise serializers.ValidationError('Attendu : {champ: en-tête de colonne}.')
        return v

    def validate(self, attrs):
        acces = self.context['acces']
        source = attrs.get('source', getattr(self.instance, 'source', None))
        objet = attrs.get('objet', getattr(self.instance, 'objet', None))
        qs = CorrespondanceMemorisee.objects.filter(owner_email=acces.owner_email, source=source, objet=objet)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({'source': 'Une correspondance existe déjà pour cette source et cet objet.'})
        return attrs
