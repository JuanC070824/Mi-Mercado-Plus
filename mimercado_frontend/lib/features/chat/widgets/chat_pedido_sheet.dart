import 'dart:async';

import 'package:flutter/cupertino.dart' show CupertinoIcons;
import 'package:flutter/material.dart';

import '../../../core/i18n/idioma.dart';
import '../../../core/theme/app_colors.dart';
import '../../../data/repositories/chat_api_repository.dart';

/// Acceso reconocible y consistente al chat en los tres perfiles.
class BotonChatPedido extends StatelessWidget {
  const BotonChatPedido({
    super.key,
    required this.texto,
    required this.onPressed,
  });

  final String texto;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: texto,
    child: FilledButton.icon(
      style: FilledButton.styleFrom(
        minimumSize: const Size(double.infinity, 56),
        backgroundColor: AppColors.azul,
        foregroundColor: Colors.white,
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      ),
      onPressed: onPressed,
      icon: const Icon(CupertinoIcons.chat_bubble_2_fill, size: 27),
      label: Text(
        texto,
        textAlign: TextAlign.center,
        style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
      ),
    ),
  );
}

Future<void> mostrarChatPedido(
  BuildContext context, {
  required int pedidoId,
  ChatApiRepository? repository,
}) => showModalBottomSheet<void>(
  context: context,
  isScrollControlled: true,
  useSafeArea: true,
  backgroundColor: Colors.white,
  builder: (_) => ChatPedidoSheet(pedidoId: pedidoId, repository: repository),
);

class ChatPedidoSheet extends StatefulWidget {
  const ChatPedidoSheet({super.key, required this.pedidoId, this.repository});

  final int pedidoId;
  final ChatApiRepository? repository;

  @override
  State<ChatPedidoSheet> createState() => _ChatPedidoSheetState();
}

