"""Grupo «Almacén (git)» de la ayuda: crear-almacen, status y sync: tu almacén de apuntes en GitHub.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.markup import escape

from tareas import almacen_nuevo, config, sincronizar
from tareas import configurar as configurar_mod  # «configurar» ya es el nombre del comando
from tareas.comandos.comun import config_al_completar, consola, controlar_errores, preguntar, registrador
from tareas.errores import SALIDA_FALLO, ConfigError, GitError, TareasError

grupo = typer.Typer()
comando = registrador(grupo)


def completar_asignaturas(ctx: typer.Context, incomplete: str) -> list[str]:
    """TAB en «mochila status/sync ASIGNATURA»: las carpetas que hay dentro de asignaturas/ del almacén."""
    ctx.obj = config_al_completar(ctx)
    opcion = ctx.params.get("almacen")
    try:
        alm = abrir_almacen(ctx, Path(opcion) if opcion else None)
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
            pintar_sync(almacen.sincronizar(None, "apuntes de antes de tener GitHub"))
        else:
            consola.print("Vale. Cuando quieras subirlos: [bold]mochila sync[/bold]")


def _tiene_algo(ruta: Path) -> bool:
    """¿Hay algo en esa ruta que no sea una carpeta vacía? Si no se puede mirar, mejor no tocarla."""
    try:
        return ruta.is_file() or (ruta.is_dir() and any(ruta.iterdir()))
    except OSError:
        return True


def crear_almacen(ctx: typer.Context, asignaturas: list[str], ciclo: str | None) -> bool:
    """Lo de mochila crear-almacen (mochila configurar también lo ofrece). Devuelve si hay almacén al acabar."""
    almacen = abrir_almacen(ctx, None)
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
    if not crear_almacen(ctx, asignaturas, perfil.get("ciclo")):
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


def abrir_almacen(ctx: typer.Context, opcion: Optional[Path]) -> sincronizar.Almacen:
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
    alm = abrir_almacen(ctx, almacen)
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
    informe = abrir_almacen(ctx, almacen).sincronizar(asignatura, mensaje_opcion or mensaje, integrar, simular)
    pintar_sync(informe)
    if informe.estado == "pendiente":
        raise typer.Exit(SALIDA_FALLO)


def pintar_sync(informe: sincronizar.InformeSync) -> None:
    """Lo que cuenta mochila sync (también lo usa ordenar cuando sincroniza al acabar)."""
    for linea in informe.mensajes:
        color = "yellow" if informe.estado == "pendiente" else "green"
        consola.print(f"[{color}]{escape(linea)}[/{color}]")
    if informe.detalle:
        consola.print(f"\n{escape(informe.detalle)}")
