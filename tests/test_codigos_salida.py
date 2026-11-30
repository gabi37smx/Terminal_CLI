"""Los códigos de salida viven en errores.py y la tabla de docs/comandos.md dice lo mismo.

Si alguien añade un código o cambia su número, este test falla hasta que la documentación
esté al día: así la tabla nunca se queda vieja.
"""

import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tareas import errores
from tareas.cli import app

DOC = Path(__file__).resolve().parents[1] / "docs" / "comandos.md"
runner = CliRunner()


def _filas_de_la_tabla() -> dict[int, str]:
    """{código: constante} de la tabla «Códigos de salida» de docs/comandos.md."""
    texto = DOC.read_text(encoding="utf-8")
    seccion = texto[texto.index("Códigos de salida"):]
    return {int(codigo): constante for codigo, constante in re.findall(r"^\| `(\d)` \| `(\w+)` \|", seccion, re.M)}


@pytest.mark.sin_traza
def test_la_tabla_de_la_documentacion_dice_lo_mismo_que_el_codigo():
    assert _filas_de_la_tabla() == errores.CODIGOS_SALIDA


def test_las_constantes_valen_lo_que_dice_su_nombre():
    for codigo, nombre in errores.CODIGOS_SALIDA.items():
        assert getattr(errores, nombre) == codigo


def test_cada_excepcion_usa_su_constante():
    assert errores.TareasError.codigo_salida == errores.SALIDA_FALLO
    assert errores.GitError.codigo_salida == errores.SALIDA_FALLO
    assert errores.ConfigError.codigo_salida == errores.SALIDA_CONFIG
    assert errores.AccionNoValida("x", "tipo", "falta").codigo_salida == errores.SALIDA_CONFIG
    assert errores.IANoDisponible.codigo_salida == errores.SALIDA_SIN_IA


def test_el_uso_incorrecto_de_typer_coincide_con_salida_uso():
    # Typer/Click ponen su propio 2 cuando falta un argumento: nuestra constante tiene que valer lo mismo
    resultado = runner.invoke(app, ["ejecutar"])
    assert resultado.exit_code == errores.SALIDA_USO


def test_carpeta_que_no_existe_es_salida_fallo(tmp_path):
    resultado = runner.invoke(app, ["listar", str(tmp_path / "no-existe")])
    assert resultado.exit_code == errores.SALIDA_FALLO
    assert "Traceback" not in resultado.output
