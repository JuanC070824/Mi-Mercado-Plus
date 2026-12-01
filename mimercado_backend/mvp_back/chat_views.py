from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Entrega, HistorialEstado, Mensaje, Pedido, PedidoPuesto
from .notificaciones import notificar_usuarios


FINALES = ['entregado', 'cancelado']
LIMITE_TEXTO = 300

PREDEFINIDOS = {
    'comprador_vendedor': [
        '¿Tienen todos los productos?',
        '¿Cuánto falta para que esté listo?',
        'Gracias por avisarme.',
    ],
    'vendedor': [
        'Ya estoy pesando tu pedido',
        'No tengo un producto, ¿te ofrezco otro?',
        'Tu pedido sale en 10 minutos',
    ],
    'comprador_repartidor': [
        '¿En cuánto tiempo llegas?',
        'Estoy atento a tu llegada.',
        'Te espero en la dirección indicada.',
    ],
    'repartidor': [
        'Estoy recogiendo tus productos en el mercado.',
        'Ya voy en camino a tu dirección.',
        'Ya llegué a tu dirección.',
    ],
}


def _nombre(usuario):
    return ' '.join(filter(None, [usuario.nombres, usuario.apellido_paterno]))


def _cierre(pedido):
    if pedido.estado not in FINALES:
        return None
    historial = HistorialEstado.objects.filter(
        pedido_id=pedido.pk, estado=pedido.estado
    ).order_by('-creado_en', '-id').first()
    return historial.creado_en if historial else pedido.creado_en


def _limpiar_vencidos():
    limite = timezone.now() - timedelta(hours=24)
    ids = HistorialEstado.objects.filter(
        estado__in=FINALES, creado_en__lt=limite
    ).values_list('pedido_id', flat=True)
    Mensaje.objects.filter(pedido_id__in=ids).delete()


def _contexto(request, order_id):
    pedido = Pedido.objects.select_related('comprador').filter(pk=order_id).first()
    if pedido is None:
        raise NotFound('Pedido no encontrado.')

    partes = list(PedidoPuesto.objects.filter(pedido_id=pedido.pk).exclude(
        estado__in=['rechazado', 'cancelado']
    ).select_related('puesto__vendedor'))
    vendedores = {}
    for parte in partes:
        usuario = parte.puesto.vendedor
        dato = vendedores.setdefault(usuario.pk, {'usuario': usuario, 'puestos': []})
        dato['puestos'].append(parte.puesto.nombre)

    entrega = Entrega.objects.filter(pedido_id=pedido.pk).exclude(
        estado__in=['rechazada', 'cancelada']
    ).select_related('repartidor_mercado__repartidor').order_by('-id').first()
    repartidor = entrega.repartidor_mercado.repartidor if entrega else None
    user = request.user
    es_comprador = user.pk == pedido.comprador_id
    es_vendedor = user.pk in vendedores
    es_repartidor = repartidor is not None and user.pk == repartidor.pk
    if not (es_comprador or es_vendedor or es_repartidor):
        raise PermissionDenied('No participas en este pedido.')
    return pedido, vendedores, repartidor, es_comprador, es_vendedor, es_repartidor


def _contactos(pedido, vendedores, repartidor, user, es_comprador, es_vendedor):
    if es_comprador:
        resultado = [{
            'usuario': dato['usuario'],
            'tipo': 'vendedor',
            'titulo': ' · '.join(dato['puestos']),
            'predefinidos': PREDEFINIDOS['comprador_vendedor'],
        } for dato in vendedores.values()]
        if repartidor is not None:
            resultado.append({
                'usuario': repartidor,
                'tipo': 'repartidor',
                'titulo': _nombre(repartidor),
                'predefinidos': PREDEFINIDOS['comprador_repartidor'],
            })
        return resultado
    return [{
        'usuario': pedido.comprador,
        'tipo': 'comprador',
        'titulo': _nombre(pedido.comprador),
        'predefinidos': PREDEFINIDOS['vendedor' if es_vendedor else 'repartidor'],
    }]


