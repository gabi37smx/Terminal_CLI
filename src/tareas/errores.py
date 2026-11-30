"""Excepciones propias y códigos de salida: cada error previsible lleva el suyo.

Los códigos de salida están aquí, en un solo sitio, para que ningún comando use un número suelto.
La tabla para el usuario está en docs/comandos.md (sección «Códigos de salida») y un test
(test_codigos_salida.py) comprueba que dice lo mismo que estas constantes.
"""

SALIDA_BIEN = 0  # todo ha ido bien
SALIDA_FALLO = 1  # falló al ejecutar, o la revisión (scan-secrets, doctor, test-links...) encontró problemas
SALIDA_USO = 2  # uso incorrecto del comando (el mismo que pone Typer/Click cuando falta un argumento)
SALIDA_CONFIG = 3  # acciones.json no existe, no es JSON o no cumple el esquema
SALIDA_SIN_IA = 4  # sin clave, sin red o el servidor no responde: las acciones sin IA siguen funcionando

# Para la tabla de la documentación y su test: código -> nombre de la constante
CODIGOS_SALIDA = {
    SALIDA_BIEN: "SALIDA_BIEN",
    SALIDA_FALLO: "SALIDA_FALLO",
    SALIDA_USO: "SALIDA_USO",
    SALIDA_CONFIG: "SALIDA_CONFIG",
    SALIDA_SIN_IA: "SALIDA_SIN_IA",
}


class TareasError(Exception):
    """Base de todos los errores previsibles de la herramienta."""

    codigo_salida = SALIDA_FALLO


class ConfigError(TareasError):
    """acciones.json no existe, no es JSON o no cumple el esquema."""

    codigo_salida = SALIDA_CONFIG


class AccionNoValida(ConfigError):
    """Una acción concreta tiene un campo mal: dice cuál y por qué."""

    def __init__(self, accion: str, campo: str, motivo: str):
        super().__init__(f"Acción «{accion}», campo «{campo}»: {motivo}")
        self.accion = accion
        self.campo = campo


class GitError(TareasError):
    """Fallo al hablar con git o con GitHub (sin red, conflicto, rama desactualizada...)."""


class IANoDisponible(TareasError):
    """Sin clave, sin red o el servidor de IA no responde: las acciones sin IA siguen."""

    codigo_salida = SALIDA_SIN_IA
