from django.apps import apps
from django.contrib.auth.hashers import make_password
from django.db import connection
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    Aprobaciones, Categorias, DetalleSolicitud, Fichas, Formaciones,
    InstructorFicha, MaterialFormacion, Materiales, MovimientosInventario,
    Notificaciones, Roles, Solicitudes, Usuarios,
)


class FlujoAlmaSENATests(TestCase):
    @classmethod
    def setUpClass(cls):
        if connection.vendor != 'sqlite' or not connection.creation.is_in_memory_db(connection.settings_dict['NAME']):
            raise RuntimeError('Ejecuta las pruebas con almasena_project.settings_test.')
        cls.modelos = list(apps.get_app_config('inventario').get_models())
        with connection.schema_editor() as schema:
            for modelo in cls.modelos:
                schema.create_model(modelo)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        with connection.schema_editor() as schema:
            for modelo in reversed(cls.modelos):
                schema.delete_model(modelo)

    @classmethod
    def setUpTestData(cls):
        for rol in ('INSTRUCTOR', 'COORDINACION', 'ALMACEN', 'ADMINISTRADOR', 'SUBDIRECCION'):
            cargo = Roles.objects.create(nombre=rol)
            cuenta = Usuarios.objects.create(
                id_rol=cargo, nombre=rol, apellido='Prueba', correo=f'{rol.lower()}@example.invalid',
                contrasena=make_password('DemoSoloPruebas123'), estado='ACTIVO',
            )
            setattr(cls, rol.lower(), cuenta)
        cls.formacion = Formaciones.objects.create(nombre='Programa de prueba', nivel='Tecnólogo', estado='ACTIVO')
        cls.ficha = Fichas.objects.create(id_formacion=cls.formacion, numero_ficha='1001', estado='ACTIVA')
        InstructorFicha.objects.create(id_usuario=cls.instructor, id_ficha=cls.ficha)
        cls.categoria = Categorias.objects.create(nombre='Herramientas')
        cls.material = cls.crear_material('MAT-01', 5)
        MaterialFormacion.objects.create(id_material=cls.material, id_formacion=cls.formacion)

    @classmethod
    def crear_material(cls, codigo, stock):
        return Materiales.objects.create(
            id_categoria=cls.categoria, codigo=codigo, nombre=f'Material {codigo}',
            unidad_medida='Unidad', stock_actual=stock, stock_minimo=2, estado='DISPONIBLE',
        )

    def ingresar(self, cuenta):
        cliente = Client()
        respuesta = cliente.post(reverse('login'), {
            'correo': cuenta.correo, 'contrasena': 'DemoSoloPruebas123',
        })
        ruta = 'revisar_solicitudes' if cuenta.pk == self.coordinacion.pk else 'panel_rol'
        self.assertRedirects(respuesta, reverse(ruta), fetch_redirect_response=False)
        return cliente

    def solicitud(self, estado='PENDIENTE', cantidad=5):
        solicitud = Solicitudes.objects.create(
            id_usuario=self.instructor, id_ficha=self.ficha, estado=estado,
            fecha_solicitud=timezone.now(),
        )
        DetalleSolicitud.objects.create(
            id_solicitud=solicitud, id_material=self.material, cantidad_solicitada=cantidad,
            cantidad_aprobada=cantidad if estado == 'APROBADA' else None,
        )
        return solicitud

    def test_acceso_por_rol_y_sesion(self):
        self.assertRedirects(self.client.get(reverse('panel_rol')), reverse('login'))
        instructor = self.ingresar(self.instructor)
        self.assertEqual(instructor.get(reverse('inventario_almacen')).status_code, 403)
        self.assertEqual(instructor.get(reverse('usuarios_admin')).status_code, 403)
        self.assertEqual(instructor.get(reverse('entregar_solicitudes')).status_code, 403)
        self.assertEqual(self.ingresar(self.administrador).get(reverse('usuarios_admin')).status_code, 200)
        self.assertEqual(self.ingresar(self.subdireccion).get(reverse('panel_rol')).status_code, 200)
        self.assertRedirects(instructor.post(reverse('logout')), reverse('login'))
        self.assertRedirects(instructor.get(reverse('mis_solicitudes')), reverse('login'))

    def test_instructor_solo_puede_usar_fichas_asignadas_y_su_catalogo(self):
        otra = Fichas.objects.create(id_formacion=self.formacion, numero_ficha='2002', estado='ACTIVA')
        ajeno = self.crear_material('MAT-02', 3)
        instructor = self.ingresar(self.instructor)
        ficha_url = reverse('materiales', query={'ficha': self.ficha.numero_ficha})
        self.assertContains(instructor.get(ficha_url), self.material.nombre)
        self.assertNotContains(instructor.get(ficha_url), ajeno.nombre)
        self.assertEqual(instructor.get(reverse('materiales', query={'ficha': otra.numero_ficha})).status_code, 404)

    def test_solicitud_aprobacion_y_entrega_agotan_stock_y_registran_salida(self):
        instructor = self.ingresar(self.instructor)
        materiales = reverse('materiales', query={'ficha': self.ficha.numero_ficha})
        instructor.post(materiales, {'accion': 'agregar', 'material': self.material.pk, 'cantidad': 5})
        respuesta = instructor.post(materiales, {'accion': 'enviar'})
        self.assertRedirects(respuesta, reverse('mis_solicitudes'), fetch_redirect_response=False)
        solicitud = Solicitudes.objects.get()
        self.assertEqual(solicitud.estado, 'PENDIENTE')
        self.assertEqual(solicitud.detallesolicitud_set.get().cantidad_solicitada, 5)
        self.assertTrue(Notificaciones.objects.filter(id_usuario=self.coordinacion).exists())
        instructor.post(materiales, {'accion': 'enviar'})
        self.assertEqual(Solicitudes.objects.count(), 1)

        coordinacion = self.ingresar(self.coordinacion)
        coordinacion.post(reverse('revisar_solicitudes'), {'solicitud': solicitud.pk, 'decision': 'APROBADA'})
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, 'APROBADA')
        self.assertEqual(solicitud.detallesolicitud_set.get().cantidad_aprobada, 5)
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_actual, 5)

        almacen = self.ingresar(self.almacen)
        for _ in range(2):
            almacen.post(reverse('entregar_solicitudes'), {'solicitud': solicitud.pk})
        solicitud.refresh_from_db()
        self.material.refresh_from_db()
        self.assertEqual(solicitud.estado, 'ENTREGADA')
        self.assertEqual(MovimientosInventario.objects.get().cantidad, 5)
        self.assertEqual(MovimientosInventario.objects.get().tipo_movimiento, 'SALIDA')
        self.assertEqual(Notificaciones.objects.filter(id_usuario=self.instructor).count(), 2)
        self.assertEqual((self.material.stock_actual, self.material.estado), (0, 'AGOTADO'))

    def test_entrega_de_material_retirado_conserva_inactivacion(self):
        solicitud = self.solicitud(estado='APROBADA')
        Materiales.objects.filter(pk=self.material.pk).update(estado='INACTIVO')
        self.ingresar(self.almacen).post(reverse('entregar_solicitudes'), {'solicitud': solicitud.pk})
        self.material.refresh_from_db()
        self.assertEqual((self.material.stock_actual, self.material.estado), (0, 'INACTIVO'))

    def test_rechazo_exige_motivo_y_lo_muestra_al_instructor(self):
        solicitud = self.solicitud()
        coordinacion = self.ingresar(self.coordinacion)
        ruta = reverse('revisar_solicitudes')
        coordinacion.post(ruta, {'solicitud': solicitud.pk, 'decision': 'RECHAZADA', 'observacion': '  '})
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, 'PENDIENTE')
        self.assertEqual(Aprobaciones.objects.count(), 0)
        coordinacion.post(ruta, {
            'solicitud': solicitud.pk, 'decision': 'RECHAZADA', 'observacion': 'Falta justificar el uso.',
        })
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, 'RECHAZADA')
        self.assertEqual(Aprobaciones.objects.get().observacion, 'Falta justificar el uso.')
        respuesta = self.ingresar(self.instructor).get(reverse('mis_solicitudes'))
        self.assertContains(respuesta, 'Falta justificar el uso.')

    def test_entrega_sin_stock_revierte_descuentos_y_estado(self):
        solicitud = self.solicitud(estado='APROBADA', cantidad=3)
        escaso = self.crear_material('MAT-02', 1)
        DetalleSolicitud.objects.create(
            id_solicitud=solicitud, id_material=escaso, cantidad_solicitada=2, cantidad_aprobada=2,
        )
        almacen = self.ingresar(self.almacen)
        respuesta = almacen.post(reverse('entregar_solicitudes'), {'solicitud': solicitud.pk}, follow=True)
        self.assertContains(respuesta, 'Stock insuficiente')
        solicitud.refresh_from_db()
        self.material.refresh_from_db()
        self.assertEqual(solicitud.estado, 'APROBADA')
        self.assertEqual(self.material.stock_actual, 5)
        self.assertEqual(MovimientosInventario.objects.count(), 0)
        self.assertEqual(Notificaciones.objects.count(), 0)

    def test_inventario_ajusta_en_dos_sentidos_y_crea_categoria(self):
        almacen = self.ingresar(self.almacen)
        editar = reverse('editar_material', args=[self.material.pk])
        datos = {
            'accion': 'guardar', 'codigo': self.material.codigo, 'nombre': self.material.nombre,
            'id_categoria': self.categoria.pk, 'unidad_medida': 'Unidad', 'stock_minimo': 2,
        }
        respuesta = almacen.post(editar, {**datos, 'entrada': 2, 'categoria_nueva': 'Repuestos'})
        self.assertRedirects(respuesta, reverse('inventario_almacen'), fetch_redirect_response=False)
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_actual, 7)
        self.assertEqual(self.material.id_categoria.nombre, 'Repuestos')
        datos['id_categoria'] = self.material.id_categoria_id
        respuesta = almacen.post(editar, {**datos, 'salida': 1})
        self.assertRedirects(respuesta, reverse('inventario_almacen'), fetch_redirect_response=False)
        almacen.post(editar, {**datos, 'salida': 7})
        almacen.post(editar, {**datos, 'entrada': 1, 'salida': 1})
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_actual, 6)
        movimientos = MovimientosInventario.objects.order_by('pk').values_list('tipo_movimiento', 'cantidad')
        self.assertEqual(list(movimientos), [('ENTRADA', 2), ('SALIDA', 1)])
