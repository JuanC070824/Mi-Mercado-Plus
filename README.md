<img width="3168" height="1344" alt="Banner de MiMercado+" src="https://github.com/user-attachments/assets/34726fb6-e09d-4640-b07c-24c972b221e1" />

<p align="center">
  <img src="https://img.shields.io/badge/versión-1.1.0-2469A0" alt="Versión 1.1.0">
  <img src="https://img.shields.io/badge/Flutter-3DDAF-02569B?logo=flutter&logoColor=white" alt="Flutter">
  <img src="https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white" alt="Django">
  <img src="https://img.shields.io/badge/PostgreSQL-Supabase-3DDAF?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Firebase-FCM-FFCA28?logo=firebase&logoColor=black" alt="Firebase">
  <img src="https://img.shields.io/badge/plataforma-Android-8BE27E?logo=android&logoColor=white" alt="Android">
  <img src="https://img.shields.io/badge/estado-en%20desarrollo-10BCE3" alt="En desarrollo">
</p>
<h1 align="center">MiMercado+</h1>

<p align="center">
  Del mercado a tu puerta: fresco, rápido y accesible.
</p>

Aplicación móvil accesible para conectar compradores, comerciantes de mercados locales y repartidores mediante un solo flujo de compra, preparación, pago y entrega.

> Proyecto académico. Los pagos disponibles se ejecutan únicamente en entornos de prueba y no deben utilizar dinero real.

## Versión actual

**MiMercado+ v1.1.0**

Esta versión incorpora mejoras de rendimiento, comunicación en tiempo real, notificaciones, accesibilidad y estabilidad general.
## Autores
- Loayza Oroncoy Juan Carlos
- Orosco Flores Michael
- Mallqui Meza José Francisco
- Purisaca Moquillaza Joseph

## Funcionalidades principales

### Comprador

- Registro e inicio de sesión mediante número de celular.
- Consulta de identidad mediante DNI.
- Exploración de mercados, puestos y productos reales.
- Búsqueda de productos y vendedores.
- Canasta con productos de diferentes puestos del mismo mercado.
- Modificación rápida de cantidades.
- Eliminación de productos con opción de deshacer.
- Registro de dirección y referencia de entrega.
- Seguimiento paso a paso del pedido.
- Consulta del precio final después del pesaje.
- Pago mediante Mercado Pago en entorno de prueba.
- Demostración local de pago mediante Yape.
- Historial y calificación de pedidos.
- Chat temporal con comerciantes y repartidores.

### Comerciante o casero

- Registro e inicio de sesión independiente.
- Creación y administración de un puesto.
- Selección del mercado al que pertenece.
- Apertura y cierre temporal del puesto.
- Administración del catálogo de productos.
- Edición de nombre, precio y disponibilidad.
- Recepción de pedidos con alertas.
- Confirmación de disponibilidad de productos.
- Registro del peso y precio final.
- Preparación y entrega de bolsas al repartidor.
- Consulta del estado del pedido.
- Comunicación mediante chat con el comprador.

### Repartidor

- Registro e inicio de sesión independiente.
- Selección de movilidad.
- Consulta de entregas disponibles.
- Aceptación de pedidos del mercado.
- Ruta de recojo para pedidos de uno o varios puestos.
- Confirmación del recojo en cada puesto.
- Consulta de dirección y referencia de entrega.
- Aviso de llegada al comprador.
- Confirmación de entrega.
- Comunicación mediante chat con el comprador.

### Administración

- Panel administrativo protegido mediante Django Admin.
- Gestión de mercados.
- Consulta y mantenimiento de datos registrados.
- Acceso habilitado únicamente en entornos autorizados.

## Notificaciones

MiMercado+ utiliza Firebase Cloud Messaging para enviar avisos incluso cuando la aplicación no está abierta.

Entre los eventos notificados se encuentran:

- Nuevo pedido para el comerciante.
- Nueva entrega disponible para el repartidor.
- Precio final preparado.
- Pedido en camino.
- Llegada del repartidor.
- Cancelación del pedido.
- Nuevos mensajes del chat.

Las notificaciones incluyen sonido, vibración, ícono de MiMercado+ y acceso directo a la pantalla correspondiente. El sonido puede desactivarse desde las preferencias del usuario.

## Accesibilidad y usabilidad

La interfaz fue diseñada considerando especialmente a adultos mayores y personas con dificultades visuales.

- Opción de letra grande.
- Botones táctiles amplios.
- Alto contraste y paleta visual consistente.
- Mensajes sencillos y comprensibles.
- Estados del pedido claramente diferenciados.
- Confirmaciones antes de acciones importantes.
- Compatibilidad con español, quechua y aimara.
- Búsqueda por voz.
- Sonido y vibración configurables.
- Navegación diferenciada según el rol.
- Llamada directa al número de soporte.

## Tecnologías

