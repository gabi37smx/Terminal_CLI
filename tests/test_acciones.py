import os
import time
from pathlib import Path

from PIL import Image
from typer.testing import CliRunner

from tareas.acciones import Accion, Ordenar, destino_libre
from tareas.cli import app
from tareas.errores import TareasError
from tareas.motor import Motor

import json
import pytest


def foto(ruta: Path, formato="PNG"):
    Image.new("RGB", (8, 8), (200, 10, 10)).save(ruta, formato)


def arbol(carpeta: Path) -> set:
    return {(str(p.relative_to(carpeta)), p.stat().st_size) for p in carpeta.rglob("*")}


def motor(tmp_path, **accion):
    base = {"nombre": "a", "descripcion": "d"}
    return Motor([{**base, **accion}])


def test_mover_solo_lo_que_cumple_el_filtro(descargas, tmp_path):
    m = motor(tmp_path, tipo="mover", destino=str(tmp_path / "PDF"), filtro={"extensiones": [".pdf"]})
    r = m.ejecutar("a", descargas, simular=False)
    assert [x.origen.name for x in r] == ["factura.pdf"]
    assert (tmp_path / "PDF" / "factura.pdf").exists() and not (descargas / "factura.pdf").exists()
    assert (descargas / "apuntes de redes.docx").exists() and (descargas / "FOTO1.JPG").exists()


@pytest.mark.sin_perdidas
def test_nunca_sobrescribe(descargas, tmp_path):
    destino = tmp_path / "PDF"
    destino.mkdir()
    (destino / "factura.pdf").write_text("la factura que ya tenía", encoding="utf-8")
    motor(tmp_path, tipo="mover", destino=str(destino), filtro={"extensiones": [".pdf"]}).ejecutar("a", descargas, False)
    assert (destino / "factura.pdf").read_text(encoding="utf-8") == "la factura que ya tenía"
    assert (destino / "factura (1).pdf").read_text(encoding="utf-8") == "contenido de factura.pdf"


def test_renombrar_con_plantilla(descargas, tmp_path):
    m = motor(tmp_path, tipo="renombrar", plantilla="foto_{n:03}{ext}", filtro={"extensiones": [".jpg", ".png"]})
    r = m.ejecutar("a", descargas, simular=False)
    # Por orden alfabético sin mirar mayúsculas (cumpleaños antes que FOTO1), y la extensión en minúsculas
    assert [x.destino.name for x in r] == ["foto_001.png", "foto_002.jpg"]
    assert not (descargas / "FOTO1.JPG").exists() and not (descargas / "cumpleaños 2.png").exists()


@pytest.mark.sin_perdidas
def test_mover_no_sobrescribe_y_es_idempotente(tmp_path):
    orig, dest = tmp_path / "o", tmp_path / "d"
    orig.mkdir(); dest.mkdir()
    (orig / "f.pdf").write_text("nuevo")
    (dest / "f.pdf").write_text("viejo")
    m = motor(tmp_path, tipo="mover", destino=str(dest), filtro={"extensiones": [".pdf"]})
    r = m.ejecutar("a", orig, simular=False)
    assert r[0].estado == "hecho" and r[0].destino.name == "f (1).pdf"
    assert (dest / "f.pdf").read_text() == "viejo"
    assert m.ejecutar("a", orig, simular=False) == []  # la segunda vez no hay nada


def test_destino_relativo_va_dentro_de_la_carpeta_y_no_donde_esta_la_terminal(tmp_path, monkeypatch):
    # «comprimidos» es una subcarpeta de la carpeta que se ordena, aunque la terminal esté en otra parte
    descargas, otra = tmp_path / "Descargas", tmp_path / "otra"
    descargas.mkdir(); otra.mkdir()
    (descargas / "practica.zip").write_text("z")
    monkeypatch.chdir(otra)
    m = motor(tmp_path, tipo="mover", destino="comprimidos", filtro={"extensiones": [".zip"]})
    r = m.ejecutar("a", descargas, simular=False)
    assert r[0].destino == descargas / "comprimidos" / "practica.zip"
    assert (descargas / "comprimidos" / "practica.zip").is_file()
    assert not (otra / "comprimidos").exists()


