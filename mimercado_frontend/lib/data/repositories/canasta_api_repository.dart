import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../../core/config/api_config.dart';
import '../../core/state/sesion_state.dart';
import '../models/canasta.dart';
import '../models/producto.dart';
import '../models/puesto.dart';
import 'canasta_repository.dart';
import 'catalogo_api_repository.dart';

import 'package:mimercado_frontend/core/i18n/idioma.dart';

class CanastaApiRepository implements CanastaRepository {
  CanastaApiRepository({
    http.Client? client,
    String? baseUrl,
    Duration esperaCambios = const Duration(milliseconds: 350),
  }) : _client = client ?? http.Client(),
       _baseUrl = baseUrl,
       _esperaCambios = esperaCambios;
  static final instancia = CanastaApiRepository();
  final http.Client _client;
  final String? _baseUrl;
  final Duration _esperaCambios;
  final ValueNotifier<Canasta> _canasta = ValueNotifier(const Canasta());
  final ValueNotifier<bool> _sincronizando = ValueNotifier(false);
  final Map<int, int> _itemIds = {};
  final Map<int, double> _cantidadesConfirmadas = {};
  final Map<int, Timer> _temporizadores = {};
  final Map<int, int> _versiones = {};
  final Map<int, Completer<Canasta>> _completadores = {};
  final Map<int, _CambioPendiente> _cambios = {};
  final Map<int, Future<void>> _envios = {};
  Future<Canasta>? _cargaEnCurso;
  bool _cargada = false;

  @override
  ValueListenable<Canasta> get canasta => _canasta;

  @override
  ValueListenable<bool> get sincronizando => _sincronizando;

  Future<Canasta> cargar() {
    return _cargaEnCurso ??= _cargarRemoto().whenComplete(
      () => _cargaEnCurso = null,
    );
  }

  Future<Canasta> _cargarRemoto() async {
    final data = await _enviar('GET', '/api/carrito/');
    _publicarDesdeJson(data);
    _cargada = true;
    return _canasta.value;
  }

  /// Pone en la canasta los productos de un pedido anterior que sigan disponibles.
  /// Devuelve los nombres que no se pudieron agregar.
  Future<List<String>> volverAPedir(int pedidoId) async {
    final data = await _enviar(
      'POST',
      '/api/comprador/pedidos/$pedidoId/volver-a-pedir/',
      body: const {},
    );
    final carrito = data['carrito'];
    if (carrito is Map<String, dynamic>) _publicarDesdeJson(carrito);
    _cargada = true;
    return [for (final n in data['omitidos'] as List? ?? []) n.toString()];
  }

  @override
  Future<Canasta> agregar(Puesto puesto, Producto producto) async {
    if (!_cargada) await cargar();
    return cambiarCantidad(
      puesto,
      producto,
      _canasta.value.cantidadDe(producto.id) + producto.unidad.paso,
    );
  }

  @override
  Future<Canasta> restar(Producto producto) async {
    if (!_cargada) await cargar();
    final grupo = _canasta.value.grupos.firstWhere(
      (g) => g.item(producto.id) != null,
    );
    return cambiarCantidad(
      grupo.puesto,
      producto,
      _canasta.value.cantidadDe(producto.id) - producto.unidad.paso,
    );
  }

  @override
  Future<Canasta> cambiarCantidad(
    Puesto puesto,
    Producto producto,
    double cantidad,
  ) async {
    if (!_cargada) await cargar();
    final nueva = cantidad <= 0
        ? 0.0
        : (cantidad / producto.unidad.paso).round() * producto.unidad.paso;
    _validarCambioLocal(puesto, producto, nueva);

    // Respuesta inmediata en pantalla. Si hay varios toques seguidos, solo se
    // envía al backend la última cantidad elegida.
    _canasta.value = _conCantidad(_canasta.value, puesto, producto, nueva);

    final productoId = producto.id;
    _temporizadores.remove(productoId)?.cancel();
    final anterior = _completadores.remove(productoId);
    if (anterior != null && !anterior.isCompleted) {
      anterior.complete(_canasta.value);
    }

    final version = (_versiones[productoId] ?? 0) + 1;
    _versiones[productoId] = version;
    final completador = Completer<Canasta>();
    _completadores[productoId] = completador;
    _cambios[productoId] = _CambioPendiente(
      puesto: puesto,
      producto: producto,
      cantidad: nueva,
    );
    _actualizarSincronizando();
    _temporizadores[productoId] = Timer(
      _esperaCambios,
      () => unawaited(_sincronizar(productoId, version)),
    );
    return completador.future;
  }

  @override
  Future<Canasta> quitar(int productoId) async {
    for (final grupo in _canasta.value.grupos) {
      final item = grupo.item(productoId);
      if (item != null) {
        return cambiarCantidad(grupo.puesto, item.producto, 0);
      }
    }
    return _canasta.value;
  }

