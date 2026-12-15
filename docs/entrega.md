# Entrega 2 · CLI: dónde está cada cosa

Guía para quien corrige: cada punto de la rúbrica y de las listas de la
[Sesión 4](https://aulaenlanube.com/programacion-ia/cli/sesion-04/), con el fichero o la orden que lo
demuestra. Revisada el 24-nov-2026, con la versión **1.2.0**, al día el 25-nov con la **1.2.1** y el 26-nov con la **1.2.2**, la **1.3.0** y la **1.3.1**, y el 30-nov con la **1.3.2** (las mejoras que propuso la corrección). Repasada el 15-dic para la
revisión de la nota: [La corrección y qué se ha hecho](#la-corrección-990-y-qué-se-ha-hecho).

- **Repo:** https://github.com/gabi37smx/Terminal_CLI (rama `main`)
- **Comando:** `mochila` (el paquete Python es `tareas`, y `tareas` también funciona como comando:
  es el mismo programa; por qué cambió de nombre en [ADR-0006](adr/0006-nombre-mochila.md)).
- **Etiquetas y releases:** `v1.0.0` (la que pide la Sesión 4), `v1.0.1`, `v1.1.0`, `v1.2.0`, `v1.2.1`, `v1.2.2`, `v1.3.0`, `v1.3.1` y `v1.3.2`.
  Qué trae cada una: [CHANGELOG.md](../CHANGELOG.md).
- **Todas las PR e issues, por versión:** [historial-pr.md](historial-pr.md).
- **Qué le pedí a la IA y qué le corregí:** [prompts.md](prompts.md).
- **Estado y lo que falta:** [punto_actual.md](../punto_actual.md).

## La corrección (9,90) y qué se ha hecho

La corrección del 30-nov (modelo del centro 9,80 y Claude Opus 10) dejaba tres áreas de mejora, tres
siguientes pasos y una décima perdida en «Instalación, documentación y proceso». Cada punto, con lo que
se hizo y dónde comprobarlo:

| La corrección decía | Qué se ha hecho | Dónde se comprueba |
|---|---|---|
| **Diseño:** `cli.py` tiene 2122 líneas y mezcla muchos comandos; partirlo en sub-apps de Typer (`app.add_typer`) por grupo | `cli.py` se queda en el arranque y la ayuda (376 líneas) y los comandos van en `src/tareas/comandos/`, un módulo por grupo (el mayor, 494 líneas), unidos con `app.add_typer`. Ningún comando cambia de nombre y la ayuda de los 22 sale idéntica (comparada con `diff`) | PR [#82](https://github.com/gabi37smx/Terminal_CLI/pull/82), [ADR-0008](adr/0008-cli-por-grupos.md) y [tests/test_estructura.py](../tests/test_estructura.py), que falla si un fichero de la interfaz pasa de 600 líneas |
| **Pruebas:** con unos 476 tests es difícil saber cuáles son los esenciales; marcarlos con `@pytest.mark` y documentar qué garantiza cada grupo | Cinco marcas, una por garantía (`simular`, `config_rota`, `sin_ia`, `sin_perdidas`, `sin_traza`), y `clave` para todas: `uv run pytest -m clave` (63 pruebas, unos 10 s). `--strict-markers` no deja escribir mal una marca | PR [#83](https://github.com/gabi37smx/Terminal_CLI/pull/83), [pyproject.toml](../pyproject.toml) y [README · Pruebas clave](../README.md#pruebas-clave-qué-garantiza-cada-grupo) |
| **Robustez:** los códigos de salida 1 a 4 están repartidos por el código; constantes en `errores.py` y la tabla en `docs/comandos.md` | `SALIDA_BIEN`, `SALIDA_FALLO`, `SALIDA_USO`, `SALIDA_CONFIG` y `SALIDA_SIN_IA` en `errores.py`; ningún comando usa ya un número suelto. La tabla lleva la constante y una orden de ejemplo de cada código, y una prueba comprueba que tabla y código dicen lo mismo | PR [#81](https://github.com/gabi37smx/Terminal_CLI/pull/81), [errores.py](../src/tareas/errores.py), [comandos.md · Códigos de salida](comandos.md#10-códigos-de-salida) y [tests/test_codigos_salida.py](../tests/test_codigos_salida.py) |
| **Siguiente paso:** medir la cobertura con pytest-cov en el CI y publicarla en el README | GitHub Actions la mide en cada push en los tres sistemas, deja la tabla en el resumen de la ejecución y falla si baja del 90 %. En el README: **93 %** | [pruebas.yml](../.github/workflows/pruebas.yml), [README · Cobertura](../README.md#cobertura) |
| **Siguiente paso:** preparar la explicación de 3 o 4 tests clave (simular = real, JSON roto, IA sin clave) | Esas tres y una cuarta (nunca se pisa un fichero), aserción por aserción: qué asegura cada `assert` y qué cambio la pondría en rojo | [Cuatro pruebas clave, aserción por aserción](#cuatro-pruebas-clave-aserción-por-aserción) |
| **Siguiente paso:** refactorizar `cli.py` sin cambiar el comportamiento, con los tests como red | Las 723 pruebas que había pasaron sin tocar ninguna después de partirlo | ADR-0008, «Consecuencias» |
| **Proceso (0,90 de 1):** el script del centro vio *PRs=0 y ramas=1* porque las ramas se borraban al fusionar | Las 74 PR se hicieron cada una en su rama y siguen en GitHub, cerradas y fusionadas. **Las 74 ramas se han vuelto a publicar** (15-dic) en el último commit de cada PR, sin cambiar nada: ahora el repo tiene 75 ramas (`feature/…`, `arreglo/…`, `docs/…`, `release-…`). A partir de ahora no se borran al fusionar | [Ramas](https://github.com/gabi37smx/Terminal_CLI/branches/all), [PR cerradas](https://github.com/gabi37smx/Terminal_CLI/pulls?q=is%3Apr+is%3Aclosed) y [historial-pr.md](historial-pr.md) |

## Requisitos mínimos

| Mínimo | Dónde se ve |
|---|---|
| Se instala siguiendo el README y `--help` funciona | [README · En una orden](../README.md#en-una-orden-si-ya-tienes-uv): `uv tool install git+https://github.com/gabi37smx/Terminal_CLI@v1.3.2` y `mochila --help`. Con el instalador: `bash instalar.sh` o `instalar.cmd`. Probado en un Ubuntu recién instalado (issues #17-#22) y en una VM con Windows 11 limpia (#53). |
| Al menos 3 acciones propias en `acciones.json` | [acciones.json](../acciones.json) tiene **10** (una de ellas, `repasar-carpeta`, combina cuatro); `mochila validar` → 10 válidas; `mochila acciones` las lista. |
| Ningún secreto en el repo ni en su historial | `.env` en [.gitignore](../.gitignore) desde el primer commit con código; solo se sube [.env.example](../.env.example) con los nombres. `mochila scan-secrets --historial` sale limpio. Hook antes de cada commit (`mochila instalar-hook`). |
| Historial git real (mínimo 10 commits) | 250 commits y 74 PR fusionadas, cada una en su rama (las 74 ramas siguen en GitHub): `git log --oneline` y [historial-pr.md](historial-pr.md). |

## Rúbrica

### Acciones predefinidas funcionando (20)

- 10 acciones de 10 tipos: `ordenar` (ordenar), `limpiar-temporales` (borrar), `convertir-webp`
  (convertir), `renombrar-capturas` (renombrar), `copiar-entregas` (copiar), `mover-zips` (mover), y con IA
  `resumir-tema` (resumir), `nombrar-descargas` (renombrar-ia) y `clasificar-asignatura` (clasificar).
- **Combinables** (1.3.0): `repasar-carpeta` es de tipo `secuencia` y ejecuta seguidas
  `limpiar-temporales → renombrar-capturas → convertir-webp → mover-zips`. Cada paso ve lo que dejó el
  anterior, pregunta como siempre y, si uno falla, los demás no se ejecutan. Una combinación nueva es
  editar el JSON: [ADR-0007](adr/0007-acciones-combinables.md) y
  [tests/test_secuencia.py](../tests/test_secuencia.py). Pruébala con `mochila ejecutar repasar-carpeta --simular`.
- Todas tienen `--simular`; las que mueven o borran preguntan antes (`--si` para no preguntar). Nunca
  sobrescriben: si el destino existe, crean `nombre (1).ext`.
- **Sin efectos sorpresa con el destino** (1.3.1): un `destino` relativo, como el `comprimidos` de
  `mover-zips`, se queda dentro de la carpeta que le pasas; uno con `~` es fijo y la tabla de `--simular`
  lo enseña. Pruebas: `test_destino_relativo_va_dentro_de_la_carpeta_y_no_donde_esta_la_terminal` en
  [tests/test_acciones.py](../tests/test_acciones.py).
- Una prueba comprueba que **lo que dice `--simular` es lo que pasa de verdad** en los seis tipos sin IA:
  [tests/test_simular_igual_que_real.py](../tests/test_simular_igual_que_real.py).
- Probadas de verdad (no solo simuladas): entradas del 11-nov y del 19-nov en [prompts.md](prompts.md).

### Configuración externa: `acciones.json` (15)

- Añadir una acción es editar el JSON, sin tocar el código: [ADR-0001](adr/0001-configuracion-externa.md).
- [src/tareas/config.py](../src/tareas/config.py) lo valida todo **antes** de tocar ningún fichero (tipo
  inexistente, destino vacío, sin descripción, regex rota, nombre repetido, JSON roto con su línea).
- Esquema explicado en el [README](../README.md#esquema-de-accionesjson). Skill y comando de OpenCode
  para crear acciones: `.opencode/skills/acciones-json/` y `.opencode/commands/nueva-accion.md`.

### Capa IA, secretos y modo sin red (15)

- 3 acciones con IA (arriba). La IA va detrás de una interfaz, `ProveedorIA`, con dos proveedores: el
  servidor del centro y los modelos gratis de OpenCode ([ADR-0002](adr/0002-proveedor-ia.md),
  [ADR-0004](adr/0004-ia-gratis-opencode.md), [src/tareas/ia.py](../src/tareas/ia.py)).
- La clave solo está en variables de entorno o en `.env` (ignorado): `CENTRO_IA_URL`, `CENTRO_IA_KEY`,
  `CENTRO_IA_CA`.
- Sin clave o sin red: `IANoDisponible`, **código de salida 4**, un mensaje que dice qué hacer y
  «Las acciones sin IA siguen funcionando». `mochila comprobar-ia` lo prueba. Probado en clase
  rompiéndolo a propósito (sin clave, URL mala, clave mala y sin certificado → `echo $?` da 4): entrada
  del 19-nov en [prompts.md](prompts.md). Vuelto a probar el 25-nov desde mi portátil con Windows:
  «Hola» en 0,2 s, y con una clave falsa, «responde 401: la clave no es válida» (entrada del 25-nov).

### Robustez: excepciones y entradas erróneas (15)

- Excepciones propias en [src/tareas/errores.py](../src/tareas/errores.py): `TareasError`, `ConfigError`,
  `AccionNoValida`, `GitError` e `IANoDisponible`.
- Códigos de salida, como constantes de `errores.py` (1.3.2): 0 `SALIDA_BIEN` · 1 `SALIDA_FALLO` (acción que
  no existe o fallo de una acción) · 2 `SALIDA_USO` (opción que no existe, en español) · 3 `SALIDA_CONFIG`
  (`acciones.json` mal, con la línea, sin traza) · 4 `SALIDA_SIN_IA`. La tabla con un ejemplo de cada uno, en
  [comandos.md](comandos.md#10-códigos-de-salida), y `tests/test_codigos_salida.py` comprueba que coinciden.
- Ningún error previsible enseña un `Traceback`: entrada «Repaso de los errores amables» (13-nov) en
  [prompts.md](prompts.md), con 26 errores provocados.

### Pruebas y calidad (15)

- `uv run pytest` → **726 pruebas que pasan** (15-dic, 1.3.2; y 1 que se salta según el sistema: hay pruebas solo de Windows o que necesitan permisos). Las de la Sesión 4 están en
  [conftest.py](../tests/conftest.py), [test_config.py](../tests/test_config.py),
  [test_acciones.py](../tests/test_acciones.py), [test_ia.py](../tests/test_ia.py) y
  [test_cli.py](../tests/test_cli.py) (códigos 0 a 4 con `CliRunner`: `test_codigo_0_…` a `test_codigo_4_…`).
- Ninguna prueba toca carpetas reales ni llama a la IA: la fixture `aislado` (autouse) pone el directorio,
  `HOME` y `USERPROFILE` en `tmp_path` y borra las variables `CENTRO_IA_*`; la IA se prueba con
  `ProveedorFalso`.
- Camino feliz y casos feos con `parametrize` (tipo inexistente, destino vacío, sin descripción, regex
  rota, JSON roto, fichero que no existe...).
- **Roto a propósito:** en `Mover.aplicar` cambié `if not simular:` por `if True:` y falló
  `test_simular_no_toca_nada_ni_crea_carpetas`; con `resumir` preguntando al modelo en `--simular` fallaron
  2 pruebas. Restaurado con `git restore` ([prompts.md](prompts.md), Sesión 3 y Sesión 4).
- GitHub Actions en Ubuntu, Windows y macOS en cada push y PR:
  [.github/workflows/pruebas.yml](../.github/workflows/pruebas.yml) (explicado línea a línea). Pestaña
  **Actions** del repo: en verde.
- Cobertura: `uv run pytest --cov` → **93 %** del código (medida el 30-nov). GitHub Actions la mide en cada push y falla si baja del 90 % (README, «Cobertura»).
- Pruebas clave: 5 marcas, una por garantía (`uv run pytest -m clave`, 63 pruebas); qué asegura cada grupo, en el README («Pruebas clave»).

### Diseño en clases y módulos (10)

- Interfaz: [cli.py](../src/tareas/cli.py) (punto de entrada: arranque, ayuda, `version` y `help`) y
  [comandos/](../src/tareas/comandos/), un módulo por grupo de la ayuda que solo recoge opciones, llama al
  motor y pinta. Antes era un solo `cli.py` de 2122 líneas; se partió sin cambiar ningún comando
  ([ADR-0008](adr/0008-cli-por-grupos.md)).
- Motor: [motor.py](../src/tareas/motor.py) (busca los ficheros, aplica el filtro y llama a la acción).
- Acciones: [acciones.py](../src/tareas/acciones.py), una clase base `Accion` con una subclase por tipo
  (`Mover`, `Copiar`, `Renombrar`, `Borrar`, `Ordenar`, `Convertir`) y `AccionIA` para las de IA
  (`Resumir`, `RenombrarIA`, `Clasificar`).
- Proveedor de IA: [ia.py](../src/tareas/ia.py) (`ProveedorIA` → `ProveedorCentro`, `ProveedorOpenCode`).
- Configuración: [config.py](../src/tareas/config.py). Errores: [errores.py](../src/tareas/errores.py).
  Lo demás (almacén, seguridad, proyectos) en su propio módulo: lista en [AGENTS.md](../AGENTS.md).

### Instalación, documentación y proceso (10)

- Instalación en una orden (`uv tool install git+…@v1.3.2`), primeros pasos, IA opcional y
  desinstalación: [README](../README.md).
- `pyproject.toml` y `src/tareas/__init__.py` con la misma versión (una prueba lo comprueba);
  `mochila version` la enseña.
- [CHANGELOG.md](../CHANGELOG.md) en formato Keep a Changelog, revisado a mano. El borrador que hizo la IA
  está tal cual en [changelog-borrador.md](changelog-borrador.md), y en [prompts.md](prompts.md) (19-nov)
  apunto en qué se equivocó.
- Rama `release-1.0` con su PR (#16), etiqueta `v1.0.0` y su release; después `release-1.1` (#48) y
  `release-1.2`, `release-1.2.1`, `release-1.2.2`, `release-1.3.0`, `release-1.3.1` y `release-1.3.2`.
- Revisor con `opencode run`: [scripts/revisar.sh](../scripts/revisar.sh) (agente de solo lectura
  `.opencode/agents/revisor.md`, permisos exactos en [opencode.json](../opencode.json), máximo 180 s,
  sale con 0 solo si dice `VEREDICTO: OK`). Resultados reales en [prompts.md](prompts.md) (17 y 19-nov).
- Instalación en otros equipos e issues: #17-#22 (Ubuntu recién instalado), #46 (un compañero de DAW en
  Windows 11 LTSC) y #53 (VM con Windows 11 limpio, siguiendo solo el README como alumno de 1º de ASIR; la hice yo).
  Cada fallo con su issue, arreglado con «Closes #N» y publicado en una versión. Y la de otra persona
  de verdad (25 y 26-nov): un amigo, en su portátil con Windows 10 y **con su cuenta de GitHub**, abrió
  él sus issues (#69, #70 y #71), arreglados y publicados en la 1.2.2. Qué probó y con qué
  resultado: [prompts.md](prompts.md) (entrada del 25 y 26-nov).
- ADR: [0001](adr/0001-configuracion-externa.md) a [0008](adr/0008-cli-por-grupos.md). La spec: [spec.md](spec.md).

## Las preguntas de la defensa: dónde está la respuesta

| Pregunta | Dónde |
|---|---|
| Por qué las acciones viven en un JSON | [ADR-0001](adr/0001-configuracion-externa.md) |
| Qué viaja por la red en una acción con IA | [ADR-0002](adr/0002-proveedor-ia.md) y [ia.py](../src/tareas/ia.py): las instrucciones de la acción y el texto del documento (recortado y entre `<documento>`), nunca el fichero entero; la clave va en la cabecera `Authorization`, por HTTPS |
| Qué pasa sin red | Código 4 y mensaje claro: `test_codigo_4_ia_sin_clave_y_las_demas_siguen` en [test_cli.py](../tests/test_cli.py) |
| Qué comprueba una prueba y qué cambio la pondría en rojo | `test_simular_no_toca_nada_ni_crea_carpetas` en [test_acciones.py](../tests/test_acciones.py): quitar el `if not simular:` de `Mover.aplicar` |
| Por qué un proveedor falso en las pruebas | Las pruebas no pueden depender de la red ni gastar llamadas, y tienen que dar siempre lo mismo: `ProveedorFalso` en [conftest.py](../tests/conftest.py) |
| Qué corregí del trabajo del agente | [prompts.md](prompts.md): cada entrada tiene «Qué corregí» y «Qué aprendí» |

## Cuatro pruebas clave, aserción por aserción

Lo que la corrección no podía comprobar por escrito: que sé qué asegura cada `assert` y qué cambio en el
código lo pondría en rojo. Todas trabajan en `tmp_path` (nunca en carpetas reales) y se lanzan con
`uv run pytest -m clave`.

### 1. Simular = real · `test_lo_que_simula_es_lo_que_hace`

[tests/test_simular_igual_que_real.py](../tests/test_simular_igual_que_real.py), marca `simular`. Se
repite para los seis tipos sin IA (`mover`, `copiar`, `renombrar`, `borrar`, `convertir`, `ordenar`):
prepara dos carpetas iguales, ejecuta la misma acción en una con `simular=True` y en la otra de verdad.

| Aserción | Qué asegura | Qué cambio la pone en rojo |
|---|---|---|
| `assert simulado` | Que la acción ha elegido algún fichero; si no, la prueba pasaría sin probar nada | Un filtro que no coge nada en `CASOS` |
| `arbol(base_sim) == antes` | `--simular` no crea, mueve ni borra nada | Quitar el `if not simular:` de `Mover.aplicar` |
| `estado in ("simulado", "saltado")` en lo simulado | La simulación nunca dice «hecho» | Devolver `"hecho"` también al simular (además, una `assert` de `acciones.py` lo impide) |
| `estado in ("hecho", "saltado")` en lo real | De verdad no hay ningún error | Un fallo al copiar o mover que devuelva `"error"` |
| `resumen(simulado) == resumen(real)` | Mismos ficheros, mismos destinos y mismos saltados: lo que enseña la tabla de `--simular` es lo que pasa | Calcular el destino de forma distinta al simular (por ejemplo, sin el «(1)» de las colisiones) |
| `r.destino.is_file()` | Cada fichero está donde dijo la simulación | Que la acción real escriba en otra carpeta |
| `imagen.format == "WEBP"` / `read_bytes() == …` | El fichero de destino está entero: es un WebP de verdad o el mismo contenido que el original | Copiar un fichero vacío o cortado |
| `r.origen.exists() != mueve` | Lo que mueve, renombra o borra ya no está; lo que copia o convierte sigue en su sitio | Que `copiar` borre el original, o que `mover` lo deje |

### 2. JSON roto · `test_json_roto_dice_linea_y_columna`

[tests/test_config.py](../tests/test_config.py), marca `config_rota`. Carga un `acciones.json` con una
coma de más (`{"version": 1, "acciones": [],}`).

| Aserción | Qué asegura | Qué cambio la pone en rojo |
|---|---|---|
| `pytest.raises(ConfigError, match=r"línea \d+, columna \d+")` | Un JSON roto no sale como `json.JSONDecodeError` con traza, sino como nuestra `ConfigError` (código 3), y el mensaje dice dónde está el fallo | Quitar el `try/except json.JSONDecodeError` de `config.cargar`, o no poner `e.lineno` y `e.colno` en el mensaje |

### 3. IA sin clave · `test_codigo_4_ia_sin_clave_y_las_demas_siguen`

[tests/test_cli.py](../tests/test_cli.py), marca `sin_ia`. Ejecuta `resumir-tema` con `CliRunner` sin
`CENTRO_IA_*` (la fixture `aislado` las borra), como haría un usuario que no ha configurado la IA.

| Aserción | Qué asegura | Qué cambio la pone en rojo |
|---|---|---|
| `r.exit_code == 4` | Sin IA sale con `SALIDA_SIN_IA`, distinto de un JSON mal (3) o un uso incorrecto (2) | Darle a `IANoDisponible` otro `codigo_salida` en `errores.py`, o que no herede de `TareasError` y no se capture |
| `"Las acciones sin IA siguen funcionando" in salida` | El mensaje dice qué pasa y que lo demás sí funciona | Cambiar o quitar ese texto del mensaje |
| `"Traceback" not in salida` | Ningún error previsible enseña una traza de Python | Quitar el decorador `@controlar_errores` del comando `ejecutar` (`comandos/ficheros.py`) |

### 4. Nunca se pierde un fichero · `test_nunca_sobrescribe`

[tests/test_acciones.py](../tests/test_acciones.py), marca `sin_perdidas`. En la carpeta de destino ya
hay un `factura.pdf` distinto del que se va a mover.

| Aserción | Qué asegura | Qué cambio la pone en rojo |
|---|---|---|
| `factura.pdf` sigue diciendo «la factura que ya tenía» | El fichero que ya estaba no se pisa | En `Mover.aplicar`, mover a `carpeta / fichero.name` en vez de a `destino_libre(...)` |
| `factura (1).pdf` tiene el contenido del que se movió | El que llega no se pierde: se guarda con «(1)» | No crear el nombre libre, o perder el contenido al moverlo |
