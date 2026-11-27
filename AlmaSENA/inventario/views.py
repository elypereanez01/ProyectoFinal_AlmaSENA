from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.db.models import Count
from django.contrib.auth.hashers import check_password
from django.middleware.csrf import rotate_token
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django import forms
from django.contrib import messages
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.db.models import Case, F, Prefetch, Value, When
from django.http import JsonResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.urls import reverse

from .models import Categorias, Notificaciones


def avisar(destinatarios, actor, titulo, detalle, fecha):
    mensaje = f'De {actor.nombre} {actor.apellido} ({actor.id_rol.nombre}). {detalle}'
    Notificaciones.objects.bulk_create([
        Notificaciones(id_usuario_id=pk, titulo=titulo, mensaje=mensaje, fecha=fecha, leida=0)
        for pk in destinatarios
    ])


def destinatarios_rol(rol):
    return Usuarios.objects.filter(estado='ACTIVO', id_rol__nombre=rol).values_list('pk', flat=True)


from .fotos import FotoReferenciaField, guardar_foto, retirar_foto

from .models import Aprobaciones, DetalleSolicitud, Fichas, Materiales, Solicitudes, Usuarios, MovimientosInventario, Formaciones, MaterialFormacion



@require_http_methods(['GET', 'HEAD', 'POST'])
def listar_materiales(request):
    usuario_id = request.session.get('usuario_id')
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=usuario_id, estado='ACTIVO'
    ).first()

    if usuario is None:
        if usuario_id is not None:
            request.session.flush()
        return redirect('login')

    materiales = Materiales.objects.select_related('id_categoria').order_by('nombre')
    contexto = {'usuario': usuario, 'materiales': materiales}
    if usuario.id_rol.nombre != 'INSTRUCTOR':
        if request.method == 'POST':
            return HttpResponseForbidden('Solo los instructores pueden solicitar materiales.')
        return render(request, 'inventario/materiales.html', contexto)

    fichas = Fichas.objects.filter(
        instructorficha__id_usuario=usuario
    ).exclude(estado='INACTIVA').select_related('id_formacion').distinct().order_by('numero_ficha')
    contexto.update(fichas=fichas, materiales=materiales.none())

    numero_ficha = request.GET.get('ficha')
    if not numero_ficha:
        if request.method == 'POST':
            return HttpResponseBadRequest('Selecciona una ficha.')
        return render(request, 'inventario/materiales.html', contexto)

    ficha = get_object_or_404(fichas, numero_ficha=numero_ficha)
    disponibles = materiales.filter(
        materialformacion__id_formacion=ficha.id_formacion
    ).exclude(estado='INACTIVO')

    if request.method == 'POST':
        return procesar_carrito(request, usuario, ficha, disponibles)

    carritos = request.session.get('carritos_materiales', {})
    seleccion = carritos.get(str(ficha.pk), {})
    catalogo = {str(material.pk): material for material in disponibles}
    contexto.update(
        ficha=ficha,
        materiales=catalogo.values(),
        carrito=[
            {'id': identificador, 'material': catalogo.get(identificador), 'cantidad': cantidad}
            for identificador, cantidad in seleccion.items()
        ],
    )
    return render(request, 'inventario/materiales.html', contexto)


@transaction.atomic
def procesar_carrito(request, usuario, ficha, disponibles):
    # Bloquea la sesión de Django para leer y guardar el carrito dentro de la misma
    # transacción que la solicitud. Otro envío simultáneo verá el carrito vacío.
    sesion = Session.objects.select_for_update().filter(
        session_key=request.session.session_key, expire_date__gt=timezone.now()
    ).first()
    if sesion is None:
        return redirect('login')
    datos = sesion.get_decoded()
    if datos.get('usuario_id') != usuario.pk:
        return redirect('login')

    get_object_or_404(
        Fichas.objects.select_for_update().exclude(estado='INACTIVA'),
        pk=ficha.pk, id_formacion_id=ficha.id_formacion_id,
    )
    carritos = datos.setdefault('carritos_materiales', {})
    clave = str(ficha.pk)
    seleccion = carritos.get(clave, {})
    try:
        solicitud = gestionar_carrito(request, usuario, ficha, disponibles, seleccion)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        if seleccion and solicitud is None:
            carritos[clave] = seleccion
        else:
            carritos.pop(clave, None)
        sesion.session_data = request.session.encode(datos)
        sesion.save(update_fields=['session_data'])
        request.session['carritos_materiales'] = carritos
        request.session.modified = False

        if solicitud:
            messages.success(request, f'Solicitud #{solicitud.pk} enviada.')
            return redirect('mis_solicitudes')

    return redirect(reverse('materiales', query={'ficha': ficha.numero_ficha}) + '#carrito')


