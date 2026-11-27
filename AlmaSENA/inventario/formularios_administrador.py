from types import SimpleNamespace

from django import forms
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Fichas, Formaciones, Roles, Usuarios


class UsuarioForm(forms.ModelForm):
    correo = forms.EmailField(label='Correo electrónico', max_length=150)
    contrasena = forms.CharField(
        label='Contraseña', max_length=128, strip=False, required=False,
        widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
    )

    class Meta:
        model = Usuarios
        fields = ('nombre', 'apellido', 'correo', 'id_rol')
        labels = {'id_rol': 'Rol'}

    def __init__(self, *args, bloquear_rol=False, **kwargs):
        super().__init__(*args, **kwargs)
        rol = self.fields['id_rol']
        rol.queryset = Roles.objects.order_by('nombre')
        rol.label_from_instance = lambda opcion: opcion.nombre
        rol.disabled = bloquear_rol
        self.fields['contrasena'].required = self.instance._state.adding
        if not self.instance._state.adding:
            self.fields['contrasena'].help_text = 'Deja este campo vacío para conservar la contraseña actual.'

    def clean_correo(self):
        correo = self.cleaned_data['correo'].lower()
        if Usuarios.objects.filter(correo__iexact=correo).exclude(pk=self.instance.pk).exists():
            raise ValidationError('Ya hay un usuario registrado con este correo.')
        return correo

    def clean_contrasena(self):
        contrasena = self.cleaned_data['contrasena']
        if contrasena:
            cuenta = SimpleNamespace(
                email=self.cleaned_data.get('correo', ''),
                first_name=self.cleaned_data.get('nombre', ''),
                last_name=self.cleaned_data.get('apellido', ''),
            )
            validate_password(contrasena, user=cuenta)
        return contrasena

    def save(self, commit=True):
        usuario = super().save(commit=False)
        contrasena = self.cleaned_data['contrasena']
        if contrasena:
            usuario.contrasena = make_password(contrasena)
        if self.instance._state.adding:
            usuario.estado = 'ACTIVO'
        if commit:
            usuario.save()
        return usuario


class FichaForm(forms.ModelForm):
    class Meta:
        model = Fichas
        fields = ('numero_ficha', 'id_formacion', 'jornada')
        labels = {'numero_ficha': 'Número de ficha', 'id_formacion': 'Formación'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['id_formacion'].queryset = Formaciones.objects.order_by('nombre', 'nivel')
        self.fields['id_formacion'].label_from_instance = lambda formacion: f'{formacion.nombre} · {formacion.nivel}'


class AsignarInstructorForm(forms.Form):
    instructor = forms.ModelChoiceField(queryset=Usuarios.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields['instructor']
        campo.queryset = Usuarios.objects.filter(
            estado='ACTIVO', id_rol__nombre='INSTRUCTOR'
        ).order_by('nombre', 'apellido', 'pk')
        campo.label_from_instance = lambda usuario: f'{usuario.nombre} {usuario.apellido} · {usuario.correo}'
