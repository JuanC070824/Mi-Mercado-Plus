import 'package:flutter/services.dart';

/// Reproduce el aviso nativo del teléfono para cambios importantes detectados
/// por la recarga interna de la app. FCM cubre los casos en segundo plano.
Future<void> reproducirAvisoInterno({
  bool sonido = true,
  bool vibracion = true,
}) async {
  if (sonido) {
    await SystemSound.play(SystemSoundType.alert).catchError((_) {});
  }
  if (vibracion) {
    await HapticFeedback.heavyImpact().catchError((_) {});
  }
}
