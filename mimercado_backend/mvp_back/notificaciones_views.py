from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from push_notifications.models import DispositivoPush


class DispositivoPushView(APIView):
    def post(self, request):
        token = request.data.get('token')
        if not isinstance(token, str) or not 20 <= len(token.strip()) <= 512:
            raise ValidationError('El identificador del dispositivo no es válido.')
        token = token.strip()
        dispositivo, creado = DispositivoPush.objects.update_or_create(
            token=token,
            defaults={
                'usuario_id': request.user.pk,
                'plataforma': 'android',
                'activo': True,
            },
        )
        return Response({'registrado': True, 'creado': creado, 'id': dispositivo.pk})

    def delete(self, request):
        token = request.data.get('token')
        if isinstance(token, str) and token.strip():
            DispositivoPush.objects.filter(
                token=token.strip(), usuario_id=request.user.pk,
            ).delete()
        return Response(status=204)
