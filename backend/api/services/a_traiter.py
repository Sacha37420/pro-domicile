"""Liste « À traiter » : calculée à chaque lecture, jamais stockée. Chaque lot y inscrit ses
fournisseurs ; chaque élément porte type, gravité, texte, lien (et le module dont il dépend)."""
from django.utils import timezone

from ..models import ProfilPro, RendezVous

# fn(owner_email, profil) -> list[dict(type, gravite, texte, lien, module=None)]
FOURNISSEURS: list = []

GRAVITES = ('urgent', 'attention', 'info')


def fournisseur(fn):
    FOURNISSEURS.append(fn)
    return fn


def elements(owner_email: str) -> list[dict]:
    profil = ProfilPro.objects.filter(owner_email=owner_email).first()
    out = []
    for fn in FOURNISSEURS:
        for e in fn(owner_email, profil):
            module = e.pop('module', None)
            if module and profil is not None and not profil.module_actif(module):
                continue
            out.append(e)
    out.sort(key=lambda e: GRAVITES.index(e['gravite']) if e['gravite'] in GRAVITES else len(GRAVITES))
    return out


def _quand(rdv) -> str:
    return timezone.localtime(rdv.debut).strftime('%d/%m à %H:%M')


@fournisseur
def rdv_a_qualifier(owner_email, profil):
    from .aide import RAISONS
    qs = RendezVous.objects.filter(owner_email=owner_email, statut='a_qualifier').select_related('client')
    return [{'type': 'rdv_a_qualifier', 'gravite': 'attention',
             'texte': f'Rendez-vous du {_quand(r)} à qualifier ({r.client}).', 'lien': f'/rdv/{r.pk}',
             **({'aide': RAISONS['rdv_mal_titre']} if r.source != 'app' else {})}
            for r in qs]


@fournisseur
def rdv_passes_non_clotures(owner_email, profil):
    qs = (RendezVous.objects.filter(owner_email=owner_email, statut__in=['prevu', 'confirme', 'effectue'],
                                    fin__lt=timezone.now()).select_related('client'))
    return [{'type': 'rdv_passe_non_cloture', 'gravite': 'attention',
             'texte': f'Rendez-vous du {_quand(r)} passé et non clôturé ({r.client}).',
             'lien': f'/rdv/{r.pk}/cloture'}
            for r in qs]
