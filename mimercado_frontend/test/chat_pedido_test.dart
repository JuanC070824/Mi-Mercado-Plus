import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mimercado_frontend/core/state/sesion_state.dart';
import 'package:mimercado_frontend/data/repositories/chat_api_repository.dart';
import 'package:mimercado_frontend/features/chat/widgets/chat_pedido_sheet.dart';

void main() {
  setUp(() => SesionState.iniciar(token: 'prueba', expiresIn: 3600));
  tearDown(SesionState.cerrar);

  testWidgets('envía un mensaje rápido y lo muestra en la conversación', (
    tester,
  ) async {
    final mensajes = <Map<String, dynamic>>[];
    final cliente = MockClient((request) async {
      if (request.method == 'POST') {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        mensajes.add({
          'id': 1,
          'texto': body['texto'],
          'propio': true,
          'leido': false,
        });
        return http.Response(jsonEncode(mensajes.last), 201);
      }
      return http.Response(
        jsonEncode({
          'activo': true,
          'vencido': false,
          'conversaciones': [
            {
              'tipo': 'vendedor',
              'usuario_id': 2,
              'nombre': 'Verduras Rosa',
              'predefinidos': ['¿Tienen todos los productos?'],
              'mensajes': mensajes,
            },
          ],
        }),
        200,
      );
    });

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ChatPedidoSheet(
            pedidoId: 10,
            repository: ChatApiRepository(
              client: cliente,
              baseUrl: 'https://prueba.test',
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Verduras Rosa'), findsOneWidget);
    await tester.tap(find.text('¿Tienen todos los productos?'));
    await tester.pumpAndSettle();
    expect(find.text('¿Tienen todos los productos?'), findsNWidgets(2));

    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
  });

  testWidgets('un chat terminado se muestra como solo lectura', (tester) async {
    final cliente = MockClient(
      (_) async => http.Response(
        jsonEncode({
          'activo': false,
          'vencido': false,
          'conversaciones': [
            {
              'tipo': 'repartidor',
              'usuario_id': 3,
              'nombre': 'Ernesto',
              'predefinidos': <String>[],
              'mensajes': <Map<String, dynamic>>[],
            },
          ],
        }),
        200,
      ),
    );
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ChatPedidoSheet(
            pedidoId: 10,
            repository: ChatApiRepository(
              client: cliente,
              baseUrl: 'https://prueba.test',
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('El pedido terminó. Puedes leer este chat durante 24 horas.'),
      findsOneWidget,
    );
    expect(find.byType(TextField), findsNothing);

    await tester.pumpWidget(const MaterialApp(home: SizedBox()));
  });
}
