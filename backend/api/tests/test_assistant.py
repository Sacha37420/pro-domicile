"""Assistant de l'éditeur (I3) : validation de la requête, outils fermés, actions vérifiées,
erreurs d'IA uniformes. Faux Modal et faux oauth-hub : aucun appel réseau."""
import json
from unittest import mock

from django.test import SimpleTestCase, override_settings

from api import lab_ai
from api.services import pages_assistant as pa

from .test_sites import SitesTestCase

NOMS = ['ajouter', 'remplacer', 'modifier_texte', 'modifier_style', 'modifier_attributs', 'deplacer', 'supprimer',
        'inserer_media', 'page', 'meta']


def corps(messages=None, **contexte):
    return {'messages': messages if messages is not None else [{'role': 'user', 'content': 'Ajoute un titre'}],
            'contexte': {'page': 'index.html', 'html': '<h1 id="t">Salut</h1>', 'selection': None, 'medias': [],
                         **contexte}}


def reponse(content=None, appels=(), finish='stop'):
    return {'content': content, 'tool_calls': [{'id': f'c{i}', 'name': n, 'arguments': a}
                                               for i, (n, a) in enumerate(appels)],
            'finish_reason': 'tool_calls' if appels else finish, 'usage': {}}


class OutilsTests(SimpleTestCase):
    def test_liste_fermee_et_figee(self):
        self.assertEqual([o['function']['name'] for o in pa.OUTILS], NOMS)
        for o in pa.OUTILS:
            self.assertEqual(o['type'], 'function')
            self.assertFalse(o['function']['parameters']['additionalProperties'])

    def test_invite_systeme(self):
        for mot in ('français', 'une seule action', 'media:', 'demande plutôt que deviner', 'script'):
            self.assertIn(mot, pa.INVITE)

    def test_verification_des_actions(self):
        m = '0b6f2c1e-1234-4abc-8def-0123456789ab'
        valides = [
            ('ajouter', {'html': '<p>a</p>'}, {'html': '<p>a</p>', 'cible': None, 'position': 'fin'}),
            ('ajouter', {'html': '<p onclick="x">a</p><script>x</script>', 'cible': 't', 'position': 'apres'},
             {'html': '<p>a</p>', 'cible': 't', 'position': 'apres'}),
            ('remplacer', {'cible': 't', 'html': f'<img src="media:{m}">'}, None),
            ('modifier_texte', {'cible': 't', 'texte': '<b>brut</b>'}, None),
            ('modifier_style', {'cible': 't', 'styles': {'position': 'fixed', 'color': 'red'}},
             {'cible': 't', 'styles': {'position': 'fixed', 'color': 'red'}, 'ecran': 'tous'}),
            ('modifier_attributs', {'cible': 'a1', 'attributs': {'href': 'https://x.fr', 'target': '_blank',
                                                                 'title': None}}, None),
            ('deplacer', {'cible': 'a', 'vers': 'b', 'position': 'avant'}, None),
            ('supprimer', {'cible': 'a'}, None),
            ('inserer_media', {'media_id': m, 'alt': 'Photo'},
             {'media_id': m, 'alt': 'Photo', 'cible': None, 'position': 'fin'}),
            ('page', {'action': 'creer', 'chemin': 'tarifs.html', 'titre': 'Tarifs'}, None),
            ('meta', {'titre': 'Accueil'}, None),
        ]
        for nom, args, attendu in valides:
            with self.subTest(nom):
                self.assertEqual(pa.verifier_action(nom, args, {m}), attendu or args)
        invalides = [
            ('executer', {}), ('ajouter', {}), ('ajouter', {'html': '<script>x</script>'}),
            ('ajouter', {'html': '<p>a</p>', 'position': 'milieu'}), ('ajouter', {'html': '<p>a</p>', 'en_plus': 1}),
            ('ajouter', {'html': '<img src="media:11111111-2222-3333-4444-555555555555">'}),
            ('remplacer', {'cible': 'a b', 'html': '<p>x</p>'}), ('modifier_texte', {'cible': 't', 'texte': 3}),
            ('modifier_style', {'cible': 't', 'styles': {'width': 'expression(alert(1))'}}),
            ('modifier_style', {'cible': 't', 'styles': {'background': 'url(javascript:x)'}}),
            ('modifier_style', {'cible': 't', 'styles': {}}),
            ('modifier_style', {'cible': 't', 'styles': {'color': 'red'}, 'ecran': 'montre'}),
            ('modifier_attributs', {'cible': 't', 'attributs': {'onclick': 'x()'}}),
            ('modifier_attributs', {'cible': 't', 'attributs': {'href': 'javascript:x'}}),
            ('modifier_attributs', {'cible': 't', 'attributs': {'src': 'data:image/png;base64,AA'}}),
            ('modifier_attributs', {'cible': 't', 'attributs': {'target': 'evil'}}),
            ('modifier_attributs', {'cible': 't', 'attributs': {'src': 'media:11111111-2222-3333-4444-555555555555'}}),
            ('deplacer', {'cible': 'a', 'vers': 'a', 'position': 'fin'}), ('supprimer', {}),
            ('inserer_media', {'media_id': '11111111-2222-3333-4444-555555555555'}),
            ('page', {'action': 'supprimer', 'chemin': 'a.html'}), ('page', {'action': 'creer', 'chemin': '../a.html'}),
            ('meta', {}), ('meta', {'langue': 'x' * 11}), ('supprimer', 'pas un objet'),
        ]
        for nom, args in invalides:
            with self.subTest(f'{nom} {args}'):
                self.assertIsNone(pa.verifier_action(nom, args, {m}))


