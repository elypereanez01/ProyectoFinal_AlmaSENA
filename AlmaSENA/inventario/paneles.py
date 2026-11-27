from django.db.models import Count, F, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.views.decorators.http import require_safe

from .models import DetalleSolicitud, Fichas, InstructorFicha, Materiales, Solicitudes, Usuarios


@require_safe
def panel_rol(request):
    usuario = Usuarios.objects.select_related('id_rol').filter(
        pk=request.session.get('usuario_id'), estado='ACTIVO'
    ).first()
    if not usuario:
        return redirect('login')
    rol = usuario.id_rol.nombre
    solicitudes = Solicitudes.objects.all()
    contexto = {'usuario': usuario, 'rol': rol}
    if rol == 'INSTRUCTOR':
        propias = solicitudes.filter(id_usuario=usuario)
        conteos = dict(propias.values('estado').annotate(n=Count('pk')).values_list('estado', 'n'))
        tarjetas = [(estado.capitalize() + 's', conteos.get(estado, 0))
                    for estado in ('PENDIENTE', 'APROBADA', 'RECHAZADA', 'ENTREGADA')]
        contexto['recientes'] = propias.select_related('id_ficha').order_by(
            F('fecha_solicitud').desc(nulls_last=True), '-pk')[:5]
        titulo = 'Instructor'
    elif rol == 'ALMACEN':
        bajos = Materiales.objects.exclude(estado='INACTIVO').filter(stock_actual__lte=F('stock_minimo'))
        tarjetas = [('Entregas pendientes', solicitudes.filter(estado='APROBADA').count()),
                    ('Materiales en el mínimo o por debajo', bajos.count())]
        contexto['bajos'] = bajos.order_by('stock_actual', 'nombre')[:10]
        titulo = 'Almacén'
    elif rol == 'ADMINISTRADOR':
        activos = Usuarios.objects.filter(estado='ACTIVO')
        fichas = Fichas.objects.exclude(estado='INACTIVA')
        asignadas = InstructorFicha.objects.filter(
            id_usuario__estado='ACTIVO', id_usuario__id_rol__nombre='INSTRUCTOR').values('id_ficha')
        libres = fichas.exclude(pk__in=asignadas)
        tarjetas = [('Usuarios activos', activos.count()), ('Fichas activas', fichas.count()),
                    ('Fichas sin instructor activo', libres.count())]
        contexto['roles'] = activos.values('id_rol__nombre').annotate(total=Count('pk')).order_by('id_rol__nombre')
        contexto['libres'] = libres.order_by('numero_ficha')[:10]
        titulo = 'Administración'
    elif rol == 'SUBDIRECCION':
        entregadas = solicitudes.filter(estado='ENTREGADA')
        tarjetas = [('Solicitudes registradas', solicitudes.count()), ('Solicitudes entregadas', entregadas.count())]
        contexto['fichas'] = entregadas.values('id_ficha__numero_ficha').annotate(
            total=Count('pk')).order_by('-total', 'id_ficha__numero_ficha')[:5]
        contexto['materiales'] = DetalleSolicitud.objects.values('id_material__nombre', 'id_material_id').annotate(
            total=Sum('cantidad_solicitada')).order_by('-total', 'id_material__nombre', 'id_material_id')[:5]
        titulo = 'Subdirección'
    elif rol == 'COORDINACION':
        return redirect('revisar_solicitudes')
    else:
        return HttpResponseForbidden('Rol sin panel asignado.')
    return render(request, 'inventario/panel_rol.html', {**contexto, 'titulo': titulo, 'tarjetas': tarjetas})
