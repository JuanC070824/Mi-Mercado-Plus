import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../../core/config/api_config.dart';
import '../../core/state/sesion_state.dart';

class ChatException implements Exception {
  const ChatException(this.mensaje);
  final String mensaje;
}

class ChatApiRepository {
  ChatApiRepository({http.Client? client, this.baseUrl})
    : _client = client ?? http.Client();

  final http.Client _client;
  final String? baseUrl;

  Future<Map<String, dynamic>> cargar(int pedidoId) async =>
      Map<String, dynamic>.from(
        await _solicitar('GET', '/api/pedidos/$pedidoId/chat/'),
      );

  Future<void> enviar(int pedidoId, int destinatarioId, String texto) async {
    await _solicitar(
      'POST',
      '/api/pedidos/$pedidoId/chat/',
      body: {'destinatario_id': destinatarioId, 'texto': texto},
    );
  }

  Future<dynamic> _solicitar(
    String metodo,
    String ruta, {
    Map<String, dynamic>? body,
  }) async {
    final token = SesionState.token;
    if (token == null) {
      throw const ChatException('Tu sesión venció.');
    }
    try {
      final request =
          http.Request(metodo, ApiConfig.uri(ruta, baseUrlOverride: baseUrl))
            ..headers.addAll({
              'Authorization': 'Bearer $token',
              'Content-Type': 'application/json',
            });
      if (body != null) {
        request.body = jsonEncode(body);
      }
      final response = await http.Response.fromStream(
        await _client.send(request).timeout(const Duration(seconds: 20)),
      );
      final dynamic data = response.body.isEmpty
          ? <String, dynamic>{}
          : jsonDecode(response.body);
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw ChatException(_mensaje(data) ?? 'No pudimos guardar el mensaje.');
      }
      return data;
    } on ChatException {
      rethrow;
    } on TimeoutException {
      throw const ChatException(
        'La conexión está tardando. Inténtalo otra vez.',
      );
    } catch (_) {
      throw const ChatException('No pudimos conectarnos con el chat.');
    }
  }

  String? _mensaje(dynamic dato) {
    if (dato is String && dato.trim().isNotEmpty) {
      return dato;
    }
    if (dato is List && dato.isNotEmpty) {
      return _mensaje(dato.first);
    }
    if (dato is Map) {
      if (dato['detail'] != null) {
        return _mensaje(dato['detail']);
      }
      for (final valor in dato.values) {
        final mensaje = _mensaje(valor);
        if (mensaje != null) {
          return mensaje;
        }
      }
    }
    return null;
  }
}