class AssistantTests(SitesTestCase):
    def setUp(self):
        super().setUp()
        self.site = self.creer_site()
        self.url = f'/api/sites/{self.site.id}/assistant/'

    def appeler(self, data, rep=None, **kw):
        with mock.patch.object(lab_ai, 'chat', return_value=rep or reponse('Voilà.'), **kw) as chat:
            r = self.pro().post(self.url, data, format='json')
        return r, chat

    def test_reponse_et_appel_au_modele(self):
        m = self.media(self.site)
        msgs = [{'role': 'user', 'content': 'Ajoute un titre'},
                {'role': 'assistant', 'content': None,
                 'tool_calls': [{'id': 'c0', 'name': 'ajouter', 'arguments': {'html': '<h2>x</h2>'}}]},
                {'role': 'tool', 'tool_call_id': 'c0', 'content': json.dumps({'ok': True, 'id': 'i9'})}]
        r, chat = self.appeler(corps(msgs, selection='t', medias=[{'id': str(m.id), 'nom': 'photo.png',
                                                                   'mime': 'image/png'}]),
                               reponse('Ajouté.', [('inserer_media', {'media_id': str(m.id)})]))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data, {'content': 'Ajouté.', 'finish_reason': 'tool_calls', 'tool_calls': [
            {'id': 'c0', 'name': 'inserer_media', 'arguments': {'media_id': str(m.id), 'cible': None,
                                                                 'position': 'fin'}}]})
        envoyes = chat.call_args.args[0]
        self.assertEqual(envoyes[0], {'role': 'system', 'content': pa.INVITE})
        self.assertIn('<h1 id="t">Salut</h1>', envoyes[1]['content'])
        self.assertIn(f'{m.id} : photo.png (image/png)', envoyes[1]['content'])
        self.assertIn('Composant sélectionné : t', envoyes[1]['content'])
        self.assertEqual(envoyes[3]['tool_calls'], [{'id': 'c0', 'type': 'function', 'function': {
            'name': 'ajouter', 'arguments': '{"html": "<h2>x</h2>"}'}}])
        self.assertEqual(envoyes[4], {'role': 'tool', 'tool_call_id': 'c0', 'content': '{"ok": true, "id": "i9"}'})
        self.assertEqual(chat.call_args.kwargs['tools'], pa.OUTILS)
        self.assertTrue(chat.call_args.kwargs['user_token'].startswith('ey'))   # jeton Keycloak de la requête

    def test_action_invalide_retiree_et_signalee(self):
        r, _ = self.appeler(corps(), reponse('Je fais ça.', [('executer_js', {'code': 'x'}),
                                                              ('supprimer', {'cible': 't'}),
                                                              ('ajouter', {'html': '<script>x</script>'})]))
        self.assertEqual([a['name'] for a in r.data['tool_calls']], ['supprimer'])
        self.assertEqual(r.data['content'],
                         'Je fais ça.\n\n(2 actions proposées étaient invalides et ont été ignorées : ajouter, executer_js.)')
        r, _ = self.appeler(corps(), reponse(None, [('supprimer', {})]))
        self.assertEqual((r.data['content'], r.data['tool_calls'], r.data['finish_reason']),
                         ('(Une action proposée était invalide et a été ignorée : supprimer.)', [], 'stop'))

    def test_requetes_invalides(self):
        trop = [{'role': 'user', 'content': 'x'}] * 41
        cas = [
            {}, {'messages': [], 'contexte': corps()['contexte']}, corps(trop),
            corps([{'role': 'user', 'content': 'x' * 60_001}]), corps([{'role': 'system', 'content': 'x'}]),
            corps([{'role': 'tool', 'content': 'x'}]), corps([{'role': 'user', 'content': 3}]),
            corps([{'role': 'user', 'content': 'a', 'tool_calls': []}]),
            corps([{'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'a', 'name': 'x'}]}]),
            corps(html='x' * 30_001), corps(page=None), corps(selection=3),
            corps(medias=[{'id': 'a', 'nom': 'b', 'mime': 'c'}] * 101), corps(medias=[{'id': 'a'}]),
            {'messages': [{'role': 'user', 'content': 'x'}]},
        ]
        for data in cas:
            with self.subTest(str(data)[:80]):
                r, chat = self.appeler(data)
                self.assertEqual((r.status_code, r.data['code']), (400, 'requete_invalide'))
                self.assertTrue(r.data['detail'])
                chat.assert_not_called()
        r, chat = self.appeler(corps([{'role': 'user', 'content': 'x'}] * 40))
        self.assertEqual(r.status_code, 200)

    def test_erreurs_d_ia_uniformes(self):
        for code, state, statut in (('not_ready', None, 409), ('not_ready', 'building', 409), ('budget', None, 409),
                                    ('not_allowed', None, 403), ('warming', None, 503), ('timeout', None, 504),
                                    ('unavailable', None, 502), ('bad_response', None, 502)):
            with self.subTest(f'{code} {state}'):
                exc = lab_ai.LabAIError(code, state)
                r, _ = self.appeler(corps(), side_effect=exc)
                self.assertEqual(r.status_code, statut)
                self.assertEqual(r.data, exc.as_dict())
                self.assertTrue(r.data['code'].startswith('ai_'))

    @override_settings(LAB_AI_APP='pro-domicile', LAB_AI_OAUTH_HUB_URL='http://faux-hub:8000')
    def test_de_bout_en_bout_avec_faux_hub_et_faux_modal(self):
        """Le vrai `lab_ai.chat` : clé demandée à oauth-hub avec le jeton de la requête, puis Modal."""
        vus = []

        class R:
            def __init__(self, status, corps):
                self.status_code, self._c = status, corps

            def json(self):
                return self._c

        def post(url, **kw):
            vus.append((url, kw.get('headers', {}), kw.get('allow_redirects')))
            if url == 'http://faux-hub:8000/api/ai/pro-domicile/key':
                return R(200, {'key_id': 'wk-ID', 'key_secret': 'ws-SECRET',
                               'endpoints': {'chat': 'https://faux--lab-pro-domicile-chat.modal.run'}})
            self.assertEqual(url, 'https://faux--lab-pro-domicile-chat.modal.run/v1/chat/completions')
            self.assertEqual([t['function']['name'] for t in kw['json']['tools']], NOMS)
            return R(200, {'choices': [{'finish_reason': 'tool_calls', 'message': {'content': None, 'tool_calls': [
                {'id': 'x1', 'type': 'function', 'function': {'name': 'supprimer', 'arguments': '{"cible": "t"}'}}]}}]})
        with mock.patch.object(lab_ai.requests, 'post', side_effect=post):
            r = self.pro().post(self.url, corps(), format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data['tool_calls'], [{'id': 'x1', 'name': 'supprimer', 'arguments': {'cible': 't'}}])
        self.assertTrue(vus[0][1]['Authorization'].startswith('Bearer ey'))
        self.assertTrue(all(a is False for _, _, a in vus))
        self.assertNotIn('ws-SECRET', r.content.decode())

    @override_settings(LAB_AI_APP='pro-domicile', LAB_AI_OAUTH_HUB_URL='http://faux-hub:8000')
    def test_ia_pas_activee_par_le_vrai_client(self):
        class R:
            status_code = 409

            def json(self):
                return {'code': 'not_ready', 'state': 'building'}
        with mock.patch.object(lab_ai.requests, 'post', return_value=R()):
            r = self.pro().post(self.url, corps(), format='json')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data['code'], 'ai_not_ready')
        self.assertEqual((r.data['state'], r.data['manage_url']), ('building', '/oauth-hub/ai?app=pro-domicile'))


class AiStatusTests(SitesTestCase):
    @override_settings(LAB_AI_APP='pro-domicile', LAB_AI_OAUTH_HUB_URL='http://faux-hub:8000')
    def test_route_ai_status(self):
        class R:
            status_code = 409

            def json(self):
                return {'code': 'budget_reached'}
        with mock.patch.object(lab_ai.requests, 'post', return_value=R()):
            r = self.pro().get('/api/ai-status/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data['ready'], r.data['code'], r.data['manage_url']), (False, 'budget', '/oauth-hub/keys'))
        self.assertEqual(r['Cache-Control'], 'no-store')

    def test_lab_ai_json_et_reglages(self):
        from pathlib import Path

        from django.conf import settings
        d = json.loads((Path(settings.BASE_DIR) / 'lab-ai.json').read_text(encoding='utf-8'))
        self.assertEqual(d, {'version': 1, 'provider': 'modal', 'title': 'Pro à domicile',
                             'services': [{'name': 'chat', 'kind': 'chat', 'model': 'qwen2.5-coder-7b-instruct'}]})
        self.assertEqual((settings.LAB_AI_WAIT_S, settings.LAB_AI_TIMEOUT_S), (55, 55))
        self.assertTrue(settings.LAB_AI_SERVICE_CLIENT_ID)
        self.assertTrue(settings.OAUTH_HUB_SLUG_GITHUB)
