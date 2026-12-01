from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import TestCase

from .authentication import issue_token
from push_notifications.models import DispositivoPush
from .models import Usuario, UsuarioRol
from .tests import ApiTests


class NotificacionesApiTests(TestCase):
    setUpTestData = classmethod(ApiTests.setUpTestData.__func__)
    setUp = ApiTests.setUp
    post = ApiTests.post
    add = ApiTests.add
    order = ApiTests.order

    def auth(self, usuario):
        self.client.credentials(
            HTTP_AUTHORIZATION='Bearer ' + issue_token(usuario)
        )

    def test_registra_reasigna_y_elimina_un_dispositivo(self):
        url = '/api/notificaciones/dispositivo/'
        token = 'token-firebase-de-prueba-' + ('x' * 30)
        respuesta = self.post(url, {'token': token})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(
            DispositivoPush.objects.get(token=token).usuario_id, self.user.pk
        )

        otra = Usuario.objects.create(
            nombres='Otra', celular='900000088', password_hash=make_password('x')
        )
        UsuarioRol.objects.create(usuario_id=otra.pk, rol_codigo='comprador')
        self.auth(otra)
        self.assertEqual(self.post(url, {'token': token}).status_code, 200)
        self.assertEqual(
            DispositivoPush.objects.get(token=token).usuario_id, otra.pk
        )
        self.assertEqual(
            self.client.delete(url, {'token': token}, format='json').status_code,
            204,
        )
        self.assertFalse(DispositivoPush.objects.filter(token=token).exists())

    def test_pedido_nuevo_programa_aviso_con_sonido_al_vendedor(self):
        with patch('mvp_back.services.notificar_usuarios') as enviar:
            with self.captureOnCommitCallbacks(execute=True):
                pedido_id = self.order()
        enviar.assert_called_once()
        args, kwargs = enviar.call_args
        self.assertIn(self.seller.pk, args[0])
        self.assertEqual(args[3], 'pedido_nuevo')
        self.assertEqual(kwargs['pedido_id'], pedido_id)
        self.assertTrue(kwargs['sonido'])
