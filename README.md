# blender-architecture

> Un constructor procedural de casas para Blender inspirado en la experiencia visual de **Tiny Glade**, pero diseñado desde cero para ser controlable mediante IA, parámetros arquitectónicos y MCP.

## 1. Visión

El objetivo del proyecto es crear una experiencia de construcción de casas donde el usuario pueda:

1. Dibujar o definir una casa de forma visual.
2. Modificarla mediante parámetros.
3. Pedir cambios utilizando lenguaje natural.
4. Generar automáticamente paredes, puertas, ventanas, tejados y elementos decorativos.
5. Obtener una escena visualmente atractiva, con estética de diorama/maqueta.
6. Animar la construcción de los elementos.
7. Mantener una representación paramétrica de la casa para poder modificarla posteriormente.

Ejemplo:

> "Crea una casa de 120 m², con dos plantas, tres dormitorios, un salón orientado al sur y un tejado a dos aguas."

El sistema transforma esa intención en una descripción estructurada y posteriormente en geometría Blender.

---

# 2. Objetivos

## MVP

El primer objetivo NO es construir un clon completo de Tiny Glade.

El MVP debe demostrar únicamente que podemos:

* Crear paredes proceduralmente.
* Crear habitaciones.
* Generar automáticamente puertas y ventanas.
* Generar un tejado.
* Aplicar materiales estilizados.
* Generar terreno básico.
* Colocar vegetación.
* Modificar la casa mediante parámetros.
* Ejecutar las modificaciones mediante Python desde Blender.
* Guardar el estado de la casa en una estructura de datos reproducible.

Resultado esperado:

```text
                 ┌──────────────┐
                 │     TEJADO   │
                 └──────┬───────┘
                        │
             ┌──────────┴──────────┐
             │                     │
             │      CASA           │
             │                     │
             │  ┌──────┐ ┌──────┐ │
             │  │SALÓN │ │COCINA│ │
             │  └──────┘ └──────┘ │
             │                     │
             └─────────────────────┘
                    🌳    🌿
```

---

# 3. Principios de diseño

## 3.1 La casa no será una simple malla

La geometría será una representación visual de un modelo paramétrico.

Ejemplo:

```json
{
  "house": {
    "width": 12,
    "depth": 10,
    "floors": 2
  },
  "rooms": [
    {
      "name": "living_room",
      "width": 6,
      "depth": 5
    }
  ]
}
```

La geometría se podrá regenerar a partir de estos datos.

Esto permitirá modificar:

```text
Casa
  ↓
Parámetros
  ↓
Generador
  ↓
Geometría Blender
```

en lugar de modificar directamente los vértices.

---

# 4. Arquitectura

```text
                    USER
                      │
          ┌───────────┴───────────┐
          │                       │
       GUI Blender             IA / LLM
          │                       │
          │                       ▼
          │                      MCP
          │                       │
          └───────────┬───────────┘
                      ▼
                HOUSE MODEL
                      │
             ┌────────┴────────┐
             │                 │
             ▼                 ▼
        Geometry Nodes       Python
             │                 │
             └────────┬────────┘
                      ▼
                 BLENDER SCENE
                      │
          ┌───────────┼───────────┐
          ▼           ▼           ▼
       Materials   Animation   Environment
          │           │           │
          └───────────┴───────────┘
                      ▼
                 FINAL SCENE
```

---

# 5. Tecnologías

## Core

* Blender
* Python
* Geometry Nodes
* Blender Python API

## IA

* Model Context Protocol (MCP)
* LLM compatible con herramientas MCP

## Opcional posteriormente

* OpenAI API
* Claude
* otros agentes MCP
* generación de texturas
* generación de assets

---

# 6. Estructura del proyecto

```text
ai-glade/
│
├── README.md
│
├── blender/
│   ├── addon/
│   │   ├── __init__.py
│   │   ├── operators.py
│   │   ├── properties.py
│   │   ├── panels.py
│   │   └── scene_manager.py
│   │
│   ├── geometry/
│   │   ├── wall.py
│   │   ├── room.py
│   │   ├── roof.py
│   │   ├── window.py
│   │   └── door.py
│   │
│   ├── materials/
│   │   ├── stone.py
│   │   ├── wood.py
│   │   └── roof.py
│   │
│   ├── environment/
│   │   ├── terrain.py
│   │   ├── vegetation.py
│   │   └── props.py
│   │
│   └── animation/
│       ├── construction.py
│       └── vegetation.py
│
├── mcp/
│   ├── server.py
│   ├── tools/
│   │   ├── house.py
│   │   ├── rooms.py
│   │   ├── walls.py
│   │   ├── roofs.py
│   │   └── environment.py
│   │
│   └── schemas/
│       └── house_schema.json
│
├── assets/
│   ├── vegetation/
│   ├── windows/
│   ├── doors/
│   ├── props/
│   └── materials/
│
├── examples/
│   ├── small_house.json
│   ├── medieval_house.json
│   └── cottage.json
│
└── tests/
    ├── test_house.py
    ├── test_rooms.py
    └── test_geometry.py
```

