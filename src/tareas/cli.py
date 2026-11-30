"""Interfaz de línea de órdenes de mochila: aquí solo hay órdenes, opciones y salida por pantalla."""

import functools
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Optional

import typer
from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from tareas import URL_EJEMPLO_ACCIONES, __version__, ciclos, config, escanear, hook, sincronizar, web
from tareas import configurar as configurar_mod  # «configurar» ya es el nombre del comando
from tareas import configurar_ia as configurar_ia_mod
from tareas import ia, almacen_nuevo
from tareas import doctor as doctor_mod  # «doctor», «entregar» y «pendientes» ya son nombres de comandos
from tareas import duplicados as duplicados_mod
from tareas import entregar as entregar_mod
from tareas import inventario as inventario_mod
from tareas import pendientes as pendientes_mod
from tareas import readme as readme_mod
from tareas.errores import (SALIDA_BIEN, SALIDA_FALLO, SALIDA_SIN_IA, SALIDA_USO, ConfigError, GitError,
                            IANoDisponible, TareasError)
from tareas.inventario import tamano_legible
from tareas.motor import Motor, sugerir
from typer import _completion_classes, _completion_shared, rich_utils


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
consola = Console(highlight=False)
consola_err = Console(stderr=True, highlight=False)

COLORES = {"hecho": "green", "simulado": "cyan", "saltado": "yellow", "error": "red"}


def controlar_errores(funcion):
    """Convierte cualquier TareasError en un mensaje en rojo y su código de salida (sin traza)."""

    @functools.wraps(funcion)
    def envoltorio(*args, **kwargs):
        try:
            return funcion(*args, **kwargs)
        except TareasError as e:
            consola_err.print(f"[red]✘ {escape(str(e))}[/red]")
            if isinstance(e, IANoDisponible):
                consola_err.print("Las acciones sin IA siguen funcionando: mira cuáles son con «mochila acciones».")
            raise typer.Exit(e.codigo_salida) from None

    return envoltorio


RESPUESTAS_SI = {"s", "si", "sí", "y", "yes"}
RESPUESTAS_NO = {"n", "no"}


def preguntar(pregunta: str, si_por_defecto: bool = False) -> bool:
    """Pregunta s/n (acepta s, sí, si, y, yes / n, no). La mayúscula es lo que hace Enter.

    Por defecto, Enter es «no»: lo que mueve, borra, sube o cambia otro programa nunca se hace sin un «s».
    Con si_por_defecto, Enter es «sí»: solo para lo que se puede deshacer y es lo que quieres casi
    siempre (crear carpetas vacías, guardar con copia de lo anterior...).
    Cualquier otra cosa (un «7», una errata como «sw») no se toma como «no» en silencio: lo dice y
    vuelve a preguntar (instalación cruzada del 26-nov, issue #69). Si se acaba la entrada (stdin cerrado,
    una tubería), typer.prompt lanza Abort como antes: se cancela la orden y no se hace nada.
    """
    opciones = "[S/n]" if si_por_defecto else "[s/N]"
    while True:
        respuesta = typer.prompt(f"{pregunta} {opciones}", default="", show_default=False).strip().lower()
        if not respuesta:
            return si_por_defecto
        if respuesta in RESPUESTAS_SI:
            return True
        if respuesta in RESPUESTAS_NO:
            return False
        enter = "sí" if si_por_defecto else "no"
        consola.print(f"[yellow]No te he entendido («{escape(respuesta)}»).[/yellow] "
                      f"Escribe s (sí) o n (no), o pulsa Enter para «{enter}».")


def confirmar(pregunta: str, si_por_defecto: bool = False) -> None:
    """Como preguntar, pero si la respuesta no es «sí» cancela la orden."""
    if not preguntar(pregunta, si_por_defecto):
        raise typer.Abort()


# ---------- ayuda ----------
# Ejemplos por comando: salen en `mochila` (ayuda general) y al final de `mochila COMANDO --help`.
# Hay un test que obliga a que cada comando nuevo tenga los suyos.
EJEMPLOS: dict[str, list[tuple[str, str]]] = {
    "configurar": [
        ("mochila configurar", "Te pregunta ciclo, curso y asignaturas, y deja acciones.json a tu medida"),
        ("mochila configurar --ciclo asix --curso 2 --simular", "Enseña cómo quedaría para 2º de ASIR/ASIX, sin guardar"),
        ('mochila configurar --ciclo smx --curso 1 --nueva "fol=fol,contrato" --si', "Sin preguntas, con una asignatura más"),
        ("mochila configurar --plantilla acciones.json", "Parte del acciones.json del repo (lo hace el instalador)"),
    ],
    "scan-secrets": [
        ("mochila scan-secrets", "Revisa la carpeta actual (solo lo que se subiría a git)"),
        ("mochila scan-secrets --staged", "Revisa solo lo preparado con git add: úsalo antes de cada commit"),
        ("mochila scan-secrets --historial", "Revisa TODO el historial de git (cero claves, exige la rúbrica)"),
        ("mochila scan-secrets ~/DAM-almacen --alta", "Otra carpeta, solo hallazgos seguros"),
    ],
    "instalar-hook": [
        ("mochila instalar-hook", "Revisa claves en cada git commit del repositorio actual"),
        ("mochila instalar-hook ~/DAM-almacen", "En otro repositorio"),
        ("mochila instalar-hook --revisor", "Además, el agente revisor mira cada commit con código"),
        ("mochila instalar-hook --quitar", "Lo desactiva"),
    ],
    "doctor": [
        ("mochila doctor", "Revisa el proyecto de la carpeta actual"),
        ("mochila doctor ~/Electrician", "Revisa otro proyecto (no cambia nada)"),
    ],
    "pendientes": [
        ("mochila pendientes ~/Electrician", "Etiquetas por fichero, lo que está sin verificar y el registro de pendientes"),
        ("mochila pendientes ~/Electrician --quien Gabi", "Solo lo que te toca a ti (y lo de «Todos»)"),
        ("mochila pendientes . --resumen", "Solo los números, sin las listas"),
    ],
    "entregar": [
        ("mochila entregar ~/Electrician --simular", "Enseña qué entraría en el zip y qué se queda fuera, sin crearlo"),
        ("mochila entregar ~/Electrician", "Crea Electrician_AAAA-MM-DD.zip al lado de la carpeta"),
        ("mochila entregar . --destino ~/Escritorio", "El zip de la carpeta actual, en otra carpeta"),
        ('mochila entregar . --nombre "Vidal_Gabriel_practica3"', "Con el nombre que pida el profesor"),
    ],
    "inventario": [
        ("mochila inventario ~/Desktop", "Qué hay en el Escritorio: tamaños, repos, tipos, instaladores y basura"),
        ("mochila inventario ~ --guardar ~/inventario.md", "Todo tu usuario, con el informe completo en un .md"),
        ("mochila inventario ~/Downloads --top 30", "Enseña 30 filas por lista en vez de 15"),
    ],
    "duplicados": [
        ("mochila duplicados ~/Datos", "Ficheros repetidos y carpetas que son copia de otra (no borra nada)"),
        ("mochila duplicados ~/Datos --guardar ~/duplicados.md", "Con el informe en un .md para repasarlo con calma"),
        ("mochila duplicados ~/Downloads --top 50", "Enseña los 50 grupos más grandes en vez de 15"),
    ],
    "readme": [
        ("mochila readme ~/Datos --simular", "Enseña qué README crearía o pondría al día, sin tocar nada"),
        ("mochila readme ~/Datos", "Lo hace de verdad: enseña la lista y pregunta s/N"),
        ("mochila readme ~/Datos/SMX --niveles 1", "Solo SMX y sus carpetas de primer nivel"),
    ],
    "test-links": [
        ("mochila test-links ~/portfolio", "Revisa todos los .html de la carpeta (enlaces internos y externos)"),
        ("mochila test-links index.html", "Una sola página"),
        ("mochila test-links ~/portfolio --sin-externos", "Solo enlaces internos: no necesita internet"),
        ("mochila test-links https://tu-web.com", "Una página ya publicada"),
    ],
    "check-headers": [
        ("mochila check-headers https://tu-web.com", "Cabeceras de seguridad de tu web"),
        ("mochila check-headers https://tu-api.onrender.com --timeout 60", "Render gratis tarda en despertar: dale más tiempo"),
    ],
    "version": [
        ("mochila version", "Muestra la versión instalada"),
    ],
    "help": [
        ("mochila help", "La lista de comandos (lo mismo que mochila --help)"),
        ("mochila help sync", "La ayuda detallada de un comando (lo mismo que mochila sync --help)"),
    ],
    "listar": [
        ("mochila listar", "Lista la carpeta actual"),
        ("mochila listar ~/DAM-almacen", "Lista una carpeta (~ también vale en Windows)"),
        ('mochila listar "C:\\Users\\HP\\Desktop\\DAM"', "Rutas con espacios, entre comillas"),
    ],
    "validar": [
        ("mochila validar", "Comprueba el acciones.json que usa mochila"),
        ("mochila --config pruebas/roto.json validar", "Comprueba otro fichero (--config va ANTES del comando)"),
    ],
    "acciones": [
        ("mochila acciones", "Tabla con el nombre, tipo y descripción de cada acción"),
        ("mochila --config ~/prueba-smx/acciones.json acciones", "Las de otro acciones.json (--config va ANTES del comando)"),
        ("mochila ejecutar convertir-webp ~/Descargas --simular", "Después, usa una por su nombre: primero simulando"),
        ("mochila ejecutar convertir-webp ~/Descargas/portada.png", "Solo un fichero, no toda la carpeta"),
        ("mochila ejecutar -h", "Todas las opciones de ejecutar"),
    ],
    "ejecutar": [
        ("mochila ejecutar ordenar . --simular", "Cómo ordenaría la carpeta en la que estás, sin tocar nada"),
        ("mochila ejecutar ordenar .", "Lo hace de verdad: enseña la tabla y pregunta s/N"),
        ("mochila ejecutar limpiar-temporales ~/pruebas-tareas", "Usa otra carpeta en vez del origen de la acción"),
        ("mochila ejecutar convertir-webp ~/Descargas/portada.png", "Solo ese fichero, no toda la carpeta"),
        ("mochila ejecutar convertir-webp . --si", "Sin preguntar (solo si estás seguro)"),
        ("mochila ejecutar repasar-carpeta . --simular", "Una secuencia: varias acciones seguidas en esta carpeta, sin tocar nada"),
    ],
    "configurar-ia": [
        ("mochila configurar-ia", "Te pregunta: modelos gratis de OpenCode o el servidor del centro"),
        ("mochila configurar-ia --proveedor opencode --modelo opencode/glm-5.3-flash-free", "Ese modelo gratis, sin elegir de la lista"),
        ("mochila configurar-ia --proveedor centro", "Vuelve al servidor del centro"),
    ],
    "comprobar-ia": [
        ("mochila comprobar-ia", "¿Responde el modelo que usa mochila? Enseña cuál es, nunca la clave"),
        ("MOCHILA_IA=centro mochila comprobar-ia", "Solo esta vez, con el servidor del centro (en PowerShell: $env:MOCHILA_IA=\"centro\")"),
    ],
    "crear-almacen": [
        ("mochila crear-almacen", "Baja tu almacén de GitHub o te ayuda a crearlo (privado y con el nombre de tu ciclo)"),
        ("mochila --config acciones.json crear-almacen", "Con las asignaturas de otro acciones.json"),
    ],
    "status": [
        ("mochila status", "Qué has cambiado y qué hay nuevo en GitHub (no modifica nada)"),
        ("mochila status programacion", "Mira solo la asignatura programacion"),
        ("mochila status --almacen D:\\DAM-almacen", "Almacén en otra ruta (por ejemplo, el USB)"),
    ],
    "sync": [
        ("mochila sync --simular", "Enseña qué haría, sin tocar nada"),
        ("mochila sync", "Sube o baja según toque, con mensaje automático"),
        ('mochila sync -m "lo que he hecho"', "Todo el almacén, con tu mensaje"),
        ('mochila sync programacion -m "tema 3"', "Solo asignaturas/programacion"),
        ("mochila sync --integrar", "Cambios en los dos lados: guarda lo tuyo, une y sube"),
    ],
}

# (tema, para qué, comandos): el tema y el «para qué» salen en la primera columna de la tabla de ayuda
GRUPOS = [
    ("Ficheros", "ordenar y limpiar", ["configurar", "listar", "validar", "acciones", "ejecutar"]),
    ("IA", "gratis o del centro", ["configurar-ia", "comprobar-ia"]),
    ("Almacén (git)", "clase, casa y USB", ["crear-almacen", "status", "sync"]),
    ("Seguridad", "claves expuestas", ["scan-secrets", "instalar-hook"]),
    ("Tus proyectos", "revisar y entregar", ["doctor", "pendientes", "entregar"]),
    ("Tus datos", "organizar el PC", ["inventario", "duplicados", "readme"]),
    ("Tu web", "enlaces y cabeceras", ["test-links", "check-headers"]),
    ("Otros", "", ["version", "help"]),
]


def _resumen(cmd: Any) -> str:
    """Primer párrafo de la ayuda de un comando, en una línea."""
    return " ".join(((cmd.help or "").strip().split("\n\n") or [""])[0].split())


# Lo primero que hace casi todo el mundo: sale en la ayuda corta y en los primeros pasos de la larga
MAS_USADO = [
    ("mochila ejecutar ordenar . --simular", "Adónde iría cada fichero (no mueve)"),
    ("mochila ejecutar ordenar .", "Mueve cada apunte a su asignatura"),
    ("mochila ejecutar resumir-tema APUNTE.pdf", "Resumen con IA al lado del apunte"),
    ("mochila sync", "Sube lo nuevo y baja lo de otro PC"),
    ("mochila acciones", "Las acciones que puedes ejecutar"),
]

