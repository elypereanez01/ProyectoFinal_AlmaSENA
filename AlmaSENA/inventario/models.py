# This is an auto-generated Django model module.
# You'll have to do the following manually to clean this up:
#   * Rearrange models' order
#   * Make sure each model has one field with primary_key=True
#   * Make sure each ForeignKey and OneToOneField has `on_delete` set to the desired behavior
#   * Remove `managed = False` lines if you wish to allow Django to create, modify, and delete the table
# Feel free to rename the models, but don't rename db_table values or field names.
from django.db import models

from .fotos import url_foto


class Aprobaciones(models.Model):
    id_aprobacion = models.AutoField(primary_key=True)
    id_solicitud = models.ForeignKey('Solicitudes', models.DO_NOTHING, db_column='id_solicitud')
    id_usuario_aprobador = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario_aprobador')
    decision = models.CharField(max_length=9)
    fecha_decision = models.DateTimeField(blank=True, null=True)
    observacion = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'aprobaciones'


class Categorias(models.Model):
    id_categoria = models.AutoField(primary_key=True)
    nombre = models.CharField(unique=True, max_length=100)
    descripcion = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'categorias'


class DetalleSolicitud(models.Model):
    id_detalle_solicitud = models.AutoField(primary_key=True)
    id_solicitud = models.ForeignKey('Solicitudes', models.DO_NOTHING, db_column='id_solicitud')
    id_material = models.ForeignKey('Materiales', models.DO_NOTHING, db_column='id_material')
    cantidad_solicitada = models.IntegerField()
    cantidad_aprobada = models.IntegerField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'detalle_solicitud'


class Fichas(models.Model):
    id_ficha = models.AutoField(primary_key=True)
    id_formacion = models.ForeignKey('Formaciones', models.DO_NOTHING, db_column='id_formacion')
    numero_ficha = models.CharField(unique=True, max_length=50)
    jornada = models.CharField(max_length=50, blank=True, null=True)
    estado = models.CharField(max_length=8, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'fichas'


class Formaciones(models.Model):
    id_formacion = models.AutoField(primary_key=True)
    nombre = models.CharField(max_length=150)
    nivel = models.CharField(max_length=50)
    descripcion = models.TextField(blank=True, null=True)
    estado = models.CharField(max_length=8, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'formaciones'


class InstructorFicha(models.Model):
    id_instructor_ficha = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario')
    id_ficha = models.ForeignKey(Fichas, models.DO_NOTHING, db_column='id_ficha')

    class Meta:
        managed = False
        db_table = 'instructor_ficha'


class MaterialFormacion(models.Model):
    id_material_formacion = models.AutoField(primary_key=True)
    id_material = models.ForeignKey('Materiales', models.DO_NOTHING, db_column='id_material')
    id_formacion = models.ForeignKey(Formaciones, models.DO_NOTHING, db_column='id_formacion')
    cantidad_referencial = models.IntegerField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'material_formacion'
        unique_together = (('id_material', 'id_formacion'),)


class Materiales(models.Model):
    id_material = models.AutoField(primary_key=True)
    id_categoria = models.ForeignKey(Categorias, models.DO_NOTHING, db_column='id_categoria')
    codigo = models.CharField(unique=True, max_length=50)
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)
    imagen = models.CharField(max_length=255, blank=True, null=True)
    unidad_medida = models.CharField(max_length=50)
    stock_actual = models.IntegerField()
    stock_minimo = models.IntegerField()
    estado = models.CharField(max_length=10, blank=True, null=True)

    @property
    def foto_url(self):
        return url_foto(self.imagen)

    class Meta:
        managed = False
        db_table = 'materiales'


class MovimientosInventario(models.Model):
    id_movimiento = models.AutoField(primary_key=True)
    id_material = models.ForeignKey(Materiales, models.DO_NOTHING, db_column='id_material')
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario')
    tipo_movimiento = models.CharField(max_length=7)
    cantidad = models.IntegerField()
    fecha = models.DateTimeField(blank=True, null=True)
    observacion = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'movimientos_inventario'


class Notificaciones(models.Model):
    id_notificacion = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario')
    titulo = models.CharField(max_length=150)
    mensaje = models.TextField()
    fecha = models.DateTimeField(blank=True, null=True)
    leida = models.IntegerField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'notificaciones'


class Roles(models.Model):
    id_rol = models.AutoField(primary_key=True)
    nombre = models.CharField(unique=True, max_length=50)
    descripcion = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'roles'


class Solicitudes(models.Model):
    id_solicitud = models.AutoField(primary_key=True)
    id_usuario = models.ForeignKey('Usuarios', models.DO_NOTHING, db_column='id_usuario')
    id_ficha = models.ForeignKey(Fichas, models.DO_NOTHING, db_column='id_ficha')
    fecha_solicitud = models.DateTimeField(blank=True, null=True)
    estado = models.CharField(max_length=14, blank=True, null=True)
    observacion = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'solicitudes'


class Usuarios(models.Model):
    @property
    def avisos_recientes(self):
        return self.notificaciones_set.order_by('-fecha', '-pk')[:20]

    id_usuario = models.AutoField(primary_key=True)
    id_rol = models.ForeignKey(Roles, models.DO_NOTHING, db_column='id_rol')
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    correo = models.CharField(unique=True, max_length=150)
    contrasena = models.CharField(max_length=255)
    estado = models.CharField(max_length=8, blank=True, null=True)

    class Meta:
        managed = False
        db_table = 'usuarios'
