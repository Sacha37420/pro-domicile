"""Sites web du professionnel, publiés sur GitHub Pages (lot 19, contrat « pro-domicile-pages »).

Le brouillon (projet GrapesJS et pages nettoyées) vit ici ; les octets des médias vivent dans
storage (`sites/<site>/<media>`), jamais en base. Le jeton GitHub n'est jamais gardé (D3)."""
import uuid

from django.db import models

from .base import Possede


class Site(Possede):
    ETATS = [('brouillon', 'Brouillon'), ('publie', 'Publié'), ('a_republier', 'À republier'),
             ('erreur', 'Erreur')]
    PAGES_ETATS = [('inconnu', 'Inconnu'), ('actif', 'Actif'), ('a_activer', 'À activer')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    nom = models.CharField(max_length=80)
    depot = models.CharField(max_length=63)
    etat = models.CharField(max_length=12, choices=ETATS, default='brouillon')
    pages_etat = models.CharField(max_length=10, choices=PAGES_ETATS, default='inconnu')
    url_publique = models.CharField(max_length=300, null=True, blank=True)
    lien_activation = models.CharField(max_length=300, null=True, blank=True)
    version = models.PositiveIntegerField(default=0)
    publie_version = models.PositiveIntegerField(null=True, blank=True)
    publie_le = models.DateTimeField(null=True, blank=True)
    dernier_commit = models.CharField(max_length=64, null=True, blank=True)
    erreur = models.JSONField(null=True, blank=True)
    # Identifiant GitHub du dépôt créé par l'app : un dépôt créé dont le premier commit a échoué
    # (sans marqueur encore) reste reconnu comme le nôtre.
    depot_github_id = models.BigIntegerField(null=True, blank=True)
    # Projet GrapesJS tel que l'éditeur l'enregistre (relu par l'éditeur seul, nettoyé à l'import).
    projet = models.JSONField(null=True, blank=True)
    # Verrou de publication (une à la fois par site) ; périmé au bout de 5 minutes.
    publication_depuis = models.DateTimeField(null=True, blank=True)
    cree_le = models.DateTimeField(auto_now_add=True)
    modifie_le = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-modifie_le']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'depot'], name='site_depot_unique')]


class PageSite(models.Model):
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name='pages')
    chemin = models.CharField(max_length=80)
    titre = models.CharField(max_length=120, blank=True)
    description = models.CharField(max_length=300, blank=True)
    langue = models.CharField(max_length=10, default='fr')
    # Fragment HTML et feuille CSS déjà nettoyés (I4, mode brouillon : data-gjs-* gardés).
    html = models.TextField(blank=True)
    css = models.TextField(blank=True)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordre', 'id']
        constraints = [models.UniqueConstraint(fields=['site', 'chemin'], name='page_site_chemin_unique')]


class MediaSite(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    site = models.ForeignKey(Site, on_delete=models.CASCADE, related_name='medias')
    nom = models.CharField(max_length=255)
    nom_publie = models.CharField(max_length=100)
    mime = models.CharField(max_length=40)
    taille = models.PositiveBigIntegerField()
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['cree_le', 'nom']
        constraints = [models.UniqueConstraint(fields=['site', 'nom_publie'], name='media_site_nom_unique')]

    @property
    def chemin_storage(self) -> str:
        return f'sites/{self.site_id}/{self.id}'
