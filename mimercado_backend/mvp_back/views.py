from collections import defaultdict
from decimal import Decimal
from django.contrib.auth.hashers import make_password, check_password
from django.db import transaction, IntegrityError
from django.db.models import Q, Avg, Count, Sum, Max, prefetch_related_objects
from django.utils import timezone
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError, NotFound, PermissionDenied
from rest_framework.throttling import ScopedRateThrottle
from . import recuperacion
from . import serializers as s
from .models import (Usuario, UsuarioRol, Producto, Mercado, Puesto, Direccion,
                     Pedido, PedidoPuesto, PedidoDetalle, Cotizacion,
                     CotizacionPuesto, CotizacionDetalle, RepartidorMercado,
                     Categoria, UnidadMedida, HistorialEstado, EntregaParada, HorarioPuesto,
                     Carrito, CarritoItem, ResenaPuesto, Entrega)
from .authentication import issue_token, tiene_rol
from .services import (put_item, guardar_item, cart_payload, change_item, checkout, require_buyer, accept_quote,
                       quote_total, lock_user)
from .payments import pay_order
from .money import cents
from .finanzas import pagos_confirmados
from .notificaciones import notificar_usuarios
from .dni import (consultar_dni, firmar_consulta, leer_consulta,
                  DniNoEncontrado, DniServicioNoDisponible)


