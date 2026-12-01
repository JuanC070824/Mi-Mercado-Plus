import 'package:flutter_test/flutter_test.dart';
import 'package:mimercado_frontend/core/utils/formato.dart';

void main() {
  test('horaCorta muestra la zona horaria local del dispositivo', () {
    final servidor = DateTime.utc(2026, 12, 1, 21, 43);
    final local = servidor.toLocal();

    expect(
      horaCorta(servidor),
      '${local.hour.toString().padLeft(2, '0')}:'
      '${local.minute.toString().padLeft(2, '0')}',
    );
  });

  test('fechaCorta calcula hoy usando la fecha local', () {
    final servidor = DateTime.utc(2026, 12, 1, 21, 43);
    final local = servidor.toLocal();
    final ahoraLocal = DateTime(
      local.year,
      local.month,
      local.day,
      local.hour,
      local.minute,
    );

    expect(fechaCorta(servidor, ahora: ahoraLocal), startsWith('Hoy '));
  });
}
