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

enum _ResultadoRegistro { exitoso, reintentar, detener }

class NotificacionesService with WidgetsBindingObserver {
  NotificacionesService._();
  static final instancia = NotificacionesService._();

  final _locales = FlutterLocalNotificationsPlugin();
  StreamSubscription<String>? _registro;
  String? _dispositivoActual;
  bool _inicializado = false;
  bool _sesionActiva = false;
  DateTime? _ultimoRegistroExitoso;

  static const _maxIntentosRegistro = 3;
  static const _revalidarRegistroCada = Duration(minutes: 5);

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
      _registro = FirebaseMessaging.instance.onRegistered.listen(
        (token) {
          _dispositivoActual = token;
          if (_sesionActiva) {
            unawaited(_registrarConReintentos(token));
          }
        },
        onError: (Object error) {
          debugPrint('Firebase no pudo registrar este dispositivo: $error');
        },
      );
      WidgetsBinding.instance.addObserver(this);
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
    try {
      final permiso = await FirebaseMessaging.instance.requestPermission(
        alert: true,
        badge: true,
        sound: true,
      );
      if (permiso.authorizationStatus == AuthorizationStatus.denied) {
        debugPrint(
          'El dispositivo no se registró: el permiso de notificaciones fue denegado.',
        );
        return;
      }
      final android = _locales
          .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin
          >();
      final permisoAndroid = await android?.requestNotificationsPermission();
      if (permisoAndroid == false) {
        debugPrint(
          'El dispositivo no se registró: Android bloqueó las notificaciones.',
        );
        return;
      }

      // onRegistered entrega el identificador también cuando la instalación ya
      // estaba registrada. El listener se configura antes de llegar aquí.
      await FirebaseMessaging.instance.register();
      final dispositivo = _dispositivoActual;
      if (dispositivo != null) {
        await _registrarConReintentos(dispositivo);
      }
      final inicial = await FirebaseMessaging.instance.getInitialMessage();
      if (inicial != null) {
        _abrirMensaje(inicial);
      }
    } catch (error) {
      debugPrint('No se pudieron activar las notificaciones: $error');
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed && _sesionActiva) {
      unawaited(_revalidarRegistro());
    }
  }

  Future<void> _revalidarRegistro() async {
    try {
      final dispositivo = _dispositivoActual;
      if (dispositivo == null) {
        await FirebaseMessaging.instance.register();
        return;
      }
      final ultimo = _ultimoRegistroExitoso;
      if (ultimo == null ||
          DateTime.now().difference(ultimo) >= _revalidarRegistroCada) {
        await _registrarConReintentos(dispositivo);
      }
    } catch (error) {
      debugPrint(
        'No se pudo revalidar el dispositivo de notificaciones: $error',
      );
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
      _ultimoRegistroExitoso = null;
    } catch (error) {
      // Cerrar sesión no debe quedar bloqueado por la red.
      debugPrint('No se pudo retirar el dispositivo de notificaciones: $error');
    }
  }

  Future<void> _registrarConReintentos(String dispositivo) async {
    for (var intento = 1; intento <= _maxIntentosRegistro; intento++) {
      if (!_sesionActiva || dispositivo != _dispositivoActual) {
        return;
      }
      final resultado = await _registrarDispositivo(dispositivo, intento);
      if (resultado == _ResultadoRegistro.exitoso) {
        _ultimoRegistroExitoso = DateTime.now();
        return;
      }
      if (resultado == _ResultadoRegistro.detener ||
          intento == _maxIntentosRegistro) {
        return;
      }
      await Future<void>.delayed(
        intento == 1
            ? const Duration(milliseconds: 400)
            : const Duration(seconds: 1),
      );
    }
  }

  Future<_ResultadoRegistro> _registrarDispositivo(
    String dispositivo,
    int intento,
  ) async {
    final sesion = SesionState.token;
    if (sesion == null) {
      debugPrint('No se registró el dispositivo: no hay una sesión activa.');
      return _ResultadoRegistro.detener;
    }
    try {
      final respuesta = await http
          .post(
            ApiConfig.uri('/api/notificaciones/dispositivo/'),
            headers: {
              'Authorization': 'Bearer $sesion',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({'token': dispositivo}),
          )
          .timeout(const Duration(seconds: 8));
      if (respuesta.statusCode >= 200 && respuesta.statusCode < 300) {
        return _ResultadoRegistro.exitoso;
      }
      debugPrint(
        'El backend rechazó el registro de notificaciones '
        '(HTTP ${respuesta.statusCode}).',
      );
      if (respuesta.statusCode == 408 ||
          respuesta.statusCode == 429 ||
          respuesta.statusCode >= 500) {
        return _ResultadoRegistro.reintentar;
      }
      return _ResultadoRegistro.detener;
    } catch (error) {
      debugPrint(
        'No se registró el dispositivo para notificaciones '
        '(intento $intento de $_maxIntentosRegistro): $error',
      );
      return _ResultadoRegistro.reintentar;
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
    WidgetsBinding.instance.removeObserver(this);
    await _registro?.cancel();
  }
}