@pytest.mark.parametrize("tipo", ["mover", "copiar"])
def test_si_la_carpeta_es_el_propio_destino_no_renombra_ni_duplica(tmp_path, tipo):
    # mochila ejecutar mover-zips ~/pruebas-tareas/prueba-final/comprimidos: los .zip ya están en su sitio
    comprimidos = tmp_path / "comprimidos"; comprimidos.mkdir()
    (comprimidos / "a.zip").write_text("z")
    m = motor(tmp_path, tipo=tipo, destino=str(comprimidos), filtro={"extensiones": [".zip"]})
    r = m.ejecutar("a", comprimidos, simular=False)
    assert r[0].estado == "saltado" and "ya está en la carpeta de destino" in r[0].nota
    assert [p.name for p in comprimidos.iterdir()] == ["a.zip"]  # ni «a (1).zip» ni una copia


@pytest.mark.parametrize("destino", ["~/fija", "ABSOLUTA"])
def test_destino_con_virgulilla_o_completo_sigue_fijo(tmp_path, destino):
    fija = tmp_path / "home" / "fija"  # conftest pone HOME en tmp_path/home
    destino = str(fija) if destino == "ABSOLUTA" else destino
    orig = tmp_path / "o"; orig.mkdir()
    (orig / "a.zip").write_text("z")
    m = motor(tmp_path, tipo="mover", destino=destino, filtro={"extensiones": [".zip"]})
    r = m.ejecutar("a", orig, simular=True)
    assert r[0].destino == fija / "a.zip"


@pytest.mark.simular
def test_simular_no_toca_nada_ni_crea_carpetas(tmp_path):
    orig = tmp_path / "o"; orig.mkdir()
    (orig / "a.pdf").write_text("x")
    antes = arbol(tmp_path)
    m = motor(tmp_path, tipo="mover", destino=str(tmp_path / "NoExiste" / "sub"))
    r = m.ejecutar("a", orig, simular=True)
    assert r[0].estado == "simulado"
    assert arbol(tmp_path) == antes
    assert not (tmp_path / "NoExiste").exists()


@pytest.mark.simular
def test_simulacion_detecta_colision_entre_ficheros_nuevos(tmp_path):
    orig = tmp_path / "o"; orig.mkdir()
    for n in ("a.jpg", "b.jpg"):
        (orig / n).write_text("x")
        os.utime(orig / n, (1_700_000_000, 1_700_000_000))
    m = motor(tmp_path, tipo="renombrar", plantilla="{fecha:%Y}{ext}")
    r = m.ejecutar("a", orig, simular=True)
    assert {x.destino.name for x in r} == {"2023.jpg", "2023 (1).jpg"}


def test_destino_libre_no_distingue_mayusculas_en_reservados(tmp_path):
    reservados = set()
    a = destino_libre(tmp_path / "foto.jpg", reservados)
    b = destino_libre(tmp_path / "foto.jpg", reservados)
    assert a != b


def test_extension_en_mayusculas_y_nombres_con_tildes(tmp_path):
    orig = tmp_path / "o"; orig.mkdir()
    (orig / "FOTO1.JPG").write_text("x")
    (orig / "cumpleaños 2.jpg").write_text("x")
    (orig / "[borrador].txt").write_text("x")
    m = motor(tmp_path, tipo="copiar", destino=str(tmp_path / "d"), filtro={"extensiones": [".jpg"]})
    r = m.ejecutar("a", orig, simular=False)
    assert sorted(x.origen.name for x in r) == ["FOTO1.JPG", "cumpleaños 2.jpg"]
    assert (tmp_path / "d" / "cumpleaños 2.jpg").exists() and (orig / "FOTO1.JPG").exists()


def test_borrar_solo_los_viejos(tmp_path):
    orig = tmp_path / "o"; orig.mkdir()
    viejo, nuevo = orig / "viejo.tmp", orig / "nuevo.tmp"
    viejo.write_text("x"); nuevo.write_text("x")
    hace40 = time.time() - 40 * 86400
    os.utime(viejo, (hace40, hace40))
    m = motor(tmp_path, tipo="borrar", filtro={"extensiones": [".tmp"], "mas_antiguo_que_dias": 30})
    assert [r.origen.name for r in m.ejecutar("a", orig, simular=True)] == ["viejo.tmp"]
    assert viejo.exists()
    m.ejecutar("a", orig, simular=False)
    assert not viejo.exists() and nuevo.exists()


def clasificador():
    return Ordenar({"nombre": "o", "descripcion": "d", "tipo": "ordenar",
                    "carpetas": {"sistemas": ["so", "linux", "redes"],
                                 "bases-datos": ["sql", "bases de datos"],
                                 "programacion": ["python"]},
                    "por_extension": {".sql": "bases-datos"}})


