"""Sérialiseur de base : champs réservés au propriétaire, relations limitées à ses données."""
from rest_framework import serializers


class ProSerializer(serializers.ModelSerializer):
    """- `champs_proprietaire` : rendus au seul propriétaire. Un sérialiseur appelé sans `request`
      (ou sans accès calculé) ne sait pas qui lit : ces champs y sont masqués par défaut.
    - `liens_possedes` : {champ: chemin vers owner_email} ; une relation ne peut viser qu'un objet
      du même professionnel (sinon « objet introuvable », jamais « appartient à un autre »)."""

    champs_proprietaire: tuple = ()
    liens_possedes: dict = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        acces = self.context.get('acces')
        for nom, chemin in self.liens_possedes.items():
            champ = self.fields.get(nom)
            if champ is None or getattr(champ, 'read_only', False):
                continue
            cible = getattr(champ, 'child_relation', champ)
            if getattr(cible, 'queryset', None) is not None:
                proprio = acces.owner_email if acces else None
                cible.queryset = cible.queryset.filter(**{chemin: proprio})

    def lecteur_est_proprietaire(self) -> bool:
        acces = self.context.get('acces')
        return bool(acces and acces.est_proprietaire)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self.lecteur_est_proprietaire():
            for nom in self.champs_proprietaire:
                data.pop(nom, None)
        return data
