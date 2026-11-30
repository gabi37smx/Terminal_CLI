"""Los textos de la ayuda: ejemplos de cada comando, grupos, primeros pasos y trucos.

Están aparte para poder cambiar la ayuda sin tocar el código de ningún comando.
"""

from typing import Optional

# ---------- ayuda ----------
# Ejemplos por comando: salen en `mochila` (ayuda general) y al final de `mochila COMANDO --help`.
# Hay un test que obliga a que cada comando nuevo tenga los suyos.
EJEMPLOS: dict[str, list[tuple[str, str]]] = {
    "configurar": [
        ("mochila configurar", "Te pregunta ciclo, curso y asignaturas, y deja acciones.json a tu medida"),
        ("mochila configurar --ciclo asix --curso 2 --simular", "Enseña cómo quedaría para 2º de ASIR/ASIX, sin guardar"),
        ('mochila configurar --ciclo smx --curso 1 --nueva "fol=fol,contrato" --si', "Sin preguntas, con una asignatura más"),
        ("mochila configurar --plantilla acciones.json", "Parte del acciones.json del repo (lo hace el instalador)"),
    ],
    "scan-secrets": [
        ("mochila scan-secrets", "Revisa la carpeta actual (solo lo que se subiría a git)"),
        ("mochila scan-secrets --staged", "Revisa solo lo preparado con git add: úsalo antes de cada commit"),
        ("mochila scan-secrets --historial", "Revisa TODO el historial de git (cero claves, exige la rúbrica)"),
        ("mochila scan-secrets ~/DAM-almacen --alta", "Otra carpeta, solo hallazgos seguros"),
    ],
    "instalar-hook": [
        ("mochila instalar-hook", "Revisa claves en cada git commit del repositorio actual"),
        ("mochila instalar-hook ~/DAM-almacen", "En otro repositorio"),
        ("mochila instalar-hook --revisor", "Además, el agente revisor mira cada commit con código"),
        ("mochila instalar-hook --quitar", "Lo desactiva"),
    ],
    "doctor": [
        ("mochila doctor", "Revisa el proyecto de la carpeta actual"),
        ("mochila doctor ~/Electrician", "Revisa otro proyecto (no cambia nada)"),
    ],
    "pendientes": [
        ("mochila pendientes ~/Electrician", "Etiquetas por fichero, lo que está sin verificar y el registro de pendientes"),
        ("mochila pendientes ~/Electrician --quien Gabi", "Solo lo que te toca a ti (y lo de «Todos»)"),
        ("mochila pendientes . --resumen", "Solo los números, sin las listas"),
    ],
    "entregar": [
        ("mochila entregar ~/Electrician --simular", "Enseña qué entraría en el zip y qué se queda fuera, sin crearlo"),
        ("mochila entregar ~/Electrician", "Crea Electrician_AAAA-MM-DD.zip al lado de la carpeta"),
        ("mochila entregar . --destino ~/Escritorio", "El zip de la carpeta actual, en otra carpeta"),
        ('mochila entregar . --nombre "Vidal_Gabriel_practica3"', "Con el nombre que pida el profesor"),
    ],
    "inventario": [
        ("mochila inventario ~/Desktop", "Qué hay en el Escritorio: tamaños, repos, tipos, instaladores y basura"),
        ("mochila inventario ~ --guardar ~/inventario.md", "Todo tu usuario, con el informe completo en un .md"),
        ("mochila inventario ~/Downloads --top 30", "Enseña 30 filas por lista en vez de 15"),
    ],
    "duplicados": [
        ("mochila duplicados ~/Datos", "Ficheros repetidos y carpetas que son copia de otra (no borra nada)"),
        ("mochila duplicados ~/Datos --guardar ~/duplicados.md", "Con el informe en un .md para repasarlo con calma"),
        ("mochila duplicados ~/Downloads --top 50", "Enseña los 50 grupos más grandes en vez de 15"),
    ],
    "readme": [
        ("mochila readme ~/Datos --simular", "Enseña qué README crearía o pondría al día, sin tocar nada"),
        ("mochila readme ~/Datos", "Lo hace de verdad: enseña la lista y pregunta s/N"),
        ("mochila readme ~/Datos/SMX --niveles 1", "Solo SMX y sus carpetas de primer nivel"),
    ],
    "test-links": [
        ("mochila test-links ~/portfolio", "Revisa todos los .html de la carpeta (enlaces internos y externos)"),
        ("mochila test-links index.html", "Una sola página"),
        ("mochila test-links ~/portfolio --sin-externos", "Solo enlaces internos: no necesita internet"),
        ("mochila test-links https://tu-web.com", "Una página ya publicada"),
    ],
    "check-headers": [
        ("mochila check-headers https://tu-web.com", "Cabeceras de seguridad de tu web"),
        ("mochila check-headers https://tu-api.onrender.com --timeout 60", "Render gratis tarda en despertar: dale más tiempo"),
    ],
    "version": [
        ("mochila version", "Muestra la versión instalada"),
    ],
    "help": [
        ("mochila help", "La lista de comandos (lo mismo que mochila --help)"),
        ("mochila help sync", "La ayuda detallada de un comando (lo mismo que mochila sync --help)"),
    ],
    "listar": [
        ("mochila listar", "Lista la carpeta actual"),
        ("mochila listar ~/DAM-almacen", "Lista una carpeta (~ también vale en Windows)"),
        ('mochila listar "C:\\Users\\HP\\Desktop\\DAM"', "Rutas con espacios, entre comillas"),
    ],
    "validar": [
        ("mochila validar", "Comprueba el acciones.json que usa mochila"),
        ("mochila --config pruebas/roto.json validar", "Comprueba otro fichero (--config va ANTES del comando)"),
    ],
    "acciones": [
        ("mochila acciones", "Tabla con el nombre, tipo y descripción de cada acción"),
        ("mochila --config ~/prueba-smx/acciones.json acciones", "Las de otro acciones.json (--config va ANTES del comando)"),
        ("mochila ejecutar convertir-webp ~/Descargas --simular", "Después, usa una por su nombre: primero simulando"),
        ("mochila ejecutar convertir-webp ~/Descargas/portada.png", "Solo un fichero, no toda la carpeta"),
        ("mochila ejecutar -h", "Todas las opciones de ejecutar"),
    ],
    "ejecutar": [
        ("mochila ejecutar ordenar . --simular", "Cómo ordenaría la carpeta en la que estás, sin tocar nada"),
        ("mochila ejecutar ordenar .", "Lo hace de verdad: enseña la tabla y pregunta s/N"),
        ("mochila ejecutar limpiar-temporales ~/pruebas-tareas", "Usa otra carpeta en vez del origen de la acción"),
        ("mochila ejecutar convertir-webp ~/Descargas/portada.png", "Solo ese fichero, no toda la carpeta"),
        ("mochila ejecutar convertir-webp . --si", "Sin preguntar (solo si estás seguro)"),
        ("mochila ejecutar repasar-carpeta . --simular", "Una secuencia: varias acciones seguidas en esta carpeta, sin tocar nada"),
    ],
    "configurar-ia": [
        ("mochila configurar-ia", "Te pregunta: modelos gratis de OpenCode o el servidor del centro"),
        ("mochila configurar-ia --proveedor opencode --modelo opencode/glm-5.3-flash-free", "Ese modelo gratis, sin elegir de la lista"),
        ("mochila configurar-ia --proveedor centro", "Vuelve al servidor del centro"),
    ],
    "comprobar-ia": [
        ("mochila comprobar-ia", "¿Responde el modelo que usa mochila? Enseña cuál es, nunca la clave"),
        ("MOCHILA_IA=centro mochila comprobar-ia", "Solo esta vez, con el servidor del centro (en PowerShell: $env:MOCHILA_IA=\"centro\")"),
    ],
    "crear-almacen": [
        ("mochila crear-almacen", "Baja tu almacén de GitHub o te ayuda a crearlo (privado y con el nombre de tu ciclo)"),
        ("mochila --config acciones.json crear-almacen", "Con las asignaturas de otro acciones.json"),
    ],
    "status": [
        ("mochila status", "Qué has cambiado y qué hay nuevo en GitHub (no modifica nada)"),
        ("mochila status programacion", "Mira solo la asignatura programacion"),
        ("mochila status --almacen D:\\DAM-almacen", "Almacén en otra ruta (por ejemplo, el USB)"),
    ],
    "sync": [
        ("mochila sync --simular", "Enseña qué haría, sin tocar nada"),
        ("mochila sync", "Sube o baja según toque, con mensaje automático"),
        ('mochila sync -m "lo que he hecho"', "Todo el almacén, con tu mensaje"),
        ('mochila sync programacion -m "tema 3"', "Solo asignaturas/programacion"),
        ("mochila sync --integrar", "Cambios en los dos lados: guarda lo tuyo, une y sube"),
    ],
}

