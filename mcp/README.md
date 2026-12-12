# MCP

`server.py` es un servidor MCP mínimo con las herramientas de la casa. El README principal
lo explica en [Servidor MCP](../README.md#servidor-mcp): herramientas, cómo conectar un
cliente y el servicio `mcp` de `docker-compose.yml`.

Sigue el orden de §17: `MCP → Python → Blender`. El servidor es una capa fina: el transporte
(JSON-RPC 2.0 por stdio o Streamable HTTP, solo biblioteca estándar) y la comprobación de los
argumentos. Los cambios de la casa son los del chat (`service/app/architect.py`:
`Architect.change`, `load`, `revert` y las funciones `set_*` que también usan las frases), y
el render es el del chat (`service/app/render.py` → `build_house.py`).

```text
herramienta MCP (mcp/server.py, comprueba los argumentos con su inputSchema)
    ↓  Architect.change(...)      ← mismas reglas y límites que una frase del chat
House (blender.model)
    ↓  House.validate() + JSON    ← un cambio que no valida no se guarda
Renderer.render()                 ← blender --background … build_house.py (Cycles, CPU)
```

```bash
python3 mcp/server.py                        # stdio
python3 mcp/server.py --http 127.0.0.1:8765  # http://127.0.0.1:8765/mcp
docker compose run --rm blender pytest mcp   # tests (stdio, HTTP, sesiones, render real)
```

## `schemas/house_schema.json`

Un JSON Schema (draft 2020-12) del modelo de la casa: el mismo documento que lee y escribe
`blender/model/house.py`, y el que devuelven `get_house` y las demás herramientas en `house`.

```bash
pip install check-jsonschema
check-jsonschema --schemafile mcp/schemas/house_schema.json examples/*.json
```

## Pendiente

Las herramientas de §18 que van más allá de lo que hace el chat (`create_room`,
`move_room`, `create_wall`, `add_door`, `create_terrain`, …) necesitan antes esas operaciones
en el modelo o en el chat; se añaden aquí cuando existan, llamando al mismo código.
