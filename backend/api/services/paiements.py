"""Paiements : création chaînée, affectations bornées, rapprochement, avances, À traiter."""
import re
import uuid
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import connection, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..erreurs import Conflit
from ..models import Affectation, Annulation, Paiement, ProfilPro, RendezVous
from . import a_traiter, crochets

ZERO = Decimal('0')
UN = Decimal('1')
SEUIL_AUTO = Decimal('0.9')
SEUIL_SUGGESTION = Decimal('0.3')
NATURES_SANS_RDV = ('vente_bon_cadeau', 'utilisation_bon_cadeau', 'pourboire')
STATUTS_AFFECTABLES = ('a_qualifier', 'prevu', 'confirme', 'effectue')


def arrondi(v: Decimal) -> Decimal:
    return Decimal(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


# ── Création chaînée ─────────────────────────────────────────────────────────
def _verrou(owner_email: str) -> None:
    """Verrou transactionnel par professionnel : une seule écriture de la chaîne à la fois."""
    with connection.cursor() as c:
        c.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [f'paiements:{owner_email}'])


@transaction.atomic
def enregistrer(owner_email: str, **champs) -> Paiement:
    """Point d'entrée unique de toutes les sources (règle « Une seule forme de paiement ») :
    calcule le net, chaîne l'empreinte sur le dernier paiement du professionnel."""
    _verrou(owner_email)
    champs.setdefault('frais_prestataire', ZERO)
    champs['montant_brut'] = arrondi(champs['montant_brut'])
    champs['frais_prestataire'] = arrondi(champs['frais_prestataire'])
    champs['net'] = champs['montant_brut'] - champs['frais_prestataire']
    champs.setdefault('identifiant_externe', f"{champs.get('source', 'manuel')}-{uuid.uuid4().hex}")
    p = Paiement(owner_email=owner_email, **champs)
    precedent = Paiement.objects.filter(owner_email=owner_email).order_by('-id').values_list(
        'empreinte_chainage', flat=True).first() or ''
    p.empreinte_chainage = p.calculer_empreinte(precedent)
    p.full_clean(exclude=['empreinte_chainage'])
    p.save()
    return p


def verifier_chaine(owner_email: str) -> dict:
    """Recalcule les empreintes dans l'ordre : un paiement modifié ou supprimé rompt la chaîne.
    `rupture_apres` : dernier paiement intact avant la rupture (None si la rupture est au début)."""
    precedent, dernier_bon = '', None
    for p in Paiement.objects.filter(owner_email=owner_email).order_by('id').iterator():
        if p.calculer_empreinte(precedent) != p.empreinte_chainage:
            return {'intacte': False, 'rupture_apres': dernier_bon, 'paiement_en_cause': p.pk}
        precedent, dernier_bon = p.empreinte_chainage, p.pk
    return {'intacte': True, 'rupture_apres': None, 'paiement_en_cause': None}


# ── Affectations ─────────────────────────────────────────────────────────────
def total_valide(paiement: Paiement, sauf: Affectation | None = None) -> Decimal:
    qs = paiement.affectations.filter(validee=True)
    if sauf is not None and sauf.pk:
        qs = qs.exclude(pk=sauf.pk)
    return qs.aggregate(s=Sum('montant_affecte'))['s'] or ZERO


def verifier_borne(paiement: Paiement, montant: Decimal, sauf: Affectation | None = None) -> None:
    """Règle « Somme affectée bornée » : |somme validée| ≤ |montant du paiement|, même signe."""
    if montant == ZERO:
        raise ValidationError({'montant_affecte': 'Le montant affecté ne peut pas être nul.'})
    if (montant > ZERO) != (paiement.montant_brut > ZERO):
        raise ValidationError({'montant_affecte': 'Le montant affecté doit avoir le signe du paiement.'})
    if abs(total_valide(paiement, sauf) + montant) > abs(paiement.montant_brut):
        raise Conflit(f'Somme affectée bornée : ce paiement de {paiement.montant_brut} € a déjà '
                      f'{total_valide(paiement, sauf)} € affectés ; il reste {paiement.montant_brut - total_valide(paiement, sauf)} €.')


