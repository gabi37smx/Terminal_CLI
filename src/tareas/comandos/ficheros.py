"""Grupo «Ficheros» de la ayuda: listar, validar, acciones, ejecutar y configurar: las acciones de acciones.json.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

from datetime import datetime
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich import box
from rich.markup import escape
from rich.table import Table

from tareas import URL_EJEMPLO_ACCIONES, almacen_nuevo, ciclos, config, ia
from tareas import configurar as configurar_mod  # «configurar» ya es el nombre del comando
from tareas.comandos.almacen import abrir_almacen, crear_almacen, pintar_sync
from tareas.comandos.comun import (
    COLORES,
    con_virgulilla,
    config_al_completar,
    confirmar,
    consola,
    controlar_errores,
    preguntar,
    registrador,
)
from tareas.errores import SALIDA_FALLO, ConfigError, TareasError
from tareas.inventario import tamano_legible
from tareas.motor import Motor

grupo = typer.Typer()
comando = registrador(grupo)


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


def completar_acciones(ctx: typer.Context, incomplete: str) -> list[tuple[str, str]]:
    """TAB en «mochila ejecutar NOMBRE»: los nombres de acciones.json, con su descripción."""
    try:
        lista = config.cargar(config.buscar(config_al_completar(ctx)))
    except (TareasError, OSError):
        return []
    return [(a["nombre"], a["descripcion"]) for a in lista if a["nombre"].startswith(incomplete)]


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
        almacen = abrir_almacen(ctx, None)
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
            pintar_sync(almacen.sincronizar(None, f"ordenar: {hechos} apunte(s) nuevo(s)"))
        else:
            consola.print("Vale. Cuando quieras subirlos: [bold]mochila sync[/bold]")
    if accion.corte_ia is not None:  # la IA se cayó a mitad: lo hecho, hecho; el resto, sin tocar
        raise accion.corte_ia
    if any(r.estado == "error" for r in resultados):
        raise typer.Exit(SALIDA_FALLO)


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
        almacen = abrir_almacen(ctx, None)
    except ConfigError:
        almacen = None
    base_asignaturas = almacen.ruta / almacen.carpeta_asignaturas if almacen else None
    if base_asignaturas is None or not almacen.ruta.is_dir():
        if almacen is None or almacen.ruta.exists() or si:
            consola.print("Aún no tienes tu almacén de apuntes en este equipo. Prepáralo con: [bold]mochila crear-almacen[/bold]")
        elif preguntar("\nAún no tienes tu almacén de apuntes en este equipo. ¿Te lo preparo ahora?",
                       si_por_defecto=True):
            try:
                crear_almacen(ctx, list(asignaturas), ciclo)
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
