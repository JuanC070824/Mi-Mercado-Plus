from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import TestCase

from .authentication import issue_token
from push_notifications.models import DispositivoPush
from .models import Usuario, UsuarioRol
from .notificaciones import _enviar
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

    def test_envio_registra_conteos_sin_exponer_tokens_y_desactiva_invalidos(self):
        class UnregisteredError(Exception):
            pass

        valido = 'fid-valido-de-prueba-' + ('v' * 30)
        vencido = 'fid-vencido-de-prueba-' + ('x' * 30)
        DispositivoPush.objects.bulk_create([
            DispositivoPush(usuario_id=self.seller.pk, token=valido),
            DispositivoPush(usuario_id=self.seller.pk, token=vencido),
        ])
        def enviar(mensaje, app=None):
            return SimpleNamespace(responses=[
                SimpleNamespace(
                    success=token == valido,
                    exception=None if token == valido else UnregisteredError(),
                )
                for token in mensaje.tokens
            ])

        with patch('mvp_back.notificaciones._app_firebase', return_value=object()):
            with patch(
                'firebase_admin.messaging.send_each_for_multicast',
                side_effect=enviar,
            ):
                with self.assertLogs('mvp_back.notificaciones', level='INFO') as logs:
                    _enviar(
                        [self.seller.pk], 'Nuevo pedido', 'Revisa el pedido',
                        'pedido_nuevo', pedido_id=123, sonido=True,
                    )

        salida = '\n'.join(logs.output)
        self.assertIn('dispositivos=2', salida)
        self.assertIn('exitosos=1', salida)
        self.assertIn('fallidos=1', salida)
        self.assertIn('desactivados=1', salida)
        self.assertIn('UnregisteredError:1', salida)
        self.assertNotIn(valido, salida)
        self.assertNotIn(vencido, salida)
        self.assertTrue(DispositivoPush.objects.get(token=valido).activo)
        self.assertFalse(DispositivoPush.objects.get(token=vencido).activo)

    def test_envio_separa_canal_con_sonido_y_canal_silencioso(self):
        Usuario.objects.filter(pk=self.seller.pk).update(sonido=True)
        Usuario.objects.filter(pk=self.user.pk).update(sonido=False)
        DispositivoPush.objects.bulk_create([
            DispositivoPush(
                usuario_id=self.seller.pk,
                token='fid-audible-de-prueba-' + ('a' * 30),
            ),
            DispositivoPush(
                usuario_id=self.user.pk,
                token='fid-silencioso-de-prueba-' + ('s' * 30),
            ),
        ])
        mensajes = []

        def enviar(mensaje, app=None):
            mensajes.append(mensaje)
            return SimpleNamespace(responses=[
                SimpleNamespace(success=True, exception=None)
                for _ in mensaje.tokens
            ])

        with patch('mvp_back.notificaciones._app_firebase', return_value=object()):
            with patch(
                'firebase_admin.messaging.send_each_for_multicast',
                side_effect=enviar,
            ):
                _enviar(
                    [self.seller.pk, self.user.pk], 'Aviso', 'Detalle',
                    'prueba_canales', sonido=True,
                )

        canales = {
            mensaje.android.notification.channel_id:
                mensaje.android.notification.sound
            for mensaje in mensajes
        }
        self.assertEqual(canales['mimercado_urgentes_v1'], 'default')
        self.assertIsNone(canales['mimercado_silenciosas_v1'])
