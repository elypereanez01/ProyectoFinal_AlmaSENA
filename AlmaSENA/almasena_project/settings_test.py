import os

os.environ.setdefault('ALMASENA_DB_PASSWORD', '')
os.environ.setdefault('ALMASENA_SECRET_KEY', 'almasena-local-test-key')
from .settings import *

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
