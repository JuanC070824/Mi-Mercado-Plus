import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:mimercado_frontend/core/theme/app_theme.dart';
import 'package:mimercado_frontend/core/widgets/soporte_dialog.dart';
import 'package:mimercado_frontend/features/auth/screens/recuperar_password_screen.dart';

Future<void> _abrir(WidgetTester tester) async {
  tester.view.physicalSize = const Size(390, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final router = GoRouter(
    initialLocation: '/recuperar',
    routes: [
      GoRoute(
        path: '/recuperar',
        builder: (_, _) => const RecuperarPasswordScreen(),
      ),
      GoRoute(
        path: '/cliente/login',
        builder: (_, _) => const Scaffold(body: Text('PANTALLA LOGIN')),
      ),
    ],
  );
  addTearDown(router.dispose);
  await tester.pumpWidget(
    MaterialApp.router(theme: buildAppTheme(), routerConfig: router),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('informa que se agregará y ofrece soporte telefónico', (
    tester,
  ) async {
    Uri? llamada;
    final marcadorAnterior = abrirMarcadorSoporte;
    abrirMarcadorSoporte = (uri) async {
      llamada = uri;
      return true;
    };
    addTearDown(() => abrirMarcadorSoporte = marcadorAnterior);

    await _abrir(tester);

    expect(find.text('Se agregará próximamente'), findsOneWidget);
    expect(find.textContaining(numeroSoporte), findsOneWidget);
    expect(find.byType(TextFormField), findsNothing);

    await tester.ensureVisible(find.text('Llamar a soporte'));
    await tester.tap(find.text('Llamar a soporte'));
    await tester.pumpAndSettle();
    expect(find.text('¿Necesitas ayuda?'), findsOneWidget);

    await tester.tap(find.text('Llamar a soporte').last);
    await tester.pumpAndSettle();
    expect(llamada, Uri(scheme: 'tel', path: numeroSoporte));
  });

  testWidgets('permite volver al inicio de sesión', (tester) async {
    await _abrir(tester);

    await tester.ensureVisible(find.text('Volver a iniciar sesión'));
    await tester.tap(find.text('Volver a iniciar sesión'));
    await tester.pumpAndSettle();

    expect(find.text('PANTALLA LOGIN'), findsOneWidget);
  });
}