def verifier_rdv(rdv: RendezVous, autoriser_cloture: bool = False) -> None:
    if rdv.statut == 'cloture' and not autoriser_cloture:
        raise Conflit('Ce rendez-vous est clôturé : on ne lui affecte plus de paiement. Rouvrez-le d’abord.')
    if rdv.statut in ('annule', 'ignore') and not autoriser_cloture:
        raise Conflit('Ce rendez-vous est annulé ou ignoré : on ne lui affecte pas de paiement.')


def frais_au_prorata(paiement: Paiement, montant: Decimal) -> Decimal:
    if not paiement.montant_brut:
        return ZERO
    return arrondi(paiement.frais_prestataire * montant / paiement.montant_brut)


@transaction.atomic
def affecter(paiement: Paiement, rdv: RendezVous, montant: Decimal, methode: str, raison: str, validee: bool,
             score: Decimal | None = None, frais: Decimal | None = None, autoriser_cloture: bool = False) -> Affectation:
    Paiement.objects.select_for_update().filter(pk=paiement.pk).exists()
    if rdv.owner_email != paiement.owner_email:
        raise ValidationError({'rendez_vous': 'Rendez-vous introuvable.'})
    if paiement.nature in NATURES_SANS_RDV[:2]:
        raise Conflit('Une vente ou une utilisation de bon cadeau ne s’affecte pas à un rendez-vous.')
    verifier_rdv(rdv, autoriser_cloture)
    montant = arrondi(montant)
    if validee:
        verifier_borne(paiement, montant)
    existante = Affectation.objects.filter(paiement=paiement, rendez_vous=rdv).first()
    if existante is not None:
        if existante.validee:
            raise Conflit('Ce paiement est déjà affecté à ce rendez-vous.')
        existante.delete()
    return Affectation.objects.create(
        paiement=paiement, rendez_vous=rdv, montant_affecte=montant,
        frais_affectes=frais if frais is not None else frais_au_prorata(paiement, montant),
        methode=methode, raison=raison[:255], score=score, validee=validee,
        validee_le=timezone.now() if validee else None)


@transaction.atomic
def valider(a: Affectation) -> Affectation:
    a = Affectation.objects.select_for_update().select_related('paiement', 'rendez_vous').get(pk=a.pk)
    if a.validee:
        return a
    if a.rejetee_le:
        raise Conflit('Cette suggestion a été rejetée.')
    verifier_rdv(a.rendez_vous, autoriser_cloture=a.paiement.nature == 'versement_plateforme')
    verifier_borne(a.paiement, a.montant_affecte, sauf=a)
    a.validee, a.validee_le = True, timezone.now()
    a.save(update_fields=['validee', 'validee_le'])
    # Les autres suggestions non validées de ce paiement deviennent caduques si tout est affecté.
    if total_valide(a.paiement) == a.paiement.montant_brut:
        a.paiement.affectations.filter(validee=False, rejetee_le__isnull=True).update(rejetee_le=timezone.now())
    marquer_factures_payees(a.rendez_vous)
    return a


def rejeter(a: Affectation) -> Affectation:
    if a.validee:
        raise Conflit('Une affectation validée ne se rejette pas : supprimez-la si le rendez-vous n’est pas clôturé.')
    a.rejetee_le = timezone.now()
    a.save(update_fields=['rejetee_le'])
    return a


def marquer_factures_payees(rdv: RendezVous) -> None:
    from .rdv import reste_a_payer
    if reste_a_payer(rdv) == ZERO:
        rdv.factures.filter(type='facture', statut__in=['emise', 'envoyee']).update(statut='payee')


# ── Avances et paiements d'un RDV (points d'extension du lot 3) ─────────────
def _affecte(rdv: RendezVous, avance: bool) -> Decimal:
    qs = Affectation.objects.filter(rendez_vous=rdv, validee=True, paiement__statut='encaisse')
    qs = qs.filter(paiement__nature__in=Paiement.NATURES_AVANCE) if avance else qs.exclude(
        paiement__nature__in=Paiement.NATURES_AVANCE)
    return qs.aggregate(s=Sum('montant_affecte'))['s'] or ZERO


def avance_payee(rdv: RendezVous) -> Decimal:
    return _affecte(rdv, True)


def paye_hors_avance(rdv: RendezVous) -> Decimal:
    return _affecte(rdv, False)


