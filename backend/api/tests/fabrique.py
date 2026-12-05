"""Fabrique de données de test."""
from decimal import Decimal

from django.utils import timezone

from api.models import (AdresseClient, CanalVente, CategoriePrestation, Client, Metier, Prestation, ProfilPro,
                        VariantePrestation)
from api.services.profil import apres_creation_profil

from .outils import PRO


def profil(owner=PRO, metier='estheticienne', **kw) -> ProfilPro:
    p = ProfilPro.objects.filter(owner_email=owner).first()
    if p is None:
        p = ProfilPro.objects.create(owner_email=owner, metier_principal=Metier.objects.get(slug=metier), **kw)
        apres_creation_profil(p)
    return p


def client(owner=PRO, nom='Martin', **kw) -> Client:
    kw.setdefault('prenom', 'Julie')
    return Client.objects.create(owner_email=owner, nom=nom, **kw)


def adresse(cl: Client, **kw) -> AdresseClient:
    kw.setdefault('adresse', '1 rue de la Paix')
    kw.setdefault('code_postal', '75002')
    kw.setdefault('ville', 'Paris')
    return AdresseClient.objects.create(client=cl, **kw)


def prestation(owner=PRO, nom='Soin du visage', prix='60.00', duree=60, **kw) -> Prestation:
    return Prestation.objects.create(owner_email=owner, nom=nom, prix_ttc=Decimal(prix), duree_minutes=duree, **kw)


def variante(p: Prestation, libelle='30 min', prix='35.00', duree=30, **kw) -> VariantePrestation:
    return VariantePrestation.objects.create(prestation=p, libelle=libelle, prix_ttc=Decimal(prix),
                                             duree_minutes=duree, **kw)


def categorie(owner=PRO, nom='Soins visage', **kw) -> CategoriePrestation:
    return CategoriePrestation.objects.create(owner_email=owner, nom=nom, **kw)


def canal(owner=PRO, nom='Canal test', **kw) -> CanalVente:
    return CanalVente.objects.create(owner_email=owner, nom=nom, **kw)


def maintenant():
    return timezone.now()


def rdv(owner=PRO, cl=None, debut=None, duree=60, statut='prevu', **kw):
    from datetime import timedelta

    from api.models import RendezVous
    cl = cl or client(owner=owner)
    debut = debut or timezone.now() + timedelta(days=1)
    return RendezVous.objects.create(owner_email=owner, client=cl, debut=debut,
                                     fin=debut + timedelta(minutes=duree), statut=statut, **kw)


def ligne(r, p=None, quantite=1, **kw):
    from api.models import LigneRdv
    p = p or prestation(owner=r.owner_email)
    kw.setdefault('prix_unitaire_ttc', p.prix_ttc)
    kw.setdefault('taux_tva', p.taux_tva)
    return LigneRdv.objects.create(rendez_vous=r, prestation=p, quantite=quantite, **kw)