---

# 7. Fase 0 — Preparación

## Objetivo

Conseguir un entorno reproducible.

### Tareas

* Instalar Blender.
* Crear repositorio Git.
* Crear estructura de carpetas.
* Crear addon mínimo.
* Crear escena de prueba.
* Configurar Python.
* Crear sistema básico de logging.
* Crear primer test.

### Resultado

Blender debe poder ejecutar:

```python
create_house({
    "width": 10,
    "depth": 8
})
```

y producir una casa básica.

---

# 8. Fase 1 — Modelo paramétrico

Esta es probablemente la fase más importante.

Crear un `HouseModel`.

## Entidades

```text
House
 ├── Floor
 │    ├── Room
 │    ├── Wall
 │    ├── Door
 │    └── Window
 │
 ├── Roof
 │
 └── Environment
```

## House

```python
House(
    width,
    depth,
    floors
)
```

## Room

```python
Room(
    name,
    x,
    y,
    width,
    depth,
    floor
)
```

## Wall

```python
Wall(
    start,
    end,
    height,
    thickness
)
```

## Roof

```python
Roof(
    type="gable",
    pitch=35
)
```

---

# 9. Fase 2 — Generador de paredes

Primera pieza visual real.

Entrada:

```python
Wall(
    start=(0, 0),
    end=(6, 0),
    height=3,
    thickness=0.4
)
```

Salida:

```text
████████████████████
████████████████████
████████████████████
```

Pero con estética estilizada:

* piedras individuales
* pequeñas irregularidades
* esquinas suavizadas
* variación de tamaño
* pequeñas imperfecciones

## Importante

No generar cada piedra mediante objetos Blender independientes.

Preferiblemente:

```text
Wall
 ↓
Geometry Nodes
 ↓
Stone distribution
 ↓
Single optimized mesh
```

Esto será fundamental para mantener rendimiento.

---

# 10. Fase 3 — Habitaciones

Implementar:

```python
create_room(
    name="living_room",
    x=0,
    y=0,
    width=6,
    depth=5
)
```

El sistema debe generar automáticamente:

* paredes
* suelo
* conexiones con otras habitaciones

Ejemplo:

```text
┌───────────────┬──────────┐
│               │          │
│     SALÓN     │  COCINA  │
│               │          │
├───────────────┴──────────┤
│                          │
│        DORMITORIO        │
│                          │
└──────────────────────────┘
```

---

# 11. Fase 4 — Puertas y ventanas

Las aperturas deben formar parte del modelo paramétrico.

Ejemplo:

```json
{
  "type": "window",
  "wall": "north_01",
  "position": 0.5,
  "width": 1.4,
  "height": 1.2
}
```

Geometry Nodes debe generar:

* apertura
* marco
* cristal
* persiana opcional

La posición debe mantenerse aunque la pared cambie de tamaño.

---

# 12. Fase 5 — Tejados

Implementar inicialmente únicamente:

### V1

* tejado a dos aguas

### V2

* cuatro aguas
* tejado plano
* torre
* tejados múltiples

Parámetros:

```python
Roof(
    type="gable",
    pitch=35,
    overhang=0.5,
    material="wood_tile"
)
```

---

# 13. Fase 6 — Estética

Aquí comienza la transformación de "modelo Blender" a "Tiny Glade-like".

## Materiales

Crear un pequeño lenguaje visual:

```text
STONE
WOOD
PLASTER
ROOF
GLASS
GROUND
GRASS
```

Cada material tendrá variaciones procedurales.

### Piedra

* diferentes tamaños
* rotación aleatoria
* pequeñas variaciones de color
* juntas visibles

### Madera

* vetas
* irregularidad
* piezas ligeramente diferentes

### Tejados

* tejas individuales o instanciadas
* pequeñas variaciones
* bordes suaves

---

# 14. Fase 7 — Terreno

Crear:

```python
Terrain(
    size=50,
    resolution=64
)
```

Características:

* terreno procedural
* pequeñas elevaciones
* caminos
* zonas de hierba
* piedras
* árboles

El terreno deberá poder modificarse sin destruir la casa.

---

# 15. Fase 8 — Vegetación procedural

La vegetación será principalmente instanciada mediante Geometry Nodes.

Tipos iniciales:

```text
Grass
Flower
Bush
Tree
Rock
Mushroom
```

Reglas:

```text
cerca de agua       → vegetación húmeda

cerca de casa       → hierba baja

zona rocosa         → poca vegetación

bosque              → árboles densos
```

Esto permitirá generar automáticamente escenas que parezcan "vivas".

