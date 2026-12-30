"""Rendez-vous : prix figés, avance, cycle de vie, clôture en un geste, réouverture, accueil."""
from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..erreurs import Conflit
from ..models import LigneRdv, PrixCanal, ProfilPro, RendezVous, ReouvertureRdv, VariantePrestation
from . import a_traiter, crochets

ZERO = Decimal('0')
CENT = Decimal('100')
STATUTS_ACTIFS_FUTURS = ('a_qualifier', 'prevu', 'confirme')
STATUTS_HORS_AGENDA = ('annule', 'ignore')
LIBELLES = dict(RendezVous.STATUTS)

# action -> (états de départ, état d'arrivée). Chaque transition est une action du serveur.
TRANSITIONS = {
    'qualifier': ({'a_qualifier'}, 'prevu'),
    'ignorer': ({'a_qualifier'}, 'ignore'),
    'confirmer': ({'prevu'}, 'confirme'),
    'effectuer': ({'confirme'}, 'effectue'),
    'cloturer': ({'prevu', 'confirme', 'effectue'}, 'cloture'),
    'annuler': ({'a_qualifier', 'prevu', 'confirme'}, 'annule'),
    'non_honore': ({'prevu', 'confirme'}, 'non_honore'),
    'rouvrir': ({'cloture'}, 'effectue'),
    # Réservée au job sync_agendas (événement supprimé de l'agenda externe).
    'annuler_par_agenda': ({'a_qualifier', 'prevu', 'confirme'}, 'annule'),
}

MSG_FIGE = ('Rendez-vous clôturé : il ne se modifie plus (ni lui, ni ses lignes). '
            'Rouvrez-le d’abord, avec un motif.')


def arrondi(v: Decimal) -> Decimal:
    return v.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


# ── Calculs (non stockés) ────────────────────────────────────────────────────
def montant_attendu(rdv: RendezVous) -> Decimal:
    return arrondi(sum((ligne.montant_ttc() for ligne in rdv.lignes.all()), ZERO))


def commission_attendue(rdv: RendezVous) -> Decimal:
    canal = rdv.canal
    if canal is None:
        return ZERO
    attendu = montant_attendu(rdv)
    if attendu == ZERO:
        return ZERO
    return arrondi(attendu * canal.commission_pourcentage / CENT + canal.commission_fixe)


def avance_payee(rdv: RendezVous) -> Decimal:
    return arrondi(sum((fn(rdv) for fn in crochets.AVANCE_PAYEE), ZERO))


def paye_hors_avance(rdv: RendezVous) -> Decimal:
    return arrondi(sum((fn(rdv) for fn in crochets.PAYE_RDV), ZERO))


def reste_a_payer(rdv: RendezVous) -> Decimal:
    return max(ZERO, montant_attendu(rdv) - avance_payee(rdv) - paye_hors_avance(rdv))


def duree_lignes(lignes) -> int:
    return sum(ligne.duree_minutes() for ligne in lignes)


# ── Lignes : prix et TVA figés ───────────────────────────────────────────────
def prix_de_reference(prestation, variante, canal) -> Decimal:
    """Prix canal s'il est renseigné, sinon variante, sinon prestation (règles « Prix et TVA figés
    sur la ligne » et « Variante sur la ligne de RDV »)."""
    if canal is not None:
        pc = PrixCanal.objects.filter(prestation=prestation, canal=canal, prix_ttc__isnull=False).first()
        if pc is not None:
            return pc.prix_ttc
    return (variante or prestation).prix_ttc


def verifier_choix(prestation, variante) -> None:
    if prestation.archivee or not prestation.active:
        raise ValidationError({'prestation': 'Cette prestation est archivée ou inactive : elle ne peut plus être choisie.'})
    if variante is not None:
        if variante.prestation_id != prestation.pk:
            raise ValidationError({'variante': 'Cette variante n’appartient pas à la prestation choisie.'})
        if variante.archivee or not variante.active:
            raise ValidationError({'variante': 'Cette variante est archivée ou inactive : elle ne peut plus être choisie.'})


