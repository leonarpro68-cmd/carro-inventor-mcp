---
name: pieza-inventor
description: Modelar piezas y ensambles en Autodesk Inventor desde planos, láminas o tablas del usuario, verificando todas las medidas y entregando .ipt/.iam, STEP, ZIP para Inventor 2024 y renders PNG.
---

# Pieza en Inventor desde planos

Medidas siempre en mm. Respuestas breves y en español.

## 1. Reunir las fuentes (antes de modelar)

- Junta **todos** los planos, láminas, fotos acotadas y tablas que el usuario haya enviado en la conversación y en la carpeta del proyecto, no solo el último.
- Arma una tabla de medidas: `cota | valor | fuente (archivo/figura/tabla)`.
- Si dos fuentes dicen cosas distintas, o falta una cota, **avisa y pregunta**. No inventes ni "corrijas" el plano por tu cuenta. Si debes estimar algo para avanzar, márcalo como `Estimado` en la tabla.

## 2. Modelar

- Usa las herramientas de Inventor disponibles (p. ej. `inv_*`: `inv_new_part`, `inv_sketch`, `inv_extrude`, `inv_revolve`, `inv_hole`, `inv_add_parameter`, `inv_execute`); si no hay, entrega un script iLogic/VBA o pasos.
- Crea **parámetros de usuario** con nombre claro (`D_exterior`, `Longitud`, `D_eje`...) para las cotas principales y acota los bocetos con ellos.
- Fija ejes y origen y anótalos (p. ej. X = largo, Y = ancho, Z = altura, Z = 0 en el piso).
- **No muevas piezas** (tablero, patas, ruedas, ejes, etc.) de la posición del plano sin preguntar. Si algo no encaja o choca, avisa con la medida exacta del conflicto.
- En ensambles (`.iam`), usa restricciones con nombre (`ctrl_X`, `Sensor_Z`) y piezas auxiliares solo si hacen falta (márcalas "agregada para el ensamble").

## 3. Verificar (obligatorio antes de entregar)

1. Revisa **cada** medida del modelo contra **todas** las fuentes de la tabla del paso 1 (`inv_parameters`, `inv_mass_properties`, cajas envolventes).
2. Revisa que las posiciones coincidan con el plano.
3. En ensambles: Analizar interferencias = 0, sin restricciones ni operaciones en rojo.
4. Informa lo que no cuadró en vez de ocultarlo.

## 4. Exportar y entregar

En la carpeta de la pieza:

- `.ipt` / `.iam` originales (indica la versión de Inventor con la que se guardaron).
- `.stp` (STEP AP214) por pieza **y** del ensamble.
- `<Nombre>_Inventor2024.zip`: los STEP + `LEEME` + imágenes, porque los `.ipt` de versiones nuevas no abren en 2024 (el STEP no trae parámetros ni restricciones; dilo en el LEEME).
- Renders PNG: `iso`, `frente`, `lado`, `planta` y vistas de detalle de las zonas importantes (`<Nombre>_vista_iso.png`, etc.).

## 5. Versiones y registro

- Antes de cambiar, guarda la versión anterior en `OldVersions/` (`Pieza.0003.ipt`) o copia la carpeta como `_v1`, `_v2`.
- Mantén `MODIFICACIONES.md` en la carpeta con:
  1. Archivos y qué es cada uno.
  2. Medidas actuales con su origen (figura/tabla, o "Estimado").
  3. Cambios rápidos: qué parámetro o restricción tocar, sus límites y qué más afecta.
  4. Cambios que piden editar bocetos.
  5. Pasos para cada cambio (respaldo, cambiar, actualizar ensamble, interferencias, exportar, rehacer ZIP, actualizar documentos).
  6. Qué preguntar al cliente (medida exacta, tolerancias, modelos de componentes, ¿presentación o fabricación?).
  7. Registro de cambios: `Versión | Fecha | Pedido por | Cambio | Archivos | Interferencias`.

## 6. Mensaje final

Breve: qué se entregó (con rutas), tabla corta de medidas verificadas, y lista de lo estimado o pendiente de confirmar.
