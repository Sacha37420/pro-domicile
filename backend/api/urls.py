from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import lab_ai
from .views import MeView
from .views import sites
from .views import agenda, aide, bons, deplacements, imports, paiements, rdv, rentabilite, risques, socle, stock, tva

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register('metiers', socle.MetierViewSet)
router.register('modeles-prestation', socle.ModelePrestationViewSet)
router.register('partages-comptable', socle.PartageComptableViewSet)
router.register('clients', socle.ClientViewSet)
router.register('adresses', socle.AdresseViewSet)
router.register('categories-prestation', socle.CategoriePrestationViewSet)
router.register('prestations', socle.PrestationViewSet)
router.register('variantes', socle.VarianteViewSet)
router.register('canaux', socle.CanalVenteViewSet)
router.register('prix-canal', socle.PrixCanalViewSet)
router.register('connecteurs', socle.TypeConnecteurViewSet)
router.register('aide/articles', aide.ArticleAideViewSet)
router.register('aide/illustrations', aide.IllustrationAideViewSet)
router.register('rdv', rdv.RendezVousViewSet)
router.register('lignes-rdv', rdv.LigneRdvViewSet)
router.register('paiements', paiements.PaiementViewSet)
router.register('affectations', paiements.AffectationViewSet)
router.register('annulations', paiements.AnnulationViewSet)
router.register('factures', paiements.FactureViewSet)
router.register('imports', imports.ImportViewSet)
router.register('correspondances-memorisees', imports.CorrespondanceMemoriseeViewSet)
router.register('connexions', agenda.ConnexionViewSet)
router.register('executions-synchro', agenda.ExecutionSynchroViewSet)
router.register('regles-import', agenda.RegleImportViewSet)
router.register('traces-agenda', agenda.TraceAgendaViewSet)
router.register('conflits-agenda', agenda.ConflitAgendaViewSet)
router.register('bons-cadeaux', bons.BonCadeauViewSet)
router.register('utilisations-bons', bons.UtilisationBonViewSet)
router.register('attestations-plateforme', bons.AttestationPlateformeViewSet)
router.register('evenements-webhook', bons.EvenementWebhookViewSet)
router.register('fournisseurs', stock.FournisseurViewSet)
router.register('articles', stock.ArticleViewSet)
router.register('achats', stock.AchatViewSet)
router.register('lignes-achat', stock.LigneAchatViewSet)
router.register('mouvements-stock', stock.MouvementStockViewSet)
router.register('recettes', stock.LigneRecetteViewSet)
router.register('vehicules', deplacements.VehiculeViewSet)
router.register('bareme-km', deplacements.BaremeKmViewSet)
router.register('trajets', deplacements.TrajetViewSet)
router.register('risques', risques.RisqueViewSet)
router.register('incidents', risques.IncidentViewSet)
router.register('soirees', risques.SoireeDeclareeViewSet)
router.register('periodes-tva', tva.PeriodeTVAViewSet)
router.register('seuils-tva', tva.SeuilTVAViewSet)
router.register('charges-fixes', rentabilite.ChargeFixeViewSet)

urlpatterns = [
    path('me/', MeView.as_view()),
    path('profil/', socle.ProfilView.as_view()),
    path('profil/prestations-proposees/', socle.PrestationsProposeesView.as_view()),
    path('aujourdhui/', rdv.AujourdhuiView.as_view()),
    path('rapprochement/', paiements.RapprochementView.as_view()),
    path('diagnostic-sources/', paiements.DiagnosticSourcesView.as_view()),
    path('a-traiter/', paiements.ATraiterView.as_view()),
    path('reservations-payees/', paiements.ReservationsPayeesView.as_view()),
    path('exports/<str:objet>/', imports.ExportView.as_view()),
    path('aide/', aide.AideAccueilView.as_view()),
    path('agenda/synchroniser/', agenda.AgendaSynchroniserView.as_view()),
    path('agenda/ecrire/', agenda.AgendaEcrireView.as_view()),
    path('trajets/recalculer/', deplacements.RecalculerTrajetsView.as_view()),
    path('rentabilite/', rentabilite.RentabiliteView.as_view()),
    path('rentabilite/simulation-prix/', rentabilite.SimulationPrixView.as_view()),
    path('explications/<str:calcul>/<str:ident>/', rentabilite.ExplicationView.as_view()),
    path('tva/seuil-franchise/', tva.SeuilFranchiseView.as_view()),
    path('inventaires/', stock.InventaireView.as_view()),
    path('rdv/<int:pk>/sorties-stock-proposees/', stock.SortiesProposeesView.as_view()),
    path('prestations/<int:pk>/cout-de-revient/', stock.CoutDeRevientView.as_view()),
    path('imports/releve-plateforme/', bons.RelevePlateformeView.as_view()),
    # Seule route publique (décision du lot 8) : appelée par Stripe, signature vérifiée par connexion.
    path('webhooks/stripe/<str:jeton>/', bons.StripeWebhookView.as_view()),
    # Sites web publiés sur GitHub Pages (lot 19, contrat « pro-domicile-pages » I1).
    path('sites/', sites.SitesView.as_view()),
    path('sites/<uuid:pk>/', sites.SiteView.as_view()),
    path('sites/<uuid:pk>/brouillon/', sites.BrouillonView.as_view()),
    path('sites/<uuid:pk>/medias/', sites.MediasView.as_view()),
    path('sites/<uuid:pk>/medias/<uuid:mid>/', sites.MediaView.as_view()),
    path('sites/<uuid:pk>/medias/<uuid:mid>/contenu/', sites.MediaContenuView.as_view()),
    path('sites/<uuid:pk>/publier/', sites.PublierView.as_view()),
    path('sites/<uuid:pk>/assistant/', sites.AssistantView.as_view()),
    path('github/etat/', sites.GithubEtatView.as_view()),
    path('ai-status/', lab_ai.status_view),
    path('', include(router.urls)),
]