def verifier_remise(ligne: LigneRdv) -> None:
    if ligne.remise > ligne.prix_unitaire_ttc * ligne.quantite:
        raise ValidationError({'remise': 'La remise dépasse le montant de la ligne.'})


def nouvelle_ligne(rdv: RendezVous, prestation, variante=None, quantite=1, remise=ZERO) -> LigneRdv:
    verifier_choix(prestation, variante)
    ligne = LigneRdv(rendez_vous=rdv, prestation=prestation, variante=variante, quantite=quantite or 1,
                     remise=remise or ZERO, prix_unitaire_ttc=prix_de_reference(prestation, variante, rdv.canal),
                     taux_tva=prestation.taux_tva)
    verifier_remise(ligne)
    return ligne


def exiger_modifiable(rdv: RendezVous) -> None:
    """Règle « RDV clôturé figé »."""
    if rdv.statut == 'cloture':
        raise Conflit(MSG_FIGE, proposition='rouvrir')


def ajouter_ligne(rdv: RendezVous, **champs) -> LigneRdv:
    exiger_modifiable(rdv)
    ligne = nouvelle_ligne(rdv, **champs)
    ligne.save()
    return ligne


def modifier_ligne(ligne: LigneRdv, quantite=None, remise=None) -> LigneRdv:
    exiger_modifiable(ligne.rendez_vous)
    if quantite is not None:
        ligne.quantite = quantite
    if remise is not None:
        ligne.remise = remise
    verifier_remise(ligne)
    ligne.save(update_fields=['quantite', 'remise'])
    return ligne


def suivre_nouveau_prix(objet) -> int:
    """Crochet RDV_FUTURS_SUIVENT : les lignes des RDV futurs non clôturés reprennent le nouveau
    prix (et la TVA). Les RDV passés et clôturés ne changent jamais."""
    if isinstance(objet, VariantePrestation):
        lignes = LigneRdv.objects.filter(variante=objet)
    else:
        lignes = LigneRdv.objects.filter(prestation=objet, variante__isnull=True)
    lignes = lignes.filter(rendez_vous__statut__in=STATUTS_ACTIFS_FUTURS, rendez_vous__debut__gte=timezone.now())
    n = 0
    for ligne in lignes.select_related('rendez_vous__canal', 'prestation', 'variante'):
        ligne.prix_unitaire_ttc = prix_de_reference(ligne.prestation, ligne.variante, ligne.rendez_vous.canal)
        ligne.taux_tva = ligne.prestation.taux_tva
        ligne.save(update_fields=['prix_unitaire_ttc', 'taux_tva'])
        n += 1
    return n


def utilisations_prestation(prestation) -> list[str]:
    n = LigneRdv.objects.filter(prestation=prestation).count()
    return [f'{n} ligne(s) de rendez-vous'] if n else []


def utilisations_variante(variante) -> list[str]:
    n = LigneRdv.objects.filter(variante=variante).count()
    return [f'{n} ligne(s) de rendez-vous'] if n else []


def utilisations_adresse(adresse) -> list[str]:
    """« Supprime une adresse non utilisée par un RDV » (cahier, DELETE /api/adresses/{id}/)."""
    n = RendezVous.objects.filter(adresse=adresse).count()
    return [f'{n} rendez-vous'] if n else []


crochets.RDV_FUTURS_SUIVENT.append(suivre_nouveau_prix)
crochets.UTILISATIONS_ADRESSE.append(utilisations_adresse)
crochets.UTILISATIONS_PRESTATION.append(utilisations_prestation)
crochets.UTILISATIONS_VARIANTE.append(utilisations_variante)


# ── Création ─────────────────────────────────────────────────────────────────
def avance_initiale(profil: ProfilPro | None, lignes: list[LigneRdv]) -> tuple[Decimal, str]:
    """Règle « Avance du RDV » : avance de la prestation si elle en porte une (montant, ou
    pourcentage du prix de la ligne), sinon défaut du profil ; nature reprise du profil."""
    if profil is None or not profil.module_actif('avances'):
        return ZERO, ''
    total, porte = ZERO, False
    for ligne in lignes:
        p = ligne.prestation
        if p.avance_mode and p.avance_valeur is not None:
            porte = True
            total += p.avance_valeur if p.avance_mode == 'montant' else ligne.montant_ttc() * p.avance_valeur / CENT
    if not porte and profil.avance_mode_defaut and profil.avance_valeur_defaut is not None:
        if profil.avance_mode_defaut == 'montant':
            total = profil.avance_valeur_defaut
        else:
            total = sum((ligne.montant_ttc() for ligne in lignes), ZERO) * profil.avance_valeur_defaut / CENT
    total = arrondi(total)
    return total, (profil.avance_nature_defaut or 'arrhes') if total > ZERO else ''


