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


def paiement(owner=PRO, montant='60.00', nature='solde', moyen='especes', source='manuel', quand=None, **kw):
    from api.services.paiements import enregistrer
    return enregistrer(owner, source=source, nature=nature, moyen=moyen, montant_brut=Decimal(montant),
                       date_encaissement=quand or timezone.now(), **kw)


def affectation(p, r, montant=None, validee=True, methode='manuelle', **kw):
    from api.models import Affectation
    return Affectation.objects.create(paiement=p, rendez_vous=r, montant_affecte=Decimal(montant or p.montant_brut),
                                      methode=methode, raison='test', validee=validee,
                                      validee_le=timezone.now() if validee else None, **kw)


def facture(owner=PRO, cl=None, r=None, statut='brouillon', **kw):
    from api.models import Facture
    cl = cl or (r.client if r is not None else client(owner=owner))
    return Facture.objects.create(owner_email=owner, client=cl, rendez_vous=r, date=timezone.localdate(),
                                  statut=statut, **kw)


def profil_factures(owner=PRO, **kw):
    p = profil(owner=owner)
    p.module_factures_actif = True
    p.prefixe_facture = kw.pop('prefixe', 'F')
    for k, v in kw.items():
        setattr(p, k, v)
    p.save()
    return p
