"""Traducciones de Portap (español de origen, inglés en diccionario).

Sin gettext ni ficheros .mo: un diccionario y dos funciones. Si falta una
traducción se muestra el texto español. tests/test_i18n.py comprueba que todo
texto de la interfaz tiene su entrada en inglés.
"""

from __future__ import annotations

_current = "es"

_EN: dict[str, str] = {
    # -- panel --------------------------------------------------------------
    "Buscar en el historial…": "Search history…",
    "Arrastra para mover el panel": "Drag to move the panel",
    "Fijados": "Pinned",
    "Reciente": "Recent",
    "No hay nada que mostrar.\nCopia algo con Ctrl+C y vuelve a pulsar Super+V.": (
        "Nothing to show.\nCopy something with Ctrl+C and press Super+V again."
    ),
    "El demonio de Portap no está en ejecución.": "The Portap service is not running.",
    "Inicia sesión de nuevo o ejecuta «portapd».": "Log in again or run “portapd”.",
    "Demonio no disponible": "Service unavailable",
    "Modo privado (pausa el registro)": "Private mode (pauses recording)",
    "Modo privado activo (clic para reanudar)": "Private mode is on (click to resume)",
    "Ajustes": "Settings",
    "Vaciar el historial": "Clear history",
    "Cerrar (Esc)": "Close (Esc)",
    "Fijar": "Pin",
    "Desfijar": "Unpin",
    "Borrar entrada": "Delete entry",
    "Copiado al portapapeles": "Copied to clipboard",
    "Pulsa Ctrl+V para pegarlo": "Press Ctrl+V to paste it",
    "No se pudo copiar al portapapeles": "Could not copy to the clipboard",
    "Pulsa Ctrl+V para intentarlo de nuevo.": "Press Ctrl+V to try again.",
    "No se pudo verificar el portapapeles: pulsa Ctrl+V.": (
        "The clipboard could not be verified: press Ctrl+V."
    ),
    "El portapapeles cambió antes de pegar: pulsa Ctrl+V.": (
        "The clipboard changed before pasting: press Ctrl+V."
    ),
    "No se pudo pegar automáticamente: pulsa Ctrl+V.": (
        "Automatic paste failed: press Ctrl+V."
    ),
    "↑↓ mover · Enter pegar · Del borrar · Ctrl+P fijar · Esc cerrar": (
        "↑↓ move · Enter paste · Del delete · Ctrl+P pin · Esc close"
    ),
    "↑↓ mover · Enter copiar · Del borrar · Ctrl+P fijar · Esc cerrar": (
        "↑↓ move · Enter copy · Del delete · Ctrl+P pin · Esc close"
    ),
    "en el historial": "in history",
    "MODO PRIVADO": "PRIVATE MODE",
    "Imagen": "Image",
    "texto": "text",
    "imagen": "image",
    "línea": "line",
    "líneas": "lines",
    "(texto vacío)": "(empty text)",
    "ahora": "now",
    "hace {n} min": "{n} min ago",
    "hace {n} h": "{n} h ago",
    "hace {n} d": "{n} d ago",
    # -- categorías ---------------------------------------------------------
    "General": "General",
    "Historial": "History",
    "Privacidad y seguridad": "Privacy and security",
    "Apariencia": "Appearance",
    "Comportamiento": "Behaviour",
    "Avanzado": "Advanced",
    "Acerca de": "About",
    # -- General ------------------------------------------------------------
    "Activar el historial": "Enable history",
    "Cuando está desactivado no se registra ninguna copia nueva.": (
        "When off, no new copies are recorded."
    ),
    "Iniciar con la sesión": "Start with the session",
    "Arranca el servicio de Portap al iniciar sesión.": (
        "Starts the Portap service at login."
    ),
    "Atajo para abrir el panel": "Shortcut to open the panel",
    "Atajo para el modo privado": "Shortcut for private mode",
    "Pulsa «Cambiar» y después la combinación de teclas.": (
        "Click “Change”, then press the key combination."
    ),
    "Idioma": "Language",
    "Idioma del sistema": "System language",
    "Español": "Spanish",
    "Inglés": "English",
    # -- Historial ----------------------------------------------------------
    "Número máximo de elementos": "Maximum number of items",
    "0 = sin límite. Los elementos fijados no cuentan.": (
        "0 = unlimited. Pinned items are not counted."
    ),
    "Tamaño máximo de texto": "Maximum text size",
    "Los textos de mayor tamaño se descartan.": "Larger texts are discarded.",
    "Tamaño máximo de imagen": "Maximum image size",
    "Las imágenes de mayor tamaño se descartan.": "Larger images are discarded.",
    "Tamaño de la miniatura": "Thumbnail size",
    "Lado mayor de la miniatura que carga el panel.": (
        "Longest side of the thumbnail loaded by the panel."
    ),
    "Tamaño máximo del historial": "Maximum history size",
    "0 = sin límite. Al superarlo se eliminan los elementos no fijados más antiguos.": (
        "0 = unlimited. When exceeded, the oldest unpinned items are removed."
    ),
    "Elementos duplicados": "Duplicate items",
    "Mover al principio": "Move to top",
    "Descartar": "Discard",
    "Permitir duplicados": "Allow duplicates",
    "Qué hacer cuando se copia algo que ya está en el historial.": (
        "What to do when copying something already in the history."
    ),
    "Orden de la lista": "List order",
    "Más reciente primero": "Most recent first",
    "Por número de usos": "By number of uses",
    "Antigüedad máxima": "Maximum age",
    "0 = sin límite. Los elementos no fijados más antiguos se eliminan automáticamente.": (
        "0 = unlimited. Older unpinned items are removed automatically."
    ),
    "Confirmar antes de borrar": "Confirm before deleting",
    "Pide confirmación antes de eliminar un elemento o de vaciar el historial.": (
        "Ask for confirmation before deleting an item or clearing the history."
    ),
    "No volver a preguntar": "Don't ask again",
    "Eliminar": "Delete",
    "Vaciar": "Clear",
    "Eliminar elemento": "Delete item",
    "¿Eliminar este elemento del historial?": "Delete this item from the history?",
    "¿Eliminar este elemento fijado del historial?": "Delete this pinned item from the history?",
    "¿Vaciar el historial? Se eliminarán {n} elementos.": (
        "Clear the history? {n} items will be deleted."
    ),
    "Los elementos fijados se conservan.": "Pinned items are kept.",
    "Se borrarán también los elementos fijados.": (
        "Pinned items will be deleted too."
    ),
    "Contenido del historial": "History contents",
    "Elementos que contiene el historial en este momento. Puedes eliminar cualquiera de ellos.": (
        "Items currently in the history. You can delete any of them."
    ),
    "Recargar": "Reload",
    "{n} elementos en el historial": "{n} items in the history",
    "Mostrando los primeros {n}.": "Showing the first {n}.",
    "fijado": "pinned",
    "Demonio no disponible": "Service unavailable",
    # -- Fijados ------------------------------------------------------------
    "Conservar los fijados al vaciar el historial": "Keep pinned items when clearing history",
    "Los elementos fijados no se borran al vaciar el historial ni al aplicar la purga automática.": (
        "Pinned items are not deleted when clearing the history or by automatic pruning."
    ),
    "Número máximo de fijados": "Maximum number of pinned items",
    "0 = sin límite.": "0 = unlimited.",
    "Exportar fijados": "Export pinned items",
    "Guarda los elementos fijados en un archivo JSON.": (
        "Saves pinned items to a JSON file."
    ),
    "Importar fijados": "Import pinned items",
    "Añade los elementos fijados de un archivo exportado.": (
        "Adds pinned items from an exported file."
    ),
    # -- Privacidad ---------------------------------------------------------
    "Modo privado": "Private mode",
    "Mientras está activo no se registra ninguna copia. Se desactiva al reiniciar la sesión.": (
        "While on, no copies are recorded. It is turned off on next login."
    ),
    "Activar el modo privado al bloquear la pantalla": "Turn private mode on when the screen locks",
    "Desactivar el modo privado al desbloquear": "Turn private mode off when unlocked",
    "Descartar secretos anunciados (x-kde-passwordManagerHint)": (
        "Discard announced secrets (x-kde-passwordManagerHint)"
    ),
    "Solo funciona con las aplicaciones que anuncian este aviso; el modo privado es la protección completa.": (
        "Only works with applications that announce this hint; private mode is the complete protection."
    ),
    "Patrones de texto excluidos": "Excluded text patterns",
    "Añadir expresión regular…": "Add regular expression…",
    "Los textos que coincidan con alguna expresión no se guardan.": (
        "Texts matching any expression are not stored."
    ),
    "Ventanas excluidas": "Excluded windows",
    "Añadir ventana…": "Add window…",
    "Parte del nombre de clase o del título de la ventana (por ejemplo, keepassxc).": (
        "Part of the window class or title (for example, keepassxc)."
    ),
    "Vaciar tras un periodo de inactividad": "Clear after a period of inactivity",
    "0 = nunca. Transcurrido ese tiempo sin copias, se vacía el historial no fijado.": (
        "0 = never. After that time without new copies, unpinned history is cleared."
    ),
    "Elimina los elementos no fijados. Los fijados se conservan salvo que se marque la casilla.": (
        "Removes unpinned items. Pinned items are kept unless the box is ticked."
    ),
    "Cifrado del almacenamiento": "Storage encryption",
    "No disponible. Requeriría GnuPG o libsecret. El historial se guarda en el directorio del usuario con permisos 0600.": (
        "Not available. It would require GnuPG or libsecret. History is stored in the user directory with 0600 permissions."
    ),
    "Otros gestores de portapapeles": "Other clipboard managers",
    "Portap funciona aunque haya otro gestor activo, pero dos gestores a la vez pueden provocar pegados inesperados. Si aparece alguno, se recomienda desactivarlo.": (
        "Portap works even with another manager running, but two managers at once can cause unexpected pastes. If one is detected, disabling it is recommended."
    ),
    "Ninguno detectado": "None detected",
    "en el inicio automático: {names}": "in autostart: {names}",
    # -- Apariencia ---------------------------------------------------------
    "Tema": "Theme",
    "Tema del sistema": "System theme",
    "Claro": "Light",
    "Oscuro": "Dark",
    "Anchura del panel": "Panel width",
    "Altura del panel": "Panel height",
    "Posición en pantalla": "Screen position",
    "Centrado arriba": "Top centre",
    "Junto al cursor": "Next to the pointer",
    "Esquina superior izquierda": "Top-left corner",
    "Esquina superior derecha": "Top-right corner",
    "Centrado abajo": "Bottom centre",
    "El panel también se puede arrastrar desde su cabecera.": (
        "The panel can also be dragged from its header."
    ),
    "Monitor": "Monitor",
    "Monitor del cursor": "Monitor under the pointer",
    "Monitor principal": "Primary monitor",
    "Monitor 1": "Monitor 1",
    "Monitor 2": "Monitor 2",
    "Monitor 3": "Monitor 3",
    "Recordar la última posición": "Remember the last position",
    "Se activa automáticamente al arrastrar el panel.": (
        "Turned on automatically when the panel is dragged."
    ),
    "Volver a la posición por defecto": "Back to the default position",
    "Color de acento": "Accent colour",
    "Selección de fila y botones activos.": "Row selection and active buttons.",
    "Color de fondo": "Background colour",
    "Opacidad del fondo": "Background opacity",
    "Color del texto": "Text colour",
    "Color del borde": "Border colour",
    "Grosor del borde": "Border width",
    "Radio de las esquinas": "Corner radius",
    "Intensidad de la sombra": "Shadow intensity",
    "Tamaño de letra": "Font size",
    "Afecta al panel y a esta ventana.": "Affects the panel and this window.",
    "Densidad de las filas": "Row density",
    "Compacta": "Compact",
    "Normal": "Normal",
    "Cómoda": "Comfortable",
    "Líneas de vista previa": "Preview lines",
    "Animación": "Animation",
    "Ninguna": "None",
    "Fundido": "Fade",
    "Fundido con escala": "Fade with scale",
    "Duración de la animación": "Animation duration",
    "Mostrar la cabecera": "Show the header",
    "Búsqueda y botones. Si se oculta, el panel deja de poder arrastrarse hasta volver a mostrarla.": (
        "Search box and buttons. If hidden, the panel can no longer be dragged until it is shown again."
    ),
    "Mostrar el pie con los atajos": "Show the shortcut footer",
    "Mostrar los botones de fijar y borrar": "Show pin and delete buttons",
    "Mostrar miniaturas de imagen": "Show image thumbnails",
    "Mostrar los metadatos": "Show metadata",
    "Tipo, tamaño, número de líneas y fecha.": "Type, size, number of lines and date.",
    # -- Colores ------------------------------------------------------------
    "Predeterminado del tema": "Theme default",
    "Personalizado…": "Custom…",
    "Elegir un color personalizado": "Choose a custom colour",
    "Mint": "Mint",
    "Verde azulado": "Teal",
    "Azul": "Blue",
    "Aguamarina": "Aquamarine",
    "Naranja": "Orange",
    "Rojo": "Red",
    "Rosa": "Pink",
    "Púrpura": "Purple",
    "Gris": "Grey",
    # -- Comportamiento -----------------------------------------------------
    "Pegar automáticamente al seleccionar": "Paste automatically on selection",
    "Copia el elemento, comprueba el portapapeles, restaura el foco y envía la combinación de pegado.": (
        "Copies the item, verifies the clipboard, restores focus and sends the paste combination."
    ),
    "Combinación de pegado": "Paste combination",
    "Automática (Ctrl+Shift+V en terminales)": "Automatic (Ctrl+Shift+V in terminals)",
    "Ctrl+V": "Ctrl+V",
    "Ctrl+Shift+V": "Ctrl+Shift+V",
    "Cerrar el panel al seleccionar": "Close the panel on selection",
    "Cerrar el panel al perder el foco": "Close the panel when it loses focus",
    "Recordar la última búsqueda": "Remember the last search",
    "Foco al abrir el panel": "Focus when opening the panel",
    "Campo de búsqueda": "Search box",
    "Primer elemento": "First item",
    "Lista": "List",
    # -- Avanzado -----------------------------------------------------------
    "Base de datos": "Database",
    "Tamaño actual": "Current size",
    "Exportar el historial": "Export history",
    "Guarda todo el historial en un archivo JSON.": "Saves the whole history to a JSON file.",
    "Importar el historial": "Import history",
    "Añade y actualiza elementos de un archivo exportado, sin borrar nada.": (
        "Adds and updates items from an exported file without deleting anything."
    ),
    "Registro de diagnóstico": "Diagnostic log",
    "Guarda un registro detallado del servicio en el archivo indicado.": (
        "Writes a detailed service log to the file shown."
    ),
    "Archivo de registro": "Log file",
    "Restablecer los ajustes": "Reset settings",
    "Devuelve todos los ajustes a sus valores predeterminados.": (
        "Restores every setting to its default value."
    ),
    "¿Restablecer todos los ajustes a sus valores predeterminados?": (
        "Reset all settings to their default values?"
    ),
    # -- diálogos y mensajes ------------------------------------------------
    "Cancelar": "Cancel",
    "Guardar": "Save",
    "Abrir": "Open",
    "Exportar": "Export",
    "Importar": "Import",
    "Añadir": "Add",
    "Quitar": "Remove",
    "Cambiar": "Change",
    "Atajo": "Shortcut",
    "Sin atajo": "No shortcut",
    "Pulsa la nueva combinación… (Esc cancela)": "Press the new combination… (Esc cancels)",
    "(vacío)": "(empty)",
    "Importar": "Import",
    "¿Vaciar el historial del portapapeles?": "Clear the clipboard history?",
    "Borrar también los elementos fijados": "Also delete pinned items",
    "El servicio de Portap no está en ejecución.": "The Portap service is not running.",
    "{n} elementos exportados a {path}": "{n} items exported to {path}",
    "No se pudo escribir el archivo: {error}": "Could not write the file: {error}",
    "No se pudo leer el archivo: {error}": "Could not read the file: {error}",
    "Importación terminada: {added} nuevos, {updated} actualizados, {skipped} omitidos.": (
        "Import finished: {added} new, {updated} updated, {skipped} skipped."
    ),
    # -- Acerca de ----------------------------------------------------------
    "Historial de portapapeles para Linux Mint Cinnamon": (
        "Clipboard history for Linux Mint Cinnamon"
    ),
    "Versión": "Version",
    "Licencia MIT": "MIT License",
    "Portap": "Portap",
    "Deshacer": "Undo",
    "Elemento eliminado": "Item deleted",
    "Historial vaciado": "History cleared",
    "Nada que deshacer": "Nothing to undo",
    "Abrir el historial": "Open history",
    "Mostrar el icono en la bandeja del sistema": "Show the system tray icon",
    "Icono con menú rápido (abrir, modo privado, ajustes) en la bandeja de Cinnamon.": (
        "Tray icon with a quick menu (open, private mode, settings) in the Cinnamon panel."
    ),
    "Retardo del pegado automático": "Automatic paste delay",
    "Milisegundos de espera antes de inyectar la combinación. Súbelo si alguna aplicación tarda en recibir el foco.": (
        "Milliseconds to wait before sending the paste combination. Increase it if an application is slow to take focus."
    ),
    "Abrir la carpeta de datos": "Open the data folder",
    "Abre la carpeta donde se guardan la base de datos y las imágenes.": (
        "Opens the folder where the database and images are stored."
    ),
    "Monitor {n} — {name}": "Monitor {n} — {name}",
    "No se pudo abrir la carpeta: {error}": "Could not open the folder: {error}",
    "Espera entre activar la ventana e inyectar la combinación. Súbelo si alguna aplicación tarda en recibir el foco.": (
        "Wait between activating the window and sending the paste combination. Increase it if an application is slow to take focus."
    ),
    "Desarrollado por leonardoluxx": "Developed by leonardoluxx",
    "Repositorio en GitHub": "GitHub repository",
    "Carpeta de sincronización de fijados": "Pinned items sync folder",
    "Si eliges una carpeta (por ejemplo, una sincronizada con otra máquina), Portap guarda ahí portap-pinned.json con los fijados y los importa si cambian desde fuera.": (
        "If you pick a folder (for example one synced with another machine), Portap writes portap-pinned.json there with the pinned items and imports them when they change from outside."
    ),
    "Elegir carpeta…": "Choose folder…",
    "Elegir carpeta": "Choose folder",
    "Elegir": "Choose",
    "Desactivado": "Disabled",
    "Desactivar el modo privado automáticamente": "Turn private mode off automatically",
    "0 = nunca. Pasado ese tiempo, el modo privado se desactiva solo.": (
        "0 = never. After that time, private mode turns itself off."
    ),
    "Vaciar lo no fijado al activar el modo privado": "Clear unpinned items when private mode is turned on",
    "Útil para no dejar rastro justo antes de pausar el registro. Los fijados se conservan.": (
        "Useful to leave no trace right before pausing recording. Pinned items are kept."
    ),
    "Mostrar la aplicación de origen": "Show the source application",
    "Nombre de la aplicación desde la que se copió.": "Name of the application the item was copied from.",
    "Atajos del panel": "Panel shortcuts",
    "↑↓ mover · Enter pegar · Ctrl+C copiar sin pegar · Del borrar · Ctrl+Z deshacer · Ctrl+P fijar · Inicio/Fin/Re Pág/Av Pág · Esc cerrar · clic derecho: menú": (
        "↑↓ move · Enter paste · Ctrl+C copy without pasting · Del delete · Ctrl+Z undo · Ctrl+P pin · Home/End/PgUp/PgDn · Esc close · right-click: menu"
    ),
    "Copiar sin pegar": "Copy without pasting",
    "Copiar y pegar": "Copy and paste",
    "Etiquetas…": "Tags…",
    "Etiquetas": "Tags",
    "Etiquetas separadas por comas:": "Tags separated by commas:",
    "Abrir enlace": "Open link",
    "No se pudo abrir el enlace": "Could not open the link",
    "Buscar ajustes…": "Search settings…",
    "Imágenes": "Images",
    "Texto": "Text",
    "Enlaces": "Links",
    "Hoy": "Today",
    "Últimos 7 días": "Last 7 days",
    "De: {app}": "From: {app}",
    "Desde {value}": "Since {value}",
    "Hasta {value}": "Until {value}",
    "Quitar filtro": "Remove filter",
    "No hay resultados para «{query}».": "No results for “{query}”.",
    "Etiquetas existentes:": "Existing tags:",
    "Exportar ajustes": "Export settings",
    "Guarda todos los ajustes actuales en un archivo JSON.": (
        "Saves all current settings to a JSON file."
    ),
    "Importar ajustes": "Import settings",
    "Aplica los ajustes de un archivo exportado.": "Applies settings from an exported file.",
    "{n} ajustes exportados a {path}": "{n} settings exported to {path}",
    "¿Importar ajustes? Se sustituirán los actuales.": (
        "Import settings? The current ones will be replaced."
    ),
    "Ajustes importados: {applied}. Omitidos: {skipped}.": (
        "Settings imported: {applied}. Skipped: {skipped}."
    ),
    "Aplicaciones de terminal": "Terminal applications",
    "Añadir aplicación…": "Add application…",
    "Seleccionar todo": "Select all",
    "Seleccionar": "Select",
    "Perfiles de privacidad": "Privacy profiles",
    "Un perfil añade sus propias ventanas y patrones excluidos y puede activar el modo privado al seleccionarlo.": (
        "A profile adds its own excluded windows and patterns and can turn on private mode when selected."
    ),
    "Perfil activo": "Active profile",
    "Ninguno": "None",
    "Nuevo perfil…": "New profile…",
    "(sin perfiles)": "(no profiles)",
    "(activo)": "(active)",
    "{n} ventana": "{n} window",
    "{n} ventanas": "{n} windows",
    "{n} patrón": "{n} pattern",
    "{n} patrones": "{n} patterns",
    "modo privado: {state}": "private mode: {state}",
    "sí": "yes",
    "no": "no",
    "Editar": "Edit",
    "Eliminar perfil": "Delete profile",
    "¿Eliminar el perfil «{name}»?": "Delete the profile “{name}”?",
    "Editar perfil": "Edit profile",
    "Nuevo perfil": "New profile",
    "Nombre": "Name",
    "Activar el modo privado con este perfil": "Turn on private mode with this profile",
    "Ventanas excluidas (una por línea)": "Excluded windows (one per line)",
    "Patrones de texto excluidos (uno por línea)": "Excluded text patterns (one per line)",
    "Perfil": "Profile",
    "Filtrar por esta aplicación": "Filter by this application",
    "perfil: {name}": "profile: {name}",
    "Perfil de privacidad": "Privacy profile",
    "ninguno": "none",
    "Etiquetar…": "Tag…",
    "Etiquetar {n} elementos": "Tag {n} items",
    "¿Eliminar {n} elementos del historial?": "Delete {n} items from the history?",
    "Eliminar elementos": "Delete items",
    "Clases de ventana (WM_CLASS) en las que el modo automático usa Ctrl+Shift+V.": (
        "Window classes (WM_CLASS) where automatic mode uses Ctrl+Shift+V."
    ),
    "↑↓ mover · Enter pegar · Ctrl+C copiar sin pegar · Del borrar · Ctrl+Z deshacer · Ctrl+P fijar · F2 editar texto · Ctrl+1 texto · Ctrl+2 imágenes · Ctrl+3 fijados · Ctrl+4 enlaces · Ctrl+5 hoy · Ctrl+6 semana · Inicio/Fin/Re Pág/Av Pág · Esc (limpia la búsqueda o cierra) · clic derecho: menú · arrastrar: soltar en otra app": (
        "↑↓ move · Enter paste · Ctrl+C copy without pasting · Del delete · Ctrl+Z undo · Ctrl+P pin · F2 edit text · Ctrl+1 text · Ctrl+2 images · Ctrl+3 pinned · Ctrl+4 links · Ctrl+5 today · Ctrl+6 week · Home/End/PgUp/PgDn · Esc (clears search or closes) · right-click: menu · drag: drop into another app"
    ),
    "Operadores: is:image · is:text · is:pinned · is:link · is:today · is:week · in:aplicación · tag:etiqueta · after:7d · before:2026-01-01": (
        "Operators: is:image · is:text · is:pinned · is:link · is:today · is:week · in:application · tag:tag · after:7d · before:2026-01-01"
    ),
    "Exportar selección…": "Export selection…",
    "{n} seleccionados exportados a {path}": "{n} selected items exported to {path}",
    "{n} fijados": "{n} pinned",
    "1 fijado": "1 pinned",
    "1 etiqueta": "1 tag",
    "{n} etiquetas": "{n} tags",
    "Editar texto…": "Edit text…",
    "Editar texto": "Edit text",
    "Ctrl+Intro guarda; Esc cancela.": "Ctrl+Enter saves; Esc cancels.",
    "No se pudo guardar el texto": "Could not save the text",
    "Ya existe otro elemento con ese mismo texto.": "Another item already has that same text.",
    "El texto no puede estar vacío.": "The text cannot be empty.",
    "El texto supera el tamaño máximo permitido.": "The text exceeds the maximum allowed size.",
    "Solo se pueden editar elementos de texto.": "Only text items can be edited.",
    "El elemento ya no existe.": "The item no longer exists.",
    "Inténtalo de nuevo.": "Please try again.",
    "No se pudo fijar": "Could not pin",
    "Se alcanzó el número máximo de elementos fijados.": "Maximum number of pinned items reached.",
    "Solo se permiten enlaces http y https.": "Only http and https links are allowed.",
    "AES-256-GCM activo (llavero del sistema)": "AES-256-GCM enabled (system keyring)",
    "AES-256-GCM activo (clave local 0600)": "AES-256-GCM enabled (local 0600 key)",
    "La base de datos y las imágenes se cifran con AES-256-GCM y claves derivadas con HKDF-SHA256. No se guardan ficheros WAL/SHM en texto plano.": (
        "The database and images are encrypted with AES-256-GCM using HKDF-SHA256 derived keys. No plaintext WAL/SHM files are written to disk."
    ),
    "Rotar clave de cifrado": "Rotate encryption key",
    "Genera una nueva clave maestra de 256 bits y re-cifra toda la base de datos y las imágenes de forma atómica.": (
        "Generates a new 256-bit master key and atomically re-encrypts the entire database and all images."
    ),
    "Se generará una nueva clave maestra de 256 bits y se re-cifrarán la base de datos y las imágenes. ¿Continuar?": (
        "A new 256-bit master key will be generated and the database and images will be re-encrypted. Continue?"
    ),
    "Rotar clave": "Rotate key",
    "Clave rotada: {items} elementos y {images} imágenes re-cifradas.": (
        "Key rotated: {items} items and {images} images re-encrypted."
    ),
    "No se pudieron fijar {n} elementos por el límite máximo.": (
        "Could not pin {n} items because the maximum limit was reached."
    ),
    "Proteger exportación": "Protect export",
    "Exportar sin cifrar": "Export unencrypted",
    "Cifrar y exportar": "Encrypt and export",
    "Opcional: cifra el archivo con Scrypt + AES-256-GCM. Si olvidas la contraseña no se podrá recuperar.": (
        "Optional: encrypt the file with Scrypt + AES-256-GCM. If you forget the password it cannot be recovered."
    ),
    "Contraseña": "Password",
    "Repetir contraseña": "Confirm password",
    "Las contraseñas no coinciden o están vacías.": "Passwords do not match or are empty.",
    "Copia cifrada": "Encrypted backup",
    "Descifrar": "Decrypt",
    "Introduce la contraseña de esta copia cifrada:": "Enter the password for this encrypted backup:",
    "{n} elementos exportados (cifrados) a {path}": "{n} items exported (encrypted) to {path}",
    "Arranca el servicio al iniciar sesión.": "Starts the service at login.",
    "Icono en la bandeja del sistema": "System tray icon",
    "Menú rápido en la bandeja de Cinnamon.": "Quick menu in the Cinnamon tray.",
    "Elementos guardados actualmente. Puedes fijar, etiquetar, exportar o eliminar en bloque.": (
        "Currently saved items. You can pin, tag, export, or delete in bulk."
    ),
    "Pide confirmación antes de eliminar un elemento o vaciar el historial.": (
        "Ask for confirmation before deleting an item or clearing the history."
    ),
    "Máximo de elementos": "Maximum items",
    "0 = sin límite (no cuenta fijados).": "0 = unlimited (pinned items excluded).",
    "Tamaño máx. de texto": "Max text size",
    "Tamaño máx. de imagen": "Max image size",
    "Tamaño máx. del historial": "Max history size",
    "Tamaño de miniatura": "Thumbnail size",
    "Conservar fijados al vaciar": "Keep pinned when clearing",
    "Sobreviven al vaciado y a la purga automática.": "Survive manual clearing and automatic pruning.",
    "Máximo de fijados": "Maximum pinned",
    "Guarda portap-pinned.json en la carpeta elegida y lo importa si cambia desde otra máquina.": (
        "Saves portap-pinned.json in the chosen folder and imports external changes."
    ),
    "Pausa el registro por completo. Se desactiva al reiniciar la sesión.": (
        "Pauses recording completely. Resets on session restart."
    ),
    "Activar al bloquear pantalla": "Enable on screen lock",
    "Desactivar al desbloquear": "Disable on unlock",
    "Vaciar no fijados al activar": "Clear unpinned when enabling",
    "Desactivar tras inactividad": "Auto-disable after inactivity",
    "0 = nunca.": "0 = never.",
    "Añaden ventanas y patrones excluidos propios y pueden activar el modo privado.": (
        "Add their own excluded windows and patterns and can enable private mode."
    ),
    "Descartar secretos anunciados": "Discard announced secrets",
    "Respeta x-kde-passwordManagerHint.": "Honours x-kde-passwordManagerHint.",
    "Auto-vaciar por inactividad": "Auto-clear on inactivity",
    "Expresiones regulares que no se guardarán.": "Regular expressions that will not be saved.",
    "Parte de la clase o del título de la ventana.": "Substring of the window class or title.",
    "Añadir ventana (ej. keepassxc)…": "Add window (e.g. keepassxc)…",
    "Dos gestores a la vez pueden provocar pegados inesperados.": (
        "Running two managers together can cause unexpected pastes."
    ),
    "Elimina los elementos no fijados (opcionalmente también los fijados).": (
        "Removes unpinned items (and optionally pinned ones)."
    ),
    "Vista previa en vivo": "Live preview",
    "Estilos rápidos": "Quick styles",
    "Aplica una combinación lista en un clic y ajústala a tu gusto.": (
        "Apply a ready-made style in one click and fine-tune it."
    ),
    "Sistema": "System",
    "Tarjetas Mint": "Mint Cards",
    "Cristal azul": "Blue Glass",
    "Claro minimal": "Minimal Light",
    "Compacto": "Compact",
    "Radio del panel": "Panel radius",
    "Sombra": "Shadow",
    "Anchura": "Width",
    "Altura": "Height",
    "Posición": "Position",
    "Recordar posición": "Remember position",
    "Restablecer posición": "Reset position",
    "Densidad de filas": "Row density",
    "Espacio entre filas": "Row spacing",
    "Radio de las filas": "Row radius",
    "Duración": "Duration",
    "Formato de fecha y hora": "Date & time format",
    "Relativo (hace 5 min)": "Relative (5 min ago)",
    "Hora (11:45)": "Time (11:45)",
    "Fecha y hora (30/12 11:45)": "Date & time (30/12 11:45)",
    "Cabecera y búsqueda": "Header & search",
    "Pie con atajos": "Shortcut footer",
    "Botones fijar/borrar": "Pin/delete buttons",
    "Miniaturas de imagen": "Image thumbnails",
    "Metadatos": "Metadata",
    "App de origen": "Source app",
    "Números 1–9 (pegar rápido con Alt+1..9)": "Numbers 1–9 (quick paste with Alt+1..9)",
    "Verifica el portapapeles, devuelve el foco y envía la combinación de pegado.": (
        "Verifies clipboard contents, restores focus, and sends the paste shortcut."
    ),
    "Combinación": "Shortcut",
    "Automática (terminales: Ctrl+Shift+V)": "Automatic (terminals: Ctrl+Shift+V)",
    "Retardo de pegado": "Paste delay",
    "En estas ventanas el modo automático usa Ctrl+Shift+V.": (
        "In these windows automatic mode uses Ctrl+Shift+V."
    ),
    "Añadir clase WM_CLASS…": "Add WM_CLASS…",
    "Cerrar al seleccionar": "Close on select",
    "Cerrar al perder el foco": "Close on focus loss",
    "Pegar con un solo clic": "Single-click paste",
    "Desactívalo para pegar con doble clic y arrastrar más cómodo.": (
        "Turn off to use double-click paste and make dragging easier."
    ),
    "Recordar búsqueda": "Remember search",
    "Re-cifra la base y las imágenes con una nueva clave.": (
        "Re-encrypts the database and images with a new key."
    ),
    "Abrir carpeta de datos": "Open data folder",
    "Exportar historial": "Export history",
    "JSON plano o cifrado con contraseña.": "Plain JSON or password-encrypted.",
    "Importar historial": "Import history",
    "Añade y actualiza sin borrar.": "Adds and updates without deleting.",
    "Restablecer ajustes": "Reset settings",
    "Devuelve todas las opciones a sus valores predeterminados.": (
        "Restore all options to their defaults."
    ),
    "COMPATIBILIDAD": "COMPATIBILITY",
    "Compatibilidad": "Compatibility",
    "Error al eliminar": "Delete failed",
    "Error al vaciar": "Clear failed",
    "Pulsa Alt+{n} para pegar": "Press Alt+{n} to paste",
    "Sesión actual: {session} · XTEST: {xtest}": "Current session: {session} · XTEST: {xtest}",
    "disponible": "available",
    "no disponible": "unavailable",
    "Servicio": "Service",
    "Atajos globales": "Global shortcuts",
    "Orden y comportamiento": "Ordering & behaviour",
    "Límites de almacenamiento": "Storage limits",
    "Reglas": "Rules",
    "Sincronización y copias": "Sync & backups",
    "Filtros de secretos": "Secret filters",
    "Entorno y limpieza": "Environment & cleanup",
    "Colores y superficie": "Colours & surface",
    "Tamaño y posición": "Size & position",
    "Filas y animación": "Rows & animation",
    "Elementos visibles": "Visible elements",
    "Pegado": "Pasting",
    "Panel": "Panel",
    "Almacenamiento y mantenimiento": "Storage & maintenance",
    "Copias de seguridad": "Backups",
    "Diagnóstico": "Diagnostics",
    "Navegación": "Navigation",
    "Acciones": "Actions",
    "Filtros rápidos": "Quick filters",
    "Ratón": "Mouse",
    "Mover la selección": "Move selection",
    "Ir al primero o al último": "Jump to first or last",
    "Saltar 5 elementos": "Jump 5 items",
    "Limpiar búsqueda o cerrar": "Clear search or close",
    "Copiar y pegar": "Copy and paste",
    "Copiar sin pegar": "Copy without pasting",
    "Pegar al instante 1–9": "Instant paste 1–9",
    "Fijar o desfijar": "Pin or unpin",
    "Editar texto": "Edit text",
    "Eliminar elemento": "Delete item",
    "Deshacer borrado": "Undo delete",
    "Solo texto": "Text only",
    "Solo imágenes": "Images only",
    "Solo fijados": "Pinned only",
    "Solo enlaces": "Links only",
    "Copiados hoy": "Copied today",
    "Últimos 7 días": "Last 7 days",
    "Menú contextual": "Context menu",
    "Soltar en otra app": "Drop into another app",
    "Filtrar por aplicación": "Filter by application",
    "Mover el panel": "Move the panel",
    "Linux Mint Cinnamon (X11) y escritorios X11 (XFCE, MATE, i3…)": (
        "Linux Mint Cinnamon (X11) and other X11 desktops (XFCE, MATE, i3…)"
    ),
    "Texto, imágenes PNG, enlaces y arrastrar y soltar": (
        "Text, PNG images, links, and drag and drop"
    ),
    "Cifrado local AES-256-GCM con llavero del sistema (libsecret)": (
        "Local AES-256-GCM encryption with system keyring (libsecret)"
    ),
    "Wayland: copia y panel funcionan, pero pegado automático y ventana activa requieren X11/XTEST": (
        "Wayland: copying and the panel work, but auto-paste and active window detection require X11/XTEST"
    ),
    "Otros escritorios: atajos globales configurados manualmente con portap": (
        "Other desktops: global shortcuts configured manually with portap"
    ),
    "Sin nube propia ni sincronización móvil": "No built-in cloud or mobile sync",
    "Buscar actualizaciones": "Check for updates",
    "Buscando actualizaciones…": "Checking for updates…",
    "Nueva versión disponible": "New version available",
    "Cerrar": "Close",
    "Ver en GitHub": "View on GitHub",
    "Descargar e instalar": "Download and install",
    "Exportar…": "Export…",
    "Importar…": "Import…",
    "Vaciar…": "Clear…",
    "Restablecer": "Reset",
    "Auto (terminales)": "Auto (terminals)",
    "En terminales usa Ctrl+Shift+V en modo automático.": "Uses Ctrl+Shift+V automatically in terminals.",
    "Carpeta de datos": "Data folder",
    "Abrir": "Open",
    "Re-cifra la base y las imágenes con una nueva clave maestra.": (
        "Re-encrypts the database and images with a new master key."
    ),
    "Devuelve las opciones por defecto.": "Restores default options.",
    "Descargando e instalando la actualización… Esto puede tardar unos segundos.": (
        "Downloading and installing the update… This may take a few seconds."
    ),
}


def set_language(lang: str) -> None:
    global _current
    _current = lang if lang in ("es", "en") else "es"


def get_language() -> str:
    return _current


def tr(text: str) -> str:
    if _current == "en":
        return _EN.get(text, text)
    return text