@transaction.atomic
def creer_rdv(owner_email: str, donnees: dict, prestations: list[dict]) -> RendezVous:
    """`prestations` : [{prestation, variante, quantite, remise}] — lignes créées avec le RDV ;
    sans `fin`, la fin se déduit de la durée des lignes."""
    rdv = RendezVous(owner_email=owner_email, **donnees)
    lignes = [nouvelle_ligne(rdv, p['prestation'], p.get('variante'), p.get('quantite', 1), p.get('remise', ZERO))
              for p in prestations]
    if rdv.fin is None:
        if not lignes:
            raise ValidationError({'fin': 'Indiquez la fin du rendez-vous, ou au moins une prestation.'})
        rdv.fin = rdv.debut + timedelta(minutes=duree_lignes(lignes))
    if rdv.fin <= rdv.debut:
        raise ValidationError({'fin': 'La fin doit être après le début.'})
    if 'avance_demandee' not in donnees:
        profil = ProfilPro.objects.filter(owner_email=owner_email).first()
        rdv.avance_demandee, nature = avance_initiale(profil, lignes)
        if not donnees.get('nature_avance'):
            rdv.nature_avance = nature
    elif rdv.avance_demandee > ZERO and not rdv.nature_avance:
        profil = ProfilPro.objects.filter(owner_email=owner_email).first()
        rdv.nature_avance = (profil.avance_nature_defaut if profil else '') or 'arrhes'
    rdv.save()
    for ligne in lignes:
        ligne.rendez_vous = rdv
        ligne.save()
    return rdv


def chevauchements(rdv: RendezVous) -> list[dict]:
    """Règle « Chevauchement de RDV signalé » : accepté, mais signalé."""
    if rdv.statut in STATUTS_HORS_AGENDA:
        return []
    qs = (RendezVous.objects.filter(owner_email=rdv.owner_email, debut__lt=rdv.fin, fin__gt=rdv.debut)
          .exclude(pk=rdv.pk).exclude(statut__in=STATUTS_HORS_AGENDA).select_related('client'))
    return [{'id': r.pk, 'code_reference': r.code_reference, 'debut': r.debut, 'fin': r.fin,
             'client': str(r.client)} for r in qs]


def avertissements(rdv: RendezVous) -> list[dict]:
    conflits = chevauchements(rdv)
    if not conflits:
        return []
    return [{'type': 'chevauchement', 'rdv': conflits,
             'message': f'Ce rendez-vous chevauche {len(conflits)} autre(s) rendez-vous : il est enregistré quand même.'}]


# ── Cycle de vie ─────────────────────────────────────────────────────────────
def verifier_transition(rdv: RendezVous, action: str) -> str:
    depart, arrivee = TRANSITIONS[action]
    if rdv.statut not in depart:
        possibles = ', '.join(LIBELLES[s].lower() for s in sorted(depart))
        raise Conflit(f'Action impossible : le rendez-vous est « {LIBELLES[rdv.statut].lower()} ». '
                      f'Elle n’est possible que depuis : {possibles}.', statut=rdv.statut)
    return arrivee


@transaction.atomic
def transition(rdv: RendezVous, action: str, acces=None, corps: dict | None = None) -> RendezVous:
    rdv = RendezVous.objects.select_for_update().get(pk=rdv.pk)
    rdv.statut = verifier_transition(rdv, action)
    rdv.modifie_dans_app_le = timezone.now()
    rdv.save(update_fields=['statut', 'modifie_dans_app_le'])
    if action in ('annuler', 'annuler_par_agenda'):
        for fn in crochets.ANNULATION_EFFETS:
            fn(rdv, corps or {}, acces)
    return rdv


