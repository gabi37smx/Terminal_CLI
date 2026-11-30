"""Grupo «Tus proyectos» de la ayuda: doctor, pendientes y entregar: revisar un proyecto y entregarlo.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.markup import escape
from rich.table import Table

from tareas import doctor as doctor_mod  # «doctor», «entregar» y «pendientes» ya son nombres de comandos
from tareas import entregar as entregar_mod
from tareas import pendientes as pendientes_mod
from tareas.comandos.comun import consola, controlar_errores, registrador
from tareas.comandos.seguridad import pintar_hallazgos
from tareas.errores import SALIDA_FALLO
from tareas.inventario import tamano_legible

grupo = typer.Typer()
comando = registrador(grupo)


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
