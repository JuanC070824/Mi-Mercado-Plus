import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../config/api_config.dart';

enum _ResultadoIntento { exitoso, reintentar, detener }

/// Registra una instalación en MiMercado+ sin bloquear el inicio de sesión.
/// Sus dependencias son inyectables para probar errores de red sin usar FCM.
class RegistroDispositivoPush {
  RegistroDispositivoPush({
    http.Client? client,
    String? baseUrl,
    Future<void> Function(Duration)? esperar,
    void Function(String)? registrarEvento,
  }) : _client = client ?? http.Client(),
       _baseUrl = baseUrl,
       _esperar = esperar ?? Future<void>.delayed,
       _registrarEvento = registrarEvento ?? debugPrint;

  final http.Client _client;
  final String? _baseUrl;
  final Future<void> Function(Duration) _esperar;
  final void Function(String) _registrarEvento;

  Future<bool> registrar({
    required String dispositivo,
    required String sesion,
    int maxIntentos = 3,
    bool Function()? continuar,
  }) async {
    for (var intento = 1; intento <= maxIntentos; intento++) {
      if (continuar != null && !continuar()) {
        return false;
      }
      final resultado = await _intentar(
        dispositivo: dispositivo,
        sesion: sesion,
        intento: intento,
        maxIntentos: maxIntentos,
      );
      if (resultado == _ResultadoIntento.exitoso) {
        return true;
      }
      if (resultado == _ResultadoIntento.detener || intento == maxIntentos) {
        return false;
      }
      await _esperar(
        intento == 1
            ? const Duration(milliseconds: 400)
            : const Duration(seconds: 1),
      );
    }
    return false;
  }

  Future<_ResultadoIntento> _intentar({
    required String dispositivo,
    required String sesion,
    required int intento,
    required int maxIntentos,
  }) async {
    try {
      final respuesta = await _client
          .post(
            ApiConfig.uri(
              '/api/notificaciones/dispositivo/',
              baseUrlOverride: _baseUrl,
            ),
            headers: {
              'Authorization': 'Bearer $sesion',
              'Content-Type': 'application/json',
            },
            body: jsonEncode({'token': dispositivo}),
          )
          .timeout(const Duration(seconds: 8));
      if (respuesta.statusCode >= 200 && respuesta.statusCode < 300) {
        return _ResultadoIntento.exitoso;
      }
      _registrarEvento(
        'El backend rechazó el registro de notificaciones '
        '(HTTP ${respuesta.statusCode}).',
      );
      if (respuesta.statusCode == 408 ||
          respuesta.statusCode == 429 ||
          respuesta.statusCode >= 500) {
        return _ResultadoIntento.reintentar;
      }
      return _ResultadoIntento.detener;
    } catch (error) {
      _registrarEvento(
        'No se registró el dispositivo para notificaciones '
        '(intento $intento de $maxIntentos): $error',
      );
      return _ResultadoIntento.reintentar;
    }
  }

  void dispose() => _client.close();
}
