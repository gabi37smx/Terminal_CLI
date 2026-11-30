"""Los comandos de mochila, un módulo por cada grupo de la ayuda (los que enseña «mochila» a secas).

  ficheros.py   listar, validar, acciones, ejecutar, configurar
  ia.py         configurar-ia, comprobar-ia
  almacen.py    crear-almacen, status, sync
  seguridad.py  scan-secrets, instalar-hook
  proyectos.py  doctor, pendientes, entregar
  datos.py      inventario, duplicados, readme
  web.py        test-links, check-headers

comun.py tiene lo que comparten (consola, errores sin traza, preguntas s/N y el registrador @comando)
y textos.py los textos de la ayuda. cli.py, el punto de entrada, une cada grupo con app.add_typer.
"""
