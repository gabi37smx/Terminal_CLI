"""cli.py partido por grupos (ADR-0008): que no vuelva a crecer ni se mezclen los grupos.

Cada comando vive en el módulo de tareas/comandos/ de su grupo de la ayuda (GRUPOS), y los
comandos siguen llamándose igual que antes de partirlo: nada de «mochila almacen sync».
"""

from pathlib import Path

import typer

from tareas import cli
from tareas.comandos.textos import GRUPOS

SRC = Path(cli.__file__).resolve().parent

# Tema de la ayuda -> módulo donde están sus comandos («Otros» son version y help, de cli.py)
MODULO_DE = {
    "Ficheros": "tareas.comandos.ficheros",
    "IA": "tareas.comandos.ia",
    "Almacén (git)": "tareas.comandos.almacen",
    "Seguridad": "tareas.comandos.seguridad",
    "Tus proyectos": "tareas.comandos.proyectos",
    "Tus datos": "tareas.comandos.datos",
    "Tu web": "tareas.comandos.web",
    "Otros": "tareas.cli",
}


def test_cada_comando_esta_en_el_modulo_de_su_grupo():
    comandos = typer.main.get_command(cli.app).commands
    for tema, _, nombres in GRUPOS:
        for nombre in nombres:
            assert comandos[nombre].callback.__module__ == MODULO_DE[tema], nombre


def test_los_comandos_se_llaman_igual_que_antes_de_partir_cli():
    # Los 22 de la 1.3.1, sin prefijo de grupo: los README, las chuletas y el TAB los usan así
    antes = {"configurar", "listar", "validar", "acciones", "ejecutar", "configurar-ia", "comprobar-ia",
             "crear-almacen", "status", "sync", "scan-secrets", "instalar-hook", "doctor", "pendientes",
             "entregar", "inventario", "duplicados", "readme", "test-links", "check-headers", "version", "help"}
    assert set(typer.main.get_command(cli.app).commands) == antes


def test_ningun_fichero_de_la_interfaz_vuelve_a_crecer_demasiado():
    # cli.py llegó a 2122 líneas; partido, el mayor tiene unas 490. 600 da margen sin dejar que se repita.
    for fichero in [SRC / "cli.py", *sorted((SRC / "comandos").glob("*.py"))]:
        lineas = len(fichero.read_text(encoding="utf-8").splitlines())
        assert lineas <= 600, f"{fichero.name} tiene {lineas} líneas: pártelo"