def validated(cls, data):
    serializer=cls(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def user_payload(user, roles=None, rol_activo=None):
    if roles is None:
        roles=list(UsuarioRol.objects.filter(usuario_id=user.pk).values_list('rol_codigo',flat=True))
    payload={'id':user.pk,'nombres':user.nombres,
             'apellido_paterno':user.apellido_paterno,
             'apellido_materno':user.apellido_materno,
             'celular':user.celular,'correo':user.correo,'roles':roles,
             'fecha_nacimiento':user.fecha_nacimiento,
             'letra_grande':user.letra_grande,
             'sonido':user.sonido,'vibracion':user.vibracion}
    if rol_activo=='vendedor':
        puesto=Puesto.objects.filter(vendedor_id=user.pk,estado='activo').order_by('id').first()
        if puesto:
            payload.update({'puesto_id':puesto.pk,'mercado_id':puesto.mercado_id})
    elif rol_activo=='repartidor':
        asignacion=RepartidorMercado.objects.filter(
            repartidor_id=user.pk,fin_en__isnull=True).order_by('-inicio_en').first()
        if asignacion:
            payload['mercado_id']=asignacion.mercado_id
    return payload


def auth_payload(user, rol_activo=None):
    roles=list(UsuarioRol.objects.filter(usuario_id=user.pk).values_list('rol_codigo',flat=True))
    if rol_activo is None and len(roles)==1:
        rol_activo=roles[0]
    return {'token':issue_token(user),'token_type':'Bearer','expires_in':settings.AUTH_TOKEN_TTL_SECONDS,
            'rol_activo':rol_activo,'usuario':user_payload(user,roles,rol_activo)}

class RegistroView(APIView):
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='registro'
    def post(self,request):
        data=validated(s.RegistroSerializer,request.data)
        password=data.pop('password')
        dni=data.pop('dni')
        dni_token=data.pop('dni_token')
        rol=data.pop('rol')
        direccion=data.pop('direccion',None)
        try:
            identidad=leer_consulta(dni_token,dni)
        except ValueError as exc:
            raise ValidationError({'dni':str(exc)})
        data.update({
            'nombres':identidad['nombres'],
            'apellido_paterno':identidad['apellido_paterno'],
            'apellido_materno':identidad.get('apellido_materno') or None,
        })
        data['correo']=data.get('correo','').lower() or None
        if Usuario.objects.filter(celular=data['celular']).exists() or (data['correo'] and Usuario.objects.filter(correo__iexact=data['correo']).exists()):
            raise ValidationError('El celular o correo ya está registrado.')
        try:
            with transaction.atomic():
                user=Usuario.objects.create(**data,password_hash=make_password(password))
                UsuarioRol.objects.create(usuario_id=user.pk,rol_codigo=rol)
                if rol=='comprador' and direccion and str(direccion.get('direccion','')).strip():
                    Direccion.objects.create(
                        comprador_id=user.pk,
                        direccion=str(direccion['direccion']).strip(),
                        referencia=str(direccion.get('referencia') or '').strip() or None,
                        latitud=direccion.get('latitud'),
                        longitud=direccion.get('longitud'),
                        principal=True,
                    )
        except IntegrityError:
            raise ValidationError('No se pudo registrar: datos duplicados o catálogo de roles no instalado.')
        return Response(auth_payload(user,rol),status=201)

class DniView(APIView):
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='dni'
    def post(self,request):
        data=validated(s.DniSerializer,request.data)
        try:
            identidad=consultar_dni(data['dni'])
        except DniNoEncontrado as exc:
            return Response({'detail':str(exc)},status=404)
        except DniServicioNoDisponible as exc:
            return Response({'detail':str(exc)},status=503)
        return Response({
            'nombres':identidad['nombres'],
            'apellido_paterno':identidad['apellido_paterno'],
            'apellido_materno':identidad['apellido_materno'],
            'registro_token':firmar_consulta(identidad),
        })

class RecuperarView(APIView):
    """Paso 1 de RF-04: el DNI debe ser del titular de la cuenta (mismos nombres que al registrarse)."""
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='recuperar'
    def post(self,request):
        if settings.RECUPERACION_MODO == 'disabled':
            return Response({
                'detail':'La recuperación automática se agregará próximamente. Comunícate con soporte.'
            },status=503)
        data=validated(s.RecuperarSerializer,request.data)
        user=Usuario.objects.filter(celular=data['celular'],estado='activo').first()
        try:
            identidad=consultar_dni(data['dni'])
        except DniNoEncontrado:
            identidad=None
        except DniServicioNoDisponible as exc:
            return Response({'detail':str(exc)},status=503)
        # Mismo mensaje si no existe la cuenta o si el DNI no coincide: no revela qué celulares están registrados.
        if user is None or identidad is None or not recuperacion.es_titular(user,identidad):
            return Response({'detail':'El celular y el DNI no corresponden a una misma cuenta.'},status=400)
        respuesta={'detail':'Escribe el código de 6 números para crear tu nueva contraseña.',
                   'vence_en_minutos':recuperacion.VENTANA_SEGUNDOS//60}
        # Sin SMS ni correo configurados, el código se muestra en pantalla (como el pago de demostración).
        if settings.RECUPERACION_MODO=='demo':respuesta['codigo_demostracion']=recuperacion.generar_codigo(user)
        return Response(respuesta)

class RestablecerView(APIView):
    """Paso 2 de RF-04: cambiar la contraseña cierra todas las sesiones e invalida el código."""
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='recuperar'
    def post(self,request):
        if settings.RECUPERACION_MODO == 'disabled':
            return Response({
                'detail':'La recuperación automática se agregará próximamente. Comunícate con soporte.'
            },status=503)
        data=validated(s.RestablecerSerializer,request.data)
        user=Usuario.objects.filter(celular=data['celular'],estado='activo').first()
        if user is None or not recuperacion.codigo_valido(user,data['codigo']):
            return Response({'detail':'El código no es válido o ya venció. Pide uno nuevo.'},status=400)
        user.password_hash=make_password(data['password'])
        user.save(update_fields=['password_hash'])
        return Response({'detail':'Listo, tu contraseña se cambió. Ya puedes ingresar.'})

class LoginView(APIView):
    permission_classes=[AllowAny]
    authentication_classes=[]
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='login'
    def post(self,request):
        data=validated(s.LoginSerializer,request.data)
        user=Usuario.objects.filter(celular=data['celular']).first()
        if user is None:
            make_password(data['password'])  # costo similar para un celular inexistente
        password_ok=False
        if user is not None:
            def actualizar_hash(password):
                user.password_hash=make_password(password)
                user.save(update_fields=['password_hash'])
            password_ok=check_password(data['password'],user.password_hash,setter=actualizar_hash)
        if user is None or not password_ok or user.estado!='activo':
            return Response({'detail':'Celular o contraseña incorrectos.'},status=401)
        roles=list(UsuarioRol.objects.filter(usuario_id=user.pk).values_list('rol_codigo',flat=True))
        rol_solicitado=data.get('rol')
        if rol_solicitado and rol_solicitado not in roles:
            return Response({'detail':'Esta cuenta no tiene el perfil seleccionado.','roles':roles},status=403)
        return Response(auth_payload(user,rol_solicitado))

class PerfilView(APIView):
    def get(self,request):
        roles=list(UsuarioRol.objects.filter(usuario_id=request.user.pk).values_list('rol_codigo',flat=True))
        activo=roles[0] if len(roles)==1 else None
        return Response(user_payload(request.user,roles,activo))
    def patch(self,request):
        data=validated(s.PerfilActualizarSerializer,request.data)
        celular=data.get('celular',request.user.celular)
        correo=(data.get('correo',request.user.correo) or '').strip().lower() or None
        if celular!=request.user.celular:
            if not check_password(data.get('password_actual',''),request.user.password_hash):
                raise ValidationError({'password_actual':'Escribe tu contraseña actual para cambiar el celular.'})
            if Usuario.objects.filter(celular=celular).exclude(pk=request.user.pk).exists():
                raise ValidationError({'celular':'Este celular ya está registrado.'})
        if correo and Usuario.objects.filter(correo__iexact=correo).exclude(pk=request.user.pk).exists():
            raise ValidationError({'correo':'Este correo ya está registrado.'})
        request.user.celular=celular
        request.user.correo=correo
        campos=['celular','correo']
        for campo in ['letra_grande','sonido','vibracion']:
            if campo in data:
                setattr(request.user,campo,data[campo])
                campos.append(campo)
        try:
            request.user.save(update_fields=campos)
        except IntegrityError:
            raise ValidationError('El celular o correo ya pertenece a otra cuenta.')
        roles=list(UsuarioRol.objects.filter(usuario_id=request.user.pk).values_list('rol_codigo',flat=True))
        activo=roles[0] if len(roles)==1 else None
        return Response(user_payload(request.user,roles,activo))

class MercadosView(APIView):
    permission_classes=[AllowAny]
    def get(self,request):
        mercados=Mercado.objects.filter(estado='activo').order_by('nombre','id').values(
            'id','nombre','direccion','distrito','provincia','departamento','latitud','longitud'
        )
        return Response(list(mercados))

class PuestosView(APIView):
    permission_classes=[AllowAny]
    def get(self,request):
        rows=Puesto.objects.filter(estado='activo',mercado__estado='activo')
        market=request.query_params.get('mercado_id')
        if market:
            if not market.isdecimal():raise ValidationError('mercado_id debe ser entero.')
            rows=rows.filter(mercado_id=int(market))
        rows=rows.select_related('vendedor','categoria').order_by('nombre','id')
        return Response([{
            'id':p.pk,'nombre':p.nombre,'mercado_id':p.mercado_id,
            'casero':' '.join(filter(None,[p.vendedor.nombres,p.vendedor.apellido_paterno])),
            'categoria':p.categoria.nombre,'abierto':p.abierto,'foto_url':p.foto_url,
            'calificacion':0.0,'resenas':0,
        } for p in rows[:200]])

class CategoriasView(APIView):
    permission_classes=[AllowAny]
    def get(self,request):
        from .models import Categoria
        return Response(list(Categoria.objects.order_by('nombre','id').values('id','nombre')))

class VendedorPuestoView(APIView):
    def _validar_vendedor(self,request):
        if not tiene_rol(request.user,'vendedor'):
            raise PermissionDenied('Esta cuenta no tiene el perfil de vendedor.')

    def _actual(self,request):
        self._validar_vendedor(request)
        return Puesto.objects.select_related('mercado','categoria').filter(
            vendedor_id=request.user.pk,estado='activo').order_by('id').first()

    def _payload(self,puesto):
        return {
            'id':puesto.pk,'nombre':puesto.nombre,'numero':puesto.numero,
            'referencia':puesto.descripcion,'foto_url':puesto.foto_url,
            'contacto_billetera':puesto.contacto_billetera,
            'horarios':[{'dia':h.dia_semana,'apertura':h.apertura.strftime('%H:%M'),
                         'cierre':h.cierre.strftime('%H:%M')}
                        for h in HorarioPuesto.objects.filter(puesto_id=puesto.pk).order_by('dia_semana','apertura')],
            'abierto':puesto.abierto,
            'mercado':{
                'id':puesto.mercado_id,'nombre':puesto.mercado.nombre,
                'direccion':puesto.mercado.direccion,
                'distrito':puesto.mercado.distrito,
            },
            'categoria':{'id':puesto.categoria_id,'nombre':puesto.categoria.nombre},
        }

    def get(self,request):
        puesto=self._actual(request)
        return Response({'tiene_puesto':puesto is not None,
                         'puesto':self._payload(puesto) if puesto else None})

    def post(self,request):
        self._validar_vendedor(request)
        if Puesto.objects.filter(vendedor_id=request.user.pk,estado='activo').exists():
            raise ValidationError('Ya tienes un puesto activo. Puedes editarlo desde esta pantalla.')
        data=validated(s.PuestoVendedorSerializer,request.data)
        mercado=Mercado.objects.filter(pk=data['mercado_id'],estado='activo').first()
        if mercado is None:raise ValidationError({'mercado_id':'Selecciona un mercado activo.'})
        from .models import Categoria
        categoria=Categoria.objects.filter(pk=data['categoria_id']).first()
        if categoria is None:raise ValidationError({'categoria_id':'Selecciona una categoría válida.'})
        try:
            puesto=Puesto.objects.create(
                mercado=mercado,vendedor=request.user,categoria=categoria,
                nombre=data['nombre'].strip(),numero=data.get('numero','').strip() or None,
                descripcion=data.get('referencia','').strip() or None,
                abierto=False,estado='activo')
        except IntegrityError:
            raise ValidationError('Ese número de puesto ya está registrado en el mercado.')
        return Response(self._payload(puesto),status=201)

    def patch(self,request):
        puesto=self._actual(request)
        if puesto is None:raise NotFound('Aún no tienes un puesto activo.')
        data=validated(s.PuestoVendedorSerializer,request.data)
        mercado=Mercado.objects.filter(pk=data['mercado_id'],estado='activo').first()
        if mercado is None:raise ValidationError({'mercado_id':'Selecciona un mercado activo.'})
        from .models import Categoria
        categoria=Categoria.objects.filter(pk=data['categoria_id']).first()
        if categoria is None:raise ValidationError({'categoria_id':'Selecciona una categoría válida.'})
        puesto.mercado=mercado
        puesto.categoria=categoria
        puesto.nombre=data['nombre'].strip()
        puesto.numero=data.get('numero','').strip() or None
        puesto.descripcion=data.get('referencia','').strip() or None
        try:
            puesto.save(update_fields=['mercado','categoria','nombre','numero','descripcion'])
        except IntegrityError:
            raise ValidationError('Ese número de puesto ya está registrado en el mercado.')
        return Response(self._payload(puesto))

class VendedorInicioView(APIView):
    def _puesto(self, request):
        if not tiene_rol(request.user,'vendedor'):
            raise PermissionDenied('Esta cuenta no tiene el perfil de vendedor.')
        return Puesto.objects.select_related('mercado', 'categoria').filter(
            vendedor_id=request.user.pk,
            estado='activo',
        ).order_by('id').first()

    def get(self, request):
        puesto = self._puesto(request)
        if puesto is None:
            return Response({'tiene_puesto': False})

        activos = list(PedidoPuesto.objects.filter(
            puesto_id=puesto.pk,
        ).exclude(
            estado__in=['recogido', 'rechazado', 'cancelado'],
        ).select_related('pedido__comprador').order_by('pedido__creado_en', 'id'))

        cantidades = {
            fila['pedido_puesto_id']: fila['total']
            for fila in PedidoDetalle.objects.filter(
                pedido_puesto_id__in=[parte.pk for parte in activos],
            ).values('pedido_puesto_id').annotate(total=Count('id'))
        }

        estados = [parte.estado for parte in activos]
        pedidos = [{
            'id': parte.pedido_id,
            'cliente_nombre': (
                parte.pedido.comprador.nombres.split()[0]
                if parte.pedido.comprador.nombres.split() else 'Cliente'
            ),
            'cantidad_productos': cantidades.get(parte.pk, 0),
            'estado': parte.estado,
            'creado_en': parte.pedido.creado_en,
            'responder_antes': parte.responder_antes,
        } for parte in activos[:20]]

        partes = list(PedidoPuesto.objects.filter(puesto_id=puesto.pk).exclude(
            estado__in=['rechazado', 'cancelado']).select_related('pedido'))
        confirmados = pagos_confirmados([p.pedido_id for p in partes])
        hoy = timezone.localdate()
        venta = comision = acumulado = pendiente = 0
        for parte in partes:
            pago = confirmados.get(parte.pedido_id, {})
            monto = pago.get('puestos', {}).get(parte.pk, {})
            neto = monto.get('recibes_centavos', 0)
            if parte.estado == 'recogido':
                acumulado += neto
            else:
                pendiente += neto
            if timezone.localtime(parte.pedido.creado_en).date() == hoy:
                venta += monto.get('ventas_centavos', 0)
                comision += monto.get('comision_centavos', 0)
        for pedido in pedidos:
            pago = confirmados.get(pedido['id'], {})
            pedido['pago_confirmado'] = bool(pago)
            pedido['pago_metodo'] = pago.get('pago_metodo')

        return Response({
            'tiene_puesto': True,
            'puesto': {
                'id': puesto.pk,
                'nombre': puesto.nombre,
                'numero': puesto.numero,
                'descripcion': puesto.descripcion,
                'foto_url': puesto.foto_url,
                'abierto': puesto.abierto,
                'mercado': {
                    'id': puesto.mercado_id,
                    'nombre': puesto.mercado.nombre,
                },
                'categoria': puesto.categoria.nombre,
            },
            'atencion': {
                'nuevos': estados.count('pendiente'),
                'preparando': sum(
                    estado in ['aceptado', 'pesando', 'pesado', 'en_preparacion']
                    for estado in estados
                ),
                'listos': estados.count('listo'),
            },
            'pedidos_activos': pedidos,
            'resumen': {
                'ventas_centavos': venta,
                'comision_centavos': comision,
                'recibes_centavos': venta - comision,
                'acumulado_centavos': acumulado,
                'pendiente_entregar_centavos': pendiente,
            },
        })

    def patch(self, request):
        puesto = self._puesto(request)
        if puesto is None:
            raise NotFound('Aún no tienes un puesto activo.')
        data = validated(s.EstadoPuestoSerializer, request.data)
        puesto.abierto = data['abierto']
        puesto.save(update_fields=['abierto'])
        return Response({'abierto': puesto.abierto})

class ProductosView(APIView):
    permission_classes=[AllowAny]
    def get(self,request):
        rows=Producto.objects.filter(activo=True,puesto__estado='activo',puesto__mercado__estado='activo').order_by('id')
        for key in ['puesto_id','puesto__mercado_id']:
            value=request.query_params.get('mercado_id' if '__' in key else key)
            if value:
                if not value.isdecimal():raise ValidationError('El filtro debe ser entero.')
                rows=rows.filter(**{key:int(value)})
        return Response([{'id':p.pk,'puesto_id':p.puesto_id,'nombre':p.nombre,
            'unidad':p.unidad_codigo,'precio_unitario_centavos':cents(p.precio_unitario),
            'disponible':p.disponible,'foto_url':p.foto_url,
            'stock':None if p.stock is None else str(p.stock)} for p in rows[:200]])


def puesto_vendedor_actual(user):
    if not tiene_rol(user,'vendedor'):
        raise PermissionDenied('Esta cuenta no tiene el perfil de vendedor.')
    puesto=Puesto.objects.filter(vendedor_id=user.pk,estado='activo').order_by('id').first()
    if puesto is None:raise NotFound('Primero crea tu puesto en Mi puesto.')
    return puesto


def producto_payload(producto):
    return {
        'id':producto.pk,'puesto_id':producto.puesto_id,'nombre':producto.nombre,
        'unidad':producto.unidad_codigo,
        'precio_unitario_centavos':cents(producto.precio_unitario),
        'disponible':producto.disponible,'foto_url':producto.foto_url,
    }


class VendedorProductosView(APIView):
    def get(self,request):
        puesto=puesto_vendedor_actual(request.user)
        productos=Producto.objects.filter(puesto_id=puesto.pk,activo=True).order_by('nombre','id')
        return Response({
            'puesto_id':puesto.pk,
            'productos':[producto_payload(p) for p in productos],
            'unidades':list(UnidadMedida.objects.order_by('nombre').values(
                'codigo','nombre','permite_fraccion')),
            'iconos':s.ICONOS_PRODUCTO,
        })

    def post(self,request):
        puesto=puesto_vendedor_actual(request.user)
        data=validated(s.ProductoVendedorSerializer,request.data)
        if not UnidadMedida.objects.filter(pk=data['unidad_codigo']).exists():
            raise ValidationError({'unidad_codigo':'La unidad no existe en la base de datos.'})
        producto=Producto.objects.create(
            puesto=puesto,categoria_id=puesto.categoria_id,
            nombre=data['nombre'].strip(),unidad_codigo=data['unidad_codigo'],
            precio_unitario=data['precio_unitario'],disponible=data['disponible'],
            foto_url=data['icono'],activo=True,
        )
        return Response(producto_payload(producto),status=201)


class VendedorProductoView(APIView):
    def patch(self,request,producto_id):
        puesto=puesto_vendedor_actual(request.user)
        producto=Producto.objects.filter(
            pk=producto_id,puesto_id=puesto.pk,activo=True).first()
        if producto is None:raise NotFound('Producto no encontrado en tu catálogo.')
        data=validated(s.ProductoVendedorSerializer,request.data)
        if not UnidadMedida.objects.filter(pk=data['unidad_codigo']).exists():
            raise ValidationError({'unidad_codigo':'La unidad no existe en la base de datos.'})
        producto.nombre=data['nombre'].strip()
        producto.unidad_codigo=data['unidad_codigo']
        producto.precio_unitario=data['precio_unitario']
        producto.disponible=data['disponible']
        producto.foto_url=data['icono']
        producto.save(update_fields=[
            'nombre','unidad_codigo','precio_unitario','disponible','foto_url'])
        return Response(producto_payload(producto))


def puesto_payload(puesto):
    return {
        'id':puesto.pk,'mercado_id':puesto.mercado_id,'nombre':puesto.nombre,
        'casero':' '.join(filter(None,[puesto.vendedor.nombres,puesto.vendedor.apellido_paterno])),
        'categoria':puesto.categoria.nombre,'abierto':puesto.abierto,
        'numero':puesto.numero,'referencia':puesto.descripcion,
        # Mientras no existan coordenadas por puesto, todos apuntan al acceso
        # del mercado y la referencia interna guía el último tramo.
        'latitud':puesto.mercado.latitud,'longitud':puesto.mercado.longitud,
        'calificacion':0.0,'resenas':0,
    }


def partes_de_pedidos(ids):
    """{pedido_id: [sus PedidoPuesto con puesto]}, en una sola consulta."""
    partes=defaultdict(list)
    for parte in PedidoPuesto.objects.filter(pedido_id__in=ids).select_related(
            'puesto__vendedor','puesto__categoria','puesto__mercado').order_by('id'):
        partes[parte.pedido_id].append(parte)
    return partes


def ultima_cotizacion_por_pedido(ids):
    """{pedido_id: cotización de mayor versión}, en una sola consulta."""
    quotes={}
    for q in Cotizacion.objects.filter(pedido_id__in=ids).order_by('pedido_id','-version'):
        quotes.setdefault(q.pedido_id,q)
    return quotes


def pedidos_payload(pedidos, quotes=None, partes_por_pedido=None):
    """Arma varios pedidos con un número fijo de consultas, no unas 9 por pedido.

    Con Aiven cada consulta es un viaje de red: armar el historial pedido por
    pedido hacía lentas las pantallas que listan pedidos o refrescan seguido.
    """
    pedidos=list(pedidos)
    if not pedidos: return []
    ids=[p.pk for p in pedidos]
    prefetch_related_objects(pedidos,'comprador','mercado')
    entregas={}
    for entrega in Entrega.objects.filter(
            pedido_id__in=ids,estado__in=['aceptada','en_recojo','en_camino']).select_related(
            'repartidor_mercado__repartidor').order_by('pedido_id','-id'):
        entregas.setdefault(entrega.pedido_id,entrega)
    paradas_por_entrega=defaultdict(list)
    for fila in EntregaParada.objects.filter(
            pedido_id__in=ids).order_by(
            'entrega_id','orden').values('entrega_id','pedido_puesto_id','orden','recogido_en'):
        paradas_por_entrega[fila['entrega_id']].append(fila)
    paradas={fila['pedido_puesto_id']:fila['orden'] for filas in paradas_por_entrega.values() for fila in filas}
    if partes_por_pedido is None:
        partes_por_pedido=partes_de_pedidos(ids)
    detalles_por_parte=defaultdict(list)
    for d in PedidoDetalle.objects.filter(
            pedido_puesto_id__in=[x.pk for v in partes_por_pedido.values() for x in v]).order_by('id'):
        detalles_por_parte[d.pedido_puesto_id].append({
            'id':d.pk,'producto_id':d.producto_id,'nombre':d.nombre_solicitado,
            'unidad':d.unidad_codigo,'cantidad':str(d.cantidad_solicitada),
            'precio_estimado_centavos':cents(d.precio_estimado_unitario),
            'disponibilidad':d.disponibilidad,
        })
    if quotes is None: quotes=ultima_cotizacion_por_pedido(ids)
    grupos_por_quote=defaultdict(list)
    for grupo in CotizacionPuesto.objects.filter(
            cotizacion_id__in=[q.pk for q in quotes.values()]).select_related('pedido_puesto').order_by('id'):
        grupos_por_quote[grupo.cotizacion_id].append(grupo)
    detalles_por_grupo=defaultdict(list)
    subtotales=defaultdict(Decimal)
    for d in CotizacionDetalle.objects.filter(
            cotizacion_puesto_id__in=[g.pk for v in grupos_por_quote.values() for g in v]).order_by('id'):
        detalles_por_grupo[d.cotizacion_puesto_id].append({
            'pedido_detalle_id':d.pedido_detalle_id,'nombre_final':d.nombre_final,
            'cantidad_real':str(d.cantidad_real),'precio_unitario_centavos':cents(d.precio_unitario),
        })
        subtotales[d.cotizacion_puesto_id]+=d.subtotal
    # Los pagos se validan con lo ya leído: sin volver a pedir cotizaciones.
    confirmados=pagos_confirmados(ids,cargado={'pedidos':pedidos,'quotes':quotes,
        'grupos':[g for v in grupos_por_quote.values() for g in v],'subtotales':subtotales})
    historial_por_pedido=defaultdict(list)
    for h in HistorialEstado.objects.filter(pedido_id__in=ids).order_by('creado_en','id'):
        historial_por_pedido[h.pedido_id].append(
            {'hora':h.creado_en,'texto':h.observacion or h.estado.replace('_',' ').capitalize()})

    resultado=[]
    for pedido in pedidos:
        entrega=entregas.get(pedido.pk)
        ruta=paradas_por_entrega.get(entrega.pk,[]) if entrega else []
        siguiente=next((fila for fila in ruta if fila['recogido_en'] is None),None)
        logistica=None
        if entrega:
            rm=entrega.repartidor_mercado
            disponibles=[fila['pedido_puesto_id'] for fila in ruta if fila['recogido_en'] is None]
            logistica={
                'estado':entrega.estado,
                'repartidor':{
                    'nombre':' '.join(filter(None,[rm.repartidor.nombres,rm.repartidor.apellido_paterno])),
                    'celular':rm.repartidor.celular,
                    'movilidad':rm.movilidad,
                    'placa':rm.placa,
                },
                'turno_pedido_puesto_id':siguiente['pedido_puesto_id'] if siguiente else None,
                'turno_orden':siguiente['orden'] if siguiente else None,
                'puestos_habilitados_recojo':disponibles,
            }
        partes=[{
            'id':parte.pk,'puesto':puesto_payload(parte.puesto),
            'codigo_bolsa':parte.codigo_bolsa,'estado':parte.estado,
            'lista_mandado':parte.lista_mandado,'motivo_rechazo':parte.motivo_rechazo,
            'parada':paradas.get(parte.pk,indice),'detalles':detalles_por_parte[parte.pk],
        } for indice,parte in enumerate(partes_por_pedido[pedido.pk],1)]
        quote=quotes.get(pedido.pk)
        cotizacion=None
        if quote:
            cotizacion={'version':quote.version,'estado':quote.estado,
                        'costo_envio_centavos':cents(quote.costo_envio),'puestos':[{
                            'pedido_puesto_id':grupo.pedido_puesto_id,
                            'tasa_comision':str(grupo.tasa_comision),
                            'nota':grupo.pedido_puesto.nota,
                            'detalles':detalles_por_grupo[grupo.pk],
                        } for grupo in grupos_por_quote[quote.pk]]}
        resultado.append({
            'id':pedido.pk,'codigo':pedido.codigo,'codigo_corto':str(pedido.pk),
            'cliente_nombre':' '.join(filter(None,[pedido.comprador.nombres,pedido.comprador.apellido_paterno])),
            'cliente_celular':pedido.celular_contacto,'mercado_id':pedido.mercado_id,
            'mercado':{'nombre':pedido.mercado.nombre,'direccion':pedido.mercado.direccion,
                       'latitud':pedido.mercado.latitud,'longitud':pedido.mercado.longitud},
            'estado':pedido.estado,'metodo_pago':pedido.metodo_pago,
            'pago_confirmado':pedido.pk in confirmados,
            'pago_metodo':confirmados.get(pedido.pk,{}).get('pago_metodo'),
            'direccion':pedido.direccion_entrega,'referencia':pedido.referencia_entrega,
            'puestos':partes,'costo_envio_centavos':cents(quote.costo_envio if quote else 0),
            'historial':historial_por_pedido[pedido.pk],'codigo_entrega':'','cotizacion':cotizacion,
            'creado_en':pedido.creado_en,'programado_para':pedido.programado_para,
            'logistica':logistica,
        })
    return resultado


def pedido_payload(pedido):
    return pedidos_payload([pedido])[0]


class VendedorPedidosView(APIView):
    def get(self,request):
        puesto=puesto_vendedor_actual(request.user)
        ids=PedidoPuesto.objects.filter(puesto_id=puesto.pk).values_list('pedido_id',flat=True)
        pedidos=Pedido.objects.filter(pk__in=ids).select_related('comprador').order_by('-creado_en','-id')[:100]
        return Response(pedidos_payload(pedidos))


class VendedorPedidoAccionView(APIView):
    @transaction.atomic
    def patch(self,request,pedido_puesto_id):
        puesto=puesto_vendedor_actual(request.user)
        parte_inicial=PedidoPuesto.objects.filter(pk=pedido_puesto_id,puesto_id=puesto.pk).first()
        if parte_inicial is None: raise NotFound('Pedido no encontrado para tu puesto.')
        Pedido.objects.select_for_update().get(pk=parte_inicial.pedido_id)
        parte=PedidoPuesto.objects.select_for_update().filter(
            pk=pedido_puesto_id,puesto_id=puesto.pk).first()
        if parte is None:raise NotFound('Pedido no encontrado para tu puesto.')
        data=validated(s.AccionPedidoPuestoSerializer,request.data)
        accion=data['accion']
        # Vendedor y repartidor pueden confirmar casi al mismo tiempo. Si el
        # repartidor ya registró el recojo, la segunda confirmación es éxito.
        if accion=='entregar' and parte.estado=='recogido':
            return Response({'id':parte.pk,'estado':parte.estado,'ya_registrado':True})
        permitidos={
            'aceptar':({'pendiente'},'aceptado'),
            'rechazar':({'pendiente','aceptado','pesando'},'rechazado'),
            'listo':({'en_preparacion'},'listo'),
            'entregar':({'listo'},'recogido'),
        }
        origenes,destino=permitidos[accion]
        if parte.estado not in origenes:
            raise ValidationError(f'El pedido no permite la acción {accion} en su estado actual.')
        parte.estado=destino
        campos=['estado']
        if accion=='aceptar':parte.aceptado_en=timezone.now();campos.append('aceptado_en')
        if accion=='rechazar':parte.motivo_rechazo=data['motivo'].strip();campos.append('motivo_rechazo')
        if accion=='listo':parte.listo_en=timezone.now();campos.append('listo_en')
        parte.save(update_fields=campos)
        HistorialEstado.objects.create(pedido_id=parte.pedido_id,pedido_puesto_id=parte.pk,
            estado=destino,actor_id=request.user.pk,observacion=f'El puesto marcó el pedido como {destino}.')
        activas=PedidoPuesto.objects.filter(pedido_id=parte.pedido_id).exclude(estado__in=['rechazado','cancelado'])
        pedido=parte.pedido
        if not activas.exists():
            pedido.estado='cancelado'
            comprador_id=pedido.comprador_id
            transaction.on_commit(lambda: notificar_usuarios(
                [comprador_id], 'Pedido cancelado',
                'Ningún puesto pudo preparar tu pedido.', 'pedido_cancelado',
                pedido_id=pedido.pk, ruta='/pedido'))
        elif accion=='listo' and not activas.exclude(estado='listo').exists():
            pedido.estado='listo_para_recojo'
            repartidores=list(RepartidorMercado.objects.filter(
                mercado_id=pedido.mercado_id, autorizado=True, disponible=True,
                fin_en__isnull=True, repartidor__estado='activo',
            ).values_list('repartidor_id',flat=True).distinct())
            transaction.on_commit(lambda: notificar_usuarios(
                repartidores, 'Nueva entrega disponible',
                f'Hay un pedido listo en {pedido.mercado.nombre}.',
                'entrega_disponible', pedido_id=pedido.pk,
                ruta='/repartidor/inicio', sonido=True))
        elif accion=='entregar':
            from .models import Entrega
            entrega=Entrega.objects.filter(pedido_id=parte.pedido_id,estado__in=['aceptada','en_recojo']).first()
            if entrega is None: raise ValidationError('Espera a que un repartidor del mercado acepte el pedido.')
            parada=EntregaParada.objects.filter(entrega_id=entrega.pk,pedido_puesto_id=parte.pk).first()
            if parada is None: raise ValidationError('Tu puesto todavía no figura en la ruta del repartidor.')
            if EntregaParada.objects.filter(entrega_id=entrega.pk,orden__lt=parada.orden,recogido_en__isnull=True).exists():
                raise ValidationError('El repartidor debe recoger primero en los puestos anteriores.')
            if parada.recogido_en is None:
                parada.recogido_en=timezone.now();parada.save(update_fields=['recogido_en'])
            pedido.estado='en_recojo'
        pedido.save(update_fields=['estado'])
        return Response({'id':parte.pk,'estado':parte.estado})


class VendedorDetalleView(APIView):
    def patch(self,request,detalle_id):
        puesto=puesto_vendedor_actual(request.user)
        detalle=PedidoDetalle.objects.select_related('pedido_puesto').filter(
            pk=detalle_id,puesto_id=puesto.pk).first()
        if detalle is None:raise NotFound('Producto del pedido no encontrado.')
        if detalle.pedido_puesto.estado not in ['aceptado','pesando']:
            raise ValidationError('Primero acepta el pedido para revisar sus productos.')
        data=validated(s.DisponibilidadDetalleSerializer,request.data)
        detalle.disponibilidad=data['disponibilidad']
        detalle.save(update_fields=['disponibilidad'])
        if detalle.pedido_puesto.estado=='aceptado':
            detalle.pedido_puesto.estado='pesando'
            detalle.pedido_puesto.save(update_fields=['estado'])
        return Response({'id':detalle.pk,'disponibilidad':detalle.disponibilidad})


class VendedorCotizacionView(APIView):
    @transaction.atomic
    def post(self,request,pedido_puesto_id):
        puesto=puesto_vendedor_actual(request.user)
        parte_inicial=PedidoPuesto.objects.filter(pk=pedido_puesto_id,puesto_id=puesto.pk).first()
        if parte_inicial is None: raise NotFound('Pedido no encontrado para tu puesto.')
        Pedido.objects.select_for_update().get(pk=parte_inicial.pedido_id)
        parte=PedidoPuesto.objects.select_for_update().filter(
            pk=pedido_puesto_id,puesto_id=puesto.pk).first()
        if parte is None:raise NotFound('Pedido no encontrado para tu puesto.')
        if parte.estado not in ['aceptado','pesando']:
            raise ValidationError('Este pedido no está listo para enviar su precio final.')
        data=validated(s.CotizacionVendedorSerializer,request.data)
        detalles={d.pk:d for d in PedidoDetalle.objects.filter(pedido_puesto_id=parte.pk)}
        recibidos={fila['pedido_detalle_id'] for fila in data['detalles']}
        if len(recibidos)!=len(data['detalles']):
            raise ValidationError('No repitas productos en la cotización.')
        esperados={d.pk for d in detalles.values() if d.disponibilidad!='sin_stock'}
        if recibidos!=esperados:
            raise ValidationError('Incluye exactamente todos los productos que sí entregarás.')
        if any(detalles[i].disponibilidad=='pendiente' for i in recibidos):
            raise ValidationError('Revisa la disponibilidad de todos los productos.')
        unidades_enteras=set(UnidadMedida.objects.filter(permite_fraccion=False).values_list('codigo',flat=True))
        for fila in data['detalles']:
            if (detalles[fila['pedido_detalle_id']].unidad_codigo in unidades_enteras
                    and fila['cantidad_real']!=fila['cantidad_real'].to_integral_value()):
                raise ValidationError('Usa cantidades enteras para unidades y atados.')
        quote=Cotizacion.objects.select_for_update().filter(
            pedido_id=parte.pedido_id,estado='borrador').order_by('-version').first()
        if quote is None:
            version=(Cotizacion.objects.filter(pedido_id=parte.pedido_id).aggregate(
                mayor=Max('version'))['mayor'] or 0)+1
            quote=Cotizacion.objects.create(pedido_id=parte.pedido_id,version=version,
                                             estado='borrador',costo_envio=5,ganancia_repartidor=5)
        grupo,_=CotizacionPuesto.objects.get_or_create(
            cotizacion_id=quote.pk,pedido_id=parte.pedido_id,pedido_puesto_id=parte.pk)
        CotizacionDetalle.objects.filter(cotizacion_puesto_id=grupo.pk).delete()
        for fila in data['detalles']:
            detalle=detalles[fila['pedido_detalle_id']]
            CotizacionDetalle.objects.create(
                cotizacion_puesto_id=grupo.pk,pedido_puesto_id=parte.pk,
                pedido_detalle_id=detalle.pk,nombre_final=fila['nombre_final'].strip(),
                producto_final_id=detalle.producto_id,puesto_id=puesto.pk,
                unidad_codigo=detalle.unidad_codigo,cantidad_real=fila['cantidad_real'],
                precio_unitario=fila['precio_unitario'])
        parte.estado='pesado'
        parte.nota=data.get('nota','').strip() or None
        parte.save(update_fields=['estado','nota'])
        activas=PedidoPuesto.objects.filter(pedido_id=parte.pedido_id).exclude(
            estado__in=['rechazado','cancelado'])
        cotizadas=set(CotizacionPuesto.objects.filter(cotizacion_id=quote.pk).values_list(
            'pedido_puesto_id',flat=True))
        if set(activas.values_list('id',flat=True))==cotizadas:
            quote.estado='enviada';quote.save(update_fields=['estado'])
            Pedido.objects.filter(pk=parte.pedido_id).update(estado='esperando_confirmacion')
            comprador_id=parte.pedido.comprador_id
            transaction.on_commit(lambda: notificar_usuarios(
                [comprador_id], 'Precio final listo',
                'Tus vendedores terminaron de pesar. Revisa el precio final.',
                'precio_final', pedido_id=parte.pedido_id, ruta='/pedido'))
        return Response({'id':quote.pk,'estado':quote.estado},status=201)

class CarritoView(APIView):
    def get(self,request):
        return Response(cart_payload(request.user))

class CarritoItemsView(APIView):
    def post(self,request):
        data=validated(s.ItemSerializer,request.data)
        return Response(put_item(request.user,data['producto_id'],data['cantidad']))

class CarritoItemView(APIView):
    def patch(self,request,item_id):
        data=validated(s.CantidadSerializer,request.data)
        return Response(change_item(request.user,item_id,data['cantidad']))
    def delete(self,request,item_id):
        return Response(change_item(request.user,item_id))

class DireccionesView(APIView):
    def get(self,request):
        require_buyer(request.user)
        return Response(list(Direccion.objects.filter(comprador_id=request.user.pk,activa=True).values(
            'id','etiqueta','direccion','referencia','principal')))
    def post(self,request):
        require_buyer(request.user)
        data=validated(s.DireccionSerializer,request.data)
        with transaction.atomic():
            lock_user(request.user)
            if data['principal']:
                Direccion.objects.filter(comprador_id=request.user.pk,principal=True,activa=True).update(principal=False)
            row=Direccion.objects.create(comprador_id=request.user.pk,**data)
        return Response({'id':row.pk,'direccion':row.direccion},status=201)

class PedidosView(APIView):
    def get(self,request):
        require_buyer(request.user)
        return Response(list(Pedido.objects.filter(comprador_id=request.user.pk).order_by('-id').values('id','codigo','estado','metodo_pago')[:100]))
    def post(self,request):
        data=validated(s.PedidoSerializer,request.data)
        order=checkout(request.user,data['direccion_id'],data['metodo_pago'])
        return Response({'id':order.pk,'codigo':order.codigo,'estado':order.estado,
                         'detail':'Pedido creado. El casero debe pesar y enviar la cotización final.'},status=201)

class PedidoView(APIView):
    def get(self,request,order_id):
        require_buyer(request.user)
        try:order=Pedido.objects.get(pk=order_id,comprador_id=request.user.pk)
        except Pedido.DoesNotExist:raise NotFound('Pedido no encontrado.')
        quotes=[]
        for quote in Cotizacion.objects.filter(pedido_id=order.pk).order_by('-version'):
            total=None
            if quote.estado in ['enviada','aceptada']:
                total=cents(quote_total(quote))
            quotes.append({'id':quote.pk,'version':quote.version,'estado':quote.estado,'total_centavos':total})
        return Response({'id':order.pk,'codigo':order.codigo,'estado':order.estado,
                         'metodo_pago':order.metodo_pago,'cotizaciones':quotes})

class RecomendacionesView(APIView):
    """RF-20: primero los caseros donde más compra el cliente, luego los mejor calificados."""
    def get(self,request):
        require_buyer(request.user)
        puestos=Puesto.objects.filter(estado='activo',mercado__estado='activo').select_related('vendedor','categoria')
        productos=PedidoDetalle.objects.filter(pedido_puesto__pedido__comprador_id=request.user.pk,
            producto__activo=True).exclude(pedido_puesto__estado__in=['rechazado','cancelado'])
        mercado_id=request.query_params.get('mercado_id')
        if mercado_id:
            if not mercado_id.isdecimal():raise ValidationError('El filtro debe ser entero.')
            puestos=puestos.filter(mercado_id=int(mercado_id))
            productos=productos.filter(producto__puesto__mercado_id=int(mercado_id))
        puestos=list(puestos)
        compras={r['puesto_id']:r['n'] for r in PedidoPuesto.objects.filter(
            pedido__comprador_id=request.user.pk,puesto_id__in=[p.pk for p in puestos]).exclude(
            estado__in=['rechazado','cancelado']).values('puesto_id').annotate(n=Count('id'))}
        resenas={r['pedido_puesto__puesto_id']:(r['prom'],r['n']) for r in ResenaPuesto.objects.filter(
            pedido_puesto__puesto_id__in=[p.pk for p in puestos]).values('pedido_puesto__puesto_id').annotate(
            prom=Avg('estrellas'),n=Count('id'))}
        def orden(p):
            prom,n=resenas.get(p.pk,(0,0))
            return (-compras.get(p.pk,0),not p.abierto,-(prom or 0),-n,p.nombre)
        top=sorted(puestos,key=orden)[:5]
        veces={r['producto_id']:r['n'] for r in productos.values('producto_id').annotate(n=Count('id')).order_by('-n','producto_id')[:5]}
        repetidos=sorted(Producto.objects.filter(pk__in=veces).select_related('puesto__vendedor','puesto__categoria'),
                         key=lambda p:-veces[p.pk])
        return Response({
            'puestos':[{**puesto_payload(p),'calificacion':round(float(resenas.get(p.pk,(0,0))[0] or 0),1),
                        'resenas':resenas.get(p.pk,(0,0))[1],'compras':compras.get(p.pk,0)} for p in top],
            # Con su puesto: la app los agrega a la canasta en un toque ("Lo que siempre pides").
            'productos':[{**producto_payload(p),'veces':veces[p.pk],'puesto':puesto_payload(p.puesto)} for p in repetidos]})

class VolverAPedirView(APIView):
    """Pone en la canasta los productos de un pedido anterior que sigan disponibles."""
    @transaction.atomic
    def post(self,request,order_id):
        require_buyer(request.user)
        lock_user(request.user)
        pedido=Pedido.objects.filter(pk=order_id,comprador_id=request.user.pk).first()
        if pedido is None:raise NotFound('Pedido no encontrado.')
        carrito=Carrito.objects.filter(comprador_id=request.user.pk,estado='abierto').first()
        if carrito and carrito.mercado_id!=pedido.mercado_id and CarritoItem.objects.filter(carrito_puesto__carrito_id=carrito.pk).exists():
            raise ValidationError('Tu canasta tiene productos de otro mercado. Vacíala para volver a pedir.')
        if carrito and carrito.mercado_id!=pedido.mercado_id:
            carrito.estado='abandonado';carrito.save(update_fields=['estado'])
            carrito=None
        agregados,omitidos=[],[]
        for d in PedidoDetalle.objects.filter(pedido_puesto__pedido_id=pedido.pk).exclude(
                pedido_puesto__estado__in=['rechazado','cancelado']).select_related('producto__puesto__mercado').order_by('id'):
            try:
                if d.producto is None:raise ValidationError('Era un producto de la lista de mandado.')
                carrito=guardar_item(request.user,d.producto,d.cantidad_solicitada,cart=carrito)
                agregados.append(d.nombre_solicitado)
            except ValidationError:
                omitidos.append(d.nombre_solicitado)
        return Response({'agregados':agregados,'omitidos':omitidos,'carrito':cart_payload(request.user,cart=carrito,verificado=True)})

class AceptarCotizacionView(APIView):
    def post(self,request,order_id,quote_id):
        quote=accept_quote(request.user,order_id,quote_id)
        total=getattr(quote,'total_calculado',None)
        if total is None: total=quote_total(quote)
        return Response({'id':quote.pk,'estado':quote.estado,'total_centavos':cents(total)})

class PagoView(APIView):
    throttle_classes=[ScopedRateThrottle]
    throttle_scope='pago'
    def post(self,request):
        data=validated(s.PagoSerializer,request.data)
        result,status=pay_order(request.user,data)
        return Response(result,status=status)

class CancelarPedidoView(APIView):
    def post(self,request,order_id):
        from .services import cancel_order
        order=cancel_order(request.user,order_id)
        return Response({'id':order.pk,'estado':order.estado})