def paiements_candidats(rdv: RendezVous, donnees: dict) -> None:
    """Écran de clôture : paiements encaissés non entièrement affectés autour du RDV."""
    debut, fin = rdv.debut - timedelta(days=60), rdv.fin + timedelta(days=2)
    out = []
    for p in (Paiement.objects.filter(owner_email=rdv.owner_email, statut='encaisse', montant_brut__gt=0,
                                      date_encaissement__range=(debut, fin))
              .exclude(nature__in=NATURES_SANS_RDV).order_by('-date_encaissement')[:30]):
        reste = p.reste_a_affecter()
        if reste > ZERO:
            out.append({'id': p.pk, 'date_encaissement': p.date_encaissement, 'montant_brut': p.montant_brut,
                        'reste_a_affecter': reste, 'moyen': p.moyen, 'nature': p.nature, 'payeur_nom': p.payeur_nom,
                        'libelle': p.libelle})
    donnees['paiements_candidats'] = out


def effets_cloture(rdv: RendezVous, corps: dict, resultat: dict, acces) -> None:
    """Paiement saisi ou rattaché dans le geste de clôture (tout ou rien avec la clôture)."""
    paiement = corps.get('paiement') or None
    if not paiement:
        return
    if not isinstance(paiement, dict):
        raise ValidationError({'paiement': 'Attendu : {id} d’un paiement existant, ou {moyen, montant_brut}.'})
    from .rdv import reste_a_payer
    if paiement.get('id'):
        p = Paiement.objects.filter(pk=paiement['id'], owner_email=rdv.owner_email).first()
        if p is None:
            raise ValidationError({'paiement': 'Paiement introuvable.'})
        montant = Decimal(str(paiement.get('montant_affecte') or min(p.reste_a_affecter(), reste_a_payer(rdv))))
        affecter(p, rdv, montant, 'manuelle', 'Rattaché à la clôture du rendez-vous', True, autoriser_cloture=True)
    else:
        try:
            montant = Decimal(str(paiement.get('montant_brut')))
        except Exception:
            raise ValidationError({'paiement': 'Montant du paiement invalide.'})
        if montant <= ZERO:
            raise ValidationError({'paiement': 'Le montant du paiement doit être positif.'})
        p = enregistrer(rdv.owner_email, source='manuel', nature=paiement.get('nature') or 'solde',
                        moyen=paiement.get('moyen') or 'especes', montant_brut=montant,
                        date_encaissement=timezone.now(), payeur_nom=str(rdv.client)[:160],
                        libelle=f'Clôture du RDV {rdv.code_reference}',
                        metadonnees_brutes={'saisi_depuis_rdv': rdv.pk})
        affecter(p, rdv, montant, 'saisie_depuis_rdv', 'Saisi à la clôture du rendez-vous', True,
                 autoriser_cloture=True)
    resultat['paiement'] = p.pk


crochets.AVANCE_PAYEE.append(avance_payee)
crochets.PAYE_RDV.append(paye_hors_avance)
crochets.CLOTURE_PREPARER.append(paiements_candidats)
crochets.CLOTURE_EFFETS.append(effets_cloture)


def encaisse_du_jour(owner_email: str, jour) -> Decimal:
    from .rdv import bornes_du_jour
    debut, fin = bornes_du_jour(jour)
    # Un paiement remboursé a bien été encaissé ce jour-là ; son remboursement (signe inverse) est
    # compté au jour où il a lieu.
    return (Paiement.objects.filter(owner_email=owner_email, statut__in=('encaisse', 'rembourse'),
                                    date_encaissement__gte=debut,
                                    date_encaissement__lt=fin).exclude(nature='vente_bon_cadeau')
            .aggregate(s=Sum('montant_brut'))['s'] or ZERO)


crochets.ENCAISSE_JOUR.append(encaisse_du_jour)


# ── Rapprochement (ordre : lien > saisie depuis le RDV > code > score) ───────
def normaliser(texte: str) -> str:
    """Règle « Code de référence tolérant » : sans espaces, tirets ni casse."""
    return re.sub(r'[\s\-_.]+', '', texte or '').upper()


def textes_du_paiement(p: Paiement) -> str:
    m = p.metadonnees_brutes or {}
    morceaux = [p.libelle] + [str(m.get(k, '')) for k in ('description', 'note', 'message', 'libelle')]
    return ' '.join(morceaux)


