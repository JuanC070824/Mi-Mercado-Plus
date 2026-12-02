from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.utils import timezone

from .authentication import issue_token
from .models import (HistorialEstado, Mensaje, Pedido, PedidoPuesto,
                     RepartidorMercado, Usuario, UsuarioRol)
from .operaciones import aceptar_reparto
from .tests import ApiTests


class ChatApiTests(TestCase):
    setUpTestData = classmethod(ApiTests.setUpTestData.__func__)
    setUp = ApiTests.setUp
    post = ApiTests.post
    add = ApiTests.add
    order = ApiTests.order
    quoted_order = ApiTests.quoted_order
    pay = ApiTests.pay

    def auth(self, usuario):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + issue_token(usuario))

    def test_comprador_y_vendedor_solo_ven_su_conversacion(self):
        order = self.order()
        url = f'/api/pedidos/{order}/chat/'
        data = self.client.get(url).data
        self.assertTrue(data['activo'])
        self.assertEqual(len(data['conversaciones']), 1)
        self.assertEqual(data['conversaciones'][0]['tipo'], 'vendedor')
        self.assertTrue(data['conversaciones'][0]['predefinidos'])

        r = self.post(url, {
            'destinatario_id': self.seller.pk,
            'texto': '¿Tienen todos los productos?',
        })
        self.assertEqual(r.status_code, 201, r.data)
        self.auth(self.seller)
        recibido = self.client.get(url).data['conversaciones'][0]['mensajes'][0]
        self.assertFalse(recibido['propio'])
        self.assertEqual(recibido['texto'], '¿Tienen todos los productos?')

        ajeno = Usuario.objects.create(
            nombres='Ajeno', celular='900000099', password_hash=make_password('x'))
        UsuarioRol.objects.create(usuario_id=ajeno.pk, rol_codigo='comprador')
        self.auth(ajeno)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_repartidor_aparece_solo_despues_de_aceptar(self):
        order = self.quoted_order()
        self.assertEqual(self.pay(order).status_code, 200)
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        repartidor = Usuario.objects.create(
            nombres='Ernesto', celular='900000090', password_hash=make_password('x'))
        UsuarioRol.objects.create(usuario_id=repartidor.pk, rol_codigo='repartidor')
        RepartidorMercado.objects.create(
            repartidor=repartidor, mercado=self.market, movilidad='bicicleta',
            autorizado=True, disponible=True)
        aceptar_reparto(repartidor, order)

        self.auth(self.user)
        conversaciones = self.client.get(f'/api/pedidos/{order}/chat/').data['conversaciones']
        self.assertIn('repartidor', [c['tipo'] for c in conversaciones])
        self.auth(repartidor)
        r = self.post(f'/api/pedidos/{order}/chat/', {
            'destinatario_id': self.user.pk,
            'texto': 'Ya voy en camino a tu dirección.',
        })
        self.assertEqual(r.status_code, 201, r.data)

    def test_chat_notifica_con_texto_y_sonido(self):
        order = self.order()
        texto = '¿Puedes agregar una bolsa, por favor?'
        with patch('mvp_back.chat_views.notificar_usuarios') as notificar:
            with self.captureOnCommitCallbacks(execute=True):
                respuesta = self.post(f'/api/pedidos/{order}/chat/', {
                    'destinatario_id': self.seller.pk,
                    'texto': texto,
                })

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        notificar.assert_called_once()
        args, kwargs = notificar.call_args
        self.assertEqual(args[0], [self.seller.pk])
        self.assertEqual(args[2], texto)
        self.assertEqual(args[3], 'mensaje_chat')
        self.assertTrue(kwargs['sonido'])

    def test_chat_cierra_y_se_elimina_despues_de_24_horas(self):
        order = self.order()
        url = f'/api/pedidos/{order}/chat/'
        self.post(url, {'destinatario_id': self.seller.pk, 'texto': 'Gracias.'})
        Pedido.objects.filter(pk=order).update(estado='cancelado')
        cierre = HistorialEstado.objects.create(
            pedido_id=order, estado='cancelado', actor=self.user)

        self.assertFalse(self.client.get(url).data['activo'])
        self.assertEqual(self.post(url, {
            'destinatario_id': self.seller.pk, 'texto': 'Otro',
        }).status_code, 400)
        HistorialEstado.objects.filter(pk=cierre.pk).update(
            creado_en=timezone.now() - timedelta(hours=25))
        respuesta = self.client.get(url)
        self.assertTrue(respuesta.data['vencido'])
        self.assertFalse(Mensaje.objects.filter(pedido_id=order).exists())
