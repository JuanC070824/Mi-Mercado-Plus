from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name='DispositivoPush',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('usuario_id', models.BigIntegerField(db_index=True)),
                ('token', models.CharField(max_length=512, unique=True)),
                ('plataforma', models.CharField(default='android', max_length=20)),
                ('activo', models.BooleanField(default=True)),
                ('creado_en', models.DateTimeField(default=django.utils.timezone.now)),
                ('actualizado_en', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'dispositivos_push',
                'indexes': [models.Index(fields=['usuario_id', 'activo'], name='push_usuario_activo')],
            },
        ),
    ]
