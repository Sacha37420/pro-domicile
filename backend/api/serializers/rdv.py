"""Sérialiseurs des rendez-vous et de leurs lignes."""
from rest_framework import serializers

from ..models import LigneRdv, Prestation, RendezVous, ReouvertureRdv, VariantePrestation
from ..services import rdv as svc
from .base import ProSerializer


class LigneRdvSerializer(ProSerializer):
    """Prix unitaire et TVA sont figés par le serveur à l'ajout ; ensuite seules la quantité et la
    remise se modifient."""

    liens_possedes = {'prestation': 'owner_email', 'variante': 'prestation__owner_email'}
    prestation_nom = serializers.CharField(source='prestation.nom', read_only=True)
    variante_libelle = serializers.CharField(source='variante.libelle', read_only=True, default=None)
    montant_ttc = serializers.SerializerMethodField()
    duree_minutes = serializers.SerializerMethodField()

    class Meta:
        model = LigneRdv
        fields = ['id', 'rendez_vous', 'prestation', 'prestation_nom', 'variante', 'variante_libelle', 'quantite',
                  'remise', 'prix_unitaire_ttc', 'taux_tva', 'montant_ttc', 'duree_minutes']
        read_only_fields = ['rendez_vous', 'prix_unitaire_ttc', 'taux_tva']

    def get_montant_ttc(self, obj):
        return str(obj.montant_ttc())

    def get_duree_minutes(self, obj):
        return obj.duree_minutes()

    def validate(self, attrs):
        if self.instance is not None:
            for champ in ('prestation', 'variante'):
                if champ in attrs and attrs[champ] != getattr(self.instance, champ):
                    raise serializers.ValidationError(
                        {champ: 'Pour changer de prestation, retirez la ligne et ajoutez-en une autre.'})
        return attrs


def valider_ligne_depuis(contexte):
    """Valide un élément de `lignes` (clôture) avec les mêmes règles que les routes de lignes."""
    def valider(item, ligne):
        data = {k: v for k, v in item.items() if k != 'id'}
        ser = LigneRdvSerializer(ligne, data=data, partial=ligne is not None, context=contexte)
        ser.is_valid(raise_exception=True)
        champs = dict(ser.validated_data)
        if ligne is None and 'prestation' not in champs:
            raise serializers.ValidationError({'lignes': 'Chaque nouvelle ligne indique sa prestation.'})
        return champs
    return valider


class PrestationDemandeeSerializer(ProSerializer):
    """Prestation demandée à la création d'un RDV (devient une ligne). Imbriqué, il n'a pas le
    contexte à sa construction : l'appartenance est vérifiée par RendezVousSerializer.validate
    (prestation) et par services.rdv.verifier_choix (variante de cette prestation)."""

    liens_possedes = {}
    prestation = serializers.PrimaryKeyRelatedField(queryset=Prestation.objects.all())
    variante = serializers.PrimaryKeyRelatedField(queryset=VariantePrestation.objects.all(), required=False,
                                                  allow_null=True)

    class Meta:
        model = LigneRdv
        fields = ['prestation', 'variante', 'quantite', 'remise']