---

# 16. Fase 9 — Animaciones

No intentar animar cada objeto manualmente.

Crear un sistema de eventos.

```text
BUILD_WALL
BUILD_ROOF
ADD_WINDOW
GROW_TREE
LIGHT_WINDOW
```

Ejemplo:

```python
animate(
    event="BUILD_WALL",
    object=wall,
    duration=1.5
)
```

## Construcción

Secuencia:

```text
cimientos
    ↓
paredes
    ↓
ventanas
    ↓
puertas
    ↓
tejado
    ↓
vegetación
    ↓
decoración
```

Cada elemento debe poder reproducir una animación de construcción.

---

# 17. Fase 10 — MCP

Cuando el generador local funcione, añadir MCP.

No empezar por MCP.

Primero:

```text
Python → Blender
```

Después:

```text
MCP → Python → Blender
```

Esto reduce enormemente la complejidad de depuración.

---

# 18. Herramientas MCP iniciales

El servidor debería exponer herramientas de alto nivel.

## House

```text
create_house
delete_house
get_house
modify_house
```

## Rooms

```text
create_room
delete_room
resize_room
move_room
```

## Walls

```text
create_wall
modify_wall
delete_wall
```

## Openings

```text
add_window
remove_window
add_door
remove_door
```

## Roof

```text
create_roof
modify_roof
```

## Environment

```text
create_terrain
add_tree
add_vegetation
add_path
```

---

# 19. Ejemplo de interacción con IA

Usuario:

> Quiero una casa de campo de 100 m².

IA:

```text
create_house(
    width=10,
    depth=10,
    floors=1
)
```

Usuario:

> Añade un salón grande al sur y dos dormitorios al norte.

IA:

```text
create_room("living_room", ...)
create_room("bedroom_01", ...)
create_room("bedroom_02", ...)
```

Usuario:

> Haz el tejado más inclinado.

IA:

```text
modify_roof(
    pitch=42
)
```

Usuario:

> Pon ventanas grandes en el salón.

IA:

```text
add_window(
    room="living_room",
    size="large",
    count=3
)
```

---

# 20. Fase 11 — Comprensión de lenguaje natural

Una vez que MCP funcione, introducir una capa de interpretación.

No permitir que el LLM genere directamente código Blender arbitrario.

Preferir:

```text
Lenguaje natural
       ↓
Intent
       ↓
Structured command
       ↓
Validation
       ↓
MCP
       ↓
House Model
```

Ejemplo:

```json
{
  "action": "resize_room",
  "room": "living_room",
  "width_delta": 1.5
}
```

Esto permite validar las operaciones antes de modificar la escena.

---

# 21. Fase 12 — Restricciones arquitectónicas

Una vez funcionando el sistema básico, añadir validación.

Ejemplos:

* No permitir habitaciones con dimensiones imposibles.
* Evitar paredes superpuestas.
* Detectar puertas sin acceso.
* Detectar ventanas fuera de paredes.
* Detectar escaleras imposibles.
* Mantener superficies coherentes.
* Mantener conexiones entre habitaciones.

Esto convierte el proyecto progresivamente en una herramienta arquitectónica y no solamente visual.

---

# 22. Fase 13 — UI estilo Tiny Glade

Crear una interfaz sencilla dentro de Blender.

Herramientas:

```text
┌─────────────────────────────┐
│ AI GLADE                    │
├─────────────────────────────┤
│ 🧱 Wall                     │
│ 🚪 Door                     │
│ 🪟 Window                   │
│ 🏠 Room                     │
│ 🏡 Roof                     │
│ 🌳 Vegetation               │
│                             │
│       3D VIEWPORT           │
│                             │
│                             │
└─────────────────────────────┘
```

El objetivo es ocultar progresivamente la complejidad de Blender.

---

# 23. Fase 14 — Sistema de estilos

Separar geometría y estilo.

Ejemplo:

```text
House Model
      │
      ├── Medieval
      ├── Cottage
      ├── Modern
      ├── Scandinavian
      └── Fantasy
```

Una misma casa:

```text
10 × 12 m
```

puede visualizarse con diferentes estilos.

---

# 24. Fase 15 — Rendimiento

Objetivo:

```text
100+ edificios
1000+ árboles
10000+ elementos decorativos
```

sin convertir Blender en una presentación de diapositivas.

Principios:

* Geometry Nodes.
* Instancing.
* Collections.
* LOD.
* Evitar objetos individuales innecesarios.
* Generación bajo demanda.
* Ocultar detalles lejanos.
* Cachear geometría.

---

# 25. Roadmap

## Milestone 1 — Procedural House

* [ ] Addon Blender
* [ ] HouseModel
* [ ] Rooms
* [ ] Walls
* [ ] Roof
* [ ] Windows
* [ ] Doors

## Milestone 2 — Visual Quality

