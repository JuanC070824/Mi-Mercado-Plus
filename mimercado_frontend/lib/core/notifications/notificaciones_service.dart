import 'dart:async';
import 'dart:convert';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:http/http.dart' as http;

import '../config/api_config.dart';
import '../state/sesion_state.dart';
import 'notificaciones_config.dart';

@pragma('vm:entry-point')
Future<void> manejarNotificacionEnSegundoPlano(RemoteMessage mensaje) async {
  await Firebase.initializeApp();
}

class NotificacionesService {
  NotificacionesService._();
  static final instancia = NotificacionesService._();

  final _locales = FlutterLocalNotificationsPlugin();
  StreamSubscription<String>? _registro;
  String? _dispositivoActual;
  bool _inicializado = false;
  bool _sesionActiva = false;

  /// El router asigna este callback para abrir la pantalla indicada al tocar.
  void Function(String ruta)? alAbrirRuta;

  bool get compatible =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  bool get _bindingDisponible {
    try {
      WidgetsBinding.instance;
      return true;
    } catch (_) {
      return false;
    }
  }

  Future<void> inicializar() async {
    if (!compatible || _inicializado || !_bindingDisponible) {
      return;
    }
    try {
      await Firebase.initializeApp();
      FirebaseMessaging.onBackgroundMessage(manejarNotificacionEnSegundoPlano);
      await _locales.initialize(
        settings: const InitializationSettings(
          android: AndroidInitializationSettings('ic_notification'),
        ),
        onDidReceiveNotificationResponse: (respuesta) {
          final ruta = respuesta.payload;
          if (ruta != null && ruta.startsWith('/')) {
            alAbrirRuta?.call(ruta);
          }
        },
      );
      final android = _locales
          .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin
          >();
      await android?.createNotificationChannel(
        const AndroidNotificationChannel(
          NotificacionesConfig.canalSonido,
          'Avisos importantes',
          description: 'Pedidos nuevos, entregas disponibles y llegada.',
          importance: Importance.high,
          playSound: true,
          enableVibration: true,
        ),
      );
      await android?.createNotificationChannel(
        const AndroidNotificationChannel(
          NotificacionesConfig.canalSilencioso,
          'Actualizaciones del pedido',
          description: 'Precio, ruta, cancelaciones y mensajes.',
          importance: Importance.defaultImportance,
          playSound: false,
          enableVibration: false,
        ),
      );
      FirebaseMessaging.onMessage.listen(_mostrarEnPrimerPlano);
      FirebaseMessaging.onMessageOpenedApp.listen(_abrirMensaje);
      _registro = FirebaseMessaging.instance.onRegistered.listen((token) {
        _dispositivoActual = token;
        if (_sesionActiva) {
          unawaited(_registrarToken(token));
        }
      });
      _inicializado = true;
    } catch (error) {
      debugPrint('Firebase no pudo inicializarse: $error');
    }
  }

  Future<void> activarParaSesion() async {
    if (!compatible) {
      return;
    }
    await inicializar();
    if (!_inicializado) {
      return;
    }
    _sesionActiva = true;
    await FirebaseMessaging.instance.requestPermission(
      alert: true,
      badge: true,
      sound: true,
    );
    final android = _locales
        .resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin
        >();
    await android?.requestNotificationsPermission();
    await FirebaseMessaging.instance.register();
    final inicial = await FirebaseMessaging.instance.getInitialMessage();
    if (inicial != null) {
      _abrirMensaje(inicial);
    }
  }

  Future<void> desactivarSesion() async {
    _sesionActiva = false;
    if (!compatible || !_inicializado) {
      return;
    }
    final tokenSesion = SesionState.token;
    final dispositivo = _dispositivoActual;
    if (tokenSesion == null || dispositivo == null) {
      return;
    }
    try {
      await http
          .delete(
            ApiConfig.uri('/api/notificaciones/dispositivo/'),
            headers: {
              'Authorization': 'Bearer $tokenSesion',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({'token': dispositivo}),
          )
          .timeout(const Duration(seconds: 8));
      await FirebaseMessaging.instance.unregister();
      _dispositivoActual = null;
    } catch (_) {
      // Cerrar sesión no debe quedar bloqueado por la red.
    }
  }

  Future<void> _registrarToken(String token) async {
    final sesion = SesionState.token;
    if (sesion == null) {
      return;
    }
    try {
      await http
          .post(
            ApiConfig.uri('/api/notificaciones/dispositivo/'),
            headers: {
              'Authorization': 'Bearer $sesion',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({'token': token}),
          )
          .timeout(const Duration(seconds: 8));
    } catch (error) {
      debugPrint('No se registró el dispositivo para notificaciones: $error');
    }
  }

  Future<void> _mostrarEnPrimerPlano(RemoteMessage mensaje) async {
    final notificacion = mensaje.notification;
    if (notificacion == null) {
      return;
    }
    final audible =
        mensaje.data['sonido'] == 'true' ||
        mensaje.notification?.android?.channelId ==
            NotificacionesConfig.canalSonido;
    final canal = audible
        ? NotificacionesConfig.canalSonido
        : NotificacionesConfig.canalSilencioso;
    await _locales.show(
      id: mensaje.messageId.hashCode,
      title: notificacion.title,
      body: notificacion.body,
      notificationDetails: NotificationDetails(
        android: AndroidNotificationDetails(
          canal,
          audible ? 'Avisos importantes' : 'Actualizaciones del pedido',
          channelDescription: audible
              ? 'Pedidos nuevos, entregas disponibles y llegada.'
              : 'Precio, ruta, cancelaciones y mensajes.',
          importance: audible ? Importance.high : Importance.defaultImportance,
          priority: audible ? Priority.high : Priority.defaultPriority,
          playSound: audible,
          enableVibration: audible,
          icon: 'ic_notification',
          largeIcon: const DrawableResourceAndroidBitmap('ic_launcher'),
          color: const Color(0xFF1B679B),
          tag:
              '${mensaje.data['tipo']}_${mensaje.data['pedido_id'] ?? 'general'}',
        ),
      ),
      payload: mensaje.data['ruta'],
    );
  }

  void _abrirMensaje(RemoteMessage mensaje) {
    final ruta = mensaje.data['ruta'];
    if (ruta is String && ruta.startsWith('/')) {
      alAbrirRuta?.call(ruta);
    }
  }

  Future<void> dispose() async {
    await _registro?.cancel();
  }
}
