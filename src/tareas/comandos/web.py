"""Grupo «Tu web» de la ayuda: test-links y check-headers: enlaces rotos y cabeceras de seguridad.

cli.py lo une a la app principal con app.add_typer(grupo): los comandos se siguen
llamando igual (mochila COMANDO), sin prefijo de grupo.
"""

from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from tareas import web
from tareas.comandos.comun import consola, controlar_errores, registrador
from tareas.errores import SALIDA_FALLO

grupo = typer.Typer()
comando = registrador(grupo)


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