class _ChatPedidoSheetState extends State<ChatPedidoSheet> {
  late final ChatApiRepository _repo = widget.repository ?? ChatApiRepository();
  final _texto = TextEditingController();
  final _scroll = ScrollController();
  Timer? _timer;
  Map<String, dynamic>? _datos;
  int? _seleccionado;
  bool _cargando = true;
  bool _enviando = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _cargar();
    _timer = Timer.periodic(
      const Duration(seconds: 5),
      (_) => _cargar(silencioso: true),
    );
  }

  @override
  void dispose() {
    _timer?.cancel();
    _texto.dispose();
    _scroll.dispose();
    super.dispose();
  }

  List<Map<String, dynamic>> get _conversaciones => [
    for (final item in _datos?['conversaciones'] as List? ?? const [])
      Map<String, dynamic>.from(item as Map),
  ];

  Map<String, dynamic>? get _conversacion {
    final conversaciones = _conversaciones;
    if (conversaciones.isEmpty) {
      return null;
    }
    return conversaciones.firstWhere(
      (x) => x['usuario_id'] == _seleccionado,
      orElse: () => conversaciones.first,
    );
  }

  Future<void> _cargar({bool silencioso = false}) async {
    if (!silencioso && mounted) {
      setState(() => _cargando = true);
    }
    try {
      final datos = await _repo.cargar(widget.pedidoId);
      if (!mounted) {
        return;
      }
      final conversaciones = datos['conversaciones'] as List? ?? const [];
      setState(() {
        _datos = datos;
        _error = null;
        _cargando = false;
        if (_seleccionado == null && conversaciones.isNotEmpty) {
          _seleccionado = (conversaciones.first as Map)['usuario_id'] as int;
        }
      });
      WidgetsBinding.instance.addPostFrameCallback((_) => _irAlFinal());
    } on ChatException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.mensaje;
          _cargando = false;
        });
      }
    }
  }

  void _irAlFinal() {
    if (!_scroll.hasClients) {
      return;
    }
    _scroll.jumpTo(_scroll.position.maxScrollExtent);
  }

  Future<void> _enviar([String? predefinido]) async {
    final conversacion = _conversacion;
    final texto = (predefinido ?? _texto.text).trim();
    if (conversacion == null || texto.isEmpty || _enviando) {
      return;
    }
    setState(() {
      _enviando = true;
      _error = null;
    });
    try {
      await _repo.enviar(
        widget.pedidoId,
        conversacion['usuario_id'] as int,
        texto,
      );
      if (predefinido == null) {
        _texto.clear();
      }
      await _cargar(silencioso: true);
    } on ChatException catch (e) {
      if (mounted) {
        setState(() => _error = e.mensaje);
      }
    } finally {
      if (mounted) {
        setState(() => _enviando = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final alto = MediaQuery.sizeOf(context).height * .82;
    return SizedBox(
      height: alto,
      child: Column(
        children: [
          _cabecera(),
          if (_cargando && _datos == null)
            const Expanded(child: Center(child: CircularProgressIndicator()))
          else
            Expanded(child: _contenido()),
        ],
      ),
    );
  }

  Widget _cabecera() => Container(
    color: AppColors.azul,
    padding: const EdgeInsets.fromLTRB(16, 10, 8, 10),
    child: Row(
      children: [
        const Icon(
          CupertinoIcons.chat_bubble_2_fill,
          color: Colors.white,
          size: 28,
        ),
        const SizedBox(width: 10),
        Expanded(
          child: Text(
            tr('Mensajes del pedido'),
            style: const TextStyle(
              color: Colors.white,
              fontSize: 21,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        IconButton(
          tooltip: tr('Cerrar'),
          onPressed: () => Navigator.pop(context),
          icon: const Icon(Icons.close, color: Colors.white),
        ),
      ],
    ),
  );

  Widget _contenido() {
    final conversaciones = _conversaciones;
    final conversacion = _conversacion;
    final activo = _datos?['activo'] == true;
    if (_datos?['vencido'] == true) {
      return _vacio(
        Icons.timer_off_outlined,
        tr('Este chat se eliminó 24 horas después de terminar el pedido.'),
      );
    }
    return Column(
      children: [
        if (conversaciones.length > 1)
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
            child: Row(
              children: [
                for (final item in conversaciones)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(item['nombre']?.toString() ?? ''),
                      avatar: Icon(
                        item['tipo'] == 'repartidor'
                            ? Icons.delivery_dining
                            : Icons.storefront_outlined,
                      ),
                      selected: item['usuario_id'] == _seleccionado,
                      onSelected: (_) => setState(
                        () => _seleccionado = item['usuario_id'] as int,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        if (conversacion != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
            child: Row(
              children: [
                const Icon(Icons.person_outline, color: AppColors.azul),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    conversacion['nombre']?.toString() ?? '',
                    style: const TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
          ),
        if (_error != null)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
            child: Text(
              _error!,
              style: const TextStyle(color: AppColors.error, fontSize: 16),
            ),
          ),
        Expanded(
          child: conversacion == null
              ? _vacio(
                  Icons.forum_outlined,
                  tr('Aún no hay una persona disponible para conversar.'),
                )
              : _mensajes(conversacion),
        ),
        if (!activo)
          Container(
            width: double.infinity,
            color: AppColors.avisoFondo,
            padding: const EdgeInsets.all(12),
            child: Text(
              tr('El pedido terminó. Puedes leer este chat durante 24 horas.'),
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
            ),
          )
        else if (conversacion != null)
          _entrada(conversacion),
      ],
    );
  }

  Widget _mensajes(Map<String, dynamic> conversacion) {
    final mensajes = conversacion['mensajes'] as List? ?? const [];
    if (mensajes.isEmpty) {
      return _vacio(
        Icons.waving_hand_outlined,
        tr('Todavía no hay mensajes. Puedes enviar uno abajo.'),
      );
    }
    return ListView.builder(
      controller: _scroll,
      padding: const EdgeInsets.all(16),
      itemCount: mensajes.length,
      itemBuilder: (_, index) {
        final mensaje = Map<String, dynamic>.from(mensajes[index] as Map);
        final propio = mensaje['propio'] == true;
        return Align(
          alignment: propio ? Alignment.centerRight : Alignment.centerLeft,
          child: Container(
            constraints: const BoxConstraints(maxWidth: 300),
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: BoxDecoration(
              color: propio ? AppColors.azul : AppColors.azulClaro,
              borderRadius: BorderRadius.circular(16),
              border: propio ? null : Border.all(color: AppColors.azul),
            ),
            child: Text(
              mensaje['texto']?.toString() ?? '',
              style: TextStyle(
                color: propio ? Colors.white : AppColors.texto,
                fontSize: 17,
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _entrada(Map<String, dynamic> conversacion) {
    final predefinidos = conversacion['predefinidos'] as List? ?? const [];
    return Material(
      elevation: 8,
      color: Colors.white,
      child: Padding(
        padding: EdgeInsets.fromLTRB(
          12,
          8,
          12,
          MediaQuery.viewInsetsOf(context).bottom + 10,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              tr('Mensajes rápidos'),
              style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: [
                  for (final mensaje in predefinidos)
                    Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ActionChip(
                        label: Text(mensaje.toString()),
                        onPressed: _enviando
                            ? null
                            : () => _enviar(mensaje.toString()),
                      ),
                    ),
                ],
              ),
            ),
            const SizedBox(height: 6),
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(
                  child: TextField(
                    controller: _texto,
                    enabled: !_enviando,
                    minLines: 1,
                    maxLines: 3,
                    maxLength: 300,
                    textCapitalization: TextCapitalization.sentences,
                    decoration: InputDecoration(
                      hintText: tr('Escribe un mensaje'),
                      counterText: '',
                      border: const OutlineInputBorder(),
                    ),
                    onSubmitted: (_) => _enviar(),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  tooltip: tr('Enviar mensaje'),
                  onPressed: _enviando ? null : _enviar,
                  constraints: const BoxConstraints(
                    minWidth: 52,
                    minHeight: 52,
                  ),
                  icon: _enviando
                      ? const SizedBox.square(
                          dimension: 20,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Icon(Icons.send),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _vacio(IconData icono, String texto) => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icono, size: 48, color: AppColors.textoSecundario),
          const SizedBox(height: 8),
          Text(
            texto,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 17),
          ),
        ],
      ),
    ),
  );
}
