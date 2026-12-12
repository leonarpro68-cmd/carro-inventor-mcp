# carro-inventor-mcp

Servidor MCP propio para manejar **Autodesk Inventor 2027** desde Claude.
Python + `pywin32` sobre la API COM de Inventor. Sin add-in, sin compilar nada.

## Inicio rápido

**Requisitos:** Windows 10/11 · Autodesk Inventor 2025, 2026 o 2027 · Python 3.10+ (el instalador lo busca o lo instala con winget) · Claude Desktop o Claude Code.

```powershell
git clone https://github.com/leonarpro68-cmd/carro-inventor-mcp.git
cd carro-inventor-mcp
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Registrar el MCP en la IA:

- **Claude Desktop:** Settings → Extensiones → "Instalar extensión sin empaquetar" → elegí la carpeta `carro-inventor-mcp`.
- **Claude Code:**
  ```powershell
  claude mcp add carro-inventor --scope user -- "$env:LOCALAPPDATA\carro-inventor-mcp\.venv\Scripts\python.exe" "$PWD\src\server.py"
  ```

Abrí Inventor, reiniciá Claude y pedile: `corre inv_status`.

## Instalación (una vez)

**Paso 1 — dependencias.** En PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

Busca (o instala con winget) un Python 3.10+ real, crea el venv en
`%LOCALAPPDATA%\carro-inventor-mcp\.venv` — fuera de OneDrive a propósito — e
instala `mcp[cli]<2` y `pywin32`.

**Paso 2 — registrar el servidor.** Este es el paso que importa:

> Claude Desktop → **Settings → Extensiones → "Instalar extensión sin empaquetar"**
> → seleccionar **esta carpeta** (`inventor-mcp`).

Lo hace el `manifest.json`, que declara el intérprete del venv y las 26 tools.

**Paso 3.** Cerrá Claude del todo (bandeja → Quit), abrí Inventor 2027, reabrí
Claude y pedile `corre inv_status`.

### Por qué NO alcanza con el config JSON

Esta versión de la app (Cowork, 1.52386.x) **ignora**
`%APPDATA%\Claude\claude_desktop_config.json` y `~\.claude.json`. Podés dejar la
entrada perfecta ahí y no pasa nada — ni siquiera genera un log de intento. El
único camino es la extensión. El paso 3 de `install.ps1` escribe el config de
todos modos, por si una versión futura vuelve a leerlo; es inofensivo.

El `manifest.json` necesita `"dxt_version": "0.2"` **exacto**. Con `"0.1"` el
instalador rechaza la carpeta con
`Invalid manifest: dxt_version: Invalid literal value, expected "0.2"`.

Una vez cargada, las tools llegan como
`mcp__remote-devices__Carro_Inventor__inv_*`.

### Al editar el código

La app **copia** la carpeta a
`%APPDATA%\Claude\Claude Extensions\local.unpacked.<autor>.carro-inventor\`.
Eso es lo que corre. Editar esta carpeta no cambia nada hasta que volvés a
hacer "Instalar extensión sin empaquetar" y reiniciás Claude.

## Cómo funciona

```
Claude  ──stdio──►  src/server.py  ──►  hilo COM único  ──►  Inventor.Application
                    (FastMCP)           (CoInitialize)        (dynamic dispatch)
