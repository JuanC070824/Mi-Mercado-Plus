from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from io import StringIO
from .tests import ApiTests
from .authentication import issue_token
from .models import (Usuario,UsuarioRol,RepartidorMercado,Entrega,EntregaParada,Pedido,PedidoPuesto,Pago,Mensaje,Mercado,PedidoDetalle,Cotizacion,Puesto)
from . import operaciones as op

class RepartoApiTests(TestCase):
    setUpTestData=classmethod(ApiTests.setUpTestData.__func__)
    setUp=ApiTests.setUp
    post=ApiTests.post
    add=ApiTests.add
    order=ApiTests.order
    quoted_order=ApiTests.quoted_order
    pay=ApiTests.pay
    def driver(self,celular='900000090',mercado=None,autorizado=True):
        u=Usuario.objects.create(nombres='Repartidor',celular=celular,password_hash=make_password('ClaveSegura!42'))
        UsuarioRol.objects.create(usuario_id=u.pk,rol_codigo='repartidor')
        rm=RepartidorMercado.objects.create(repartidor=u,mercado=mercado or self.market,movilidad='a_pie',autorizado=autorizado,disponible=autorizado)
        return u,rm
    def auth(self,u):self.client.credentials(HTTP_AUTHORIZATION='Bearer '+issue_token(u))
    def preparado(self,efectivo=False):
        order=self.quoted_order()
        if efectivo: Pedido.objects.filter(pk=order).update(metodo_pago='efectivo')
        else:self.assertEqual(self.pay(order,key=f'intento_{order}').status_code,200)
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        return order
    def aceptar(self,u,order):
        self.auth(u);r=self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{})
        self.assertEqual(r.status_code,200,r.data)
        return Entrega.objects.get(pedido_id=order)
    def accion(self,order,accion,parte=None):return self.post(f'/api/repartidor/pedidos/{order}/accion/',{'accion':accion,'pedido_puesto_id':parte})
    def recoger_todo(self,order):
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        for parte in PedidoPuesto.objects.filter(pedido_id=order).order_by('id'):
            self.assertEqual(self.accion(order,'recoger',parte.pk).status_code,200)
        self.assertEqual(self.accion(order,'salir').status_code,200)
    def test_saldos_y_avisos_con_pago_sin_duplicar(self):
        order = self.quoted_order()
        self.auth(self.seller)
        inicio = self.client.get('/api/vendedor/inicio/').data
        self.assertEqual(inicio['resumen']['recibes_centavos'], 0)
        self.assertFalse(inicio['pedidos_activos'][0]['pago_confirmado'])
        self.auth(self.user)
        self.assertEqual(self.pay(order).status_code, 200)
        self.assertEqual(self.pay(order).status_code, 200)
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        self.auth(self.seller)
        inicio = self.client.get('/api/vendedor/inicio/').data
        self.assertTrue(inicio['pedidos_activos'][0]['pago_confirmado'])
        self.assertEqual(inicio['resumen']['pendiente_entregar_centavos'], 380)
        self.assertEqual(inicio['resumen']['acumulado_centavos'], 0)
        u, rm = self.driver()
        entrega = self.aceptar(u, order)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ganancia_acumulada_centavos'], 0)
        self.recoger_todo(order)
        self.auth(self.seller)
        inicio = self.client.get('/api/vendedor/inicio/').data
        self.assertEqual(inicio['resumen']['acumulado_centavos'], 380)
        self.assertEqual(inicio['resumen']['pendiente_entregar_centavos'], 0)
        self.auth(u)
        from .operaciones import codigo_entrega
        for _ in range(2):
            self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/entregar/',
                {'codigo': codigo_entrega(entrega)}).status_code, 200)
        expected = int(Cotizacion.objects.get(pedido_id=order).ganancia_repartidor * 100)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ganancia_acumulada_centavos'], expected)
        Pago.objects.filter(pedido_id=order).update(estado='reembolsado')
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ganancia_acumulada_centavos'], 0)
        self.auth(self.seller)
        self.assertEqual(self.client.get('/api/vendedor/inicio/').data['resumen']['acumulado_centavos'], 0)

    def test_pago_incompleto_no_genera_saldo(self):
        order = self.preparado()
        Pago.objects.filter(pedido_id=order).update(monto='1.00')
        self.auth(self.seller)
        inicio = self.client.get('/api/vendedor/inicio/').data
        self.assertFalse(inicio['pedidos_activos'][0]['pago_confirmado'])
        self.assertEqual(inicio['resumen']['pendiente_entregar_centavos'], 0)

    def test_no_hay_ofertas_antes_de_aceptar_precio_y_pago(self):
        order=self.order();u,rm=self.driver();self.auth(u)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'],[])
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,400)
        self.assertFalse(Entrega.objects.exists())
    def test_yape_sin_pago_no_se_asigna(self):
        order=self.quoted_order();u,rm=self.driver();self.auth(u)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,400)
    def test_no_se_ofrece_hasta_que_todas_las_bolsas_estan_listas(self):
        order=self.quoted_order()
        self.assertEqual(self.pay(order).status_code,200)
        partes=list(PedidoPuesto.objects.filter(pedido_id=order).order_by('id'))
        partes[0].estado='listo';partes[0].save(update_fields=['estado'])
        u,rm=self.driver();self.auth(u)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'],[])
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,400)
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'][0]['id'],order)
    def test_solo_mercado_autorizado_y_disponible(self):
        order=self.preparado();otro=Mercado.objects.create(nombre='Otro',direccion='D')
        u,rm=self.driver(mercado=otro);self.auth(u)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'],[])
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,404)
        rm.mercado=self.market;rm.disponible=False;rm.save()
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,400)
        self.assertEqual(self.client.patch('/api/repartidor/inicio/',{'disponible':True},format='json').status_code,200)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'][0]['id'],order)
    def test_solicitud_no_se_autoriza_a_si_misma(self):
        u,rm=self.driver(autorizado=False);self.auth(u)
        r=self.post('/api/repartidor/mercado/',{'mercado_id':self.market.pk,'movilidad':'moto','autorizado':True})
        self.assertEqual(r.status_code,201,r.data)
        rm.refresh_from_db();self.assertFalse(rm.autorizado);self.assertFalse(rm.disponible)
        self.assertEqual(self.client.patch('/api/repartidor/inicio/',{'disponible':True},format='json').status_code,403)
    def test_una_asignacion_y_aceptacion_idempotente(self):
        order=self.preparado();u,rm=self.driver();entrega=self.aceptar(u,order)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,200)
        otro,_=self.driver('900000091');self.auth(otro)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/aceptar/',{}).status_code,400)
        self.assertEqual(Entrega.objects.filter(pedido_id=order).count(),1)
        self.assertEqual(EntregaParada.objects.filter(entrega=entrega).count(),2)
    def test_ruta_usa_numero_fisico_del_puesto_y_no_id_de_creacion(self):
        self.market.latitud='-12.050000';self.market.longitud='-77.030000'
        self.market.save(update_fields=['latitud','longitud'])
        self.stall.numero='20';self.stall.descripcion='Bloque B';self.stall.save(update_fields=['numero','descripcion'])
        self.stall2.numero='3';self.stall2.descripcion='Bloque A';self.stall2.save(update_fields=['numero','descripcion'])
        order=self.preparado();u,rm=self.driver();entrega=self.aceptar(u,order)
        puestos=list(EntregaParada.objects.filter(entrega=entrega).order_by('orden').values_list(
            'pedido_puesto__puesto_id',flat=True))
        self.assertEqual(puestos,[self.stall2.pk,self.stall.pk])
        payload=self.client.get('/api/repartidor/inicio/').data['en_curso']
        self.assertEqual(payload['mercado']['direccion'],self.market.direccion)
        por_id={p['puesto']['id']:p['puesto'] for p in payload['puestos']}
        self.assertEqual((por_id[self.stall.pk]['numero'],por_id[self.stall.pk]['referencia']),('20','Bloque B'))
        self.assertEqual(str(por_id[self.stall.pk]['latitud']),'-12.050000')
    def test_un_repartidor_no_toma_dos_pedidos(self):
        order=self.preparado();u,rm=self.driver();self.aceptar(u,order)
        self.auth(self.user);order2=self.preparado();self.auth(u)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order2}/aceptar/',{}).status_code,400)
    def test_recoger_exige_preparacion_pero_no_bloquea_por_orden(self):
        order=self.preparado();u,rm=self.driver();entrega=self.aceptar(u,order)
        paradas=list(EntregaParada.objects.filter(entrega=entrega).order_by('orden'))
        PedidoPuesto.objects.filter(pk=paradas[0].pedido_puesto_id).update(estado='en_preparacion')
        self.assertEqual(self.accion(order,'recoger',paradas[0].pedido_puesto_id).status_code,400)
        self.assertEqual(self.accion(order,'recoger',paradas[1].pedido_puesto_id).status_code,200)
        self.assertEqual(self.accion(order,'salir').status_code,400)
        PedidoPuesto.objects.filter(pk=paradas[0].pedido_puesto_id).update(estado='listo')
        self.assertEqual(self.accion(order,'recoger',paradas[0].pedido_puesto_id).status_code,200)
        self.assertEqual(self.accion(order,'salir').status_code,200)
        otro,_=self.driver('900000091');self.auth(otro)
        self.assertEqual(self.accion(order,'llegue').status_code,404)
    def test_codigo_solo_para_comprador_y_entrega_idempotente(self):
        order=self.preparado();u,rm=self.driver();entrega=self.aceptar(u,order)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['en_curso']['codigo_entrega'],'')
        self.auth(self.user);codigo=self.client.get('/api/comprador/pedidos/').data[0]['codigo_entrega']
        self.assertEqual(len(codigo),4);self.assertNotEqual(entrega.codigo_entrega_hash,codigo)
        self.auth(u);self.recoger_todo(order);url=f'/api/repartidor/pedidos/{order}/entregar/'
        self.assertEqual(self.post(url,{'codigo':str((int(codigo)+1)%10000).zfill(4)}).status_code,400)
        self.assertNotEqual(Pedido.objects.get(pk=order).estado,'entregado')
        self.assertEqual(self.post(url,{'codigo':codigo}).status_code,200)
        self.assertEqual(self.post(url,{'codigo':codigo}).status_code,200)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['entregas_hoy'],1)

    def test_pedido_nuevo_no_oculta_codigo_de_entrega_en_camino(self):
        anterior=self.preparado();u,rm=self.driver();self.aceptar(u,anterior)
        self.recoger_todo(anterior)
        self.auth(self.user);nuevo=self.preparado()
        r=self.client.get('/api/comprador/pedidos/?vigente=1')
        self.assertEqual([p['id'] for p in r.data],[anterior])
        codigo=r.data[0]['codigo_entrega']
        self.assertEqual(len(codigo),4)
        self.auth(u)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{anterior}/entregar/',{'codigo':codigo}).status_code,200)
        self.auth(self.user)
        r=self.client.get('/api/comprador/pedidos/?vigente=1')
        self.assertEqual([p['id'] for p in r.data],[nuevo])

    def test_pedido_en_recojo_tiene_prioridad_sobre_compra_reciente(self):
        anterior=self.preparado();u,rm=self.driver();self.aceptar(u,anterior)
        self.auth(self.user);self.preparado()
        r=self.client.get('/api/comprador/pedidos/?vigente=1')
        self.assertEqual([p['id'] for p in r.data],[anterior])
    def test_avisos_se_guardan_sin_duplicados(self):
        order=self.preparado();u,rm=self.driver();self.aceptar(u,order)
        self.assertEqual(self.accion(order,'recogiendo').status_code,200)
        self.assertEqual(self.accion(order,'recogiendo').status_code,200)
        self.assertEqual(Mensaje.objects.filter(pedido_id=order,destinatario_id=self.user.pk).count(),1)
    def test_efectivo_exige_cobro_y_no_duplica_pago(self):
        order=self.preparado(efectivo=True);u,rm=self.driver();entrega=self.aceptar(u,order)
        self.recoger_todo(order);url=f'/api/repartidor/pedidos/{order}/entregar/'
        self.assertEqual(self.post(url,{'codigo':op.codigo_entrega(entrega)}).status_code,400)
        for _ in range(2):self.assertEqual(self.post(url,{'codigo':op.codigo_entrega(entrega),'efectivo_confirmado':True}).status_code,200)
        self.assertEqual(Pago.objects.filter(pedido_id=order,estado='aprobado').count(),1)

    def test_plin_al_recibir_exige_confirmacion_y_codigo_sin_pasarela(self):
        order=self.quoted_order()
        Pedido.objects.filter(pk=order).update(metodo_pago='plin')
        PedidoPuesto.objects.filter(pedido_id=order).update(estado='listo')
        Pedido.objects.filter(pk=order).update(estado='listo_para_recojo')
        u,rm=self.driver();entrega=self.aceptar(u,order)
        self.recoger_todo(order)
        url=f'/api/repartidor/pedidos/{order}/entregar/'
        codigo=op.codigo_entrega(entrega)
        self.assertEqual(self.post(url,{'codigo':codigo}).status_code,400)
        self.assertFalse(Pago.objects.filter(pedido_id=order).exists())
        self.assertEqual(self.post(url,{'codigo':'incorrecto','pago_al_recibir_confirmado':True}).status_code,400)
        self.assertFalse(Pago.objects.filter(pedido_id=order).exists())
        for _ in range(2):
            self.assertEqual(self.post(url,{'codigo':codigo,'pago_al_recibir_confirmado':True}).status_code,200)
        pago=Pago.objects.get(pedido_id=order)
        self.assertEqual((pago.metodo,pago.canal,pago.estado),('plin','transferencia','aprobado'))
    def test_distancia_real_o_no_disponible(self):
        order=self.order();p=Pedido.objects.get(pk=order);self.assertIsNone(op.distancia(p))
        self.market.latitud=-12;self.market.longitud=-77;self.market.save()
        p.latitud=-12.01;p.longitud=-77.01;p.save();p=Pedido.objects.get(pk=order)
        self.assertGreater(op.distancia(p),1);self.assertLess(op.distancia(p),2)
    def test_comprador_no_accede_a_reparto(self):
        self.assertEqual(self.client.get('/api/repartidor/inicio/').status_code,403)

    def test_cambio_de_movilidades_sin_escalar_autorizacion(self):
        u,rm=self.driver();self.auth(u)
        for movilidad in ['a_pie','carretilla','bicicleta','moto','mototaxi','otro']:
            r=self.client.patch('/api/repartidor/mercado/',{'movilidad':movilidad,
                'placa':'ABC-123','descripcion_movilidad':'Vehículo de prueba','autorizado':False,'mercado_id':999},format='json')
            self.assertEqual(r.status_code,200,r.data)
            rm.refresh_from_db();self.assertEqual(rm.movilidad,movilidad)
            self.assertTrue(rm.autorizado);self.assertEqual(rm.mercado_id,self.market.pk)
            if movilidad in ['a_pie','carretilla','bicicleta']:self.assertIsNone(rm.placa)
        self.assertEqual(self.client.patch('/api/repartidor/mercado/',{'movilidad':'otro'},format='json').status_code,400)
        self.assertEqual(self.client.patch('/api/repartidor/mercado/',{'movilidad':'avion'},format='json').status_code,400)

    def test_no_cambiar_movilidad_con_entrega_activa(self):
        order=self.preparado();u,rm=self.driver();self.aceptar(u,order)
        self.assertEqual(self.client.patch('/api/repartidor/mercado/',{'movilidad':'moto'},format='json').status_code,400)
        rm.refresh_from_db();self.assertEqual(rm.movilidad,'a_pie')

    def test_operador_autoriza_solicitud_sin_perder_movilidad(self):
        u,rm=self.driver(autorizado=False)
        rm.movilidad='bicicleta';rm.save()
        call_command('autorizar_repartidor',celular=u.celular,stdout=StringIO())
        rm.refresh_from_db()
        self.assertTrue(rm.autorizado);self.assertTrue(rm.disponible)
        self.assertEqual(rm.movilidad,'bicicleta')

    def test_rechazo_de_oferta_no_asigna_y_otro_puede_aceptarla(self):
        order=self.preparado();u,rm=self.driver();self.auth(u)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'][0]['id'],order)
        self.assertFalse(Entrega.objects.exists())
        otro,_=self.driver('900000091');self.aceptar(otro,order)
        self.auth(u);self.assertEqual(self.client.get('/api/repartidor/inicio/').data['ofertas'],[])

    def test_flujo_completo_dos_vendedores_pago_local_y_entrega(self):
        # Recorre las APIs reales de cada rol, sin cotizar_demo ni asignar estados a mano.
        otro=Usuario.objects.create(nombres='Julio',celular='900000088',password_hash=make_password('x'))
        UsuarioRol.objects.create(usuario_id=otro.pk,rol_codigo='vendedor')
        Puesto.objects.filter(pk=self.stall2.pk).update(vendedor=otro)
        order=self.order()
        for vendedor,puesto in [(self.seller,self.stall),(otro,self.stall2)]:
            self.auth(vendedor)
            parte=PedidoPuesto.objects.get(pedido_id=order,puesto_id=puesto.pk)
            r=self.client.patch(f'/api/vendedor/pedidos/{parte.pk}/accion/',{'accion':'aceptar'},format='json')
            self.assertEqual(r.status_code,200,r.data)
            filas=[]
            for detalle in PedidoDetalle.objects.filter(pedido_puesto=parte):
                r=self.client.patch(f'/api/vendedor/detalles/{detalle.pk}/',{'disponibilidad':'disponible'},format='json')
                self.assertEqual(r.status_code,200,r.data)
                filas.append({'pedido_detalle_id':detalle.pk,'nombre_final':detalle.nombre_solicitado,
                    'cantidad_real':str(detalle.cantidad_solicitada),'precio_unitario':str(detalle.precio_estimado_unitario)})
            r=self.post(f'/api/vendedor/pedidos/{parte.pk}/cotizacion/',{'detalles':filas})
            self.assertEqual(r.status_code,201,r.data)
        self.auth(self.user)
        quote=Cotizacion.objects.get(pedido_id=order)
        self.assertEqual(self.post(f'/api/pedidos/{order}/cotizaciones/{quote.pk}/aceptar/',{}).status_code,200)
        self.assertEqual(self.pay(order).status_code,200)
        for vendedor,puesto in [(self.seller,self.stall),(otro,self.stall2)]:
            self.auth(vendedor);parte=PedidoPuesto.objects.get(pedido_id=order,puesto_id=puesto.pk)
            self.assertEqual(self.client.patch(f'/api/vendedor/pedidos/{parte.pk}/accion/',{'accion':'listo'},format='json').status_code,200)
        u,rm=self.driver();entrega=self.aceptar(u,order)
        self.assertEqual(self.client.get('/api/repartidor/inicio/').data['en_curso']['ganancia_repartidor_centavos'],500)
        for parte in PedidoPuesto.objects.filter(pedido_id=order):
            self.assertEqual(self.accion(order,'recoger',parte.pk).status_code,200)
        self.assertEqual(self.accion(order,'salir').status_code,200)
        self.assertEqual(self.accion(order,'llegue').status_code,200)
        self.auth(self.user);datos=self.client.get('/api/comprador/pedidos/').data[0]
        self.assertTrue(any('llegó' in h['texto'] for h in datos['historial']))
        self.auth(u)
        self.assertEqual(self.post(f'/api/repartidor/pedidos/{order}/entregar/',{'codigo':datos['codigo_entrega']}).status_code,200)
        inicio=self.client.get('/api/repartidor/inicio/').data
        self.assertIsNone(inicio['en_curso']);self.assertEqual(inicio['ganancia_hoy_centavos'],500)
        self.assertEqual(inicio['entregas_hoy'],1)
    def entregar(self,u,order):
        entrega=self.aceptar(u,order);self.recoger_todo(order)
        url=f'/api/repartidor/pedidos/{order}/entregar/'
        self.assertEqual(self.post(url,{'codigo':op.codigo_entrega(entrega)}).status_code,200)
    def test_vigente_devuelve_solo_en_curso_o_por_calificar(self):
        u,rm=self.driver();viejo=self.preparado()
        self.entregar(u,viejo)
        self.auth(self.user);r=self.client.get('/api/comprador/pedidos/?vigente=1')
        self.assertEqual([p['id'] for p in r.data],[viejo]);self.assertTrue(r.data[0]['pendiente_calificar'])
        nuevo=self.order()
        r=self.client.get('/api/comprador/pedidos/?vigente=1')
        self.assertEqual([p['id'] for p in r.data],[nuevo]);self.assertFalse(r.data[0]['pendiente_calificar'])
        self.assertEqual(len(self.client.get('/api/comprador/pedidos/').data),2)
    def test_consultas_no_crecen_con_cada_pedido(self):
        # Con Aiven cada consulta es un viaje de red: armar pedido por pedido era lento.
        u,rm=self.driver()
        def contar(url,usuario):
            self.auth(usuario)
            with CaptureQueriesContext(connection) as q:
                self.assertEqual(self.client.get(url).status_code,200)
            return len(q)
        self.entregar(u,self.preparado())
        antes={url:contar(url,quien) for url,quien in [
            ('/api/comprador/pedidos/',self.user),('/api/repartidor/inicio/',u),('/api/vendedor/pedidos/',self.seller)]}
        for _ in range(3):
            self.auth(self.user);self.entregar(u,self.preparado())
        for url,quien in [('/api/comprador/pedidos/',self.user),('/api/repartidor/inicio/',u),('/api/vendedor/pedidos/',self.seller)]:
            self.assertEqual(contar(url,quien),antes[url],url)
