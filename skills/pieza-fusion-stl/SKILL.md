---
name: pieza-fusion-stl
description: Diseñar piezas imprimibles en 3D con un script Python de Fusion 360 que genera el modelo paramétrico, revisa interferencias y exporta .f3d, .step y STL por pieza orientados en cama, con vista de armado PNG.
---

# Pieza imprimible con script de Fusion

Medidas en mm. Respuestas breves y en español.

## 1. Medidas primero

- Junta **todas** las medidas, fotos acotadas y tablas que el usuario haya enviado (no solo la última) en una tabla `cota | valor | fuente`.
- Lo que falte o no cuadre: pregunta. Lo que estimes para avanzar: márcalo `CONFIRMAR` en el comentario del parámetro.
- No cambies la posición ni la medida de algo del plano sin preguntar.

## 2. Estructura del script (`<nombre>.py`)

Corre dentro de Fusion sobre un diseño **vacío**. Orden:

1. Cabecera: qué es, origen de las medidas, "Medidas en mm", ejes (p. ej. `Z = tubo, +Y = frente`).
2. `import adsk.core, adsk.fusion, math`; diseño paramétrico (`design.designType = ParametricDesignType`).
3. **Parámetros** al inicio, en un solo bloque, cada uno con comentario. Dos estilos válidos:
   - Constantes Python (`D_TUBO = 35.0  # diámetro exterior del tubo`).
   - Lista `PAR = [(nombre, expresión, comentario)]` cargada en `design.userParameters` para poder editarlos desde Fusion.
4. Holguras de impresión explícitas como parámetros: ajuste deslizante 0.2–0.3 mm, agujero pasante M5 = 5.5, alojamiento de tuerca = medida + 0.5 (profundidad + 0.4).
5. Helpers cortos: `newcomp(name)`, `prism`, `box`, `cyl`, `ext` (Fusion trabaja en cm: usar `MM = 0.1`).
6. **Un componente por pieza** imprimible, nombrado `1_Abrazadera_frontal`, `2_...`. Referencias no imprimibles como `REF_<cosa>` (ventilador, tubo, tela), con opacidad baja.
7. Montaje: ensamblar las piezas en su posición real (o varios modos, p. ej. `MODO_VISERA` / `MODO_ABANICO`).
8. Colores por pieza (apariencia copiada de un plástico de la biblioteca).
9. Reporte final con `print`: por pieza, cuerpos, volumen cm³ y caja envolvente en mm; e **interferencias** entre piezas (`design.analyzeInterference`), que deben ser 0 salvo las intencionales (explicar).

## 3. Diseño para imprimir

- Sin voladizos > 45° ni puentes largos en la orientación de impresión; chaflanes en vez de filetes en caras hacia abajo.
- Paredes ≥ 2 mm (≥ 3 en zonas de apriete). Piezas TPU con su propio cuerpo/archivo.
- Elige la orientación en cama de cada pieza pensando en resistencia (capas no paralelas al esfuerzo) y en apoyo plano.

## 4. Exportar

En la carpeta de la pieza:

- `<Nombre>.f3d` (diseño completo con parámetros).
- `<Nombre>.step` (todo el montaje).
- STL **por pieza**, numerados y con cantidad si se repite: `1_abrazadera_frontal.stl`, `3_Tapa_exterior_x7.stl`. Rotados para la cama (cara plana en Z = 0) y, si hace falta, una variante `_cama.stl`.
- Opcional `STL/` + `<Nombre>.zip` con solo los STL.
- `vista_armado.png` (iso del montaje con colores) y vistas extra si ayudan.
- Si el usuario necesita planos en Inventor: `<Nombre>_Inventor2024.zip` con STEP por pieza + LEEME.

Exportar con `design.exportManager` (`createSTLExportOptions` por cuerpo/componente, `createSTEPExportOptions`, `createFusionArchiveExportOptions`) y la imagen con `app.activeViewport.saveAsImageFile`.

## 5. Verificar y documentar

- Revisa cada medida contra **todas** las fuentes y el reporte del script (cajas envolventes, interferencias).
- `MODIFICACIONES.md`: archivos, pendientes por confirmar (`- [ ]`), tabla `Cambio | Parámetro | Piezas afectadas`, cuidados y registro de cambios con fecha.
- Mensaje final breve: qué se entregó, cantidades a imprimir por pieza, material sugerido (PLA/PETG/TPU) y lo pendiente de confirmar.
