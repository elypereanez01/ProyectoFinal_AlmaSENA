from getpass import getpass

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from inventario.models import (
    Categorias, Fichas, Formaciones, InstructorFicha, MaterialFormacion,
    Materiales, MovimientosInventario, Roles, Usuarios,
)


class Command(BaseCommand):
    help = 'Carga cinco cuentas ficticias, una ficha y dos materiales en una base de demostración vacía.'

    def handle(self, *args, **options):
        if any(model.objects.exists() for model in (Usuarios, Fichas, Formaciones, Materiales)):
            raise CommandError('Usa una base de demostración vacía con el esquema de AlmaSENA instalado.')

        password = getpass('Contraseña temporal para las cuentas de demostración: ')
        if not password or password != getpass('Confirma la contraseña: '):
            raise CommandError('Escribe una contraseña y confírmala correctamente.')

        with transaction.atomic():
            cuentas = {}
            for nombre in ('ADMINISTRADOR', 'INSTRUCTOR', 'COORDINACION', 'ALMACEN', 'SUBDIRECCION'):
                rol, _ = Roles.objects.get_or_create(nombre=nombre)
                cuentas[nombre] = Usuarios.objects.create(
                    id_rol=rol, nombre=nombre.title(), apellido='Demo',
                    correo=f'{nombre.lower()}.demo@sena.edu.co',
                    estado='ACTIVO', contrasena=make_password(password),
                )

            programa = Formaciones.objects.create(nombre='Desarrollo de software', nivel='Tecnólogo', estado='ACTIVO')
            ficha = Fichas.objects.create(id_formacion=programa, numero_ficha='1001', jornada='Mañana', estado='ACTIVA')
            InstructorFicha.objects.create(id_usuario=cuentas['INSTRUCTOR'], id_ficha=ficha)
            categoria, _ = Categorias.objects.get_or_create(nombre='Herramientas')
            for codigo, nombre, stock in (
                ('DEMO-001', 'Destornillador de práctica', 5),
                ('DEMO-002', 'Alicate de práctica', 2),
            ):
                material = Materiales.objects.create(
                    id_categoria=categoria, codigo=codigo, nombre=nombre, unidad_medida='Unidad',
                    stock_actual=stock, stock_minimo=2, estado='DISPONIBLE',
                )
                MaterialFormacion.objects.create(id_material=material, id_formacion=programa)
                MovimientosInventario.objects.create(
                    id_material=material, id_usuario=cuentas['ADMINISTRADOR'],
                    tipo_movimiento='ENTRADA', cantidad=stock, observacion='Stock inicial demo',
                )

        self.stdout.write(self.style.SUCCESS('Demostración lista. Cuentas ficticias creadas:'))
        for cuenta in cuentas.values():
            self.stdout.write(cuenta.correo)