def rdv_par_code(p: Paiement) -> list[RendezVous]:
    texte = normaliser(textes_du_paiement(p))
    if len(texte) < 6:
        return []
    fenetres = {texte[i:i + 6] for i in range(len(texte) - 5)}
    return list(RendezVous.objects.filter(owner_email=p.owner_email, code_reference__in=fenetres))


def deja_rejetes(p: Paiement) -> set[int]:
    return set(p.affectations.filter(rejetee_le__isnull=False).values_list('rendez_vous_id', flat=True))


def lire_date_rdv(valeur):
    """« date du rendez-vous » saisie par le client sur le lien Stripe : JJ/MM/AAAA ou AAAA-MM-JJ."""
    from datetime import date
    v = str(valeur or '').strip()
    m = re.fullmatch(r'(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})', v)
    try:
        if m:
            annee = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
            return date(annee, int(m.group(2)), int(m.group(1)))
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def repartir_versement(p: Paiement) -> list[int]:
    """Règle « Répartition d'un versement de plateforme » : RDV du canal sur la période, non encore
    payés ; une suggestion par RDV (part du RDV, commission en frais), jusqu'au montant versé."""
    from .rdv import commission_attendue, reste_a_payer
    if p.canal_id is None:
        return []
    m = p.metadonnees_brutes or {}
    debut = lire_date_rdv(m.get('periode_debut')) or timezone.localdate(p.date_encaissement - timedelta(days=45))
    fin = lire_date_rdv(m.get('periode_fin')) or timezone.localdate(p.date_encaissement)
    exclus = deja_rejetes(p) | set(p.affectations.values_list('rendez_vous_id', flat=True))
    reste = p.reste_a_affecter()
    out = []
    for r in (RendezVous.objects.filter(owner_email=p.owner_email, canal_id=p.canal_id, debut__date__gte=debut,
                                        debut__date__lte=fin, statut__in=STATUTS_AFFECTABLES + ('cloture',))
              .exclude(pk__in=exclus).order_by('debut')):
        du = reste_a_payer(r)
        if du <= ZERO or reste <= ZERO:
            continue
        part = min(du, reste)
        out.append(affecter(p, r, part, 'score_auto', f'RDV du canal sur la période du versement ({debut:%d/%m} – {fin:%d/%m})',
                            False, score=Decimal('0.5'), frais=commission_attendue(r), autoriser_cloture=True).pk)
        reste -= part
    return out


def candidats_par_score(p: Paiement) -> list[tuple[RendezVous, Decimal, list[str]]]:
    """Règle « Rapprochement par score » : fenêtre et critères selon la nature du paiement."""
    from .rdv import reste_a_payer
    date, montant = p.date_encaissement, p.montant_brut
    exclus = deja_rejetes(p)
    date_rdv = lire_date_rdv((p.metadonnees_brutes or {}).get('date_rdv'))
    base = RendezVous.objects.filter(owner_email=p.owner_email, statut__in=STATUTS_AFFECTABLES).select_related('client')
    resultats = []
    if p.nature in Paiement.NATURES_AVANCE:
        # Avance : du début du RDV − 60 jours à son début ; montant = avance attendue ; email du payeur.
        for r in base.filter(debut__gte=date, debut__lte=date + timedelta(days=60)):
            if r.pk in exclus:
                continue
            score, raisons = Decimal('0.2'), ['dans la fenêtre de l’avance']
            restant = r.avance_demandee - avance_payee(r)
            if restant > ZERO and abs(restant - montant) < Decimal('0.01'):
                score += Decimal('0.5')
                raisons.append('montant = avance attendue')
            if p.payeur_email and r.client.email and p.payeur_email.lower() == r.client.email.lower():
                score += Decimal('0.3')
                raisons.append('email du payeur = email de la cliente')
            if date_rdv is not None and timezone.localdate(r.debut) == date_rdv:
                score += Decimal('0.3')
                raisons.append('date du rendez-vous indiquée au paiement')
            resultats.append((r, min(score, UN), raisons))
    elif p.nature in ('solde', 'autre'):
        # Solde sur place : du début du RDV à 2 h après sa fin ; montant proche du reste à payer.
        for r in base.filter(debut__lte=date, fin__gte=date - timedelta(hours=2)):
            if r.pk in exclus:
                continue
            score, raisons = Decimal('0.2'), ['pendant le rendez-vous ou juste après']
            reste = reste_a_payer(r)
            if reste > ZERO and abs(reste - montant) < Decimal('0.01'):
                score += Decimal('0.7')
                raisons.append('montant = reste à payer')
            elif reste > ZERO and abs(reste - montant) <= reste * Decimal('0.05'):
                score += Decimal('0.4')
                raisons.append('montant proche du reste à payer')
            nom = (p.payeur_nom or '').lower()
            if nom and r.client.nom and r.client.nom.lower() in nom:
                score += Decimal('0.1')
                raisons.append('nom du payeur = nom de la cliente')
            resultats.append((r, min(score, UN), raisons))
    resultats.sort(key=lambda x: x[1], reverse=True)
    return resultats


