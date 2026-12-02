"""Envío de notificaciones FCM sin bloquear las operaciones del pedido."""
import json
import logging
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from django.db import DatabaseError, close_old_connections

from push_notifications.models import DispositivoPush
from .models import Usuario


logger = logging.getLogger(__name__)
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='fcm')

# Los nombres coinciden con los canales creados por Flutter. Para cambiar el
# sonido en el futuro se crea un canal nuevo en ambos lados (Android conserva
# la configuración de canales ya instalados).
CANAL_SONIDO = 'mimercado_urgentes_v1'
CANAL_SILENCIOSO = 'mimercado_silenciosas_v1'


def _app_firebase():
    try:
        import firebase_admin
        from firebase_admin import credentials
    except ImportError:
        logger.warning('firebase-admin no está instalado; se omitió el aviso push.')
        return None
    if firebase_admin._apps:
        return firebase_admin.get_app()
    raw = os.getenv('FIREBASE_SERVICE_ACCOUNT_JSON', '').strip()
    archivo = os.getenv('FIREBASE_SERVICE_ACCOUNT_FILE', '').strip()
    try:
        if raw:
            return firebase_admin.initialize_app(credentials.Certificate(json.loads(raw)))
        if archivo:
            return firebase_admin.initialize_app(credentials.Certificate(archivo))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        logger.error(
            'Las credenciales de Firebase no son válidas. tipo_error=%s',
            exc.__class__.__name__,
        )
        return None
    logger.info('Firebase no está configurado en este servidor; se omitió el aviso push.')
    return None


def _enviar(usuario_ids, titulo, cuerpo, tipo, pedido_id=None, ruta=None, sonido=False):
    close_old_connections()
    try:
        app = _app_firebase()
        if app is None:
            return
        from firebase_admin import messaging

        ids = list({int(x) for x in usuario_ids if x})
        if not ids:
            logger.info('FCM omitido: destinatarios=0 tipo=%s', tipo)
            return
        preferencias = dict(Usuario.objects.filter(pk__in=ids).values_list('id', 'sonido'))
        filas = list(DispositivoPush.objects.filter(
            usuario_id__in=ids, activo=True,
        ).values_list('token', 'usuario_id'))
        logger.info(
            'FCM preparado: destinatarios=%d dispositivos=%d tipo=%s',
            len(ids), len(filas), tipo,
        )
        grupos = {True: [], False: []}
        for token, usuario_id in filas:
            audible = bool(sonido and preferencias.get(usuario_id, True))
            grupos[audible].append(token)
        datos = {'tipo': tipo}
        if pedido_id is not None:
            datos['pedido_id'] = str(pedido_id)
        if ruta:
            datos['ruta'] = ruta
        total_exitosos = 0
        total_fallidos = 0
        total_desactivados = 0
        tipos_error = Counter()
        for audible, tokens in grupos.items():
            for inicio in range(0, len(tokens), 500):
                lote = tokens[inicio:inicio + 500]
                mensaje = messaging.MulticastMessage(
                    tokens=lote,
                    notification=messaging.Notification(title=titulo, body=cuerpo),
                    data={**datos, 'sonido': str(audible).lower()},
                    android=messaging.AndroidConfig(
                        priority='high' if audible else 'normal',
                        notification=messaging.AndroidNotification(
                            channel_id=CANAL_SONIDO if audible else CANAL_SILENCIOSO,
                            sound='default' if audible else None,
                            icon='ic_notification',
                            color='#1B679B',
                            tag=f'{tipo}_{pedido_id or "general"}',
                        ),
                    ),
                )
                respuesta = messaging.send_each_for_multicast(mensaje, app=app)
                total_exitosos += sum(
                    1 for resultado in respuesta.responses if resultado.success
                )
                fallidos = [
                    resultado for resultado in respuesta.responses
                    if not resultado.success
                ]
                total_fallidos += len(fallidos)
                tipos_error.update(
                    resultado.exception.__class__.__name__
                    if resultado.exception is not None else 'ErrorDesconocido'
                    for resultado in fallidos
                )
                invalidos = [
                    token for token, resultado in zip(lote, respuesta.responses)
                    if not resultado.success and resultado.exception is not None
                    and resultado.exception.__class__.__name__ in {
                        'UnregisteredError', 'SenderIdMismatchError'
                    }
                ]
                if invalidos:
                    total_desactivados += DispositivoPush.objects.filter(
                        token__in=invalidos,
                    ).update(activo=False)
        if tipos_error:
            resumen_errores = ','.join(
                f'{nombre}:{cantidad}'
                for nombre, cantidad in sorted(tipos_error.items())
            )
            logger.warning('FCM fallos por tipo: %s', resumen_errores)
        logger.info(
            'FCM resultado: dispositivos=%d exitosos=%d fallidos=%d '
            'desactivados=%d tipo=%s',
            len(filas), total_exitosos, total_fallidos,
            total_desactivados, tipo,
        )
    except DatabaseError as exc:
        logger.error(
            'Falta aplicar la migración de dispositivos push. tipo_error=%s',
            exc.__class__.__name__,
        )
    except Exception as exc:
        # Una caída de Firebase nunca debe impedir comprar, vender o repartir.
        logger.error(
            'No se pudo enviar una notificación FCM. tipo_error=%s',
            exc.__class__.__name__,
        )
    finally:
        close_old_connections()


def notificar_usuarios(usuario_ids, titulo, cuerpo, tipo, *, pedido_id=None, ruta=None, sonido=False):
    """Programa el envío en segundo plano; la operación HTTP no espera a FCM."""
    _executor.submit(
        _enviar, list(usuario_ids), titulo, cuerpo, tipo, pedido_id, ruta, sonido,
    )
