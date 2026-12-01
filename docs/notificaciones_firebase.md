# Notificaciones de MiMercado+

## Configuración necesaria

1. Ejecutar `python manage.py migrate` en el backend para crear la tabla de dispositivos.
2. En Firebase, abrir **Configuración del proyecto > Cuentas de servicio** y generar una clave privada.
3. Guardar el JSON fuera del repositorio. Nunca debe incluirse en Git ni dentro de la APK.
4. En desarrollo, definir `FIREBASE_SERVICE_ACCOUNT_FILE` con la ruta absoluta del JSON.
5. En producción, definir `FIREBASE_SERVICE_ACCOUNT_JSON` como variable secreta con todo el contenido del JSON.
6. Desplegar el backend y compilar nuevamente la APK.

`google-services.json` configura la aplicación Android, pero no permite que el backend envíe mensajes. La cuenta de servicio es necesaria para ese envío.

## Sonido reemplazable

Las notificaciones urgentes usan actualmente el sonido predeterminado agradable del teléfono. Para cambiarlo:

1. Copiar un archivo `.ogg` corto a `mimercado_frontend/android/app/src/main/res/raw/`, usando un nombre en minúsculas y sin espacios.
2. Cambiar `sonidoAndroid` en `lib/core/notifications/notificaciones_config.dart` por ese nombre, sin `.ogg`.
3. Usar un identificador nuevo para el canal urgente, por ejemplo `mimercado_urgentes_v2`, tanto en Flutter como en el backend. Android no permite cambiar el sonido de un canal ya creado.
4. Recompilar e instalar la APK.

## Eventos configurados

Con sonido:

- Nuevo pedido para el vendedor.
- Nuevo reparto disponible.
- El repartidor llegó al destino del comprador.

Silenciosos:

- Precio final disponible.
- Pedido en camino.
- Pedido cancelado.
- Nuevo mensaje del chat.
