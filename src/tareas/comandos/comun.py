"""Lo que comparten todos los comandos: la consola, los errores sin traza, las preguntas s/N
y el registrador que da a cada comando su -h/--help con ejemplos."""

import functools
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markup import escape

from tareas.comandos.textos import EJEMPLOS
from tareas.errores import IANoDisponible, TareasError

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


def config_al_completar(ctx: typer.Context) -> Optional[Path]:
    """El --config escrito en la línea (al completar no se ejecuta principal(), que es quien lo guarda).

    Al completar, Typer deja los valores como texto sin convertir: por eso el Path().
    """
    valor = ctx.find_root().params.get("config_ruta")
    return Path(valor) if valor else None


def con_virgulilla(ruta: Path) -> str:
    """C:\\Users\\HP\\pruebas-tareas\\x.pdf -> ~\\pruebas-tareas\\x.pdf: más corta y sin tu nombre de usuario."""
    casa = Path.home()
    try:
        return str(Path("~") / ruta.relative_to(casa))
    except ValueError:
        return str(ruta)


def registrador(grupo: typer.Typer):
    """Devuelve el decorador @comando que registra subcomandos en ese grupo.

    Cada comando lleva su ayuda -h/--help y sus ejemplos (los de textos.EJEMPLOS) al final.
    Uso normal: @comando (el nombre sale de la función: scan_secrets -> scan-secrets).
    Si el nombre choca con Python (help ya existe), se da a mano: @comando(nombre="help").
    """

    def comando(funcion=None, *, nombre: Optional[str] = None):
        def registrar(f):
            nombre_cmd = nombre or f.__name__.replace("_", "-")
            ejemplos = EJEMPLOS.get(nombre_cmd, [])
            epilog = None
            if ejemplos:
                lineas = [f"$ {escape(c)}  [dim]— {escape(e)}[/dim]" for c, e in ejemplos]
                epilog = "[bold]Ejemplos:[/bold]\n\n" + "\n\n".join(lineas)
            return grupo.command(
                nombre_cmd, epilog=epilog, context_settings={"help_option_names": ["-h", "--help"]}
            )(f)

        return registrar(funcion) if funcion is not None else registrar

    return comando
