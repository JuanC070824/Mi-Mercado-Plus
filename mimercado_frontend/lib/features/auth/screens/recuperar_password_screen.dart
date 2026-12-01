import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../../core/i18n/idioma.dart';
import '../../../core/theme/app_colors.dart';
import '../../../core/widgets/componentes_app.dart';
import '../../../core/widgets/encabezado_azul.dart';
import '../../../core/widgets/soporte_dialog.dart';
import '../../../data/models/rol.dart';

/// Recuperación temporalmente asistida por una persona de soporte.
class RecuperarPasswordScreen extends StatelessWidget {
  const RecuperarPasswordScreen({super.key, this.rol = Rol.cliente});

  final Rol rol;

  static const loginPorRol = {
    Rol.cliente: '/cliente/login',
    Rol.comerciante: '/casero/login',
    Rol.repartidor: '/repartidor/login',
    Rol.administrador: '/admin/login',
  };

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(
        children: [
          EncabezadoAzul(titulo: tr('Recuperar contraseña')),
          Expanded(
            child: SingleChildScrollView(
              padding: const EdgeInsets.fromLTRB(24, 32, 24, 32),
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 480),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Icon(
                        Icons.support_agent,
                        size: 72,
                        color: AppColors.azul,
                      ),
                      const SizedBox(height: 16),
                      Text(
                        tr('Se agregará próximamente'),
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 26,
                          fontWeight: FontWeight.w800,
                          color: AppColors.texto,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Text(
                        tr(
                          'Por ahora, una persona de soporte te ayudará a recuperar el acceso a tu cuenta.',
                        ),
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 18,
                          height: 1.4,
                          color: AppColors.textoSecundario,
                        ),
                      ),
                      const SizedBox(height: 24),
                      TarjetaApp(
                        color: AppColors.azulClaro,
                        colorBorde: AppColors.azul,
                        child: Column(
                          children: [
                            const Icon(
                              Icons.phone_in_talk_outlined,
                              size: 36,
                              color: AppColors.azul,
                            ),
                            const SizedBox(height: 8),
                            Text(
                              tr('Llama al {0}', [numeroSoporte]),
                              textAlign: TextAlign.center,
                              style: const TextStyle(
                                fontSize: 22,
                                fontWeight: FontWeight.w800,
                                color: AppColors.azul,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              tr('Lunes a sábado, de 6:00 a 20:00'),
                              textAlign: TextAlign.center,
                              style: const TextStyle(fontSize: 16),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 24),
                      FilledButton.icon(
                        style: FilledButton.styleFrom(
                          minimumSize: const Size.fromHeight(56),
                          backgroundColor: AppColors.azul,
                        ),
                        onPressed: () => mostrarSoporte(context),
                        icon: const Icon(Icons.call),
                        label: Text(
                          tr('Llamar a soporte'),
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        style: OutlinedButton.styleFrom(
                          minimumSize: const Size.fromHeight(52),
                        ),
                        onPressed: () => context.go(loginPorRol[rol]!),
                        icon: const Icon(Icons.arrow_back),
                        label: Text(
                          tr('Volver a iniciar sesión'),
                          style: const TextStyle(fontSize: 17),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
