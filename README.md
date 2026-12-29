# Chat multimodelo

Aplicación web local para chatear con varios modelos de IA y elegir cuál responde en cada mensaje. Reúne en la misma conversación modelos gratuitos de Hugging Face que se ejecutan en tu equipo y los de Anthropic, OpenAI y Google con tu propia clave de API.

El historial es común: al cambiar de modelo, el siguiente recibe toda la conversación.

## Funciones

- **Modelos locales:** descarga desde la propia app, con pausa, reanudación y comprobación de integridad. Indica si cada modelo cabe en la memoria de tu equipo.
- **Modelos en la nube:** Claude, GPT y Gemini. La lista de modelos se obtiene de tu cuenta.
- **Buscador de Hugging Face** por categorías, con la ficha de cada modelo.
- **Adjuntos:** imágenes, PDF (también escaneados) y archivos de texto.
- **Proyectos:** agrupan conversaciones y les dan instrucciones y archivos comunes. Se pueden limitar a modelos locales.
- **Versión portable** para Windows, sin instalar Python.

## Requisitos

- Python 3.10 o posterior (no hace falta para usar la versión portable ya compilada).
- Windows, macOS o Linux. La versión portable está pensada para Windows de 64 bits.
- Para modelos locales, memoria y espacio en disco suficientes: los recomendados ocupan entre 1 y 12 GB.

## Versión base

### Arranque rápido

```bash
git clone https://github.com/maap-cyber/chat-multimodelo.git
cd chat-multimodelo
python iniciar.py
```

La primera vez crea el entorno virtual e instala las dependencias. Después abre http://127.0.0.1:8000 en el navegador. Para cerrar la app, pulsa Ctrl+C en la terminal.

### Arranque manual

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app
```

Si PowerShell no permite ejecutar el script de activación, ejecuta esto antes en la misma ventana:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

macOS y Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app
```

Abre http://127.0.0.1:8000. Durante el desarrollo, añade `--reload` para que el servidor se reinicie al cambiar el código.

## Versión portable (Windows)

### 1. Compilar

En Windows, con el entorno virtual activado:

```powershell
python compilar.py
```

El resultado queda en `portable\chat-multimodelo`. Se distribuye la carpeta completa, no solo el `.exe`.

### 2. Añadir el motor local

Solo es necesario para usar modelos locales.