| Componente | Tecnología |
|---|---|
| Aplicación móvil | Flutter y Dart |
| Backend | Django y Django REST Framework |
| Base de datos | PostgreSQL en Supabase |
| Despliegue del backend | Render |
| Notificaciones | Firebase Cloud Messaging |
| Pagos de prueba | Mercado Pago Checkout Pro |
| Consulta de DNI | JSON.pe |
| Autenticación | Tokens propios y contraseñas con Argon2 |

## Arquitectura

El proyecto utiliza una arquitectura monolítica modular:

```text
Aplicación Flutter
        │
        │ API REST / HTTPS
        ▼
Backend Django REST
        ├── Autenticación y usuarios
        ├── Mercados, puestos y catálogo
        ├── Pedidos y canasta
        ├── Pagos
        ├── Reparto
        ├── Chat
        └── Notificaciones
        │
        ├── PostgreSQL / Supabase
        ├── Firebase Cloud Messaging
        ├── Mercado Pago
        └── JSON.pe
```

## Estructura principal

```text
Mi-Mercado-Plus/
├── mimercado_backend/       # API REST y lógica de negocio en Django
├── mimercado_frontend/      # Aplicación Flutter
├── docs/                    # Documentación técnica y guías
├── .env.example             # Ejemplo de variables de entorno
├── render.yaml              # Configuración de despliegue
└── README.md
```

## Requisitos de desarrollo

- Python 3.12 o compatible.
- Flutter con Dart 3.8 o superior.
- PostgreSQL.
- Proyecto Android configurado en Firebase.
- Credenciales de los servicios externos en modo de prueba.

## Configuración inicial

### 1. Clonar el repositorio

```bash
git clone https://github.com/JuanC070824/Mi-Mercado-Plus.git
cd Mi-Mercado-Plus
```

### 2. Configurar las variables de entorno

Copia `.env.example` como `.env` en la raíz:

```powershell
Copy-Item .env.example .env
```

Completa únicamente las variables necesarias para tu entorno.

Nunca publiques:

- El archivo `.env`.
- Contraseñas de la base de datos.
- Claves privadas de Firebase.
- Tokens privados de Mercado Pago.
- Archivos de firma `.jks`.
- El archivo `key.properties`.

### 3. Preparar el backend

```powershell
cd mimercado_backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
```

### 4. Ejecutar el backend

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001
```

### 5. Preparar el frontend

En otra terminal:

```powershell
cd mimercado_frontend
flutter pub get
```

### 6. Ejecutar Flutter Web

```powershell
flutter run -d chrome --web-port=3000 --dart-define=API_URL=http://127.0.0.1:8001 --dart-define=DEVICE_PREVIEW=true
```

Para abrir varias sesiones se pueden utilizar otros puertos, por ejemplo `3001` y `3002`.

## Configuración de Firebase

La aplicación Android requiere:

```text
mimercado_frontend/android/app/google-services.json
```

El backend requiere la cuenta de servicio mediante una variable segura:

```text
FIREBASE_SERVICE_ACCOUNT_JSON
```

La clave privada de Firebase nunca debe incluirse en el código, la APK ni el repositorio.

Consulta la guía completa en [docs/notificaciones_firebase.md](docs/notificaciones_firebase.md).

## Ejecutar las pruebas

### Backend

```powershell
cd mimercado_backend
.\.venv\Scripts\python.exe manage.py test --settings=config.test_settings
```

### Frontend

```powershell
cd mimercado_frontend
flutter analyze
flutter test
```

## Generar la APK

```powershell
cd mimercado_frontend
flutter build apk --release --dart-define=API_URL=https://mimercado-backend.onrender.com --dart-define=DEVICE_PREVIEW=false
```

La APK se genera en:

```text
mimercado_frontend/build/app/outputs/flutter-apk/app-release.apk
```

## Seguridad

- Las contraseñas se almacenan mediante hash Argon2 de una sola vía.
- Las credenciales privadas se mantienen fuera del repositorio.
- El backend valida permisos y roles en cada operación.
- Firebase Admin se configura únicamente en el servidor.
- Django Admin no se expone cuando el entorno de producción lo deshabilita.
- Los pagos se verifican desde el backend.
- Los identificadores inválidos de Firebase se desactivan automáticamente.
- Los mensajes del chat se eliminan después de finalizar el pedido y cumplirse su periodo de conservación.

## Documentación adicional

- [Flujo del repartidor](docs/avance_repartidor.md)
- [Integración de Mercado Pago](docs/mercadopago_integrado.md)
- [Pruebas de Mercado Pago](docs/mercadopago_pruebas.md)
- [Notificaciones con Firebase](docs/notificaciones_firebase.md)

## Estado del proyecto
Al 01/12/2026
MiMercado+ se encuentra en desarrollo académico activo. La versión 1.1.0 permite ejecutar el flujo principal entre comprador, comerciante y repartidor utilizando servicios y pagos de prueba.
