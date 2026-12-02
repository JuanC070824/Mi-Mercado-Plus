import 'dart:convert';

import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mimercado_frontend/core/notifications/notificacion_android.dart';
import 'package:mimercado_frontend/core/notifications/notificaciones_config.dart';
import 'package:mimercado_frontend/core/notifications/registro_dispositivo_push.dart';

void main() {
  const dispositivo = 'fid-de-prueba-12345678901234567890';
  const sesion = 'sesion-de-prueba';

  test('registra el dispositivo cuando el backend responde 200', () async {
    var solicitudes = 0;
    final registro = RegistroDispositivoPush(
      baseUrl: 'https://api.example.test',
      client: MockClient((request) async {
        solicitudes++;
        expect(request.url.path, '/api/notificaciones/dispositivo/');
        expect(request.headers['Authorization'], 'Bearer $sesion');
        expect(jsonDecode(request.body), {'token': dispositivo});
        return http.Response('{"registrado":true}', 200);
      }),
      esperar: (_) async {},
      registrarEvento: (_) {},
    );

    expect(
      await registro.registrar(dispositivo: dispositivo, sesion: sesion),
      isTrue,
    );
    expect(solicitudes, 1);
    registro.dispose();
  });

  test('una respuesta 401 se informa y no se reintenta', () async {
    var solicitudes = 0;
    final eventos = <String>[];
    final registro = RegistroDispositivoPush(
      baseUrl: 'https://api.example.test',
      client: MockClient((_) async {
        solicitudes++;
        return http.Response('{}', 401);
      }),
      esperar: (_) async {},
      registrarEvento: eventos.add,
    );

    expect(
      await registro.registrar(dispositivo: dispositivo, sesion: sesion),
      isFalse,
    );
    expect(solicitudes, 1);
    expect(eventos.single, contains('HTTP 401'));
    registro.dispose();
  });

  test('una respuesta 500 se reintenta hasta el límite', () async {
    var solicitudes = 0;
    var esperas = 0;
    final registro = RegistroDispositivoPush(
      baseUrl: 'https://api.example.test',
      client: MockClient((_) async {
        solicitudes++;
        return http.Response('{}', 500);
      }),
      esperar: (_) async => esperas++,
      registrarEvento: (_) {},
    );

    expect(
      await registro.registrar(dispositivo: dispositivo, sesion: sesion),
      isFalse,
    );
    expect(solicitudes, 3);
    expect(esperas, 2);
    registro.dispose();
  });

  test('se recupera de una desconexión temporal', () async {
    var solicitudes = 0;
    var esperas = 0;
    final registro = RegistroDispositivoPush(
      baseUrl: 'https://api.example.test',
      client: MockClient((_) async {
        solicitudes++;
        if (solicitudes == 1) {
          throw http.ClientException('Sin conexión');
        }
        return http.Response('{}', 200);
      }),
      esperar: (_) async => esperas++,
      registrarEvento: (_) {},
    );

    expect(
      await registro.registrar(dispositivo: dispositivo, sesion: sesion),
      isTrue,
    );
    expect(solicitudes, 2);
    expect(esperas, 1);
    registro.dispose();
  });

  test('configura por separado el aviso con sonido y el silencioso', () {
    final audible = detallesNotificacionAndroid(audible: true, tag: 'urgente');
    final silencioso = detallesNotificacionAndroid(
      audible: false,
      tag: 'silencioso',
    );

    expect(audible.channelId, NotificacionesConfig.canalSonido);
    expect(audible.playSound, isTrue);
    expect(audible.enableVibration, isTrue);
    expect(audible.importance, Importance.high);
    expect(audible.icon, 'ic_notification');
    expect(audible.largeIcon?.data, 'ic_launcher_foreground');

    expect(silencioso.channelId, NotificacionesConfig.canalSilencioso);
    expect(silencioso.playSound, isFalse);
    expect(silencioso.enableVibration, isFalse);
    expect(silencioso.importance, Importance.defaultImportance);
  });
}