def qualifier(rdv: RendezVous, acces, prestation=None, variante=None) -> RendezVous:
    with transaction.atomic():
        rdv = transition(rdv, 'qualifier', acces)
        if prestation is not None:
            ajouter_ligne(rdv, prestation=prestation, variante=variante)
    return rdv


def instantane(rdv: RendezVous) -> dict:
    """État du RDV et de ses lignes, en JSON (pour ReouvertureRdv)."""
    return {
        'statut': rdv.statut, 'debut': rdv.debut.isoformat(), 'fin': rdv.fin.isoformat(),
        'client': rdv.client_id, 'adresse': rdv.adresse_id, 'canal': rdv.canal_id,
        'avance_demandee': str(rdv.avance_demandee), 'nature_avance': rdv.nature_avance,
        'montant_attendu_ttc': str(montant_attendu(rdv)),
        'lignes': [{'id': ligne.pk, 'prestation': ligne.prestation_id, 'variante': ligne.variante_id,
                    'quantite': ligne.quantite, 'prix_unitaire_ttc': str(ligne.prix_unitaire_ttc),
                    'remise': str(ligne.remise), 'taux_tva': ligne.taux_tva} for ligne in rdv.lignes.all()],
    }


def preparer_cloture(rdv: RendezVous) -> dict:
    """Écran de clôture : lignes, sorties de stock proposées, avance payée, bons utilisables,
    reste à payer, paiements candidats (ces trois derniers sont remplis par leurs lots)."""
    from ..serializers.rdv import LigneRdvSerializer
    donnees = {
        'statut': rdv.statut, 'code_reference': rdv.code_reference,
        'cloturable': rdv.statut in TRANSITIONS['cloturer'][0],
        'lignes': LigneRdvSerializer(rdv.lignes.select_related('prestation', 'variante'), many=True).data,
        'montant_attendu_ttc': montant_attendu(rdv),
        'avance_demandee': rdv.avance_demandee,
        'avance_payee': avance_payee(rdv),
        'reste_a_payer': reste_a_payer(rdv),
        'sorties_stock': [], 'paiements_candidats': [], 'bons': [],
    }
    for fn in crochets.CLOTURE_PREPARER:
        fn(rdv, donnees)
    return donnees


def remplacer_lignes(rdv: RendezVous, lignes: list[dict], valider_ligne) -> None:
    """Lignes définitives : une ligne avec `id` est mise à jour (quantité, remise), sans `id` elle
    est ajoutée, une ligne absente de la liste est retirée."""
    existantes = {ligne.pk: ligne for ligne in rdv.lignes.all()}
    gardees = set()
    for item in lignes:
        if not isinstance(item, dict):
            raise ValidationError({'lignes': 'Chaque ligne est un objet.'})
        if item.get('id') is not None:
            ligne = existantes.get(item['id'])
            if ligne is None:
                raise ValidationError({'lignes': f'Ligne {item["id"]} introuvable sur ce rendez-vous.'})
            champs = valider_ligne(item, ligne)
            modifier_ligne(ligne, champs.get('quantite'), champs.get('remise'))
            gardees.add(ligne.pk)
        else:
            champs = valider_ligne(item, None)
            gardees.add(ajouter_ligne(rdv, **champs).pk)
    rdv.lignes.exclude(pk__in=gardees).delete()


@transaction.atomic
def cloturer(rdv: RendezVous, corps: dict, acces, valider_ligne) -> dict:
    """Règle « Clôture en un seul geste » : depuis prévu ou confirmé, passage implicite par
    effectué, puis clôturé, dans la même transaction. Tout ou rien."""
    rdv = RendezVous.objects.select_for_update().get(pk=rdv.pk)
    verifier_transition(rdv, 'cloturer')
    if corps.get('lignes') is not None:
        if not isinstance(corps['lignes'], list):
            raise ValidationError({'lignes': 'Attendu : la liste des prestations faites.'})
        remplacer_lignes(rdv, corps['lignes'], valider_ligne)
    if not rdv.lignes.exists():
        raise ValidationError({'lignes': 'Indiquez au moins une prestation faite pour clôturer.'})
    if rdv.statut in ('prevu', 'confirme'):
        rdv.statut = 'effectue'  # passage implicite, même transaction
    rdv.statut = 'cloture'
    rdv.modifie_dans_app_le = timezone.now()
    rdv.save(update_fields=['statut', 'modifie_dans_app_le'])
    resultat = {'statut': rdv.statut, 'facture': None}
    for fn in crochets.CLOTURE_EFFETS:
        fn(rdv, corps, resultat, acces)
    resultat['reste_a_payer'] = reste_a_payer(rdv)
    return resultat