@pytest.mark.parametrize("nombre, esperado", [
    ("resolucion_ejercicio.txt", None),             # «so» dentro de «resolucion» NO cuenta
    ("apuntes_SO_tema1.pdf", "sistemas"),           # «so» como palabra sí
    ("Bases de Datos tema 2.pdf", "bases-datos"),   # frase con espacios
    ("consulta.sql", "bases-datos"),                # por extensión
    ("practicas_linux.txt", "sistemas"),
    ("PYTHON-ejercicios.txt", "programacion"),
    ("foto.png", None),
])
def test_ordenar_clasifica_palabras_completas(tmp_path, nombre, esperado):
    f = tmp_path / nombre
    f.write_text("x")
    assert clasificador().clasificar(f) == esperado


def test_ordenar_real_apuntes_de_arquitectura_van_a_sistemas(tmp_path, monkeypatch):
    """Caso real: «UD-01-ARQUITECTURA VON NEUMANN.pdf» iba a programación porque solo
    reconocía «funció» en el texto. Con el acciones.json del repo debe ir a sistemas."""
    config = json.loads((Path(__file__).parent.parent / "acciones.json").read_text(encoding="utf-8"))
    ordenar = Ordenar(next(a for a in config["acciones"] if a["tipo"] == "ordenar"))
    texto = ("Unitat 2 Arquitectura d'ordinadors. Unitat central de procés (UCP). "
             "Connexió amb la CPU. Unitat de E/S: funcions. L'aportació de Von Neumann. Funció.")
    monkeypatch.setattr("tareas.acciones._texto_pdf", lambda ruta: texto)
    f = tmp_path / "UD-01-ARQUITECTURA VON NEUMANN.pdf"
    f.write_bytes(b"%PDF")
    assert ordenar.clasificar(f) == "sistemas"


def test_ordenar_pdf_roto_no_revienta(tmp_path):
    f = tmp_path / "raro.pdf"
    f.write_bytes(b"%PDF-1.4 esto no es un pdf de verdad")
    assert clasificador().clasificar(f) is None


def test_ordenar_mueve_y_deja_sin_clasificar(tmp_path):
    (tmp_path / "linux.txt").write_text("x")
    (tmp_path / "misterio.txt").write_text("x")
    cfg = clasificador().config
    r = Motor([cfg]).ejecutar("o", tmp_path, simular=False)
    estados = {x.origen.name: x.estado for x in r}
    assert estados == {"linux.txt": "hecho", "misterio.txt": "saltado"}
    assert (tmp_path / "sistemas" / "linux.txt").exists()


def test_convertir_webp_sin_duplicar_ni_tocar_original(tmp_path):
    foto(tmp_path / "a.png"); foto(tmp_path / "b.jpg", "JPEG")
    (tmp_path / "falsa.png").write_text("no soy una imagen")
    m = motor(tmp_path, tipo="convertir", filtro={"extensiones": [".png", ".jpg"]})
    r = {x.origen.name: x for x in m.ejecutar("a", tmp_path, simular=False)}
    assert r["a.png"].estado == "hecho" and r["b.jpg"].estado == "hecho"
    assert r["falsa.png"].estado == "saltado" and not (tmp_path / "falsa.webp").exists()
    assert (tmp_path / "a.webp").exists() and (tmp_path / "a.png").exists()
    r2 = {x.origen.name: x for x in m.ejecutar("a", tmp_path, simular=False)}
    assert r2["a.png"].estado == "saltado"  # ya existe el .webp


def test_accion_o_carpeta_inexistente(tmp_path):
    m = motor(tmp_path, tipo="borrar", filtro={"extensiones": [".tmp"]})
    with pytest.raises(TareasError, match="No hay ninguna acción"):
        m.ejecutar("nada", tmp_path, True)
    with pytest.raises(TareasError, match="no existe"):
        m.ejecutar("a", tmp_path / "x", True)


def test_un_fichero_suelto_solo_convierte_ese(tmp_path):  # 12-nov: «mochila ejecutar convertir-webp portada.png»
    foto(tmp_path / "portada.png")
    foto(tmp_path / "otra.jpg", "JPEG")
    m = motor(tmp_path, tipo="convertir", filtro={"extensiones": [".jpg", ".png"]})
    r = m.ejecutar("a", tmp_path / "portada.png", simular=False)
    assert [x.origen.name for x in r] == ["portada.png"] and r[0].estado == "hecho"
    assert (tmp_path / "portada.webp").exists()
    assert not (tmp_path / "otra.webp").exists()  # la otra foto de la carpeta no se toca


