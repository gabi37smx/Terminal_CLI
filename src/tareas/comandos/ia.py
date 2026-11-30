"""Grupo «IA» de la ayuda: configurar-ia y comprobar-ia: qué modelo usa mochila y si responde.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

import os
from typing import Annotated, Optional

import typer
from rich import box
from rich.markup import escape
from rich.table import Table

from tareas import configurar_ia as configurar_ia_mod
from tareas import ia
from tareas.comandos.comun import consola, controlar_errores, preguntar, registrador
from tareas.errores import SALIDA_SIN_IA, ConfigError, IANoDisponible

grupo = typer.Typer()
comando = registrador(grupo)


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
