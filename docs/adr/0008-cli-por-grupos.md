# ADR-0008: Partir cli.py en un módulo por grupo de comandos

- Estado: aceptada
- Fecha: 2026-11-30
- Autor: Gabriel Vidal Badia

## Contexto

La corrección del profesor (nota 9,90) señala una sola pega de diseño: `cli.py` tenía **2122 líneas**
y mezclaba los 22 comandos, sus funciones de pintar y preguntar, los ejemplos de la ayuda y el arranque
de Typer. Para cambiar `sync` había que moverse entre código de `configurar`, `doctor` o `test-links`.
La propuesta: partirlo en sub-apps de Typer (`app.add_typer`) por grupo.

La condición es no cambiar nada de lo que ve el usuario: los README, las chuletas, `docs/comandos.md`,
el TAB y la costumbre de los compañeros usan `mochila sync`, `mochila ejecutar`, etc.

## Decisión

Un paquete `src/tareas/comandos/` con **un módulo por grupo de la ayuda** (el mismo reparto que enseña
`mochila` a secas, la lista `GRUPOS`):

| Módulo | Comandos |
|---|---|
| `ficheros.py` | configurar, listar, validar, acciones, ejecutar |
| `ia.py` | configurar-ia, comprobar-ia |
| `almacen.py` | crear-almacen, status, sync |
| `seguridad.py` | scan-secrets, instalar-hook |
| `proyectos.py` | doctor, pendientes, entregar |
| `datos.py` | inventario, duplicados, readme |
| `web.py` | test-links, check-headers |
| `comun.py` | lo compartido: consola, `controlar_errores`, `preguntar`/`confirmar`, `registrador` |
| `textos.py` | los textos de la ayuda: `EJEMPLOS`, `GRUPOS`, primeros pasos, trucos |

- Cada módulo tiene su `grupo = typer.Typer()` y su `@comando = registrador(grupo)`.
- `cli.py` (377 líneas) se queda con el arranque (UTF-8, Typer en español, comillas metidas de
  PowerShell, TAB), la ayuda, `version` y `help`, y une los grupos con **`app.add_typer(grupo)` sin
  nombre**: así Typer pone sus comandos directamente en la app, sin prefijo.
- Las funciones que usa otro grupo pasan a ser públicas (sin `_`): `abrir_almacen`, `pintar_sync` y
  `crear_almacen` (las usa `ficheros.py`), `pintar_hallazgos` (la usa `proyectos.py`).
- Se movieron las funciones enteras, sin reescribirlas (con un script que corta `cli.py` por funciones).

## Alternativas consideradas

1. **Sub-apps con nombre: `app.add_typer(almacen, name="almacen")`.**
   - A favor: es el ejemplo típico de la documentación de Typer y la ayuda queda por grupos.
   - En contra: todos los comandos cambian (`mochila sync` pasaría a `mochila almacen sync`): rompe los
     README, las chuletas, el TAB, los scripts de instalación y la costumbre de quien ya lo usa. Sería
     una 2.0.0 para nada: la ayuda ya sale por grupos.
2. **Dejarlo como estaba.**
   - A favor: cero riesgo.
   - En contra: es lo único que hoy cuesta mantener, y cada comando nuevo lo haría crecer.
3. **Un módulo por comando (22 ficheros).**
   - A favor: ficheros muy pequeños.
   - En contra: muchos comparten funciones con los de su grupo (`status` y `sync`, `doctor` y
     `entregar`...); habría que importarlas de un lado a otro.

## Consecuencias

- Positivas: el fichero más grande de la interfaz pasa de 2122 a unas 490 líneas; para tocar `sync`
  solo hay que abrir `comandos/almacen.py`. Un comando nuevo va en el módulo de su grupo.
- **Comprobado que no cambia nada:** las 723 pruebas siguen pasando sin tocar ninguna, y la ayuda de
  los 22 comandos (`mochila COMANDO -h` y `mochila help COMANDO`, 1608 líneas) sale idéntica antes y
  después (comparada con `diff`).
- `tests/test_estructura.py` vigila que cada comando siga en el módulo de su grupo, que se llamen igual
  que en la 1.3.1 y que ningún fichero de la interfaz pase de 600 líneas.
- Negativa: `cli.py` vuelve a exportar `consola`, `preguntar`, `EJEMPLOS`... porque las pruebas los
  usan como `cli.consola`; si algún día se quitan, hay que cambiar esas pruebas.
