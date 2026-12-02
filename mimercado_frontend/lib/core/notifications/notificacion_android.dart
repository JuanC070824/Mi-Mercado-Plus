import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';

import 'notificaciones_config.dart';

/// Construye los detalles de presentación sin invocar APIs nativas, de modo
/// que el canal audible y el silencioso puedan probarse automáticamente.
AndroidNotificationDetails detallesNotificacionAndroid({
  required bool audible,
  required String tag,
}) => AndroidNotificationDetails(
  audible
      ? NotificacionesConfig.canalSonido
      : NotificacionesConfig.canalSilencioso,
  audible ? 'Avisos importantes' : 'Actualizaciones del pedido',
  channelDescription: audible
      ? 'Pedidos nuevos, entregas disponibles y llegada.'
      : 'Precio, ruta, cancelaciones y mensajes.',
  importance: audible ? Importance.high : Importance.defaultImportance,
  priority: audible ? Priority.high : Priority.defaultPriority,
  playSound: audible,
  enableVibration: audible,
  icon: 'ic_notification',
  largeIcon: const DrawableResourceAndroidBitmap('ic_launcher_foreground'),
  color: const Color(0xFF1B679B),
  tag: tag,
);