def gestionar_carrito(request, usuario, ficha, disponibles, seleccion):
    accion = request.POST.get('accion')

    if accion == 'enviar':
        if not seleccion:
            raise ValidationError('Agrega algún material al carrito.')
        vigentes = disponibles.filter(pk__in=seleccion)
        materiales = Materiales.objects.select_for_update().filter(
            pk__in=vigentes.values('pk')
        ).order_by('pk')
        por_id = {str(material.pk): material for material in materiales}
        if por_id.keys() != seleccion.keys():
            raise ValidationError('Retira del carrito los materiales que ya no están disponibles.')

        detalles = []
        for identificador, cantidad in seleccion.items():
            material = por_id[identificador]
            if cantidad > material.stock_actual:
                raise ValidationError(f'Ajusta la cantidad de {material.nombre}. Stock actual: {material.stock_actual}.')
            detalles.append(DetalleSolicitud(id_material=material, cantidad_solicitada=cantidad))

        solicitud = Solicitudes.objects.create(
            id_usuario=usuario, id_ficha=ficha, fecha_solicitud=timezone.now(), estado='PENDIENTE'
        )
        for detalle in detalles:
            detalle.id_solicitud = solicitud
        DetalleSolicitud.objects.bulk_create(detalles)
        avisar(destinatarios_rol('COORDINACION'), usuario, f'Nueva solicitud #{solicitud.pk}',
               'Pendiente de revisión.', solicitud.fecha_solicitud)
        return solicitud

    if accion not in ('agregar', 'actualizar', 'quitar'):
        raise ValidationError('Acción de carrito inválida.')

    identificador = str(forms.IntegerField(min_value=1, max_value=2147483647).clean(
        request.POST.get('material')
    ))
    if accion == 'quitar':
        seleccion.pop(identificador, None)
        return

    material = disponibles.filter(pk=identificador).first()
    if material is None:
        raise ValidationError('Este material ya no está disponible para la ficha.')
    if accion == 'actualizar' and identificador not in seleccion:
        raise ValidationError('Agrega primero el material al carrito.')

    anterior = seleccion.get(identificador, 0) if accion == 'agregar' else 0
    try:
        cantidad = forms.IntegerField(
            min_value=1, max_value=material.stock_actual - anterior
        ).clean(request.POST.get('cantidad'))
    except ValidationError:
        raise ValidationError(
            f'Revisa la cantidad de {material.nombre}. Stock actual: {material.stock_actual}.'
        ) from None
    seleccion[identificador] = anterior + cantidad


def iniciar_sesion(request):
    mensaje = ''

    if request.method == 'POST':
        correo = request.POST.get('correo', '').strip()
        contrasena = request.POST.get('contrasena', '')
        cuenta = Usuarios.objects.filter(correo=correo, estado='ACTIVO').first()

        if cuenta and check_password(contrasena, cuenta.contrasena):
            request.session.flush()
            request.session['usuario_id'] = cuenta.pk
            rotate_token(request)

            if cuenta.id_rol.nombre == 'COORDINACION':
                return redirect('revisar_solicitudes')
            return redirect('panel_rol')

        mensaje = 'Correo o contraseña incorrectos.'

    return render(request, 'inventario/login.html', {'mensaje': mensaje})


@require_POST
def cerrar_sesion(request):
    request.session.flush()
    return redirect('login')