* [ ] Stone
* [ ] Wood
* [ ] Roof tiles
* [ ] Terrain
* [ ] Grass
* [ ] Trees
* [ ] Lighting

## Milestone 3 — Animation

* [ ] Wall construction
* [ ] Roof construction
* [ ] Window construction
* [ ] Vegetation growth
* [ ] Lighting effects

## Milestone 4 — AI

* [x] MCP server (mínimo: `mcp/server.py`, ver [Servidor MCP](#servidor-mcp))
* [x] House tools (`create_house`, `get_house`, `modify_house`, `render_house`, `export_house`)
* [ ] Room tools
* [ ] Wall tools
* [ ] Roof tools
* [ ] Environment tools

## Milestone 5 — Natural Language

* [ ] Intent parser
* [ ] Structured commands
* [ ] Validation
* [ ] Undo/rollback

## Milestone 6 — UX

* [ ] Custom Blender UI
* [ ] Drag & drop walls
* [ ] Visual room creation
* [ ] AI chat panel
* [ ] Style selector

---

# 26. Primer MVP concreto

El primer prototipo debe ser deliberadamente pequeño.

### Input

```python
create_house(
    width=10,
    depth=8,
    height=3,
    roof="gable"
)
```

### Output

Una casa que tenga:

```text
       /────────\
      /          \
     /   ROOF     \
    ┌──────────────┐
    │              │
    │     🪟       │
    │              │
    │  🚪          │
    │              │
    └──────────────┘
```

Con:

* paredes de piedra estilizadas
* tejado procedural
* puerta
* dos ventanas
* suelo
* iluminación
* cámara de diorama

### Segundo paso

Permitir:

```python
resize_house(
    width=12,
    depth=10
)
```

y que **toda la casa se regenere correctamente**.

### Tercer paso

Permitir:

```python
add_room(...)
```

### Cuarto paso

Conectar MCP.

---

# 27. Criterio de éxito del MVP

El MVP será considerado funcional cuando podamos hacer:

> "Crea una casa de 12 × 10 metros con dos habitaciones, salón, cocina, tejado a dos aguas y tres ventanas."

y obtener automáticamente una escena Blender coherente.

Posteriormente:

> "Haz el salón un 20% más grande y mueve la cocina al lado este."

sin tener que volver a modelar manualmente la casa.

---

# 28. Filosofía del proyecto

El objetivo no es hacer:

> **"IA que genera modelos 3D."**

El objetivo es hacer:

> **"Un sistema paramétrico de construcción 3D que una IA puede entender y manipular."**

Esa diferencia es fundamental.

Una IA que genera una malla puede producir algo bonito.

Una IA que entiende:

```text
Casa
 ├── planta
 ├── habitaciones
 ├── paredes
 ├── puertas
 ├── ventanas
 ├── tejado
 └── entorno
```

puede **razonar sobre la casa y modificarla**.

---

# 29. Objetivo final

La experiencia final debería parecerse conceptualmente a:

```text
              ┌───────────────────────┐
              │      AI GLade         │
              │                       │
              │ "Añade una terraza    │
              │  orientada al sur"    │
              └───────────┬───────────┘
                          │
                          ▼
                   ┌─────────────┐
                   │     MCP     │
                   └──────┬──────┘
                          │
                          ▼
                  ┌───────────────┐
                  │ HOUSE MODEL   │
                  └───────┬───────┘
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
       Geometry Nodes             Animation
              │                       │
              └───────────┬───────────┘
                          ▼
                    🏡 WORLD
```

El usuario no debería tener que pensar en vértices, topology, modifiers o nodes.

Debería pensar:

> **"Quiero construir esta casa."**

Y el sistema debería encargarse del resto.

---

# 30. Orden recomendado de implementación

**No intentar desarrollar todas las características simultáneamente.**

Orden estricto:

```text
1. HouseModel
       ↓
2. Walls
       ↓
3. Rooms
       ↓
4. Doors + Windows
       ↓
5. Roof
       ↓
6. Materials
       ↓
7. Terrain
       ↓
8. Vegetation
       ↓
9. Animation
       ↓
10. Python API
       ↓
11. MCP
       ↓
12. Natural Language
       ↓
13. UI
       ↓
14. Architectural constraints
       ↓
15. Performance
```

La prioridad inicial es conseguir **una casa procedural bonita y completamente regenerable**.

Una vez que eso funcione, añadir IA será relativamente sencillo.

## Prioridad inmediata: entorno de desarrollo con docker-compose

**Hacer cuanto antes**, en paralelo al orden anterior: poder probar todo en local
con `docker compose`, sin empaquetar ni ejecutar el servicio en un nodo Celaut
(el servicio Celaut sigue siendo el modo de despliegue, como ya se hace).

```text
docker-compose.yml
 ├── blender   → Blender 5.1 headless + servidor de chat (service/app), puerto 50051
 │               (misma imagen base que .service/Dockerfile; código montado como volumen
 │               para recargar sin reconstruir)
 └── web       → visor en el navegador, puerto 8080
                 habla con el chat y muestra los resultados
```

Requisitos:

* `blender-headless` en un contenedor: generar la casa, regenerarla y renderizar
  (borrador y final) sin pantalla, igual que en el microVM.
* Ver los resultados **en el navegador**: un servicio `web` pequeño que hable con
  el chat gRPC (los navegadores no hablan gRPC directo: pasarela HTTP/WebSocket o
  grpc-web) y muestre el historial, los render PNG, el progreso del render y
  enlaces de descarga de `house.blend` / JSON. Idealmente también un visor 3D de
  un export glTF (`<model-viewer>` o three.js), que se ve mejor que un PNG fijo.
* Volumen compartido (`./out`) con los archivos generados, para abrirlos también
  desde fuera del contenedor.
* Un solo comando: `docker compose up` y abrir `http://localhost:8080`.
* Los tests (`service/tests`, `tests`) se ejecutan con
  `docker compose run --rm blender pytest`.
* Sin GPU: render con CPU, igual que en el nodo.
* Opcional: añadir el addon de Blender y un servidor MCP al compose para probar
  también ese camino.

Hecho: ver [Entorno de desarrollo](#entorno-de-desarrollo-docker-compose), incluidos el
addon (`docker compose run --rm addon`) y el [servidor MCP](#servidor-mcp) (servicio `mcp`).

---

## Licencia

Inicialmente utilizar una licencia que permita experimentar con el proyecto y cambiarla posteriormente si se decide publicar el sistema.

---

## Estado

**🚧 Alpha — Milestone 1 implementado**

El **Milestone 1 (Procedural House)** ya funciona: modelo paramétrico, rooms,
walls, roof, windows, doors y el addon de Blender.

| Milestone 1 | Estado |
|---|---|
| Addon Blender | ✅ panel N `AI GLADE` + 4 operadores |
| HouseModel | ✅ `blender/model/` (Python puro, sin `bpy`) |
| Rooms | ✅ rectangulares, las paredes se derivan de ellas |
| Walls | ✅ una malla por pared, paredes compartidas deduplicadas |
| Roof | ✅ dos aguas (gable) con pitch + overhang |
| Windows | ✅ hueco booleano + marco + cristal |
| Doors | ✅ hueco booleano + jamba + hoja |

Extras del MVP (§2): terreno plano básico y árboles low-poly instanciados.

**Todavía NO**: paredes de piedra con Geometry Nodes, animación, tejados a cuatro
aguas. El MCP (§17) tiene un primer servidor mínimo sobre el código del chat
([Servidor MCP](#servidor-mcp)).

![small_house](docs/preview_small_house.png)
![cottage](docs/preview_cottage.png)

---

## Getting started

### Requisitos

* Blender **4.2+** (desarrollado y probado con 5.1.0)
* Python 3.9+ en el sistema, solo para los tests del modelo

### Generar una casa desde la línea de comandos

```bash
blender --background --python build_house.py -- examples/small_house.json \
    --out out/small_house.blend --render out/small_house.png
```

Opciones útiles:

```bash
# cambiar el tamaño y regenerar toda la casa (README §26, "segundo paso")
blender --background --python build_house.py -- examples/cottage.json \
    --resize 18 15 --render out/cottage_grande.png

# render rápido con Workbench, sin entorno
blender --background --python build_house.py -- examples/cottage.json \
    --engine WORKBENCH --no-environment --render out/rapido.png
```

### Instalar el addon

El addon es el paquete `blender/` entero (`blender/addon/` es solo su interfaz: los
operadores usan `blender/geometry` y `blender/model`). `blender/__init__.py` tiene
`bl_info` (sistema clásico) y `blender/blender_manifest.toml` el manifiesto de las
extensiones de 4.2+. El zip lo hace el propio Blender:

```bash
docker compose run --rm addon     # -> out/addon/ai_glade_house-0.1.0.zip (y lo prueba)
# o, con Blender instalado:
blender --command extension build --source-dir blender --output-dir out/addon
```

En Blender: `Edit > Preferences > Get Extensions > Install from Disk…` y elige el zip.
(Instalar la carpeta `blender/addon/` sola no funciona: Blender 5.1 falla con
`attempted relative import beyond top-level package`.)

El panel aparece en el viewport 3D, barra lateral `N`, pestaña **AI GLADE**:
ajusta ancho/fondo/plantas/pitch y pulsa **Generate House**. `Load JSON`
permite cargar modelos con varias habitaciones, que el panel por sí solo no
puede describir.

### Tests

Dos suites. La del modelo no necesita Blender:

```bash
python3 -m pytest tests/test_house.py tests/test_rooms.py -v
# 63 passed
```

La de geometría se ejecuta dentro de Blender:

```bash
blender --background --python tests/run_in_blender.py
# 33 passed, 0 failed
```

### Validar un modelo contra el esquema

```bash
pip install check-jsonschema
check-jsonschema --schemafile mcp/schemas/house_schema.json examples/*.json
```

---

## Entorno de desarrollo (docker compose)

Todo en local, sin empaquetar ni ejecutar el servicio en un nodo:

```bash
docker compose up          # la primera vez construye la imagen (unos minutos)
# abre http://localhost:8080
```

```text
docker-compose.yml
 ├── celaut     solo construye la imagen del servicio Celaut (.service/Dockerfile, sin cambios)
 ├── blender    esa imagen + pytest y grpcio-tools (dev/Dockerfile): servidor de chat en :50051
 ├── web        la misma imagen: pasarela HTTP del chat y visor en :8080 (web/)
 ├── mcp        la misma imagen: servidor MCP (mcp/server.py) en http://localhost:8765/mcp
 ├── mcp-stdio  (perfil stdio) el mismo servidor por stdio: docker compose run --rm -T mcp-stdio
 └── addon      (perfil addon) construye el addon, lo instala en Blender sin pantalla y usa sus
                operadores: docker compose run --rm addon
```

* **blender**: Blender 5.1.2 sin pantalla y el servidor de chat (`service/app`), con
  Cycles en la CPU como en el microVM. El repositorio se monta en `/src`: al guardar un
  `.py` de `service/` o `blender/` el servidor se reinicia solo (`dev/reload.py`), sin
  reconstruir. Un reinicio empieza una conversación nueva (el historial está en memoria,
  como en el nodo). `build_house.py` se lee en cada render, así que sus cambios no
  necesitan reinicio. El puerto 50051 queda abierto para cualquier cliente de
  `chat.proto` (`python3 client/chat_client.py localhost:50051 "hola"`).
* **web**: el navegador no habla gRPC, así que `web/gateway.py` (biblioteca estándar de
  Python + grpcio) mantiene un `Connect` con el chat y le da a la página un flujo
  Server-Sent Events y un `POST` para enviar. La página (`web/index.html`, HTML y JS sin
  compilar) muestra el historial, la tabla (`html`) y el formulario (`keyboard`) de cada
  respuesta, las sugerencias, el progreso del render, los PNG, los enlaces de descarga de
  `house.png`, `house.json`, `house.blend` y `house.glb` (por `FileService.DownloadFile`)
  y un visor 3D del glTF (`<model-viewer>` 4.0.0, copiado en `web/vendor/model-viewer/`
  con su licencia y servido por la pasarela: la página funciona sin red).
* **./out**: cada arranque del servidor escribe en `out/<fecha-hora>/render-NNN/`
  (`house.png`, `house.json`, `house.blend`, `house.glb`). La página lo lista en
  `http://localhost:8080/out/`. Los archivos son del usuario dueño del repositorio, no de
  root.
* Los stubs de `chat.proto` se generan al arrancar en `service/app/` (no se versionan).
* **mcp**: el [servidor MCP](#servidor-mcp) con las herramientas de la casa. Usa el mismo
  código que el chat (`service/app/architect.py` y `render.py`), se reinicia al guardar un
  `.py` como el chat y deja sus render en `out/mcp/<fecha-hora>/`. Solo escucha en
  `127.0.0.1` (las herramientas ejecutan Blender).
* **addon** (`docker compose run --rm addon`, `dev/addon.sh`): el camino del addon de
  Blender, sin pantalla. Construye la extensión con `blender --command extension build`
  (`out/addon/ai_glade_house-0.1.0.zip`, la que se instala en un Blender de escritorio), la
  valida, la instala en un Blender limpio como lo haría un usuario y usa sus operadores
  (`dev/addon.py`): valores del panel → **Generate House**, **Save JSON**, **Load JSON**
  (`examples/cottage.json` y el JSON guardado), un render borrador con Cycles y **Clear**.
  Deja `addon_house.json`, `.png`, `.blend` y el log en `out/addon/<fecha-hora>/`.

![visor web](docs/preview_compose_web.png)

Tests, con Blender de verdad:

```bash
docker compose run --rm blender pytest
# service/tests, tests, web/tests y mcp/tests: 102 passed, incluidos los 33 tests de
# geometría dentro de Blender (tests/test_in_blender.py), un render borrador real con glTF
# (service/tests/test_blender_render.py), el addon construido e instalado en Blender
# (tests/test_addon_in_blender.py) y un render del servidor MCP; sin Blender esos se saltan
```

Otras órdenes útiles:

```bash
docker compose run --rm blender blender --background --python build_house.py -- \
    examples/cottage.json --engine CYCLES --render /out/cottage.png --gltf /out/cottage.glb
docker compose run --rm -p 50052:50051 celaut     # la imagen Celaut tal cual, como en un nodo
CHAT_ADDR=localhost:9000 python3 web/gateway.py   # el visor contra un servicio en un nodo (nodo tunnel)
```

### Servidor MCP

`mcp/server.py` expone la casa del chat como herramientas MCP. Es una capa fina (§17:
`MCP → Python → Blender`): las herramientas llaman al código del servicio de chat, no a una
copia. `service/app/architect.py` cambia y valida la casa con las mismas reglas y límites que
una frase del chat (`Architect.change`, `load`, `revert`; las frases y las herramientas usan
las mismas funciones `set_*`) y `service/app/render.py` ejecuta `build_house.py` en Blender
sin pantalla. Solo la biblioteca estándar de Python: JSON-RPC 2.0 de MCP por stdio o por
Streamable HTTP (respuestas JSON, sin flujo SSE del servidor; `GET /mcp` da 405).

| Herramienta | Qué hace |
|---|---|
| `get_house` | resumen y JSON de la casa (`mcp/schemas/house_schema.json`) |
| `create_house` | casa nueva (10 × 8 m) o un ejemplo (`small_house`, `cottage`, `medieval_house`) + cambios |
| `modify_house` | `width`, `depth`, `area`, `floors`, `rooms`, `bedrooms`, `floor_height`, `roof_pitch`, `style`, `stone_walls`, `trees`, `seed`, `add_windows`, `remove_windows`, `name`; si un cambio no valida, la casa no cambia y la herramienta da error |
| `set_house_json` | carga un JSON de casa |
| `undo` | deshace el último cambio |
| `render_house` | render `draft` / `normal` / `high` (Cycles, CPU): rutas de `house.png`, `.json`, `.blend`, `.glb` y el PNG en la respuesta |
| `export_house` | `json` (sin Blender), `blend` y `glb` (de un render borrador) |

Una casa por cliente: por stdio hay una; por HTTP cada sesión (`Mcp-Session-Id`) tiene la
suya. Las rutas de los archivos son las del contenedor: `/out/…` es `./out/…`.

Conectar un cliente MCP, con `docker compose up` en marcha:

```jsonc
// Streamable HTTP
{ "mcpServers": { "blender-architecture": { "type": "http", "url": "http://localhost:8765/mcp" } } }

// stdio: el cliente arranca el servidor en un contenedor (no hace falta `up`)
{ "mcpServers": { "blender-architecture": {
    "command": "docker",
    "args": ["compose", "--project-directory", "/ruta/a/blender-architecture",
             "run", "--rm", "-T", "mcp-stdio"] } } }
```

Sin Docker, con Blender en el `PATH` (o `BLENDER_BIN`): `python3 mcp/server.py` (stdio) o
`python3 mcp/server.py --http 127.0.0.1:8765`; los render van a `out/mcp/` (o `WORK_DIR`).

Requisitos: Docker con Compose v2 y buildx 0.17 o más reciente (la imagen `blender` se
construye encima de la del servicio con `additional_contexts: service:celaut`).
Blender solo publica binarios Linux x86_64, así que en un Mac con Apple Silicon la imagen
corre emulada (más lenta).

---

## Cómo encaja (Milestone 1)

```text
examples/*.json
      ↓  House.from_dict()  +  House.validate()
HouseModel            ← Python puro, sin bpy, testeable con pytest
      ↓  Floor.walls()      ← las paredes se DERIVAN de las habitaciones
Walls / Openings
      ↓  generate_house()   ← borra la colección y reconstruye (idempotente)
Escena Blender
```

El modelo se guarda como JSON en la propia escena (`scene["aig_house"]`), así
que un `.blend` conserva su descripción paramétrica y se puede regenerar.

### Próximo objetivo

**Milestone 2 — Visual Quality**: piedra y madera procedurales, tejas,
terreno real, hierba e iluminación.

---

## Servicio Celaut (chat)

El repositorio es también un servicio Celaut: un microVM con Blender 5.1 sin
pantalla y un servidor de chat que sigue la interfaz **chat** de superapp
(`celaut-project/superapp` → `docs/celaut/chat.md`, revisión 6; gRPC sobre HTTP/2
en claro). Se habla con él desde la app superapp o desde cualquier cliente de
`chat.proto`. Usa widgets ```` ```html ````, formularios ```` ```keyboard ````
y archivos por hash SHA3-256.

```text
superapp ──gRPC h2c──▶ slot :50051 (http2 / grpc / chat)
                       service/app/server.py    ChatService + FileService
                       service/app/chat.py      historial, secuencia, eventos de Connect, archivos
                       service/app/architect.py lee la frase → cambia el House → widget + teclado
                       service/app/render.py    blender --background … build_house.py (Cycles, CPU)
```

**Un turno.** El usuario escribe en inglés o en español; no hay modelo de IA
ni red: un analizador de frases cambia el modelo paramétrico (`blender.model`)
y `House.validate()` decide. Un cambio que no valida no se guarda y la
respuesta dice por qué. Cada respuesta lleva una tabla (bloque `html`), un
formulario (bloque `keyboard`: ancho, fondo, plantas, pendiente, estilo,
árboles, muros de piedra y **Aplicar y renderizar**) y 3 sugerencias. El título
de la conversación es el tamaño de la casa.

| El usuario dice | Qué hace |
|---|---|
| `Crea una casa de 120 m² con dos plantas y tres dormitorios` | 2 plantas, 60 m² por planta, salón + cocina abajo y 3 dormitorios arriba |
| `12 x 9`, `ancho 14`, `fondo 10`, `más grande`, `más ancha` | Cambia la planta con `House.resize()` (los huecos guardan su posición) |
| `3 plantas`, `añade una planta`, `quita una planta` | Copia la planta de arriba (la puerta pasa a ser ventana) o quita la última |
| `4 habitaciones`, `3 dormitorios` | Rehace las plantas como una fila de habitaciones con puerta y ventanas |
| `pendiente 40`, `estilo medieval`, `muros de piedra`, `8 árboles`, `semilla 3`, `otra variación` | Campos del `House` y del `Roof` |
| `añade una ventana`, `quita una ventana` | Ventana en el hueco libre más grande de una pared exterior |
| `ejemplo cottage`, `ejemplo medieval`, `nueva casa`, un JSON pegado | Carga `examples/*.json`, la casa por defecto o el JSON (validado) |
| `json`, `deshacer`, `ayuda` | Muestra el modelo, deshace (hasta 20 pasos), ayuda |
| `renderiza` / `renderiza borrador` / `renderiza alta` | Render 1024×768 / 640×480 / 1600×1200 |

Solo existe el tejado a dos aguas (Milestone 1): `tejado plano` o `a cuatro
aguas` reciben esa respuesta.

**Un render.** La respuesta crece mientras Cycles renderiza (texto y eventos
`MessageProgress` con las muestras). Un mensaje abierto no puede recibir partes
que no son texto (chat.md 5.2), así que los archivos llegan en un segundo
mensaje del asistente con el mismo `reply_to_message_id`: `image/png` (el
render), `application/json` (el modelo, `house.json`) y
`application/x-blender` (la escena, `house.blend`), y `model/gltf-binary` (la escena
en glTF, `house.glb`, para un visor 3D) si Blender lo pudo exportar. El cliente los descarga
con `FileService.DownloadFile` por su hash SHA3-256. El usuario solo envía
texto: `accepted_mime_types` está vacío y una subida recibe `unsupported_media`.

**Empaquetado.** `.service/` en la raíz:
`service.json` (slot `http2`/`grpc`/`chat` en el puerto 50051, `linux/amd64`,
2 CPU, 2 GiB, 4 GiB de disco, sin red ni variables), `pack_config.json` (lista
`include`) y el `Dockerfile` (Blender 5.1.2 oficial comprobado por sha256, sin
los kernels de GPU; los stubs de `chat.proto` se generan en una etapa de
construcción; un render de 1 muestra en la construcción comprueba las
bibliotecas). Blender no publica binarios Linux arm64, así que no hay variante
arm64.

```bash
nodo pack .                          # en un nodo x86_64 con KVM
nodo execute <service_id>            # el slot del chat sale en Instance.uri_slot
python3 client/chat_client.py <host:puerto> "Crea una casa de 120 m2 con dos plantas" "renderiza borrador"
```

**Tests** (sin Blender: un renderizador falso escribe los archivos):

```bash
python3 -m venv .venv && .venv/bin/pip install -r service/requirements-dev.txt
PATH=$PWD/.venv/bin:$PATH sh service/gen_proto.sh
.venv/bin/python -m pytest -q service/tests tests
```

`service/proto/chat.proto` es una copia de `docs/celaut/chat.proto` de superapp
(master 9e5501f0, el archivo cambió por última vez en a495fbb6); si la especificación
cambia, se copia el archivo entero. Esa copia ya trae la ronda 12 de chat.md (§5.9,
**propuesta, pendiente de revisión**): las partes `contract` (`ContractCard`) y `service`
(`ServiceCard`) de un mensaje del asistente. Es un añadido puro (campos 8 y 9 de
`ContentPart` y mensajes nuevos), así que no cambia nada en el cable: el servicio no las
envía y rechaza un mensaje de usuario que las traiga (como cualquier parte que un cliente
no puede enviar), y el visor web las ignora, como pide chat.md a un cliente que no las
conoce. Si la ronda 12 cambia al aceptarse, se vuelve a copiar.