```

- **Un solo hilo COM.** Todas las llamadas pasan por un worker con `CoInitialize`,
  así no hay líos de apartments cuando FastMCP usa el thread pool.
- **Nunca `gencache.EnsureDispatch`.** Genera un `gen_py` que rompe
  `GetActiveObject` con `KeyError: '_dispobj_'` hasta borrar
  `%LOCALAPPDATA%\Temp\gen_py`.
- **Unidades.** La API interna de Inventor es cm y radianes. Todas las tools
  hablan **mm y grados** y convierten adentro.

## Tools

| Tool | Para qué |
|---|---|
| `inv_status` | conectar, versión, documentos abiertos |
| `inv_new_part` / `inv_open` / `inv_save` | ciclo de vida del documento |
| `inv_export` | STL / STEP / IGES / SAT / OBJ / DWG / PDF por extensión |
| `inv_screenshot` | PNG de la vista, para revisar el modelo a ojo |
| `inv_parameters` / `inv_set_parameter` / `inv_add_parameter` | paramétrico |
| `inv_sketch` | crea un sketch entero de una: rect, círculo, arco, polilínea, spline, puntos |
| `inv_list_sketches` / `inv_list_features` / `inv_list_edges` | inspección |
| `inv_extrude` / `inv_revolve` | sólidos |
| `inv_fillet` / `inv_chamfer` / `inv_hole` | acabados y taladros |
| `inv_pattern_circular` | patrón circular (pines de rodillo, bridas, lóbulos) |
| `inv_mass_properties` | volumen, masa, área, centro de masa |
| `inv_delete_feature` / `inv_update` | corregir y recalcular |
| `inv_new_assembly` / `inv_place` / `inv_constrain_mate` | ensamblaje: .iam, colocar componentes, restringir |
| `inv_execute` | escotilla: Python crudo contra COM, namespace persistente |

### Ensamblaje — flujo mínimo

```
inv_new_assembly(name="reductor")
inv_save(path=r"C:\...\carro\reductor.iam")
inv_place(path=r"C:\...\housing.ipt", grounded=True)                 -> "housing:1"
inv_place(path=r"C:\...\disco.ipt", z_mm=12, report_faces=True)      -> "disco:1" + caras
inv_constrain_mate("disco:1", "face:2", "housing:1", "face:5")          # apoya cara contra cara
inv_constrain_mate("disco:1", "cyl:1", "housing:1", "cyl:4")           # coaxial (eje en agujero)
inv_constrain_mate("disco:1", "XY", "housing:1", "XY", offset_mm=12, solution="flush")
```

Selectores de entidad: `XY|XZ|YZ` (plano de origen), `X|Y|Z` (eje de origen),
`origin`, `face:N` (cara **plana**), `cyl:N` (eje de la cara cilíndrica N),
`edge:N`, `plane:<nombre>`, `axis:<nombre>`.
`mate` enfrenta normales, `flush` las alinea.

**Coaxialidad:** `AddMateConstraint` rechaza caras curvas con E_INVALIDARG.
Por eso existe `cyl:N`: crea (una vez, y lo reutiliza) un work axis
`_cyl_axis_N` sobre el eje de esa cara en la pieza fuente y restringe eje
contra eje. Sí, ensucia un poco el árbol de la pieza; es el precio.

### `inv_sketch` — formato de geometría

```json
[
  {"type":"rect","cx":0,"cy":0,"w":60,"h":40},
  {"type":"circle","cx":0,"cy":0,"d":20},
  {"type":"arc","cx":0,"cy":0,"r":10,"start_deg":0,"end_deg":90},
  {"type":"polyline","points":[[0,0],[10,0],[10,5]],"closed":true},
  {"type":"spline","points":[[0,0],[5,3],[10,0]],"closed":false},
  {"type":"point","x":12,"y":0}
]
```

Un sketch para taladros lleva **solo** `point`: cualquier otra entidad hace
fallar `AddDrilledByThroughAllExtent` con E_FAIL.

## Trampas conocidas de la API (2026/2027)

- Los índices de aristas y caras **se renumeran después de cada feature**.
  Listá con `inv_list_edges` y aplicá en la misma tanda; nunca reuses índices viejos.
- Cada fillet **mueve las aristas vecinas**: metelas todas en una sola llamada.
- Extrudí siempre en `positive`. Los cuerpos extruidos en negativo hacen que los
  taladros *through all* no corten nada, sin dar error.
- **Dirección de taladrado:** no se deduce de la normal del sketch. Medido en
  2027: un sketch en XY con el material en +Z necesita `direction="negative"`.
  `inv_hole` lo resuelve solo (`auto_flip`), pero tenelo presente si usás la API
  cruda por `inv_execute`.
- **Borrar una HoleFeature borra también el sketch que consumió.** Después de un
  `Delete()` ese sketch ya no existe y `Sketches.Item(nombre)` tira
  `E_INVALIDARG` — que parece un fallo de COM y es solo un nombre inexistente.
- `FilletDefinition.AddConstantRadiusEdgeSet(edges, radio)` toma **2**
  argumentos en 2027. Un tercero da `TypeError`.
- `Features.Item(nombre)` devuelve un `PartFeature` genérico sin `.Definition`
  por late binding. Para llegar a la definición usá la colección específica
  (`Features.HoleFeatures.Item(i)`).
- `Edge.GeometryType` medido en 2027: **5123 = línea, 5124 = círculo**.
- `TransientGeometry` por late binding **no** tiene `CreatePoint3d`/`CreateVector3d`:
  los constructores 3D son `CreatePoint` / `CreateVector` (los 2D sí llevan sufijo).
- `Matrix.Translation` **no es asignable** por late binding: usar `SetTranslation(vec)`.
- Toda entidad que entre en una restricción tiene que ser un **proxy** de la
  ocurrencia (`occ.CreateGeometryProxy(nativa)`), no la geometría del .ipt.
- `AddMateConstraint` con una cara cilíndrica → E_INVALIDARG. Coaxial = eje vs eje.
- `SaveAs` de un .iam falla con E_INVALIDARG si ya hay un documento abierto con
  ese nombre (mismo caso que el .ipt).
- En el plano **XZ el eje X del sketch es −X del mundo** (viene espejado).
- `SaveAs` tira E_INVALIDARG si el archivo ya está abierto con ese nombre:
  usá `inv_save` sin `path`.
- Si una tool queda colgada 300 s, casi siempre hay un **diálogo modal abierto
  en Inventor** esperando un clic.

## Si algo falla

| Síntoma | Qué hacer |
|---|---|
| `No encuentro Inventor corriendo` | abrí Inventor, o `inv_status(launch=true)` |
| `KeyError: '_dispobj_'` | borrá `%LOCALAPPDATA%\Temp\gen_py` |
| El server no aparece en Claude | ¿lo instalaste como extensión? el config JSON solo no alcanza |
| `ModuleNotFoundError: mcp.server.fastmcp` | entró mcp 2.x: `<venv>\Scripts\python.exe -m pip install "mcp[cli]<2"` |
| `Invalid manifest: dxt_version` | el manifest necesita `"0.2"` exacto |
| Todo falla con E_FAIL | probá el paso a mano en Inventor: suele ser geometría inválida |

Para diagnosticar de una: `powershell -ExecutionPolicy Bypass -File .\diagnose.ps1`
(versión de `mcp`, si el server arranca, dónde está el config, logs).

Logs de MCP en Windows: `%APPDATA%\Claude\logs\mcp-server-carro-inventor.log`.

## Licencia

MIT. Las notas de la API COM de Inventor 2026 vienen del trabajo de campo de
[NeonGlay/inventor-mcp](https://github.com/NeonGlay/inventor-mcp) (MIT).