@require_safe
def mis_solicitudes(request):
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=request.session.get('usuario_id'), estado='ACTIVO'
    ).first()

    if usuario is None:
        return redirect('login')
    if usuario.id_rol.nombre != 'INSTRUCTOR':
        return HttpResponseForbidden('Esta vista es para instructores.')

    solicitudes = Solicitudes.objects.filter(id_usuario=usuario).select_related(
        'id_ficha'
    ).prefetch_related(
        'detallesolicitud_set__id_material',
        Prefetch(
            'aprobaciones_set',
            queryset=Aprobaciones.objects.filter(
                decision='RECHAZADA', observacion__isnull=False
            ).exclude(observacion='').order_by('-pk'),
            to_attr='rechazos',
        ),
    ).order_by(F('fecha_solicitud').desc(nulls_last=True), '-pk')
    return render(request, 'inventario/mis_solicitudes.html', {
        'usuario': usuario,
        'solicitudes': solicitudes,
    })


def revisar_solicitudes(request):
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=request.session.get('usuario_id'), estado='ACTIVO'
    ).first()

    if usuario is None:
        return redirect('login')
    if usuario.id_rol.nombre != 'COORDINACION':
        return HttpResponseForbidden('Esta bandeja es para Coordinación.')

    pendientes = Solicitudes.objects.filter(estado='PENDIENTE')

    if request.method == 'POST':
        decision = request.POST.get('decision')
        try:
            solicitud_id = forms.IntegerField(
                min_value=1, max_value=2147483647
            ).clean(request.POST.get('solicitud'))
        except ValidationError:
            return HttpResponseBadRequest('Número de solicitud inválido.')

        if decision not in ('APROBADA', 'RECHAZADA'):
            return HttpResponseBadRequest('Decisión inválida.')

        observacion = None
        if decision == 'RECHAZADA':
            try:
                observacion = forms.CharField(max_length=1000).clean(request.POST.get('observacion'))
            except ValidationError:
                messages.error(request, 'Escribe un motivo de rechazo de máximo 1000 caracteres.')
                return redirect(request.get_full_path())

        with transaction.atomic():
            actualizada = pendientes.filter(pk=solicitud_id).update(estado=decision)

            if actualizada:
                aprobacion = Aprobaciones.objects.create(
                    id_solicitud_id=solicitud_id,
                    id_usuario_aprobador=usuario,
                    decision=decision,
                    fecha_decision=timezone.now(),
                    observacion=observacion,
                )
                instructor_id = Solicitudes.objects.values_list('id_usuario_id', flat=True).get(pk=solicitud_id)
                avisar([instructor_id], usuario, f'Solicitud #{solicitud_id} {decision.lower()}',
                       observacion or 'Coordinación revisó tu solicitud.', aprobacion.fecha_decision)
                if decision == 'APROBADA':
                    avisar(destinatarios_rol('ALMACEN'), usuario, f'Solicitud #{solicitud_id} aprobada',
                           'Pendiente de entrega.', aprobacion.fecha_decision)
                    DetalleSolicitud.objects.filter(
                        id_solicitud_id=solicitud_id
                    ).update(cantidad_aprobada=F('cantidad_solicitada'))

        if actualizada:
            messages.success(request, f'Solicitud #{solicitud_id}: {decision.lower()}.')
        else:
            messages.error(request, 'La solicitud ya no está pendiente.')
        return redirect(request.get_full_path())

    estados = [('PENDIENTE', 'Pendientes'), ('APROBADA', 'Aprobadas'),
               ('RECHAZADA', 'Rechazadas'), ('', 'Todos los estados')]
    estado = request.GET.get('estado', 'PENDIENTE')
    recientes = request.GET.get('orden') == 'recientes'
    solicitudes = Solicitudes.objects.select_related('id_usuario', 'id_ficha').prefetch_related(
        'detallesolicitud_set__id_material')
    if estado not in dict(estados):
        return HttpResponseBadRequest('Estado inválido.')
    if estado:
        solicitudes = solicitudes.filter(estado=estado)
    try:
        identificador = forms.IntegerField(min_value=1, max_value=2147483647)
        for parametro, campo in [('ficha', 'id_ficha_id'), ('instructor', 'id_usuario_id')]:
            if request.GET.get(parametro):
                solicitudes = solicitudes.filter(**{campo: identificador.clean(request.GET[parametro])})
        if request.GET.get('fecha'):
            dia = forms.DateField(input_formats=['%Y-%m-%d']).clean(request.GET['fecha'])
            desde = datetime.combine(dia, time.min, tzinfo=ZoneInfo('America/Bogota'))
            solicitudes = solicitudes.filter(fecha_solicitud__gte=desde,
                                             fecha_solicitud__lt=desde + timedelta(days=1))
    except (ValidationError, OverflowError):
        return HttpResponseBadRequest('Revisa los filtros seleccionados.')
    fecha = F('fecha_solicitud')
    solicitudes = solicitudes.order_by(fecha.desc(nulls_last=True) if recientes else fecha.asc(nulls_last=True),
                                       '-pk' if recientes else 'pk')

    inicio = timezone.now().astimezone(ZoneInfo('America/Bogota')).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    conteos = Aprobaciones.objects.filter(
        fecha_decision__gte=inicio, fecha_decision__lt=inicio + timedelta(days=1)
    ).values('decision').annotate(total=Count('pk'))
    decisiones = {fila['decision']: fila['total'] for fila in conteos}
    return render(request, 'inventario/solicitudes.html', {
        'estados': estados, 'estado': estado, 'recientes': recientes,
        'total_pendientes': pendientes.count(),
        'fichas': Fichas.objects.order_by('numero_ficha'),
        'instructores': Usuarios.objects.filter(id_rol__nombre='INSTRUCTOR').order_by('nombre', 'apellido', 'pk'),
        'aprobadas': decisiones.get('APROBADA', 0),
        'rechazadas': decisiones.get('RECHAZADA', 0),
        'usuario': usuario,
        'solicitudes': solicitudes,
    })