def montant_pour(p: Paiement, rdv: RendezVous) -> Decimal:
    reste = p.reste_a_affecter()
    if p.nature in Paiement.NATURES_AVANCE:
        restant = rdv.avance_demandee - avance_payee(rdv)
        return min(reste, restant) if restant > ZERO else reste
    from .rdv import reste_a_payer
    du = reste_a_payer(rdv)
    return min(reste, du) if du > ZERO else reste


@transaction.atomic
def rapprocher(p: Paiement) -> dict:
    """Crée les affectations (certaines, validées) ou les suggestions (jamais validées en silence)."""
    p = Paiement.objects.get(pk=p.pk)
    if p.statut == 'encaisse' and p.nature == 'versement_plateforme' and p.montant_brut > ZERO:
        return {'methode': None, 'suggestions': repartir_versement(p)}
    if p.statut != 'encaisse' or p.nature in NATURES_SANS_RDV or p.nature == 'versement_plateforme':
        return {'methode': None, 'raison': 'nature ou statut non affectable automatiquement'}
    if p.montant_brut <= ZERO or p.reste_a_affecter() <= ZERO:
        return {'methode': None, 'raison': 'rien à affecter'}
    m = p.metadonnees_brutes or {}
    owner = p.owner_email
    # 1) Identifiant du RDV dans les métadonnées (lien de paiement de l'app).
    rdv_id = m.get('rendez_vous_id') or m.get('rdv_id')
    if rdv_id:
        r = RendezVous.objects.filter(pk=rdv_id, owner_email=owner).first()
        if r is not None and r.statut in STATUTS_AFFECTABLES:
            a = affecter(p, r, montant_pour(p, r), 'lien_direct', 'Identifiant du RDV dans les métadonnées du paiement',
                         True, score=UN)
            return {'methode': 'lien_direct', 'affectation': a.pk}
    # 2) Paiement saisi depuis l'écran d'un RDV.
    saisi = m.get('saisi_depuis_rdv')
    if saisi:
        r = RendezVous.objects.filter(pk=saisi, owner_email=owner).first()
        if r is not None and r.statut in STATUTS_AFFECTABLES:
            a = affecter(p, r, montant_pour(p, r), 'saisie_depuis_rdv', 'Saisi depuis l’écran du rendez-vous', True,
                         score=UN)
            return {'methode': 'saisie_depuis_rdv', 'affectation': a.pk}
    # 3) Code de référence dans le libellé, la description ou la note.
    par_code = [r for r in rdv_par_code(p) if r.statut in STATUTS_AFFECTABLES and r.pk not in deja_rejetes(p)]
    if len(par_code) == 1:
        r = par_code[0]
        a = affecter(p, r, montant_pour(p, r), 'code_reference', f'Code {r.code_reference} trouvé dans le libellé',
                     True, score=UN)
        return {'methode': 'code_reference', 'affectation': a.pk}
    # 4) Score.
    candidats = [c for c in candidats_par_score(p) if c[1] >= SEUIL_SUGGESTION]
    forts = [c for c in candidats if c[1] >= SEUIL_AUTO]
    if len(forts) == 1 and (len(candidats) == 1 or candidats[1][1] < SEUIL_AUTO):
        r, score, raisons = forts[0]
        a = affecter(p, r, montant_pour(p, r), 'score_auto', ' ; '.join(raisons), True, score=score)
        return {'methode': 'score_auto', 'affectation': a.pk}
    suggestions = []
    for r, score, raisons in candidats[:3]:
        if not Affectation.objects.filter(paiement=p, rendez_vous=r).exists():
            suggestions.append(affecter(p, r, montant_pour(p, r), 'score_auto', ' ; '.join(raisons), False,
                                        score=score).pk)
    return {'methode': None, 'suggestions': suggestions}