PRIMEROS_PASOS = [
    ("mochila configurar", "Una vez: tu ciclo, tu curso y tus asignaturas"),
    ("mochila crear-almacen", "Una vez: tu almacén de apuntes en GitHub (privado)"),
    ("mochila ejecutar ordenar . --simular", "En tu carpeta de Descargas: mira adónde iría cada cosa"),
    ("mochila ejecutar ordenar .", "Si te parece bien, lo hace (y te pregunta antes)"),
    ("mochila sync", "Lo sube: en clase, en casa y en el USB tendrás lo mismo"),
]

# El ejemplo de cada comando en la guía (mochila help), cuando el primero de EJEMPLOS no es el más útil
EJEMPLO_GUIA: dict[str, Optional[str]] = {
    "configurar": "mochila configurar --ciclo daw --curso 1 --simular",
    "listar": "mochila listar ~/Downloads",
    "validar": None,
    "acciones": None,
    "configurar-ia": "mochila configurar-ia --proveedor opencode",
    "comprobar-ia": None,
    "crear-almacen": None,
}

TRUCOS = [
    ("Un punto, «.»", "es la carpeta en la que estás: mochila ejecutar ordenar ."),
    ("--simular", "enseña qué haría sin tocar nada. Úsalo siempre la primera vez."),
    ("--si", "no pregunta (solo si estás seguro)."),
    ("ejecutar", "lanza una ACCIÓN de acciones.json (ordenar, resumir-tema...): mira cuáles con mochila acciones."),
    ("TAB", "completa comandos, acciones y asignaturas: escribe «mochila ej» y pulsa TAB."),
    ("--config RUTA", "usa otro acciones.json (va antes del comando)."),
]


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


def comando(funcion=None, *, nombre: Optional[str] = None):
    """Registra un subcomando con su ayuda -h/--help y sus ejemplos al final.

    Uso normal: @comando (el nombre sale de la función: scan_secrets -> scan-secrets).
    Si el nombre choca con Python (help ya existe), se da a mano: @comando(nombre="help").
    """

    def registrar(f):
        nombre_cmd = nombre or f.__name__.replace("_", "-")
        ejemplos = EJEMPLOS.get(nombre_cmd, [])
        epilog = None
        if ejemplos:
            lineas = [f"$ {escape(c)}  [dim]— {escape(e)}[/dim]" for c, e in ejemplos]
            epilog = "[bold]Ejemplos:[/bold]\n\n" + "\n\n".join(lineas)
        return app.command(
            nombre_cmd, epilog=epilog, context_settings={"help_option_names": ["-h", "--help"]}
        )(f)

    return registrar(funcion) if funcion is not None else registrar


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


