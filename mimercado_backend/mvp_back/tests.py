from decimal import Decimal
from io import StringIO
from unittest.mock import patch
from django.test import TestCase, SimpleTestCase, override_settings
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.contrib.auth.hashers import make_password,check_password
from django.utils import timezone
from rest_framework.test import APIClient
from .models import (Usuario,UsuarioRol,Rol,Mercado,Categoria,Puesto,Producto,UnidadMedida,
    Pedido,PedidoPuesto,PedidoDetalle,Carrito,CarritoItem,Cotizacion,Pago,Direccion)
from .authentication import issue_token
from .money import line_total,cents
from .payments import RejectedPayment,UncertainPayment,provider_charge
from .dni import firmar_consulta,consultar_dni,DniNoEncontrado

class MoneyTests(SimpleTestCase):
    def test_exact_decimal_and_half_up(self):
        self.assertEqual(cents(line_total(Decimal('1.125'),Decimal('4.00'))),450)
        self.assertEqual(cents(Decimal('1.005')),101)
        self.assertEqual(line_total('0.1','0.2'),Decimal('0.02'))

class DniServiceTests(SimpleTestCase):
    @override_settings(JSONPE_KEY='token-de-prueba')
    @patch('mvp_back.dni.requests.post')
    def test_jsonpe_contract_and_name_normalization(self,post):
        response=type('R',(),{'status_code':200,'json':lambda self:{'success':True,'data':{
            'nombres':'MARIA ESPERANZA','apellido_paterno':'DEL PILAR','apellido_materno':'LÓPEZ'}}})()
        post.return_value=response
        datos=consultar_dni('12345678')
        self.assertEqual(datos['nombres'],'Maria Esperanza')
        self.assertEqual(datos['apellido_paterno'],'Del Pilar')
        self.assertEqual(datos['apellido_materno'],'López')
        self.assertEqual(post.call_args.kwargs['json'],{'dni':'12345678'})
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'],'Bearer token-de-prueba')

    @override_settings(JSONPE_KEY='token-de-prueba')
    @patch('mvp_back.dni.requests.post')
    def test_jsonpe_404_is_not_found(self,post):
        post.return_value=type('R',(),{'status_code':404})()
        with self.assertRaises(DniNoEncontrado):
            consultar_dni('00000000')

