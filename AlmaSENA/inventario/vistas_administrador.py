from functools import wraps

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from .formularios_administrador import AsignarInstructorForm, FichaForm, UsuarioForm
from .models import Fichas, InstructorFicha, Roles, Usuarios


def solo_administrador(vista):
    @wraps(vista)
    def comprobar(request, *args, **kwargs):
        usuario = Usuarios.objects.select_related('id_rol').filter(
            pk=request.session.get('usuario_id'), estado='ACTIVO'
        ).first()
        if usuario is None:
            return redirect('login')
        if usuario.id_rol.nombre != 'ADMINISTRADOR':
            return HttpResponseForbidden('Este panel es para administradores.')
        return vista(request, usuario, *args, **kwargs)
    return comprobar


@require_safe
@solo_administrador
def usuarios_admin(request, usuario):
    consulta = request.GET.get('q', '').strip()[:150]
    usuarios = Usuarios.objects.select_related('id_rol').order_by('nombre', 'apellido', 'pk')
    if consulta:
        usuarios = usuarios.filter(
            Q(nombre__icontains=consulta) | Q(apellido__icontains=consulta)
            | Q(correo__icontains=consulta) | Q(id_rol__nombre__icontains=consulta)
        )
    return render(request, 'inventario/admin_usuarios.html', {
        'usuario': usuario, 'usuarios': usuarios, 'consulta': consulta,
    })


@require_http_methods(['GET', 'HEAD', 'POST'])
@solo_administrador
def usuario_admin(request, usuario, usuario_id=None):
    if request.method == 'POST':
        return guardar_usuario_admin(request, usuario, usuario_id)
    cuenta = get_object_or_404(Usuarios, pk=usuario_id) if usuario_id is not None else None
    form = UsuarioForm(instance=cuenta, bloquear_rol=usuario_id == usuario.pk)
    return mostrar_usuario(request, usuario, cuenta, form)


@transaction.atomic
def guardar_usuario_admin(request, usuario, usuario_id):
    # Serializa las modificaciones de cuentas para impedir que dos administradores
    # se inactiven o retiren el rol mutuamente en solicitudes simultáneas.
    rol_admin = Roles.objects.select_for_update().get(pk=usuario.id_rol_id)
    sigue_autorizado = Usuarios.objects.select_for_update().filter(
        pk=usuario.pk, estado='ACTIVO', id_rol=rol_admin
    ).first()
    if sigue_autorizado is None:
        return HttpResponseForbidden('Tu cuenta ya no puede administrar usuarios.')

    cuenta = None
    if usuario_id is not None:
        cuenta = get_object_or_404(Usuarios.objects.select_for_update(), pk=usuario_id)

    accion = request.POST.get('accion')
    es_propia = usuario_id == usuario.pk
    if accion in ('inactivar', 'reactivar') and cuenta:
        if es_propia:
            return HttpResponseForbidden('Tu propia cuenta debe permanecer activa.')
        cuenta.estado = 'INACTIVO' if accion == 'inactivar' else 'ACTIVO'
        cuenta.save(update_fields=['estado'])
        messages.success(request, 'Estado del usuario actualizado.')
        return redirect('usuarios_admin')

    if accion != 'guardar':
        return HttpResponseBadRequest('Acción inválida.')

    form = UsuarioForm(request.POST, instance=cuenta, bloquear_rol=es_propia)
    if form.is_valid():
        form.save()
        messages.success(request, 'Usuario guardado.')
        return redirect('usuarios_admin')
    return mostrar_usuario(request, usuario, cuenta, form)


def mostrar_usuario(request, usuario, cuenta, form):
    return render(request, 'inventario/admin_formulario.html', {
        'usuario': usuario, 'form': form, 'seccion': 'usuarios',
        'titulo': 'Editar usuario' if cuenta else 'Nuevo usuario',
        'activo': cuenta is not None and cuenta.estado == 'ACTIVO',
        'puede_cambiar_estado': cuenta is not None and cuenta.pk != usuario.pk,
    })


