import 'dart:async';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/config/api_config.dart';
import '../../../core/utils/formato.dart';
import '../../../core/utils/voz_service.dart';
import '../../../core/widgets/botones_app.dart';
import '../../../core/widgets/componentes_app.dart';
import '../../../core/widgets/mensaje_error.dart';
import '../../../core/widgets/soporte_dialog.dart';
import '../../../data/models/canasta.dart';
import '../../../data/models/puesto.dart';
import '../../../data/models/usuario.dart';
import '../../../data/repositories/repositorios_app.dart';
import '../../../data/repositories/canasta_api_repository.dart';
import '../../../data/repositories/catalogo_repository.dart';
import '../../../data/repositories/catalogo_api_repository.dart';
import '../widgets/componentes_inicio.dart';
import '../widgets/encabezado_inicio.dart';
import '../widgets/escuchar_voz_dialog.dart';
import '../widgets/lo_que_siempre_pides.dart';
import '../../canasta/widgets/acciones_canasta.dart';
import '../widgets/selector_mercado_sheet.dart';

import 'package:mimercado_frontend/core/i18n/idioma.dart';

class InicioScreen extends StatefulWidget {
  const InicioScreen({super.key, required this.usuario, this.voz});
  final Usuario usuario;
  final VozService? voz;

  @override
  State<InicioScreen> createState() => _InicioScreenState();
}

class _InicioScreenState extends State<InicioScreen> {
  late final CatalogoRepository _repo;
  final _busqueda = TextEditingController();
  Timer? _espera;

  SeleccionMercado? _seleccion; // null = aún no eligió mercado
  Map<int, String> _nombresMercado = {};
  CategoriaPuesto? _categoria;
  List<Puesto> _puestos = [];
  List<ProductoFrecuente> _frecuentes = [];
  bool _cargando = true;
  String? _errorCarga;
  int _consultaId = 0;

  bool get _hayFiltros =>
      _categoria != null || _busqueda.text.trim().isNotEmpty;

  @override
  void initState() {
    super.initState();
    _repo = ApiConfig.configurada
        ? CatalogoApiRepository.instancia
        : CatalogoRepositoryMock();
    final canasta = canastaApp;
    if (canasta is CanastaApiRepository) {
      // Se adelanta esta descarga mientras la persona mira el inicio para que
      // su primer toque en + o − también responda al instante.
      unawaited(canasta.cargar().catchError((_) => canasta.canasta.value));
    }
    _cargarNombres();
    _cargarPuestos();
  }

  @override
  void dispose() {
    _espera?.cancel();
    _busqueda.dispose();
    super.dispose();
  }

  // ---------- Datos ----------

  Future<void> _cargarNombres() async {
    final l = await _repo.mercados();
    if (!mounted) return;
    setState(() {
      _nombresMercado = {for (final m in l) m.mercado.id: m.mercado.nombre};
    });
  }

  Future<void> _cargarPuestos() async {
    final id = ++_consultaId;
    setState(() {
      _cargando = true;
      _errorCarga = null;
    });
    try {
      final sel = _seleccion;
      final texto = _busqueda.text.trim();
      final List<Puesto> r;
      if (!_hayFiltros) _cargarFrecuentes(sel?.mercado.id, id);
      if (sel == null) {
        r = await _repo.masQueridos();
      } else if (_categoria == null && texto.isEmpty) {
        r = await _repo.masQueridos(mercadoId: sel.mercado.id);
      } else {
        r = await _repo.buscar(
          mercadoId: sel.mercado.id,
          categoria: _categoria,
          texto: texto,
        );
      }
      if (!mounted || id != _consultaId) return;
      setState(() {
        _puestos = r;
        _cargando = false;
      });
    } catch (_) {
      if (!mounted || id != _consultaId) return;
      setState(() {
        _cargando = false;
        _errorCarga = tr(
          'No pudimos cargar los caseros. Revisa tu conexión e inténtalo de nuevo.',
        );
      });
    }
  }

  /// RF-20: solo con API y sesión de cliente; si falla, la sección no aparece.
  Future<void> _cargarFrecuentes(int? mercadoId, int consulta) async {
    final repo = _repo;
    if (repo is! CatalogoApiRepository) return;
    final r = await repo.loQueSiemprePides(mercadoId: mercadoId);
    if (!mounted || consulta != _consultaId) return;
    setState(() => _frecuentes = r.take(4).toList());
  }

  // ---------- Acciones ----------

  Future<void> _agregarFrecuente(ProductoFrecuente f) async {
    final ok = await cambiarCanasta(
      context,
      f.puesto,
      () => canastaApp.agregar(f.puesto, f.producto),
    );
    if (ok && mounted) {
      _aviso(tr('Agregamos {0} a tu canasta.', [f.producto.nombre]));
    }
  }

