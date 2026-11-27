from contextlib import contextmanager
from io import BytesIO
import re
from urllib.parse import urlsplit
from uuid import uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage


RUTA_FOTO = re.compile(r'materiales/[0-9a-f]{32}\.png\Z')


def url_foto(nombre):
    if not nombre:
        return ''
    if RUTA_FOTO.fullmatch(nombre):
        return default_storage.url(nombre)
    try:
        url = urlsplit(nombre)
    except ValueError:
        return ''
    if url.scheme in ('http', 'https') and url.netloc:
        return nombre
    return ''


class FotoReferenciaField(forms.FileField):
    def __init__(self):
        super().__init__(
            label='Foto de referencia',
            required=False,
            widget=forms.FileInput(attrs={'accept': 'image/jpeg,image/png,image/webp'}),
            help_text='JPG, PNG o WebP de hasta 5 MB.',
        )

    def clean(self, data, initial=None):
        archivo = super().clean(data, initial)
        if not archivo:
            return None
        if archivo.size > 5 * 1024 * 1024:
            raise ValidationError('La foto debe pesar como máximo 5 MB.')

        from PIL import Image, ImageOps

        salida = BytesIO()
        try:
            with Image.open(archivo, formats=('JPEG', 'PNG', 'WEBP')) as imagen:
                if imagen.width * imagen.height > 20_000_000:
                    raise ValidationError('La foto debe tener máximo 20 megapíxeles.')
                imagen = ImageOps.exif_transpose(imagen)
                imagen.thumbnail((1200, 1200))
                transparencia = 'A' in imagen.getbands() or 'transparency' in imagen.info
                imagen = imagen.convert('RGBA' if transparencia else 'RGB')
                limpia = Image.new(imagen.mode, imagen.size)
                limpia.paste(imagen)
                limpia.save(salida, 'PNG')
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise ValidationError('Sube una imagen JPG, PNG o WebP válida.') from error
        return ContentFile(salida.getvalue())


@contextmanager
def guardar_foto(archivo):
    nombre = default_storage.save(f'materiales/{uuid4().hex}.png', archivo) if archivo else None
    try:
        yield nombre
    except Exception:
        retirar_foto(nombre)
        raise


def retirar_foto(nombre):
    if nombre and RUTA_FOTO.fullmatch(nombre):
        default_storage.delete(nombre)
