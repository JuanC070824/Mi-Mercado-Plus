import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mimercado_frontend/core/state/sesion_state.dart';
import 'package:mimercado_frontend/data/repositories/pedido_repository.dart';
import 'package:mimercado_frontend/data/repositories/pedidos_vendedor_api_repository.dart';

void main() {
  setUp(() => SesionState.iniciar(token: 'sesion-vendedor', expiresIn: 3600));
  tearDown(SesionState.cerrar);

  test('muestra el mensaje exacto de validación enviado por Django', () async {
    final repo = PedidosVendedorApiRepository(
      baseUrl: 'http://localhost',
      client: MockClient(
        (_) async => http.Response(
          jsonEncode([
            'Espera a que un repartidor del mercado acepte el pedido.',
          ]),
          400,
        ),
      ),
    );

    await expectLater(
      repo.entregarARepartidor(10),
      throwsA(
        isA<PedidoException>().having(
          (e) => e.mensaje,
          'mensaje',
          'Espera a que un repartidor del mercado acepte el pedido.',
        ),
      ),
    );
  });

  test('extrae también errores asociados a un campo', () async {
    final repo = PedidosVendedorApiRepository(
      baseUrl: 'http://localhost',
      client: MockClient(
        (_) async => http.Response(
          jsonEncode({
            'accion': ['La acción ya no está disponible.'],
          }),
          400,
        ),
      ),
    );

    await expectLater(
      repo.entregarARepartidor(10),
      throwsA(
        isA<PedidoException>().having(
          (e) => e.mensaje,
          'mensaje',
          'La acción ya no está disponible.',
        ),
      ),
    );
  });
}