@transaction.atomic
def rouvrir(rdv: RendezVous, motif, acces) -> ReouvertureRdv:
    rdv = RendezVous.objects.select_for_update().get(pk=rdv.pk)
    if not isinstance(motif, str) or not motif.strip():
        raise ValidationError({'motif': 'Le motif de la réouverture est obligatoire.'})
    verifier_transition(rdv, 'rouvrir')
    trace = ReouvertureRdv.objects.create(rendez_vous=rdv, motif=motif.strip(), rouvert_le=timezone.now(),
                                          rouvert_par=acces.user_email, etat_avant_reouverture=instantane(rdv))
    rdv.statut = 'effectue'
    rdv.modifie_dans_app_le = timezone.now()
    rdv.save(update_fields=['statut', 'modifie_dans_app_le'])
    for fn in crochets.REOUVERTURE_EFFETS:
        fn(rdv, acces)
    return trace


# ── Accueil « Aujourd'hui » ──────────────────────────────────────────────────
def bornes_du_jour(jour):
    tz = timezone.get_current_timezone()
    debut = timezone.make_aware(datetime.combine(jour, time.min), tz)
    return debut, debut + timedelta(days=1)


def aujourdhui(owner_email: str, jour=None) -> dict:
    jour = jour or timezone.localdate()
    debut, fin = bornes_du_jour(jour)
    rdvs = list(RendezVous.objects.filter(owner_email=owner_email, debut__gte=debut, debut__lt=fin)
                .exclude(statut__in=STATUTS_HORS_AGENDA)
                .select_related('client', 'adresse').prefetch_related('lignes__prestation', 'lignes__variante')
                .order_by('debut'))
    route = {'km': ZERO, 'minutes_route': 0, 'trajets': {}, 'cout_certain': ZERO, 'cout_risque': ZERO}
    for fn in crochets.TOURNEE:
        r = fn(owner_email, jour, rdvs) or {}
        route['km'] += Decimal(str(r.get('km', 0)))
        route['cout_certain'] += Decimal(str(r.get('cout_certain', 0)))
        route['cout_risque'] += Decimal(str(r.get('cout_risque', 0)))
        route['minutes_route'] += int(r.get('minutes_route', 0))
        route['trajets'].update(r.get('trajets', {}))
    tournee, attendu = [], ZERO
    for r in rdvs:
        m = montant_attendu(r)
        if r.statut != 'non_honore':
            attendu += m
        tournee.append({
            'rdv': r.pk, 'code_reference': r.code_reference, 'debut': r.debut, 'fin': r.fin, 'statut': r.statut,
            'client': {'id': r.client_id, 'nom': str(r.client)},
            'adresse': r.adresse.texte_complet() if r.adresse else '',
            'prestations': [f'{ligne.prestation.nom} — {ligne.variante.libelle}' if ligne.variante
                            else ligne.prestation.nom for ligne in r.lignes.all()],
            'montant_attendu_ttc': m,
            'trajet': route['trajets'].get(r.pk),
        })
    encaisse = sum((Decimal(str(fn(owner_email, jour))) for fn in crochets.ENCAISSE_JOUR), ZERO)
    return {'date': jour, 'tournee': tournee, 'km': arrondi(route['km']), 'minutes_route': route['minutes_route'],
            'cout_deplacements': arrondi(route['cout_certain']), 'cout_risque': arrondi(route['cout_risque']),
            'attendu': arrondi(attendu), 'encaisse': arrondi(encaisse),
            'a_traiter': len(a_traiter.elements(owner_email))}
