"""Catalogue commun des connecteurs et articles de l'aide."""
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models

SECTIONS_GUIDE = ['a_quoi_ca_sert', 'avant_de_commencer', 'brancher', 'quoi_saisir_pour_l_affectation',
                  'verifier', 'problemes_frequents']


class TypeConnecteur(models.Model):
    CATEGORIES = [('paiement', 'Paiement'), ('agenda', 'Agenda'), ('import', 'Import'), ('autre', 'Autre')]
    STATUTS = [('disponible', 'Disponible'), ('bientot', 'Bientôt'), ('retire', 'Retiré')]

    slug = models.CharField(max_length=60, unique=True,
                            validators=[RegexValidator(r'^[a-z0-9_]+$', 'Minuscules, chiffres et _ seulement.')])
    nom = models.CharField(max_length=80)
    categorie = models.CharField(max_length=10, choices=CATEGORIES)
    statut = models.CharField(max_length=10, choices=STATUTS, default='bientot')
    capacites = models.JSONField(default=dict, blank=True)
    champs_configuration = models.JSONField(default=list, blank=True)
    moyens_affectation = models.JSONField(default=list, blank=True)
    ordre = models.IntegerField(default=0)
    guide = models.ForeignKey('ArticleAide', on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='connecteurs_guides')

    class Meta:
        ordering = ['ordre', 'nom']

    def __str__(self):
        return self.nom


class ArticleAide(models.Model):
    """Article d'aide en sections markdown ordonnées : [{id, titre, contenu}]."""

    CATEGORIES = [('premiers_pas', 'Premiers pas'), ('connecteur', 'Connecteur'),
                  ('comprendre_les_chiffres', 'Comprendre les chiffres'), ('faq', 'FAQ'),
                  ('depannage', 'Dépannage')]

    slug = models.CharField(max_length=80, unique=True,
                            validators=[RegexValidator(r'^[a-z0-9-]+$', 'Minuscules, chiffres et tirets seulement.')])
    titre = models.CharField(max_length=150)
    categorie = models.CharField(max_length=24, choices=CATEGORIES)
    sections = models.JSONField(default=list, blank=True)
    mots_cles = models.CharField(max_length=300, blank=True)
    version = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    mis_a_jour_le = models.DateTimeField()
    publie = models.BooleanField(default=False)
    connecteur = models.ForeignKey(TypeConnecteur, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='articles')

    class Meta:
        ordering = ['categorie', 'titre']

    def __str__(self):
        return self.titre


class IllustrationAide(models.Model):
    """Illustration d'un article d'aide. Le modèle garde le chemin ; les octets sont dans le service
    storage du lab (espace commun de l'aide, DECISIONS.md D23)."""

    TYPES = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif'}
    TAILLE_MAX = 5 * 1024 * 1024

    fichier = models.CharField(max_length=500, help_text='Chemin du fichier dans le service storage.')
    legende = models.CharField(max_length=200, blank=True)
    ordre = models.IntegerField(default=0)
    article = models.ForeignKey(ArticleAide, on_delete=models.CASCADE, related_name='illustrations')

    class Meta:
        ordering = ['article', 'ordre', 'id']
        constraints = [models.CheckConstraint(condition=~models.Q(fichier=''), name='illustration_fichier_requis')]

    def __str__(self):
        return self.legende or self.fichier