@comando
@controlar_errores
def listar(
    carpeta: Annotated[
        Path, typer.Argument(metavar="CARPETA", help="Carpeta que quieres ver (por defecto, la actual).")
    ] = Path("."),
) -> None:
    """Lista los ficheros de una carpeta en una tabla.

    Muestra nombre, tipo (extensión o «carpeta»), tamaño y fecha de modificación. Primero van las carpetas y después los ficheros, por orden alfabético.

    Sin CARPETA usa la carpeta actual. Sale con 1 si la ruta no existe o no es una carpeta.
    """
    carpeta = carpeta.expanduser()
    if not carpeta.is_dir():
        raise TareasError(f"«{carpeta}» no existe o no es una carpeta.")
    elementos = sorted(carpeta.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not elementos:
        consola.print(f"La carpeta «{escape(str(carpeta))}» está vacía.")
        return
    tabla = Table(title=f"Contenido de {escape(str(carpeta.resolve()))}")
    tabla.add_column("Nombre")
    tabla.add_column("Tipo")
    tabla.add_column("Tamaño", justify="right")
    tabla.add_column("Modificado")
    for ruta in elementos:
        try:
            datos = ruta.stat()
        except OSError:
            continue  # enlace roto o sin permisos
        es_carpeta = ruta.is_dir()
        tipo = "carpeta" if es_carpeta else (ruta.suffix.lower() or "(sin extensión)")
        tamano = "—" if es_carpeta else tamano_legible(datos.st_size)
        fecha = datetime.fromtimestamp(datos.st_mtime).strftime("%Y-%m-%d %H:%M")
        tabla.add_row(escape(ruta.name), tipo, tamano, fecha)
    consola.print(tabla)


@comando
@controlar_errores
def validar(ctx: typer.Context) -> None:
    """Comprueba que acciones.json está bien escrito.

    Sale con 3 si no es válido. Comprueba el fichero entero ANTES de tocar ningún fichero tuyo: JSON bien escrito, campos obligatorios, tipos de acción, filtros, expresiones regulares y plantillas.

    Si algo falla, el mensaje dice qué acción y qué campo.
    """
    ruta = config.buscar(ctx.obj)
    acciones = config.cargar(ruta)
    consola.print(f"[green]✔ {len(acciones)} acciones válidas[/green] ({escape(str(ruta))})")


@comando
@controlar_errores
def acciones(ctx: typer.Context) -> None:
    """Lista las acciones definidas en acciones.json.

    Muestra el nombre (el que escribes en «mochila ejecutar NOMBRE»), el tipo y la descripción.

    Tipos sin IA: mover, copiar, renombrar, borrar, ordenar (por asignatura) y convertir (a WebP).

    Y «secuencia»: varias acciones seguidas (sus pasos salen entre paréntesis).

    Tipos con IA (columna IA): resumir, renombrar-ia y clasificar. Necesitan un modelo: los gratis de OpenCode o el servidor del centro (elige con mochila configurar-ia y compruébalo con mochila comprobar-ia); las demás funcionan sin red.
    """
    lista = config.cargar(config.buscar(ctx.obj))
    tabla = Table(title="Acciones disponibles")
    tabla.add_column("Nombre", style="bold")
    tabla.add_column("Tipo")
    tabla.add_column("IA", justify="center")
    tabla.add_column("Descripción")
    tipos = {a["nombre"]: a["tipo"] for a in lista}
    for a in lista:
        pasos = a.get("pasos", []) if a["tipo"] == "secuencia" else []
        con_ia = a["tipo"] in config.TIPOS_IA or any(tipos[p] in config.TIPOS_IA for p in pasos)
        ia = "[magenta]sí[/magenta]" if con_ia else "—"
        descripcion = escape(a["descripcion"]) + (f" [dim]({escape(' → '.join(pasos))})[/dim]" if pasos else "")
        tabla.add_row(escape(a["nombre"]), a["tipo"], ia, descripcion)
    consola.print(tabla)
    consola.print("Para usar una: [bold]mochila ejecutar NOMBRE CARPETA --simular[/bold] (o un solo fichero en vez de "
                  "la carpeta). Ejemplos: [bold]mochila acciones -h[/bold]")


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


def _config_al_completar(ctx: typer.Context) -> Optional[Path]:
    """El --config escrito en la línea (al completar no se ejecuta principal(), que es quien lo guarda).

    Al completar, Typer deja los valores como texto sin convertir: por eso el Path().
    """
    valor = ctx.find_root().params.get("config_ruta")
    return Path(valor) if valor else None


def completar_acciones(ctx: typer.Context, incomplete: str) -> list[tuple[str, str]]:
    """TAB en «mochila ejecutar NOMBRE»: los nombres de acciones.json, con su descripción."""
    try:
        lista = config.cargar(config.buscar(_config_al_completar(ctx)))
    except (TareasError, OSError):
        return []
    return [(a["nombre"], a["descripcion"]) for a in lista if a["nombre"].startswith(incomplete)]


def completar_asignaturas(ctx: typer.Context, incomplete: str) -> list[str]:
    """TAB en «mochila status/sync ASIGNATURA»: las carpetas que hay dentro de asignaturas/ del almacén."""
    ctx.obj = _config_al_completar(ctx)
    opcion = ctx.params.get("almacen")
    try:
        alm = _abrir_almacen(ctx, Path(opcion) if opcion else None)
        carpetas = [p for p in (alm.ruta / alm.carpeta_asignaturas).iterdir() if p.is_dir()]
    except (TareasError, OSError):
        return []
    return sorted(
        p.name
        for p in carpetas
        if p.name.startswith(incomplete)
        and not p.name.startswith(".")
        and p.name.lower() not in sincronizar.CARPETAS_PRIVADAS
    )


def con_virgulilla(ruta: Path) -> str:
    """C:\\Users\\HP\\pruebas-tareas\\x.pdf -> ~\\pruebas-tareas\\x.pdf: más corta y sin tu nombre de usuario."""
    casa = Path.home()
    try:
        return str(Path("~") / ruta.relative_to(casa))
    except ValueError:
        return str(ruta)


def pintar_tabla(nombre: str, resultados, simular: bool) -> None:
    titulo = f"{nombre} (SIMULACIÓN: no se ha tocado nada)" if simular else nombre
    # min_width: con pocos ficheros la tabla es estrecha y el título se partía en dos líneas
    tabla = Table(title=titulo, min_width=len(titulo))
    tabla.add_column("Fichero", overflow="fold")
    tabla.add_column("Destino", overflow="fold")
    tabla.add_column("Estado")
    con_detalle = any(r.nota for r in resultados)  # tokens, segundos, categoría, por qué se salta...
    if con_detalle:
        tabla.add_column("Detalle", overflow="fold")
    for r in resultados:
        destino = escape(con_virgulilla(r.destino)) if r.destino else "—"
        color = COLORES.get(r.estado, "white")
        fila = [escape(r.origen.name), destino, f"[{color}]{r.estado}[/{color}]"]
        if con_detalle:
            fila.append(escape(r.nota))
        tabla.add_row(*fila)
    consola.print(tabla)
    cuenta = {e: sum(1 for r in resultados if r.estado == e) for e in COLORES}
    consola.print(
        f"{len(resultados)} ficheros · {cuenta['hecho']} hechos · {cuenta['simulado']} simulados · "
        f"{cuenta['saltado']} saltados · {cuenta['error']} con error"
    )


@comando
@controlar_errores
def ejecutar(
    ctx: typer.Context,
    nombre: Annotated[str, typer.Argument(metavar="NOMBRE", help="Nombre de la acción (ver: mochila acciones)", autocompletion=completar_acciones)],
    carpeta: Annotated[Optional[Path], typer.Argument(metavar="CARPETA|FICHERO", help="Carpeta sobre la que actuar, o un solo fichero (por defecto, el origen de la acción).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Enseña qué haría sin tocar nada.")] = False,
    si: Annotated[bool, typer.Option("--si", help="No pregunta antes de actuar (solo si estás seguro).")] = False,
) -> None:
    """Ejecuta una acción de acciones.json sobre una carpeta o un fichero.

    Sin CARPETA usa el «origen» de la acción. Con un FICHERO actúa solo sobre él, si cumple el filtro de la acción (si no, dice por qué y no hace nada). Empieza SIEMPRE con --simular: enseña una tabla fichero → destino sin tocar nada.

    Sin --simular, las acciones que borran (o que tienen «confirmar») enseñan primero la tabla y preguntan s/N; --si se salta la pregunta.

    Nunca sobrescribe: si el destino ya existe, añade « (1)». Sale con 1 si algún fichero falla.

    Una acción ordenar con «al_almacen»: true manda cada fichero a asignaturas/ASIGNATURA de tu almacén (y dentro, a la carpeta de su unidad: «unitat 1», «UD01», «Tema 1»...; si no la hay, la crea) y, al acabar, pregunta si quieres hacer mochila sync (con --si no lo hace: te lo recuerda).

    Con «por_tipo»: "~/Datos/POR-TIPO", lo que no es de ninguna asignatura va a POR-TIPO/DOCUMENTOS, IMAGENES, COMPRIMIDOS... si esa carpeta ya existe (si no, se queda donde está). Los ficheros del sistema, temporales y descargas a medias (desktop.ini, .crdownload, .part...) no se mueven nunca.

    Una acción de tipo «secuencia» ejecuta varias acciones seguidas sobre una carpeta (no un fichero suelto): sus «pasos», cada uno con su tabla y su pregunta. Lo que un paso mueve fuera de la carpeta ya no lo ven los siguientes. Si un paso falla, no sigue con los demás.
    """
    motor = Motor(config.cargar(config.buscar(ctx.obj)))
    pasos = motor.pasos(nombre)
    if not simular and any(motor.acciones[p].necesita_ia for p in pasos):
        motor.proveedor = ia.crear_proveedor()  # solo si hace falta: lo demás va sin red
    if pasos == [nombre]:
        _ejecutar_una(ctx, motor, nombre, carpeta, simular, si)
    else:
        _ejecutar_secuencia(ctx, motor, nombre, pasos, carpeta, simular, si)


def _ejecutar_secuencia(ctx: typer.Context, motor: Motor, nombre: str, pasos: list[str], carpeta: Optional[Path],
                        simular: bool, si: bool) -> None:
    """Los pasos de una secuencia, en orden. Cada uno enseña su tabla y pregunta como si lo lanzaras tú;
    si uno falla (o le dices que no), los que faltan no se ejecutan (ADR-0007)."""
    carpeta = motor.carpeta_de_secuencia(nombre, carpeta)
    consola.print(f"[bold]Secuencia «{escape(nombre)}»:[/bold] {len(pasos)} pasos: {escape(' → '.join(pasos))}")
    if simular:
        consola.print("[yellow]En la simulación cada paso mira la carpeta tal como está ahora;[/yellow] de verdad, "
                      "cada paso trabaja con lo que deje el anterior (lo renombrado, lo movido...).")
    for i, paso in enumerate(pasos, start=1):
        consola.print(f"\n[bold]Paso {i} de {len(pasos)}: {escape(paso)}[/bold]")
        try:
            _ejecutar_una(ctx, motor, paso, carpeta, simular, si, en_secuencia=True)
        except (typer.Exit, typer.Abort, TareasError):
            faltan = pasos[i:]
            siguientes = f" No sigo con {', '.join(faltan)}." if faltan else ""
            hechos = " Lo de los pasos anteriores ya está hecho." if i > 1 else ""
            consola.print(f"[yellow]El paso «{escape(paso)}» no ha terminado bien.{escape(siguientes)}[/yellow]"
                          f"{hechos}")
            raise
    if simular:
        consola.print("\nPara hacerlo de verdad, repite la orden sin --simular.")
    else:
        consola.print(f"\n[green]✔ Secuencia «{escape(nombre)}» terminada: {len(pasos)} pasos.[/green]")


def _ejecutar_una(ctx: typer.Context, motor: Motor, nombre: str, carpeta: Optional[Path], simular: bool, si: bool,
                  en_secuencia: bool = False) -> None:
    """Una acción normal: vista previa y pregunta si toca, la tabla, y el sync del almacén si hace falta."""
    accion, ficheros = motor.preparar(nombre, carpeta)
    almacen = None
    if accion.config.get("al_almacen"):
        almacen = _abrir_almacen(ctx, None)
        asignaturas = almacen.ruta / almacen.carpeta_asignaturas
        if not almacen.ruta.is_dir():
            raise TareasError(f"Aún no tienes tu almacén de apuntes en este equipo ({almacen.ruta}). "
                              "Prepáralo con: mochila crear-almacen")
        if not asignaturas.is_dir():
            raise TareasError(f"Tu almacén ({almacen.ruta}) aún no tiene las carpetas de tus asignaturas. "
                              "Créalas con: mochila configurar (te pregunta si las creo)")
        accion.config["destino"] = str(asignaturas)
    if not ficheros:
        consola.print("Ningún fichero cumple el filtro: no hay nada que hacer.")
        return
    if not simular and not si and (accion.destructiva or accion.config.get("confirmar")):
        previsto = accion.ejecutar(ficheros, True)  # vista previa: no toca nada
        pintar_tabla(nombre, previsto, True)
        n = sum(1 for r in previsto if r.estado == "simulado")
        if n == 0:
            consola.print("No hay nada que hacer.")
            return
        confirmar(f"¿{'BORRAR' if accion.destructiva else 'Aplicar la acción a'} {n} fichero(s)?")
    resultados = accion.ejecutar(ficheros, simular)
    pintar_tabla(nombre, resultados, simular)
    if simular and not en_secuencia:
        consola.print("Para hacerlo de verdad, repite la orden sin --simular.")
    # solo cuenta lo que ha entrado en el almacén (lo de «por_tipo» no se sube)
    hechos = sum(1 for r in resultados if r.estado == "hecho" and r.nota != "por tipo")
    if almacen is not None and hechos:
        if not (almacen.ruta / ".git").exists():  # p. ej. un almacén de prueba: los apuntes se quedan ahí
            consola.print(f"[yellow]Tu almacén ({escape(str(almacen.ruta))}) no es un repositorio git:[/yellow] "
                          "los apuntes ya están en él, pero mochila sync no puede subirlos. Para eso, clónalo de GitHub.")
        elif almacen_nuevo.solo_en_este_equipo(almacen.ruta):  # issue #53: aún sin GitHub
            consola.print("Tus apuntes ya están en tu almacén, que está solo en este equipo. Para tenerlos también "
                          "en GitHub (clase, casa y USB): [bold]mochila crear-almacen[/bold]")
        elif si:
            consola.print("Para subir los apuntes a GitHub: [bold]mochila sync[/bold]")
        elif preguntar(f"¿Hago ahora mochila sync para subir {hechos} apunte(s) nuevo(s) a GitHub?"):
            _pintar_sync(almacen.sincronizar(None, f"ordenar: {hechos} apunte(s) nuevo(s)"))
        else:
            consola.print("Vale. Cuando quieras subirlos: [bold]mochila sync[/bold]")
    if accion.corte_ia is not None:  # la IA se cayó a mitad: lo hecho, hecho; el resto, sin tocar
        raise accion.corte_ia
    if any(r.estado == "error" for r in resultados):
        raise typer.Exit(SALIDA_FALLO)


@comando(nombre="comprobar-ia")
@controlar_errores
def comprobar_ia() -> None:
    """Comprueba que responde el modelo de IA (nunca enseña la clave).

    Usa lo que elegiste con mochila configurar-ia: los modelos gratis de OpenCode o el servidor del centro. Con el del centro lee CENTRO_IA_URL, CENTRO_IA_KEY, CENTRO_IA_CA y CENTRO_IA_MODELO de tu terminal o de un .env (mira .env.example).

    Hace una pregunta mínima al modelo. Sale con 4 si no responde: sin clave, sin red, sin certificado, sin opencode...
    """
    proveedor = ia.crear_proveedor()
    consola.print(escape(proveedor.descripcion()))
    r = proveedor.completar(ia.PRUEBA_SISTEMA, ia.PRUEBA_MENSAJE, max_tokens=5)
    consola.print(f"[green]✔ El modelo responde «{escape(_una_linea(r.texto))}» en {r.segundos:.1f} s[/green] "
                  f"({r.resumen()})")


def _una_linea(texto: str, largo: int = 60) -> str:
    """La primera línea de una respuesta, cortada: para enseñar que el modelo contesta, no lo que dice entero."""
    primera = (texto.strip().splitlines() or [""])[0].strip()
    return primera if len(primera) <= largo else primera[:largo - 1] + "…"


def _elegir_numero(pregunta: str, cuantas: int, defecto: int) -> int:
    """Pide un número entre 1 y cuantas; devuelve el índice (desde 0)."""
    while True:
        respuesta = typer.prompt(pregunta, default=str(defecto + 1)).strip()
        if respuesta.isdigit() and 1 <= int(respuesta) <= cuantas:
            return int(respuesta) - 1
        consola.print(f"[yellow]Escribe un número del 1 al {cuantas}.[/yellow]")


def _pedir_proveedor(actual: Optional[str]) -> Optional[str]:
    opciones = [
        ("opencode", "Modelos gratis con OpenCode: en casa y en clase, sin clave"),
        ("centro", "Servidor de IA del centro: solo desde la red del instituto, con tu clave"),
        (None, "Ninguno por ahora: las acciones sin IA funcionan igual"),
    ]
    consola.print("\n[bold]¿Con qué modelo trabajan las acciones con IA?[/bold]")
    for i, (_, texto) in enumerate(opciones, start=1):
        consola.print(f"  {i}. {texto}")
    claves = [clave for clave, _ in opciones]
    # sin nada elegido, la 1 (si actual es None, index(None) daría «Ninguno»)
    defecto = claves.index(actual) if actual in ia.PROVEEDORES else 0
    return claves[_elegir_numero("Número", len(opciones), defecto)]


def _pedir_modelo(modelos: list[str], actual: Optional[str]) -> str:
    tabla = Table(box=box.SIMPLE, show_header=True, header_style="bold")
    tabla.add_column("#", justify="right")
    tabla.add_column("Modelo gratis")
    tabla.add_column("Qué hace con lo que le mandas")
    for i, modelo in enumerate(modelos, start=1):
        recomendado = " [green](recomendado)[/green]" if modelo in ia.RECOMENDADOS else ""
        tabla.add_row(str(i), escape(modelo) + recomendado, escape(configurar_ia_mod.nota(modelo)))
    consola.print(tabla)
    return modelos[_elegir_numero("Número del modelo", len(modelos), modelos.index(actual) if actual in modelos else 0)]


@comando(nombre="configurar-ia")
@controlar_errores
def configurar_ia(
    proveedor: Annotated[Optional[str], typer.Option("--proveedor", metavar="opencode|centro", help="Sin ella, te lo pregunta.")] = None,
    modelo: Annotated[Optional[str], typer.Option("--modelo", metavar="MODELO", help="Un modelo de OpenCode (opencode/...-free). Sin ella, te enseña los gratis de hoy.")] = None,
    por_defecto: Annotated[Optional[bool], typer.Option("--opencode-por-defecto/--no-opencode-por-defecto", help="Que OpenCode también use ese modelo por defecto. Sin ella, te lo pregunta.")] = None,
    probar: Annotated[bool, typer.Option("--probar/--no-probar", help="Hace una pregunta mínima al modelo antes de guardar.")] = True,
    si: Annotated[bool, typer.Option("--si", help="No pregunta nada: usa las opciones y lo que elegiste la última vez.")] = False,
) -> None:
    """Elige el modelo de IA: gratis con OpenCode o el del centro.

    Con OpenCode no hace falta clave y funciona en casa: te enseña los modelos gratis que hay hoy (los recomendados no guardan lo que les mandas), hace una pregunta mínima y lo guarda en ~/.config/mochila/ia.json. Si quieres, también lo pone como modelo por defecto de OpenCode (~/.config/opencode/opencode.json, con copia del anterior).

    mochila usa OpenCode con un agente propio sin herramientas: el modelo solo devuelve texto y no puede leer, cambiar ni ejecutar nada. Lo lanza el instalador. Para cambiar solo en una terminal: MOCHILA_IA=centro (o opencode).
    """
    try:
        actual = ia.leer_ajustes()
    except IANoDisponible:
        actual = {}
    if proveedor is None:
        proveedor = (actual.get("proveedor") or "opencode") if si else _pedir_proveedor(actual.get("proveedor"))
        if proveedor is None:
            consola.print("No cambio nada. Cuando quieras: [bold]mochila configurar-ia[/bold]")
            return
    proveedor = proveedor.strip().lower()
    if proveedor not in ia.PROVEEDORES:
        raise typer.BadParameter(f"usa {' o '.join(ia.PROVEEDORES)}", param_hint="--proveedor")

    if proveedor == "centro":
        ajustes = {"proveedor": "centro"}
        if not si and not (os.environ.get("CENTRO_IA_URL") and os.environ.get("CENTRO_IA_KEY")):
            for nombre, datos in ia.servidores_opencode().items():
                if preguntar(f"OpenCode ya tiene el servidor «{datos['titulo']}» ({datos['url']}). "
                             "¿Lo uso también en mochila? La clave se queda en OpenCode: no la copio",
                             si_por_defecto=True):
                    ajustes["opencode"] = nombre
                    break
        ruta = ia.guardar_ajustes(ajustes)
        consola.print(f"[green]✔ Guardado en {escape(str(ruta))}[/green]: las acciones con IA usarán el servidor del centro.")
        if "opencode" in ajustes:
            consola.print(f"La dirección y la clave las leo de {escape(str(configurar_ia_mod.ruta_opencode_global()))} "
                          "cada vez. Si defines CENTRO_IA_URL y CENTRO_IA_KEY, mandan ellas.")
            if not (os.environ.get("CENTRO_IA_CA") or os.environ.get("NODE_EXTRA_CA_CERTS")):
                consola.print("[yellow]Falta el certificado del centro:[/yellow] pon su ruta en CENTRO_IA_CA "
                              "(mira .env.example).")
        else:
            consola.print("Necesita CENTRO_IA_URL, CENTRO_IA_KEY y CENTRO_IA_CA (mira .env.example).")
        consola.print("Compruébalo desde la red del instituto con: [bold]mochila comprobar-ia[/bold]")
        return

    ejecutable = ia.ProveedorOpenCode().ejecutable()
    consola.print(f"OpenCode {escape(configurar_ia_mod.version(ejecutable))} en {escape(ejecutable)}")
    if modelo is None:
        modelos = configurar_ia_mod.modelos_gratis(ejecutable)
        if not modelos:
            raise ConfigError("OpenCode no ofrece ningún modelo gratis ahora mismo (¿tienes internet?). "
                              "Puedes elegir uno a mano con --modelo")
        anterior = actual.get("modelo") if actual.get("modelo") in modelos else modelos[0]
        modelo = anterior if si else _pedir_modelo(modelos, anterior)
    elif "/" not in modelo:
        raise typer.BadParameter("va con el proveedor delante: opencode/NOMBRE", param_hint="--modelo")

    if probar:
        consola.print(f"Pruebo {escape(modelo)} con una pregunta mínima...")
        try:
            r = ia.ProveedorOpenCode(modelo, ejecutable).completar(ia.PRUEBA_SISTEMA, ia.PRUEBA_MENSAJE, 5)
            consola.print(f"[green]✔ Responde «{escape(_una_linea(r.texto, 40))}» en {r.segundos:.1f} s[/green]")
        except IANoDisponible as e:
            consola.print(f"[yellow]No responde: {escape(str(e))}[/yellow]")
            if si or not preguntar("¿Lo guardo igualmente?"):
                raise typer.Exit(SALIDA_SIN_IA) from None
    ruta = ia.guardar_ajustes({"proveedor": "opencode", "modelo": modelo})
    consola.print(f"[green]✔ Guardado en {escape(str(ruta))}[/green]: las acciones con IA usarán {escape(modelo)}.")

    # El modelo por defecto de OpenCode (cuando lo abres tú), en su configuración global
    global_ = configurar_ia_mod.ruta_opencode_global()
    ahora = configurar_ia_mod.modelo_global(global_)
    if ahora == modelo:
        consola.print(f"[green]✔ OpenCode ya usa {escape(modelo)} por defecto[/green]")
        return
    if por_defecto is None:
        # con --si solo se pone si no tenías ninguno: el que tengas no se cambia sin preguntar
        por_defecto = ahora is None if si else preguntar(
            f"¿Quieres que OpenCode también use {modelo} por defecto? (ahora: {ahora or 'ninguno'})")
    if not por_defecto:
        consola.print(f"OpenCode sigue con {escape(ahora or 'el suyo')}. Dentro de OpenCode lo cambias con /models.")
        return
    try:
        copia = configurar_ia_mod.poner_modelo_global(global_, modelo)
    except ConfigError as e:
        consola.print(f"[yellow]{escape(str(e))}[/yellow]")
        return
    consola.print(f"[green]✔ OpenCode usará {escape(modelo)} por defecto[/green] ({escape(str(global_))})")
    if copia:
        consola.print(f"  La versión anterior está en {escape(str(copia))}. Cierra y abre OpenCode para que lo lea.")


# ---------- configurar: tu ciclo y tus asignaturas ----------
def _leer_si_vale(ruta: Path) -> dict:
    """El acciones.json que ya tienes (para proponer lo de la última vez); si está roto, como si no hubiera."""
    try:
        return config.leer_json(ruta) if ruta.is_file() else {}
    except ConfigError:
        return {}


def _elegir_plantilla(plantilla: Optional[Path], destino: Path) -> Path:
    """De dónde salen las acciones: --plantilla, el fichero que ya tienes o el acciones.json de esta carpeta."""
    if plantilla is not None:
        plantilla = plantilla.expanduser()
        if not plantilla.is_file():
            raise ConfigError(f"No encuentro la plantilla {plantilla}")
        return plantilla
    for candidato in (destino, Path.cwd() / config.NOMBRE_FICHERO):
        if candidato.is_file():
            return candidato
    raise ConfigError(
        f"No tengo acciones de partida. Descarga el ejemplo ({URL_EJEMPLO_ACCIONES}) "
        "y repite con --plantilla RUTA, o lanza mochila configurar desde la carpeta del repositorio."
    )


def _pedir_ciclo(defecto: Optional[str]) -> str:
    opciones = [*ciclos.CICLOS, ciclos.OTRO]
    consola.print("\n[bold]¿Qué estudias?[/bold]")
    for i, clave in enumerate(opciones, start=1):
        if clave == ciclos.OTRO:
            texto = "Otro ciclo (escribes tú las asignaturas)"
        else:
            texto = f"{ciclos.CICLOS[clave].nombre} — {ciclos.CICLOS[clave].titulo}"
        consola.print(f"  {i}. {escape(texto)}")
    numero_defecto = str(opciones.index(defecto) + 1) if defecto in opciones else None
    while True:
        respuesta = typer.prompt("Número o nombre", default=numero_defecto).strip()
        if respuesta.isdigit() and 1 <= int(respuesta) <= len(opciones):
            return opciones[int(respuesta) - 1]
        try:
            return ciclos.ciclo_valido(respuesta)
        except ValueError as e:
            consola.print(f"[red]{escape(str(e))}[/red]")


def _pedir_cursos(defecto: list[int]) -> list[int]:
    texto_defecto = ",".join(str(c) for c in defecto)
    while True:
        respuesta = typer.prompt("¿Qué curso? 1, 2 o 1,2 (los dos)", default=texto_defecto)
        partes = [p.strip().rstrip("º") for p in respuesta.split(",") if p.strip()]
        if partes and all(p in ("1", "2") for p in partes):
            return sorted({int(p) for p in partes})
        consola.print("[red]Escribe 1, 2 o 1,2[/red]")


def _nueva_asignatura(texto: str) -> tuple[str, list[str]]:
    """'fol=fol,contrato' -> ('fol', ['fol', 'contrato']). Sin «=», la palabra clave es el propio nombre."""
    nombre, _, palabras = texto.partition("=")
    carpeta = ciclos.a_nombre_de_carpeta(nombre)
    if not carpeta:
        raise TareasError(f"«{texto}» no sirve como nombre de asignatura (usa letras y números)")
    if carpeta.replace("-", "").isdigit():  # «3»: casi seguro que es el número de una de la lista
        raise TareasError(f"«{nombre.strip()}» es un número: escribe el NOMBRE de la asignatura nueva "
                          "(las de la lista que no quitas ya se quedan)")
    lista = [p.strip().lower() for p in palabras.split(",") if p.strip()] or [nombre.strip().lower()]
    return carpeta, lista


def _tabla_asignaturas(asignaturas: dict[str, list[str]]) -> None:
    tabla = Table(box=box.SIMPLE_HEAD, header_style="bold")
    tabla.add_column("#", justify="right")
    tabla.add_column("Carpeta", style="cyan")
    tabla.add_column("Asignatura")
    tabla.add_column("Palabras clave")
    for i, (nombre, palabras) in enumerate(asignaturas.items(), start=1):
        largo = ciclos.ASIGNATURAS[nombre].castellano if nombre in ciclos.ASIGNATURAS else "(tuya)"
        resumen = ", ".join(palabras[:4]) + (f" y {len(palabras) - 4} más" if len(palabras) > 4 else "")
        tabla.add_row(str(i), escape(nombre), escape(largo), escape(resumen))
    consola.print(tabla)


def _editar_asignaturas(asignaturas: dict[str, list[str]]) -> dict[str, list[str]]:
    """Pregunta qué quitar (por número) y qué añadir (por nombre). Enter = nada."""
    nombres = list(asignaturas)
    quitar = typer.prompt("Números de las que QUITAS, separados por comas; las demás se quedan (Enter: ninguna)",
                          default="", show_default=False)
    for parte in (p.strip() for p in quitar.split(",") if p.strip()):
        if parte.isdigit() and 1 <= int(parte) <= len(nombres):
            asignaturas.pop(nombres[int(parte) - 1], None)
        else:
            consola.print(f"[yellow]«{escape(parte)}» no es ningún número de la lista: no lo tengo en cuenta[/yellow]")
    if asignaturas:
        consola.print(f"Te quedas con: {escape(', '.join(asignaturas))}")
    while True:  # si escribe un número en vez de un nombre, se le explica y se repite la pregunta
        nuevas = typer.prompt("Asignaturas NUEVAS que añades: escribe su nombre, separadas por comas (Enter: ninguna)",
                              default="", show_default=False)
        try:
            lista = [(n, _nueva_asignatura(n)[0]) for n in (x.strip() for x in nuevas.split(",")) if n]
            break
        except TareasError as e:
            consola.print(f"[yellow]{escape(str(e))}[/yellow]")
    for nombre, carpeta in lista:
        palabras = typer.prompt(f"  Palabras clave de «{carpeta}» (separadas por comas)", default=nombre.lower())
        asignaturas[carpeta] = _nueva_asignatura(f"{nombre}={palabras}")[1]
    return asignaturas


@comando
@controlar_errores
def configurar(
    ctx: typer.Context,
    ciclo: Annotated[Optional[str], typer.Option("--ciclo", metavar="CICLO", help="smx, dam, daw, asir (o asix) u otro. Sin ella, te lo pregunta.")] = None,
    curso: Annotated[Optional[list[int]], typer.Option("--curso", metavar="N", help="1 o 2. Repítela para los dos: --curso 1 --curso 2.")] = None,
    quitar: Annotated[Optional[list[str]], typer.Option("--quitar", metavar="CARPETA", help="Quita esa asignatura de la lista del ciclo (se puede repetir).")] = None,
    nueva: Annotated[Optional[list[str]], typer.Option("--nueva", metavar="NOMBRE=PALABRAS", help='Añade una asignatura: --nueva "fol=fol,contrato,nomina" (se puede repetir).')] = None,
    plantilla: Annotated[Optional[Path], typer.Option("--plantilla", metavar="RUTA", help="acciones.json del que salen las acciones (por defecto: el que ya tienes).")] = None,
    crear_carpetas: Annotated[bool, typer.Option("--crear-carpetas", help="Crea en el almacén las carpetas de asignatura que falten, sin preguntar.")] = False,
    si: Annotated[bool, typer.Option("--si", help="No pregunta nada: usa las opciones y lo que elegiste la última vez.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Enseña cómo quedaría, sin guardar nada.")] = False,
) -> None:
    """Pregunta tu ciclo y curso y pone tus asignaturas en acciones.json.

    Como adduser en Linux: eliges ciclo (SMX, DAM, DAW, ASIR/ASIX u otro) y curso, y mochila ya sabe qué asignaturas tienes. Puedes quitar y añadir las que quieras. Con eso rellena las carpetas y palabras clave de «ordenar» y las categorías de «clasificar».

    Guarda en ~/.config/mochila/acciones.json (o en el de --config), con una copia del anterior. Si eliges las mismas asignaturas que ya tenías, esas acciones no cambian. Al acabar, ofrece crear las carpetas que falten en tu almacén.

    Lo lanza el instalador. Repítelo cuando cambies de curso: te propone lo de la última vez.
    """
    destino = (ctx.obj or config.sitios_de_busqueda()[-1]).expanduser()
    origen = _elegir_plantilla(plantilla, destino)
    base = config.leer_json(origen)
    actual = _leer_si_vale(destino)
    anterior = configurar_mod.perfil(actual) or configurar_mod.perfil(base) or {}
    consola.print(f"Acciones de partida: {escape(str(origen))}")

    # 1. Ciclo y curso
    if ciclo is not None:
        try:
            ciclo = ciclos.ciclo_valido(ciclo)
        except ValueError as e:
            raise typer.BadParameter(str(e), param_hint="--ciclo") from None
    elif si:
        if not anterior.get("ciclo"):
            raise typer.BadParameter("con --si hace falta --ciclo (no hay nada elegido de otra vez)", param_hint="--ciclo")
        ciclo = ciclos.ciclo_valido(anterior["ciclo"])
    else:
        ciclo = _pedir_ciclo(anterior.get("ciclo"))
    mismo_ciclo = anterior.get("ciclo") == ciclo
    if curso:
        if any(c not in (1, 2) for c in curso):
            raise typer.BadParameter("el curso es 1 o 2", param_hint="--curso")
        cursos = sorted(set(curso))
    elif ciclo == ciclos.OTRO:
        cursos = [1]
    elif si:
        cursos = anterior.get("cursos", [1]) if mismo_ciclo else [1]
    else:
        cursos = _pedir_cursos(anterior.get("cursos", [1]) if mismo_ciclo else [1])

    # 2. Asignaturas: las de la última vez si repites ciclo y curso; si no, las del ciclo
    if mismo_ciclo and anterior.get("cursos") == cursos and configurar_mod.asignaturas_actuales(actual):
        guardadas = configurar_mod.asignaturas_actuales(actual)
        asignaturas = configurar_mod.palabras_al_dia(guardadas)  # lo que haya aprendido ciclos.py desde entonces
        nuevas = sum(len(asignaturas[a]) - len(guardadas[a]) for a in asignaturas)
        consola.print(f"\nTus asignaturas de la última vez ({escape(ciclos.etiqueta(ciclo, cursos))})"
                      + (f", con {nuevas} palabras clave nuevas del vocabulario:" if nuevas else ":"))
    else:
        asignaturas = ciclos.asignaturas_de(ciclo, cursos)
        if asignaturas:
            consola.print(f"\nAsignaturas de {escape(ciclos.etiqueta(ciclo, cursos))}:")
    for nombre in quitar or []:
        if asignaturas.pop(nombre, None) is None:
            raise typer.BadParameter(f"«{nombre}» no está en la lista: {', '.join(asignaturas)}", param_hint="--quitar")
    for texto in nueva or []:
        carpeta, palabras = _nueva_asignatura(texto)
        asignaturas[carpeta] = palabras
    if asignaturas:
        _tabla_asignaturas(asignaturas)
    if not si and (not asignaturas or preguntar("¿Quieres quitar o añadir alguna?")):
        asignaturas = _editar_asignaturas(asignaturas)
        _tabla_asignaturas(asignaturas)
    if not asignaturas:
        raise ConfigError("Sin asignaturas no hay nada que configurar (añádelas con --nueva NOMBRE=PALABRAS)")

    # 3. Aplicar, validar y guardar
    datos = configurar_mod.aplicar(base, ciclo, cursos, asignaturas)
    config.validar_datos(datos, destino.name)
    if simular:
        consola.print(f"[cyan](simulado) Quedaría bien: {len(datos['acciones'])} acciones válidas. "
                      f"No he guardado nada en {escape(str(destino))}[/cyan]")
        return
    if not si:
        confirmar(f"¿Lo guardo en {destino}?", si_por_defecto=True)  # guarda copia de la anterior
    copia = configurar_mod.guardar(datos, destino)
    consola.print(f"[green]✔ Guardado en {escape(str(destino))}[/green]: {len(asignaturas)} asignaturas, "
                  f"{len(datos['acciones'])} acciones válidas")
    if copia:
        consola.print(f"  La versión anterior está en {escape(str(copia))}")
    if ctx.obj is None and (Path.cwd() / config.NOMBRE_FICHERO).is_file() and Path.cwd() / config.NOMBRE_FICHERO != destino:
        consola.print("[yellow]Ojo: en esta carpeta hay otro acciones.json y aquí mochila usa ese. "
                      "Fuera de esta carpeta, mochila usa el que acabo de guardar.[/yellow]")

    # 4. Carpetas en el almacén
    try:
        almacen = _abrir_almacen(ctx, None)
    except ConfigError:
        almacen = None
    base_asignaturas = almacen.ruta / almacen.carpeta_asignaturas if almacen else None
    if base_asignaturas is None or not almacen.ruta.is_dir():
        if almacen is None or almacen.ruta.exists() or si:
            consola.print("Aún no tienes tu almacén de apuntes en este equipo. Prepáralo con: [bold]mochila crear-almacen[/bold]")
        elif preguntar("\nAún no tienes tu almacén de apuntes en este equipo. ¿Te lo preparo ahora?",
                       si_por_defecto=True):
            try:
                _crear_almacen(ctx, list(asignaturas), ciclo)
            except TareasError as e:  # lo de acciones.json ya está guardado: eso no se pierde
                consola.print(f"[yellow]{escape(str(e))}[/yellow]")
        else:
            consola.print("Cuando quieras: [bold]mochila crear-almacen[/bold]")
        return
    faltan = configurar_mod.carpetas_que_faltan(base_asignaturas, list(asignaturas))
    if not faltan:
        consola.print(f"[green]✔ Tu almacén ya tiene todas las carpetas[/green] ({escape(str(base_asignaturas))})")
    elif crear_carpetas or (not si and preguntar(f"¿Creo en tu almacén las carpetas que faltan ({', '.join(faltan)})?",
                                                 si_por_defecto=True)):  # carpetas vacías: sin riesgo
        configurar_mod.crear_carpetas(base_asignaturas, faltan)
        consola.print(f"[green]✔ Creadas {len(faltan)} carpetas en {escape(str(base_asignaturas))}[/green]. "
                      "Súbelas con: mochila sync")
    else:
        consola.print(f"[yellow]Faltan en tu almacén: {escape(', '.join(faltan))}.[/yellow] "
                      "«ordenar» no mete ficheros en asignaturas sin carpeta (créalas con --crear-carpetas).")


def _pedir_usuario_github() -> str | None:
    """El usuario de GitHub (acepta también github.com/usuario). None si pulsa Enter."""
    consola.print("¿No tienes cuenta? Créala gratis en https://github.com/signup y vuelve aquí.")
    while True:
        texto = typer.prompt("Tu usuario de GitHub, lo que va detrás de github.com/ (Enter para saltar)",
                             default="", show_default=False)
        if not texto.strip():
            return None
        try:
            return almacen_nuevo.limpiar_usuario(texto)
        except ValueError as e:
            consola.print(f"[yellow]{escape(str(e))}[/yellow]")


def _pedir_que_lo_cree(repo: str) -> None:
    """Abre github.com/new con el nombre y «privado» ya puestos, y espera a que pulse el botón."""
    url = almacen_nuevo.url_crear(repo)
    consola.print("\n[bold]Créalo en GitHub[/bold] (solo se hace una vez):")
    consola.print("  1. Si te lo pide, inicia sesión.")
    consola.print(f"  2. Comprueba que el nombre es [bold]{repo}[/bold] y que está marcado [bold]Private[/bold] "
                  "(ya lo he rellenado yo).")
    consola.print("  3. Pulsa el botón verde [bold]Create repository[/bold]. No hace falta marcar nada más.")
    if almacen_nuevo.abrir_navegador(url):
        consola.print("Te lo he abierto en el navegador. Si no lo ves, abre esta dirección:")
    else:
        consola.print("Abre esta dirección en el navegador (en muchas terminales, Ctrl+clic):")
    consola.print(escape(url), soft_wrap=True)
    typer.prompt("Cuando lo hayas creado, pulsa Enter", default="", show_default=False)


def _avisar_credenciales() -> None:
    if sys.platform == "win32":
        consola.print("Si se abre el navegador, inicia sesión en GitHub: así git puede usar tu repo privado.")
    else:
        consola.print("Si git te pide [bold]Password[/bold], pega un token de GitHub, no tu contraseña (al pegarlo "
                      "no se ve: es normal). Créalo en https://github.com/settings/tokens con permiso «repo».")


def _subir_a_github(almacen: sincronizar.Almacen, repo: str) -> None:
    """Un almacén que estaba solo en este equipo pasa a GitHub (issue #53). Con Enter, sigue como está."""
    consola.print(f"\nTu almacén está [bold]solo en este equipo[/bold]. Para tenerlo también en clase, en casa y en "
                  f"el USB, súbelo a un repo [bold]privado[/bold] de GitHub, [bold]{repo}[/bold].")
    usuario = _pedir_usuario_github()
    if usuario is None:
        consola.print("Sigue solo en este equipo. Para subirlo cuando quieras: [bold]mochila crear-almacen[/bold]")
        return
    if not preguntar(f"¿Ya tienes el repo {repo} en tu GitHub? (tiene que estar vacío)"):
        _pedir_que_lo_cree(repo)
    _avisar_credenciales()
    almacen_nuevo.conectar(almacen.ruta, almacen_nuevo.url_repo(usuario, repo), repo)
    consola.print("[green]✔ Subido a GitHub. A partir de ahora: mochila sync[/green]")
    # Lo que ordenaste sin GitHub aún no está en ningún commit: que pase por sync (claves, tamaño, privadas)
    if almacen_nuevo.hay_cambios(almacen.ruta):
        if preguntar("Tienes apuntes que aún no están en GitHub. ¿Hago ahora mochila sync para subirlos?"):
            _pintar_sync(almacen.sincronizar(None, "apuntes de antes de tener GitHub"))
        else:
            consola.print("Vale. Cuando quieras subirlos: [bold]mochila sync[/bold]")


def _tiene_algo(ruta: Path) -> bool:
    """¿Hay algo en esa ruta que no sea una carpeta vacía? Si no se puede mirar, mejor no tocarla."""
    try:
        return ruta.is_file() or (ruta.is_dir() and any(ruta.iterdir()))
    except OSError:
        return True


def _crear_almacen(ctx: typer.Context, asignaturas: list[str], ciclo: str | None) -> bool:
    """Lo de mochila crear-almacen (mochila configurar también lo ofrece). Devuelve si hay almacén al acabar."""
    almacen = _abrir_almacen(ctx, None)
    repo = almacen_nuevo.nombre(ciclo)
    ya_estaba = (almacen.ruta / ".git").exists()
    if ya_estaba:
        consola.print(f"[green]✔ Ya tienes tu almacén en {escape(str(almacen.ruta))}[/green]")
    elif _tiene_algo(almacen.ruta):
        # Una carpeta VACÍA (de un intento que falló) sí se usa: clonar o crearlo ahí no pisa nada
        consola.print(f"[yellow]{escape(str(almacen.ruta))} existe pero no es un repositorio git: no lo toco.[/yellow]")
        return False
    else:
        consola.print(f"\nTu almacén es un repo [bold]privado[/bold] de GitHub, [bold]{repo}[/bold], con una carpeta "
                      f"por asignatura. Irá en {escape(str(almacen.ruta))} y, con mochila sync, lo tendrás igual "
                      "en clase, en casa y en el USB.")
        usuario = _pedir_usuario_github()
        if usuario is None:
            # Issue #53: sin GitHub no había almacén, y sin almacén no se podía ni ordenar
            if not preguntar("¿Lo creo solo en este equipo? Podrás ordenar tus apuntes ya y subirlo a GitHub "
                             "cuando quieras (con mochila crear-almacen)", si_por_defecto=True):
                consola.print("Saltado. Cuando quieras: [bold]mochila crear-almacen[/bold]")
                return False
            almacen_nuevo.crear_local(almacen.ruta)
            consola.print(f"[green]✔ Tu almacén está en {escape(str(almacen.ruta))}[/green] (solo en este equipo)")
        else:
            if not preguntar(f"¿Ya tienes el repo {repo} en tu GitHub?"):
                _pedir_que_lo_cree(repo)
            _avisar_credenciales()
            if not almacen_nuevo.clonar(almacen_nuevo.url_repo(usuario, repo), almacen.ruta):
                raise GitError(
                    f"No he podido bajar {repo}. Si pone «Repository not found»: revisa el usuario, que el repo se "
                    f"llame {repo} y que ya lo hayas creado (GitHub esconde así los repos privados). Si pone «Invalid "
                    "username or token»: en Password va el token, no la contraseña. Si aún no tienes GitHub, pulsa "
                    "Enter cuando te pida el usuario y lo creo solo en este equipo. Para repetirlo: mochila crear-almacen"
                )
            consola.print(f"[green]✔ Tu almacén está en {escape(str(almacen.ruta))}[/green]")

    local = almacen_nuevo.solo_en_este_equipo(almacen.ruta)
    base = almacen.ruta / almacen.carpeta_asignaturas
    faltan = configurar_mod.carpetas_que_faltan(base, asignaturas)
    if faltan:
        configurar_mod.crear_carpetas(base, faltan)
        consola.print(f"[green]✔ Creadas {len(faltan)} carpetas de asignatura[/green] en {escape(str(base))}")
    if faltan and almacen_nuevo.esta_vacio(almacen.ruta):
        if local:
            almacen_nuevo.guardar_carpetas(almacen.ruta)
            consola.print("[green]✔ Guardadas en tu equipo. Ya puedes ordenar:[/green] mochila ejecutar ordenar . --simular")
        else:
            consola.print("Es un almacén nuevo: subo las carpetas a GitHub (solo esta vez; después, mochila sync).")
            almacen_nuevo.primera_subida(almacen.ruta)
            consola.print("[green]✔ Subido. A partir de ahora: mochila ejecutar ordenar y mochila sync[/green]")
    elif faltan and not local:
        consola.print("Súbelas con: [bold]mochila sync[/bold]")
    elif faltan:
        consola.print("Están en tu equipo. Cuando tu almacén esté en GitHub, súbelas con: [bold]mochila sync[/bold]")
    if local and ya_estaba:  # lo creó otra vez «solo en este equipo»: ahora se ofrece subirlo
        _subir_a_github(almacen, repo)
    return True


def _almacen_de_tu_ciclo(datos: dict, ciclo: str, fichero: Path) -> None:
    """Si acciones.json se quedó con el almacén de otro ciclo, lo pone en el tuyo.

    13-nov, PC1411: en el instalador dije «n» a rehacer acciones.json (ciclo DAW, pero la ruta seguía en
    ~/DAM-almacen) y crear-almacen iba a clonar DAW-almacen en ~/DAM-almacen. Con MOCHILA_ALMACEN, o si en
    esa ruta ya hay un repo, no se toca nada: es tu almacén de verdad.
    """
    almacen = datos.get("almacen")
    if config.entorno("ALMACEN") or not (isinstance(almacen, dict) and isinstance(almacen.get("ruta"), str)):
        return
    nueva = almacen_nuevo.ruta_para(almacen["ruta"], ciclo)
    if nueva == almacen["ruta"] or (Path(almacen["ruta"]).expanduser() / ".git").exists():
        return
    consola.print(f"Tu ciclo es {escape(ciclo.upper())}: el almacén pasa de {escape(almacen['ruta'])} a "
                  f"[bold]{escape(nueva)}[/bold] (en {escape(str(fichero))}).")
    almacen["ruta"] = nueva
    configurar_mod.guardar(datos, fichero)


@comando(nombre="crear-almacen")
@controlar_errores
def crear_almacen_cmd(ctx: typer.Context) -> None:
    """Baja tu almacén de GitHub o te ayuda a crearlo.

    El almacén es un repo privado tuyo con una carpeta por asignatura, y se llama como tu ciclo (DAM-almacen, ASIR-almacen...). Si aún no lo tienes, abre GitHub con el nombre y «privado» ya puestos: solo pulsas «Create repository». Después lo clona, crea las carpetas de tus asignaturas (las de mochila configurar) y, si es nuevo, las sube.

    ¿Aún sin GitHub? Pulsa Enter en el usuario y lo crea solo en este equipo: ya puedes ordenar. Cuando tengas cuenta, repite mochila crear-almacen y lo sube a tu repo (vacío).

    mochila nunca ve tu contraseña ni tu token: los pide git. Si ya lo tienes, solo crea las carpetas que falten. Lo lanza el instalador.
    """
    fichero = config.buscar(ctx.obj)
    datos = config.leer_json(fichero)
    perfil = configurar_mod.perfil(datos) or {}
    asignaturas = list(configurar_mod.asignaturas_actuales(datos))
    if not perfil.get("ciclo"):
        consola.print("[yellow]Aún no has elegido tu ciclo: el almacén se llamará APUNTES-almacen. "
                      "Para que lleve el de tu ciclo, antes: mochila configurar[/yellow]")
    else:
        _almacen_de_tu_ciclo(datos, perfil["ciclo"], fichero)
    if not _crear_almacen(ctx, asignaturas, perfil.get("ciclo")):
        raise typer.Exit(SALIDA_FALLO)


# ---------- almacén de apuntes (git) ----------
OpcionAlmacen = Annotated[
    Optional[Path],
    typer.Option(
        "--almacen",
        metavar="RUTA",
        help="Carpeta del almacén. Si no la pones: variable MOCHILA_ALMACEN o «almacen» de acciones.json.",
    ),
]


def _abrir_almacen(ctx: typer.Context, opcion: Optional[Path]) -> sincronizar.Almacen:
    ruta, carpeta = opcion, "asignaturas"
    if ruta is None and config.entorno("ALMACEN"):
        ruta = Path(config.entorno("ALMACEN"))
    if ruta is None:
        try:
            fichero = config.buscar(ctx.obj)
        except ConfigError:
            if ctx.obj is not None:  # el usuario pidió un --config concreto y no existe
                raise
            fichero = None
        datos = config.almacen(fichero) if fichero else None
        if datos:
            ruta, carpeta = Path(datos["ruta"]), datos.get("asignaturas", "asignaturas")
    if ruta is None:
        raise ConfigError(
            "No sé dónde está tu almacén. Añade «almacen»: {\"ruta\": \"~/DAM-almacen\"} a "
            "acciones.json, usa --almacen RUTA o define la variable MOCHILA_ALMACEN."
        )
    return sincronizar.Almacen(ruta, carpeta)


def _lista(titulo: str, color: str, cambios: list[sincronizar.Cambio], limite: int = 15) -> None:
    if not cambios:
        return
    consola.print(f"\n[bold {color}]{titulo} ({len(cambios)})[/bold {color}]")
    for c in cambios[:limite]:
        # soft_wrap: una ruta larga con espacios («1 Evaluacion/...») no se parte en dos líneas
        # que parecen dos ficheros (13-nov, PC1412); si no cabe, la terminal la sigue debajo
        consola.print(f"  [{color}]{c.estado:<10}[/{color}] {escape(c.ruta)}", soft_wrap=True)
    if len(cambios) > limite:
        consola.print(f"  ... y {len(cambios) - limite} más")


@comando
@controlar_errores
def status(
    ctx: typer.Context,
    asignatura: Annotated[Optional[str], typer.Argument(metavar="ASIGNATURA", help="Solo mira esa asignatura (carpeta dentro de asignaturas/).", autocompletion=completar_asignaturas)] = None,
    almacen: OpcionAlmacen = None,
) -> None:
    """Muestra qué has cambiado y qué hay nuevo en GitHub.

    No modifica nada. Lista los archivos modificados, nuevos y borrados en local, los commits sin subir y los archivos que hay por descargar.

    Si tienes cambios sin subir Y hay cambios nuevos en GitHub, te avisa del peligro. Sin internet funciona igual, con lo último que sabe de GitHub.

    Con ASIGNATURA solo mira asignaturas/ASIGNATURA.
    """
    alm = _abrir_almacen(ctx, almacen)
    s = alm.analizar(asignatura, tolerante=True)
    alcance = f"asignatura «{asignatura}»" if asignatura else "todo el almacén"
    consola.print(f"[bold]Almacén:[/bold] {escape(str(alm.ruta))}  ({escape(s.rama)} ↔ {escape(s.remota)}) · {alcance}")
    if s.sin_conexion:
        consola.print(f"[yellow]⚠ {escape(s.sin_conexion)} Muestro lo último que sé de GitHub.[/yellow]")
    _lista("Archivos modificados (locales, no subidos)", "yellow", [c for c in s.locales if c.estado == "modificado"])
    _lista("Archivos nuevos (locales, sin rastrear)", "green", [c for c in s.locales if c.estado == "nuevo"])
    _lista("Archivos borrados en local", "red", [c for c in s.locales if c.estado == "borrado"])
    if s.adelantados:
        consola.print(f"\n[bold yellow]Commits sin subir: {s.adelantados}[/bold yellow]")
    _lista("Archivos por descargar (cambios en GitHub que no tienes)", "cyan", s.remotos)
    if not s.hay_local and not s.hay_remoto:
        consola.print("\n[green]✔ Todo está actualizado.[/green]")
    if s.hay_local and s.hay_remoto:
        consola.print(
            "\n[bold red]⚠️ Peligro: Tienes archivos sin subir y hay archivos nuevos en GitHub. "
            "Haz un commit o guarda una copia antes de sincronizar.[/bold red]"
        )


@comando
@controlar_errores
def sync(
    ctx: typer.Context,
    asignatura: Annotated[Optional[str], typer.Argument(metavar="ASIGNATURA", help="Solo esa asignatura (carpeta dentro de asignaturas/). Sin ella, todo el almacén.", autocompletion=completar_asignaturas)] = None,
    mensaje: Annotated[Optional[str], typer.Argument(metavar="MENSAJE", help="Mensaje del commit (con ASIGNATURA). Para el resto usa -m.")] = None,
    mensaje_opcion: Annotated[Optional[str], typer.Option("-m", "--mensaje", metavar="TEXTO", help="Mensaje del commit; sirve con o sin ASIGNATURA.")] = None,
    integrar: Annotated[bool, typer.Option("--integrar", help="Si hay cambios en los dos lados: guarda lo tuyo, hace pull --rebase y sube.")] = False,
    simular: Annotated[bool, typer.Option("--simular", help="Enseña qué haría sin tocar nada")] = False,
    almacen: OpcionAlmacen = None,
) -> None:
    """Sincroniza el almacén con GitHub sin pisar nada ante la duda.

    Hace primero un fetch y decide según lo que encuentre:

    • Nada nuevo en ningún lado: «Todo está actualizado».

    • Solo cambios en GitHub: los descarga (pull).

    • Solo cambios tuyos: add, commit con el mensaje «\\[asignatura]: texto» y push.

    • Cambios en los DOS lados: se para, enseña el diff y sale con 1. Con --integrar guarda lo tuyo y hace pull --rebase; si hay conflicto real lo deshace sin perder nada.

    Con ASIGNATURA solo se suben los cambios de asignaturas/ASIGNATURA. Para todo el almacén con tu mensaje usa -m (en PowerShell el texto vacío "" desaparece, no lo uses).

    Se niega a subir .env, claves (.pem, .key...) y ficheros de más de 95 MB.
    """
    informe = _abrir_almacen(ctx, almacen).sincronizar(asignatura, mensaje_opcion or mensaje, integrar, simular)
    _pintar_sync(informe)
    if informe.estado == "pendiente":
        raise typer.Exit(SALIDA_FALLO)


def _pintar_sync(informe: sincronizar.InformeSync) -> None:
    """Lo que cuenta mochila sync (también lo usa ordenar cuando sincroniza al acabar)."""
    for linea in informe.mensajes:
        color = "yellow" if informe.estado == "pendiente" else "green"
        consola.print(f"[{color}]{escape(linea)}[/{color}]")
    if informe.detalle:
        consola.print(f"\n{escape(informe.detalle)}")


# ---------- seguridad ----------
@comando
@controlar_errores
def scan_secrets(
    ruta: Annotated[Path, typer.Argument(metavar="RUTA", help="Carpeta a revisar (por defecto, la actual).")] = Path("."),
    staged: Annotated[bool, typer.Option("--staged", help="Solo lo preparado para el próximo commit (git add).")] = False,
    historial: Annotated[bool, typer.Option("--historial", help="Todo el historial de git, commit a commit.")] = False,
    alta: Annotated[bool, typer.Option("--alta", help="Solo hallazgos seguros (menos falsos avisos).")] = False,
) -> None:
    """Busca claves, tokens y contraseñas expuestas antes de hacer push.

    Revisa lo que se subiría a git (los ficheros ignorados no cuentan) y detecta MongoDB, GitHub, Gemini o Google, Resend, AWS, Slack, claves sk-, claves privadas, ficheros .env sin ignorar y asignaciones sospechosas como password = ...

    Nunca imprime un secreto entero: solo las primeras letras y la longitud. Sale con 0 si está limpio y con 1 si encuentra algo. Para saltarte un falso aviso añade mochila:ignore en esa línea.

    Si una clave ya llegó a GitHub, bórrala Y cámbiala (revócala en el servicio): seguirá en el historial.
    """
    if staged and historial:
        raise typer.BadParameter("usa --staged o --historial, no los dos a la vez")
    ruta = ruta.expanduser()
    if not ruta.is_dir():
        raise TareasError(f"«{ruta}» no existe o no es una carpeta.")
    revisados = omitidos = None
    if staged:
        alcance, hallazgos = "lo preparado para commit", escanear.escanear_staged(ruta, alta)
    elif historial:
        alcance, hallazgos = "todo el historial de git", escanear.escanear_historial(ruta, alta)
    else:
        hallazgos, revisados, omitidos = escanear.escanear_arbol(ruta, alta)
        alcance = f"{revisados} ficheros ({omitidos} omitidos: binarios o muy grandes)"
    if not hallazgos:
        consola.print(f"[green]✔ Sin claves a la vista[/green] en {alcance}.")
        return
    pintar_hallazgos(hallazgos, f"Posibles secretos en {alcance}")
    consola.print(f"[red]✘ {len(hallazgos)} hallazgo(s).[/red] Quítalos, y si ya se subieron, cámbialos en el servicio.")
    raise typer.Exit(SALIDA_FALLO)


def pintar_hallazgos(hallazgos: list[escanear.Hallazgo], titulo: str) -> None:
    """Tabla de scan-secrets (también la usa entregar). La muestra ya viene enmascarada."""
    tabla = Table(title=titulo)
    tabla.add_column("Dónde", overflow="fold")
    tabla.add_column("Línea", justify="right")
    tabla.add_column("Qué parece", overflow="fold")
    tabla.add_column("Muestra")
    tabla.add_column("Confianza")
    for h in hallazgos:
        color = "red" if h.confianza == "alta" else "yellow"
        tabla.add_row(escape(h.donde), str(h.linea or "—"), escape(h.tipo), escape(h.muestra),
                      f"[{color}]{h.confianza}[/{color}]")
    consola.print(tabla)


@comando
@controlar_errores
def instalar_hook(
    ruta: Annotated[Path, typer.Argument(metavar="REPO", help="Repositorio donde instalarlo (por defecto, el actual).")] = Path("."),
    quitar: Annotated[bool, typer.Option("--quitar", help="Desinstala el hook (solo si es de mochila).")] = False,
    forzar: Annotated[bool, typer.Option("--forzar", help="Reemplaza un hook pre-commit que no sea de mochila.")] = False,
    revisor: Annotated[bool, typer.Option("--revisor", help="Además, el agente revisor de OpenCode mira cada commit que lleve código (necesita scripts/revisar.sh).")] = False,
) -> None:
    """Revisa claves en cada git commit, sin acordarte.

    Instala un hook pre-commit que ejecuta «mochila scan-secrets --staged» justo antes de cada commit y lo cancela si encuentra algo. Se instala una vez por repositorio.

    Con --revisor, si el commit lleva código (.py, .sh, .json, .toml, .opencode/...), también lo pasa por el agente revisor (bash scripts/revisar.sh): «VEREDICTO: CAMBIAR» cancela el commit; si no se puede revisar (sin red o sin opencode), avisa y deja seguir. Para saltar solo el revisor una vez, pon la variable MOCHILA_SIN_REVISOR=1.

    No pisa un hook que no sea de mochila (salvo --forzar). Si «mochila» no está en el PATH, avisa pero no bloquea. Para saltarlo todo una vez: git commit --no-verify.
    """
    ruta = ruta.expanduser()
    mensaje = hook.quitar(ruta) if quitar else hook.instalar(ruta, forzar, revisor)
    consola.print(f"[green]✔ {escape(mensaje)}[/green]")


@comando
@controlar_errores
def doctor(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Proyecto que quieres revisar (por defecto, la carpeta actual).")] = Path("."),
) -> None:
    """Revisa que un proyecto esté sano antes de subirlo o entregarlo.

    Básicas (si falla alguna, sale con 1): repositorio git, .gitignore, .env ignorado y sin subir, .env.example con las mismas variables que tu .env, README y sin secretos a la vista.

    Recomendadas (solo avisan): tests, dependencias declaradas (pyproject.toml, requirements.txt o package.json), CI con GitHub Actions y ficheros de más de 50 MB.

    No cambia nada. Del .env solo lee los NOMBRES de las variables, nunca los valores.
    """
    raiz = carpeta.expanduser()
    if doctor_mod.es_carpeta_personal(raiz):
        consola.print("[yellow]⚠ Estás en tu carpeta personal, no en un proyecto.[/yellow] mochila doctor revisa "
                      "un proyecto: entra en su carpeta (cd) o dime cuál.")
        for repo in doctor_mod.proyectos_visibles(raiz.resolve()):
            consola.print(f'  mochila doctor "{escape(str(raiz.resolve() / repo))}"', soft_wrap=True)  # entera, para copiarla
        raise typer.Exit(SALIDA_FALLO)
    informe = doctor_mod.revisar(carpeta)
    tabla = Table(title=f"Revisión de {escape(str(informe.carpeta))}")
    tabla.add_column("Comprobación", overflow="fold")
    tabla.add_column("Estado", no_wrap=True)
    tabla.add_column("Detalle", overflow="fold")
    estados = {"ok": "[green]✔ ok[/green]", "falta": "[red]✘ falta[/red]",
               "aviso": "[yellow]⚠ aviso[/yellow]", "no aplica": "[dim]— no aplica[/dim]"}
    for c in informe.comprobaciones:
        nombre = c.nombre + ("" if c.basica else " (recomendada)")
        tabla.add_row(escape(nombre), estados[c.estado], escape(c.detalle))
    consola.print(tabla)
    consola.print(f"{informe.correctas} de {len(informe.aplicables)} comprobaciones bien.")
    for repo in informe.repos_dentro:
        consola.print(f'[yellow]⚠ Parece la carpeta de fuera. Revisa el proyecto:[/yellow]  '
                      f'mochila doctor "{escape(str(informe.carpeta / repo))}"', soft_wrap=True)
    if informe.fallan_basicas:
        consola.print(f"[red]✘ Falla lo básico: {escape(', '.join(informe.fallan_basicas))}[/red]")
        raise typer.Exit(SALIDA_FALLO)
    consola.print("[green]✔ Lo básico está bien.[/green]")


COLORES_ETIQUETA = {"Verificado": "green", "Hipótesis": "magenta", "Pendiente": "yellow"}
COLORES_ESTADO = {"Pendiente": "yellow", "En curso": "cyan", "Verificado": "green", "Descartado": "dim",
                  "sin estado": "white"}


def _pintar_etiquetas(informe: pendientes_mod.Informe) -> None:
    """Tabla con las etiquetas de cada fichero y una fila de total."""
    tabla = Table(title="Etiquetas por fichero")
    tabla.add_column("Fichero", overflow="fold")
    for tipo in pendientes_mod.TIPOS:
        tabla.add_column(f"[{COLORES_ETIQUETA[tipo]}]{tipo}[/]", justify="right")
    tabla.add_column("Verificado sin fecha", justify="right")
    for fichero in dict.fromkeys(e.fichero for e in informe.etiquetas):  # en orden, sin repetir
        c = informe.cuenta(fichero)
        tabla.add_row(escape(fichero), *(str(c[t] or "") for t in pendientes_mod.TIPOS), str(c["sin fecha"] or ""))
    total = informe.cuenta()
    tabla.add_row("[bold]Total[/bold]", *(f"[bold]{total[t]}[/bold]" for t in pendientes_mod.TIPOS),
                  f"[bold]{total['sin fecha']}[/bold]")
    consola.print(tabla)


def _pintar_lista_etiquetas(titulo: str, etiquetas: list[pendientes_mod.Etiqueta]) -> None:
    if not etiquetas:
        return
    tabla = Table(title=f"{titulo} ({len(etiquetas)})")
    tabla.add_column("Dónde", overflow="fold", no_wrap=True)
    tabla.add_column("Tipo")
    tabla.add_column("Texto", overflow="fold")
    for e in etiquetas:
        color = COLORES_ETIQUETA[e.tipo]
        tabla.add_row(escape(f"{e.fichero}:{e.linea}"), f"[{color}]{e.tipo}[/{color}]", escape(e.texto))
    consola.print(tabla)


def _pintar_registro(filas: list[pendientes_mod.FilaRegistro], quien: Optional[str], resumen: bool) -> None:
    for fichero in dict.fromkeys(f.fichero for f in filas):
        del_fichero = [f for f in filas if f.fichero == fichero]
        estados = {}
        for f in del_fichero:
            estados[f.estado] = estados.get(f.estado, 0) + 1
        texto_estados = " · ".join(f"[{COLORES_ESTADO[e]}]{e} {n}[/]" for e, n in estados.items())
        consola.print(f"\n[bold]Registro {escape(fichero)}:[/bold] {len(del_fichero)} filas · {texto_estados}")

        abiertas = [f for f in del_fichero if f.abierta]
        if abiertas:
            reparto = " · ".join(f"{escape(p)} {n}" for p, n in pendientes_mod.reparto(abiertas).items())
            consola.print(f"Abiertas por persona (una fila compartida cuenta para cada uno): {reparto}")
        if quien:
            abiertas = [f for f in abiertas if pendientes_mod.es_de(f, quien)]
        if resumen or not abiertas:
            if quien and not abiertas:
                consola.print(f"[green]✔ A «{escape(quien)}» no le queda nada abierto.[/green]")
            continue
        titulo = f"Abiertas de {quien} (y de «Todos»)" if quien else "Abiertas (Pendiente o En curso)"
        tabla = Table(title=f"{escape(titulo)}: {len(abiertas)}")
        tabla.add_column("#", justify="right")
        tabla.add_column("Dato", overflow="fold")
        tabla.add_column("Responsable", overflow="fold")
        tabla.add_column("Estado", no_wrap=True)
        for f in abiertas:
            color = COLORES_ESTADO[f.estado]
            tabla.add_row(escape(f.numero), escape(f.dato), escape(f.responsable), f"[{color}]{f.estado}[/{color}]")
        consola.print(tabla)


@comando
@controlar_errores
def pendientes(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Proyecto cuya documentación quieres revisar (por defecto, la carpeta actual).")] = Path("."),
    quien: Annotated[Optional[str], typer.Option("--quien", metavar="NOMBRE", help="Solo las filas del registro de esa persona (y las de «Todos»).")] = None,
    resumen: Annotated[bool, typer.Option("--resumen", help="Solo los números, sin las listas.")] = False,
) -> None:
    """Cuenta lo verificado y lo pendiente en la documentación de un proyecto.

    Busca en los .md las etiquetas \\[Verificado], \\[Hipótesis] y \\[Pendiente] (también con texto detrás: \\[Verificado, entrevista 4, 29/10/2026]) y las cuenta por fichero. Un \\[Verificado] sin fecha en su línea sale aparte: le falta la fuente.

    Si hay un pendientes.md con una tabla de columnas #, Dato, Responsable y Estado, resume el registro y lista lo abierto (Pendiente o En curso).

    No cuenta las líneas de leyenda, los enlaces \\[Pendiente](x.md), docs/historico/ ni las líneas con mochila:ignore. No cambia nada.
    """
    informe = pendientes_mod.revisar(carpeta)
    consola.print(f"[bold]Documentación de[/bold] {escape(str(informe.carpeta))}: {len(informe.ficheros)} ficheros .md")
    if not informe.etiquetas and not informe.registro:
        consola.print("No hay etiquetas \\[Verificado], \\[Hipótesis] ni \\[Pendiente], ni registro de pendientes.")
        return
    if informe.etiquetas:
        _pintar_etiquetas(informe)
    if not resumen and not quien:  # con --quien, lo que importa es el registro
        sin_verificar = [e for e in informe.etiquetas if e.tipo != "Verificado"]
        sin_fecha = [e for e in informe.etiquetas if e.tipo == "Verificado" and not e.con_fecha]
        _pintar_lista_etiquetas("Sin verificar en los documentos", sin_verificar)
        _pintar_lista_etiquetas("Verificado, pero sin fecha en la línea", sin_fecha)
    if informe.registro:
        _pintar_registro(informe.registro, quien, resumen)
    elif quien:
        consola.print("[yellow]⚠ No hay registro (pendientes.md con columna Responsable): --quien no filtra nada.[/yellow]")


@comando
@controlar_errores
def entregar(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Proyecto que quieres entregar (por defecto, la carpeta actual).")] = Path("."),
    destino: Annotated[Optional[Path], typer.Option("--destino", metavar="CARPETA", help="Dónde dejar el zip (por defecto, al lado del proyecto).")] = None,
    nombre: Annotated[Optional[str], typer.Option("--nombre", metavar="NOMBRE", help="Nombre del zip (por defecto, CARPETA_AAAA-MM-DD.zip).")] = None,
    simular: Annotated[bool, typer.Option("--simular", help="Enseña qué entraría en el zip sin crearlo.")] = False,
) -> None:
    """Empaqueta un proyecto en un .zip limpio, listo para entregar.

    Deja fuera .env, claves privadas, .git, .venv, node_modules, __pycache__ y la basura del sistema (Thumbs.db, .DS_Store). Si la carpeta es un repositorio git, tampoco entra lo que ignora .gitignore.

    Antes de crear el zip pasa scan-secrets sobre lo que va dentro: si encuentra un secreto seguro, NO lo crea y sale con 1. Los avisos «posibles» se enseñan, pero no bloquean.

    Nunca sobrescribe: si el zip ya existe, añade « (1)». Dentro del zip todo va en una carpeta con el nombre del proyecto.
    """
    plan = entregar_mod.preparar(carpeta, destino, nombre)
    origen = "respetando su .gitignore" if plan.con_git else "no es un repositorio git"
    consola.print(f"[bold]Proyecto:[/bold] {escape(str(plan.carpeta))} ({origen})")

    if simular:
        consola.print(f"\n[bold green]Entraría en el zip ({len(plan.incluidos)}):[/bold green]")
        for rel in plan.incluidos:
            consola.print(f"  {escape(rel)}")
    if plan.excluidos:
        consola.print("\n[bold yellow]Se queda fuera:[/bold yellow]")
        for motivo, rutas in plan.excluidos.items():
            muestra = ", ".join(rutas[:6]) + (f" y {len(rutas) - 6} más" if len(rutas) > 6 else "")
            consola.print(f"  [yellow]{escape(motivo)}:[/yellow] {escape(muestra)}")

    if plan.hallazgos:
        pintar_hallazgos(plan.hallazgos, "Posibles secretos dentro de la entrega")
    if plan.bloqueado:
        consola.print("[red]✘ Hay secretos dentro: no creo el zip.[/red] Sácalos a .env (y ponlo en .gitignore) "
                      "o, si es un falso aviso, añade mochila:ignore en esa línea.")
        raise typer.Exit(SALIDA_FALLO)
    if plan.hallazgos:
        consola.print("[yellow]⚠ Revisa los avisos de arriba antes de entregar.[/yellow]")

    resumen = f"{len(plan.incluidos)} ficheros · {tamano_legible(plan.tamano)} sin comprimir"
    if simular:
        consola.print(f"\n[cyan]SIMULACIÓN:[/cyan] {resumen} → {escape(str(plan.zip))}")
        consola.print("Para crearlo de verdad, repite la orden sin --simular.")
        return
    zip_creado = entregar_mod.crear_zip(plan)
    consola.print(f"\n[green]✔ Creado[/green] {escape(str(zip_creado))} "
                  f"({resumen} · {tamano_legible(zip_creado.stat().st_size)} el zip)")


# ---------- tus datos: organizar el PC ----------
def _pintar_ficheros(titulo: str, color: str, lista: list[inventario_mod.Fichero], top: int) -> None:
    """Una lista del inventario (instaladores, basura...) con su total; si está vacía, no sale."""
    if not lista:
        return
    titulo = f"[{color}]{titulo}[/{color}] ({len(lista)} · {inventario_mod.resumen_tamano(lista)})"
    con_nube = any(f.en_nube for f in lista)
    tabla = Table(title=titulo, title_justify="left")
    tabla.add_column("Ruta", overflow="fold")
    tabla.add_column("Tamaño", justify="right", no_wrap=True)
    if con_nube:
        tabla.add_column("Dónde", no_wrap=True)
    for f in lista[:top]:
        donde = ["[blue]nube[/blue]" if f.en_nube else "disco"] if con_nube else []
        tabla.add_row(escape(f.ruta), tamano_legible(f.tamano), *donde)
    if len(lista) > top:
        tabla.add_row(f"[dim]…y {len(lista) - top} más[/dim]", "", *([""] if con_nube else []))
    consola.print(tabla)


@comando
@controlar_errores
def inventario(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Carpeta que quieres revisar (por defecto, la actual).")] = Path("."),
    guardar: Annotated[Optional[Path], typer.Option("--guardar", metavar="INFORME.md", help="Guarda el informe completo en un .md.")] = None,
    top: Annotated[int, typer.Option("--top", min=1, metavar="N", help="Filas por lista (por defecto, 15).")] = 15,
) -> None:
    """Hace inventario de una carpeta antes de organizarla. No cambia nada.

    Saca el tamaño de cada subcarpeta, los ficheros por tipo, los repos git (y si tienen remoto configurado), los instaladores, la basura (temporales, descargas a medias, Thumbs.db...), las carpetas que se pueden regenerar (node_modules, .venv...), las de programas (miniconda3, .vscode...) y los ficheros de más de 100 MB.

    Separa lo que ocupa el disco de lo que está «solo en la nube» (OneDrive): eso no gasta disco.

    Solo lee nombres y tamaños. No entra en AppData ni sigue enlaces (como «Mis documentos»), para no contar nada dos veces.
    """
    if guardar is not None:
        guardar = guardar.expanduser()
        if guardar.suffix.lower() != ".md":
            raise TareasError("El informe tiene que ser un .md (por ejemplo, --guardar ~/inventario.md).")
        if guardar.is_file() and not guardar.read_text(encoding="utf-8", errors="replace").startswith("# Inventario de"):
            raise TareasError(f"«{guardar}» ya existe y no es un inventario: no lo sobrescribo. Elige otro nombre.")

    with consola.status("Recorriendo la carpeta (en el disco entero puede tardar unos minutos)…"):
        informe = inventario_mod.revisar(carpeta)

    consola.print(f"[bold]Inventario de[/bold] {escape(str(informe.carpeta))}")
    con_nube = informe.tamano_nube > 0
    nube = f" · [blue]{tamano_legible(informe.tamano_nube)} solo en la nube[/blue]" if con_nube else ""
    consola.print(f"{informe.ficheros} ficheros en {informe.carpetas} carpetas · "
                  f"[bold]{tamano_legible(informe.tamano)} en el disco[/bold]{nube}\n")

    def columnas_tamano(tabla: Table) -> None:
        tabla.add_column("En el disco", justify="right", no_wrap=True)
        if con_nube:
            tabla.add_column("Solo en la nube", justify="right", no_wrap=True, style="blue")

    def tamanos(disco: int, en_nube: int) -> list[str]:
        return [tamano_legible(disco)] + ([tamano_legible(en_nube)] if con_nube else [])

    tabla = Table(title="Tamaño por carpeta", title_justify="left")
    tabla.add_column("Carpeta", overflow="fold")
    columnas_tamano(tabla)
    for nombre in informe.carpetas_ordenadas[:top]:
        tabla.add_row(escape(nombre), *tamanos(informe.por_carpeta[nombre], informe.por_carpeta_nube[nombre]))
    consola.print(tabla)

    tabla = Table(title="Por tipo", title_justify="left")
    tabla.add_column("Tipo")
    tabla.add_column("Ficheros", justify="right")
    columnas_tamano(tabla)
    for tipo in informe.tipos_ordenados:
        tabla.add_row(tipo, str(informe.cuantos_por_tipo[tipo]),
                      *tamanos(informe.tamano_por_tipo[tipo], informe.nube_por_tipo[tipo]))
    consola.print(tabla)

    if informe.repos:
        remoto = {True: "[green]sí[/green]", False: "[yellow]sin remoto configurado[/yellow]", None: "?"}
        tabla = Table(title=f"Repos git ({len(informe.repos)})", title_justify="left")
        tabla.add_column("Repo", overflow="fold")
        tabla.add_column("Tamaño", justify="right", no_wrap=True)
        tabla.add_column("Remoto", no_wrap=True)
        for r in informe.repos:
            tabla.add_row(escape(r.ruta), tamano_legible(r.tamano), remoto[r.con_remoto])
        consola.print(tabla)

    _pintar_ficheros("Instaladores", "magenta", informe.instaladores, top)
    _pintar_ficheros("Basura", "red", informe.basura, top)
    _pintar_ficheros("Carpetas regenerables (uv sync, npm install)", "yellow", informe.regenerables, top)
    _pintar_ficheros("Programas y configuración (no se organizan)", "dim", informe.programas, top)
    _pintar_ficheros("Ficheros de más de 100 MB", "cyan", informe.grandes, top)

    consola.print(f"\nRecuperable sin perder nada: basura {tamano_legible(inventario_mod.en_disco(informe.basura))} · "
                  f"regenerables {tamano_legible(inventario_mod.en_disco(informe.regenerables))}. "
                  f"Instaladores: {inventario_mod.resumen_tamano(informe.instaladores)}.")
    if informe.saltadas:
        consola.print(f"[dim]No recorridas (sistema o enlaces): {len(informe.saltadas)}.[/dim]")
    if informe.sin_acceso:
        consola.print(f"[yellow]⚠ Sin permiso de lectura: {len(informe.sin_acceso)} rutas (detalle en --guardar).[/yellow]")

    if guardar is not None:
        guardar.parent.mkdir(parents=True, exist_ok=True)
        guardar.write_text(inventario_mod.a_markdown(informe, top), encoding="utf-8")
        consola.print(f"[green]✔ Informe guardado en[/green] {escape(str(guardar))}")


@comando
@controlar_errores
def duplicados(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Carpeta que quieres revisar (por defecto, la actual).")] = Path("."),
    guardar: Annotated[Optional[Path], typer.Option("--guardar", metavar="INFORME.md", help="Guarda el informe en un .md.")] = None,
    top: Annotated[int, typer.Option("--top", min=1, metavar="N", help="Grupos de ficheros que enseña (por defecto, 15).")] = 15,
) -> None:
    """Busca ficheros repetidos y carpetas copiadas. No borra nada.

    Compara el contenido (no el nombre): dos ficheros son iguales si tienen la misma huella SHA-256.

    Primero enseña las carpetas en las que TODOS los ficheros tienen otra copia fuera (las primeras candidatas a borrar) y después los grupos de ficheros repetidos, de más a menos espacio. Marca las copias que están dentro de un repo git: esas se quitan con un commit.

    No lee los ficheros «solo en la nube» de OneDrive (se descargarían) y se salta lo mismo que mochila inventario (AppData, enlaces, .git, .venv, node_modules...).
    """
    if guardar is not None:
        guardar = guardar.expanduser()
        if guardar.suffix.lower() != ".md":
            raise TareasError("El informe tiene que ser un .md (por ejemplo, --guardar ~/duplicados.md).")
        if guardar.is_file() and not guardar.read_text(encoding="utf-8", errors="replace").startswith("# Duplicados de"):
            raise TareasError(f"«{guardar}» ya existe y no es un informe de duplicados: no lo sobrescribo. Elige otro nombre.")

    with consola.status("Comparando ficheros (en carpetas grandes puede tardar unos minutos)…"):
        informe = duplicados_mod.revisar(carpeta)

    consola.print(f"[bold]Duplicados en[/bold] {escape(str(informe.carpeta))}")
    consola.print(f"{informe.ficheros} ficheros revisados ({tamano_legible(informe.tamano)}) · "
                  f"[bold]{len(informe.grupos)} grupos repetidos[/bold] · "
                  f"dejando una copia de cada, se liberarían [bold]{tamano_legible(informe.sobra)}[/bold]\n")
    if not informe.grupos:
        consola.print("[green]✔ No hay ficheros repetidos.[/green]")

    def marca(ruta: str) -> str:
        return escape(ruta) + (" [yellow](repo)[/yellow]" if informe.repo_de(ruta) else "")

    if informe.carpetas_copia:
        tabla = Table(title=f"[magenta]Carpetas que son copia de otra[/magenta] ({len(informe.carpetas_copia)})",
                      title_justify="left", caption_justify="left",
                      caption="Todos sus ficheros tienen otra copia fuera. Primero las de fuera de los repos; "
                              "si dos carpetas son copia una de otra, sale solo una.")
        tabla.add_column("Carpeta", overflow="fold")
        tabla.add_column("Ficheros", justify="right")
        tabla.add_column("Tamaño", justify="right", no_wrap=True)
        tabla.add_column("La otra copia está en", overflow="fold")
        for c in informe.carpetas_copia[:top]:
            original = marca(c.original) if c.original else "[dim]repartida en varios sitios[/dim]"
            tabla.add_row(marca(c.ruta), str(c.ficheros), tamano_legible(c.tamano), original)
        if len(informe.carpetas_copia) > top:
            tabla.add_row(f"[dim]…y {len(informe.carpetas_copia) - top} más (--top o --guardar para verlas)[/dim]", "", "", "")
        consola.print(tabla)

    if informe.grupos:
        tabla = Table(title=f"[cyan]Ficheros repetidos[/cyan] ({len(informe.grupos)} grupos)", title_justify="left",
                      show_lines=True)
        tabla.add_column("Copias", overflow="fold")
        tabla.add_column("Tamaño", justify="right", no_wrap=True)
        tabla.add_column("Sobra", justify="right", no_wrap=True)
        for grupo in informe.grupos[:top]:
            tabla.add_row("\n".join(marca(r) for r in grupo.rutas),
                          f"{tamano_legible(grupo.tamano)} × {len(grupo.rutas)}", tamano_legible(grupo.sobra))
        if len(informe.grupos) > top:
            tabla.add_row(f"[dim]…y {len(informe.grupos) - top} grupos más (--top o --guardar para verlos)[/dim]", "", "")
        consola.print(tabla)

    if informe.en_nube:
        consola.print(f"[dim]No leídos por estar solo en la nube (OneDrive): {informe.en_nube}.[/dim]")
    if informe.sin_acceso:
        consola.print(f"[yellow]⚠ Sin permiso de lectura: {len(informe.sin_acceso)} rutas (detalle en --guardar).[/yellow]")
    if informe.grupos:
        consola.print("\n[bold]mochila duplicados no borra nada.[/bold] Antes de borrar, decide qué copia guardas; "
                      "si la que sobra está en un repo, quítala con un commit. Mejor a la Papelera que borrar del todo.")

    if guardar is not None:
        guardar.parent.mkdir(parents=True, exist_ok=True)
        guardar.write_text(duplicados_mod.a_markdown(informe, top), encoding="utf-8")
        consola.print(f"[green]✔ Informe guardado en[/green] {escape(str(guardar))}")


@comando
@controlar_errores
def readme(
    carpeta: Annotated[Path, typer.Argument(metavar="CARPETA", help="Carpeta de arriba (por defecto, la actual).")] = Path("."),
    niveles: Annotated[int, typer.Option("--niveles", min=0, metavar="N", help="Hasta qué profundidad baja (por defecto, 3).")] = 3,
    simular: Annotated[bool, typer.Option("--simular", help="Enseña qué haría sin tocar nada.")] = False,
    si: Annotated[bool, typer.Option("--si", help="No pregunta antes de escribir (solo si estás seguro).")] = False,
) -> None:
    """Pone en cada carpeta un README.md con una tabla de lo que hay dentro.

    El apartado «## Qué hay dentro» es una tabla: cada subcarpeta con su tamaño y la primera frase de su propio README, y cada archivo con su tamaño y su tipo.

    Lo que escribes tú encima de ese apartado no se toca nunca, ni un README que no tenga ese apartado (el de un repo, por ejemplo). No entra en repos git ni en proyectos de código.

    Enseña primero qué README crearía o pondría al día y pregunta s/N; --simular solo lo enseña y --si no pregunta.
    """
    with consola.status("Mirando las carpetas…"):
        cambios = readme_mod.planear(carpeta, niveles)
    raiz = carpeta.expanduser().resolve()
    cuenta = {q: sum(1 for c in cambios if c.que == q) for q in ("crear", "actualizar", "igual", "propio")}
    estilo = {"crear": "[green]crear[/green]", "actualizar": "[yellow]poner al día[/yellow]",
              "propio": "[dim]no se toca (README sin «Qué hay dentro»)[/dim]"}
    visibles = [c for c in cambios if c.que != "igual"]
    if visibles:
        titulo = "README (SIMULACIÓN: no se ha tocado nada)" if simular else "README"
        tabla = Table(title=titulo, title_justify="left")
        tabla.add_column("Carpeta", overflow="fold")
        tabla.add_column("Qué hará")
        for c in visibles:
            ruta = c.carpeta.relative_to(raiz).as_posix() if c.carpeta != raiz else f". ({raiz.name})"
            tabla.add_row(escape(ruta), estilo[c.que])
        consola.print(tabla)
    consola.print(f"{cuenta['crear']} nuevos · {cuenta['actualizar']} a poner al día · "
                  f"{cuenta['igual']} ya al día · {cuenta['propio']} que no se tocan")
    a_escribir = cuenta["crear"] + cuenta["actualizar"]
    if a_escribir == 0:
        consola.print("No hay nada que hacer.")
        return
    if simular:
        consola.print("Para hacerlo de verdad, repite la orden sin --simular.")
        return
    if not si:
        confirmar(f"¿Escribir {a_escribir} README?")
    errores = readme_mod.aplicar(cambios)
    for cambio, motivo in errores:
        consola.print(f"[red]✘ {escape(str(cambio.carpeta))}: {escape(motivo)}[/red]")
    consola.print(f"[green]✔ {a_escribir - len(errores)} README escritos.[/green]"
                  + (f" [red]{len(errores)} con error.[/red]" if errores else ""))
    if errores:
        raise typer.Exit(SALIDA_FALLO)


# ---------- tu web (portfolio) ----------
@comando
@controlar_errores
def test_links(
    fuente: Annotated[str, typer.Argument(metavar="FUENTE", help="Carpeta con .html, un .html suelto o una URL (por defecto, la carpeta actual).")] = ".",
    sin_externos: Annotated[bool, typer.Option("--sin-externos", help="No comprueba enlaces a otras webs (no necesita internet).")] = False,
    timeout: Annotated[float, typer.Option("--timeout", metavar="SEGUNDOS", help="Tiempo máximo por enlace externo.")] = 8.0,
) -> None:
    """Busca enlaces rotos en tu web.

    Revisa enlaces, imágenes, hojas CSS y scripts. Los internos se comprueban en disco, con sus anclas #id y las mayúsculas (en Windows Foto.jpg y foto.jpg son lo mismo, en GitHub Pages no). Los externos se comprueban con una petición HTTP.

    Sale con 1 si hay enlaces rotos. Los avisos (webs como LinkedIn que no dejan comprobar a robots) no hacen fallar. mailto: y tel: se omiten.
    """
    informe = web.revisar_enlaces(fuente, externos=not sin_externos, timeout=timeout)
    if informe.problemas:
        tabla = Table(title="Enlaces con problemas")
        tabla.add_column("Dónde", overflow="fold", min_width=min(max(len(p.donde) for p in informe.problemas), 24))
        tabla.add_column("Línea", justify="right")
        tabla.add_column("Enlace", overflow="fold", min_width=min(max(len(p.enlace) for p in informe.problemas), 30))
        tabla.add_column("Problema", overflow="fold")
        for p in informe.problemas:
            color = "red" if p.gravedad == "roto" else "yellow"
            tabla.add_row(escape(p.donde), str(p.linea or "—"), escape(p.enlace), f"[{color}]{escape(p.motivo)}[/{color}]")
        consola.print(tabla)
    resumen = (f"{informe.paginas} página(s) · {informe.revisados} enlaces revisados · "
               f"{informe.rotos} rotos · {informe.avisos} avisos · {informe.omitidos} omitidos")
    if informe.rotos:
        consola.print(f"[red]✘ {resumen}[/red]")
        raise typer.Exit(SALIDA_FALLO)
    consola.print(f"[green]✔ Sin enlaces rotos[/green] · {resumen}")


@comando
@controlar_errores
def check_headers(
    url: Annotated[str, typer.Argument(metavar="URL", help="Dirección de tu web o API (sin https:// se asume https).")],
    timeout: Annotated[float, typer.Option("--timeout", metavar="SEGUNDOS", help="Tiempo máximo de espera.")] = 10.0,
) -> None:
    """Revisa las cabeceras de seguridad de tu web o API.

    Mira Content-Security-Policy, Strict-Transport-Security, X-Frame-Options y X-Content-Type-Options (básicas: si falta alguna, sale con 1) y Referrer-Policy y Permissions-Policy (recomendadas).

    También avisa de cabeceras que revelan tecnología (Server, X-Powered-By), CORS abierto a todos y cookies sin Secure, HttpOnly o SameSite. Nunca imprime el valor de una cookie.
    """
    informe = web.revisar_cabeceras(url, timeout)
    tabla = Table(title=f"Cabeceras de {escape(informe.url)} (respuesta {informe.codigo})")
    tabla.add_column("Cabecera", overflow="fold")
    tabla.add_column("Estado")
    tabla.add_column("Valor", overflow="fold")
    tabla.add_column("Qué hacer", overflow="fold")
    estados = {"ok": "[green]✔ ok[/green]", "falta": "[red]✘ falta[/red]", "debil": "[yellow]⚠ débil[/yellow]"}
    for c in informe.comprobaciones:
        nombre = c.nombre + ("" if c.basica else " (recomendada)")
        valor = c.valor if len(c.valor) <= 40 else c.valor[:37] + "..."
        tabla.add_row(escape(nombre), estados[c.estado], escape(valor), escape(c.consejo))
    consola.print(tabla)
    for aviso in informe.avisos:
        consola.print(f"[yellow]⚠ {escape(aviso)}[/yellow]")
    consola.print(f"{informe.correctas} de {len(informe.comprobaciones)} cabeceras correctas.")
    if informe.faltan_basicas:
        consola.print(f"[red]✘ Faltan cabeceras básicas: {escape(', '.join(informe.faltan_basicas))}[/red]")
        raise typer.Exit(SALIDA_FALLO)
    consola.print("[green]✔ Están las 4 cabeceras básicas.[/green]")