# (tema, para qué, comandos): el tema y el «para qué» salen en la primera columna de la tabla de ayuda
GRUPOS = [
    ("Ficheros", "ordenar y limpiar", ["configurar", "listar", "validar", "acciones", "ejecutar"]),
    ("IA", "gratis o del centro", ["configurar-ia", "comprobar-ia"]),
    ("Almacén (git)", "clase, casa y USB", ["crear-almacen", "status", "sync"]),
    ("Seguridad", "claves expuestas", ["scan-secrets", "instalar-hook"]),
    ("Tus proyectos", "revisar y entregar", ["doctor", "pendientes", "entregar"]),
    ("Tus datos", "organizar el PC", ["inventario", "duplicados", "readme"]),
    ("Tu web", "enlaces y cabeceras", ["test-links", "check-headers"]),
    ("Otros", "", ["version", "help"]),
]


# Lo primero que hace casi todo el mundo: sale en la ayuda corta y en los primeros pasos de la larga
MAS_USADO = [
    ("mochila ejecutar ordenar . --simular", "Adónde iría cada fichero (no mueve)"),
    ("mochila ejecutar ordenar .", "Mueve cada apunte a su asignatura"),
    ("mochila ejecutar resumir-tema APUNTE.pdf", "Resumen con IA al lado del apunte"),
    ("mochila sync", "Sube lo nuevo y baja lo de otro PC"),
    ("mochila acciones", "Las acciones que puedes ejecutar"),
]