def entregar_solicitudes(request):
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=request.session.get('usuario_id'), estado='ACTIVO'
    ).first()
    if usuario is None:
        return redirect('login')
    if usuario.id_rol.nombre != 'ALMACEN':
        return HttpResponseForbidden('Esta bandeja es para Almacén.')

    aprobadas = Solicitudes.objects.filter(estado='APROBADA')

    if request.method == 'POST':
        try:
            solicitud_id = forms.IntegerField(min_value=1, max_value=2147483647).clean(
                request.POST.get('solicitud')
            )

            with transaction.atomic():
                actualizada = aprobadas.filter(pk=solicitud_id).update(estado='ENTREGADA')
                if not actualizada:
                    raise ValidationError('La solicitud ya no está disponible para entregar.')

                detalles = list(DetalleSolicitud.objects.filter(
                    id_solicitud_id=solicitud_id
                ).select_related('id_material').order_by('id_material_id', 'pk'))
                if not detalles:
                    raise ValidationError('La solicitud no tiene materiales.')

                fecha = timezone.now()
                movimientos = []
                for detalle in detalles:
                    cantidad = detalle.cantidad_aprobada
                    nombre = detalle.id_material.nombre
                    if cantidad is None or cantidad <= 0:
                        raise ValidationError(f'Cantidad aprobada inválida para {nombre}.')

                    descontado = Materiales.objects.filter(
                        pk=detalle.id_material_id, stock_actual__gte=cantidad
                    ).update(
                        # MySQL evalúa las asignaciones en orden. Compara el stock
                        # anterior con la cantidad antes de aplicar el descuento.
                        estado=Case(
                            When(estado='INACTIVO', then=Value('INACTIVO')),
                            When(stock_actual=cantidad, then=Value('AGOTADO')),
                            default=Value('DISPONIBLE'),
                        ),
                        stock_actual=F('stock_actual') - cantidad,
                    )
                    if not descontado:
                        raise ValidationError(f'Stock insuficiente para {nombre}.')

                    movimientos.append(MovimientosInventario(
                        id_material_id=detalle.id_material_id,
                        id_usuario=usuario,
                        tipo_movimiento='SALIDA',
                        cantidad=cantidad,
                        fecha=fecha,
                        observacion=f'Entrega de solicitud #{solicitud_id}',
                    ))

                MovimientosInventario.objects.bulk_create(movimientos)
                instructor_id = Solicitudes.objects.values_list('id_usuario_id', flat=True).get(pk=solicitud_id)
                avisar([instructor_id], usuario, f'Solicitud #{solicitud_id} entregada',
                       'Almacén registró la entrega.', fecha)

        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, f'Solicitud #{solicitud_id} entregada.')

        return redirect('entregar_solicitudes')

    solicitudes = aprobadas.select_related('id_ficha').prefetch_related(
        'detallesolicitud_set__id_material'
    ).order_by('fecha_solicitud', 'pk')
    return render(request, 'inventario/entregas.html', {'usuario': usuario, 'solicitudes': solicitudes})

