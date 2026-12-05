"""Sérialiseurs du socle : référentiels, profil, clients, prestations, connecteurs, aide."""
from django.utils import timezone
from rest_framework import serializers

from ..models import (AdresseClient, ArticleAide, CanalVente, CategoriePrestation, Client, FicheSante, IllustrationAide,
                      HistoriquePrix, Metier, ModelePrestation, PartageComptable, Prestation, PrixCanal,
                      ProfilPro, TypeConnecteur, VariantePrestation)
from ..models.clients import AVERTISSEMENT_NOTES
from ..services.aide import MOTIF_ANCRE, article_rendu, defauts_guide, defauts_markdown, sections_manquantes
from .base import ProSerializer


# ── Référentiels ─────────────────────────────────────────────────────────────
class MetierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Metier
        fields = ['id', 'nom', 'slug', 'actif', 'donnees_sante_possibles', 'modules_par_defaut', 'ordre_affichage']


class ModelePrestationSerializer(serializers.ModelSerializer):
    metier_nom = serializers.CharField(source='metier.nom', read_only=True)

    class Meta:
        model = ModelePrestation
        fields = ['id', 'metier', 'metier_nom', 'nom', 'duree_minutes', 'taux_tva', 'prix_indicatif_min',
                  'prix_indicatif_max', 'recette_suggeree']

    def validate(self, attrs):
        mini = attrs.get('prix_indicatif_min', getattr(self.instance, 'prix_indicatif_min', None))
        maxi = attrs.get('prix_indicatif_max', getattr(self.instance, 'prix_indicatif_max', None))
        if mini is not None and maxi is not None and mini > maxi:
            raise serializers.ValidationError({'prix_indicatif_max': 'Le prix maximal doit être supérieur ou égal au prix minimal.'})
        return attrs