PRIMEROS_PASOS = [
    ("mochila configurar", "Una vez: tu ciclo, tu curso y tus asignaturas"),
    ("mochila crear-almacen", "Una vez: tu almacén de apuntes en GitHub (privado)"),
    ("mochila ejecutar ordenar . --simular", "En tu carpeta de Descargas: mira adónde iría cada cosa"),
    ("mochila ejecutar ordenar .", "Si te parece bien, lo hace (y te pregunta antes)"),
    ("mochila sync", "Lo sube: en clase, en casa y en el USB tendrás lo mismo"),
]

# El ejemplo de cada comando en la guía (mochila help), cuando el primero de EJEMPLOS no es el más útil
EJEMPLO_GUIA: dict[str, Optional[str]] = {
    "configurar": "mochila configurar --ciclo daw --curso 1 --simular",
    "listar": "mochila listar ~/Downloads",
    "validar": None,
    "acciones": None,
    "configurar-ia": "mochila configurar-ia --proveedor opencode",
    "comprobar-ia": None,
    "crear-almacen": None,
}

TRUCOS = [
    ("Un punto, «.»", "es la carpeta en la que estás: mochila ejecutar ordenar ."),
    ("--simular", "enseña qué haría sin tocar nada. Úsalo siempre la primera vez."),
    ("--si", "no pregunta (solo si estás seguro)."),
    ("ejecutar", "lanza una ACCIÓN de acciones.json (ordenar, resumir-tema...): mira cuáles con mochila acciones."),
    ("TAB", "completa comandos, acciones y asignaturas: escribe «mochila ej» y pulsa TAB."),
    ("--config RUTA", "usa otro acciones.json (va antes del comando)."),
]