class RendezVousSerializer(ProSerializer):
    champs_proprietaire = ('commentaire',)
    liens_possedes = {'client': 'owner_email', 'adresse': 'client__owner_email', 'canal': 'owner_email'}
    fin = serializers.DateTimeField(required=False)
    prestations = PrestationDemandeeSerializer(many=True, write_only=True, required=False)
    # À la création seulement : le professionnel qualifie le RDV qu'il saisit lui-même (statut « prévu »).
    qualifier = serializers.BooleanField(write_only=True, required=False)
    lignes = LigneRdvSerializer(many=True, read_only=True)
    client_nom = serializers.SerializerMethodField()
    adresse_texte = serializers.SerializerMethodField()
    canal_nom = serializers.CharField(source='canal.nom', read_only=True, default=None)
    montant_attendu_ttc = serializers.SerializerMethodField()
    avance_payee = serializers.SerializerMethodField()
    commission_attendue = serializers.SerializerMethodField()
    annulation = serializers.SerializerMethodField()

    class Meta:
        model = RendezVous
        fields = ['id', 'code_reference', 'debut', 'fin', 'statut', 'source', 'identifiant_externe',
                  'agenda_externe', 'titre_externe', 'avance_demandee', 'nature_avance', 'commentaire', 'synchronise_le',
                  'modifie_dans_app_le', 'client', 'client_nom', 'adresse', 'adresse_texte', 'canal', 'canal_nom',
                  'lignes', 'prestations', 'qualifier', 'montant_attendu_ttc', 'avance_payee', 'commission_attendue',
                  'annulation']
        read_only_fields = ['code_reference', 'statut', 'source', 'identifiant_externe', 'agenda_externe',
                            'titre_externe', 'synchronise_le', 'modifie_dans_app_le']
        extra_kwargs = {'avance_demandee': {'required': False}}

    def get_annulation(self, obj):
        a = getattr(obj, 'annulation', None) if obj.statut == 'annule' else None
        if a is None:
            return None
        return {'id': a.pk, 'initiative': a.initiative, 'issue_avance': a.issue_avance,
                'montant_concerne': str(a.montant_concerne), 'nouveau_rdv': a.nouveau_rdv_id}

    def get_client_nom(self, obj):
        return str(obj.client)

    def get_adresse_texte(self, obj):
        return obj.adresse.texte_complet() if obj.adresse else ''

    def get_montant_attendu_ttc(self, obj):
        return str(svc.montant_attendu(obj))

    def get_avance_payee(self, obj):
        return str(svc.avance_payee(obj))

    def get_commission_attendue(self, obj):
        return str(svc.commission_attendue(obj))

    def validate(self, attrs):
        if 'statut' in self.initial_data and (self.instance is None or self.initial_data['statut'] != self.instance.statut):
            raise serializers.ValidationError(
                {'statut': 'Le statut ne se modifie pas directement : utilisez les actions '
                           '(qualifier, confirmer, effectuer, clôturer, annuler, non honoré, rouvrir).'})
        if 'qualifier' in attrs and self.instance is not None:
            raise serializers.ValidationError(
                {'qualifier': 'Un rendez-vous existant se qualifie par POST /api/rdv/{id}/qualifier/.'})
        if 'code_reference' in self.initial_data and self.instance is not None \
                and self.initial_data['code_reference'] != self.instance.code_reference:
            raise serializers.ValidationError({'code_reference': 'Le code de référence ne se modifie jamais.'})
        # Un sérialiseur imbriqué ne reçoit pas le contexte à sa construction : le filtre
        # `liens_possedes` ne s'y applique pas, la vérification se fait donc ici.
        acces = self.context.get('acces')
        for p in attrs.get('prestations', []):
            if acces is None or p['prestation'].owner_email != acces.owner_email:
                raise serializers.ValidationError({'prestations': 'Prestation introuvable.'})
        client = attrs.get('client', getattr(self.instance, 'client', None))
        adresse = attrs.get('adresse', getattr(self.instance, 'adresse', None))
        if adresse is not None and client is not None and adresse.client_id != client.pk:
            raise serializers.ValidationError({'adresse': 'Cette adresse n’est pas une adresse de ce client.'})
        if self.instance is not None and self.instance.source != 'app':
            # Règle « Agenda externe qui fait foi » : horaires, client et adresse viennent de l'agenda.
            from ..services.agenda import agenda_fait_foi
            changes = [c for c in ('debut', 'fin', 'client', 'adresse') if c in attrs and attrs[c] != getattr(self.instance, c)]
            if changes and agenda_fait_foi(self.instance.owner_email):
                raise serializers.ValidationError({changes[0]: (
                    'Votre agenda externe fait foi (Réglages) : début, fin, client et adresse de ce rendez-vous '
                    'se modifient dans l’agenda, puis la synchronisation les reprend. Ici, seuls les champs de '
                    'l’app (prestations, canal, avance, commentaire) se modifient.')})
        if self.instance is not None:
            debut = attrs.get('debut', self.instance.debut)
            fin = attrs.get('fin', self.instance.fin)
            if fin <= debut:
                raise serializers.ValidationError({'fin': 'La fin doit être après le début.'})
            if 'prestations' in attrs:
                raise serializers.ValidationError(
                    {'prestations': 'Ajoutez une prestation par POST /api/rdv/{id}/lignes/.'})
        return attrs


class ReouvertureRdvSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReouvertureRdv
        fields = ['id', 'rendez_vous', 'motif', 'rouvert_le', 'rouvert_par', 'etat_avant_reouverture']
        read_only_fields = fields