def test_un_fichero_que_no_cumple_el_filtro_dice_por_que(tmp_path):
    (tmp_path / "apuntes.pdf").write_text("x", encoding="utf-8")
    m = motor(tmp_path, tipo="convertir", filtro={"extensiones": [".jpg", ".png"]})
    with pytest.raises(TareasError, match=r"«apuntes.pdf» no cumple el filtro de «a» \(solo .jpg, .png\)"):
        m.ejecutar("a", tmp_path / "apuntes.pdf", simular=True)


def test_borrar_un_fichero_suelto_respeta_los_dias_del_filtro(tmp_path):
    reciente = tmp_path / "hoy.tmp"
    reciente.write_text("x", encoding="utf-8")
    m = motor(tmp_path, tipo="borrar", filtro={"extensiones": [".tmp"], "mas_antiguo_que_dias": 30})
    with pytest.raises(TareasError, match="de más de 30 días"):
        m.ejecutar("a", reciente, simular=False)
    assert reciente.exists()  # señalarlo a mano no se salta el filtro


def test_cli_ejecutar_un_fichero_y_ayuda_de_acciones(tmp_path):
    foto(tmp_path / "portada.png")
    foto(tmp_path / "otra.png")
    cfg = tmp_path / "acciones.json"
    cfg.write_text(json.dumps({"version": 1, "acciones": [{
        "nombre": "convertir-webp", "descripcion": "d", "tipo": "convertir",
        "filtro": {"extensiones": [".png"]}}]}), encoding="utf-8")
    runner = CliRunner()
    r = runner.invoke(app, ["--config", str(cfg), "ejecutar", "convertir-webp", str(tmp_path / "portada.png")])
    assert r.exit_code == 0, r.output
    assert (tmp_path / "portada.webp").exists() and not (tmp_path / "otra.webp").exists()
    ayuda = " ".join(runner.invoke(app, ["acciones", "-h"]).output.split())
    assert "mochila ejecutar convertir-webp ~/Descargas/portada.png" in ayuda
    assert "mochila ejecutar -h" in ayuda
    lista = " ".join(runner.invoke(app, ["--config", str(cfg), "acciones"]).output.split())
    assert "Para usar una: mochila ejecutar NOMBRE CARPETA --simular" in lista


def test_fabrica_no_usa_if_por_tipo():
    assert {"mover", "copiar", "renombrar", "borrar", "ordenar", "convertir"} <= set(Accion._registro)


@pytest.mark.sin_perdidas
def test_cli_borrar_pide_confirmacion(tmp_path):
    (tmp_path / "v.tmp").write_text("x")
    os.utime(tmp_path / "v.tmp", (1_600_000_000, 1_600_000_000))
    cfg = tmp_path / "acciones.json"
    cfg.write_text(json.dumps({"version": 1, "acciones": [
        {"nombre": "limpiar", "descripcion": "d", "tipo": "borrar",
         "filtro": {"extensiones": [".tmp"]}}]}), encoding="utf-8")
    run = CliRunner()
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "limpiar", str(tmp_path)], input="n\n")
    assert r.exit_code != 0 and (tmp_path / "v.tmp").exists()
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "limpiar", str(tmp_path), "--simular"])
    assert r.exit_code == 0 and (tmp_path / "v.tmp").exists() and "SIMULACIÓN" in r.output
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "limpiar", str(tmp_path)], input="s\n")
    assert r.exit_code == 0 and not (tmp_path / "v.tmp").exists()


@pytest.mark.sin_traza
def test_cli_errores_sin_traza(tmp_path):
    cfg = tmp_path / "a.json"
    cfg.write_text(json.dumps({"version": 1, "acciones": [
        {"nombre": "m", "descripcion": "d", "tipo": "mover", "destino": "x"}]}), encoding="utf-8")
    run = CliRunner()
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "nada", str(tmp_path)])
    assert r.exit_code == 1 and "Traceback" not in r.output
    r = run.invoke(app, ["listar", str(tmp_path / "no-existe")])
    assert r.exit_code == 1


def test_ordenar_el_nombre_de_la_carpeta_tambien_cuenta(tmp_path):
    f = tmp_path / "apuntes bases datos.txt"
    f.write_text("x")
    o = Ordenar({"nombre": "o", "descripcion": "d", "tipo": "ordenar",
                 "carpetas": {"bases-datos": ["sql"]}})
    assert o.clasificar(f) == "bases-datos"


