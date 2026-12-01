import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mimercado_frontend/features/casero/widgets/llamar_dialog.dart';

Future<void> _abrirDialogo(WidgetTester tester) async {
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: Builder(
          builder: (context) => TextButton(
            onPressed: () =>
                mostrarLlamar(context, nombre: 'María', celular: '900000001'),
            child: const Text('abrir'),
          ),
        ),
      ),
    ),
  );
  await tester.tap(find.text('abrir'));
  await tester.pumpAndSettle();
}

void main() {
  final original = abrirMarcador;
  tearDown(() => abrirMarcador = original);

  testWidgets('Llamar abre el marcador con el número del Perú', (tester) async {
    Uri? abierto;
    abrirMarcador = (uri) async {
      abierto = uri;
      return true;
    };
    await _abrirDialogo(tester);
    expect(find.text('Llamar a María'), findsOneWidget);
    await tester.tap(find.text('Llamar'));
    await tester.pumpAndSettle();
    expect(abierto.toString(), 'tel:+51900000001');
    expect(find.text('Llamar a María'), findsNothing);
  });

  testWidgets('si no hay marcador muestra el error sin copiar', (tester) async {
    abrirMarcador = (_) async => false;
    await _abrirDialogo(tester);
    expect(find.text('Copiar número'), findsNothing);
    await tester.tap(find.text('Llamar'));
    await tester.pumpAndSettle();
    expect(
      find.text('No pudimos abrir el marcador del teléfono.'),
      findsOneWidget,
    );
  });
}
