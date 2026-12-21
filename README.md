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

Hecho (diciembre de 2026): reglas duras (rechazan el cambio) y blandas (avisan, con dónde),
`check_house` en MCP, avisos con cada cambio, marcas y lista en la vista 3D, "revisa la casa" en
la caja de órdenes. Ver [Reglas de arquitectura](#reglas-de-arquitectura-revisar-la-casa).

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

Hecho (diciembre de 2026) **en la web, no dentro de Blender**: Blender por noVNC va a ~10
imágenes/s en la CPU, poco para construir arrastrando, así que la web abre en **Diseñar**, una
vista 3D ligera en el navegador (three.js) con estas herramientas (habitación, pared, puerta,
ventana, tejado, árbol, estilo) y Blender sigue siendo el motor (enlace en vivo, render,
animación, Home Builder). Ver [La web: Diseñar](#la-web-diseñar-la-casa-con-el-ratón).

Y **dentro de Blender** (diciembre de 2026): el panel **AI GLADE** del addon, en la barra
lateral (N), con las mismas herramientas en botones, una caja de órdenes y los estilos; en el
editor de la web comparte la casa y el historial con la página y los agentes. Ver
[El panel AI GLADE](#el-panel-ai-glade-blender).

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

Hecho (diciembre de 2026): los cinco estilos existen en el modelo (`modify_house style`), en
Blender (paredes, tejas, hastiales, marcos, puertas, muebles, escaleras y la construcción por
defecto) y en la vista 3D (botones de estilo); el escandinavo es el último: paredes rojo Falu,
marcos blancos, tejas negras, hastiales sin entramado, muebles de abedul y blanco, escalera
abierta y una casa de madera (CLT + lana mineral, triple vidrio). Frases: "estilo escandinavo",
"hazla nórdica", "scandinavian style".

![el mismo salón y comedor en estilo escandinavo, por fuera y por dentro](docs/preview_scandinavian.png)

---

# 24. Fase 15 — Rendimiento

Objetivo:

```text
100+ edificios
1000+ árboles
10000+ elementos decorativos
```

sin convertir Blender en una presentación de diapositivas.

Hecho (diciembre de 2026): el modelo es un plan de **varios edificios**
([Varios edificios](#varios-edificios)); además, un *sitio* de prueba (muchas casas,
árboles y elementos decorativos) existe para medir y renderizar, en Blender
(`blender/geometry/site.py`) y en la vista 3D (`web/builder/village.js`), con caché de la
geometría de cada casa distinta, instancias, colecciones, LOD (casas lejanas como un prisma y
su tejado; piedras lejanas ocultas) y Geometry Nodes para árboles y piedras. Ver
[Rendimiento: muchas casas](#rendimiento-muchas-casas).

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

* [x] Addon Blender
* [x] HouseModel
* [x] Rooms
* [x] Walls
* [x] Roof
* [x] Windows
* [x] Doors

## Milestone 2 — Visual Quality

* [x] Stone (ver [Materiales](#materiales-milestone-2))
* [x] Wood
* [x] Roof tiles
* [x] Terrain (ver [Terreno, vegetación e iluminación](#terreno-vegetación-e-iluminación-milestone-2))
* [x] Grass
* [x] Trees
* [x] Lighting

## Milestone 3 — Animation

* [x] Wall construction (ver [Animación de la construcción](#animación-de-la-construcción-milestone-3))
* [x] Roof construction
* [x] Window construction
* [x] Vegetation growth
* [x] Lighting effects

## Milestone 4 — AI

* [x] MCP server (mínimo: `mcp/server.py`, ver [Servidor MCP](#servidor-mcp))
* [x] House tools (`create_house`, `delete_house`, `get_house`, `modify_house`, `render_house`, `export_house`)
* [x] Room tools (`create_room`, `delete_room`, `resize_room`, `move_room`)
* [x] Wall tools (`create_wall`, `modify_wall`, `delete_wall`; y las de huecos: `add_window`, `remove_window`, `add_door`, `remove_door`)
* [x] Roof tools (`create_roof`, `modify_roof`)
* [x] Environment tools (`create_terrain`, `add_tree`, `add_vegetation`, `add_path`)

## Milestone 5 — Natural Language

* [x] Intent parser (ver [Lenguaje natural](#lenguaje-natural-milestone-5); reglas en español e inglés, sin LLM)
* [x] Structured commands (las herramientas MCP como datos: `{"action": …}`)
* [x] Validation (esquema de la herramienta + `House.validate()` tras cada orden; los motivos en el idioma del usuario)
* [x] Undo/rollback (un lote es todo o nada; deshacer / rehacer de varios pasos)

## Milestone 6 — UX

Sin chat (diciembre de 2026): la UX es la de la web, que es Blender en el navegador, y la del
addon dentro de ese Blender; los agentes usan el MCP. Cada punto se hace en el addon (o en la
página) y se ve igual en un Blender de escritorio con el addon.

* [x] Custom Blender UI → el panel **AI GLADE** del addon (barra lateral N del editor de la
  web o de un Blender de escritorio): la casa, caja de órdenes, herramientas, estilos, edificios,
  reglas, render y animación, por el mismo camino que la web (ver [El panel AI GLADE](#el-panel-ai-glade-blender))
* [x] Drag & drop walls → en la vista **Diseñar** de la web (three.js), no en Blender: arrastrar
  una pared la mueve (`modify_wall`); ventanas y puertas con un clic y se deslizan por la pared
* [x] Visual room creation → ídem: arrastrar en el suelo dibuja una habitación (`create_room`)
* [x] ~~AI chat panel~~ → la **caja de órdenes** de la web: una frase en español o inglés →
  `interpret` → `execute_commands` en la casa abierta, con deshacer / rehacer; no es un chat
* [x] Style selector → botones de estilo de la vista **Diseñar** (y "estilo medieval" en la caja
  de órdenes) y del panel AI GLADE del addon (los cinco estilos)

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

Hecho (diciembre de 2026): las dos frases, tal cual, en la caja de órdenes de la web o por
MCP (`interpret` + `execute_commands`), dan una casa de 12 × 10 m con dos dormitorios, salón y
cocina repartidos en la planta, la entrada en el salón, una puerta a cada habitación, tres
ventanas en paredes exteriores, tejado a dos aguas y ningún problema en `check_house`; luego
el salón crece un 20 % y la cocina pasa al lado este, en un lote (un paso de deshacer). Son
tests de aceptación (`service/tests/test_mvp.py`, `tests/test_program.py`, en Blender
`tests/test_geometry.py`). Ver [Una casa desde su programa](#una-casa-desde-su-programa-27).

![las dos frases en la caja de órdenes: el salón un 20 % más grande, la cocina al este](docs/preview_mvp.png)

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

Hecho (diciembre de 2026) el ejemplo: "Añade una terraza orientada al sur" (en la caja de
órdenes de la web, por MCP o con la herramienta **Terraza** de la vista 3D) pone una terraza en
la fachada sur con una puerta que da a ella; ver [Terrazas y balcones](#terrazas-y-balcones-29).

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
En diciembre de 2026 el chat se quitó: la web es ahora Blender en el navegador (perfil
`editor`) y los agentes usan el MCP (ver [Interfaces](#interfaces-la-web-para-las-personas-el-mcp-para-los-agentes)).

---

## Licencia

Inicialmente utilizar una licencia que permita experimentar con el proyecto y cambiarla posteriormente si se decide publicar el sistema.

---

## Estado

**🚧 Alpha — Milestones 1 a 6 implementados**

El **Milestone 1 (Procedural House)** ya funciona: modelo paramétrico, rooms,
walls, roof, windows, doors y el addon de Blender. El **Milestone 2 (Visual
Quality)** también: piedra, madera y tejas; terreno, hierba, árboles e iluminación. Y el
**Milestone 3 (Animation)**: la construcción en vídeo (cimientos, muros, ventanas, puertas
y tejado), el jardín que crece sobre la tierra de la obra y la primera tarde, con el sol
que se pone y las ventanas que se encienden, con la cámara en una órbita lenta alrededor de
la casa; un MP4 desde el MCP y la línea de órdenes. Y el **Milestone 4 (AI)**: el
servidor MCP con todas las herramientas de §18 (casa, habitaciones, paredes, huecos, tejado y
entorno). Y el **Milestone 5 (Natural Language)**: una frase se
convierte en intenciones y en órdenes estructuradas (las herramientas como datos), que se
validan antes de tocar la casa y se aplican todo o nada, con deshacer y rehacer. Y el
**Milestone 6 (UX)**: la vista **Diseñar** de la web (dibujar habitaciones, arrastrar paredes,
estilos, caja de órdenes) y el panel **AI GLADE** del addon dentro de Blender, los dos sobre la
misma casa y el mismo historial. Y empieza la
**física del edificio** con el Código Técnico de la Edificación (CTE) como referencia: de qué
está hecha la casa (capas de cada muro, cubierta y suelo; ventanas; emplazamiento y zona
climática) y sus [estudios](#estudios) (estimaciones, no una herramienta certificada del CTE).

| Milestone 1 | Estado |
|---|---|
| Addon Blender | ✅ panel N `AI GLADE` + 4 operadores |
| HouseModel | ✅ `blender/model/` (Python puro, sin `bpy`) |
| Rooms | ✅ rectangulares o polígonos de lados rectos en cualquier ángulo (`docs/FREE_FORM.md`), las paredes se derivan de ellas |
| Walls | ✅ una malla por pared, paredes compartidas deduplicadas |
| Roof | ✅ dos aguas (uno por ala), cuatro aguas o plano sobre cualquier planta (esqueleto recto), pitch + overhang |
| Windows | ✅ hueco booleano + marco + cristal |
| Doors | ✅ hueco booleano + jamba + hoja |

| Milestone 2 | Estado |
|---|---|
| Stone | ✅ muros de piedra con Geometry Nodes (`stone_walls`), una malla por pared; material `STONE` dibujado en los demás |
| Wood | ✅ vetas, cada pieza distinta; puerta de tablas, dinteles, alféizares, entramado en los hastiales |
| Roof tiles | ✅ tejas una a una con Geometry Nodes, con variaciones, bordes suaves y caballete |
| Terrain | ✅ `Terrain(size=50, resolution=64)` en el modelo: colinas, explanada bajo la casa, camino desde la puerta, zonas |
| Grass | ✅ matas de hierba y flores instanciadas con Geometry Nodes según las zonas |
| Trees | ✅ árboles redondos y pinos, arbustos, rocas, setas y el bosque, instanciados con Geometry Nodes |
| Lighting | ✅ sol cálido de sombras suaves, cielo en degradado, AgX, Cycles rápido en CPU |

| Milestone 3 | Estado |
|---|---|
| Wall construction | ✅ los muros suben hilada a hilada (piedra a piedra con `stone_walls`), con sus huecos |
| Roof construction | ✅ los hastiales suben, los faldones se entablan y se tejan desde el alero, luego el caballete |
| Window construction | ✅ ventanas y puertas aparecen enteras (marco, vidrio, alféizar, dintel) |
| Vegetation growth | ✅ la tierra de la obra se cubre de hierba y flores, crecen árboles y arbustos, luego las piedras del camino y las setas |
| Lighting effects | ✅ atardecer: el sol baja y se calienta, el cielo pasa al crepúsculo y las ventanas se encienden una a una |

| Milestone 5 | Estado |
|---|---|
| Intent parser | ✅ reglas en español e inglés (`service/app/intents.py`): frase → cláusulas → intenciones → órdenes; valores relativos, habitaciones por su nombre o su tipo, varios pasos, preguntas cuando es ambigua; sin LLM (enchufable) |
| Structured commands | ✅ `{"action": <herramienta>, …}`: el esquema de cada orden es el de su herramienta MCP (`service/app/tools.py`) |
| Validation | ✅ esquema + `House.validate()` tras cada orden y tras el JSON; una orden rechazada no cambia la casa y dice cuál y por qué |
| Undo/rollback | ✅ un lote es todo o nada y un solo paso de deshacer; deshacer / rehacer (20 pasos) por MCP |

| Física del edificio (CTE) | Estado |
|---|---|
| Construcción | ✅ capas (material + espesor) de fachadas, tabiques, cubierta, solera y forjados; ventanas (vidrio, marco, U, g); emplazamiento (zona climática DB-HE por provincia y altitud, norte, n50); el grosor de los muros sale de sus capas; U de cada elemento (DA DB-HE/1) |
| Energía (CTE DB-HE, mensual) | ✅ envolvente leída del modelo (U·A + puentes térmicos ψ·L medidos), ventilación DB-HS 3 + infiltración n50, demanda mensual de calefacción y refrigeración (UNE-EN ISO 13790, clima de referencia del CTE, Anejo D) y comprobaciones DB-HE (U, K, q_sol;jul, n50) |
| Exportación a EnergyPlus | ✅ `house.idf` (una zona, construcciones de las capas, ventanas, Anejo D, cargas ideales) + EPW del clima de referencia del CTE; perfil opcional `energyplus` de compose que lo simula y compara con el método mensual |
| Acústica (CTE DB-HR) | ✅ R_A de cada elemento (ley de masa del DB-HR + doble hoja por UNE-EN ISO 12354-1), D2m,nT,Atr de fachada y cubierta de cada habitación frente a la tabla 2.1 (ruido exterior Ld del emplazamiento), tabiquería ≥ 33 dBA, tiempo de reverberación por habitación (Sabine) |
| Luz natural | ✅ factor de luz diurna medio de cada habitación (fórmula de BRE 209 / BS 8206-2: área de vidrio, transmisión luminosa, ángulo de cielo con las obstrucciones del emplazamiento, reflectancias) frente a 2 / 1,5 / 1 % (cocina / estancia / dormitorio) |
| Condensaciones | ✅ superficiales (f_Rsi frente a f_Rsi,min del DA DB-HE/2) e intersticiales (Glaser en enero y balance mensual de UNE-EN ISO 13788: dónde, cuánta agua, si se seca); orden `set_vapour_barrier` |

**Todavía NO**: agua (y su vegetación húmeda), un LLM detrás del analizador (es opcional y está
por decidir). (Los tejados a cuatro aguas y sobre cualquier planta, también en L, ya existen:
tabla del Milestone 1.) Interfaces: la web (Blender en el navegador) para
las personas y el [servidor MCP](#servidor-mcp) (§17) para los agentes; no hay chat.

![small_house](docs/preview_small_house.png)
![cottage](docs/preview_cottage.png)
![medieval_house](docs/preview_medieval_house.png)
![construcción del cottage](docs/preview_construction.gif)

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

# primer plano, cámara baja (para ver las piedras y las tejas)
blender --background --python build_house.py -- examples/cottage.json \
    --zoom 1.9 --camera-angle 12 --engine CYCLES --render out/cottage_cerca.png

# render rápido con Workbench, sin entorno
blender --background --python build_house.py -- examples/cottage.json \
    --engine WORKBENCH --no-environment --render out/rapido.png

# la construcción en vídeo (§16): el borrador de animate_house, 480×360, 4 muestras, 24 fps
blender --background --python build_house.py -- examples/cottage.json \
    --animate out/cottage.mp4 --fps 24 --engine CYCLES --samples 4 --width 480 --height 360

# algunos fotogramas en PNG para mirarlos (uno de cada 10)
blender --background --python build_house.py -- examples/cottage.json \
    --animate out/cottage_frames --frames 1-150:10 --engine CYCLES --samples 8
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

El panel aparece en el viewport 3D, barra lateral `N`, pestaña **AI GLADE** (ver
[El panel AI GLADE](#el-panel-ai-glade-blender)); debajo, **Parametric house**: ajusta
ancho/fondo/plantas/pitch y pulsa **Generate House**; `Load JSON` carga cualquier modelo.

### El panel AI GLADE (Blender)

![el panel AI GLADE en el Blender del editor de la web](docs/preview_glade_panel.png)

`blender/addon/glade.py`, el mockup de §22 hecho panel:

* **La casa**: su resumen (tamaño, plantas, habitaciones, ventanas, puertas, escaleras,
  estilo; de un sitio, cuántos edificios y cuál es el activo) y por dónde van los cambios.
* **Caja de órdenes**: una frase en español o inglés (`añade un dormitorio al norte`, `make the
  kitchen 1 m wider`, `deshaz`) → `interpret` → `execute_commands`; la respuesta (cambios,
  pregunta con sus opciones, por qué se rechaza, avisos de las reglas) debajo.
* **Deshacer / Rehacer** con cuántos pasos hay de cada uno.
* **Herramientas**: + Habitación (al este), Ventana, Puerta, Escalera (y Terraza cuando el modelo
  las tiene), en la habitación elegida o donde quepan; cada botón es una orden estructurada.
* **Estilo**: los cinco estilos (`modify_house style`), el actual marcado.
* **Edificios**: los de un sitio; un clic lo hace activo (`set_active_building`).
* **Revisar**: las reglas de arquitectura (`rules.check`), errores y avisos en el idioma de Blender.
* **Render** (un borrador: por el servidor MCP si lo hay, con sus ficheros en `out/`; si no, de
  esta escena con Workbench) y **Animar** (la construcción en la línea de tiempo de esta escena,
  y la reproduce).

**El mismo camino que la web** (`blender/addon/hub.py`): con un servidor MCP (el editor de
compose y el servicio Celaut le dan `AIG_HUB_URL` y `HUMAN_TOKEN`), cada frase, botón, estilo,
deshacer y rehacer del panel es un `POST /human`, como la caja de órdenes de la página: el mismo
analizador, el mismo ejecutor y **el mismo historial** (deshacer en Blender quita un cambio
hecho en la web, y al revés), y la casa vuelve a este Blender por el enlace en vivo. Las
peticiones van en un hilo, así que Blender sigue dibujando (y contestando al enlace en vivo,
que el servidor usa mientras trabaja). Sin servidor (un Blender de escritorio con el addon), el
panel trabaja sobre la casa de la escena con un historial propio: las frases necesitan el
repositorio (`REPO_DIR` o "Repository" en Connection), los botones, los estilos y deshacer
funcionan solo con el modelo del addon.

### Tests

Dos suites. La del modelo no necesita Blender:

```bash
python3 -m pytest tests/test_house.py tests/test_rooms.py tests/test_environment.py \
    tests/test_animation.py -v
# 99 passed
```

La de geometría (y la de la animación, `tests/test_animation_blender.py`) se ejecuta
dentro de Blender:

```bash
blender --background --python tests/run_in_blender.py
# 67 passed, 0 failed
```

### Validar un modelo contra el esquema

```bash
pip install check-jsonschema
check-jsonschema --schemafile mcp/schemas/house_schema.json examples/*.json
```

---

## Interfaces: la web para las personas, el MCP para los agentes

Desde diciembre de 2026 no hay chat (se quitó la interfaz chat.md / gRPC). Hay dos interfaces,
las mismas en local (docker compose) y en el servicio Celaut:

```text
persona ── navegador ── web (:8080) ── noVNC ── Blender 5.1 GUI (el editor)  ◀── enlace en vivo ──┐
agente  ── cliente MCP ── servidor MCP (:8765/mcp, o stdio) ── service/app ── Blender sin pantalla │
                                │                                     (render, vídeo, exportar) │
                                └──────────── cada casa nueva ────────────────────────────────────┘
```

* **Personas: la web.** La página abre en **Diseñar**: una vista 3D en el navegador (three.js)
  donde la casa se construye con el ratón a la velocidad del navegador; cada gesto son órdenes
  estructuradas del mismo ejecutor que usa el MCP. A un clic, la pestaña **Blender**: Blender
  entero en el navegador (la interfaz completa, con el addon AI GLADE y Home Builder 5). Y una
  **caja de órdenes** (una frase → las órdenes del analizador de reglas) y un panel con los
  render, vídeos y exportaciones de `./out`. Lo
  que cambian los agentes se reconstruye en ese Blender; lo que una persona cambia ahí (caja de
  órdenes, panel AI GLADE, *Load JSON*) es lo que la siguiente herramienta toma.
* **Agentes: el servidor MCP.** Todas las operaciones de la casa son herramientas MCP:
  crear y cambiar la casa, órdenes estructuradas, interpretar una frase, deshacer / rehacer,
  estudios, render, vídeo y exportaciones. **Una sesión MCP a la vez** por instancia (hay un
  solo editor): ver [Una sesión por instancia](#una-sesión-por-instancia).

### Entorno de desarrollo (docker compose)

Todo en local, sin empaquetar ni ejecutar el servicio en un nodo:

```bash
docker compose --profile editor up   # la primera vez construye las imágenes (unos minutos)
# personas: http://localhost:8080      agentes: http://localhost:8765/mcp
docker compose up                    # solo el servidor MCP, sin editor
```

```text
docker-compose.yml
 ├── celaut     solo construye la imagen del servicio Celaut (.service/Dockerfile)
 ├── blender    esa imagen + pytest (dev/Dockerfile), para órdenes sueltas: docker compose run --rm blender pytest
 ├── mcp        la misma imagen: servidor MCP (mcp/server.py) en http://localhost:8765/mcp
 ├── mcp-stdio  (perfil stdio) el mismo servidor por stdio: docker compose run --rm -T mcp-stdio
 ├── editor     (perfil editor) Blender con su interfaz en una pantalla virtual (Xvnc + noVNC)
 ├── web        (perfil editor) la página de las personas en http://localhost:8080 (web/)
 ├── addon      (perfil addon) construye el addon, lo instala en Blender sin pantalla y usa sus
 │              operadores: docker compose run --rm addon
 └── energyplus (perfil energyplus) EnergyPlus y los climas del CTE (ver Exportación a EnergyPlus)
```

* El repositorio se monta en `/src`: al guardar un `.py` de `service/`, `blender/` o `mcp/` el
  servidor MCP se reinicia solo (`dev/reload.py`), sin reconstruir (las sesiones empiezan de
  nuevo: las casas están en memoria, como en el nodo). `build_house.py` se lee en cada render.
* **./out**: cada arranque del servidor MCP escribe en `out/mcp/<fecha-hora>/render-NNN/`
  (`house.png`, `house.json`, `house.blend`, `house.glb`, `house.mp4`, `house.idf`…). Los
  archivos son del usuario dueño del repositorio, no de root. La web los lista.
* **addon** (`docker compose run --rm addon`, `dev/addon.sh`): el camino del addon de
  Blender, sin pantalla. Construye la extensión con `blender --command extension build`
  (`out/addon/ai_glade_house-0.1.0.zip`, la que se instala en un Blender de escritorio), la
  valida, la instala en un Blender limpio como lo haría un usuario y usa sus operadores
  (`dev/addon.py`): valores del panel → **Generate House**, **Save JSON**, **Load JSON**
  (`examples/cottage.json` y el JSON guardado), un render borrador con Cycles y **Clear**.
  Deja `addon_house.json`, `.png`, `.blend` y el log en `out/addon/<fecha-hora>/`.

Tests, con Blender de verdad:

```bash
docker compose run --rm blender pytest
# service/tests, tests, web/tests y mcp/tests, incluidos los tests de geometría dentro de
# Blender (tests/test_in_blender.py), un render borrador real con glTF
# (service/tests/test_blender_render.py), el addon construido e instalado en Blender
# (tests/test_addon_in_blender.py) y un render del servidor MCP; sin Blender esos se saltan
docker compose --profile editor run --rm editor pytest tests/test_live.py \
    tests/test_live_in_blender.py tests/test_homebuilder_in_blender.py
# (tests/test_homebuilder_in_blender.py también corre en `blender`: Home Builder 5 está en la
# imagen del servicio)
```

Otras órdenes útiles:

```bash
docker compose run --rm blender blender --background --python build_house.py -- \
    examples/cottage.json --engine CYCLES --render /out/cottage.png --gltf /out/cottage.glb
# la imagen Celaut tal cual, como en un nodo: MCP en :8765 y la web en :8080
docker compose run --rm -p 127.0.0.1:8765:8765 -p 127.0.0.1:8080:8080 celaut
```

Requisitos: Docker con Compose v2 y buildx 0.17 o más reciente (la imagen `blender` se
construye encima de la del servicio con `additional_contexts: service:celaut`).
Blender solo publica binarios Linux x86_64, así que en un Mac con Apple Silicon la imagen
corre emulada (más lenta).

### La web: Diseñar (la casa con el ratón)

```bash
docker compose --profile editor up
# abre http://localhost:8080 (Diseñar; la pestaña Blender al lado, o http://localhost:8080/#blender)
```

![Diseñar: arrastrar en el suelo dibuja una habitación; las paredes suben bajo el ratón](docs/preview_web_builder.png)

![arrastrar una habitación, una ventana con un clic, mover una pared](docs/preview_web_builder.gif)

La página abre en **Diseñar**: la casa en 3D en el navegador (three.js 0.187, en
`web/vendor/three/`, sin CDN), con un aspecto propio (colores suaves, hiladas de piedra, filas de
tejas, tablas de madera pintadas en un `<canvas>`, sombras suaves). Todo con el ratón, sin
menús; cada gesto se ve al instante (la casa se vuelve a mallar en cada imagen, ~1,5 ms el
cottage) y se manda al soltar:

| gesto | qué hace | orden estructurada |
| --- | --- | --- |
| arrastrar en el suelo | dibuja una habitación (se ajusta a las paredes que hay a 0,4 m, si no a una rejilla de 0,25 m; mínimo 1,5 m; se ven las medidas) | `create_room` |
| arrastrar una pared | la mueve (y las habitaciones a los dos lados, como `modify_wall`); una pared en ángulo, a lo largo de su normal | `modify_wall` |
| herramienta **Polígono** + clic en cada esquina | una habitación de cualquier forma: cada lado en pasos de 15° y de 0,25 m (Mayús: libre), se ajusta a las esquinas que hay a 0,4 m; clic en la primera esquina, doble clic o Intro la cierra; Retroceso quita la última esquina, Esc cancela | `create_room {points}` |
| herramienta **Tabique** + arrastrar a través de una habitación | una pared en cualquier ángulo (15°; Mayús: libre) que la parte en dos | `create_wall {start, end}` |
| 2 aguas · 4 aguas · Plano | el tipo de tejado (sobre cualquier planta) | `modify_roof {type}` |
| arrastrar el suelo de una habitación (⌂ oculta el tejado) | la mueve, ajustando sus lados a los de las demás | `move_room` |
| herramienta Ventana / Puerta + clic en una pared | la pone ahí (se ve antes, al pasar el ratón) | `add_window` / `add_door` |
| arrastrar una ventana o una puerta | la desliza por su pared | `remove_*` + `add_*` en un lote (un paso de deshacer) |
| arrastrar el tejado arriba / abajo | más o menos pendiente (10–60°) | `modify_roof` |
| herramienta Árbol + clic en el jardín / en un árbol | un árbol justo ahí / lo quita | `add_tree {x, y}` / `remove_tree` |
| Cottage · Medieval · Moderna · Fantasía · Escandinava | el estilo | `modify_house` |
| Casa · P0 · P1 … · + | la planta en la que se dibuja y se elige: las de arriba se ocultan, las de abajo se ven transparentes (sin tejado); *Casa* = toda la casa, se dibuja en la planta baja; + añade una planta (copia la de arriba) | `create_room {level}` … / `modify_house {floors}` |
| clic + Supr (o *Borrar*) | borra la habitación, ventana o puerta elegida | `delete_room` / `remove_*` |
| ↶ ↷, Ctrl+Z / Ctrl+Shift+Z | deshacer / rehacer en el historial de la casa | — |
| 📷 Render | un render borrador en Blender (unos segundos); sale en *Ficheros* | la frase "render borrador" de la caja de órdenes |
| ▤ Interior | la vista en corte: sin tejado, las paredes cortadas a 1,15 m, la planta del selector Casa · P0 · P1 (Casa: la baja; las de abajo transparentes); se llega a los muebles | — |
| 🛋 Amueblar | los muebles automáticos de toda la casa (o de la habitación elegida) y las puertas interiores que falten | `auto_furnish` |
| arrastrar un mueble (vista Interior) | lo mueve: rejilla de 5 cm, la espalda se pega a la pared cercana y se gira hacia ella, rojo donde no cabe; con su grupo (la cama con sus mesitas: todo o nada); a otra habitación también (un mueble solo, no un grupo) | `move_furniture` (otra habitación: `remove_furniture` + `add_furniture`) |
| R / clic + Supr | gira 90° el mueble con su grupo, alrededor de su centro (al arrastrarlo o elegido) / lo borra con su grupo; arrastrado junto a una pared inclinada se pone de espaldas a ella, con su ángulo | `move_furniture rotation` / `remove_furniture` |
| clic en el suelo de una habitación (vista Interior) | su paleta: qué es (salón, cocina…), *+ mueble* de su tipo, *Amueblar* esa habitación, lo que no cabe | `set_room_kind` / `add_furniture` / `auto_furnish` |
| botón derecho / central / rueda | girar / desplazar / zoom | — |

```text
gesto ──▶ vista previa (web/builder/model.js: una copia de la casa cambiada como la cambiará el
          servidor, mallada por web/builder/mesh.js en cada imagen)
soltar ──▶ POST /api/build {commands} ──▶ web/gateway.py ──▶ servidor MCP POST /human {"builder"}
           ──▶ el ejecutor de siempre (validado, todo o nada, un paso de deshacer "web: <acción>")
       ◀── la casa canónica (la vista la dibuja), o por qué no (la vista vuelve atrás y lo dice)
           y el Blender del editor la reconstruye por el enlace en vivo, como con cualquier herramienta
GET /api/house?since=<versión> cada 1,5 s ──▶ lo que cambiaron un agente, la caja de órdenes o Blender
```

* **Sin lógica de casa duplicada**: el navegador solo propone órdenes estructuradas; las
  valida y ejecuta `service/app/commands.py` sobre `blender/model/edits.py`, con el mismo
  historial que las herramientas MCP y la caja de órdenes (deshacer en la vista puede deshacer
  el cambio de un agente). Lo que el navegador sabe de la casa (`web/builder/model.js`) es
  leerla: las paredes derivadas de las habitaciones como `Floor.walls` (los tests comparan con
  Python: `web/tests/fixtures/houses.json`), el tejado, el ajuste y las vistas previas.
* **Al oeste o al sur de la casa**: el modelo empieza en (0, 0). Una habitación dibujada (o
  movida, o una pared arrastrada) al oeste o al sur ya no se rechaza: toda la casa se desplaza
  al este / norte para que vuelva a empezar en (0, 0) (`edits.shift_to_origin`, lo mismo que
  ya hacía `create_room(side="west")`), y la vista mueve la cámara lo mismo, así que no se nota.
  Vale también para los agentes (`create_room` con `x < 0`).
* **La casa del editor al empezar = un paso de deshacer.** Antes de cada herramienta, orden de
  la caja o gesto de la vista, el servidor MCP pregunta al Blender del editor qué casa tiene
  (`HouseSession.from_editor` en `mcp/server.py`). Si no es la que le mandó (la casa con la que
  abrió el editor, p. ej. el cottage de `EDITOR_HOUSE`, o una que el usuario cargó o cambió en
  Blender: panel del add-on, *Load JSON*), la adopta con la orden `set_house_json`, que entra en
  el historial como **un paso de deshacer** más. Por eso, la primera vez que se toca la casa
  (al cargar la página o en la primera orden), el historial puede tener ya un paso
  `set_house_json` antes del primer cambio, y deshacerlo vuelve a la casa de la sesión de antes
  (`House.simple` si era nueva). Es a propósito (revisado en el PR #22): nada de lo que cambió
  Blender se pierde sin poder deshacerlo.
* Los árboles, el camino y la explanada salen de `blender/environment/layout.py` (el servidor
  manda dónde están), así que son los mismos que en Blender. **Árboles con posición**: el clic
  con la herramienta Árbol pone un árbol justo ahí (`add_tree {x, y}`); clic en un árbol lo
  quita (`remove_tree`). El modelo guarda entonces la lista `terrain.trees: [{x, y, kind?, scale?}]`
  (coordenadas de la casa, como las habitaciones) y Blender los pone ahí. Sin lista (las casas
  de antes) siguen los `tree_count` árboles automáticos; el primer árbol puesto a mano convierte
  los automáticos en la lista, donde estaban, así que no se mueve ninguno. Frases: "pon un
  árbol en (16, -3)", "quita el árbol en 16, -3", "quita 2 árboles".
* Velocidad: medida en Chromium sin pantalla con WebGL **en la CPU** (SwiftShader, sin GPU, en
  el Alienware), es decir el mínimo: ~9–12 imágenes/s a 1600×900 girando la cámara sin parar,
  y ~22 cuando la vista baja sola la resolución a la mitad (ver abajo). Con GPU, Edge sin pantalla en el Windows del mismo Alienware (RTX 3090,
  D3D11): **60 imágenes/s** (el tope del vsync) a 1600×900 y a 1920×1080; la escena es pequeña
  (unas decenas de mallas, sombras de 2048²). Si las imágenes tardan más de 40 ms (media) la vista baja la resolución,
  hasta la mitad (`?adaptive=0` lo apaga). `http://localhost:8080/#bench` mide este navegador. De soltar el ratón a la casa canónica en la vista: ~30 ms; al
  Blender del editor reconstruido: ~0,4–0,7 s más.

### La web: Blender en el navegador

```bash
docker compose --profile editor up
# abre http://localhost:8080
```

![la web con la caja de órdenes](docs/preview_command_box.png)

La pestaña **Blender** es la ventana de Blender (noVNC se carga la primera vez que se abre). La barra de arriba dice si el enlace en vivo con ese
Blender está conectado (y qué casa tiene), dónde está el servidor MCP de los agentes, tiene la
**caja de órdenes** y abre el panel **Ficheros**: las carpetas más nuevas de `./out` con los PNG y los MP4 a la vista y
enlaces a `house.json`, `.blend`, `.glb`, `.idf`… El botón se ilumina cuando llega un render
nuevo. *Blender a pantalla completa* abre noVNC solo.

**La caja de órdenes** (una línea en la barra; *Órdenes* la oculta). Se escribe una frase en
español o en inglés ("añade una ventana al salón y 3 árboles", "make the house 12 m wide",
"tejado más inclinado", "deshaz") y Blender se reconstruye (~1–2 s el cottage). No es un chat:
encima de Blender quedan solo las dos últimas respuestas (la frase, las órdenes que salieron y
lo que cambió, o por qué se rechazó), que se cierran con ×.

* El camino es el de los agentes, sin repetir lógica: la página manda la frase a
  `POST /api/command`; la pasarela la pasa al servidor MCP (`POST /human`, con el secreto
  `HUMAN_TOKEN`), que la ejecuta con el mismo analizador (`interpret`) y el mismo ejecutor
  (`execute_commands`: validado, todo o nada, un paso de deshacer) sobre la casa de la sesión
  activa; la casa nueva va al editor por el enlace en vivo de siempre.
* Si la frase es ambigua, la pregunta del analizador sale con sus opciones como botones
  ("¿Cuántas ventanas? 1 · 2 · 3"); al pulsar uno se manda esa frase.
* ↶ / ↷ deshacen y rehacen en el **historial de la casa**, el mismo que el de la sesión MCP
  activa (como Ctrl+Z en un documento compartido): pueden deshacer el último cambio de un
  agente. En el historial los cambios de la caja se llaman `web: <acción>`.
* Lo que solo hacen las herramientas (vídeo, estudios, exportaciones) no se ejecuta desde la
  caja: la respuesta dice qué herramienta MCP lo hace. "render" sí: un render que aparece en
  *Ficheros*. Los motivos de un rechazo vienen del ejecutor, en inglés.
* La persona no es una segunda sesión MCP: cambia la casa de la sesión activa, como si la
  cambiara en Blender. Sin ninguna sesión de agente, la caja tiene una casa propia (que toma la
  del editor antes de cada orden); el siguiente agente toma la del editor.

```text
navegador ── web/gateway.py :8080 ──┬── /            la página (web/index.html)
                                    ├── /novnc/…     noVNC: archivos del paquete novnc + el WebSocket ── websockify :6080 ── Xvnc :1 ── Blender GUI
                                    ├── /builder/, /vendor/  la vista Diseñar (módulos ES) y three.js (gzip)
                                    ├── /api/house   Diseñar: la casa canónica y su versión ── servidor MCP (POST /human {"builder"})
                                    ├── /api/build   Diseñar: las órdenes de un gesto, deshacer, rehacer ── ídem
                                    ├── /api/command la caja de órdenes ── servidor MCP (POST /human) ── la casa de la sesión activa
                                    ├── /api/status  ping del enlace en vivo + ¿responde el MCP?
                                    ├── /api/files   carpetas de ./out con sus archivos
                                    └── /out/…       los archivos (con rangos de bytes para el <video>)

Blender GUI (OpenGL en la CPU: Mesa llvmpipe)
  ├── addon AI GLADE (zip construido desde blender/)
  ├── Home Builder 5 (extensión, sha256 fijado)
  └── enlace en vivo :9876 (blender/live.py) ◀── live.Pusher del servidor MCP: {"cmd": "set_house", …}
```

* La pasarela (`web/gateway.py`, solo biblioteca estándar) sirve noVNC en `/novnc/`: sus
  archivos desde el paquete `novnc` (`NOVNC_DIR`, con conexiones que se mantienen y caché) y el
  WebSocket del VNC como proxy hacia websockify, así que la página, Blender y los archivos van
  por **un solo puerto** (un `ssh -L`, un `nodo tunnel`, un slot Celaut). Que los archivos no
  pasen uno a uno por websockify importa en un `nodo tunnel`: cada conexión TCP es un flujo
  nuevo que el nodo abre y cobra (ver [Servicio Celaut](#servicio-celaut-mcp--web)).
* **Sin contraseña** (decidido): quien llega a la web usa el editor, igual que quien llega al
  slot MCP usa las herramientas. El acceso es el puerto: compose publica la web solo en
  `127.0.0.1` (el editor y el enlace :9876 no se publican); en un nodo, quien tiene el túnel
  (el token de la instancia) o el puerto del slot.
* El editor (`service/editor/start.sh` + `startup.py`, los mismos en compose y en el servicio
  Celaut) instala el addon desde su zip (como un usuario), activa Home Builder 5 (está en la
  imagen del servicio, y por tanto en la de compose; `EDITOR_HOME_BUILDER=0` lo deja apagado), abre `EDITOR_HOUSE` (por defecto
  `examples/cottage.json`, o un `.blend` con `EDITOR_BLEND`) y la encuadra en sombreado sólido.
* **Los agentes cambian la casa abierta**: cada casa nueva de una herramienta MCP (también
  deshacer / rehacer) se manda al Blender del editor, que la reconstruye en la misma escena
  (~0,4 s el cottage). Antes de leer o cambiar la casa, una sesión MCP toma la del editor si no
  es la suya (la que abrió, o la que una persona cambió en Blender con el panel AI GLADE o
  *Load JSON*), como un paso más de deshacer. Sin el editor no pasa nada: el MCP funciona igual.
* El enlace (`blender/live.py`) es TCP con una línea JSON por petición (`ping`, `get_house`,
  `set_house`); solo viajan casas, nunca código. Blender solo se toca desde su hilo principal:
  los hilos del socket encolan y un `bpy.app.timers` las ejecuta cada 0,1 s. En un Blender
  de escritorio con el addon: panel *Model I/O* → **Start live link**.
* Medido en el Alienware (12 hilos, sin GPU, cottage con jardín, 1600×900): tecla → píxeles
  en el navegador **~83 ms** (mediana); orbitar **~10 imágenes/s**; Blender dibuja la vista 3D
  en **108 ms** (sólido, escena entera), así que el límite es llvmpipe, no el VNC.
  `docker compose --profile editor exec editor sh dev/editor/bench.sh` lo mide en otra máquina.
* GPU: no se usa. En WSL el driver `d3d12` de Mesa con `/dev/dxg` dejó Blender colgado al
  arrancar; con Linux nativo y NVIDIA Container Toolkit se puede probar `gpus: all` en el
  servicio (EGL de NVIDIA).

#### Home Builder 5

[Home Builder 5](https://extensions.blender.org/add-ons/home-builder-5/) (Andrew Peel,
GPL-3.0-or-later) 5.2.4, fijado por su sha256, está en la imagen del servicio
(`/opt/extensions`, +44,5 MB) y viene activado en el editor, en compose y en el servicio
Celaut: menú *Home Builder* y pestaña del panel lateral. La construcción de la imagen comprueba
que se instala y se activa en Blender. Qué hace con nuestra casa y cómo integrarlo: [docs/HOME_BUILDER.md](docs/HOME_BUILDER.md).

### Servidor MCP

La interfaz de los agentes. `mcp/server.py` es una capa fina (§17: `MCP → Python → Blender`):
las herramientas se describen una sola vez, en `service/app/tools.py`; toda herramienta que
cambia la casa es una **orden estructurada** que ejecuta `service/app/commands.py` (ver
[Lenguaje natural](#lenguaje-natural-milestone-5)) con las operaciones de
`blender/model/edits.py`: validada, todo o nada, un paso de deshacer; `interpret` es el
analizador de reglas de `service/app/intents.py`; `service/app/render.py` ejecuta
`build_house.py` en Blender sin pantalla. Solo la biblioteca estándar de Python: JSON-RPC 2.0
de MCP por stdio o por Streamable HTTP (respuestas JSON, sin flujo SSE del servidor; `GET /mcp`
da 405).

#### Una sesión por instancia

Una instancia tiene un editor (un Blender, una casa), así que atiende **una sesión MCP a la
vez**. Una sesión es:

* por HTTP, un `Mcp-Session-Id`: desde `initialize` hasta que el cliente la cierra
  (`DELETE /mcp`, lo que hace el SDK al salir) o hasta que pasa `MCP_SESSION_TIMEOUT` segundos
  sin ninguna petición (600 por defecto; `0` = nunca), para que un agente que murió sin cerrar
  no bloquee la instancia. Una petición en curso (un render largo) no cuenta como inactividad;
- por stdio, el proceso (compose `mcp-stdio`, con su propia casa y sin editor).

Un segundo `initialize` mientras hay una sesión activa recibe un error JSON-RPC (`-32000`)
que lo explica: "one MCP session per instance, and another session is active (…). It is
released when that client closes its session (DELETE /mcp) or after 600 s without a request".
Una petición con la sesión ya liberada recibe 404 (el cliente empieza otra). La persona de la
web no es una sesión: su [caja de órdenes](#la-web-blender-en-el-navegador) trabaja sobre la
casa de la sesión activa.

En resumen, 43 herramientas:

* **leer**: `get_house`, `get_construction`
* **cambiar la casa** (validadas, todo o nada, con `render` opcional): `create_house`,
  `modify_house`, `delete_house`, `set_house_json`; habitaciones, paredes, huecos, tejado y
  entorno (`create_room` … `add_path`); construcción y emplazamiento (`set_assembly` … `set_site`)
* **lenguaje natural**: `interpret` (qué órdenes salen de una frase en español o inglés, sin
  cambiar nada) y `execute_commands` (varias órdenes, todo o nada, un paso de deshacer)
* **historial**: `undo`, `redo` (20 pasos)
* **estudios**: `energy_study`, `acoustic_study`, `daylight_study`, `condensation_study`
* **archivos**: `render_house` (PNG en la respuesta + `.json`, `.blend`, `.glb`),
  `animate_house` (MP4), `export_house`, `export_energyplus`

Conectar un cliente MCP, con `docker compose up` (o `--profile editor up`) en marcha:

```bash
# Claude Code
claude mcp add --transport http blender-architecture http://localhost:8765/mcp
```

```jsonc
// Claude Desktop, Cursor y otros clientes con mcpServers: Streamable HTTP
{ "mcpServers": { "blender-architecture": { "type": "http", "url": "http://localhost:8765/mcp" } } }

// stdio: el cliente arranca el servidor en un contenedor (no hace falta `up`; sin editor)
{ "mcpServers": { "blender-architecture": {
    "command": "docker",
    "args": ["compose", "--project-directory", "/ruta/a/blender-architecture",
             "run", "--rm", "-T", "mcp-stdio"] } } }
```

Con el SDK oficial de Python (`pip install mcp`, 2.x; en 1.x el campo es `structuredContent`):

```python
import asyncio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

async def main():
    async with streamable_http_client("http://localhost:8765/mcp") as streams:
        async with ClientSession(streams[0], streams[1]) as s:
            await s.initialize()
            meant = await s.call_tool("interpret", {"text": "añade un porche al sur y ponle una puerta"})
            await s.call_tool("execute_commands", {"commands": meant.structured_content["commands"]})
            shot = await s.call_tool("render_house", {"quality": "draft"})
            print(shot.structured_content["files"])

asyncio.run(main())
```

Sin Docker, con Blender en el `PATH` (o `BLENDER_BIN`): `python3 mcp/server.py` (stdio) o
`python3 mcp/server.py --http 127.0.0.1:8765`; los render van a `out/mcp/` (o `WORK_DIR`);
con `EDITOR_ADDR=host:9876` sigue a un Blender con el enlace en vivo.

Todas las herramientas:

| Herramienta | Qué hace |
|---|---|
| `get_house` | resumen y JSON de la casa (`mcp/schemas/house_schema.json`) |
| `energy_study` | estudio energético: demanda mensual de calefacción y refrigeración, pérdidas por elemento y comprobaciones del DB-HE con ✔/✘. Ver [Energía](#energía-cte-db-he-método-mensual) |
| `condensation_study` | condensaciones superficiales e intersticiales de muros, cubierta y solera, mes a mes. Ver [Condensaciones](#condensaciones) |
| `daylight_study` | luz natural: factor de luz diurna medio de cada habitación con su mínimo y la iluminancia con cielo cubierto. Ver [Luz natural](#luz-natural) |
| `acoustic_study` | estudio acústico: R_A de cada elemento, fachada y cubierta de cada habitación (D2m,nT,Atr con su límite del DB-HR), tabiquería y tiempo de reverberación. Ver [Acústica](#acústica-cte-db-hr) |
| `export_energyplus` | `house.idf` (y el EPW de su zona si están los ficheros climáticos del CTE); `run: true` lo simula si EnergyPlus está instalado y compara con `energy_study`. Ver [EnergyPlus](#exportación-a-energyplus) |
| `get_construction` | capas de cada elemento con su R y su U, ventanas (Uw, g), puertas y emplazamiento (zona climática); `materials: true` añade la biblioteca de materiales. Ver [Construcción](#construcción-y-emplazamiento) |
| `create_house` | casa nueva (10 × 8 m) o un ejemplo (`small_house`, `cottage`, `medieval_house`) + cambios |
| `modify_house` | `width`, `depth`, `area`, `floors`, `rooms`, `bedrooms` (+ `language`: nombres de las habitaciones en `en` o `es`), `floor_height`, `roof_pitch`, `style`, `stone_walls`, `trees`, `seed`, `add_windows`, `remove_windows`, `name`; si un cambio no valida, la casa no cambia y la herramienta da error |
| `delete_house` | tira la casa y vuelve a la de por defecto (`undo` la recupera) |
| `set_house_json` | carga un JSON de casa |
| `undo`, `redo` | deshace / rehace el último cambio (de cualquier herramienta; un lote de `execute_commands` es un solo paso), o los últimos `steps`; el historial guarda 20 |
| `execute_commands` | una lista de órdenes estructuradas (§20), todo o nada: ver [Lenguaje natural](#lenguaje-natural-milestone-5) |
| `interpret` | lo que el analizador de reglas entiende de una frase (español o inglés), sin cambiar la casa: intenciones, órdenes o la pregunta que haría si es ambigua, y lo demás que pide (`render`, `animate`, un estudio, una exportación: las herramientas que lo hacen) |
| `render_house` | render `draft` / `normal` / `high` (Cycles, CPU): rutas de `house.png`, `.json`, `.blend`, `.glb` y el PNG en la respuesta |
| `animate_house` | vídeo de la construcción (§16), `draft` / `normal` / `high`, `speed` y `evening` (la tarde, por defecto sí): rutas de `house.mp4` y `house.json`, fotogramas y fps |
| `export_house` | `json` (sin Blender), `blend` y `glb` (de un render borrador) |
| `set_assembly`, `set_insulation`, `set_structure`, `set_vapour_barrier`, `set_windows`, `set_site` | la construcción y el emplazamiento (órdenes como las demás: validadas, todo o nada, deshacer): ver [Construcción](#construcción-y-emplazamiento) |

**Las herramientas de §18 (Milestone 4).** Habitaciones, paredes, huecos, tejado y entorno.
Cada una es una operación de `blender/model/edits.py` (Python puro): la misma función que
usan las órdenes que salen de una frase, sin una segunda copia. Corre como una orden
estructurada sobre una copia de la casa, que solo se guarda si `House.validate()` pasa (y su
JSON también); si no, la herramienta da error y la casa no cambia, y `undo` deshace
herramienta a herramienta. Todas devuelven el resumen, la casa (`house`), sus paredes
(`walls`: `id`, planta, exterior o no, habitaciones, longitud, extremos, ventanas y puertas),
el historial y la lista de cambios. Con `render` (`draft` / `normal` / `high`) además
renderizan la casa cambiada y devuelven el PNG.

| Herramienta | Argumentos | Qué hace |
|---|---|---|
| `create_room` | `name`, `level`, `x`, `y`, `width`, `depth`, `side`, `points` | habitación rectangular nueva, o con `points` [[x, y]…] de cualquier forma (lados rectos, cualquier ángulo); sin `x`/`y`, adosada a un lado de su planta (`side`: `east` por defecto, `north`; con `south` / `west` toda la casa se desplaza para dejarle sitio); la planta de la casa crece para contenerla |
| `delete_room` | `name`, `level` | quita una habitación (no la última de su planta) con los huecos de las paredes que desaparecen |
| `resize_room` | `name`, `width`, `depth` o `width_delta`, `depth_delta`, `push`, `level` | nuevo tamaño (o tantos metros más / menos); la esquina suroeste se queda; con `push`, las habitaciones al este (ancho) o al norte (fondo) se desplazan con su pared en vez de estorbar |
| `move_room` | `name`, `x`, `y` o `dx`, `dy`, `level`, o `side` | mueve una habitación; con `side` (`east`…) la lleva a ese lado de la casa, al final de su fila (las demás de la fila se corren; sus ventanas y su puerta a la calle van con ella; ver [Una casa desde su programa](#una-casa-desde-su-programa-27)) |
| `scale_room` | `name`, `factor`, `level` | el área de la habitación por `factor` (1.2: un 20 % más grande) moviendo una de sus paredes, la que menos cambia a las demás; la planta sigue siendo un rectángulo |
| `create_wall` | `room`, `x` o `y` (o `start` + `end`), `name`, `level` | un tabique que parte la habitación en dos (la parte este / norte es una habitación nueva); con `start`/`end` en cualquier ángulo (la parte a la derecha de start → end es la nueva) |
| `modify_wall` | `wall`, `offset`, `thickness`, `height` | mueve la pared (las habitaciones de los dos lados la siguen, y el resto de la pared recta de la que forma parte); grosor y altura son los de toda su planta |
| `delete_wall` | `wall` | quita una pared interior: sus dos habitaciones se unen (un rectángulo si lo forman, si no un polígono: p. ej. una L) |
| `add_window`, `add_door` | `wall` o `room`, `position`, `width`, `height` (`sill`); ventanas: `size` (`small`, `medium`, `large`) y `count` | sin pared, en el tramo libre más largo de una pared exterior (de `room` si se da; la puerta, en la planta baja, o de esa habitación: al exterior si puede, si no a una vecina) |
| `remove_window`, `remove_door` | `wall` o `room`, `position`; ventanas: `count` | el hueco de esa pared más cercano a `position`; de esa habitación, el último; sin pared ni habitación, el último |
| `add_terrace` | `side`, `level`, `room`, `width`, `depth`, `position`, `railing`, `cover`, `door`, `id`, `wrap`, `height`, `steps` | una terraza fuera de una fachada (en una planta de arriba, un balcón), en L o en U por las esquinas, elevada con escalones al jardín; ver [Terrazas y balcones](#terrazas-y-balcones-29) |
| `remove_terrace` | `id` o `side` (`level`) | quita una terraza (sin nada: la última) |
| `create_roof`, `modify_roof` | `type` (`gable`, `hip`, `flat`), `pitch`, `overhang`, `thickness`, `ridge_axis` | tejado nuevo (valores por defecto para lo que falte) o cambiado: a dos aguas (uno por ala), a cuatro aguas o plano, sobre cualquier planta |
| `create_terrain` | `size`, `resolution`, `relief`, `path`, `grass`, `rocks`, `garden` | terreno nuevo (§14) |
| `add_tree` | `count`, `x`, `y`, `kind` | más árboles en el jardín (máx. 60); con `x`, `y` uno justo ahí (`terrain.trees`), sin ellos donde los pone la semilla |
| `remove_tree` | `x`, `y`, `reach`, `count` | quita el árbol más cercano a (x, y) (a `reach` m, 1,5), o los `count` últimos |
| `move_tree` | `x`, `y`, `to_x`, `to_y` | mueve el árbol más cercano a (x, y) |
| `add_vegetation` | `grass`, `rocks`, `trees` | hierba y flores sí o no, cuántas rocas y árboles |
| `add_path` | `path` | el camino desde la puerta (`false` lo quita) |

Las paredes salen de las habitaciones (`Floor.walls`), así que las herramientas de paredes
cambian habitaciones. Los huecos se quedan donde estaban: en el mismo punto si sigue habiendo
una pared ahí (una habitación que crece o se parte no mueve sus ventanas), si no en la misma
posición relativa de su pared (si la pared se movió); una ventana que queda dentro de la casa,
o un hueco cuya pared desaparece, se quita y el cambio lo dice.

![una planta en L con un mirador en ángulo, su tejado por alas y árboles puestos a mano](docs/preview_free_form.png)

**Paredes en cualquier ángulo y tejados sobre cualquier planta** (PR #22, `docs/FREE_FORM.md`):
una habitación puede ser un polígono (`points`), sus lados en ángulo son paredes
`L0_<habitación>:e<i>` con sus huecos como las demás; `modify_wall` mueve una pared en ángulo a
lo largo de su normal (+ = a la derecha de start → end). El tejado sale del **esqueleto recto**
del contorno de la casa (`blender/model/roofs.py`, Python puro): en una L hay un tejado en L
(un dos aguas por ala que se cruzan en limahoyas, o a cuatro aguas), no un tejado grande sobre
el rectángulo que lo envuelve. Un rectángulo a dos aguas sigue siendo exactamente el tejado de
siempre. Blender, la vista web (el servidor manda las caras) y los estudios físicos (áreas de
faldones, hastiales y su orientación) usan las mismas caras. La exportación a EnergyPlus aún
solo admite habitaciones rectangulares (lo dice); las paredes curvas quedan fuera.

Una casa por cliente: por stdio hay una; por HTTP cada sesión (`Mcp-Session-Id`) tiene la
suya. Las rutas de los archivos son las de la máquina del servidor: en compose `/out/…` es
`./out/…`; la web las sirve en `/out/…`.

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

## Materiales (Milestone 2)

README §9 y §13. Todo sale del modelo, como la geometría: `generate_house` crea los
materiales y los modificadores, y regenerar la casa los vuelve a crear iguales (las
semillas salen de los ids de las paredes, no de `hash()`).

```text
Wall  →  Geometry Nodes (AIG_StoneWall)  →  piedras en hiladas  →  una sola malla
Roof  →  Geometry Nodes (AIG_RoofTiles)  →  tejas en filas      →  una sola malla
```

* **Piedra.** Con `stone_walls: true` cada pared exterior lleva el modificador
  `AIG_StoneWall`: piedras redondeadas en hiladas sobre la cara de fuera (y en los
  extremos, las esquinas), de distintos tamaños, algo giradas, cada una de un tono
  (`aig_tint`) y con algo de ruido en la superficie; la pared de debajo es el mortero
  de las juntas. Las aberturas no necesitan nada especial: una piedra solo se queda
  donde los rayos tocan la pared, así que no hay piedras en los huecos. Las piedras se
  realizan dentro del modificador: sigue habiendo **un objeto por pared** y si la pared
  cambia, las piedras se regeneran. Sin `stone_walls`, los estilos `cottage` y
  `medieval` tienen el material `STONE`: piedras y juntas dibujadas por el shader.
* **Madera.** Un shader para todas las piezas (suelos, puerta, marcos, dinteles,
  alféizares, vigas, tablero del tejado): vetas, irregularidad y cada pieza con su tono
  y su veta (atributo `aig_piece`; `aig_grain` para las piezas verticales). La puerta
  es de tablas, cada una un poco distinta, con los cantos suavizados. Las paredes de
  piedra llevan un dintel de madera sobre cada hueco.
* **Tejas.** Cada faldón lleva el modificador `AIG_RoofTiles`: filas de tejas
  redondeadas desde el alero hasta la cumbrera, cada fila desplazada media teja y cada
  teja un poco distinta (ancho, inclinación, giro, tono). Un caballete redondeado cierra
  la cumbrera. El faldón es el tablero de madera (se ve bajo el alero).

![materiales](docs/preview_materials.png)

El estilo (`style`) decide los colores y algunos detalles:

| `style` | Paredes | Tejas | Hastiales | Ventanas |
|---|---|---|---|---|
| `cottage` | piedra (arenisca) | terracota | entramado de madera | con cruz |
| `medieval` | piedra (gris) | pizarra | entramado de madera | con cruz |
| `modern` | revoco | gris oscuro | revoco | de un paño |
| `scandinavian` | revoco **rojo Falu** (la pintura de las casas de madera suecas) | casi negras | revoco (sin entramado) | con cruz, **marcos blancos**; puerta gris azulada |
| `fantasy` | revoco malva | azules | entramado de madera | con cruz, marcos verde azulado; puerta roja; tejado de 50° o más |

El glTF del visor web se exporta con las piedras y las tejas sin subdividir
(`Detail` 0) y cada material con su color medio (glTF no tiene texturas procedurales).

## Terreno, vegetación e iluminación (Milestone 2)

README §14, §15 y §25. El terreno es parte del modelo (`"terrain"` en el JSON, opcional;
sin él se usan los valores por defecto):

```json
"terrain": { "size": 50, "resolution": 64, "relief": 0.8, "path": true, "grass": true, "rocks": 10 }
```

```text
HouseModel + Terrain + seed
      ↓  environment/layout.py   ← Python puro: alturas, camino, zonas, dónde va cada cosa
      ↓  terrain.py              ← malla del terreno (+ zonas en los vértices), camino, suelo lejano
      ↓  vegetation.py           ← Geometry Nodes: AIG_Props (árboles, arbustos, rocas, piedras
                                    del camino, setas) y AIG_Grass (hierba y flores)
Escena Blender
```

* **Terreno.** Una malla de `size` × `size` m y `resolution` celdas por lado con colinas
  suaves (`relief`), una explanada plana bajo la casa y bordes que bajan a un suelo
  lejano que llega al horizonte. El **camino** sale de la puerta principal y serpentea
  hasta el borde: tierra y piedras pasaderas. Las alturas, el camino y las zonas salen
  de `environment/layout.py`, Python puro (se prueba sin Blender) y determinista con
  `seed`. **El terreno se cambia sin destruir la casa**: `generate_environment(house)`
  reconstruye solo el entorno (paredes y tejado siguen siendo los mismos objetos).
* **Vegetación (§15)**, instanciada con Geometry Nodes, sin un objeto por planta. Tipos:
  hierba, flores, arbustos, árboles (dos redondos y un pino), rocas y setas, hechos en
  código (`environment/assets.py`) con formas blandas. Reglas:
  `cerca de casa → hierba baja` (y arbustos junto a las paredes), `zona rocosa → poca
  vegetación` (rocas, tierra), `bosque → árboles densos` (y setas bajo ellos), nada en el
  camino ni bajo la casa. `tree_count` son los árboles del jardín, exactos; más allá, el
  bosque rodea el jardín. Ningún árbol tapa la casa ni la explanada desde ningún punto de
  la órbita de la cámara (un claro en anillo alrededor de la casa, más ancho para los
  árboles altos: `Layout.hides_house`), así que tampoco desde la vista estática. Sin agua
  todavía, no hay vegetación húmeda.
* **Iluminación.** Sol cálido algo bajo con sombras suaves, cielo en degradado (el
  mismo color de horizonte al que se funde el suelo con la distancia), AgX con algo más
  de contraste. Cycles en CPU con pocos rebotes, muestreo adaptativo, sin mapa de
  importancia para el cielo y el denoiser rápido en borrador y normal (en alta, el de
  máxima calidad).
* **glTF.** El visor recibe el suelo recortado al jardín (y su camino), sin el suelo
  lejano, el bosque ni la hierba (instancias): la casa se ve grande y el archivo es
  ligero (0,7–1,6 MB).

Tiempos de render con Cycles en CPU (Alienware, 12 hilos; la orden del servicio, con
`.blend` y glTF):

| | borrador 640×480, 8 spp | normal 1024×768, 24 spp | alta 1600×1200, 64 spp |
|---|---|---|---|
| Antes (Milestone 1) | 2,0–2,3 s | 5,3–5,5 s | 19,6 s |
| Materiales | 2,3–2,6 s | 6,3–6,4 s | 25,7–25,9 s |
| Materiales + entorno + iluminación | 2,4–2,6 s | 8,3–9,3 s | 39,7–41,2 s |
| Ídem con `stone_walls` | 3,1 s | 9,7 s | 40,4 s |

Ahora toda la imagen es escena (antes la mitad era cielo plano): el render normal
cuesta unos 3 s más; el borrador sigue igual de rápido.

### Próximo objetivo

**Milestone 3 — Animation**: ver [Animación de la construcción](#animación-de-la-construcción-milestone-3).

---

## Animación de la construcción (Milestone 3)

README §16 y §25. No se anima nada a mano: un **sistema de eventos** sale del modelo y
cada evento pone unos pocos fotogramas clave.

```text
HouseModel
      ↓  animation/timeline.py   ← Python puro: qué se construye y cuándo (segundos)
      ↓  animation/animate.py    ← fotogramas clave en el modificador AIG_Build de cada objeto
Escena Blender (frame 1: el solar vacío … la casa y el jardín … la primera tarde)
```

* **Eventos** (`timeline.plan(house)`), en el orden de §16 "Construcción", planta a
  planta: `BUILD_FOUNDATION` (los suelos de la planta) → `BUILD_WALL` (todas las paredes
  a la vez, un poco desfasadas, como una cuadrilla) → `ADD_WINDOW` → `ADD_DOOR` → y al
  final `BUILD_ROOF` (hastiales, faldones, caballete); después la vegetación y la
  decoración (`GROW_GRASS`, `GROW_TREE`, `ADD_DECORATION`) y la tarde (`SUNSET` y un
  `LIGHT_WINDOW` por ventana, en un orden estable con `seed`). Cada paso puede empezar
  antes de que acabe el anterior (`overlap`). El generador marca cada objeto con su destino
  (`aig_target`: `wall:L0_main:south`, `opening:0:2`, `roof:slab`…), así que cada pared,
  ventana o puerta del modelo tiene su evento y sus objetos.
* **Un solo modificador.** Cada objeto de la casa recibe, el último, el grupo de Geometry
  Nodes `AIG_Build`. `Build` 0 → 1 barre un plano en una dirección: lo que queda más allá
  desaparece y cada pieza (una isla de la malla: una piedra, una teja) aparece entera
  cuando el plano llega a su punto más bajo, con un poco de azar (`Jitter`) y un retraso
  para las piezas del segundo material (`Lag`: las piedras detrás del núcleo del muro, las
  tejas detrás de las tablas). Lo que el plano corta se aplasta sobre él: un muro de
  revoco *sube* con sus huecos, un hastial crece como un trapecio. `Scale` 0 → 1 hace
  crecer una ventana o una puerta desde su centro (todas sus piezas a la vez, con un
  pequeño rebote).

  | Evento | Dirección | Qué se ve |
  |---|---|---|
  | `BUILD_FOUNDATION` | horizontal, a lo largo del solar | se tienden los suelos de madera |
  | `BUILD_WALL` | vertical | los muros suben hilada a hilada; con `stone_walls`, piedra a piedra |
  | `ADD_WINDOW`, `ADD_DOOR` | crecen desde su centro | marco, vidrio, barrotes, alféizar, dintel y hoja |
  | `BUILD_ROOF` | vertical / por la pendiente / por el caballete | hastiales; tablas y tejas fila a fila desde el alero; caballete |

* **Vegetación (§15) y luz, sin objetos nuevos.** Los grupos del Milestone 2 tienen
  ahora entradas con 1 por defecto (la escena estática no cambia): `Grow` en
  `AIG_Grass` (matas y flores) y `Grow`/`Decorate` en `AIG_Props` (árboles y arbustos;
  piedras del camino y setas; las rocas están siempre). Cada planta tiene su retraso al
  azar y crece con una curva suave. El material del suelo lee `aig_bare` del terreno
  (0 si no existe): tierra pisada alrededor de la casa durante la obra, que `GROW_GRASS`
  vuelve hierba. `SUNSET` anima el sol (dirección, energía, color), el cielo (nodos
  `AIG_SkyTint` y `AIG_Sky`) y la exposición; `LIGHT_WINDOW` anima `aig_light` del
  vidrio, que el material `GLASS` convierte en luz cálida (0 si no existe). El bosque
  de alrededor no se anima.

  | Evento | Qué se ve |
  |---|---|
  | `GROW_GRASS` | la tierra de la obra se vuelve hierba; las matas y las flores crecen |
  | `GROW_TREE` | crecen los árboles y los arbustos del jardín |
  | `ADD_DECORATION` | aparecen las piedras del camino y las setas |
  | `SUNSET` | el sol baja y se vuelve naranja, el cielo pasa al crepúsculo |
  | `LIGHT_WINDOW` | una ventana se enciende |

* **Regenerable (§3).** `Build` = 1, `Scale` = 1 y `Grow` = 1 dejan la geometría tal
  cual: en el último fotograma la casa y el jardín son los estáticos (los tests lo
  comparan vértice a vértice y mata a mata) y, antes de la tarde, también la luz.
  `animate_house(house)` quita antes todo modificador y fotograma clave anterior, así que
  repetirla da la misma animación, y `generate_house` (que vuelve a crear los objetos) no
  deja ninguno (tampoco en el sol, el cielo ni la exposición). El terreno, sus rocas y el
  bosque de alrededor están desde el primer fotograma.
* **La cámara orbita despacio** alrededor de la casa durante todo el vídeo (construcción,
  jardín y tarde): a velocidad constante (`Timing.orbit`, 10° por segundo de vídeo, de
  75° a 100° según la casa; `--orbit 0` deja la cámara fija), a la misma distancia y
  altura que la del render estático, así que la casa entera queda siempre en el encuadre,
  en sentido antihorario. Acaba exactamente
  en la vista del render estático: el último fotograma es la imagen de `renderiza`. La
  cámara cuelga de un vacío en el centro de la casa (`AIG_CameraOrbit`) con dos
  fotogramas clave lineales; `clear_animation` lo quita y deja la cámara en su sitio.
* **Tiempos** (`timeline.Timing`): `fps`, `speed` (2 = el doble de rápido, la mitad de
  fotogramas), `growth` y `evening` (`--no-growth`, `--no-evening`), `orbit` y la
  duración de cada paso en segundos. Por defecto, de 7,5 a 10 s de vídeo: `small_house`
  181 fotogramas a 24 fps, `cottage` 200, `medieval_house` (dos plantas) 245; sin jardín
  ni tarde, 115, 134 y 176.
* **La animación está fuera del modelo de la casa.** `Timing` es un argumento de quien
  pide el vídeo (`animate_house(house, timing=…)`, `build_house.py --fps --speed --orbit
  --no-growth --no-evening`, `speed` y `evening` en el MCP), no un campo de
  `House`: `house.json` y `mcp/schemas/house_schema.json` no lo llevan, y la misma casa
  se puede animar de muchas maneras.
* **Salida.** `build_house.py --animate x.mp4` (H.264; o un directorio para PNG,
  `--frames` para unos pocos), Cycles en CPU con `use_persistent_data`. El `.blend`
  guardado lleva la animación y se abre en el último fotograma.

Tiempos de Blender del Milestone 3 (Alienware, 12 hilos, cámara fija):

| | fotogramas | borrador 480×360, 4 spp | normal 640×480, 8 spp |
|---|---|---|---|
| `small_house` | 181 | 58 s (0,32 s/fotograma) | — |
| `cottage` con `stone_walls` | 200 | 78 s (0,39 s/fotograma) | 210 s (1,05 s/fotograma) |
| `medieval_house` | 245 | 80 s (0,33 s/fotograma) | — |
| solo la construcción (`--no-growth --no-evening`) | 126 / 146 / 191 | 41 / 58 / 65 s | 125 / 155 / — s |

**El vídeo en el servicio Celaut.** El servicio pide **8 CPU** (y 4 GiB, ver
[Servicio Celaut](#servicio-celaut-mcp--web)). El vídeo borrador entero (construcción, jardín y
tarde, con la órbita), medido de punta a punta en un contenedor limitado como el del nodo
(`docker run --cpus N`, `blender -t N`; Alienware, Ryzen 5 5600X de 6 núcleos / 12 hilos):

| CPU | `small_house` (181 f) | `cottage` (200 f) | `medieval_house` (245 f) |
|---|---|---|---|
| 4 | 103 s | 133 s | 137 s |
| 8 | 74 s | 94 s | 97 s |

Con 2 CPU eran de 3 a 4 minutos; con 8, alrededor de minuto y medio. `--fps 12` o
`--speed 2` lo dejan en la mitad.

### Siguiente

**Milestone 6 — UX**: hecho (ver el roadmap, §25).

---

## Lenguaje natural (Milestone 5)

Lo que pide §20: el lenguaje natural nunca genera código de Blender; pasa por intenciones y
órdenes estructuradas que se validan antes de tocar la casa.

```text
"añade un porche al sur y ponle una puerta"          (interpret por MCP)
       ↓  service/app/intents.py: cláusulas → intenciones
[add_room {kind: porch, side: south}] [add_door {room: «le» = el porche}]
       ↓  se resuelven sobre una copia de la casa: nombres, valores relativos, «le»
[{"action": "create_room", "name": "porche", "width": 4.0, "depth": 2.0, "side": "south"},
 {"action": "add_door", "room": "porche"}]                (o execute_commands por MCP)
       ↓  service/app/commands.py: esquema de cada orden + House.validate() tras cada una
blender/model/edits.py sobre una copia → todo o nada → un paso de deshacer
       ↓
House Model (y el render / la animación cuando se piden)
```

**Las órdenes.** Una orden es una herramienta MCP como datos: `{"action": <nombre>,
<argumentos de esa herramienta>}`, por ejemplo la de §20:

```json
{"action": "resize_room", "name": "cocina", "width_delta": 1.5, "push": true}
```

Las acciones son las herramientas que cambian la casa (`create_house`, `modify_house`,
`delete_house`, `set_house_json`, `create_room` … `add_path`), y el JSON Schema de cada orden
es el `inputSchema` de su herramienta (sin `render`) más `action`: se deriva de
`service/app/tools.py` (`COMMAND_SCHEMAS`), no hay una segunda lista. `execute_commands` lo
publica en su `inputSchema` (`items.oneOf`). Para que las frases tengan órdenes donde caer, el
Milestone 5 añade argumentos a algunas herramientas: `create_room.side`,
`resize_room.width_delta` / `depth_delta` / `push`, `add_window.room` / `count` / `size`,
`add_door.room`, `remove_window.room` / `count`, `remove_door.room`, `modify_house.language`
(y `add_vegetation` ya no enciende la hierba si no se dice `grass`).

**El ejecutor** (`commands.execute`) comprueba todas las órdenes contra su esquema antes de
empezar; luego las aplica una a una sobre una copia de la casa y la valida tras cada una
(`House.validate()`), y al final también el JSON que recibe Blender. La primera que falla
para todo: la casa no cambia y el error dice qué orden y por qué (`orden 2 (add_window): no
cabe otra ventana en las paredes de porche`, en inglés: `command 2 (add_window): no room
porche has room for one more window`). Un lote que sí valida es **un solo paso** del historial
(`commands.History`, 20 pasos): `undo` / `redo` con `steps` por MCP; cada respuesta de una
herramienta que cambia la casa trae `history` (cuántos pasos hay de cada uno).

**El analizador** (`intents.RuleParser`, sin modelo de IA ni red, como el resto del servicio):

| Frase | Órdenes |
|---|---|
| `Quiero una casa de campo de 100 m²` | `create_house {style: cottage, area: 100}` |
| `Añade un salón grande al sur y dos dormitorios al norte` | 3 × `create_room` (el salón al sur desplaza la casa; los dormitorios en fila al norte) |
| `Haz el tejado más inclinado` / `10 grados más inclinado` | `modify_roof {pitch: +5}` / `+10` |
| `Pon 3 ventanas grandes en el salón` | `add_window {room: salon, size: large, count: 3}` |
| `make the kitchen 1.5 m wider`, `haz la cocina un metro más ancha` | `resize_room {width_delta, push: true}` |
| `añade un porche y ponle una puerta` | `create_room` + `add_door {room: porche}` (un lote) |
| `quita la pared entre la cocina y el salón`, `divide el dormitorio` | `delete_wall` / `create_wall` en el centro |
| `mueve la cocina 1 m al norte`, `quita las ventanas del salón` | `move_room {dy: 1}` / `remove_window {count: todas}` |
| `Crea una casa de 12 × 10 metros con dos habitaciones, salón, cocina, tejado a dos aguas y tres ventanas` (§27) | `create_house {width: 12, depth: 10, layout: [bedroom, bedroom, living, kitchen], windows: 3}` |
| `Haz el salón un 20% más grande y mueve la cocina al lado este` (§27) | `scale_room {factor: 1.2}` + `move_room {side: east}` (un lote, un paso de deshacer) |
| `Añade una terraza orientada al sur` (§29), `añade un balcón al norte` | `add_terrace {side: south, door: true}` / `{side: north, level: 1}` |
| `Añade una terraza en L al sur y al este elevada 60 cm` (§29) | `add_terrace {side: south, wrap: [east], height: 0.6, door: true}` (con escalones al jardín) |
| `terreno 60, relieve 1.5, sin hierba, 20 rocas` | `create_terrain` + `add_vegetation` |

La frase se corta en cláusulas (comas, `y`, `and`, `luego`, `then`…); un verbo (`añade`,
`quita`…) vale para las cláusulas que le siguen (`añade una puerta y dos ventanas`). Las
habitaciones se nombran por su nombre (`dormitorio_2`) o por su tipo (`la cocina`, `el
segundo dormitorio`, `the kitchen`); `le` / `it` es la última habitación de la que se habló
(en la misma frase). Los cambios de toda la casa de un mensaje van en una sola
orden `create_house` / `modify_house` (así `120 m² con dos plantas` reparte la superficie).
Las cláusulas se leen en orden sobre una copia de la casa, así que una puede usar lo que hizo
la anterior.

**Cuando la frase es ambigua, pregunta en vez de adivinar**: `haz el dormitorio más ancho`
con dos dormitorios → `¿Cuál: dormitorio_1, dormitorio_2?`; `pon ventanas en el salón` →
`¿Cuántas ventanas?`; una habitación que no existe → `¿Qué habitación quieres decir?`.
`interpret` devuelve la pregunta con sus opciones (`question.options`: `label` y `say`), y
cada `say` es la frase completa con la respuesta dentro (`Pon 2 ventanas grandes en el
salón`), así que se puede volver a interpretar sin contexto. No hay órdenes hasta la respuesta.

**Transparencia.** `interpret` devuelve las intenciones, las órdenes o la pregunta de una
frase sin cambiar nada (y en `other` lo demás que pide: `render`, `animate`, un `study`, un
`export`, que hacen las herramientas `render_house`, `animate_house`, `*_study` y
`export_energyplus`); `execute_commands` ejecuta una lista de órdenes y las devuelve.

**Un LLM, opcional.** No hay ninguno: el servicio Celaut no tiene red, y las reglas cubren
las frases de §19. El analizador es enchufable (`intents.Parser`: `understand(text, house,
lang)` → `Understanding`; `HouseSession(parser=…)` en `mcp/server.py`), y todo lo que
devuelva pasa por el mismo ejecutor, así que un LLM no puede hacer más que las herramientas.
Un LLM fuera del servicio usa el camino estructurado: es un cliente MCP que llama a
`execute_commands` (o a `interpret` y luego a `execute_commands`).

```bash
docker compose run --rm blender pytest service/tests/test_intents.py service/tests/test_commands.py
```

---

## Una casa desde su programa (§27)

`create_house` / `modify_house` con `layout` (una lista de tipos de habitación) reparten una
casa de una planta como en un primer croquis (`blender/model/program.py`):

* **zona de día** al sur (la fachada): garaje, porche, cocina, comedor… y el **salón** en su
  extremo este, con la **entrada** en su pared sur;
* **zona de noche** al norte: dormitorios, baños, despachos;
* el fondo de cada zona y el ancho de cada habitación salen del área habitual de su tipo
  (`program.AREA`), en una cuadrícula de 10 cm, y la planta es un rectángulo (tejado simple);
* **cada habitación tiene puerta**: las de noche dan al salón si es lo bastante ancho para
  tocarlas todas (los tabiques entre ellas se colocan para que cada una comparta al menos
  2,2 m con él); si no, un **pasillo** de 1,2 m entre las dos zonas y dan a él; las de día, a
  su vecina hacia el salón;
* **ventanas**: una por habitación, primero los dormitorios, luego el salón, despacho,
  comedor, cocina, baño; `windows: n` pone exactamente n (más que habitaciones: las mayores
  repiten), en el tramo libre más largo de una pared exterior de la habitación.

En una frase que crea una casa y nombra algún tipo de habitación además de dormitorios, la
lista es el programa (`habitación` / `room` a secas cuenta como dormitorio) y `N ventanas`
son `windows`; sin esa lista, `rooms` / `bedrooms` siguen como antes (y ahora, si un salón y N
dormitorios no caben en una fila, salen las dos zonas; las filas de `rooms` llevan puertas).

**`scale_room`** (`haz el salón un 20% más grande`, `make the kitchen 10% smaller`): el área
por `factor` moviendo **una** pared, la que menos cambia a las demás: las habitaciones de más
allá se desplazan con ella y las que cruzan su línea (en las otras filas) se estiran lo mismo,
así que una casa rectangular sigue rectangular (decidido así en vez de escalar los dos lados
por √1,2, que estiraría el doble de habitaciones). Empates: crece el lado corto (queda más
cuadrada), luego norte, este, oeste, sur. Con la casa del MVP: el salón crece 1,2 m al norte,
los dormitorios se desplazan y la cocina se estira para que la planta siga entera.

**`move_room {side}`** (`mueve la cocina al lado este`, `move the kitchen to the east`): la
habitación va al final de su fila hacia ese lado y las demás de la fila se corren; sus ventanas
y su puerta exterior van con ella (al mismo lado de la habitación, o al opuesto si ese ahora es
interior); las puertas interiores se rehacen y, si el salón ya no toca a cada habitación de la
fila de al lado, los tabiques de esa fila se mueven para que la toque (si no, se abrirían a la
cocina). Sin fila (una habitación que ocupa todo el ancho), dice que se mueva con `x` / `dx`.

Todavía no: el programa en una casa de varias plantas (`layout` pide una planta; `bedrooms`
reparte varias).

---

## Terrazas y balcones (§29)

![«Añade una terraza en L al sur y al este elevada 60 cm»: una tarima en L a inglete por la esquina sureste, con barandilla y tres escalones hacia la puerta principal](docs/preview_terraces.png)

Una **terraza** (`blender/model/terrace.py`) es una plataforma fuera de una fachada de una
planta: en la baja, una tarima a ras del suelo de la casa (sin escalón en la puerta); en una de arriba, un
**balcón** (losa de 18 cm con barandilla). Se coloca por la fachada en la que se apoya (`side`:
la línea más exterior de su planta por ese lado), dónde a lo largo de ella (`position` 0..1, su
centro, como una puerta en su pared), su ancho (`width`, a lo largo) y su fondo (`depth`, hacia
fuera), así que sigue a la casa cuando las habitaciones se mueven o la casa cambia de tamaño (y
desaparece con su planta). Opcional: `railing` (por defecto en los balcones, no en las tarimas;
0,9 m, 1,1 m por encima de 6 m como el CTE DB-SUA) y `cover`: `pergola` (pilares, viga y
cabios) o `roof` (pilares y un tejadillo a un agua de 10°: un porche cubierto).

* **Herramienta** `add_terrace` (`side`, `level`, `room`: delante de esa habitación, `width`,
  `depth`, `position`, `railing`, `cover`, `door`): con `door`, una puerta desde la habitación de
  detrás si no hay ninguna: en el tramo libre de pared más cercano a su centro, o la ventana que
  tiene delante pasa a ser puerta (balconera). `remove_terrace` (`id`, o `side`).
* **Frases**: `Añade una terraza orientada al sur`, `añade una terraza al este con pérgola de 4
  x 3`, `pon una terraza en la cocina`, `añade un balcón al norte` (con varias plantas, en la
  primera de arriba), `añade un porche cubierto al oeste`, `add a south-facing terrace`, `quita
  la terraza del este`, `añade una terraza en L al sur y al este`, `una terraza que da la vuelta
  a la esquina` (a la fachada siguiente en sentido antihorario: sur → este → norte → oeste),
  `una terraza en U al oeste`, `an L-shaped terrace on the south and east`, `a terrace wrapping
  round the corner`, `una terraza elevada 60 cm` (sin número: 0,5 m), `a 0,8 m del suelo`,
  `raised 50 cm`, `con escalones al oeste`, `sin escalones`. Las frases ponen la puerta (salvo
  `sin puerta`).
* **El porche es una habitación** (decidido con Josemi en #35): un `porche` a secas es un
  `kind: porch`, como en los ejemplos de §19/§20; sólo `porche cubierto/abierto`, `covered
  porch` y `veranda` hacen una terraza cubierta.
* **Por las esquinas** (`wrap`): una terraza puede seguir por la fachada de al lado, en **L**
  (`wrap: [east]` tras `side: south`) o en **U** (dos lados: `wrap: [north, east]` tras `west`);
  cada tramo es `{side, width}` (`width` desde la esquina; un tramo entre dos esquinas va de
  esquina a esquina). Con `wrap`, el primer tramo también arranca en la esquina (su `position` se
  ignora). En la esquina la tarima, la barandilla y la pérgola van **a inglete**: cada tramo es
  un trapecio que termina en la diagonal de la esquina de la casa a la exterior, las vigas se
  encuentran en un pilar, una limatesa de la pérgola sigue la diagonal (los cabios mueren en
  ella) y los tejadillos se cortan en limatesa (la misma pendiente). Sin `wrap`, el JSON es el de
  antes.
* **Elevada y con escalones** (`height`, `steps`): la casa del modelo está a ras del jardín, así
  que una tarima a ras del suelo de la casa no tiene escalones. `height` (0–2 m, sólo en la planta
  baja) la levanta sobre el jardín (sobre un zócalo hasta el suelo); con más de una contrahuella
  (0,17 m) lleva **escalones** (`steps: auto`, por defecto): contrahuellas ≤ 0,17 m, huella de
  2C + H = 0,63 m (al menos 0,30), 1,2 m de ancho. Dónde: si la puerta principal (la primera
  puerta exterior de la planta baja, la del camino) da a la terraza, enfrente de ella en su borde
  exterior, y **el camino del jardín sale del pie de los escalones**; si no y hay camino, en el
  borde libre más cercano a esa puerta; si no, centrados en el borde libre más largo. `steps:
  none` los quita, `steps: <lado>` los pone en el borde que mira a ese lado. La barandilla deja
  el hueco de los escalones; por defecto una tarima de más de 0,55 m lleva barandilla. Los
  **balcones nunca tienen escalones**. Ojo: como la planta baja está a ras del jardín, una tarima
  elevada queda por encima del suelo de la casa en su puerta (pregunta abierta: ¿un zócalo para
  la casa?).
* **Reglas**: `terrace_detached` (error: menos de 1 m del borde interior de algún tramo apoyado en
  una pared exterior, p. ej. delante de un entrante de una planta en L), `terrace_no_door` (aviso)
  y `terrace_no_steps` (aviso: una tarima elevada sin escalones, `steps: none`). Una
  puerta de una planta de arriba que da a un balcón ya no es `door_to_void`. Dos terrazas de una
  planta no pueden solaparse (regla dura).
* **Blender**: un objeto por terraza (`aig_type` `terrace`), sólidos en los materiales del
  estilo, como las escaleras: tarima de madera (cottage, fantasía, escandinavo), losa de piedra
  (medieval) o porcelánico blanco con barandilla de vidrio y acero (moderno). Aparece en la
  animación con el suelo de su planta.
* **La vista 3D**: `web/builder/terrace.js` es una copia de `terrace.py` (los mismos números:
  `web/tests/fixtures/terraces.json`); botón **Terraza**: clic en una pared exterior → una terraza
  en esa fachada, centrada ahí, con su puerta (en una planta de arriba, un balcón).
* **Física**: los estudios (energía, luz natural, acústica, condensaciones) **ignoran las
  terrazas**, decidido así con Josemi en #35: la pérgola o el tejadillo no sombrean las ventanas
  en los cálculos y una terraza no cambia ningún resultado.

---

## Interiores (habitaciones y muebles)

![el cottage amueblado en la vista Interior: paredes cortadas, sin tejado](docs/preview_interior.png)

`blender/interior/` es una capa propia (Python puro salvo las mallas), dentro del mismo modelo:

**Decisiones de #23 (2026-12-16):** se enriquecerá el catálogo propio compartido por Blender
y la vista web; **no** se integrarán armarios de Home Builder en esta capa (el addon sigue
disponible en el editor). `create_house` **sigue sin muebles**: Amueblar / `auto_furnish` los
activa explícitamente. #22 se fusionó el 2026-12-16 y ya no es un bloqueo para #23.

Esta etapa incorpora el punto 5: luz y acústica usan `room.kind` cuando está indicado y
solo recurren al nombre si falta. Conserva las fórmulas, los límites y la clasificación
previos de cada estudio; no cambia las casas sin `kind` ni añade muebles por defecto.
Las **escaleras** (decisión 3) van en su propia rama `stairs`, encima de `furniture-styles`
(ver *Escaleras* abajo). El **movimiento de grupos** (punto 6:
la cama con sus mesitas) va en su propia rama `furniture-groups`, encima de #23 (ver *Grupos*
abajo), y el **estilo de los muebles** según la casa (punto 2) en `furniture-styles`, encima
de esa (ver *Estilo de los muebles* abajo).

* **Tipo de habitación** (`rooms[].kind`): `living`, `kitchen`, `dining`, `bedroom`,
  `bathroom`, `hall`, `garage`, `office`, `storage`, `porch` u `other` (sin muebles). Sin
  `kind`, sale del nombre en español o inglés (`cocina_2`, `dormitorio`, `baño`, `despacho`,
  `garaje`, `recibidor`, `trastero`, `main` = salón…: `catalogue.kind_of`).
* **Muebles**: `house.furnished` enciende la capa. Una habitación **sin** lista `furniture`
  tiene la distribución automática de su tipo (derivada como las paredes: sigue a la
  habitación si cambia de tamaño o se mueve una puerta); **con** lista (`[]` = vacía) tiene los
  muebles puestos o movidos a mano: `{id, type, x, y, rotation, width?, depth?, height?,
  parent?}`, (x, y) el centro en coordenadas de la habitación (desde su `x, y`: en una
  habitación polígono, la esquina de su caja), `rotation` en grados (0, 90, 180, 270 en las
  paredes de un rectángulo; cualquier ángulo, a 0,001°, contra una pared inclinada). El primer cambio a
  mano de una habitación guarda sus muebles automáticos como su lista; `auto_furnish` la
  devuelve a automática.
* **Reglas** (`blender/interior/layout.py`, deterministas, sin azar): nada fuera de la
  habitación ni encima de otro mueble; cada mueble deja libre su espacio delante (sentarse,
  abrir, pasar) o alrededor (mesa, isla, coche); el **barrido de las puertas** (un cuadrado del
  ancho de la puerta, a los dos lados de una puerta interior) siempre libre; **delante de una
  ventana** nada más alto que su alféizar (una cama, un sofá, una encimera o un escritorio sí;
  un armario o una nevera no). Por tipo:
  dormitorio: cama de matrimonio contra la pared opuesta a la puerta, centrada, mesitas a los
  lados, armario en una esquina de otra pared, escritorio bajo la ventana si hay sitio (una
  habitación estrecha: cama individual); cocina: fregadero bajo la ventana, fuegos a ~1 m,
  nevera en una esquina, encimeras en todo lo que queda de esa pared y un tramo en L, isla si
  es grande (≥ 3,4 m de lado), si no una mesa; salón: sofá de cara a la ventana con mesa baja,
  sillón y mueble de la tele enfrente, estantería, comedor si pasa de 30 m²; comedor: mesa con
  sillas y aparador; baño: bañera (o ducha si es pequeño), inodoro, lavabo; recibidor,
  despacho, garaje (coche + banco de trabajo), trastero (estantes), porche. Lo que no cabe se
  dice (`missing`) y se intenta antes una versión más pequeña.
* **Puertas interiores**: `auto_furnish` pone primero una puerta a cada habitación a la que no
  se llega (desde las que tienen puerta a la calle; en una planta alta, desde la mayor, donde
  llegaría la escalera), en la pared más larga que comparte con una a la que sí se llega
  (`doors: false` no las pone). Los ejemplos no tenían ninguna. También en una pared
  inclinada compartida. Si una escalera tapa el centro del tramo libre, la puerta se corre de
  10 en 10 cm (o pasa a la siguiente pared) hasta donde la escalera la deja abrir.
* **Habitaciones polígono** (una L, un mirador, una esquina cortada: docs/FREE_FORM.md): su
  interior es el polígono de las caras interiores de sus paredes y tiene un lado por arista
  (`e0`, `e1`…, en el orden de `points`). Las mismas reglas: un mueble de pared se apoya en
  cualquier arista recta y **toma su ángulo** (su planta es entonces un rectángulo girado, no se
  encaja a los ejes); «dentro», «solapa», el barrido de las puertas y el frente de las ventanas
  se comprueban con esos polígonos (en una L nada cruza la esquina interior; el frente de una
  ventana en una pared inclinada es un rectángulo girado). «La pared de enfrente» de una arista
  es la que más la mira. Al cambiar la forma de la habitación sus muebles a mano se quedan
  donde están en la casa (sus x, y se recalculan) y se quita el que quedaría fuera; lo que no
  cabe se dice en `missing`. En la web el arrastre pega el mueble a la pared inclinada más
  cercana (y a una segunda en una esquina); en Blender se gira la malla con su ángulo.
* **Grupos** (`parent`): un mueble va con su «padre» (las mesitas con su cama, la mesa baja
  con su sofá, los sillones con esa mesa). El grupo de un mueble es él y los que tienen
  `parent` = él, y los de estos (el sofá: su mesa baja y los sillones de la mesa:
  `layout.group`). **Mover, girar o quitar** un mueble lo hace con todo su grupo: los demás
  guardan su sitio respecto a él y giran alrededor de su centro (`layout.moved_group`); el
  grupo entero tiene que caber (dentro de la habitación, sin pisar otro mueble ni su espacio
  libre, fuera de puertas y ventanas; los del grupo no se estorban entre sí) o **no se mueve
  nada** (`layout.group_problem`); es una sola orden, un solo paso de deshacer. Un mueble del
  grupo movido solo (una mesita) se mueve solo, con los suyos; sigue en el grupo mientras
  quede cerca de su padre (a ≤ 0,6 m, `GROUP_REACH`, `layout.stays_with`) y si se aleja deja
  el grupo (`parent` se borra). En la web arrastrar la cama (o girarla con R) muestra y guarda
  el grupo entero (`furniture.js` `moveInRoom`, lo mismo que Python); un grupo no se lleva a
  otra habitación (un mueble solo sí). La distribución automática pone el grupo junto, como
  antes. Al cambiar la habitación de tamaño (`fit`) cada mueble se ajusta por separado.

  ![arrastrando la cama: sus dos mesitas van con ella («cama + 2»)](docs/preview_furniture_group.png)

* **Estilo de los muebles** (`house.style`, decisión 2 de #23): los muebles se visten con el
  estilo de la casa, en Blender y en la vista 3D por igual (`shapes.boxes(tipo, w, d, h,
  estilo)` ↔ `furniture.js` `boxes`, el mismo test de `furniture.json`, ahora con los cuatro
  estilos). Nada más en el modelo: el estilo no se guarda en cada mueble, se lee de la casa al
  construir; cambiar el estilo (`modify_house style`, los botones de la vista) es **una sola
  orden y un solo paso de deshacer**, y los muebles (automáticos o puestos a mano) cambian con
  ella.

  | estilo | materiales | formas |
  | --- | --- | --- |
  | `cottage` | los de siempre: roble claro, tela azul gris, lino | las de siempre |
  | `medieval` | roble oscuro, roble negro, lana roja, piel, lino crudo, hierro, losa de piedra | **bancos** en vez de sillas a los dos lados de la mesa de comedor, sobre caballetes; taburete en el escritorio; mesas, mesitas y bancos sobre dos tablas macizas; cabecero alto entre dos postes y pie de cama; sofá y sillón = escaño de madera con cojín; flejes de hierro en el armario |
  | `modern` | **lacado blanco** (con brillo), grafito, fieltro gris, acero cepillado, cuarzo blanco | patas finas de metal (mesas, sofá, sillas, mesitas, bancos); sillas más finas; cama de plataforma sobre zócalo con cabecero tapizado bajo; armario y mesitas sin tiradores |
  | `fantasy` | su paleta: miel, ciruela (el entramado), terciopelo verde azulado (los marcos), oro, rosa, latón, verde mar | patas gruesas; cabecero escalonado como un arco; sillas con cresta; cojín corrido en el respaldo del sofá |
  | `scandinavian` | **abedul** claro, madera pintada de blanco, lana gris clara, avena, lino blanco, acero negro, laminado blanco | patas finas de abedul (mesas, mesitas, sofá); sillas de respaldo abierto (dos postes y un travesaño); cama sobre patas con cabecero bajo de abedul; sofá de brazos finos sobre patas |

  Un estilo **no cambia el tamaño** de ningún mueble: sus cajas caben siempre en las del
  cottage (ancho, fondo y alto; lo comprueban los tests), así que la distribución de cada tipo
  de habitación es la misma en los cuatro estilos y no hace falta volver a encajar nada. El
  único cambio de «tipo» (los bancos de la mesa medieval) está dentro de la propia mesa de
  comedor, en la franja de sus sillas. Un estilo desconocido se viste de cottage. Los
  materiales de un estilo son `<estilo>_<clave>` (`medieval_wood`…, `shapes.MATERIALS`, con
  `FINISH` = brillo/metal propios); en Blender son `AIG_FURNITURE_<clave>`: el sombreador de
  madera en el color del estilo (claves `FURNITURE`, `FRAME`) o uno liso. Cada objeto lleva
  `aig_style`, y el `ping` del editor en vivo dice `scene.furniture_style`.

  ![los cuatro estilos: el mismo comedor y dormitorio en cottage, medieval, moderno y fantasía](docs/preview_furniture_styles.png)

  ![un despacho con una pared inclinada: escritorio, sillón y estantería de espaldas a ella](docs/preview_interior_polygon.png)

Herramientas (MCP y órdenes estructuradas): `set_room_kind`, `auto_furnish` (`room` o toda la
casa), `clear_furniture`, `add_furniture` (sin `x`/`y`: donde mejor cabe; sin `room`: en la
primera habitación de un tipo que lo tiene), `move_furniture` (`x`/`y` o `dx`/`dy`,
`rotation`; con su grupo), `remove_furniture` (`item`: su id o su tipo; con su grupo). Las salidas traen `interior`: cada
mueble donde está (centro en la casa, giro, tamaño) y lo que no cupo. Frases:

| frase | órdenes |
| --- | --- |
| amuebla la casa · furnish the house | `auto_furnish` |
| amuebla el salón | `auto_furnish room=salon` |
| pon una isla en la cocina | `add_furniture type=island room=cocina` |
| añade una cama al dormitorio · add a bed to the bedroom | `add_furniture type=bed room=dormitorio` |
| pon dos sillones en el salón | 2 × `add_furniture type=armchair` |
| quita el sofá · remove the sofa | `remove_furniture item=sofa` |
| mueve la cama 50 cm al oeste · gira la cama (con sus mesitas) | `move_furniture dx=-0.5` · `rotation` +90 |
| el despacho es un dormitorio · the kitchen is a dining room | `set_room_kind kind=bedroom` |
| vacía el salón · quita todos los muebles | `clear_furniture` |
| render del interior | `render_house interior=true` |

En Blender (`blender/interior/furniture.py`) cada mueble es una malla de pocas caras hecha de
las mismas cajas que dibuja la web (`blender/interior/shapes.py` ↔ `web/builder/furniture.js`,
iguales por el test de `web/tests/fixtures/furniture.json`), con materiales de la paleta
(`FURNITURE` es el sombreador de madera de los suelos en roble claro, tela, lino, cerámica,
metal, encimera…), `aig_type: furniture`; aparece con el suelo en la animación y va en el glTF.
`render_house interior: true` (`build_house.py --interior`) hace un **corte**: sin tejado ni
plantas altas en el render, cámara a 62°.

## Escaleras

Decisión 3 de #23: *"Escaleras: sí, con varios tipos (recta, en L, en U, de caracol) y hueco en
el suelo de arriba."* Una escalera (`house.stairs[]`, `blender/model/stairs.py`) está en una
habitación de una planta (`room`, `from_level`) y sube a la siguiente (`to_level` =
`from_level + 1`). Como un mueble, tiene un centro `x`, `y` en la habitación (desde su esquina
suroeste; la de su caja si es un polígono; en la de caracol, su columna) y un giro `rotation`
(grados antihorarios; 0: el primer tramo sube hacia el norte), más `type` y `width` (ancho libre
de los tramos; de los peldaños en la de caracol; 0,6 a 1,6 m, por defecto 0,9 y 0,8 la de
caracol). Solo está en el JSON si hay alguna: **las casas viejas no cambian**.

Todo lo demás sale de la altura entre plantas (la altura de la planta de abajo):

* **Reglas** (CTE DB-SUA 4 y la mayoría de códigos): contrahuella ≤ 0,19 m, huella ≥ 0,25 m,
  `2C + H = 0,63 m` (Blondel), 2 m de altura libre sobre los peldaños. Con 2,8 m: 15
  contrahuellas de 0,187 m y huellas de 0,257 m (2C+H 0,630). En L y en U el descansillo es el
  último peldaño del primer tramo (8 + 7). **De caracol** (vivienda): contrahuella ≤ 0,22 m,
  huella ≥ 0,20 m en su línea de huella (el centro del peldaño), y cada vuelta sube al menos
  2 m + el peldaño más grueso (0,12 m, piedra) sobre la de abajo: con 2,8 m y 0,8 de ancho, 13
  peldaños de 0,215 m a 23,9° (una vuelta = 3,25 m).
* **Tipos**: *recta* (un tramo); *en L* (un tramo hacia el norte, descansillo cuadrado, otro
  hacia el oeste: gira a la izquierda; para la derecha, gírala o ponla en otro rincón); *en U*
  (descansillo a lo ancho de los dos tramos, el segundo vuelve junto al primero con un ojo de
  0,10 m); *de caracol* (peldaños en cuña alrededor de una columna de 0,08 m de radio, sube en
  sentido antihorario desde el este, con una meseta arriba a ras del suelo de la planta).
* **Hueco** (`hole`): en el suelo de arriba, sobre cada peldaño que no tendría 2 m libres hasta
  la cara de abajo del forjado (0,12 m bajo el suelo de arriba): desde el primero así hasta
  arriba (con 2,8 m, todos menos los 3 primeros); en la de caracol, un disco de 24 lados. Un
  **antepecho** de 0,9 m lo rodea arriba salvo por donde se llega. La escalera lleva barandilla
  (pasamanos a 0,9 m sobre las narices, balaustres con 10 cm libres).
* **Encaja** (`problem`): dentro de su habitación (entre las caras interiores de sus paredes),
  con 0,8 m libres delante del primer peldaño; fuera del barrido de las puertas; sin pisar otra
  escalera ni su hueco; su hueco **dentro de una sola habitación de arriba** (nunca corta una
  pared), fuera del barrido de sus puertas, con 0,8 m libres donde se llega; y los muebles
  puestos a mano no estorban. `House.validate` lo comprueba (los muebles, las herramientas).
* **Muebles**: la distribución automática deja libres la escalera, su zona de entrada, el hueco
  y su zona de llegada (`stairs.zones` → `RoomPlan.blocked`); mover o añadir un mueble encima se
  rechaza ("it would be in the way of the stairs"), y una escalera encima de un mueble puesto a
  mano también.
* **Al añadir plantas no se ponen escaleras**: `add_stair` es explícito. Sin `x`/`y` busca dónde
  cabe mejor (contra las paredes, en un rincón, lejos de las puertas; los 4 giros si no se da
  `rotation`); sin `room`, en un recibidor, un salón o la habitación más grande de la planta
  (`level`, por defecto la baja). Quitar la planta de arriba o la habitación quita la escalera;
  hacer la habitación demasiado pequeña se rechaza.

Herramientas (MCP 1.2.0+ y órdenes estructuradas, un paso de deshacer cada una): `add_stair`
(`type`, `room`, `level`, `x`/`y`, `rotation`, `width`), `move_stair` (`item`, `x`/`y` o
`dx`/`dy`, `rotation`, `room`: a otra habitación de la misma planta), `remove_stair`,
`set_stair_type` (`type`, `width`: en su sitio si cabe, si no donde quepa en la habitación).
Las salidas traen `stairs`: cada una donde está, sus reglas, huella, zonas libres, hueco y su
área. Frases:

| frase | órdenes |
| --- | --- |
| añade una escalera de caracol en el salón · add a spiral staircase in the living room | `add_stair type=spiral room=salon` |
| pon una escalera en L · añade una escalera en U · añade una escalera (recta) | `add_stair type=L` · `U` · `straight` |
| cambia la escalera a una en U · haz la escalera de caracol · change the stairs to a spiral | `set_stair_type type=U` · `spiral` |
| mueve la escalera 50 cm al oeste · gira la escalera | `move_stair dx=-0.5` · `rotation` +90 |
| quita la escalera · remove the stairs | `remove_stair` |

**Blender** (`blender/geometry/stairs.py`): un objeto `AIG_stair_<id>` por escalera
(`aig_type: stair`, `aig_stair`, `aig_level`: aparece con el suelo de su planta en la animación),
hecho de sólidos (dos polígonos y sus caras) que da `stairs.pieces`: peldaños, tabicas,
zancas, descansillo, columna y meseta de la de caracol, pasamanos, balaustres y el antepecho de
arriba, en los materiales del **estilo** de la casa (los de los muebles): *cottage* madera con
tabicas blancas y balaustres blancos; *medieval* bloques macizos de piedra y hierro forjado;
*moderno* peldaños gruesos sin tabica sobre zancas grafito y barandilla de vidrio; *fantasía*
madera miel, tabicas turquesa y latón; *escandinavo* peldaños de abedul sin tabica sobre
zancas blancas, balaustres blancos y pasamanos de abedul. El suelo de la habitación de arriba es una losa con
agujeros (`room.holed_slab_bmesh`: triangulada con `stairs.triangulate`, la misma que la web).
El corte del interior (`render_house interior`) enseña la escalera de su planta.

**Web**: `web/builder/stairs.js` es la misma geometría (reglas, planta, sólidos, dónde está, hueco,
zonas, triangulación; `web/tests/fixtures/stairs.json` mantiene ambas iguales). El selector de
planta (P1) enseña el hueco y la escalera de abajo en fantasma; en la paleta de una habitación
(Interior, clic en la habitación) *+ escalera recta / en L / en U / de caracol* si hay planta
encima; arrastra una escalera para moverla (pasos de 5 cm, también a otra habitación de su
planta; roja donde no cabe), R la gira, Supr la quita, y con ella seleccionada un desplegable
cambia su tipo. Todo pasa por `/api/build` (un paso de deshacer).

**Física**: el hueco no es suelo útil: `envelope.floor_area` (y la inercia de los forjados de
`energy`) resta su área; el volumen no cambia (el aire del hueco ya está dentro de la envolvente
y el forjado que falta son centímetros). La envolvente no cambia (el hueco es interior). La
acústica y la luz natural siguen tratando cada habitación por separado (el hueco las une; no
se modela). EnergyPlus no cambia.

![los cuatro tipos: recta, en L, en U y de caracol, con su hueco arriba](docs/preview_stairs.png)

## Reglas de arquitectura (revisar la casa)

Fase 12 (§21). Dos capas (`blender/model/rules.py`, Python puro):

* **Reglas duras: rechazan el cambio.** Son `House.validate` (y `stairs.check`), que el ejecutor
  pasa después de cada orden: habitaciones que se solapan, demasiado pequeñas para sus paredes o
  fuera de la huella, huecos fuera de su pared, más altos que ella o solapados, escaleras que no
  caben (tabica, huella, 2T + H, altura libre, el hueco de arriba dentro de una habitación, lejos
  de las puertas y de otras escaleras). Una casa que las rompe no se guarda nunca: ni la vista 3D,
  ni Blender, ni los estudios la ven. No cambian con esta fase.
* **Reglas blandas: solo avisan.** Una casa que las rompe se puede construir, pero no es (todavía)
  una buena casa; a menudo es el estado normal a mitad de un diseño (dibujas la habitación, luego
  su puerta), así que nunca rechazan un cambio.

| código | gravedad | qué |
| --- | --- | --- |
| `invalid` | error | la casa rompe una regla dura (solo una casa dada a `check_house`) |
| `no_entrance` | error | ninguna puerta en una pared exterior de la planta baja |
| `room_unreachable` | error | ninguna puerta (ni escalera) lleva a la habitación desde la entrada (búsqueda en anchura por puertas y escaleras) |
| `floor_unreachable` | error | ninguna escalera llega a la planta |
| `room_too_small` / `room_too_narrow` | aviso | menos que el mínimo habitual de su tipo (`MIN_SIZE`: salón 10 m² y 2,5 m, cocina 5 y 1,6, comedor 7 y 2,2, dormitorio 6 y 2, baño 2,5 y 1,2, recibidor 0,9 m, garaje 12 y 2,4, despacho 5 y 1,8) |
| `span_too_long` | aviso | más de `MAX_SPAN` (8 m) en las dos direcciones: el techo necesita una viga o pilares |
| `walls_overlap` | aviso | dos habitaciones a menos de un grueso de pared: sus paredes se solapan |
| `narrow_gap` | nota | dos habitaciones a menos de `MIN_GAP` (0,6 m): un hueco que no se puede usar |
| `opening_near_corner` | aviso | una puerta o ventana a menos de medio grueso + `JAMB` (0,10 m) del final de su pared (la esquina o la pared que llega) |
| `openings_too_close` | aviso | dos huecos de una pared a menos de `PIER` (0,20 m) |
| `door_too_narrow` / `door_too_low` | aviso | una puerta de menos de 0,70 m de ancho o 1,90 m de alto |
| `door_to_void` | aviso | una puerta en una pared exterior de una planta alta (no hay balcón) |
| `window_interior` | nota | una ventana en una pared interior |
| `stair_blocked` | aviso | un mueble colocado a mano encima de una escalera, su espacio libre o su hueco de arriba |
| `overhang` | aviso | parte de una habitación de arriba sin planta debajo (un voladizo necesita estructura) |
| `terrace_detached` | error | menos de 1 m del borde interior de una terraza apoyado en una pared exterior de su planta (una fachada con entrante) |
| `terrace_no_door` | aviso | ninguna puerta de su planta da a la terraza o al balcón |
| `terrace_no_steps` | aviso | una tarima a más de una contrahuella (0,17 m) sobre el jardín sin escalones (`steps: none`, o sin sitio) |

Cada problema trae `code`, `severity` (`error`, `warning`, `info`), `message` (inglés), `es`, y
dónde: `level`, `room`, `wall`, `opening` (`kind` e índice en `doors`/`windows` de su planta),
`stair`, `at` (x, y del mundo: donde va la marca), `value` y `limit`.

* **MCP 1.3.0**: `check_house` (solo lectura) da `ok`, `counts` por gravedad, `text` ("2 errors,
  1 warning") y la lista; con `house` revisa ese JSON en vez del de la sesión (sin cambiar nada).
  Cada herramienta que cambia la casa trae `warnings` (los problemas que ese cambio añadió) y
  `problems` (cuántos hay ahora, por gravedad).
* **Web**: una marca (roja error, ámbar aviso, azul nota) sobre cada problema de las plantas que
  se ven, y el botón **Revisar** de la barra con la cuenta; clic: la lista; clic en un problema:
  selecciona lo que lo causa (habitación, pared, puerta, ventana, escalera) y la cámara va allí.
  Tras un cambio con el ratón, el aviso sale en el mensaje (⚠).
* **Caja de órdenes**: "revisa la casa", "comprueba el plano", "¿qué problemas tiene la casa?",
  "check the house", "is the house ok?" listan los problemas; y cada orden que cambia la casa
  dice los avisos que añadió.

Los ejemplos (`examples/`) no tienen puertas interiores: dan `room_unreachable` (y el medieval
`floor_unreachable`) hasta que *Amueblar* (`auto_furnish`, que añade las puertas que faltan) o
una puerta a mano los arregla.

![un aviso: una habitación sin puerta, su marca y la lista](docs/preview_rules.png)

## Rendimiento: muchas casas

Fase 15 (§24): 100+ edificios, 1000+ árboles, 10000+ elementos decorativos. El modelo no cambia
(una casa); un **sitio** es una lista de colocaciones `(casa, x, y, giro)` más árboles y piedras
alrededor, solo para Blender y la vista 3D:

* **Blender** (`blender/geometry/site.py`, lo puro en `blender/model/site.py`):
  `build_site(places, trees, decor, mode)`. `instanced` genera **cada casa distinta una sola vez**
  (`generate_house`, clave = hash de su JSON) en una colección fuera de la escena y cada
  colocación es una **instancia de colección** (centrada en su sitio con `instance_offset`);
  `lod` además dibuja las casas a más de `lod` metros de la cámara con un **proxy** (cada planta un
  prisma sobre el contorno de sus habitaciones, el tejado con sus caras, unas decenas de
  triángulos); árboles y piedras son **instancias de Geometry Nodes** sobre puntos (los
  prototipos de `environment/assets.py`), nunca realizadas. `naive` (el «antes»): cada casa
  generada por separado y árboles y piedras realizados.
* **Web** (`web/builder/village.js`, solo vista): la casa de la vista repetida; `instanced` = un
  `InstancedMesh` por material (25 llamadas de dibujo, sea cual sea N), árboles y piedras
  `InstancedMesh`; `lod` = además proxy (prisma + tejado, sin sombra) para las casas lejanas y
  las piedras en celdas (`InstancedMesh` por celda: three las descarta fuera de pantalla y las
  lejanas se ocultan sin reescribir matrices).
* Bancos de pruebas: `bench/village.py` (Blender: construir, evaluar, triángulos, memoria,
  render Cycles CPU) y `bench/village_web.mjs` (Chromium sin pantalla: llamadas de dibujo,
  triángulos, fps girando la cámara; `GPU=1` usa la GPU: en el WSL2 del Alienware ANGLE GL-EGL =
  D3D12 = RTX 3090).

Medidas (Alienware, ejemplos en 6 variantes de estilo; render 640×360, 4 muestras):

| Blender | casas / árboles / piedras | construir | memoria máx. | render |
| --- | --- | --- | --- | --- |
| naive | 10 / 100 / 1000 | 1,63 s | 1,25 GB | 1,43 s |
| instanced | 10 / 100 / 1000 | 1,11 s | 0,81 GB | 0,85 s |
| naive | 100 / 1000 / 10000 | **68,7 s** | **8,44 GB** | **8,76 s** |
| instanced | 100 / 1000 / 10000 | **1,24 s** | **0,84 GB** | **1,07 s** |
| lod (200 m: 15 casas enteras, 85 proxies) | 100 / 1000 / 10000 | 1,11 s | 0,84 GB | 0,89 s |

| web (1280×682) | casas / árboles / piedras | llamadas | fps RTX 3090 | fps SwiftShader (CPU) |
| --- | --- | --- | --- | --- |
| naive | 100 / 1000 / 10000 | 9093 | 14 | 6,6 |
| instanced | 100 / 1000 / 10000 | 25 | **60** (vsync) | 5,9 |
| lod 150 m | 100 / 1000 / 10000 | 27 | **60** (vsync) | **12,6** |
| naive | 400 / 4000 / 40000 | 36619 | 3,3 | — |
| instanced | 400 / 4000 / 40000 | 25 | 60 | — |
| lod 150 m | 400 / 4000 / 40000 | 7 | 60 | — |

En la GPU manda el número de llamadas (instanciar basta); en SwiftShader (sin GPU) mandan los
triángulos, y ahí ayuda el LOD.

## Varios edificios

![Un sitio de cinco edificios en la vista 3D](docs/preview_village_site.png)

Josemi (#30): «yes, we want a multi-building model!!». Diseño completo en
[docs/MULTI_BUILDING.md](docs/MULTI_BUILDING.md). Un **plan de sitio** (`blender/model/siteplan.py`,
Python puro) es una lista de edificios (`Building`: `id` `b1`, `b2`…, la `House` de siempre, `x`,
`y` del origen de la casa en el sitio y `rotation` en grados en sentido antihorario) sobre un
**terreno compartido** (`Ground`: terreno, árboles, jardín, semilla y el clima `site` de
siempre: zona, norte, ruido).

* **Un edificio = una casa**: un JSON de una casa (todos los de antes) se carga como un sitio de
  un edificio `b1` y se guarda **idéntico, byte a byte**; un sitio de un edificio no tiene terreno
  propio (el de la casa es el del sitio) y su casa está siempre en el origen. Con 2+ edificios el
  JSON es `{"site_plan": {...}, "terrain": {...}, "site": {...}, "buildings": [{"id", "x", "y",
  "rotation", "house"}]}` (cada `house` sin `terrain`, `site`, `tree_count` ni `terrain_margin`:
  son del terreno). Añadir un edificio y quitarlo devuelve el mismo JSON.
* **Edificio activo**: todas las herramientas de antes trabajan en él (o en el que diga su
  argumento opcional `building`: `b2`, su nombre o su número `2`); las del entorno
  (`create_terrain`, `add_tree`…, `set_site`) cambian el terreno compartido. Elegir el activo no
  es un paso de deshacer; **un solo historial** para todo el sitio (deshacer quita el último
  cambio, sea del edificio que sea; las etiquetas dicen dónde: `b2: create_room`).
* **Herramientas nuevas**: `add_building` (ejemplo, estilo, tamaño o `copy` de otro; al `side`
  norte/sur/este/oeste de otro, a 6 m y más allá si ese sitio está ocupado, o su centro en `x, y`),
  `remove_building`, `move_building` (`dx, dy` o centro `x, y`), `rotate_building` (`by` o
  `rotation`, sobre su centro), `set_active_building`, `list_buildings`, `get_site`;
  `render_house` / `animate_house` con `site: true` (todo el sitio; la animación construye el
  edificio activo entre los demás). Los estudios (energía, acústica, luz, condensaciones,
  EnergyPlus, construcción) son por edificio, con el clima del sitio y **su propio norte** (el
  del sitio girado con el edificio).
* **Reglas**: duras (se rechaza): cada casa válida, ids y nombres únicos, como mucho 200 edificios
  y **dos edificios no se solapan** (sus muros no se cruzan). Blandas (avisos): las de cada casa,
  con `building`, y entre edificios `buildings_too_close` (menos de 3 m entre muros) y
  `roofs_overlap` (los aleros se tocan).
* **Frases**: «añade otra casa al norte», «copia la casa», «mueve la casa 2 diez metros al
  este», «gira la casa 2 90 grados», «trabaja en la casa 2», «en la casa 2, añade una ventana a la
  cocina», «borra la casa 2», «lista las casas» (y en inglés).
* **Blender** (`blender/geometry/siteplan.py`): cada casa distinta se genera una vez y cada
  edificio es una instancia (el caché de #30); el enlace en vivo regenera solo las casas cuya
  clave cambió (mover o girar un edificio solo mueve su instancia) y el terreno
  (`blender/environment/site_layout.py`: una explanada por edificio, un camino desde cada
  puerta, árboles, piedras y hierba alrededor de todos) solo cuando cambia.
* **Vista 3D**: se dibujan todos los edificios (los demás con `InstancedMesh` por casa distinta y,
  con más de 40, el proxy de #30 a más de 150 m de la cámara);
  clic en otro edificio = activo (resaltado); la barra *Edificios*: añadir, copiar, borrar, girar
  90° y mover arrastrando (abajo a la izquierda). Las herramientas de siempre y el selector de
  plantas son del activo; la vista dibuja todo en las coordenadas del edificio activo (al cambiar
  de edificio la cámara se queda donde estaba en el sitio).

Medidas (Alienware; `bench/siteplan.py` y `bench/siteplan_web.mjs`; sitio en cuadrícula de 26 m con
las 6 variantes de #30, uno de cada cuatro girado 90°, 60 árboles; render 640×360, 4 muestras):

| modelo / Blender | 20 edificios | 100 edificios |
| --- | --- | --- |
| una edición (`add_window` en un edificio, ejecutor + JSON) | 1,1 ms | 2,0 ms |
| reglas del sitio: en frío / tras editar uno (caché por casa) | 8 / 0,7 ms | 37 / 1,2 ms |
| Blender: primera construcción (6 casas generadas, instancias, terreno) | 1,46 s | 2,49 s |
| Blender: editar un edificio (1 casa generada, terreno conservado) | 0,72 s | 1,43 s |
| Blender: mover un edificio (0 casas generadas, terreno rehecho) | 0,60 s | 1,66 s |
| render Cycles CPU / memoria máx. | 2,5 s / 1,35 GB | 7,4 s / 2,52 GB |

Antes de las rejillas espaciales de `SiteLayout` (explanadas y caminos por celdas) y de los pares
de edificios cercanos (`siteplan.near_pairs`), 100 edificios costaban 31,9 s de construcción y
31,1 s por movimiento (el terreno: cada vértice miraba los 100 edificios y todos los caminos), y
0,8 s de reglas por cambio.

| web, 100 edificios (1280×682) | llamadas | triángulos | fps | ida y vuelta de un cambio |
| --- | --- | --- | --- | --- |
| RTX 3090 (ANGLE D3D12) | 42 | 69 k | **60** (vsync) | 0,17–0,23 s; hasta 5,1 s con el editor ocupado |
| SwiftShader (CPU) | 42 | 69 k | 15 | 0,17–0,23 s |

Con el editor de Blender abierto, cada cambio de un sitio de 100 edificios le cuesta 0,7–3,4 s y
la web espera a que lo tenga (`SETTLE`, 5 s como mucho): ver las preguntas abiertas en
[docs/MULTI_BUILDING.md](docs/MULTI_BUILDING.md).

## Sonidos

La vista 3D suena al construir (`web/builder/sound.js`): un sintetizador mínimo de Web Audio
(osciladores, un buffer de ruido, filtros y envolventes). **Sin ficheros de audio**: nada que
descargar ni licenciar; cada sonido son unas pocas notas programadas al tocarlo. Cálidos y bajos:
cortos (< 250 ms; un estilo toca un acorde de ese estilo, < 1 s), volumen maestro bajo y un
compresor antes de los altavoces (no satura aunque se solapen).

* El **altavoz** de la barra silencia (también la tecla **M**) y el deslizador pone el volumen;
  los dos se guardan en `localStorage` (`ba.sound.muted`, `ba.sound.volume`; por defecto 0,4).
* El `AudioContext` se crea con el primer sonido tras un gesto del usuario (la política de
  autoplay de los navegadores) y se suspende con la pestaña oculta. Silenciado: no se crea.
* `app.js` llama a `sfx(nombre)` una vez por evento; el sonido de un cambio sale de sus órdenes
  (`cueOf(commands)`: la última manda; mover una ventana = quitar + poner → ventana). La caja de
  órdenes suena igual (y "render listo" cuando termina un render).

| sonido | cuándo |
| --- | --- |
| `draw` | empieza un gesto: dibujar una habitación, coger una pared, una habitación, un mueble, una escalera, un edificio |
| `tick` | cambia la etiqueta del gesto (pasos de 5 cm; como mucho uno cada 45 ms; más agudo cuanto más largo) |
| `snap` | el gesto se engancha a una línea (pared, esquina) |
| `commit` | una habitación, una pared, un movimiento, la pendiente del tejado |
| `refuse` | rechazado (por la vista antes de enviar, o por el servidor): un "no" suave y grave |
| `undo` / `redo` | deshacer / rehacer |
| `delete` | quitar una habitación, una ventana, una puerta, un mueble, una escalera, un árbol, un edificio |
| `window` / `door` | poner o mover una ventana (cristal) / una puerta (madera) |
| `furniture` / `rotate` | poner, mover o amueblar / girar 90° (R, girar un edificio) |
| `stair` / `floor` | una escalera (o su tipo) / una planta más |
| `tree` / `roof` | plantar un árbol / el tipo de tejado |
| `style` | el estilo: un acorde de cottage, medieval, modern, fantasy o scandinavian |
| `select` | elegir algo con un clic |
| `building_add` / `building_copy` / `building_move` / `building_select` | un edificio más / una copia / moverlo / elegir otro |
| `warning` | el cambio añadió un aviso de las reglas |
| `render` | un render de Blender está listo |

Tests: `web/tests/sound.test.mjs` (un `AudioContext` falso: cada orden de la vista tiene su
sonido, todos cortos, los `tick` limitados, silencio y volumen guardados, sin `AudioContext`
antes de un gesto ni silenciado, todo pasa por el compresor). Si `window.__sfx` es un array, cada
sonido pedido se apunta en él (`{cue, muted}`): lo usa el e2e.

![el altavoz y el volumen en la barra](docs/preview_sounds_toolbar.png)


## Construcción y emplazamiento

`blender/model/construction.py` (Python puro) dice de qué está hecha la casa, dentro del mismo
modelo (`House.construction`, `House.site`; en el JSON, `construction` y `site`, opcionales):

* **Elementos** (`exterior_wall`, `interior_wall`, `roof`, `ground_floor`,
  `intermediate_floor`): una lista de capas `{material, thickness}` de **fuera (o abajo) a
  dentro (o arriba)**. La suma de las capas de las fachadas **es** el grosor de los muros
  exteriores en la geometría (`Floor.wall_thickness`), y la de los tabiques el de los interiores
  (`Floor.interior_wall_thickness`, nuevo); `House.validate()` lo comprueba y el JSON lo
  respeta al cargarse. Una casa sin construcción (todas las de antes) no cambia: sus estudios
  usan la construcción por defecto de su estilo con la capa principal ajustada al grosor que ya
  tienen sus muros; el primer cambio de la construcción parte de ahí.
* **Ventanas** (`window`): vidrio (`single`, `double`, `double_low_e`, `triple_low_e`), marco
  (`wood`, `pvc`, `aluminium`, `aluminium_rpt`), fracción de marco, o la `u` y la `g` medidas del
  producto; `door_u` para las puertas.
* **Emplazamiento** (`site`): la zona climática del CTE (`D3`, `alfa3`...) o una provincia y su
  altitud (tabla a-Anejo B del DB-HE 2019; sin altitud, la de referencia de la capital del
  DB-HE 2013); `north` (acimut del eje +y del modelo desde el norte) o hacia dónde mira la
  fachada principal; la estanqueidad (`n50` o `q50`). Sin `site`, Madrid (D3).
* **Biblioteca de materiales** (`blender/physics/materials.py`): λ, ρ, c y μ típicos de piedras,
  ladrillos, hormigón, morteros, yeso, aislantes (lana mineral, EPS, XPS, PUR, fibra de madera),
  maderas, tejas, baldosas y láminas, del Catálogo de Elementos Constructivos del CTE y de la
  UNE-EN ISO 10456 (cada material dice su fuente). Son valores genéricos: un proyecto real usa
  los declarados por el fabricante.
* **Estilos**: `modern` = SATE (8 cm de EPS sobre 24 cm de ladrillo perforado), forjados de
  hormigón y ventanas de PVC con doble vidrio bajo emisivo; `cottage` = 25 cm de piedra con
  trasdosado de 8 cm de lana mineral y ladrillo hueco, forjados de madera; `medieval` = 50 cm
  de piedra con revoco de cal **sin aislamiento** (un muro tradicional), cubierta de teja sobre
  tablas. `set_assembly(preset=…)` aplica la de un estilo.

Desde el MCP (herramientas, o una frase en español o inglés con `interpret` + `execute_commands`), con el camino de §20 (frase → intenciones → órdenes
→ validación → casa, deshacer incluido):

```text
pon 8 cm de aislamiento en las fachadas        → set_insulation(element=exterior_wall, thickness=0.08)
set the walls to brick with mineral wool       → set_structure(brick_perforated) + set_insulation(mineral_wool)
10 cm de lana mineral en el tejado             → set_insulation(element=roof, thickness=0.1, material=mineral_wool)
muros de hormigón de 20 cm · sin aislamiento en el suelo
ventanas de triple vidrio con carpintería de PVC · double glazing with wooden frames
la casa está en Burgos a 900 m · zona climática D3, orientada al norte · n50 de 3
¿de qué está hecha? / what is it made of?      → tabla de capas, espesores y U
```

`muros de piedra` sigue siendo las piedras del render (`stone_walls`); `set_structure` con una
piedra en las fachadas las enciende, y con otro material las apaga.

---

## Estudios

Los estudios leen la construcción y la geometría del modelo y calculan en Python puro
(`blender/physics/`), sin Blender. **Son estimaciones para decidir en el diseño, no una
herramienta certificada de cumplimiento del CTE** (para eso están HULC y los programas
reconocidos): simplifican la geometría, usan valores genéricos de los materiales y dicen
cuándo una regla del CTE no se aplica entera.

**Las terrazas y los balcones no entran en ningún estudio** (energía, luz natural, acústica,
condensaciones; decidido con Josemi en #35): ni su pérgola o tejadillo sombrean las ventanas ni
su losa cuenta como puente térmico. Ver [Terrazas y balcones](#terrazas-y-balcones-29).

### Transmitancia térmica (U) de la construcción

`blender/physics/thermal.py`, `get_construction` (MCP; *¿de qué está hecha?* con `interpret` da
`other.study: construction`). Según el **DA DB-HE/1** del CTE:

* Muros y cubierta: `U = 1 / (Rsi + Σ e/λ + Rse)` con las resistencias superficiales de la
  tabla 1 (muros: 0,13 + 0,04; cubierta, flujo ascendente: 0,10 + 0,04) y de la tabla 6 para
  tabiques y forjados interiores. Cámaras de aire sin ventilar: tabla 2 (interpolada).
* Solera: tabla 3 con la longitud característica `B' = A / (P/2)` (área de la planta baja y
  longitud de sus muros exteriores) y la resistencia del aislante `Ra`; columnas `Ra = 0` y
  `D ≥ 1,5 m` (aislamiento continuo), interpolación lineal; por encima de `Ra = 2,5` se suma en
  serie (extrapolación nuestra).
* Ventanas: UNE-EN ISO 10077-1, `Uw = (Ag·Ug + Af·Uf + lg·ψg) / Aw`, con un marco de ancho
  constante según la fracción de marco y ψg de la tabla 10 del DA DB-HE/1; `g` del vidrio de la
  tabla 11.

Comprobado a mano (`tests/test_construction.py`): fachada `modern` (1 cm de mortero, 8 cm de
EPS, 24 cm de ladrillo perforado, 1,5 cm de yeso) R = 2,726 m²K/W → **U = 0,367 W/m²K**; solera
de 10 × 8 m (B' = 4,44) con 5 cm de XPS (Ra = 1,47) → **U = 0,537 W/m²K**; ventana de referencia
1,23 × 1,48 m, doble bajo emisivo (Ug 1,3) en PVC (Uf 1,8), 25 % de marco → **Uw = 1,63 W/m²K**.

Datos: los climas de referencia del CTE (los ficheros `zonaXX.met` del DB-HE, 32 zonas, el
[zip oficial](https://www.codigotecnico.org/pdf/Documentos/HE/CTEdatosMET_20140418.zip)), con
la temperatura y la humedad medias de cada mes y la radiación mensual por orientación
(calculada por R. Villar, IETcc-CSIC, en `cteenergymodel`, licencia MIT), compactados en
`blender/physics/climate_data.py` por `dev/make_cte_climate.py`.

```bash
docker compose run --rm blender pytest tests/test_construction.py
```

### Energía (CTE DB-HE, método mensual)

`blender/physics/envelope.py` + `energy.py`, `energy_study` (MCP) y *estudio energético* /
*¿cuánta energía gasta?* / *energy study* (con `interpret`: `other.study: energy`). Devuelve
los totales, los 12 meses, las pérdidas por elemento y las comprobaciones.

* **Envolvente, del modelo**: una sola zona calefactada (todas las habitaciones y el bajo
  cubierta, porque las cubiertas por defecto se aíslan en los faldones). Muros exteriores de
  cada planta (longitud × altura menos huecos), orientados por el lado de su habitación y
  girados por `site.north` (8 orientaciones); los dos hastiales; la cubierta (planta superior /
  cos(pendiente)); lo que una planta no cubre de la de abajo es cubierta plana y lo que vuela,
  suelo al exterior; la solera (tabla 3 del DA DB-HE/1); ventanas (Uw de cada tamaño) y puertas.
* **Puentes térmicos**: método simplificado 3.2.1 del DA DB-HE/3: las **longitudes se miden en
  el modelo** (esquinas, encuentro con la solera, frentes de forjado, alero, contorno de huecos,
  tabiques que llegan a fachada) y cada tipo tiene una ψ representativa según dónde está el
  aislante de la fachada (por fuera, por dentro o sin él; un forjado de madera no lo corta).
  Son valores del orden de los de UNE-EN ISO 14683 y del atlas de puentes térmicos del CTE,
  elegidos por nosotros (`envelope.PSI`), no un cálculo 2D.
* **Ventilación e infiltración**: caudal mínimo de la tabla 2.1 del DB-HS 3 (12 / 24 / 33 l/s
  con 0-1 / 2 / 3+ dormitorios: las habitaciones que se llaman dormitorio o bedroom) +
  infiltración n50/20, con `n50` del emplazamiento, de `q50`, o el de referencia del Anejo H
  (`n50 = 0,629 (Co·Ao + Ch·Ah) / V`, Co = 16, Ch = 9 en C/D/E y 27 en α/A/B).
* **Demanda mensual**: UNE-EN ISO 13790 (método mensual cuasiestacionario): pérdidas
  `(H_tr + H_ve)(θ_int − θ_e)·t`, ganancias internas + solares, factores de utilización con la
  constante de tiempo `τ = C_m / H` (C_m: capas interiores hasta 10 cm o hasta el aislante,
  UNE-EN ISO 13786). Condiciones del **Anejo D** (residencial): calefacción de octubre a mayo a
  19 °C de media diaria (20 °C de día, 17 °C de noche), refrigeración de junio a septiembre a
  26 °C (media de las horas en que funciona), ganancias internas sensibles 4,81 W/m² (media
  semanal de la tabla b). Clima: el de referencia de la zona (temperatura media mensual,
  radiación mensual por orientación). Ganancia solar por ventana: `0,9·g⊥·(1 − marco)·A·H_sol`.
* **Comprobaciones del DB-HE 2019** (edificio nuevo residencial): U de cada elemento (tabla
  3.1.1.a), `K = H_tr / A` frente a `K_lim` interpolado en V/A (3.1.1.b), `q_sol;jul` ≤ 2,00
  kWh/m²·mes (3.1.2) y `n50` (3.1.3.b, solo si la superficie útil pasa de 120 m²). El DB-HE
  2019 no limita la demanda (limita la energía primaria, HE0, que necesita las instalaciones):
  la demanda se da, no se comprueba.

**Limitaciones**: una zona; sin sombras de obstáculos ni del alero, sin persianas ni toldos
(el modelo no los tiene todavía), sin ganancias solares en los opacos ni pérdidas al cielo; el
terreno a la temperatura exterior del mes; refrigeración sin intermitencia (algo por encima);
materiales genéricos. El [export a EnergyPlus](#estudios) (siguiente PR) da una segunda opinión
horaria.

Comprobado a mano (`tests/test_energy.py`): la **casa caja** `House.simple(10, 8)` con la
construcción `modern` en D3: muros 95,55 m² × 0,3668 = 35,05 W/K, hastiales 22,41 m² → 8,22,
cubierta 97,66 m² × 0,2584 = 25,24, solera 80 m² × 0,5116 = 40,93, ventanas 3,36 m² × 1,640 =
5,51, puerta 4,16, puentes 18,31 → **H_tr = 137,41 W/K**, A = 300,87 m², **K = 0,457 W/m²K**
(K_lim 0,487 en D3 ✔); V = 336,0 m³; n50 (Anejo H) 6,55 h⁻¹. Con eso, calefacción **25 / 103 /
135 kWh/m²·año** en A3 / D3 / E1 y refrigeración 7,7 kWh/m²·año en D3. También a mano: el
método mensual sin ganancias (`H·Δθ·t`) y con ganancias iguales a las pérdidas (η = a/(a+1)),
las consignas (19 y 26 °C) y las ganancias internas (4,81 W/m²) del Anejo D.

```bash
docker compose run --rm blender pytest tests/test_energy.py
```

### Exportación a EnergyPlus

`blender/physics/energyplus.py` + `weather.py`, `export_energyplus` (MCP) y *exporta a
EnergyPlus* (con `interpret`: `other.export: energyplus`). El IDF se escribe en Python puro; EnergyPlus **no** es
una dependencia del servicio Celaut. Un perfil opcional de compose (`dev/energyplus/Dockerfile`:
EnergyPlus 26.2 para CPU y el zip oficial de climas del CTE, ambos con sha256 fijado, 740 MB) lo
simula:

```bash
docker compose --profile energyplus run --rm energyplus            # tests/test_energyplus.py, con las simulaciones
docker compose --profile energyplus run --rm energyplus python3 -m blender.physics.energyplus examples/cottage.json /out/energyplus/cottage --run
```

* **Modelo**: una zona (como el método mensual). Muros exteriores de cada planta con sus
  ventanas y puertas en su sitio, los dos faldones y los hastiales, el suelo de cada habitación
  de la planta baja, y las partes sin planta encima o debajo como celdas; tabiques y forjados
  como `InternalMass` (cuentan su inercia). Construcciones de las capas (`Material`,
  `Material:AirGap`); los puentes térmicos del estudio mensual (Σψ·L) se suman a los muros
  subiendo la conductividad de todas sus capas por un factor (mismo H_tr, misma masa); la
  solera tiene la U de la tabla 3 del DA DB-HE/1 y el terreno la temperatura exterior del mes.
  Ventanas `SimpleGlazingSystem` (Uw de cada ventana, SHGC = g·(1 − marco)). Termostato y
  ganancias internas **hora a hora** del Anejo D (laborables y fines de semana), ventilación +
  infiltración como en el método mensual, `IdealLoadsAirSystem`: su calor y frío sensibles
  son la demanda.
* **Clima**: el fichero `zonaXX.met` del CTE pasado a EPW (punto de rocío, radiación normal
  directa, infrarroja del cielo; está en hora solar: el EPW lleva la zona horaria longitud/15
  para que el sol caiga donde lo tienen los datos).

**Comparación** (`out/energyplus/compare-*.json`, kWh/m²·año, calefacción / refrigeración):

| Casa | Método mensual | EnergyPlus | Diferencia |
|---|---|---|---|
| caja `modern` 10 × 8, D3 | 103,4 / 7,7 | 77,4 / 13,9 | +34 % / −45 % |
| caja, E1 | 134,5 / 0,0 | 103,7 / 1,5 | +30 % / — |
| caja, B4 | 40,4 / 12,5 | 25,5 / 20,7 | +59 % / −40 % |
| `cottage`, D3 | 96,6 / 10,1 | 71,9 / 18,3 | +34 % / −45 % |

No se fuerza el acuerdo. La mayor parte de la diferencia en calefacción es **la radiación solar
que absorben muros y cubierta**, que el método mensual no cuenta: con la absortividad solar de
los opacos a 0,01, EnergyPlus da 98,9 kWh/m²·año de calefacción para el cottage en D3 (el
mensual, 96,6: −2 %) y 4,9 de refrigeración. La refrigeración del mensual queda por encima de
ese caso (no tiene la parada de la mañana del Anejo D) y por debajo del caso real (le faltan
esas ganancias). Sumar las ganancias solares de los opacos al método mensual (UNE-EN ISO 13790,
11.3.4) es el siguiente paso natural.

```bash
docker compose run --rm blender pytest tests/test_energyplus.py   # sin EnergyPlus: IDF y EPW
```

### Acústica (CTE DB-HR)

`blender/physics/acoustics.py`, `acoustic_study` (MCP) y *estudio acústico* / *ruido exterior de
68 dBA* / *acoustic study* (con `interpret`: `other.study: acoustic`; el ruido es una orden `set_site`). Una casa es **una sola
unidad de uso**: el DB-HR le pide la tabiquería y las fachadas; los forjados y medianerías solo
tienen límites entre viviendas distintas (se dan como información).

* **Aislamiento a ruido aéreo de cada elemento, R_A**: la **ley de masa** del DB-HR (Anejo A,
  ec. A.15 `16,6·lg m + 5` si m ≥ 150 kg/m², A.16 `36,5·lg m − 38,5` si no) con la masa de
  todas las capas; si una capa aislante o de aire separa dos hojas, es un sistema
  masa-muelle-masa: `f0 = 160·√(s'·(1/m1 + 1/m2))` y la mejora (o pérdida) **ΔR** de los
  trasdosados de **UNE-EN ISO 12354-1, anexo D** (tabla D.1). `s'` = 111/d (d en mm) para lana
  mineral, fibra de madera o aire; EPS 30, XPS 100, PUR 60 MN/m³ (valores típicos pegados).
  Por eso un SATE de EPS bajo un revoco fino pierde algún dB y un trasdosado de lana mineral
  gana. Por debajo de ~50 kg/m² la ley de masa se queda corta: se marca *ligero*.
* **Fachada y cubierta de cada habitación protegida** (dormitorios y estancias; no cocinas,
  baños, pasillos): el uso viene de `room.kind`, con el nombre como respaldo solo si falta.
  Se conserva la clasificación del estudio: `dining`, `office` y el uso genérico `other`
  son estancias protegidas; `kitchen`, `bathroom`, `hall`, `garage`, `storage` y `porch` no.
  `D2m,nT,Atr = R_A,tr + 10·lg(V / (6·T0·S))` (ec. 3.17 del DB-HR, sin
  transmisiones indirectas ni forma de fachada), con el R_A,tr de muro (R_A − 4), ventanas
  (sencillo 24, doble 28, bajo emisivo 29, triple 31 dBA) y puertas (20) combinado por áreas.
  Límite de la **tabla 2.1** según el ruido exterior `Ld` del emplazamiento (`set_site ld`; sin
  dato, 60 dBA como dice el DB-HR): 30/32/37/42/47 dBA en dormitorios, 30/30/32/37/42 en estancias.
* **Tabiquería**: R_A ≥ 33 dBA (DB-HR 2.1.1 a.i).
* **Tiempo de reverberación** de cada habitación vacía (Sabine, ec. 3.25): `T = 0,16·V/A` con
  los coeficientes de absorción medios del acabado interior de suelo, techo, paredes, ventanas
  y puertas. El DB-HR no lo limita en viviendas (solo aulas 0,7 s y comedores 0,9 s, que se
  muestran como referencia); una habitación vacía de acabados duros da ~2 s, amueblada ~0,5 s.
* **Impacto** de forjados macizos: `L_n,w = 164 − 35·lg m` (ec. A.26), información.

**Limitaciones**: sin transmisiones indirectas (flancos) ni ensayos; aproximaciones de C y Ctr;
coeficientes de absorción típicos; habitaciones vacías.

Comprobado a mano (`tests/test_acoustics.py`): 200 kg/m² → 43,20 dBA, 100 kg/m² → 34,50; 24 cm
de ladrillo macizo enlucido (555,3 kg/m²) → **50,56 dBA**; 15 cm de hormigón + 5 cm de lana
mineral + PYL: f0 = **68,9 Hz**, ΔR = +11,07 → **R_A = 58,93 dBA**; la fachada y el T de la casa
caja, término a término.

```bash
docker compose run --rm blender pytest tests/test_acoustics.py
```

### Luz natural

`blender/physics/daylight.py`, `daylight_study` (MCP) y *¿cuánta luz natural tiene?* / *luz
natural* / *daylight study* (con `interpret`: `other.study: daylight`; una fila por habitación). El CTE no exige luz natural en
viviendas, así que la referencia son las recomendaciones habituales.

* **Factor de luz diurna medio** de cada habitación con cielo cubierto (BRE 209 "Site layout
  planning for daylight and sunlight", 2011, y BS 8206-2:2008):
  `DF = T·A_w·θ / (A·(1 − R²))` (%), con `A_w` el área de vidrio de sus ventanas (sin marco),
  `T` la transmisión luminosa del vidrio (UNE-EN 410, valores típicos: sencillo 0,90, doble
  0,81, bajo emisivo 0,78, triple 0,70) × 0,91 (difusa) × 0,92 (suciedad), `θ` el ángulo de
  cielo visible desde el centro de la ventana (90° menos las obstrucciones del emplazamiento:
  nuevo `site.obstruction`, *edificios enfrente a 20 grados*), `A` el área de todas sus
  superficies y `R` su reflectancia media según el acabado interior (yeso pintado claro 0,7,
  baldosa 0,4, madera 0,3–0,4, vidrio 0,1…).
* **Mínimos** de BS 8206-2: cocinas 2 %, estancias 1,5 %, dormitorios 1 % (baños, pasillos,
  trasteros, garajes y porches: ninguno). El uso viene de `room.kind`, con el nombre como
  respaldo solo si falta; se conserva el mínimo de estancia para `dining`, `office` y el
  uso genérico `other` (no tener muebles automáticos no exime de estos estudios).
  UNE-EN 17037 (que sustituyó a
  BS 8206-2) pide una iluminancia en una parte de la habitación y de las horas de luz que
  depende del clima del lugar; el factor medio es su primera aproximación habitual. La
  iluminancia media con 10 000 lx fuera se da como orientación.

**Limitaciones**: un valor por habitación (sin distribución, uniformidad ni línea de no-cielo),
cielo cubierto, sin la sombra del alero ni del grosor del muro, sin simulación (un render de
Cycles de iluminancia queda para más adelante).

Comprobado a mano (`tests/test_daylight.py`): la casa caja (80 m², dos ventanas de 1,4 × 1,2 m
con doble bajo emisivo): T = 0,653, A_w = 2,52 m², A = 260,8 m², R = 0,597 → **DF = 0,88 %**
(< 1,5 %: le faltan ventanas); con obstrucciones a 45° el DF se reduce a la mitad.

```bash
docker compose run --rm blender pytest tests/test_daylight.py
```

### Condensaciones

`blender/physics/condensation.py`, `condensation_study` (MCP) y *¿tiene riesgo de
condensaciones?* / *condensation risk* (con `interpret`: `other.study: condensation`). Según el **DA DB-HE/2** del CTE: dentro 20 °C y 55 % (vivienda, higrometría 3);
fuera la media mensual de temperatura y humedad del clima de referencia de la zona.

* **Superficiales**: `f_Rsi = 1 − 0,25·U` (ec. 9) de fachadas, cubierta y solera frente al
  `f_Rsi,min` de la tabla 1 (0,42 / 0,50 / 0,52 / 0,56 / 0,61 / 0,64 en α / A / B / C / D / E).
  Los puentes térmicos necesitan un cálculo 2D (UNE-EN ISO 10211): no están.
* **Intersticiales** (método de Glaser, 4.2, y balance mensual de **UNE-EN ISO 13788**): la
  temperatura cae con la resistencia de cada capa (ec. 14-16) y la presión de vapor con su
  espesor de aire equivalente `Sd = e·μ` (ec. 17-18); donde la recta superaría la presión de
  saturación, el agua condensa en esa interfaz, el perfil pasa a ser la línea más baja bajo las
  presiones de saturación y la tasa es `g = δ0·(pendiente que entra − la que sale)`, δ0 =
  2·10⁻¹⁰ kg/(m·s·Pa). Mes a mes el agua se acumula y se seca (una interfaz mojada se queda a
  saturación); dos años desde octubre, se informa el segundo. No se comprueban las soleras (el
  DA lo dice). **Criterio**: sin agua, o con agua que se seca en el año y no junto a un aislante
  (el DA no la admite en los aislantes).
* **Barrera de vapor**: `set_vapour_barrier` (*pon barrera de vapor en la cubierta*) mete una
  lámina de polietileno de 1 mm por dentro del aislante. Las cubiertas por defecto (lana mineral
  bajo un tablero) y el trasdosado del `cottage` condensan sin ella: el estudio lo dice y la
  frase lo arregla. *usa los materiales del estilo modern* aplica las capas de un estilo.

**Limitaciones**: régimen estacionario mes a mes, sin capilaridad ni humedad inicial de obra,
sin puentes térmicos, sin lluvia ni radiación; propiedades genéricas (μ de cada material).

Comprobado a mano (`tests/test_condensation.py`): 15 cm de hormigón + 8 cm de lana mineral +
PYL en E1 (2,9 °C en enero): la interfaz hormigón | lana está a **3,753 °C**, p_sat **798,8 Pa**,
muy por debajo de la recta de vapor: condensa allí `δ0·((p_i − 798,8)/0,14 − (798,8 − p_e)/12)`
cada segundo (más de 1 kg/m² en el invierno); con barrera de vapor, < 5 g/m². Un SATE no
condensa en ninguna zona.

```bash
docker compose run --rm blender pytest tests/test_condensation.py
```

---

## Servicio Celaut (MCP + web)

El repositorio es también un servicio Celaut: un microVM con Blender 5.1 y las dos interfaces,
cada una en su slot. No hay modelo de IA ni red.

```text
agente  ── nodo tunnel ──▶ slot :8765 (http / mcp)     mcp/server.py --http   las herramientas de la casa
                                                        service/app/          órdenes, intérprete, render
                                                        blender --background  render, vídeo, exportaciones
persona ── nodo tunnel ──▶ slot :8080 (http / web)     web/gateway.py        la página, /novnc/, /out/
                                                        service/editor/       Xvnc + websockify (127.0.0.1:6080)
                                                                              + Blender GUI, enlace en vivo 127.0.0.1:9876
```

* `service/start.sh` (el `init.entry_path`) arranca todo como un usuario sin privilegios: el
  editor y la web en segundo plano y el servidor MCP como proceso principal. El MCP sigue al
  editor (`EDITOR_ADDR=127.0.0.1:9876`): lo que hace un agente se ve en la web de la misma
  instancia, y lo que una persona cambia ahí lo toma el agente. Los archivos van a `/work/out`
  y la web los lista. Con la variable `WEB_EDITOR=0` arranca solo el MCP. Una sesión MCP a la
  vez (`MCP_SESSION_TIMEOUT`, 600 s); la caja de órdenes de la web habla con el MCP con un
  `HUMAN_TOKEN` aleatorio que `start.sh` crea en cada arranque.
* `service.json`: dos slots, `8765` (`http` + `mcp`) y `8080` (`http` + `web`/`novnc`: la
  página, los archivos de noVNC y su WebSocket por el mismo puerto), `linux/amd64`, 8 CPU,
  **4 GiB** (antes 3: medido en `docker run --cpus 8 --memory 4g`, el editor, la web y el MCP
  en reposo ocupan 0,9 GiB y el pico con el editor abierto y un render `high` es 2,97 GiB),
  4 GiB de disco. La web no tiene contraseña (decidido): el acceso es llegar al slot, por el
  túnel del nodo (con el token de la instancia) o por su puerto.
* `Dockerfile`: Blender 5.1.2 oficial comprobado por sha256 (sin los kernels de GPU), las
  bibliotecas X11/GL y los programas del editor (TigerVNC, noVNC + websockify, Mesa llvmpipe,
  xdotool) y Home Builder 5.2.4 (sha256 fijado); sin paquetes de pip (todo es biblioteca
  estándar). Un render de 1 muestra en la construcción comprueba las bibliotecas y otra orden,
  que Home Builder se instala y se activa. Imagen: 1 910 MB (1 909 793 073 B; antes 1 865 MB:
  +44,5 MB, +2,4 %, por Home Builder; 1 600 MB antes del editor). Blender no publica binarios Linux arm64, así que no hay variante arm64.

```bash
nodo pack .                          # en un nodo x86_64 con KVM
nodo execute <service_id>            # los slots salen en Instance.uri_slot
nodo tunnel …                        # un puerto local hacia el slot 8765 (MCP) y otro hacia el 8080 (web)
```

Sin nodo, la misma imagen: `docker compose run --rm -p 127.0.0.1:8765:8765 -p
127.0.0.1:8080:8080 celaut`.

**La web por un `nodo tunnel`.** El túnel es un tubo de bytes (WebSocket incluido), pero cada
conexión TCP que acepta es un flujo `ServiceTunnel` nuevo, que el nodo abre (handshake,
comprobación, cobro de `pricing.TUNNEL_OPEN_MU`) antes del primer byte. noVNC son ~115 archivos:
cuando la pasarela los pedía uno a uno a websockify con `Connection: close`, el navegador abría
una conexión (un flujo) por archivo. Ahora la pasarela los sirve del paquete con conexiones que
se mantienen y caché, y solo el WebSocket del VNC es una conexión larga. Medido en el nodo del
Alienware (nodo dev 66721709, `nodo tunnel` local): el WebSocket de noVNC pasa por el túnel
(`101` y el saludo `RFB 003.008` en 0,34 s); abrir una conexión cuesta ~0,54 s, así que los 116
archivos de noVNC tardan 62 s con una conexión cada uno y 5,6 s por una conexión mantenida; la
página, con Blender del microVM conectado, carga en 3,6 s y una frase de la caja de órdenes se ve
reconstruida en 1,5 s.

**Tests** (sin Blender: un renderizador falso escribe los archivos; solo pytest y jsonschema):

```bash
python3 -m venv .venv && .venv/bin/pip install -r service/requirements-dev.txt
.venv/bin/python -m pytest -q service/tests tests mcp/tests web/tests
```
