"""
URL configuration for almasena_project project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from inventario.vistas_administrador import (
    asignar_instructor_admin,
    ficha_admin,
    fichas_admin,
    usuario_admin,
    usuarios_admin,
)
from inventario.views import (
    cerrar_sesion,
    entregar_solicitudes,
    iniciar_sesion,
    inventario_almacen,
    listar_materiales,
    mis_solicitudes,
    revisar_solicitudes,
)

from inventario.views import bandeja_avisos

from inventario.paneles import panel_rol

urlpatterns = [
    path('panel/', panel_rol, name='panel_rol'),
    path('avisos/', bandeja_avisos, name='bandeja_avisos'),
    path('admin/', admin.site.urls),
    path('panel/usuarios/', usuarios_admin, name='usuarios_admin'),
    path('panel/usuarios/nuevo/', usuario_admin, name='nuevo_usuario_admin'),
    path('panel/usuarios/<int:usuario_id>/', usuario_admin, name='editar_usuario_admin'),
    path('panel/fichas/', fichas_admin, name='fichas_admin'),
    path('panel/fichas/nueva/', ficha_admin, name='nueva_ficha_admin'),
    path('panel/fichas/<int:ficha_id>/', ficha_admin, name='editar_ficha_admin'),
    path('panel/fichas/<int:ficha_id>/instructores/', asignar_instructor_admin, name='asignar_instructor_admin'),
    path('materiales/', listar_materiales, name='materiales'),
    path('login/', iniciar_sesion, name='login'),
    path('logout/', cerrar_sesion, name='logout'),
    path('mis-solicitudes/', mis_solicitudes, name='mis_solicitudes'),
    path('solicitudes/', revisar_solicitudes, name='revisar_solicitudes'),
    path('entregas/', entregar_solicitudes, name='entregar_solicitudes'),
    path('inventario/', inventario_almacen, name='inventario_almacen'),
    path('inventario/<int:material_id>/', inventario_almacen, name='editar_material'),
    path('inventario/nuevo/', inventario_almacen, {'nuevo': True}, name='nuevo_material'),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
