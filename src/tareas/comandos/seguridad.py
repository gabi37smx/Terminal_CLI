"""Grupo «Seguridad» de la ayuda: scan-secrets e instalar-hook: claves a la vista antes de llegar a git.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from tareas import escanear, hook
from tareas.comandos.comun import consola, controlar_errores, registrador
from tareas.errores import SALIDA_FALLO, TareasError

grupo = typer.Typer()
comando = registrador(grupo)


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