  void _aviso(String texto) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(texto, style: const TextStyle(fontSize: 18))),
    );
  }

  /// Abre el selector. Devuelve true si el cliente eligió un mercado.
  Future<bool> _elegirMercado({String? mensaje}) async {
    final r = await mostrarSelectorMercado(
      context,
      repo: _repo,
      actual: _seleccion?.mercado,
      latitud: _seleccion?.latitud,
      longitud: _seleccion?.longitud,
      mensaje: mensaje,
    );
    if (r == null || !mounted) return false;
    // Un repartidor solo recoge en un mercado: cambiar de mercado vacía la canasta.
    final canasta = canastaApp;
    final mercadoCanasta = canasta.canasta.value.mercadoId;
    if (mercadoCanasta != null && mercadoCanasta != r.mercado.id) {
      final seguir = await confirmar(
        context,
        titulo: tr('¿Cambiar de mercado?'),
        texto: tr(
          'Tu canasta tiene productos de otro mercado. Si cambias de mercado, se vaciará tu canasta.',
        ),
        textoSi: tr('Sí, vaciar y cambiar'),
      );
      if (!seguir || !mounted) return false;
      await canasta.vaciar();
      if (!mounted) return false;
    }
    setState(() => _seleccion = r);
    return true;
  }

  Future<void> _tocarBarraMercado() async {
    if (await _elegirMercado()) _cargarPuestos();
  }

  Future<void> _tocarCategoria(CategoriaPuesto c) async {
    if (_seleccion == null) {
      final ok = await _elegirMercado(
        mensaje: tr('Elige tu mercado para ver {0}.', [c.nombre.toLowerCase()]),
      );
      if (!ok) return;
      setState(() => _categoria = c);
    } else {
      setState(() => _categoria = _categoria == c ? null : c);
    }
    _cargarPuestos();
  }

  Future<void> _pedirMercadoParaBuscar() async {
    final ok = await _elegirMercado(
      mensaje: tr(
        'Primero elige tu mercado: la búsqueda funciona dentro del mercado que selecciones.',
      ),
    );
    if (ok) _cargarPuestos();
  }

  /// RF-08: lo que dice el cliente se escribe en el buscador del mercado elegido.
  Future<void> _buscarPorVoz() async {
    final voz = widget.voz ?? VozSpeechToText.instancia;
    if (!await voz.preparar()) {
      if (mounted) {
        _aviso(
          tr(
            'No pudimos usar el micrófono. Revisa el permiso o escribe tu búsqueda.',
          ),
        );
      }
      return;
    }
    if (!mounted) return;
    final texto = (await escucharBusqueda(context, voz))?.trim() ?? '';
    if (!mounted || texto.isEmpty) return;
    _espera?.cancel();
    _busqueda.text = texto;
    _cargarPuestos();
  }

  void _alEscribir(String _) {
    _espera?.cancel();
    _espera = Timer(const Duration(milliseconds: 300), _cargarPuestos);
  }

  void _limpiarBusqueda() {
    _busqueda.clear();
    _cargarPuestos();
  }

  void _quitarFiltros() {
    _busqueda.clear();
    setState(() => _categoria = null);
    _cargarPuestos();
  }

  // ---------- Interfaz ----------

  @override
  Widget build(BuildContext context) {
    final primerNombre = widget.usuario.nombres.split(' ').first;
    final sel = _seleccion;

    return Scaffold(
      body: SingleChildScrollView(
        child: Column(
          children: [
            EncabezadoInicio(
              nombre: primerNombre,
              controlador: _busqueda,
              busquedaBloqueada: sel == null,
              onTapBusquedaBloqueada: _pedirMercadoParaBuscar,
              onCambio: _alEscribir,
              onLimpiar: _limpiarBusqueda,
              onVoz: () =>
                  sel == null ? _pedirMercadoParaBuscar() : _buscarPorVoz(),
              onSoporte: () => mostrarSoporte(context),
            ),
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 480),
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(16, 20, 16, 40),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const _TarjetaMiCanasta(),
                      const SizedBox(height: 28),
                      Semantics(
                        header: true,
                        child: Text(
                          tr('¿Qué necesitas hoy?'),
                          style: TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                            color: AppColors.texto,
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      _gridCategorias(),
                      const SizedBox(height: 20),
                      BarraMercado(
                        mercado: sel?.mercado,
                        distanciaTexto: sel?.item.distanciaTexto,
                        onTap: _tocarBarraMercado,
                      ),
                      const SizedBox(height: 28),
                      if (!_hayFiltros)
                        LoQueSiemprePides(
                          productos: _frecuentes,
                          onAgregar: _agregarFrecuente,
                        ),
                      _seccionCaseros(),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _gridCategorias() {
    const todas = CategoriaPuesto.values;
    return Column(
      children: [
        for (var i = 0; i < todas.length; i += 2) ...[
          if (i > 0) const SizedBox(height: 12),
          IntrinsicHeight(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                for (final c in todas.skip(i).take(2)) ...[
                  if (c != todas[i]) const SizedBox(width: 12),
                  Expanded(
                    child: TarjetaCategoria(
                      categoria: c,
                      seleccionada: _categoria == c,
                      onTap: () => _tocarCategoria(c),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ],
      ],
    );
  }

  String _titulo() {
    final texto = _busqueda.text.trim();
    if (texto.isNotEmpty) return tr('Resultados para “{0}”', [texto]);
    if (_categoria != null) return _categoria!.nombre;
    return tr('Tus caseros más queridos');
  }

  String _subtitulo() {
    final sel = _seleccion;
    if (_cargando) return tr('Buscando…');
    if (sel == null) {
      return tr(
        'De todos los mercados. Elige uno para filtrar por rubro y buscar.',
      );
    }
    if (!_hayFiltros) return tr('En {0}', [sel.mercado.nombre]);
    final n = _puestos.length;
    return tr('{0} {1} en {2}', [
      n,
      n == 1 ? tr('casero encontrado') : tr('caseros encontrados'),
      sel.mercado.nombre,
    ]);
  }

  Widget _seccionCaseros() {
    final sel = _seleccion;

    final Widget contenido;
    if (_cargando) {
      contenido = Padding(
        padding: EdgeInsets.symmetric(vertical: 32),
        child: Center(
          child: CircularProgressIndicator(
            semanticsLabel: tr('Cargando caseros'),
          ),
        ),
      );
    } else if (_errorCarga != null) {
      contenido = Column(
        children: [
          MensajeError(_errorCarga!),
          const SizedBox(height: 12),
          BotonSecundario(texto: tr('Reintentar'), onPressed: _cargarPuestos),
        ],
      );
    } else if (_puestos.isEmpty) {
      contenido = Column(
        children: [
          Semantics(
            liveRegion: true,
            child: Text(
              tr(
                'No encontramos caseros{0} con esos datos. Prueba con otro rubro o con otra palabra.',
                [
                  sel == null ? '' : tr(' en {0}', [sel.mercado.nombre]),
                ],
              ),
              style: const TextStyle(fontSize: 18, color: AppColors.texto),
            ),
          ),
          const SizedBox(height: 12),
          BotonSecundario(
            texto: tr('Quitar filtros'),
            onPressed: _quitarFiltros,
          ),
        ],
      );
    } else {
      contenido = Column(
        children: [
          for (var i = 0; i < _puestos.length; i++) ...[
            if (i > 0) const SizedBox(height: 12),
            TarjetaCasero(
              puesto: _puestos[i],
              nombreMercado: sel == null
                  ? _nombresMercado[_puestos[i].mercadoId]
                  : null,
              onTap: () => context.push('/inicio/puesto/${_puestos[i].id}'),
            ),
          ],
        ],
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Expanded(
              child: Semantics(
                header: true,
                child: Text(
                  _titulo(),
                  style: const TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w800,
                    color: AppColors.texto,
                  ),
                ),
              ),
            ),
            if (_hayFiltros)
              TextButton(
                onPressed: _quitarFiltros,
                style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
                child: Text(
                  tr('Quitar filtros'),
                  style: TextStyle(fontSize: 17, color: AppColors.azul),
                ),
              ),
          ],
        ),
        Semantics(
          liveRegion: true, // el lector de pantalla anuncia el nuevo conteo
          child: Text(
            _subtitulo(),
            style: const TextStyle(
              fontSize: 17,
              color: AppColors.textoSecundario,
            ),
          ),
        ),
        const SizedBox(height: 12),
        contenido,
      ],
    );
  }
}

/// C1 · Tarjeta "Mi canasta · total". Solo aparece si la canasta tiene algo.
class _TarjetaMiCanasta extends StatelessWidget {
  const _TarjetaMiCanasta();

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<Canasta>(
      valueListenable: canastaApp.canasta,
      builder: (context, c, _) {
        if (c.vacia) return const SizedBox.shrink();
        final n = c.cantidadProductos;
        return Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Semantics(
            button: true,
            label: tr('Mi canasta: {0} {1}, {2}. Ver canasta', [
              n,
              n == 1 ? tr('producto') : tr('productos'),
              soles(c.totalProductos),
            ]),
            excludeSemantics: true,
            child: InkWell(
              onTap: () => context.go('/canasta'),
              borderRadius: BorderRadius.circular(18),
              child: TarjetaApp(
                color: AppColors.azulClaro,
                colorBorde: AppColors.azul,
                child: Row(
                  children: [
                    const Icon(
                      Icons.shopping_basket_rounded,
                      size: 36,
                      color: AppColors.azul,
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            tr('Mi canasta · {0} {1}', [
                              n,
                              n == 1 ? tr('producto') : tr('productos'),
                            ]),
                            style: const TextStyle(
                              fontSize: 18,
                              color: AppColors.texto,
                            ),
                          ),
                          Text(
                            soles(c.totalProductos),
                            style: const TextStyle(
                              fontSize: 22,
                              fontWeight: FontWeight.w800,
                              color: AppColors.texto,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Icon(
                      Icons.chevron_right,
                      size: 32,
                      color: AppColors.azul,
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