  @override
  Future<Canasta> guardarListaMandado(int puestoId, String texto) async {
    if (texto.trim().length > 300) {
      throw CanastaException(
        tr('La lista de mandado puede tener hasta 300 letras.'),
      );
    }
    final c = _canasta.value;
    final grupo = c.grupo(puestoId);
    if (grupo == null) {
      throw CanastaException(tr('Primero agrega un producto de este puesto.'));
    }
    _canasta.value = Canasta(
      grupos: [
        for (final g in c.grupos)
          if (g.puesto.id == puestoId)
            GrupoPuesto(
              puesto: g.puesto,
              items: g.items,
              listaMandado: texto.trim().isEmpty ? null : texto.trim(),
            )
          else
            g,
      ],
    );
    return _canasta.value;
  }

  @override
  Future<Canasta> vaciar() async {
    // Evita que una respuesta atrasada vuelva a agregar algo tras vaciar.
    for (final timer in _temporizadores.values) {
      timer.cancel();
    }
    _temporizadores.clear();
    for (final id in _cambios.keys) {
      _versiones[id] = (_versiones[id] ?? 0) + 1;
    }
    _cambios.clear();
    for (final completador in _completadores.values) {
      if (!completador.isCompleted) completador.complete(_canasta.value);
    }
    _completadores.clear();
    await Future.wait(_envios.values.map((f) => f.catchError((_) {})));
    for (final id in [..._itemIds.values]) {
      await _enviar('DELETE', '/api/carrito/items/$id/');
    }
    _itemIds.clear();
    _cantidadesConfirmadas.clear();
    _canasta.value = const Canasta();
    _actualizarSincronizando();
    return _canasta.value;
  }

  void _validarCambioLocal(Puesto puesto, Producto producto, double nueva) {
    final actual = _canasta.value.cantidadDe(producto.id);
    if (nueva <= actual) return;
    final mercadoId = _canasta.value.mercadoId;
    if (mercadoId != null && mercadoId != puesto.mercadoId) {
      throw CanastaException(
        tr(
          'Tu canasta tiene productos de otro mercado. Termina ese pedido o vacía tu canasta para comprar aquí.',
        ),
      );
    }
    if (!puesto.abierto) {
      throw CanastaException(
        tr('{0} está cerrado ahora. Prueba con otro puesto.', [puesto.nombre]),
      );
    }
    if (!producto.disponible) {
      throw CanastaException(
        tr('{0} está agotado por hoy.', [producto.nombre]),
      );
    }
  }

  Canasta _conCantidad(
    Canasta canasta,
    Puesto puesto,
    Producto producto,
    double cantidad,
  ) {
    final grupos = [...canasta.grupos];
    final indice = grupos.indexWhere((g) => g.puesto.id == puesto.id);
    final grupo = indice == -1
        ? GrupoPuesto(puesto: puesto, items: const [])
        : grupos[indice];
    final yaEstaba = grupo.item(producto.id) != null;
    final items = [
      for (final item in grupo.items)
        if (item.producto.id != producto.id)
          item
        else if (cantidad > 0)
          ItemCanasta(producto: producto, cantidad: cantidad),
      if (!yaEstaba && cantidad > 0)
        ItemCanasta(producto: producto, cantidad: cantidad),
    ];

    if (items.isEmpty) {
      if (indice != -1) grupos.removeAt(indice);
    } else {
      final actualizado = GrupoPuesto(
        puesto: grupo.puesto,
        items: items,
        listaMandado: grupo.listaMandado,
      );
      if (indice == -1) {
        grupos.add(actualizado);
      } else {
        grupos[indice] = actualizado;
      }
    }
    return Canasta(grupos: grupos);
  }

  Future<void> _sincronizar(int productoId, int version) async {
    _temporizadores.remove(productoId);
    final envioPrevio = _envios[productoId];
    if (envioPrevio != null) {
      try {
        await envioPrevio;
      } catch (_) {
        // El envío anterior revierte su propio cambio cuando corresponde.
      }
    }
    if (_versiones[productoId] != version) return;
    final cambio = _cambios[productoId];
    if (cambio == null) return;

    final envio = _enviarCambio(productoId, version, cambio);
    _envios[productoId] = envio;
    _actualizarSincronizando();
    try {
      await envio;
    } finally {
      if (identical(_envios[productoId], envio)) {
        _envios.remove(productoId);
      }
      _actualizarSincronizando();
    }
  }

  Future<void> _enviarCambio(
    int productoId,
    int version,
    _CambioPendiente cambio,
  ) async {
    try {
      final itemId = _itemIds[productoId];
      Map<String, dynamic>? data;
      if (cambio.cantidad == 0) {
        if (itemId != null) {
          data = await _enviar('DELETE', '/api/carrito/items/$itemId/');
          _itemIds.remove(productoId);
        }
      } else if (itemId == null) {
        data = await _enviar(
          'POST',
          '/api/carrito/items/',
          body: {
            'producto_id': cambio.producto.id,
            'cantidad': cambio.cantidad,
          },
        );
      } else {
        data = await _enviar(
          'PATCH',
          '/api/carrito/items/$itemId/',
          body: {'cantidad': cambio.cantidad},
        );
      }
      if (data != null) _actualizarIdsDesdeJson(data);
      _cantidadesConfirmadas[productoId] = cambio.cantidad;

      if (_versiones[productoId] == version) {
        _cambios.remove(productoId);
        final completador = _completadores.remove(productoId);
        if (completador != null && !completador.isCompleted) {
          completador.complete(_canasta.value);
        }
      }
    } catch (error, stack) {
      if (_versiones[productoId] == version) {
        _cambios.remove(productoId);
        final confirmada = _cantidadesConfirmadas[productoId] ?? 0;
        _canasta.value = _conCantidad(
          _canasta.value,
          cambio.puesto,
          cambio.producto,
          confirmada,
        );
        final completador = _completadores.remove(productoId);
        if (completador != null && !completador.isCompleted) {
          completador.completeError(error, stack);
        }
      }
    } finally {
      _actualizarSincronizando();
    }
  }

