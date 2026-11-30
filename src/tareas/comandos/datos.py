"""Grupo «Tus datos» de la ayuda: inventario, duplicados y readme: organizar el PC sin borrar nada.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.markup import escape
from rich.table import Table

from tareas import duplicados as duplicados_mod
from tareas import inventario as inventario_mod
from tareas import readme as readme_mod
from tareas.comandos.comun import confirmar, consola, controlar_errores, registrador
from tareas.errores import SALIDA_FALLO, TareasError
from tareas.inventario import tamano_legible

grupo = typer.Typer()
comando = registrador(grupo)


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