1. Descarga de las [versiones oficiales de llama.cpp](https://github.com/ggml-org/llama.cpp/releases) el archivo `llama-bXXXXX-bin-win-vulkan-x64.zip`. Si el equipo no tiene una gráfica compatible, usa `llama-bXXXXX-bin-win-cpu-x64.zip`. No descargues «Source code».
2. Descomprímelo en la carpeta `motor`, con el nombre exacto del archivo descargado:

```powershell
Expand-Archive "$HOME\Downloads\llama-bXXXXX-bin-win-vulkan-x64.zip" portable\chat-multimodelo\motor -Force
Test-Path portable\chat-multimodelo\motor\llama-server.exe
```

El segundo comando debe responder `True`.

### 3. Arrancar

```powershell
.\portable\chat-multimodelo\chat-multimodelo.exe
```

También puedes hacer doble clic. Se abrirá el navegador; para salir, cierra la ventana de consola.

### Notas

- La versión portable empieza sin datos. Para llevarte los de la versión base, cierra la app y ejecuta una sola vez `Copy-Item data portable\chat-multimodelo -Recurse`.
- Al volver a compilar se conservan `data`, `motor` y `.env`.
- El ejecutable no está firmado, así que SmartScreen puede mostrar un aviso.
- En un USB, usa exFAT o NTFS: FAT32 no admite archivos de más de 4 GB.
- **Antes de compartir la carpeta, elimina `data` y `.env`:** contienen tus conversaciones y claves.

## Uso

### Añadir modelos

Pulsa **Modelos** en la barra lateral.

| Origen | Qué hacer |
| --- | --- |
| En tu equipo | Pulsa **Descargar** en un modelo recomendado o búscalo por nombre y categoría |
| Claude | Crea una clave en [Claude Console](https://platform.claude.com/settings/keys) y pégala |
| GPT | Crea una clave en [OpenAI Platform](https://platform.openai.com/api-keys) y pégala |
| Gemini | Crea una clave en [Google AI Studio](https://aistudio.google.com/apikey) y pégala |

En la versión base, la primera descarga local instala también [llama.cpp](https://llama.app), el motor que ejecuta los modelos, con su instalador oficial. Si falla, instálalo a mano o indica su ruta en `LLAMA_BIN`.

El uso de las API se factura según las condiciones de cada empresa y normalmente va aparte de las suscripciones a sus aplicaciones.

El buscador muestra también modelos de imagen, voz o reconocimiento facial, pero la app aún no puede ejecutarlos.

### Adjuntar archivos

Usa **Adjuntar**, arrastra los archivos o pega una captura.

- Formatos: PNG, JPG, WebP, GIF, BMP, PDF, texto, Markdown, CSV, JSON y código. Exporta los de Word y Excel a PDF.
- Límites: 5 archivos por mensaje y 25 MB por archivo. De un PDF escaneado se leen las 10 primeras páginas.
- Las imágenes y los PDF escaneados necesitan un modelo que entienda imágenes. El selector lo indica con «Lee imágenes».

### Proyectos

Pulsa **Nuevo** junto a «Proyectos». Al abrir un proyecto, o cualquiera de sus conversaciones, puedes:

- escribir instrucciones que se envían en todas sus conversaciones;
- añadir hasta 20 archivos comunes;
- limitarlo a modelos locales.

Para mover una conversación, ábrela y elige el proyecto en el desplegable superior. Al borrar un proyecto se eliminan sus archivos, pero sus conversaciones se conservan.

## Configuración

Es opcional. Copia `.env.example` como `.env` y cambia lo que necesites:

| Variable | Para qué sirve | Por defecto |
| --- | --- | --- |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | Claves; tienen prioridad sobre las guardadas en la app | vacío |
| `DEFAULT_MODEL` | Modelo inicial, con el formato `proveedor:modelo` | el primero disponible |
| `DATA_DIR` | Carpeta de datos | `data` |
| `LOCAL_CONTEXT` | Tokens que caben en los modelos locales; más contexto ocupa más memoria | `16384` |
| `LLAMA_BIN` | Ruta del motor llama.cpp | detección automática |
| `DEMO_MODELS` | Muestra modelos simulados para desarrollar | `false` |

En la versión portable, el archivo `.env` va junto a `chat-multimodelo.exe`.

Para usar otro puerto con `iniciar.py`, define la variable de entorno `PORT` en la terminal (no en `.env`):

```powershell
$env:PORT = "8080"
python iniciar.py
```

## Datos y privacidad

Todo se guarda en `data/`, que está excluida de Git:

| Ruta | Contenido |
| --- | --- |
| `conversaciones.db` | Conversaciones y proyectos |
| `adjuntos/` | Archivos adjuntos, ya convertidos a texto o imagen |
| `ajustes.json` | Claves de API y modelos elegidos |
| `modelos/` | Modelos descargados |
| `motor.log` | Mensajes del motor local |

- **Las claves de API se guardan sin cifrar.** No compartas `ajustes.json` ni `.env`.
- Con un modelo local, la conversación no sale del equipo.
- Al usar un modelo de la nube, su empresa recibe **toda** la conversación, incluidos los mensajes anteriores con modelos locales, los adjuntos y los archivos del proyecto.
- Google puede usar el contenido enviado a través del nivel gratuito de Gemini para mejorar sus productos. Consulta sus [condiciones](https://ai.google.dev/gemini-api/terms), que incluyen requisitos específicos para el Espacio Económico Europeo.
- La app no tiene usuarios ni contraseña y solo acepta conexiones del propio equipo. No está preparada para publicarse en Internet.

## Aviso

Esta aplicación está pensada para **uso personal en el propio equipo**. No es un producto multiusuario, no está preparada para publicarse en Internet y no debe usarse como sistema corporativo de tratamiento de datos.

**No declara conformidad con ISO/IEC 27001 ni con ISO/IEC 5055.** ISO 27001 certifica el sistema de gestión de seguridad de una organización, no una aplicación suelta. ISO 5055 mide la calidad del software con un recuento formal de debilidades; este proyecto no ha pasado esa medición.

Ten en cuenta, en particular:

- No hay inicio de sesión. Cualquier programa o persona con acceso a esta cuenta del equipo puede leer las conversaciones y usar las claves guardadas.
- Las claves de API, el archivo `.env` y las conversaciones se guardan **sin cifrar** en `data/` o junto al ejecutable.
- Un modelo de la nube recibe toda la conversación, incluidos mensajes anteriores hechos con modelos locales, adjuntos y archivos del proyecto.
- La primera descarga local puede instalar llama.cpp ejecutando el instalador oficial desde Internet. Revisa ese paso si no quieres ejecutar un script remoto.
- Los modelos del buscador los publica la comunidad. La app comprueba la integridad cuando Hugging Face ofrece el hash del archivo; si no lo ofrece, solo comprueba el tamaño. Descarga desde `main`, sin fijar una versión concreta del repositorio.
- Arranca el servidor solo en `127.0.0.1`. Si lo expones en otra interfaz de red, queda accesible sin contraseña.
- En un equipo compartido, no dejes `data/`, `.env` ni la carpeta portable al alcance de otras personas.

Úsala bajo tu responsabilidad, con conversaciones y archivos que aceptes guardar en claro en este equipo.

## Problemas frecuentes

| Problema | Solución |
| --- | --- |
| No se carga un modelo local | Prueba uno más pequeño y revisa `data/motor.log` |
| El modelo local va muy lento | Usa uno más pequeño; en la portable, prueba la versión Vulkan de llama.cpp |
| La conversación no cabe en el modelo | Empieza una nueva, quita archivos del proyecto o sube `LOCAL_CONTEXT` |
| Un modelo de Gemini indica que has llegado al límite | Puede ser un modelo de pago: elige otro |
| La página no refleja los últimos cambios | Recarga con Ctrl+F5 |

## Desarrollo

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Las pruebas usan servicios simulados: no necesitan claves ni Internet.

```
iniciar.py            Prepara el entorno y abre la app
compilar.py           Crea la versión portable
portable.py           Arranque de la versión portable
app/
  main.py             Crea y conecta todas las piezas
  config.py           Configuración
  security.py         Bloquea peticiones de otras webs
  schemas.py          Datos compartidos
  api/                Rutas HTTP
  services/           Coordinación de modelos, base de datos, documentos y ajustes
  providers/          Un archivo por proveedor de modelos
  local/              Catálogo, descargas y motor llama.cpp
  static/             Interfaz: HTML, CSS y JavaScript sin frameworks
tests/                Pruebas automáticas
```

Para añadir un proveedor con clave de API, crea una clase que herede de `CloudProvider` en `app/providers/`, implementa `fetch_models()` y `stream()`, y añádela en `build_services()`, en `app/main.py`.

## Software de terceros

- [llama.cpp](https://github.com/ggml-org/llama.cpp) ejecuta los modelos locales.
- La interfaz usa la tipografía Hanken Grotesk, cuya licencia está en `app/static/fonts/`.
- Cada modelo tiene su propia licencia, indicada en su ficha. Revísala antes de usarlo, sobre todo con fines comerciales.