# ── Profil et partage ────────────────────────────────────────────────────────
class PartageComptableSerializer(ProSerializer):
    class Meta:
        model = PartageComptable
        fields = ['id', 'owner_email', 'email_comptable', 'invite_le', 'accepte_le', 'actif']
        read_only_fields = ['owner_email', 'invite_le', 'accepte_le']

    def validate_email_comptable(self, value):
        value = value.strip().lower()
        acces = self.context.get('acces')
        if acces and value == acces.owner_email:
            raise serializers.ValidationError('Vous ne pouvez pas vous inviter vous-même.')
        qs = PartageComptable.objects.filter(owner_email=acces.owner_email if acces else '', email_comptable=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Ce comptable est déjà invité.')
        return value


class ProfilProSerializer(ProSerializer):
    champs_proprietaire = ('agenda_qui_fait_foi', 'etape_assistant')
    metier_principal = serializers.PrimaryKeyRelatedField(queryset=Metier.objects.filter(actif=True),
                                                          allow_null=True, required=False)
    metiers_secondaires = serializers.PrimaryKeyRelatedField(queryset=Metier.objects.filter(actif=True),
                                                             many=True, required=False)
    donnees_sante_possibles = serializers.SerializerMethodField()

    class Meta:
        model = ProfilPro
        exclude = ['id']
        read_only_fields = ['owner_email']

    def get_donnees_sante_possibles(self, obj):
        return obj.donnees_sante_possibles() if obj.pk else False

    def validate_modules_actives(self, value):
        if not isinstance(value, dict) or not all(isinstance(v, bool) for v in value.values()):
            raise serializers.ValidationError('Attendu : un objet {module: vrai/faux}.')
        return value

    def validate(self, attrs):
        debut = attrs.get('heure_debut_nuit', getattr(self.instance, 'heure_debut_nuit', 21))
        fin = attrs.get('heure_fin_nuit', getattr(self.instance, 'heure_fin_nuit', 6))
        if debut == fin:
            raise serializers.ValidationError({'heure_fin_nuit': 'Le début et la fin de la nuit doivent différer.'})
        return attrs


# ── Clients ──────────────────────────────────────────────────────────────────
class ClientSerializer(ProSerializer):
    champs_proprietaire = ('notes',)
    avertissement_notes = serializers.SerializerMethodField()

    class Meta:
        model = Client
        fields = ['id', 'nom', 'prenom', 'telephone', 'email', 'notes', 'consentement_rgpd', 'source', 'archive',
                  'import_origine', 'avertissement_notes']
        read_only_fields = ['import_origine']

    def get_avertissement_notes(self, obj):
        return AVERTISSEMENT_NOTES


class AdresseClientSerializer(ProSerializer):
    champs_proprietaire = ('instructions_acces',)

    class Meta:
        model = AdresseClient
        fields = ['id', 'client', 'libelle', 'adresse', 'code_postal', 'ville', 'latitude', 'longitude', 'zone',
                  'instructions_acces', 'par_defaut', 'geocodage_message']
        read_only_fields = ['client', 'geocodage_message']


class FicheSanteSerializer(ProSerializer):
    class Meta:
        model = FicheSante
        fields = ['contre_indications', 'allergies', 'consentement_explicite', 'mis_a_jour_le']
        read_only_fields = ['mis_a_jour_le']
        extra_kwargs = {'consentement_explicite': {'required': True, 'allow_null': False}}

    def validate_consentement_explicite(self, value):
        if value is None:
            raise serializers.ValidationError('Le consentement explicite daté est obligatoire.')
        if value > timezone.now():
            raise serializers.ValidationError('Le consentement ne peut pas être daté dans le futur.')
        return value


# ── Prestations ──────────────────────────────────────────────────────────────
class CategoriePrestationSerializer(ProSerializer):
    class Meta:
        model = CategoriePrestation
        fields = ['id', 'nom', 'ordre', 'import_origine']
        read_only_fields = ['import_origine']


class VariantePrestationSerializer(ProSerializer):
    rdv_futurs_suivent = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = VariantePrestation
        fields = ['id', 'prestation', 'libelle', 'duree_minutes', 'prix_ttc', 'active', 'archivee', 'import_origine',
                  'rdv_futurs_suivent']
        read_only_fields = ['prestation', 'import_origine']


class PrestationSerializer(ProSerializer):
    liens_possedes = {'categorie': 'owner_email'}
    rdv_futurs_suivent = serializers.BooleanField(write_only=True, required=False, default=False)
    categorie_nom = serializers.CharField(source='categorie.nom', read_only=True, default=None)
    nb_variantes = serializers.SerializerMethodField()

    class Meta:
        model = Prestation
        fields = ['id', 'nom', 'duree_minutes', 'prix_ttc', 'taux_tva', 'active', 'avance_mode', 'avance_valeur',
                  'archivee', 'modele_origine', 'categorie', 'categorie_nom', 'import_origine', 'nb_variantes',
                  'rdv_futurs_suivent']
        read_only_fields = ['modele_origine', 'import_origine', 'archivee']

    def get_nb_variantes(self, obj):
        return obj.variantes.filter(archivee=False).count()

    def validate(self, attrs):
        mode = attrs.get('avance_mode', getattr(self.instance, 'avance_mode', ''))
        valeur = attrs.get('avance_valeur', getattr(self.instance, 'avance_valeur', None))
        if mode == 'pourcentage' and valeur is not None and valeur > 100:
            raise serializers.ValidationError({'avance_valeur': "Un pourcentage d'avance ne dépasse pas 100."})
        if mode and valeur is None:
            raise serializers.ValidationError({'avance_valeur': "Indiquez la valeur de l'avance."})
        return attrs


class HistoriquePrixSerializer(serializers.ModelSerializer):
    variante_libelle = serializers.CharField(source='variante.libelle', read_only=True, default=None)

    class Meta:
        model = HistoriquePrix
        fields = ['id', 'prestation', 'variante', 'variante_libelle', 'prix_ttc', 'taux_tva', 'date_effet',
                  'modifie_par', 'rdv_futurs_mis_a_jour']
        read_only_fields = fields


class CanalVenteSerializer(ProSerializer):
    class Meta:
        model = CanalVente
        fields = ['id', 'nom', 'type', 'commission_pourcentage', 'commission_fixe', 'taux_tva_commission',
                  'mode_encaissement', 'delai_versement_jours', 'regle_reconnaissance']

    def validate_nom(self, value):
        acces = self.context.get('acces')
        qs = CanalVente.objects.filter(owner_email=acces.owner_email if acces else '', nom=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Un canal porte déjà ce nom.')
        return value


class PrixCanalSerializer(ProSerializer):
    liens_possedes = {'prestation': 'owner_email', 'canal': 'owner_email'}

    class Meta:
        model = PrixCanal
        fields = ['id', 'prestation', 'canal', 'prix_ttc']

    def validate(self, attrs):
        prestation = attrs.get('prestation', getattr(self.instance, 'prestation', None))
        canal = attrs.get('canal', getattr(self.instance, 'canal', None))
        qs = PrixCanal.objects.filter(prestation=prestation, canal=canal)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Cette prestation a déjà un prix sur ce canal.')
        return attrs


# ── Connecteurs et aide ──────────────────────────────────────────────────────
class TypeConnecteurSerializer(serializers.ModelSerializer):
    guide_slug = serializers.CharField(source='guide.slug', read_only=True, default=None)

    class Meta:
        model = TypeConnecteur
        fields = ['id', 'slug', 'nom', 'categorie', 'statut', 'capacites', 'champs_configuration',
                  'moyens_affectation', 'ordre', 'guide', 'guide_slug']

    def validate(self, attrs):
        """Règle « Connecteur disponible : guide complet exigé »."""
        statut = attrs.get('statut', getattr(self.instance, 'statut', 'bientot'))
        guide = attrs.get('guide', getattr(self.instance, 'guide', None))
        if statut == 'disponible':
            defauts = defauts_guide(guide)
            if defauts:
                raise serializers.ValidationError(
                    {'statut': 'Un connecteur disponible exige un guide complet : ' + ' ; '.join(defauts) + '.'})
        return attrs


class ArticleAideSerializer(serializers.ModelSerializer):
    class Meta:
        model = ArticleAide
        fields = ['id', 'slug', 'titre', 'categorie', 'sections', 'mots_cles', 'version', 'mis_a_jour_le', 'publie',
                  'connecteur']
        read_only_fields = ['version', 'mis_a_jour_le']

    def validate_sections(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError('Attendu : une liste de sections {id, titre, contenu}.')
        ids = []
        for s in value:
            if not isinstance(s, dict) or not str(s.get('id') or '').strip() or 'contenu' not in s:
                raise serializers.ValidationError('Chaque section a un identifiant et un contenu.')
            if not MOTIF_ANCRE.match(str(s['id'])):
                raise serializers.ValidationError(f"Ancre « {s['id']} » invalide : minuscules, chiffres, - et _ seulement.")
            # Règle « Markdown d'aide assaini » : pas de HTML brut, de script, d'attribut d'événement ni de lien dangereux.
            defauts = defauts_markdown(f"{s.get('titre', '')}\n{s.get('contenu') or ''}")
            if defauts:
                raise serializers.ValidationError(f"Section « {s['id']} » : " + ' ; '.join(defauts) + '.')
            ids.append(s['id'])
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("Chaque section a un identifiant d'ancre unique dans l'article.")
        return value

    def validate(self, attrs):
        """Un guide de connecteur disponible ne peut ni perdre une section obligatoire ni être dépublié."""
        if self.instance is not None:
            disponibles = self.instance.connecteurs_guides.filter(statut='disponible')
            if disponibles.exists():
                sections = attrs.get('sections', self.instance.sections)
                manquantes = sections_manquantes(sections)
                if manquantes:
                    raise serializers.ValidationError({'sections': 'Guide d’un connecteur disponible : sections '
                                                       'obligatoires manquantes ou vides : ' + ', '.join(manquantes) + '.'})
                if attrs.get('publie') is False:
                    raise serializers.ValidationError({'publie': 'Le guide d’un connecteur disponible reste publié.'})
        return attrs

    def create(self, validated_data):
        validated_data['mis_a_jour_le'] = timezone.now()
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data['mis_a_jour_le'] = timezone.now()
        validated_data['version'] = instance.version + 1
        return super().update(instance, validated_data)


class ArticleAideDetailSerializer(ArticleAideSerializer):
    """Article lu : sommaire (ancres) et sections rendues en HTML assaini par le serveur ; illustrations."""
    sommaire = serializers.SerializerMethodField()
    sections_rendues = serializers.SerializerMethodField()
    illustrations = serializers.SerializerMethodField()

    class Meta(ArticleAideSerializer.Meta):
        fields = ArticleAideSerializer.Meta.fields + ['sommaire', 'sections_rendues', 'illustrations']

    def _rendu(self, obj):
        if not hasattr(obj, '_rendu_aide'):
            obj._rendu_aide = article_rendu(obj)
        return obj._rendu_aide

    def get_sommaire(self, obj):
        return self._rendu(obj)['sommaire']

    def get_sections_rendues(self, obj):
        return self._rendu(obj)['sections_rendues']

    def get_illustrations(self, obj):
        return IllustrationAideSerializer(obj.illustrations.all(), many=True).data


class IllustrationAideSerializer(serializers.ModelSerializer):
    article = serializers.SlugRelatedField(slug_field='slug', queryset=ArticleAide.objects.all())
    adresse = serializers.SerializerMethodField()

    class Meta:
        model = IllustrationAide
        fields = ['id', 'article', 'legende', 'ordre', 'fichier', 'adresse']
        read_only_fields = ['fichier']

    def get_adresse(self, obj):
        """Chemin d'API (relatif à l'API) qui sert le fichier, jeton en en-tête."""
        return f'aide/illustrations/{obj.pk}/fichier/'