# ── Annulation ───────────────────────────────────────────────────────────────
def proposer_annulation(rdv: RendezVous, initiative: str, quand=None) -> dict:
    """Règle « Issue proposée à l'annulation »."""
    quand = quand or timezone.now()
    profil = ProfilPro.objects.filter(owner_email=rdv.owner_email).first()
    delai = profil.delai_annulation_heures if profil else 48
    dans_delai = quand <= rdv.debut - timedelta(hours=delai)
    montant = avance_payee(rdv)
    nature = rdv.nature_avance or 'arrhes'
    if initiative == 'pro':
        issue = 'restituee_au_double' if nature == 'arrhes' and montant > ZERO else 'remboursee'
    else:
        issue = 'remboursee' if dans_delai else 'conservee'
    return {'issue_proposee': issue, 'montant': montant, 'dans_delai_sans_frais': dans_delai, 'nature_avance': nature,
            'delai_heures': delai}


def effets_annulation(rdv: RendezVous, corps: dict, acces) -> None:
    """Point d'extension ANNULATION_EFFETS : crée l'Annulation (et le report de l'avance).
    Annulation venue de l'agenda (job, sans utilisateur) : rien n'est décidé à sa place ; si une
    avance était payée, « À traiter » demande d'en décider (annulation sans issue)."""
    if acces is None:
        return
    initiative = corps.get('initiative') or ('pro' if acces is not None else 'client')
    if initiative not in dict(Annulation.INITIATIVES):
        raise ValidationError({'initiative': 'Initiative attendue : client ou pro.'})
    proposition = proposer_annulation(rdv, initiative)
    issue = corps.get('issue_avance') or proposition['issue_proposee']
    if issue not in dict(Annulation.ISSUES):
        raise ValidationError({'issue_avance': 'Issue inconnue.'})
    nouveau = None
    if issue == 'reportee':
        nouveau = RendezVous.objects.filter(pk=corps.get('nouveau_rdv'), owner_email=rdv.owner_email).exclude(
            statut__in=['annule', 'ignore', 'cloture']).exclude(pk=rdv.pk).first()
        if nouveau is None:
            raise ValidationError({'nouveau_rdv': 'Un report exige le nouveau rendez-vous (non annulé, non clôturé).'})
    if issue == 'restituee_au_double' and initiative != 'pro':
        raise ValidationError({'issue_avance': 'La restitution au double ne vaut que si le professionnel annule.'})
    annulation = Annulation.objects.create(
        rendez_vous=rdv, date=timezone.now(), initiative=initiative, issue_avance=issue,
        montant_concerne=proposition['montant'], motif=str(corps.get('motif') or ''), nouveau_rdv=nouveau)
    if nouveau is not None:
        # Report : l'affectation de l'avance passe au nouveau RDV, sans nouveau paiement.
        for a in Affectation.objects.filter(rendez_vous=rdv, validee=True, paiement__nature__in=Paiement.NATURES_AVANCE):
            if Affectation.objects.filter(paiement=a.paiement, rendez_vous=nouveau).exists():
                raise Conflit('Ce paiement est déjà affecté au nouveau rendez-vous.')
            a.rendez_vous = nouveau
            a.raison = f'{a.raison} — reportée depuis le RDV {rdv.code_reference}'[:255]
            a.save(update_fields=['rendez_vous', 'raison'])
    corps['_annulation'] = annulation.pk
    corps['_issue_proposee'] = proposition['issue_proposee']


crochets.ANNULATION_EFFETS.append(effets_annulation)


# ── Réservations payées ──────────────────────────────────────────────────────
ETATS_AVANCE = ('a_recevoir', 'recues', 'conservees', 'remboursees', 'reportees', 'restituees_au_double')