class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for code in ['comprador','vendedor','repartidor']:
            Rol.objects.create(codigo=code,nombre=code)
        UnidadMedida.objects.create(codigo='kg',nombre='Kilogramo',permite_fraccion=True)
        UnidadMedida.objects.create(codigo='unidad',nombre='Unidad',permite_fraccion=False)
        cls.cat=Categoria.objects.create(nombre='Verduras y frutas')
        cls.market=Mercado.objects.create(nombre='Mercado1',direccion='D1')
        other=Mercado.objects.create(nombre='Mercado2',direccion='D2')
        cls.seller=Usuario.objects.create(nombres='Rosa',celular='900000011',password_hash=make_password('password'))
        UsuarioRol.objects.create(usuario_id=cls.seller.pk,rol_codigo='vendedor')
        cls.stall=Puesto.objects.create(mercado_id=cls.market.pk,vendedor_id=cls.seller.pk,categoria_id=cls.cat.pk,nombre='Rosa',abierto=True)
        cls.stall2=Puesto.objects.create(mercado_id=cls.market.pk,vendedor_id=cls.seller.pk,categoria_id=cls.cat.pk,nombre='Julio',abierto=True)
        p3=Puesto.objects.create(mercado_id=other.pk,vendedor_id=cls.seller.pk,categoria_id=cls.cat.pk,nombre='Otro',abierto=True)
        cls.p1=Producto.objects.create(puesto_id=cls.stall.pk,nombre='Tomate',unidad_codigo='kg',precio_unitario=Decimal('4.00'),stock=Decimal('10'))
        cls.p2=Producto.objects.create(puesto_id=cls.stall2.pk,nombre='Pollo',unidad_codigo='kg',precio_unitario=Decimal('10.00'))
        cls.p3=Producto.objects.create(puesto_id=p3.pk,nombre='Otro',unidad_codigo='kg',precio_unitario=Decimal('1.00'))
        cls.user=Usuario.objects.create(nombres='María',celular='900000001',correo='maria@example.test',password_hash=make_password('CompraSegura!42'))
        UsuarioRol.objects.create(usuario_id=cls.user.pk,rol_codigo='comprador')
        cls.address=Direccion.objects.create(comprador_id=cls.user.pk,direccion='Casa1',principal=True)

    def setUp(self):
        self.client=APIClient()
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.user))

    def post(self,url,data):return self.client.post(url,data,format='json')
    def registro(self,celular='900000002',rol='comprador',dni='12345678'):
        identidad={'dni':dni,'nombres':'Nuevo','apellido_paterno':'Usuario','apellido_materno':'Prueba'}
        return {'dni':dni,'dni_token':firmar_consulta(identidad),'celular':celular,
                'password':'ClaveFuerte!42','rol':rol}
    def add(self,product=None,quantity='1.000'):
        return self.post('/api/carrito/items/',{'producto_id':(product or self.p1).pk,'cantidad':quantity})
    def order(self):
        self.add()
        self.add(self.p2,'1.500')
        response=self.post('/api/pedidos/',{'direccion_id':self.address.pk,'metodo_pago':'yape'})
        self.assertEqual(response.status_code,201,response.data)
        return response.data['id']
    def quoted_order(self):
        order=self.order()
        call_command('cotizar_demo',pedido=order,envio_centavos=500,stdout=StringIO())
        quote=Cotizacion.objects.get(pedido_id=order)
        r=self.post(f'/api/pedidos/{order}/cotizaciones/{quote.pk}/aceptar/',{})
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['total_centavos'],2400)
        return order
    def pay(self,order,key='intento_001',code='123456'):
        return self.post('/api/pagos/yape/',{'pedido_id':order,'celular':'900000001','codigo':code,'idempotencia':key})

    def test_registration_hash_role_no_privilege_escalation(self):
        data=self.registro()
        data['celular']='+51 900 000 002'
        r=self.post('/api/auth/registro/',data)
        self.assertEqual(r.status_code,201,r.data)
        u=Usuario.objects.get(celular='900000002')
        self.assertEqual((u.nombres,u.apellido_paterno,u.apellido_materno),('Nuevo','Usuario','Prueba'))
        self.assertNotEqual(u.password_hash,'ClaveFuerte!42')
        self.assertTrue(check_password('ClaveFuerte!42',u.password_hash))
        self.assertEqual(list(UsuarioRol.objects.filter(usuario_id=u.pk).values_list('rol_codigo',flat=True)),['comprador'])

    def test_registration_supports_all_three_roles(self):
        for index,rol in enumerate(['comprador','vendedor','repartidor'],start=2):
            celular=f'90000010{index}'
            r=self.post('/api/auth/registro/',self.registro(celular=celular,rol=rol,dni=f'1234567{index}'))
            self.assertEqual(r.status_code,201,r.data)
            self.assertEqual(r.data['rol_activo'],rol)
            self.assertTrue(UsuarioRol.objects.filter(usuario_id=r.data['usuario']['id'],rol_codigo=rol).exists())

    def test_markets_endpoint_returns_only_active_markets_with_location(self):
        self.market.distrito='Surquillo'
        self.market.provincia='Lima'
        self.market.departamento='Lima'
        self.market.latitud=Decimal('-12.113000')
        self.market.longitud=Decimal('-77.020000')
        self.market.save()
        Mercado.objects.create(nombre='Mercado suspendido',direccion='D3',estado='suspendido')

        response=self.client.get('/api/mercados/')

        self.assertEqual(response.status_code,200,response.data)
        self.assertNotIn('Mercado suspendido',[row['nombre'] for row in response.data])
        row=next(row for row in response.data if row['id']==self.market.pk)
        self.assertEqual(row['distrito'],'Surquillo')
        self.assertEqual(Decimal(str(row['latitud'])),Decimal('-12.113000'))
        self.assertEqual(Decimal(str(row['longitud'])),Decimal('-77.020000'))

    def test_seller_home_uses_authenticated_seller_and_real_stall(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))

        response=self.client.get('/api/vendedor/inicio/')

        self.assertEqual(response.status_code,200,response.data)
        self.assertTrue(response.data['tiene_puesto'])
        self.assertEqual(response.data['puesto']['id'],self.stall.pk)
        self.assertEqual(response.data['puesto']['mercado']['nombre'],'Mercado1')
        self.assertEqual(response.data['pedidos_activos'],[])

        response=self.client.patch('/api/vendedor/inicio/',{'abierto':False},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.stall.refresh_from_db()
        self.assertFalse(self.stall.abierto)

    def test_seller_home_reports_when_seller_has_no_stall(self):
        seller=Usuario.objects.create(nombres='Elena',celular='900000099',password_hash='x')
        UsuarioRol.objects.create(usuario_id=seller.pk,rol_codigo='vendedor')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(seller))

        response=self.client.get('/api/vendedor/inicio/')

        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data,{'tiene_puesto':False})

    def test_seller_can_create_and_edit_own_stall(self):
        seller=Usuario.objects.create(nombres='Elena',celular='900000098',password_hash=make_password('Clave1234'))
        UsuarioRol.objects.create(usuario_id=seller.pk,rol_codigo='vendedor')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(seller))
        data={'mercado_id':self.market.pk,'categoria_id':self.cat.pk,
              'nombre':'Frutas Elena','numero':'A-12','referencia':'Pasillo 2, junto a la entrada'}

        response=self.post('/api/vendedor/puesto/',data)

        self.assertEqual(response.status_code,201,response.data)
        self.assertEqual(response.data['mercado']['direccion'],'D1')
        self.assertEqual(response.data['referencia'],'Pasillo 2, junto a la entrada')
        data['nombre']='Frutas y verduras Elena'
        response=self.client.patch('/api/vendedor/puesto/',data,format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['nombre'],'Frutas y verduras Elena')
        self.assertEqual(Puesto.objects.get(vendedor_id=seller.pk).descripcion,
                         'Pasillo 2, junto a la entrada')

    def test_profile_requires_password_to_change_phone(self):
        response=self.client.patch('/api/auth/me/',{
            'celular':'900000077','correo':'nuevo@example.test'},format='json')
        self.assertEqual(response.status_code,400,response.data)

        response=self.client.patch('/api/auth/me/',{
            'celular':'900000077','correo':'nuevo@example.test',
            'password_actual':'CompraSegura!42','sonido':False},format='json')

        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['celular'],'900000077')
        self.assertFalse(response.data['sonido'])

    @patch('mvp_back.views.consultar_dni')
    def test_dni_lookup_returns_names_and_signed_registration_token(self,consulta):
        consulta.return_value={'dni':'12345678','nombres':'María Elena',
            'apellido_paterno':'Del Pilar','apellido_materno':'López'}
        r=self.post('/api/auth/dni/',{'dni':'12345678'})
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['nombres'],'María Elena')
        self.assertIn('registro_token',r.data)
        data=self.registro()
        data['dni_token']=r.data['registro_token']
        creado=self.post('/api/auth/registro/',data)
        self.assertEqual(creado.status_code,201,creado.data)
        self.assertEqual(creado.data['usuario']['apellido_paterno'],'Del Pilar')

    def test_registration_rejects_tampered_dni_token(self):
        data=self.registro()
        data['dni_token']+='alterado'
        self.assertEqual(self.post('/api/auth/registro/',data).status_code,400)

    def test_login_and_wrong_password(self):
        r=self.post('/api/auth/login/',{'celular':'900000001','password':'CompraSegura!42'})
        self.assertEqual(r.status_code,200)
        self.assertIn('token',r.data)
        self.assertEqual(r.data['rol_activo'],'comprador')
        self.assertEqual(self.post('/api/auth/login/',{'celular':'900000001','password':'incorrecta'}).status_code,401)

    def test_login_validates_selected_role(self):
        r=self.post('/api/auth/login/',{
            'celular':'900000011','password':'password','rol':'vendedor'})
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(r.data['rol_activo'],'vendedor')
        self.assertIn('vendedor',r.data['usuario']['roles'])
        self.assertEqual(r.data['usuario']['puesto_id'],self.stall.pk)
        self.assertEqual(r.data['usuario']['mercado_id'],self.market.pk)

        r=self.post('/api/auth/login/',{
            'celular':'900000001','password':'CompraSegura!42','rol':'repartidor'})
        self.assertEqual(r.status_code,403,r.data)
        self.assertNotIn('token',r.data)

        # "administrador" ya es un perfil válido, pero esta cuenta no lo tiene: sin token.
        r=self.post('/api/auth/login/',{
            'celular':'900000001','password':'CompraSegura!42','rol':'administrador'})
        self.assertEqual(r.status_code,403,r.data)
        self.assertNotIn('token',r.data)

    def test_duplicate_phone(self):
        self.assertEqual(self.post('/api/auth/registro/',self.registro(celular='900000001')).status_code,400)

    def test_invalid_phone(self):
        self.assertEqual(self.post('/api/auth/login/',{'celular':'123','password':'X'}).status_code,400)

    def test_missing_or_tampered_token(self):
        self.client.credentials()
        self.assertEqual(self.client.get('/api/carrito/').status_code,401)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer falso')
        self.assertEqual(self.client.get('/api/carrito/').status_code,401)

    def test_suspended_user_token(self):
        Usuario.objects.filter(pk=self.user.pk).update(estado='suspendido')
        self.assertEqual(self.client.get('/api/carrito/').status_code,401)

    def test_multi_stall_same_market_and_absolute_quantity(self):
        self.add(quantity='1.125')
        self.add(quantity='1.125')
        r=self.add(self.p2,'1.500')
        self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(len(r.data['puestos']),2)
        self.assertEqual(r.data['total_productos_centavos'],1950)
        self.assertEqual(CarritoItem.objects.count(),2)

    def test_reject_cross_market(self):
        self.add()
        self.assertEqual(self.add(self.p3).status_code,400)
        self.assertEqual(CarritoItem.objects.count(),1)

    def test_reject_stock_and_unit_fraction(self):
        self.assertEqual(self.add(quantity='11.000').status_code,400)
        Producto.objects.filter(pk=self.p1.pk).update(unidad_codigo='unidad')
        self.assertEqual(self.add(quantity='0.500').status_code,400)

    def test_closed_stall(self):
        Puesto.objects.filter(pk=self.stall.pk).update(abierto=False)
        self.assertEqual(self.add().status_code,400)

    def test_canasta_con_pocas_consultas(self):
        """Cada consulta es un viaje a la base en la nube: la canasta no debe crecer con los puestos."""
        def consultas(fn):
            with CaptureQueriesContext(connection) as q:
                r=fn()
            self.assertEqual(r.status_code,200,getattr(r,'data',None))
            return len(q)
        self.add();self.add(self.p2,'1.500')
        ver_con_dos=consultas(lambda:self.client.get('/api/carrito/'))
        for i in range(3):
            puesto=Puesto.objects.create(mercado_id=self.market.pk,vendedor_id=self.seller.pk,
                                         categoria_id=self.cat.pk,nombre=f'Extra{i}',abierto=True)
            self.add(Producto.objects.create(puesto_id=puesto.pk,nombre=f'X{i}',unidad_codigo='kg',
                                             precio_unitario=Decimal('2.00')))
        self.assertEqual(consultas(lambda:self.client.get('/api/carrito/')),ver_con_dos)
        self.assertLessEqual(ver_con_dos,5)
        self.assertLessEqual(consultas(lambda:self.add(self.p1,'2.000')),12)
        r=self.client.get('/api/carrito/')
        item=r.data['puestos'][0]['items'][0]['id']
        self.assertLessEqual(consultas(lambda:self.client.patch(
            f'/api/carrito/items/{item}/',{'cantidad':'3.000'},format='json')),10)
        r=self.client.get('/api/carrito/')
        self.assertEqual(r.data['puestos'][0]['items'][0]['cantidad'],'3.000')
        self.assertEqual(len(r.data['puestos']),5)
        self.assertEqual(r.data['total_productos_centavos'],1200+1500+600)

    def test_remove_final_item_allows_market_change(self):
        r=self.add();item=r.data['puestos'][0]['items'][0]['id']
        self.assertEqual(self.client.delete(f'/api/carrito/items/{item}/').status_code,200)
        self.assertEqual(self.add(self.p3).status_code,200)

    def test_cannot_modify_another_users_cart(self):
        item=self.add().data['puestos'][0]['items'][0]['id']
        user=Usuario.objects.create(nombres='Otro',celular='900000009',password_hash=make_password('x'))
        UsuarioRol.objects.create(usuario_id=user.pk,rol_codigo='comprador')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(user))
        self.assertEqual(self.client.delete(f'/api/carrito/items/{item}/').status_code,404)

    def test_checkout_snapshot_stock_and_no_repeat(self):
        order=self.order()
        self.p1.refresh_from_db();self.assertEqual(self.p1.stock,Decimal('9.000'))
        self.assertEqual(PedidoDetalle.objects.filter(pedido_puesto__pedido_id=order).count(),2)
        self.address.direccion='Cambio';self.address.save()
        self.assertEqual(Pedido.objects.get(pk=order).direccion_entrega,'Casa1')
        self.assertEqual(self.post('/api/pedidos/',{'direccion_id':self.address.pk,'metodo_pago':'yape'}).status_code,400)

    def test_price_acceptance_required(self):
        order=self.order()
        self.assertEqual(self.pay(order).status_code,400)
        self.assertEqual(Pago.objects.count(),0)

    def test_mock_payment_and_retries_do_not_charge_twice(self):
        order=self.quoted_order()
        with patch('mvp_back.payments.provider_charge',return_value='mock_test') as provider:
            first=self.pay(order)
            again=self.pay(order)
            third=self.pay(order,key='otra_clave_001')
        self.assertEqual(first.status_code,200,first.data)
        self.assertTrue(first.data['success']);self.assertTrue(first.data['simulado'])
        self.assertEqual(first.data['pago_id'],again.data['pago_id'])
        self.assertEqual(first.data['pago_id'],third.data['pago_id'])
        self.assertEqual(provider.call_count,1)
        self.assertEqual(Pago.objects.count(),1)

    def test_mock_wrong_code_is_rejected(self):
        r=self.pay(self.quoted_order(),code='000000')
        self.assertEqual(r.status_code,402,r.data)
        self.assertFalse(r.data['success'])
        self.assertEqual(Pago.objects.get().estado,'rechazado')

    def test_uncertain_charge_blocks_new_attempt(self):
        order=self.quoted_order()
        with patch('mvp_back.payments.provider_charge',side_effect=UncertainPayment('Revisar')):
            self.assertEqual(self.pay(order).status_code,502)
        with patch('mvp_back.payments.provider_charge') as provider:
            self.assertEqual(self.pay(order,key='otra_clave_001').status_code,409)
            provider.assert_not_called()
        self.assertEqual(Pago.objects.get().estado,'procesando')

    def test_invalid_otp_and_disabled_mode(self):
        order=self.quoted_order()
        self.assertEqual(self.pay(order,code='12345').status_code,400)
        with override_settings(PAYMENT_MODE='disabled'):
            self.assertEqual(self.pay(order).status_code,400)

    def test_other_user_cannot_pay_order(self):
        order=self.quoted_order()
        user=Usuario.objects.create(nombres='Otro',celular='900000009',password_hash=make_password('x'))
        UsuarioRol.objects.create(usuario_id=user.pk,rol_codigo='comprador')
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(user))
        self.assertEqual(self.pay(order).status_code,404)

    def test_cancellation_restores_reservation_once(self):
        order=self.order()
        response=self.post(f'/api/pedidos/{order}/cancelar/',{})
        self.assertEqual(response.status_code,200,response.data)
        self.post(f'/api/pedidos/{order}/cancelar/',{})
        self.p1.refresh_from_db()
        self.assertEqual(self.p1.stock,Decimal('10'))
        self.assertEqual(Pedido.objects.get(pk=order).estado,'cancelado')

    def test_cannot_cancel_paid_order(self):
        order=self.quoted_order()
        self.assertEqual(self.pay(order).status_code,200)
        self.assertEqual(self.post(f'/api/pedidos/{order}/cancelar/',{}).status_code,400)

    def test_simulacion_no_realiza_solicitudes_externas(self):
        with patch('requests.sessions.Session.request',side_effect=AssertionError('No se permite red')):
            respuesta=self.pay(self.quoted_order())
        self.assertEqual(respuesta.status_code,200,respuesta.data)
        self.assertTrue(respuesta.data['simulado'])
        self.assertTrue(Pago.objects.get().proveedor_transaccion_id.startswith('mock_'))
        with override_settings(PAYMENT_MODE='culqi_sandbox'):
            with self.assertRaises(RejectedPayment):provider_charge('900000001','123456',2400,None)

    def preparar_pesaje(self):
        order=self.order()
        detalle=PedidoDetalle.objects.get(pedido_puesto__pedido_id=order,producto_id=self.p1.pk)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))
        r=self.client.patch(f'/api/vendedor/pedidos/{detalle.pedido_puesto_id}/accion/',{'accion':'aceptar'},format='json')
        self.assertEqual(r.status_code,200,r.data)
        r=self.client.patch(f'/api/vendedor/detalles/{detalle.pk}/',{'disponibilidad':'disponible'},format='json')
        self.assertEqual(r.status_code,200,r.data)
        return order,detalle

    def test_pesaje_guarda_precio_cantidad_y_nota(self):
        order,d=self.preparar_pesaje()
        fila={'pedido_detalle_id':d.pk,'nombre_final':'Tomate','cantidad_real':'1.250','precio_unitario':'5.00'}
        r=self.post(f'/api/vendedor/pedidos/{d.pedido_puesto_id}/cotizacion/',{'detalles':[fila],'nota':'  Tomates maduros  '})
        self.assertEqual(r.status_code,201,r.data)
        parte=d.pedido_puesto
        parte.refresh_from_db()
        self.assertEqual(parte.nota,'Tomates maduros')
        self.assertEqual(parte.estado,'pesado')
        response=self.client.get('/api/vendedor/pedidos/')
        pedido=next(p for p in response.data if p['id']==order)
        grupo=pedido['cotizacion']['puestos'][0]
        self.assertEqual(grupo['nota'],'Tomates maduros')
        self.assertEqual(Decimal(grupo['detalles'][0]['cantidad_real']),Decimal('1.250'))
        self.assertEqual(grupo['detalles'][0]['precio_unitario_centavos'],500)
        # Falta el otro puesto: no se publica una cotización incompleta.
        self.assertEqual(pedido['cotizacion']['estado'],'borrador')

    def test_pesaje_no_admite_productos_duplicados(self):
        order,d=self.preparar_pesaje()
        fila={'pedido_detalle_id':d.pk,'nombre_final':'Tomate','cantidad_real':'1.000','precio_unitario':'4.00'}
        r=self.post(f'/api/vendedor/pedidos/{d.pedido_puesto_id}/cotizacion/',{'detalles':[fila,fila],'nota':'No guardar'})
        self.assertEqual(r.status_code,400,r.data)
        self.assertFalse(Cotizacion.objects.filter(pedido_id=order).exists())
        d.pedido_puesto.refresh_from_db()
        self.assertIsNone(d.pedido_puesto.nota)

    def test_pesaje_no_admite_fracciones_de_unidades(self):
        self.p1.unidad_codigo='unidad'
        self.p1.save(update_fields=['unidad_codigo'])
        order,d=self.preparar_pesaje()
        fila={'pedido_detalle_id':d.pk,'nombre_final':'Tomate','cantidad_real':'1.500','precio_unitario':'4.00'}
        r=self.post(f'/api/vendedor/pedidos/{d.pedido_puesto_id}/cotizacion/',{'detalles':[fila]})
        self.assertEqual(r.status_code,400,r.data)
        self.assertFalse(Cotizacion.objects.filter(pedido_id=order).exists())
        fila['cantidad_real']='2.000'
        r=self.post(f'/api/vendedor/pedidos/{d.pedido_puesto_id}/cotizacion/',{'detalles':[fila]})
        self.assertEqual(r.status_code,201,r.data)

    def test_vendedor_guarda_y_recupera_preferencias_de_accesibilidad(self):
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))
        response=self.client.patch('/api/auth/me/',{'letra_grande':True,'sonido':False,'vibracion':False},format='json')
        self.assertEqual(response.status_code,200,response.data)
        self.seller.refresh_from_db()
        self.assertTrue(self.seller.letra_grande)
        self.assertFalse(self.seller.sonido)
        self.assertFalse(self.seller.vibracion)
        self.assertEqual(self.client.get('/api/auth/me/').data['letra_grande'],True)
        login=self.post('/api/auth/login/',{'celular':self.seller.celular,'password':'password','rol':'vendedor'})
        self.assertEqual(login.status_code,200,login.data)
        self.assertTrue(login.data['usuario']['letra_grande'])
        self.assertFalse(login.data['usuario']['sonido'])

    def test_puesto_muestra_horarios_y_billetera_reales(self):
        from .models import HorarioPuesto
        HorarioPuesto.objects.create(puesto=self.stall,dia_semana=1,apertura='06:00',cierre='14:00')
        self.stall.contacto_billetera='900000011'
        self.stall.save(update_fields=['contacto_billetera'])
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))
        response=self.client.get('/api/vendedor/puesto/')
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(response.data['puesto']['contacto_billetera'],'900000011')
        self.assertEqual(response.data['puesto']['horarios'],[{'dia':1,'apertura':'06:00','cierre':'14:00'}])

    def test_vendedor_entrega_bolsa_sin_marcar_entrega_al_cliente(self):
        order=self.quoted_order()
        self.assertEqual(self.pay(order).status_code,200)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))
        sin_repartidor=self.client.get('/api/vendedor/pedidos/')
        self.assertEqual(sin_repartidor.status_code,200,sin_repartidor.data)
        self.assertIsNone(next(p for p in sin_repartidor.data if p['id']==order)['logistica'])
        detalle=PedidoDetalle.objects.get(pedido_puesto__pedido_id=order,producto_id=self.p1.pk)
        parte=detalle.pedido_puesto
        url=f'/api/vendedor/pedidos/{parte.pk}/accion/'
        self.assertEqual(self.client.patch(url,{'accion':'entregar'},format='json').status_code,400)
        self.assertEqual(self.client.patch(url,{'accion':'listo'},format='json').status_code,200)
        PedidoPuesto.objects.filter(pedido_id=order).exclude(pk=parte.pk).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        from .models import RepartidorMercado
        from .operaciones import aceptar_reparto
        driver=Usuario.objects.create(nombres='Repartidor',celular='900000088',password_hash='x')
        UsuarioRol.objects.create(usuario_id=driver.pk,rol_codigo='repartidor')
        RepartidorMercado.objects.create(repartidor=driver,mercado=self.market,movilidad='a_pie',autorizado=True,disponible=True)
        aceptar_reparto(driver,order)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(self.seller))
        con_repartidor=self.client.get('/api/vendedor/pedidos/')
        payload=next(p for p in con_repartidor.data if p['id']==order)
        self.assertEqual(payload['logistica']['repartidor']['nombre'],'Repartidor')
        self.assertEqual(payload['logistica']['turno_pedido_puesto_id'],parte.pk)
        self.assertEqual(payload['logistica']['turno_orden'],1)
        self.assertIn(parte.pk,payload['logistica']['puestos_habilitados_recojo'])
        self.assertEqual(self.client.patch(url,{'accion':'entregar'},format='json').status_code,200)
        parte.refresh_from_db()
        self.assertEqual(parte.estado,'recogido')
        self.assertNotEqual(Pedido.objects.get(pk=order).estado,'entregado')
        repetida=self.client.patch(url,{'accion':'entregar'},format='json')
        self.assertEqual(repetida.status_code,200,repetida.data)
        self.assertTrue(repetida.data['ya_registrado'])
