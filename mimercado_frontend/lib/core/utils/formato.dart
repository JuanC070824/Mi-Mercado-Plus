import '../../data/models/producto.dart';
import 'package:mimercado_frontend/core/i18n/idioma.dart';

/// Montos siempre como "S/ 15.80".
String soles(double monto) => 'S/ ${monto.toStringAsFixed(2)}';

/// "1 kg", "1.5 kg", "2 atados", "1 und.", "0.5 L".
String cantidadConUnidad(double cantidad, UnidadMedida unidad) {
  final numero = cantidad == cantidad.roundToDouble()
      ? cantidad.toStringAsFixed(0)
      : cantidad.toStringAsFixed(1);
  final simbolo = unidad == UnidadMedida.atado && cantidad != 1
      ? tr('atados')
      : unidad.simbolo;
  return '$numero $simbolo';
}

/// Convierte una fecha del servidor a la zona horaria configurada por la
/// persona en su dispositivo. En Perú, normalmente será UTC-5.
DateTime fechaHoraLocal(DateTime fecha) => fecha.toLocal();

/// "10:05", usando la hora local del dispositivo.
String horaCorta(DateTime h) {
  final local = fechaHoraLocal(h);
  return '${local.hour.toString().padLeft(2, '0')}:'
      '${local.minute.toString().padLeft(2, '0')}';
}

/// "Hoy 10:05", "Ayer 18:40" o "09/10 12:40".
String fechaCorta(DateTime h, {DateTime? ahora}) {
  final local = fechaHoraLocal(h);
  final hoy = fechaHoraLocal(ahora ?? DateTime.now());
  final dia = DateTime(local.year, local.month, local.day);
  final diferencia = DateTime(
    hoy.year,
    hoy.month,
    hoy.day,
  ).difference(dia).inDays;
  if (diferencia == 0) return tr('Hoy {0}', [horaCorta(local)]);
  if (diferencia == 1) return tr('Ayer {0}', [horaCorta(local)]);
  return '${local.day.toString().padLeft(2, '0')}/'
      '${local.month.toString().padLeft(2, '0')} ${horaCorta(local)}';
}