class PedidoChatView(APIView):
    def get(self, request, order_id):
        _limpiar_vencidos()
        pedido, vendedores, repartidor, es_comprador, es_vendedor, _ = _contexto(request, order_id)
        cierre = _cierre(pedido)
        expira = cierre + timedelta(hours=24) if cierre else None
        if expira is not None and expira <= timezone.now():
            Mensaje.objects.filter(pedido_id=pedido.pk).delete()
            return Response({'activo': False, 'vencido': True, 'conversaciones': []})

        contactos = _contactos(pedido, vendedores, repartidor, request.user, es_comprador, es_vendedor)
        ids = [c['usuario'].pk for c in contactos]
        Mensaje.objects.filter(
            pedido_id=pedido.pk, destinatario_id=request.user.pk,
            remitente_id__in=ids, leido_en__isnull=True,
        ).update(leido_en=timezone.now())
        mensajes = list(Mensaje.objects.filter(pedido_id=pedido.pk).filter(
            remitente_id__in=[request.user.pk, *ids],
            destinatario_id__in=[request.user.pk, *ids],
        ).order_by('enviado_en', 'id'))
        conversaciones = []
        for contacto in contactos:
            usuario = contacto['usuario']
            propios = [m for m in mensajes if {
                m.remitente_id, m.destinatario_id
            } == {request.user.pk, usuario.pk}]
            conversaciones.append({
                'tipo': contacto['tipo'],
                'usuario_id': usuario.pk,
                'nombre': contacto['titulo'],
                'predefinidos': contacto['predefinidos'],
                'mensajes': [{
                    'id': m.pk,
                    'texto': m.texto,
                    'propio': m.remitente_id == request.user.pk,
                    'enviado_en': m.enviado_en,
                    'leido': m.leido_en is not None,
                } for m in propios],
            })
        return Response({
            'activo': cierre is None,
            'vencido': False,
            'expira_en': expira,
            'conversaciones': conversaciones,
        })

    @transaction.atomic
    def post(self, request, order_id):
        _limpiar_vencidos()
        pedido, vendedores, repartidor, es_comprador, es_vendedor, _ = _contexto(request, order_id)
        if pedido.estado in FINALES:
            raise ValidationError('El chat se cerró porque el pedido ya terminó.')
        destinatario_id = request.data.get('destinatario_id')
        if not isinstance(destinatario_id, int) or isinstance(destinatario_id, bool):
            raise ValidationError('Selecciona una conversación válida.')
        contactos = _contactos(pedido, vendedores, repartidor, request.user, es_comprador, es_vendedor)
        permitidos = {c['usuario'].pk for c in contactos}
        if destinatario_id not in permitidos:
            raise PermissionDenied('No puedes enviar mensajes a esa persona en este pedido.')
        texto = request.data.get('texto')
        if not isinstance(texto, str) or not texto.strip():
            raise ValidationError('Escribe un mensaje.')
        texto = texto.strip()
        if len(texto) > LIMITE_TEXTO:
            raise ValidationError(f'El mensaje admite hasta {LIMITE_TEXTO} caracteres.')
        mensaje = Mensaje.objects.create(
            pedido_id=pedido.pk,
            remitente_id=request.user.pk,
            destinatario_id=destinatario_id,
            texto=texto,
        )
        destinatario = destinatario_id
        remitente = _nombre(request.user)
        tipo_destinatario = next(
            c['tipo'] for c in contactos if c['usuario'].pk == destinatario_id)
        ruta = (
            f'/casero/inicio/pedido/{pedido.pk}' if tipo_destinatario == 'vendedor'
            else '/repartidor/ruta' if tipo_destinatario == 'repartidor'
            else '/pedido'
        )
        transaction.on_commit(lambda: notificar_usuarios(
            [destinatario], f'Nuevo mensaje de {remitente}',
            'Abre MiMercado+ para leerlo.',
            'mensaje_chat', pedido_id=pedido.pk, ruta=ruta))
        return Response({
            'id': mensaje.pk,
            'texto': mensaje.texto,
            'propio': True,
            'enviado_en': mensaje.enviado_en,
            'leido': False,
        }, status=201)
