import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:mimercado_frontend/core/state/sesion_state.dart';
import 'package:mimercado_frontend/data/models/producto.dart';
import 'package:mimercado_frontend/data/models/puesto.dart';
import 'package:mimercado_frontend/data/repositories/canasta_api_repository.dart';
import 'package:mimercado_frontend/data/repositories/canasta_repository.dart';

const _puesto = Puesto(
  id: 7,
  mercadoId: 3,
  nombre: 'Verduras Rosa',
  casero: 'Rosa',
  categoria: CategoriaPuesto.verduras,
  calificacion: 5,
  resenas: 2,
);

const _tomate = Producto(
  id: 101,
  puestoId: 7,
  nombre: 'Tomate',
  unidad: UnidadMedida.kg,
  precioUnitario: 4,
);

Map<String, dynamic> _carrito(double cantidad) => {
  'id': 1,
  'mercado_id': 3,
  'puestos': cantidad == 0
      ? <Object>[]
      : [
          {
            'puesto_id': 7,
            'mercado_id': 3,
            'nombre': 'Verduras Rosa',
            'casero': 'Rosa',
            'categoria': 'Verduras y frutas',
            'abierto': true,
            'items': [
              {
                'id': 9,
                'producto_id': 101,
                'nombre': 'Tomate',
                'unidad': 'kg',
                'cantidad': cantidad.toString(),
                'precio_unitario_centavos': 400,
                'disponible': true,
              },
            ],
          },
        ],
};

void main() {
  setUp(() => SesionState.iniciar(token: 'tk', expiresIn: 3600));
  tearDown(SesionState.cerrar);

  test('dos toques iniciales comparten la carga y ninguno se pierde', () async {
    var cargas = 0;
    var cambios = 0;
    final repo = CanastaApiRepository(
      baseUrl: 'http://localhost',
      esperaCambios: const Duration(milliseconds: 10),
      client: MockClient((request) async {
        if (request.method == 'GET') {
          cargas++;
          await Future<void>.delayed(const Duration(milliseconds: 10));
          return http.Response(jsonEncode(_carrito(1)), 200);
        }
        cambios++;
        final cantidad = (jsonDecode(request.body)['cantidad'] as num)
            .toDouble();
        return http.Response(jsonEncode(_carrito(cantidad)), 200);
      }),
    );

    await Future.wait([
      repo.agregar(_puesto, _tomate),
      repo.agregar(_puesto, _tomate),
    ]);

    expect(cargas, 1);
    expect(cambios, 1);
    expect(repo.canasta.value.cantidadDe(101), 2);
  });

  test(
    'varios toques cambian al instante y envían solo la última cantidad',
    () async {
      var cambios = 0;
      double? cantidadEnviada;
      final repo = CanastaApiRepository(
        baseUrl: 'http://localhost',
        esperaCambios: const Duration(milliseconds: 10),
        client: MockClient((request) async {
          if (request.method == 'GET') {
            return http.Response(jsonEncode(_carrito(1)), 200);
          }
          cambios++;
          cantidadEnviada = (jsonDecode(request.body)['cantidad'] as num)
              .toDouble();
          return http.Response(jsonEncode(_carrito(cantidadEnviada!)), 200);
        }),
      );
      await repo.cargar();

      final primero = repo.agregar(_puesto, _tomate);
      expect(repo.canasta.value.cantidadDe(101), 1.5);
      final segundo = repo.agregar(_puesto, _tomate);
      final tercero = repo.agregar(_puesto, _tomate);
      expect(repo.canasta.value.cantidadDe(101), 2.5);
      expect(repo.sincronizando.value, isTrue);

      await Future.wait([primero, segundo, tercero]);
      expect(cambios, 1);
      expect(cantidadEnviada, 2.5);
      expect(repo.sincronizando.value, isFalse);
    },
  );

  test('si falla el backend recupera la cantidad confirmada', () async {
    final repo = CanastaApiRepository(
      baseUrl: 'http://localhost',
      esperaCambios: Duration.zero,
      client: MockClient((request) async {
        if (request.method == 'GET') {
          return http.Response(jsonEncode(_carrito(1)), 200);
        }
        return http.Response('{"detail":"No se pudo guardar"}', 500);
      }),
    );
    await repo.cargar();

    final cambio = repo.agregar(_puesto, _tomate);
    expect(repo.canasta.value.cantidadDe(101), 1.5);
    await expectLater(cambio, throwsA(isA<CanastaException>()));
    expect(repo.canasta.value.cantidadDe(101), 1);
    expect(repo.sincronizando.value, isFalse);
  });
}