def reservations(owner_email: str, etat: str | None = None) -> list[dict]:
    out = []
    issues = {'conservee': 'conservees', 'remboursee': 'remboursees', 'reportee': 'reportees',
              'restituee_au_double': 'restituees_au_double'}
    qs = (RendezVous.objects.filter(owner_email=owner_email).filter(Q(avance_demandee__gt=0) | Q(annulation__isnull=False))
          .select_related('client', 'annulation').order_by('-debut'))
    for r in qs:
        payee = avance_payee(r)
        annulation = getattr(r, 'annulation', None) if hasattr(r, 'annulation') else None
        if annulation is not None:
            e = issues[annulation.issue_avance]
        elif r.statut in ('annule', 'ignore'):
            continue
        elif payee >= r.avance_demandee and payee > ZERO:
            e = 'recues'
        elif r.avance_demandee > payee:
            e = 'a_recevoir'
        else:
            continue
        if etat and e != etat:
            continue
        out.append({'rdv': r.pk, 'code_reference': r.code_reference, 'debut': r.debut, 'client': str(r.client),
                    'statut': r.statut, 'avance_demandee': r.avance_demandee, 'avance_payee': payee,
                    'nature_avance': r.nature_avance or 'arrhes', 'etat': e,
                    'annulation': None if annulation is None else {
                        'id': annulation.pk, 'date': annulation.date, 'initiative': annulation.initiative,
                        'issue_avance': annulation.issue_avance, 'montant_concerne': annulation.montant_concerne}})
    return out


# ── À traiter ────────────────────────────────────────────────────────────────
@a_traiter.fournisseur
def paiements_non_affectes(owner_email, profil):
    from .aide import ancre_raison
    out = []
    for p in (Paiement.objects.filter(owner_email=owner_email, statut='encaisse', montant_brut__gt=0)
              .exclude(nature__in=NATURES_SANS_RDV).order_by('-date_encaissement')[:200]):
        if p.reste_a_affecter() <= ZERO:
            continue
        if p.affectations.filter(validee=False, rejetee_le__isnull=True).exists():
            continue  # déjà proposé comme suggestion
        out.append({'type': 'paiement_non_affecte', 'gravite': 'attention',
                    'texte': f'Paiement de {p.montant_brut} € du {timezone.localtime(p.date_encaissement):%d/%m} '
                             f'({p.payeur_nom or p.get_moyen_display()}) non affecté.',
                    'lien': '/rapprochement', 'aide': ancre_raison(p)})
    return out


@a_traiter.fournisseur
def suggestions_a_valider(owner_email, profil):
    from .aide import RAISONS
    qs = (Affectation.objects.filter(paiement__owner_email=owner_email, validee=False, rejetee_le__isnull=True)
          .select_related('paiement', 'rendez_vous__client'))
    return [{'type': 'suggestion_a_valider', 'gravite': 'attention',
             'texte': f'Paiement de {a.paiement.montant_brut} € → RDV {a.rendez_vous.code_reference} '
                      f'({a.rendez_vous.client}) ? Score {a.score}.', 'lien': '/rapprochement',
             'aide': RAISONS['plusieurs_candidats']} for a in qs]


@a_traiter.fournisseur
def avances_non_payees(owner_email, profil):
    """Règle « Relance des avances non payées » : avec l'action « renvoyer le lien de paiement »."""
    from .liens_paiement import avances_a_relancer, element_relance
    return [element_relance(r) for r in avances_a_relancer(owner_email, profil)]


@a_traiter.fournisseur
def annulations_sans_issue(owner_email, profil):
    out = []
    for r in RendezVous.objects.filter(owner_email=owner_email, statut='annule', annulation__isnull=True).select_related('client'):
        if avance_payee(r) > ZERO:
            out.append({'type': 'annulation_sans_issue', 'gravite': 'attention',
                        'texte': f'RDV annulé du {timezone.localtime(r.debut):%d/%m} ({r.client}) : décidez du sort de l’avance.',
                        'lien': f'/rdv/{r.pk}'})
    return out


