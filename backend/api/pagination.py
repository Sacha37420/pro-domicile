from rest_framework.pagination import PageNumberPagination


class Pagination(PageNumberPagination):
    """Listes paginées par `?page=` ; `?taille=` (200 au plus) pour les listes de choix."""

    page_size = 50
    page_size_query_param = 'taille'
    max_page_size = 200