  void _actualizarSincronizando() {
    _sincronizando.value = _cambios.isNotEmpty || _envios.isNotEmpty;
  }

  void _publicarDesdeJson(Map<String, dynamic> data) {
    _itemIds.clear();
    final grupos = <GrupoPuesto>[];
    for (final raw in (data['puestos'] as List? ?? const [])) {
      if (raw is! Map<String, dynamic>) continue;
      final puesto = Puesto(
        id: (raw['puesto_id'] as num).toInt(),
        mercadoId: (raw['mercado_id'] as num).toInt(),
        nombre: raw['nombre'].toString(),
        casero: raw['casero']?.toString() ?? tr('Casero'),
        categoria: _categoria(raw['categoria']?.toString()),
        calificacion: 0,
        resenas: 0,
        abierto: raw['abierto'] == true,
      );
      final items = <ItemCanasta>[];
      for (final item in (raw['items'] as List? ?? const [])) {
        if (item is! Map<String, dynamic>) continue;
        final producto = Producto(
          id: (item['producto_id'] as num).toInt(),
          puestoId: puesto.id,
          nombre: item['nombre'].toString(),
          unidad: CatalogoApiRepository.unidadDesdeCodigo(
            item['unidad']?.toString(),
          ),
          precioUnitario:
              ((item['precio_unitario_centavos'] as num?) ?? 0).toDouble() /
              100,
          disponible: item['disponible'] != false,
          imagen: item['foto_url']?.toString(),
        );
        _itemIds[producto.id] = (item['id'] as num).toInt();
        items.add(
          ItemCanasta(
            producto: producto,
            cantidad: double.parse(item['cantidad'].toString()),
          ),
        );
      }
      grupos.add(
        GrupoPuesto(
          puesto: puesto,
          items: items,
          listaMandado: raw['lista_mandado']?.toString(),
        ),
      );
    }
    _canasta.value = Canasta(grupos: grupos);
    _cantidadesConfirmadas
      ..clear()
      ..addEntries(
        grupos.expand(
          (grupo) => grupo.items.map(
            (item) => MapEntry(item.producto.id, item.cantidad),
          ),
        ),
      );
  }

  void _actualizarIdsDesdeJson(Map<String, dynamic> data) {
    for (final raw in (data['puestos'] as List? ?? const [])) {
      if (raw is! Map<String, dynamic>) continue;
      for (final item in (raw['items'] as List? ?? const [])) {
        if (item is! Map<String, dynamic>) continue;
        _itemIds[(item['producto_id'] as num).toInt()] = (item['id'] as num)
            .toInt();
      }
    }
  }

  CategoriaPuesto _categoria(String? n) {
    final v = (n ?? '').toLowerCase();
    if (v.contains('carne')) return CategoriaPuesto.carnes;
    if (v.contains('pesc')) return CategoriaPuesto.pescados;
    if (v.contains('abarrot')) return CategoriaPuesto.abarrotes;
    return CategoriaPuesto.verduras;
  }

  Future<Map<String, dynamic>> _enviar(
    String metodo,
    String ruta, {
    Map<String, dynamic>? body,
  }) async {
    final token = SesionState.token;
    if (token == null) throw CanastaException(tr('Tu sesión venció.'));
    try {
      final req =
          http.Request(metodo, ApiConfig.uri(ruta, baseUrlOverride: _baseUrl))
            ..headers.addAll({
              'Authorization': 'Bearer $token',
              'Content-Type': 'application/json',
            });
      if (body != null) req.body = jsonEncode(body);
      final res = await http.Response.fromStream(
        await _client.send(req).timeout(const Duration(seconds: 15)),
      );
      final decoded = jsonDecode(res.body);
      final data = decoded is Map<String, dynamic>
          ? decoded
          : <String, dynamic>{};
      if (res.statusCode < 200 || res.statusCode >= 300) {
        throw CanastaException(
          data['detail']?.toString() ?? tr('No pudimos actualizar tu canasta.'),
        );
      }
      return data;
    } on CanastaException {
      rethrow;
    } on TimeoutException {
      throw CanastaException(tr('El servidor tardó demasiado.'));
    } catch (_) {
      throw CanastaException(tr('No pudimos conectarnos con MiMercado+.'));
    }
  }
}

class _CambioPendiente {
  const _CambioPendiente({
    required this.puesto,
    required this.producto,
    required this.cantidad,
  });

  final Puesto puesto;
  final Producto producto;
  final double cantidad;
}
