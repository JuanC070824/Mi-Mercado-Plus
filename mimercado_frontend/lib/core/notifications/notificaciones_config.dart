/// Configuración central de los canales Android.
///
/// Para usar otro sonido después:
/// 1. agrega `nombre.ogg` en `android/app/src/main/res/raw/`;
/// 2. cambia `sonidoUrgente` a `nombre` en Flutter y en el backend;
/// 3. incrementa el sufijo del canal (v2), porque Android conserva los canales.
class NotificacionesConfig {
  NotificacionesConfig._();

  static const canalSonido = 'mimercado_urgentes_v1';
  static const canalSilencioso = 'mimercado_silenciosas_v1';

  /// `default` usa el sonido elegido por el usuario en Android.
  static const sonidoUrgente = 'default';
}