@require_safe
@solo_administrador
def fichas_admin(request, usuario):
    consulta = request.GET.get('q', '').strip()[:150]
    fichas = Fichas.objects.select_related('id_formacion').order_by('numero_ficha')
    if consulta:
        fichas = fichas.filter(
            Q(numero_ficha__icontains=consulta) | Q(id_formacion__nombre__icontains=consulta)
            | Q(jornada__icontains=consulta)
        )
    return render(request, 'inventario/admin_fichas.html', {
        'usuario': usuario, 'fichas': fichas, 'consulta': consulta,
    })


@require_http_methods(['GET', 'HEAD', 'POST'])
@solo_administrador
def ficha_admin(request, usuario, ficha_id=None):
    ficha = get_object_or_404(Fichas, pk=ficha_id) if ficha_id is not None else None
    datos = request.POST if request.method == 'POST' else None
    if datos is not None:
        accion = datos.get('accion')
        if accion in ('inactivar', 'reactivar') and ficha:
            estado = 'INACTIVA' if accion == 'inactivar' else 'ACTIVA'
            Fichas.objects.filter(pk=ficha.pk).update(estado=estado)
            messages.success(request, 'Estado de la ficha actualizado.')
            return redirect('fichas_admin')
        if accion != 'guardar':
            return HttpResponseBadRequest('Acción inválida.')

    form = FichaForm(datos, instance=ficha)
    if datos is not None and form.is_valid():
        try:
            with transaction.atomic():
                if ficha is None:
                    nueva = form.save(commit=False)
                    nueva.estado = 'ACTIVA'
                    nueva.save()
                else:
                    Fichas.objects.filter(pk=ficha.pk).update(**form.cleaned_data)
        except IntegrityError:
            numero = form.cleaned_data['numero_ficha']
            if not Fichas.objects.filter(numero_ficha=numero).exclude(pk=ficha_id).exists():
                raise
            form.add_error('numero_ficha', 'Ya existe una ficha con este número.')
        else:
            messages.success(request, 'Ficha guardada.')
            return redirect('fichas_admin')

    return render(request, 'inventario/admin_formulario.html', {
        'usuario': usuario, 'form': form, 'seccion': 'fichas',
        'titulo': 'Editar ficha' if ficha else 'Nueva ficha',
        'activo': ficha is not None and ficha.estado != 'INACTIVA',
        'puede_cambiar_estado': ficha is not None,
    })


@require_http_methods(['GET', 'HEAD', 'POST'])
@solo_administrador
def asignar_instructor_admin(request, usuario, ficha_id):
    ficha = get_object_or_404(Fichas.objects.select_related('id_formacion'), pk=ficha_id)
    form = AsignarInstructorForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            ficha_vigente = get_object_or_404(Fichas.objects.select_for_update(), pk=ficha.pk)
            elegible = Usuarios.objects.select_for_update().filter(
                pk=form.cleaned_data['instructor'].pk, estado='ACTIVO', id_rol__nombre='INSTRUCTOR'
            ).first()
            if ficha_vigente.estado == 'INACTIVA':
                form.add_error(None, 'Reactiva la ficha antes de asignarle instructores.')
            elif elegible is None:
                form.add_error('instructor', 'Selecciona un instructor activo.')
            else:
                if InstructorFicha.objects.filter(id_ficha=ficha, id_usuario=elegible).exists():
                    messages.info(request, 'Este instructor ya estaba asignado a la ficha.')
                else:
                    InstructorFicha.objects.create(id_ficha=ficha, id_usuario=elegible)
                    messages.success(request, 'Instructor asignado.')
                return redirect('asignar_instructor_admin', ficha_id=ficha.pk)

    asignaciones = InstructorFicha.objects.filter(id_ficha=ficha).select_related(
        'id_usuario', 'id_usuario__id_rol'
    ).order_by('id_usuario__nombre', 'id_usuario__apellido', 'pk')
    return render(request, 'inventario/admin_asignaciones.html', {
        'usuario': usuario, 'ficha': ficha, 'form': form, 'asignaciones': asignaciones,
    })