def test_cli_ordenar_con_confirmar_muestra_tabla_y_cuenta_solo_los_que_se_mueven(tmp_path):
    (tmp_path / "linux.txt").write_text("x"); (tmp_path / "misterio.txt").write_text("x")
    cfg = tmp_path / "a.json"
    cfg.write_text(json.dumps({"version": 1, "acciones": [
        {"nombre": "o", "descripcion": "d", "tipo": "ordenar", "confirmar": True,
         "carpetas": {"sistemas": ["linux"]}}]}), encoding="utf-8")
    run = CliRunner()
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "o", str(tmp_path)], input="n\n")
    assert r.exit_code != 0 and (tmp_path / "linux.txt").exists() and "1 fichero(s)" in r.output
    r = run.invoke(app, ["--config", str(cfg), "ejecutar", "o", str(tmp_path)], input="si\n")
    assert r.exit_code == 0 and (tmp_path / "sistemas" / "linux.txt").exists()


# ---------- ordenar al almacén y mochila sync al acabar ----------
@pytest.fixture
def al_almacen(tmp_path, monkeypatch):
    """Descargas con dos apuntes, un almacén de mentira (sin git) y una acción con «al_almacen»."""
    descargas = tmp_path / "Downloads"
    descargas.mkdir()
    (descargas / "linux tema 1.pdf").write_bytes(b"x")
    (descargas / "apuntes sql.txt").write_text("select 1", encoding="utf-8")
    (descargas / "misterio.txt").write_text("x", encoding="utf-8")
    almacen = tmp_path / "DAM-almacen"
    (almacen / "asignaturas" / "sistemas").mkdir(parents=True)  # bases-datos no está en el almacén
    (almacen / ".git").mkdir()  # parece un repositorio (sync es de mentira): si no, no ofrece mochila sync
    monkeypatch.setenv("MOCHILA_ALMACEN", str(almacen))
    cfg = tmp_path / "a.json"
    cfg.write_text(json.dumps({"version": 1, "acciones": [
        {"nombre": "ordenar", "descripcion": "d", "tipo": "ordenar", "al_almacen": True, "confirmar": True,
         "carpetas": {"sistemas": ["linux"], "bases-datos": ["sql"]}}]}), encoding="utf-8")
    llamadas = []

    def sync_falso(self, asignatura, mensaje, integrar=False, simular=False):
        llamadas.append((self.ruta, asignatura, mensaje))
        from tareas.sincronizar import InformeSync
        return InformeSync("subido", [f"Subido a GitHub: «[sync]: {mensaje}»."])

    monkeypatch.setattr("tareas.sincronizar.Almacen.sincronizar", sync_falso)
    monkeypatch.setattr("tareas.cli.consola.width", 300)  # que la tabla no parta las rutas largas de tmp_path
    return descargas, almacen, cfg, llamadas


def test_ordenar_al_almacen_simular(al_almacen):
    descargas, almacen, cfg, llamadas = al_almacen
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas), "--simular"])
    assert r.exit_code == 0, r.output
    assert "DAM-almacen" in r.output and "no tiene carpeta en tu almacén" in r.output
    assert (descargas / "linux tema 1.pdf").exists() and not llamadas


def test_ordenar_al_almacen_y_no_sincroniza(al_almacen):
    descargas, almacen, cfg, llamadas = al_almacen
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas)], input="s\nn\n")
    assert r.exit_code == 0, r.output
    assert (almacen / "asignaturas" / "sistemas" / "UD01" / "linux tema 1.pdf").exists()
    assert (descargas / "apuntes sql.txt").exists()  # su asignatura no está en el almacén: no se inventa
    assert not (almacen / "asignaturas" / "bases-datos").exists()
    assert "mochila sync" in r.output and "Cuando quieras" in r.output and not llamadas


def test_ordenar_al_almacen_y_sincroniza(al_almacen):
    descargas, almacen, cfg, llamadas = al_almacen
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas)], input="s\ns\n")
    assert r.exit_code == 0, r.output
    assert llamadas == [(almacen, None, "ordenar: 1 apunte(s) nuevo(s)")]
    assert "Subido a GitHub" in r.output


def test_ordenar_al_almacen_con_si_no_pregunta_ni_sincroniza(al_almacen):
    descargas, almacen, cfg, llamadas = al_almacen
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas), "--si"])
    assert r.exit_code == 0, r.output
    assert (almacen / "asignaturas" / "sistemas" / "UD01" / "linux tema 1.pdf").exists()
    assert "mochila sync" in r.output and not llamadas


