import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/componentes_app.dart';

import 'package:mimercado_frontend/core/i18n/idioma.dart';

/// Abre el marcador del teléfono. Se puede reemplazar en pruebas.
@visibleForTesting
Future<bool> Function(Uri) abrirMarcador = launchUrl;

/// Abre el marcador con el número de la persona.
Future<void> mostrarLlamar(
  BuildContext context, {
  required String nombre,
  required String celular,
}) {
  Future<void> llamar(BuildContext ctx) async {
    var abierto = false;
    try {
      abierto = await abrirMarcador(Uri(scheme: 'tel', path: '+51$celular'));
    } catch (_) {}
    if (!ctx.mounted) return;
    if (abierto) {
      Navigator.of(ctx).pop();
    } else {
      avisar(context, tr('No pudimos abrir el marcador del teléfono.'));
    }
  }

  final botonPrincipal = FilledButton.styleFrom(
    backgroundColor: AppColors.azul,
    minimumSize: const Size(48, 56),
  );
  return showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      icon: const Icon(Icons.call, size: 40, color: AppColors.azul),
      title: Text(
        tr('Llamar a {0}', [nombre]),
        textAlign: TextAlign.center,
        style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800),
      ),
      content: SelectableText(
        celular,
        textAlign: TextAlign.center,
        style: const TextStyle(
          fontSize: 30,
          fontWeight: FontWeight.w800,
          color: AppColors.azul,
        ),
      ),
      actionsAlignment: MainAxisAlignment.center,
      actionsOverflowDirection: VerticalDirection.down,
      actions: [
        FilledButton.icon(
          style: botonPrincipal,
          icon: const Icon(Icons.call),
          label: Text(tr('Llamar'), style: TextStyle(fontSize: 18)),
          onPressed: () => llamar(ctx),
        ),
        TextButton(
          style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
          onPressed: () => Navigator.of(ctx).pop(),
          child: Text(tr('Cerrar'), style: TextStyle(fontSize: 18)),
        ),
      ],
    ),
  );
}
