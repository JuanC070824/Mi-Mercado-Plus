from django.db import models
from django.utils import timezone


class DispositivoPush(models.Model):
    """Instalaciones Android autorizadas para recibir avisos de una cuenta."""

    usuario_id = models.BigIntegerField(db_index=True)
    token = models.CharField(max_length=512, unique=True)
    plataforma = models.CharField(max_length=20, default='android')
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(default=timezone.now)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'dispositivos_push'
        indexes = [
            models.Index(
                fields=['usuario_id', 'activo'],
                name='push_usuario_activo',
            )
        ]