class MaterialInventarioForm(forms.ModelForm):
    categoria_nueva = forms.CharField(
        label='Nueva categoría', max_length=100, required=False,
        help_text='Si escribes un nombre, se usará esa categoría en lugar de la seleccionada.',
    )
    foto = FotoReferenciaField()
    stock_minimo = forms.IntegerField(
        label='Stock mínimo', min_value=0, max_value=2147483647
    )

    class Meta:
        model = Materiales
        fields = (
            'codigo', 'nombre', 'id_categoria', 'descripcion',
            'unidad_medida', 'stock_minimo', 'foto',
        )
        labels = {'id_categoria': 'Categoría'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['id_categoria'].required = False
        self.fields['id_categoria'].queryset = Categorias.objects.order_by('nombre')
        self.fields['id_categoria'].label_from_instance = lambda categoria: categoria.nombre

    def clean(self):
        datos = super().clean()
        if not datos.get('id_categoria') and not datos.get('categoria_nueva'):
            self.add_error('id_categoria', 'Selecciona una categoría o escribe una nueva.')
        return datos

    def categoria_elegida(self):
        nombre = self.cleaned_data['categoria_nueva']
        if nombre:
            categoria, _ = Categorias.objects.get_or_create(nombre__iexact=nombre, defaults={'nombre': nombre})
            return categoria
        return self.cleaned_data['id_categoria']


class EditarMaterialForm(MaterialInventarioForm):
    entrada = forms.IntegerField(label='Reabastecer material', required=False, min_value=0, max_value=2147483647)
    salida = forms.IntegerField(label='Quitar material', required=False, min_value=0, max_value=2147483647)
    field_order = ['codigo', 'nombre', 'id_categoria', 'categoria_nueva', 'descripcion',
                   'unidad_medida', 'stock_minimo', 'entrada', 'salida', 'foto']

    def clean(self):
        datos = super().clean()
        entrada = datos.get('entrada') or 0
        salida = datos.get('salida') or 0
        if entrada and salida:
            raise forms.ValidationError('Indica una entrada o una salida por movimiento.')
        if (entrada or salida) and self.instance.estado == 'INACTIVO':
            raise forms.ValidationError('Reactiva el material para ajustar sus existencias.')
        if salida > self.instance.stock_actual:
            self.add_error('salida', 'La cantidad supera las existencias disponibles.')
        if entrada + self.instance.stock_actual > 2147483647:
            self.add_error('entrada', 'La cantidad supera el máximo de existencias.')
        return datos


class NuevoMaterialForm(MaterialInventarioForm):
    stock_inicial = forms.IntegerField(
        label='Stock inicial', min_value=0, max_value=2147483647, initial=0
    )
    formaciones = forms.ModelMultipleChoiceField(
        queryset=Formaciones.objects.exclude(estado='INACTIVO').order_by('nombre'),
        label='Formaciones',
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='El material aparecerá en las fichas de las formaciones marcadas.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['formaciones'].label_from_instance = lambda formacion: formacion.nombre

def inventario_almacen(request, material_id=None, nuevo=False):
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=request.session.get('usuario_id'), estado='ACTIVO'
    ).first()

    if usuario is None:
        return redirect('login')
    if usuario.id_rol.nombre not in ('ALMACEN', 'ADMINISTRADOR'):
        return HttpResponseForbidden('Este catálogo es para Almacén y Administración.')

    if nuevo:
        form = NuevoMaterialForm(
            request.POST if request.method == 'POST' else None,
            request.FILES if request.method == 'POST' else None,
        )

        if request.method == 'POST' and form.is_valid():
            cantidad = form.cleaned_data['stock_inicial']

            with guardar_foto(form.cleaned_data['foto']) as foto, transaction.atomic():
                material = form.save(commit=False)
                material.id_categoria = form.categoria_elegida()
                material.imagen = foto
                material.stock_actual = cantidad
                material.estado = 'DISPONIBLE' if cantidad else 'AGOTADO'
                material.save()

                MaterialFormacion.objects.bulk_create([
                    MaterialFormacion(id_material=material, id_formacion=formacion)
                    for formacion in form.cleaned_data['formaciones']
                ])

                if cantidad:
                    MovimientosInventario.objects.create(
                        id_material=material,
                        id_usuario=usuario,
                        tipo_movimiento='ENTRADA',
                        cantidad=cantidad,
                        fecha=timezone.now(),
                        observacion='Stock inicial',
                    )

            messages.success(request, 'Material registrado.')
            return redirect('inventario_almacen')

        return render(request, 'inventario/catalogo.html', {'usuario': usuario, 'form': form})

    if material_id is None:
        materiales = Materiales.objects.select_related('id_categoria').order_by('nombre')
        return render(request, 'inventario/catalogo.html', {'usuario': usuario, 'materiales': materiales})

    material = get_object_or_404(Materiales, pk=material_id)
    form = EditarMaterialForm(instance=material)

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'retirar':
            Materiales.objects.filter(pk=material_id).update(estado='INACTIVO')
            messages.success(request, 'Material retirado del catálogo del instructor.')
            return redirect('inventario_almacen')

        if accion == 'reactivar':
            Materiales.objects.filter(pk=material_id, estado='INACTIVO').update(
                estado=Case(
                    When(stock_actual__gt=0, then=Value('DISPONIBLE')),
                    default=Value('AGOTADO'),
                )
            )
            messages.success(request, 'Material reactivado.')
            return redirect('inventario_almacen')

        if accion != 'guardar':
            return HttpResponseBadRequest('Acción inválida.')

        with transaction.atomic():
            material = get_object_or_404(Materiales.objects.select_for_update(), pk=material_id)
            form = EditarMaterialForm(request.POST, request.FILES, instance=material)
            if form.is_valid():
                datos = form.cleaned_data.copy()
                datos.pop('categoria_nueva')
                entrada = datos.pop('entrada') or 0
                salida = datos.pop('salida') or 0
                archivo = datos.pop('foto')
                with guardar_foto(archivo) as foto, transaction.atomic():
                    datos['id_categoria'] = form.categoria_elegida()
                    if foto:
                        anterior = material.imagen
                        datos['imagen'] = foto
                        transaction.on_commit(lambda: retirar_foto(anterior), robust=True)
                    if entrada or salida:
                        stock = material.stock_actual + entrada - salida
                        datos.update(stock_actual=stock, estado='DISPONIBLE' if stock else 'AGOTADO')
                        MovimientosInventario.objects.create(
                            id_material=material, id_usuario=usuario, fecha=timezone.now(),
                            tipo_movimiento='ENTRADA' if entrada else 'SALIDA',
                            cantidad=entrada or salida, observacion='Ajuste manual de inventario',
                        )
                    Materiales.objects.filter(pk=material_id).update(**datos)
                messages.success(request, 'Material actualizado.')
                return redirect('inventario_almacen')


    return render(request, 'inventario/catalogo.html', {
        'usuario': usuario,
        'form': form,
        'material': material,
    })

@require_http_methods(['GET', 'POST'])
def bandeja_avisos(request):
    usuario = Usuarios.objects.filter(pk=request.session.get('usuario_id'), estado='ACTIVO').first()
    if usuario is None:
        return JsonResponse({}, status=403)
    avisos = usuario.notificaciones_set.all()
    pendientes = avisos.exclude(leida=1)
    if request.method == 'POST':
        ids = request.POST.getlist('aviso')
        if len(ids) > 20 or any(not i.isascii() or not i.isdigit() or len(i) > 10 for i in ids):
            return JsonResponse({}, status=400)
        pendientes.filter(pk__in=ids).update(leida=1)
    datos = {'total': pendientes.count()}
    if request.GET.get('abrir') == '1':
        from django.template.loader import render_to_string
        recientes = list(pendientes.order_by('-fecha', '-pk')[:20])
        if len(recientes) < 20:
            recientes.extend(avisos.filter(leida=1).order_by('-fecha', '-pk')[:20-len(recientes)])
        datos['html'] = render_to_string('inventario/lista_avisos.html', {'avisos': recientes})
        datos['ids'] = [aviso.pk for aviso in recientes if not aviso.leida]
    respuesta = JsonResponse(datos)
    respuesta['Cache-Control'] = 'private, no-store'
    return respuesta