def test_ordenar_al_almacen_sin_almacen(al_almacen, tmp_path, monkeypatch):
    descargas, almacen, cfg, llamadas = al_almacen
    monkeypatch.setenv("MOCHILA_ALMACEN", str(tmp_path / "no-esta"))
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas), "--si"])
    assert r.exit_code == 1 and "mochila crear-almacen" in " ".join(r.output.split())
    assert (descargas / "linux tema 1.pdf").exists()


# ---------- plan B de ordenar: lo que no es de ninguna asignatura, a POR-TIPO ----------
@pytest.mark.parametrize("nombre, destino", [
    ("foto playa.png", "IMAGENES"),
    ("factura luz.pdf", "DOCUMENTOS"),
    ("fotos.zip", "COMPRIMIDOS"),
    ("setup.exe", "INSTALADORES"),
    ("red casa.pkt", "REDES"),
    ("disco.vdi", "OTROS"),        # máquinas virtuales: no hay carpeta propia en POR-TIPO
    ("raro.xyz", "OTROS"),
    ("apuntes linux.pdf", None),   # es de una asignatura: no va por tipo
])
def test_ordenar_por_tipo(tmp_path, nombre, destino):
    origen = tmp_path / "Downloads"
    origen.mkdir()
    (tmp_path / "POR-TIPO").mkdir()  # el plan B solo va a una carpeta que ya existe (issue #53)
    f = origen / nombre
    f.write_bytes(b"x")
    o = Ordenar({"nombre": "o", "descripcion": "d", "tipo": "ordenar", "por_tipo": str(tmp_path / "POR-TIPO"),
                 "carpetas": {"sistemas": ["linux"]}})
    r = o.aplicar(f, 1, simular=True)
    if destino is None:
        assert r.destino == origen / "sistemas" / nombre and r.nota == ""
    else:
        assert r.destino == tmp_path / "POR-TIPO" / destino / nombre and r.nota == "por tipo"


def test_ordenar_por_tipo_no_crea_esa_carpeta_si_no_la_tienes(tmp_path):  # issue #53, punto 4
    origen = tmp_path / "Downloads"
    origen.mkdir()
    f = origen / "programacion-arrays.pdf"
    f.write_bytes(b"x")
    o = Ordenar({"nombre": "o", "descripcion": "d", "tipo": "ordenar", "por_tipo": str(tmp_path / "Datos" / "POR-TIPO"),
                 "carpetas": {"sistemas": ["linux"]}})
    r = o.aplicar(f, 1, simular=False)
    assert r.estado == "saltado" and "se queda aquí" in r.nota
    assert f.exists() and not (tmp_path / "Datos").exists()


@pytest.mark.parametrize("nombre", ["desktop.ini", "Thumbs.db", "linux.iso.crdownload", "linux.part",
                                    "~$apuntes linux.docx", ".oculto linux"])
def test_ordenar_nunca_mueve_ficheros_del_sistema_ni_a_medias(tmp_path, nombre):
    f = tmp_path / nombre
    f.write_bytes(b"x")
    o = Ordenar({"nombre": "o", "descripcion": "d", "tipo": "ordenar", "por_tipo": str(tmp_path / "P"),
                 "carpetas": {"sistemas": ["linux"]}})
    r = o.aplicar(f, 1, simular=False)
    assert r.estado == "saltado" and f.exists()


def test_ordenar_al_almacen_y_por_tipo(al_almacen, tmp_path):
    descargas, almacen, cfg, llamadas = al_almacen
    datos = json.loads(cfg.read_text(encoding="utf-8"))
    datos["acciones"][0]["por_tipo"] = str(tmp_path / "Datos" / "POR-TIPO")
    (tmp_path / "Datos" / "POR-TIPO").mkdir(parents=True)
    cfg.write_text(json.dumps(datos), encoding="utf-8")
    (descargas / "desktop.ini").write_text("x", encoding="utf-8")
    r = CliRunner().invoke(app, ["--config", str(cfg), "ejecutar", "ordenar", str(descargas)], input="s\ns\n")
    assert r.exit_code == 0, r.output
    assert (almacen / "asignaturas" / "sistemas" / "UD01" / "linux tema 1.pdf").exists()
    assert (tmp_path / "Datos" / "POR-TIPO" / "DOCUMENTOS" / "misterio.txt").exists()
    assert (descargas / "desktop.ini").exists()
    # mochila sync solo cuenta lo que ha entrado en el almacén
    assert llamadas == [(almacen, None, "ordenar: 1 apunte(s) nuevo(s)")]
