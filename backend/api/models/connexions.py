"""Connexions aux sources (paiement, agenda), exécutions de synchro, règles d'import, traces et
conflits d'agenda."""
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

from ..chiffrement import chiffrer, dechiffrer
from .base import Possede


class Connexion(Possede):
    """Connexion d'une source. Les secrets (clé d'API, secret de webhook, URL iCal) sont chiffrés
    en base et jamais rendus par l'API ; le message d'erreur est un texte fixe choisi dans une liste."""

    ETATS = [('non_connectee', 'Non connectée'), ('connectee', 'Connectée'), ('erreur', 'En erreur'),
             ('a_reconnecter', 'À reconnecter')]
    SECRETS = ('cle_api', 'secret_webhook', 'url_ical')

    type = models.ForeignKey('TypeConnecteur', on_delete=models.PROTECT, related_name='connexions')
    liens_stripe_declares = models.JSONField(default=dict, blank=True)
    etat = models.CharField(max_length=14, choices=ETATS, default='non_connectee')
    cle_api_chiffree = models.TextField(blank=True)
    secret_webhook_chiffre = models.TextField(blank=True)
    url_ical_chiffree = models.TextField(blank=True)
    derniere_synchro = models.DateTimeField(null=True, blank=True)
    historique_importe_le = models.DateTimeField(null=True, blank=True)
    dernier_message_erreur = models.CharField(max_length=255, blank=True)
    jeton_webhook = models.CharField(max_length=64, null=True, blank=True, unique=True,
                                     validators=[RegexValidator(r'^[A-Za-z0-9_-]{32,64}$')])
    agendas_selectionnes = models.JSONField(default=list, blank=True)
    agenda_ecriture = models.CharField(max_length=255, blank=True)
    jeton_synchro = models.TextField(blank=True, help_text='syncToken Google (synchro incrémentale).')

    class Meta:
        ordering = ['type__ordre']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'type'], name='connexion_unique_par_type')]

    def __str__(self):
        return f'Connexion {self.type_id} de {self.owner_email}'

    # Secrets : lecture et écriture en clair seulement côté serveur.
    def secret(self, nom: str) -> str:
        return dechiffrer(getattr(self, self._colonne(nom)))

    def poser_secret(self, nom: str, valeur: str) -> None:
        setattr(self, self._colonne(nom), chiffrer(valeur) if valeur else '')

    def secret_renseigne(self, nom: str) -> bool:
        return bool(getattr(self, self._colonne(nom)))

    @staticmethod
    def _colonne(nom: str) -> str:
        return {'cle_api': 'cle_api_chiffree', 'secret_webhook': 'secret_webhook_chiffre',
                'url_ical': 'url_ical_chiffree'}[nom]


class ExecutionSynchro(models.Model):
    TYPES = [('synchro', 'Synchronisation'), ('reprise_historique', "Reprise de l'historique"),
             ('import_releve', 'Import de relevé')]
    STATUTS = [('en_cours', 'En cours'), ('reussie', 'Réussie'), ('echouee', 'Échouée')]

    connexion = models.ForeignKey(Connexion, on_delete=models.CASCADE, related_name='executions')
    type = models.CharField(max_length=20, choices=TYPES)
    debut = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUTS, default='en_cours')
    progress = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    nombre_importes = models.PositiveIntegerField(default=0)
    message = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-debut']
        constraints = [models.CheckConstraint(condition=Q(progress__gte=0) & Q(progress__lte=100),
                                              name='execution_progress_0_100')]


class RegleImport(Possede):
    ACTIONS = [('ignorer', 'Ignorer'), ('qualifier_avec_prestation', 'Qualifier avec une prestation')]

    agenda_source = models.CharField(max_length=255)
    motif_titre = models.CharField(max_length=160)
    action = models.CharField(max_length=30, choices=ACTIONS)
    active = models.BooleanField(default=True)
    prestation_defaut = models.ForeignKey('Prestation', on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='regles_import')

    class Meta:
        ordering = ['agenda_source', 'motif_titre']
        constraints = [models.UniqueConstraint(fields=['owner_email', 'agenda_source', 'motif_titre'],
                                               name='regle_import_unique')]


class TraceAgenda(models.Model):
    """Changement venu de l'agenda externe (ou conflit résolu) : avant / après. Jamais modifiée."""

    TYPES = [('cree', 'Créé'), ('deplace', 'Déplacé'), ('supprime', 'Supprimé'), ('conflit_resolu', 'Conflit résolu')]

    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.CASCADE, related_name='traces_agenda')
    type = models.CharField(max_length=16, choices=TYPES)
    avant = models.JSONField(default=dict, blank=True)
    apres = models.JSONField(default=dict, blank=True)
    date = models.DateTimeField()

    class Meta:
        ordering = ['-date', '-id']

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise ValueError('Une trace d’agenda ne se modifie jamais.')
        return super().save(*args, **kwargs)


class ConflitAgenda(models.Model):
    CHOIX = [('garder_app', "Garder la version de l'app"), ('garder_agenda', "Garder la version de l'agenda")]

    rendez_vous = models.ForeignKey('RendezVous', on_delete=models.CASCADE, related_name='conflits_agenda')
    detecte_le = models.DateTimeField()
    version_app = models.JSONField()
    version_agenda = models.JSONField()
    choix = models.CharField(max_length=14, choices=CHOIX, blank=True)
    resolu_le = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-detecte_le']