# ── Synthèse client ──────────────────────────────────────────────────────────
def synthese_client(client, avec_risque=True) -> dict:
    from . import rentabilite
    from .rdv import montant_attendu, reste_a_payer
    rdvs = list(client.rendez_vous.prefetch_related('lignes').select_related('canal').order_by('-debut'))
    clotures = [r for r in rdvs if r.statut == 'cloture']
    ca = sum((montant_attendu(r) for r in clotures), ZERO)
    ctx = rentabilite.Contexte(client.owner_email, avec_risque)
    marge = sum((rentabilite.bilan_rdv(r, ctx)['marge'] for r in clotures), ZERO)
    impayes = sum((reste_a_payer(r) for r in rdvs if r.statut in ('effectue', 'cloture')), ZERO)
    par_statut: dict[str, int] = {}
    for r in rdvs:
        par_statut[r.statut] = par_statut.get(r.statut, 0) + 1
    return {
        'ca': arrondi(ca), 'marge': arrondi(marge), 'impayes': arrondi(impayes),
        'rdv': {'total': len(rdvs), 'par_statut': par_statut,
                'derniers': [{'id': r.pk, 'debut': r.debut, 'statut': r.statut, 'code_reference': r.code_reference,
                              'montant_attendu_ttc': montant_attendu(r)} for r in rdvs[:10]]},
        'detail_marge': ('Somme des marges des RDV clôturés (CA HT au réel, TTC en franchise − coût de revient : '
                         'matières, commission, frais, trajets, risque, part des charges fixes) ; détail de chaque RDV '
                         'dans « Expliquer » (marge_rdv).'),
    }


# ── Diagnostic des sources ───────────────────────────────────────────────────
METHODES_ORDRE = ('lien_direct', 'saisie_depuis_rdv', 'code_reference', 'score_auto', 'manuelle')
CONSEILS = {
    'stripe': 'Créez vos liens de paiement depuis le RDV : ils portent le RDV et s’affectent seuls.',
    'sumup': 'Saisissez le code de référence du RDV dans la description du paiement SumUp.',
    'manuel': 'Saisissez le paiement depuis l’écran du RDV (ou de la clôture) : il s’y affecte directement.',
    'wecasa_releve': 'Le relevé Wecasa se répartit sur les RDV de la période : vérifiez les suggestions.',
    'zen_agenda': 'Demandez au client de mettre le code de référence dans le libellé du virement.',
}


def diagnostic_sources(owner_email: str, du=None, au=None) -> dict:
    """Part des paiements affectés par méthode, pour chaque source (paiements encaissés affectables de la période)."""
    au = au or timezone.localdate()
    du = du or au - timedelta(days=90)
    debut = timezone.make_aware(datetime.combine(du, datetime.min.time()))
    fin = timezone.make_aware(datetime.combine(au + timedelta(days=1), datetime.min.time()))
    paiements = (Paiement.objects.filter(owner_email=owner_email, statut='encaisse', montant_brut__gt=0,
                                         date_encaissement__gte=debut, date_encaissement__lt=fin)
                 .exclude(nature__in=NATURES_SANS_RDV).prefetch_related('affectations'))
    par_source: dict = {}
    for p in paiements:
        s = par_source.setdefault(p.source, {'source': p.source, 'libelle': p.get_source_display(), 'paiements': 0,
                                             'affectes': 0, 'en_suggestion': 0, 'non_affectes': 0,
                                             'par_methode': {m: 0 for m in METHODES_ORDRE}})
        s['paiements'] += 1
        validees = [a for a in p.affectations.all() if a.validee]
        if validees:
            s['affectes'] += 1
            premiere = min(validees, key=lambda a: METHODES_ORDRE.index(a.methode))
            s['par_methode'][premiere.methode] += 1
        elif any(a.rejetee_le is None for a in p.affectations.all()):
            s['en_suggestion'] += 1
        else:
            s['non_affectes'] += 1
    out = []
    for s in par_source.values():
        n = s['paiements']
        s['taux_affectation_pct'] = arrondi(Decimal(s['affectes']) * 100 / n) if n else ZERO
        s['par_methode'] = {m: {'nombre': c, 'pct': arrondi(Decimal(c) * 100 / n) if n else ZERO}
                            for m, c in s['par_methode'].items()}
        automatiques = s['par_methode']['lien_direct']['nombre'] + s['par_methode']['saisie_depuis_rdv']['nombre'] \
            + s['par_methode']['code_reference']['nombre']
        s['conseil'] = CONSEILS.get(s['source'], '') if n and automatiques * 2 < n else ''
        out.append(s)
    out.sort(key=lambda s: -s['paiements'])
    return {'du': du, 'au': au, 'par_source': out}
