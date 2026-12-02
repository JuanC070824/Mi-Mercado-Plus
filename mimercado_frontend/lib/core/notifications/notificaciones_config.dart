/// Configuración central de los canales Android.
///
/// Para usar otro sonido después:
/// 1. agrega `nombre.ogg` en `android/app/src/main/res/raw/`;
/// 2. cambia `sonidoUrgente` a `nombre` en Flutter y en el backend;
/// 3. incrementa el sufijo del canal (v2), porque Android conserva los canales.
class NotificacionesConfig {
  NotificacionesConfig._();

  // Se usa un identificador nuevo porque Android conserva para siempre la
  // configuración del canal ya creado, incluso después de actualizar la app.
  static const canalSonido = 'mimercado_avisos_v2';
  static const canalSilencioso = 'mimercado_silenciosas_v1';

  /// `default` usa el sonido elegido por el usuario en Android.
  static const sonidoUrgente = 'default';
}
