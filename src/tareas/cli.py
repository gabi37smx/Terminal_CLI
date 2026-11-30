"""Punto de entrada de mochila: Typer en español, la ayuda, version y help.

Los comandos están en tareas/comandos/, un módulo por grupo de la ayuda, y se unen aquí
con app.add_typer(grupo): siguen llamándose igual (mochila ejecutar, mochila sync...).
"""

import os
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Optional

import typer
from rich.markup import escape
from rich.table import Table
from typer import _completion_classes, _completion_shared, rich_utils

from tareas import __version__, config
from tareas.comandos import almacen, datos, ficheros, proyectos, seguridad, web
from tareas.comandos import ia as ia_cmd  # «ia» ya es el módulo del proveedor de IA

# Lo de abajo también se importa para las pruebas, que lo usan como cli.consola, cli.preguntar...
from tareas.comandos.comun import COLORES, confirmar, consola, consola_err, controlar_errores, preguntar, registrador  # noqa: F401
from tareas.comandos.textos import EJEMPLO_GUIA, EJEMPLOS, GRUPOS, MAS_USADO, PRIMEROS_PASOS, TRUCOS  # noqa: F401
from tareas.errores import SALIDA_BIEN, SALIDA_USO, TareasError
from tareas.motor import sugerir


def _forzar_utf8() -> None:
    """En Windows, si la salida se redirige, Python usa cp1252 y los símbolos (✔ →) fallan."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


_forzar_utf8()

# Textos de la ayuda de cada comando (mochila COMANDO --help) en español
rich_utils.ARGUMENTS_PANEL_TITLE = "Argumentos"
rich_utils.OPTIONS_PANEL_TITLE = "Opciones"
rich_utils.COMMANDS_PANEL_TITLE = "Comandos"
rich_utils.ERRORS_PANEL_TITLE = "Error de uso"
rich_utils.ABORTED_TEXT = "Cancelado."
rich_utils.DEFAULT_STRING = "[por defecto: {}]"
rich_utils.REQUIRED_LONG_STRING = "[obligatorio]"
rich_utils.RICH_HELP = "Prueba [blue]'{command_path} {help_option}'[/] para ver la ayuda."

# Los errores de uso («No such command...») los escribe Click, dentro de Typer, en inglés y sin
# traducción. No toco la librería: traduzco su mensaje justo antes de que Typer lo pinte.
# Lo que no esté en la lista sale tal cual (en inglés, pero sin perderse nada).
TRADUCCIONES_CLICK = [
    (r"No such command '([^']*)'\.", r"No existe el comando «\1»."),
    (r"Did you mean one of (.+?)\?", r"¿Querías decir uno de estos: \1?"),
    (r"Did you mean (.+?)\?", r"¿Querías decir \1?"),
    (r"No such option: (\S+)", r"No existe la opción \1"),
    (r"\(Possible options: ([^)]*)\)", r"(¿Querías decir \1?)"),
    (r"Missing argument", "Falta el argumento"),
    (r"Missing option", "Falta la opción"),
    (r"Missing parameter", "Falta el parámetro"),
    (r"Got unexpected extra argument\(s\) \(([^)]*)\)", r"Sobra: \1"),
    (r"Invalid value for (.+?): ", r"Valor no válido para \1: "),
    (r"Invalid value: ", "Valor no válido: "),
    (r"Option ('[^']*') requires an argument\.", r"La opción \1 necesita un valor."),
    (r"Option ('[^']*') requires (\d+) arguments\.", r"La opción \1 necesita \2 valores."),
    (r"Option ('[^']*') does not take a value\.", r"La opción \1 no lleva valor."),
    (r"('[^']*') is not a valid integer\.", r"\1 no es un número entero."),
    (r"('[^']*') is not a valid float\.", r"\1 no es un número."),
    (r"('[^']*') is not one of (.+)\.", r"\1 no es ninguno de estos: \2."),
]


def traducir_error_click(mensaje: str) -> str:
    """Pasa al español los mensajes de error de uso más comunes de Click."""
    for patron, cambio in TRADUCCIONES_CLICK:
        mensaje = re.sub(patron, cambio, mensaje)
    return mensaje


_pintar_error_click = rich_utils.rich_format_error


def _pintar_error_en_espanol(error) -> None:
    original = error.format_message
    error.format_message = lambda: traducir_error_click(original())
    _pintar_error_click(error)


rich_utils.rich_format_error = _pintar_error_en_espanol

_PARECE_RUTA = re.compile(r"^([A-Za-z]:[\\/]|\.{1,2}[\\/]|~[\\/]|\\\\)")


def _citar(argumento: str) -> str:
    return f'"{argumento}"' if " " in argumento else argumento


def ruta_con_comillas_metidas(argumentos: list[str]) -> Optional[str]:
    """Si una ruta trae una " dentro, devuelve la orden corregida (si no, None).

    En Windows, "C:\\carpeta\\" llega como C:\\carpeta" : la \\ final se «come» las comillas de cierre
    (y lo que venga detrás se pega a la ruta). El TAB de PowerShell 5.1 añade esa \\ final.
    """
    for i, argumento in enumerate(argumentos):
        if '"' in argumento and _PARECE_RUTA.match(argumento):
            ruta, _, resto = argumento.partition('"')
            ruta = ruta.rstrip("\\/") or ruta
            partes = [_citar(a) for a in argumentos[:i]] + [f'"{ruta}"']
            partes += resto.split() + [_citar(a) for a in argumentos[i + 1:]]
            return "mochila " + " ".join(partes)
    return None


def accion_en_vez_de_comando(argumentos: list[str]) -> Optional[tuple[str, str]]:
    """«mochila ordenar ~/Descargas»: ordenar es una ACCIÓN y va con ejecutar. Devuelve (acción, orden buena).

    Solo si el primer argumento no es un comando y es (o se parece a) una acción de tu acciones.json.
    """
    resto, ruta_config, previas = list(argumentos), None, []
    while resto and resto[0].startswith("-"):  # opciones de antes del comando: solo --config
        opcion = resto.pop(0)
        if opcion == "--config" and resto:
            ruta_config = resto.pop(0)
        elif opcion.startswith("--config="):
            ruta_config = opcion.split("=", 1)[1]
        else:
            return None  # --help, --version...: eso lo atiende Typer
        previas = ["--config", _citar(ruta_config)]
    if not resto or resto[0] in typer.main.get_command(app).commands:
        return None
    try:
        acciones = [a["nombre"] for a in config.cargar(config.buscar(Path(ruta_config) if ruta_config else None))]
    except TareasError:
        return None  # sin acciones.json que mirar: el «No existe el comando» de siempre
    accion = resto[0] if resto[0] in acciones else sugerir(resto[0], acciones)
    if accion is None:
        return None
    detras = [_citar(a) for a in resto[1:]] or ["CARPETA"]
    if "--simular" not in detras:
        detras.append("--simular")
    return accion, " ".join(["mochila", *previas, "ejecutar", accion, *detras])


class Mochila(typer.Typer):
    """El Typer de siempre, pero antes de nada revisa los argumentos tal y como llegan de la terminal."""

    def __call__(self, *args, **kwargs):
        corregida = ruta_con_comillas_metidas(sys.argv[1:])
        if corregida:
            consola_err.print("[red]✘ Una ruta lleva unas comillas metidas.[/red] En Windows, una \\ justo "
                              "antes de las comillas de cierre se las come (el TAB de PowerShell la añade).")
            consola_err.print(f"Quita la \\ del final y repite:  [bold]{escape(corregida)}[/bold]")
            raise SystemExit(SALIDA_USO)
        es_accion = accion_en_vez_de_comando(sys.argv[1:])
        if es_accion:
            accion, orden = es_accion
            consola_err.print(f"[red]✘ «{escape(accion)}» es una acción, no un comando:[/red] las acciones se "
                              "lanzan con [bold]ejecutar[/bold]. Prueba primero sin tocar nada:")
            consola_err.print(f"  [bold]{escape(orden)}[/bold]")
            raise SystemExit(SALIDA_USO)
        try:
            return super().__call__(*args, **kwargs)
        except OSError as e:
            # «mochila --help | head»: quien leía se fue antes de acabar. En Linux llega BrokenPipeError
            # (Rich ya lo trata); en Windows, OSError 22 y una traza enorme. No es un fallo de mochila.
            if not (isinstance(e, BrokenPipeError) or _salida_cerrada()):
                raise
            try:  # que Python no se queje al cerrar intentando vaciar la salida rota
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            except (OSError, ValueError):
                pass
            raise SystemExit(SALIDA_BIEN) from None


def _salida_cerrada() -> bool:
    """¿Se ha cerrado la salida (el otro lado de la tubería)? Si se puede vaciar, no."""
    try:
        sys.stdout.flush()
        return False
    except OSError:
        return True


app = Mochila(
    help="mochila: automatiza tareas con ficheros y mantiene tu almacén de apuntes sincronizado.",
    no_args_is_help=False,
    add_completion=True,  # --install-completion / --show-completion y el TAB (ver completar_*)
    rich_markup_mode="rich",
    context_settings={"help_option_names": []},
)


def _resumen(cmd: Any) -> str:
    """Primer párrafo de la ayuda de un comando, en una línea."""
    return " ".join(((cmd.help or "").strip().split("\n\n") or [""])[0].split())


def _comandos_por_grupo() -> list[tuple[str, str, list[str]]]:
    """GRUPOS con solo los comandos que existen, y al final los nuevos que aún no estén en GRUPOS."""
    comandos = typer.main.get_command(app).commands
    agrupados = {n for _, _, nombres in GRUPOS for n in nombres}
    resto = [n for n in comandos if n not in agrupados]
    grupos = GRUPOS + ([("Más", "", resto)] if resto else [])
    return [(tema, para, [n for n in nombres if n in comandos]) for tema, para, nombres in grupos]


def _tabla_de_ordenes(filas: list[tuple[str, str]]) -> Table:
    tabla = Table(box=None, show_header=False, padding=(0, 0, 0, 2))
    tabla.add_column(style="bold cyan", no_wrap=True)
    tabla.add_column()
    for orden, que in filas:
        tabla.add_row(escape(orden), escape(que))
    return tabla


def _cabecera() -> None:
    consola.print("[bold]mochila[/bold] — tus apuntes ordenados y sincronizados entre clase, casa y el USB.")
    consola.print("\n[bold]Uso:[/bold]  mochila COMANDO [ARGUMENTOS] [OPCIONES]")
    consola.print("[dim]      (o «tareas»: es el mismo programa con otro nombre)[/dim]")


def mostrar_ayuda() -> None:
    """Ayuda CORTA (mochila, -h, --help): lo más usado y todos los comandos, en una pantalla."""
    _cabecera()
    consola.print("\n[bold]Lo más usado:[/bold]")
    consola.print(_tabla_de_ordenes(MAS_USADO))
    consola.print("\n[bold]Todos los comandos:[/bold]")
    tabla = Table(box=None, show_header=False, padding=(0, 2, 0, 2))
    tabla.add_column(style="bold magenta", no_wrap=True)
    tabla.add_column(style="cyan")
    for tema, _, nombres in _comandos_por_grupo():
        tabla.add_row(escape(tema), escape(" · ".join(nombres)))
    consola.print(tabla)
    consola.print("\n[bold]Más ayuda:[/bold]  [bold]mochila help[/bold] (guía con ejemplos)")
    consola.print("            [bold]mochila help COMANDO[/bold] (todo sobre un comando)")
    consola.print("[dim]TAB: instalar.sh o instalar.ps1 si clonaste el repo;[/dim]")
    consola.print("[dim]     si no: mochila --install-completion[/dim]")


def mostrar_guia() -> None:
    """Ayuda LARGA (mochila help): primeros pasos, qué hace cada comando con un ejemplo, y trucos."""
    comandos = typer.main.get_command(app).commands
    _cabecera()
    consola.print("\n[bold]Primeros pasos[/bold] (una vez instalado):")
    consola.print(_tabla_de_ordenes([(f"{i}. {orden}", que) for i, (orden, que) in enumerate(PRIMEROS_PASOS, 1)]))

    consola.print("\n[bold]Todos los comandos[/bold], con un ejemplo de cada uno:")
    for tema, para, nombres in _comandos_por_grupo():
        consola.print(f"\n[bold magenta]{escape(tema)}[/bold magenta]" + (f" [dim]— {escape(para)}[/dim]" if para else ""))
        for nombre in nombres:
            consola.print(f"  [bold cyan]mochila {escape(nombre)}[/bold cyan]  {escape(_resumen(comandos[nombre]))}")
            # El ejemplo más útil (entero, para copiarlo): el elegido para la guía o el primero que lleva
            # algo más que el comando a secas. None en EJEMPLO_GUIA = basta con el comando.
            ejemplo = EJEMPLO_GUIA.get(nombre, "") if nombre in EJEMPLO_GUIA else next(
                (c for c, _ in EJEMPLOS.get(nombre, []) if c != f"mochila {nombre}"), "")
            if ejemplo:
                consola.print(f"      [dim]$ {escape(ejemplo)}[/dim]", soft_wrap=True)

    consola.print("\n[bold]Trucos:[/bold]")
    consola.print(_tabla_de_ordenes(TRUCOS))
    consola.print("\nTodo sobre un comando (opciones y más ejemplos): [bold]mochila help COMANDO[/bold] "
                  "o [bold]mochila COMANDO -h[/bold]")
    consola.print("Activa el TAB: [bold]instalar.sh[/bold] o [bold]instalar.ps1[/bold] si clonaste el repo; "
                  "si no: [bold]mochila --install-completion[/bold]. Ver su script: "
                  "[bold]mochila --show-completion[/bold]")


@app.callback(invoke_without_command=True)
def principal(
    ctx: typer.Context,
    config_ruta: Annotated[
        Optional[Path],
        typer.Option(
            "--config",
            metavar="RUTA",
            help="Usa otro acciones.json (por defecto: ./acciones.json o ~/.config/mochila/).",
        ),
    ] = None,
    ayuda: Annotated[
        bool,
        typer.Option("-h", "--help", help="Muestra esta ayuda y sale.", is_eager=True),
    ] = False,
    ver_version: Annotated[
        bool,
        typer.Option("-V", "--version", help="Muestra la versión y sale (lo mismo que mochila version).", is_eager=True),
    ] = False,
):
    if ver_version:
        version()
        raise typer.Exit()
    if ayuda or ctx.invoked_subcommand is None:
        mostrar_ayuda()
        raise typer.Exit()
    ctx.obj = config_ruta


# version y help son de la propia app; el resto de comandos están en tareas/comandos/, un módulo
# por grupo de la ayuda, y se unen al final de este fichero.
comando = registrador(app)


@comando
def version() -> None:
    """Muestra la versión instalada."""
    # El mismo programa se instala como «mochila» y como «tareas» (el nombre de la spec v0)
    nombre = "tareas" if Path(sys.argv[0]).stem.lower() == "tareas" else "mochila"
    consola.print(f"{nombre} {__version__}")


@comando(nombre="help")
def ayuda(
    ctx: typer.Context,
    nombre: Annotated[
        Optional[str],
        typer.Argument(metavar="COMANDO", help="Comando del que quieres la ayuda (sin él, la lista de comandos)."),
    ] = None,
) -> None:
    """La guía con ejemplos de cada comando, o todo sobre uno: mochila help COMANDO."""
    if nombre is None:
        mostrar_guia()
        return
    comandos = typer.main.get_command(app).commands
    if nombre not in comandos:
        consola.print(f"[red]No existe el comando «{escape(nombre)}».[/red] Mira la lista con: mochila help")
        raise typer.Exit(SALIDA_USO)  # como el resto de errores de uso
    # Pide a ese comando su propia ayuda, igual que si escribieras «mochila NOMBRE --help»
    comandos[nombre].make_context(nombre, ["--help"], parent=ctx.parent)


# ---------- Autocompletado con TAB ----------
# Al pulsar TAB la terminal ejecuta mochila por debajo y enseña lo que devuelven estas funciones.
# Nunca deben fallar ni escribir nada: si algo va mal, simplemente no sugieren nada.

# Script de PowerShell: el de Typer, con dos arreglos. Con el original, un TAB en una ruta
# devolvía una línea vacía, PowerShell daba error y las variables _MOCHILA_COMPLETE... se quedaban
# puestas: desde entonces, cada «mochila» de esa ventana solo imprimía una línea en blanco.
#   1. Se salta las sugerencias vacías (PowerShell no acepta una sugerencia vacía).
#   2. try/finally: borra SIEMPRE las variables, aunque algo falle o pulses Ctrl+C.
# Sin sugerencias, PowerShell completa la ruta él solo, como siempre.
SCRIPT_TAB_POWERSHELL = """
Import-Module PSReadLine
Set-PSReadLineKeyHandler -Chord Tab -Function MenuComplete
$scriptblock = {
    param($wordToComplete, $commandAst, $cursorPosition)
    try {
        $Env:%(autocomplete_var)s = "complete_powershell"
        $Env:_TYPER_COMPLETE_ARGS = $commandAst.ToString()
        $Env:_TYPER_COMPLETE_WORD_TO_COMPLETE = $wordToComplete
        %(prog_name)s | ForEach-Object {
            $commandArray = $_ -Split ":::"
            $command = $commandArray[0]
            $helpString = $commandArray[1]
            if (-not [string]::IsNullOrWhiteSpace($command)) {
                if ([string]::IsNullOrWhiteSpace($helpString)) { $helpString = $command }
                [System.Management.Automation.CompletionResult]::new(
                    $command, $command, 'ParameterValue', $helpString)
            }
        }
    } finally {
        Remove-Item Env:%(autocomplete_var)s, Env:_TYPER_COMPLETE_ARGS, Env:_TYPER_COMPLETE_WORD_TO_COMPLETE -ErrorAction SilentlyContinue
    }
}
Register-ArgumentCompleter -Native -CommandName %(prog_name)s -ScriptBlock $scriptblock
"""
# Typer no deja cambiarlo por configuración: se sustituye su plantilla (la usan instalar.ps1,
# --install-completion y --show-completion). Si Typer cambia, lo detecta test_completado.py.
_completion_classes.PowerShellComplete.source_template = SCRIPT_TAB_POWERSHELL
for _terminal in ("powershell", "pwsh"):
    _completion_shared._completion_scripts[_terminal] = SCRIPT_TAB_POWERSHELL


# ---------- los grupos de comandos ----------
# Sin nombre: sus comandos se unen a la app tal cual (mochila sync, no «mochila almacen sync»).
for _grupo in (ficheros, ia_cmd, almacen, seguridad, proyectos, datos, web):
    app.add_typer(_grupo.grupo)
