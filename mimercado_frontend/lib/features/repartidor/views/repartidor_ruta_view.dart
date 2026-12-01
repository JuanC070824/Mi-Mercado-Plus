import '../../../core/widgets/aviso_pago_pedido.dart';
import 'package:flutter/material.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/componentes_app.dart';
import '../../../data/models/pedido.dart';
import '../widgets/piezas_repartidor.dart';

import 'package:mimercado_frontend/core/i18n/idioma.dart';

/// Recojo por paradas: cualquier bolsa lista puede recogerse sin bloquear las
/// demás. El número de parada se conserva como orden sugerido.
class RepartidorRutaView extends StatelessWidget {
  const RepartidorRutaView({
    super.key,
    required this.pedido,
    this.datos = const {},
    required this.ocupado,
    required this.alRecoger,
    required this.alAvisar,
    required this.alSalir,
  });
  final Pedido pedido;
  final Map<String, dynamic> datos;
  final bool ocupado;
  final ValueChanged<PedidoPuesto> alRecoger;
  final VoidCallback alAvisar;
  final VoidCallback alSalir;

  @override
  Widget build(BuildContext context) {
    final partes = [...pedido.puestosActivos]
      ..sort((a, b) => a.parada.compareTo(b.parada));
    final recogidos = partes
        .where((x) => x.estado == EstadoPedidoPuesto.recogido)
        .length;
    final faltan = partes.length - recogidos;
    final listo = partes.isNotEmpty && faltan == 0;
    final mercadoRaw = datos['mercado'];
    final mercado = mercadoRaw is Map ? mercadoRaw : const {};
    final mercadoNombre = mercado['nombre']?.toString().trim() ?? '';
    final mercadoDireccion = mercado['direccion']?.toString().trim() ?? '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          tr('Pedido de {0}', [pedido.clienteNombre]),
          style: const TextStyle(
            fontSize: 17,
            color: AppColors.textoSecundario,
          ),
        ),
        AvisoPagoPedido(
          datos: datos,
          ganancia: (datos['ganancia_repartidor_centavos'] as num?)?.toInt(),
        ),
        if (mercadoNombre.isNotEmpty || mercadoDireccion.isNotEmpty)
          TarjetaApp(
            color: AppColors.azulClaro,
            colorBorde: AppColors.azul,
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Icon(Icons.location_on_outlined, color: AppColors.azul),
                const SizedBox(width: 8),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (mercadoNombre.isNotEmpty)
                        Text(
                          mercadoNombre,
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      if (mercadoDireccion.isNotEmpty)
                        Text(
                          mercadoDireccion,
                          style: const TextStyle(fontSize: 16),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        TituloRepartidor(
          tr('Recogidos {0} de {1} puestos', [recogidos, partes.length]),
        ),
        LinearProgressIndicator(
          value: partes.isEmpty ? 0 : recogidos / partes.length,
          minHeight: 10,
          borderRadius: BorderRadius.circular(5),
          semanticsLabel: tr('Avance del recojo: {0} de {1}', [
            recogidos,
            partes.length,
          ]),
        ),
        if (!listo)
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton.icon(
              style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
              onPressed: ocupado ? null : alAvisar,
              icon: const Icon(Icons.notifications_active_outlined),
              label: Text(
                tr('Avisar: estoy recogiendo'),
                style: TextStyle(fontSize: 17),
              ),
            ),
          ),
        for (final pp in partes)
          _Parada(
            parte: pp,
            habilitada: pp.estado == EstadoPedidoPuesto.listo,
            ocupado: ocupado,
            alRecoger: () => alRecoger(pp),
          ),
        const SizedBox(height: 8),
        if (!listo)
          Text(
            faltan == 1
                ? tr('Falta 1 bolsa.')
                : tr('Faltan {0} bolsas.', [faltan]),
            textAlign: TextAlign.center,
            style: const TextStyle(
              fontSize: 17,
              color: AppColors.textoSecundario,
            ),
          ),
        AccionRepartidor(
          tr('Ir a entregar'),
          listo ? alSalir : null,
          ocupado: ocupado,
        ),
      ],
    );
  }
}

class _Parada extends StatelessWidget {
  const _Parada({
    required this.parte,
    required this.habilitada,
    required this.ocupado,
    required this.alRecoger,
  });
  final PedidoPuesto parte;
  final bool habilitada;
  final bool ocupado;
  final VoidCallback alRecoger;

  @override
  Widget build(BuildContext context) {
    final recogida = parte.estado == EstadoPedidoPuesto.recogido;
    final lista = parte.estado == EstadoPedidoPuesto.listo;
    final ubicacionInterna = [
      if ((parte.puesto.referencia ?? '').trim().isNotEmpty)
        parte.puesto.referencia!.trim(),
      if ((parte.puesto.numero ?? '').trim().isNotEmpty)
        tr('Puesto {0}', [parte.puesto.numero!.trim()]),
    ].join(' · ');
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: TarjetaApp(
        color: recogida ? AppColors.fondo : AppColors.blanco,
        colorBorde: habilitada ? AppColors.azul : AppColors.borde,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            MergeSemantics(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Text(
                    '${parte.parada}. ${parte.puesto.nombre}',
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  Text(
                    tr('Atiende: {0}', [parte.puesto.casero]),
                    style: const TextStyle(
                      fontSize: 16,
                      color: AppColors.textoSecundario,
                    ),
                  ),
                  if (ubicacionInterna.isNotEmpty) ...[
                    const SizedBox(height: 4),
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Icon(
                          Icons.store_mall_directory_outlined,
                          color: AppColors.azul,
                          size: 21,
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            ubicacionInterna,
                            style: const TextStyle(
                              fontSize: 17,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                  const SizedBox(height: 8),
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: recogida
                        ? EtiquetaEstado(
                            texto: tr('Recogida'),
                            icono: Icons.done_all,
                            tipo: TipoEstado.exito,
                          )
                        : lista
                        ? EtiquetaEstado(
                            texto: tr('Lista para recoger'),
                            icono: Icons.shopping_bag_outlined,
                            tipo: TipoEstado.exito,
                          )
                        : EtiquetaEstado(
                            texto: tr('Preparando'),
                            icono: Icons.hourglass_top,
                          ),
                  ),
                ],
              ),
            ),
            if (habilitada && lista)
              AccionRepartidor(
                tr('Recogí la bolsa'),
                alRecoger,
                ocupado: ocupado,
              )
            else if (habilitada)
              Padding(
                padding: EdgeInsets.only(top: 8),
                child: Text(
                  tr('Espera a que el casero la tenga lista.'),
                  style: TextStyle(fontSize: 17),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
