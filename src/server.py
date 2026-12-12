"""
carro-inventor-mcp — servidor MCP para manejar Autodesk Inventor 2027 desde Claude.

Todo entra en MILIMETROS y GRADOS. La conversion a cm/radianes es interna.
Requisitos: Windows + Inventor abierto + python 3.10+ + mcp[cli] + pywin32.
"""
from __future__ import annotations

import json
import os
import traceback
from typing import Any, Optional

try:
    from mcp.server.fastmcp import FastMCP
except ModuleNotFoundError as _exc:  # mcp 2.x renombro FastMCP -> MCPServer
    raise SystemExit(
        "Este servidor necesita mcp 1.x (FastMCP) y tenes mcp 2.x instalado.\n"
        "Arreglo:\n"
        "  %LOCALAPPDATA%\\carro-inventor-mcp\\.venv\\Scripts\\python.exe "
        "-m pip install \"mcp[cli]<2\""
    ) from _exc

import inv_com as ic
from inv_com import (AXIS_INDEX, DIRECTION, OPERATION, com, cm2mm, deg, mm)

mcp = FastMCP("carro-inventor")

MAX_CHARS = 40000


def ok(**kw) -> str:
    return json.dumps({"ok": True, **kw}, ensure_ascii=False, default=str)[:MAX_CHARS]


def fail(exc: BaseException) -> str:
    return json.dumps({
        "ok": False,
        "error": "%s: %s" % (type(exc).__name__, exc),
        "trace": traceback.format_exc(limit=4).splitlines()[-6:],
    }, ensure_ascii=False)


def guard(fn):
    """Ejecuta fn() en el hilo COM y serializa el resultado o el error."""
    try:
        return fn()
    except BaseException as exc:  # noqa: BLE001
        return fail(exc)


# ==========================================================================
# 1. Conexion y documentos
# ==========================================================================
@mcp.tool()
def inv_status(launch: bool = False) -> str:
    """Verifica la conexion con Inventor y lista los documentos abiertos.

    launch: si True y Inventor no esta corriendo, lo abre.
    """
    def work():
        a = ic.app(launch=launch)
        docs = []
        for i in range(1, a.Documents.Count + 1):
            d = a.Documents.Item(i)
            docs.append({"name": d.DisplayName, "type": int(d.DocumentType),
                         "path": d.FullFileName or None,
                         "dirty": bool(d.Dirty)})
        active = a.ActiveDocument
        return ok(version=str(a.SoftwareVersion.DisplayVersion),
                  documents=docs,
                  active=active.DisplayName if active else None)
    return guard(lambda: com(work))


@mcp.tool()
def inv_new_part(name: str = "") -> str:
    """Crea una pieza nueva (.ipt) con la plantilla por defecto y la activa."""
    def work():
        a = ic.app()
        tpl = a.FileManager.GetTemplateFile(ic.kPartDocumentObject)
        d = a.Documents.Add(ic.kPartDocumentObject, tpl, True)
        if name:
            d.DisplayName = name
        return ok(document=d.DisplayName)
    return guard(lambda: com(work))


@mcp.tool()
def inv_open(path: str) -> str:
    """Abre un documento existente por ruta absoluta y lo activa."""
    def work():
        a = ic.app()
        d = a.Documents.Open(path, True)
        return ok(document=d.DisplayName, path=d.FullFileName)
    return guard(lambda: com(work))


@mcp.tool()
def inv_save(path: str = "") -> str:
    """Guarda el documento activo. Con path hace SaveAs (ruta absoluta .ipt).

    Ojo: SaveAs falla con E_INVALIDARG si el archivo ya esta abierto con ese
    nombre; en ese caso llama sin path.
    """
    def work():
        d = ic.doc(None)
        if path:
            d.SaveAs(ic.ensure_saved_dir(path), False)
        else:
            d.Save()
        return ok(path=d.FullFileName)
    return guard(lambda: com(work))


@mcp.tool()
def inv_export(path: str) -> str:
    """Exporta una COPIA del documento activo. La extension decide el formato:
    .stl, .step/.stp, .igs, .sat, .obj, .dwg, .pdf.
    """
    def work():
        d = ic.doc(None)
        a = ic.app()
        target = ic.ensure_saved_dir(path)
        prev = a.SilentOperation
        a.SilentOperation = True
        try:
            d.SaveAs(target, True)   # True = Save Copy As
        finally:
            a.SilentOperation = prev
        return ok(exported=target,
                  exists=os.path.exists(target),
                  size_bytes=os.path.getsize(target) if os.path.exists(target) else 0)
    return guard(lambda: com(work))


@mcp.tool()
def inv_screenshot(path: str, width: int = 1200, height: int = 900,
                   isometric: bool = True, fit: bool = True) -> str:
    """Captura la vista activa a PNG para poder revisar el modelo visualmente."""
    def work():
        a = ic.app()
        view = a.ActiveView
        if isometric:
            try:
                a.CommandManager.ControlDefinitions.Item(
                    "AppIsometricViewCmd").Execute()
            except Exception:
                pass
        if fit:
            try:
                view.Fit()
            except Exception:
                pass
        target = ic.ensure_saved_dir(path)
        view.Camera.SaveAsBitmap(target, int(width), int(height))
        return ok(image=target, exists=os.path.exists(target))
    return guard(lambda: com(work))


# ==========================================================================
# 2. Parametros (el corazon del modelado parametrico)
# ==========================================================================
@mcp.tool()
def inv_parameters(only_user: bool = False) -> str:
    """Lista los parametros de la pieza activa con nombre, expresion y valor."""
    def work():
        c = ic.comp()
        src = c.Parameters.UserParameters if only_user else c.Parameters
        out = []
        for i in range(1, src.Count + 1):
            p = src.Item(i)
            try:
                out.append({"name": p.Name, "expression": p.Expression,
                            "raw_value": round(float(p.Value), 6),
                            "units": str(p.Units),
                            "comment": getattr(p, "Comment", "")})
            except Exception:
                continue
        return ok(count=len(out), parameters=out)
    return guard(lambda: com(work))


@mcp.tool()
def inv_set_parameter(name: str, expression: str, update: bool = True) -> str:
    """Cambia la expresion de un parametro, p.ej. name='d0', expression='25 mm'.

    Acepta expresiones con otros parametros: 'diametro/2 + 3 mm'.
    """
    def work():
        c = ic.comp()
        p = c.Parameters.Item(name)
        p.Expression = expression
        if update:
            ic.doc().Update()
        return ok(name=p.Name, expression=p.Expression, value_cm=float(p.Value))
    return guard(lambda: com(work))


@mcp.tool()
def inv_add_parameter(name: str, expression: str, units: str = "mm",
                      comment: str = "") -> str:
    """Crea un parametro de usuario nuevo.

    units: 'mm', 'deg', 'ul' (adimensional), 'kg', etc.
    Ej: inv_add_parameter('n_lobulos', '10', units='ul')
    """
    def work():
        c = ic.comp()
        p = c.Parameters.UserParameters.AddByExpression(name, expression, units)
        if comment:
            p.Comment = comment
        return ok(name=p.Name, expression=p.Expression)
    return guard(lambda: com(work))


# ==========================================================================
# 3. Sketches
# ==========================================================================
@mcp.tool()
def inv_sketch(plane: str = "XY", offset_mm: float = 0.0,
               geometry: str = "[]", name: str = "") -> str:
    """Crea un sketch en un plano de origen y le mete geometria de una sola vez.

    plane: 'XY' | 'XZ' | 'YZ'  (ojo: en XZ el eje X del sketch es -X del mundo)
    offset_mm: si != 0 crea un plano de trabajo desplazado sobre la normal.
    geometry: JSON (lista) con objetos. Tipos soportados:
      {"type":"rect","cx":0,"cy":0,"w":50,"h":30}          rect centrado
      {"type":"rect","x1":0,"y1":0,"x2":50,"y2":30}        rect por esquinas
      {"type":"circle","cx":0,"cy":0,"d":20}               diametro en mm
      {"type":"polyline","points":[[0,0],[10,0],[10,5]],"closed":true}
      {"type":"spline","points":[[..],[..]],"closed":false}
      {"type":"point","x":12,"y":0}    (para taladros: SOLO puntos en ese sketch)
      {"type":"arc","cx":0,"cy":0,"r":10,"start_deg":0,"end_deg":90}
    """
    def work():
        c = ic.comp()
        tg = ic.app().TransientGeometry
        wp = ic.work_plane(plane, offset_mm)
        sk = c.Sketches.Add(wp)
        if name:
            sk.Name = name
        items = json.loads(geometry) if isinstance(geometry, str) else geometry
        created = {"lines": 0, "circles": 0, "arcs": 0, "splines": 0, "points": 0}

        def P(x, y):
            return tg.CreatePoint2d(mm(x), mm(y))

        for g in items:
            t = str(g.get("type", "")).lower()
            if t == "rect":
                if "w" in g:
                    cx, cy = float(g.get("cx", 0)), float(g.get("cy", 0))
                    w, h = float(g["w"]) / 2, float(g["h"]) / 2
                    p1, p2 = P(cx - w, cy - h), P(cx + w, cy + h)
                else:
                    p1, p2 = P(g["x1"], g["y1"]), P(g["x2"], g["y2"])
                sk.SketchLines.AddAsTwoPointRectangle(p1, p2)
                created["lines"] += 4
            elif t == "circle":
                r = float(g["d"]) / 2 if "d" in g else float(g["r"])
                sk.SketchCircles.AddByCenterRadius(
                    P(g.get("cx", 0), g.get("cy", 0)), mm(r))
                created["circles"] += 1
            elif t == "arc":
                sk.SketchArcs.AddByCenterStartSweepAngle(
                    P(g.get("cx", 0), g.get("cy", 0)), mm(g["r"]),
                    deg(g.get("start_deg", 0)),
                    deg(float(g.get("end_deg", 90)) - float(g.get("start_deg", 0))))
                created["arcs"] += 1
            elif t == "polyline":
                pts = g["points"]
                if g.get("closed", True) and pts[0] != pts[-1]:
                    pts = list(pts) + [pts[0]]
                for a, b in zip(pts, pts[1:]):
                    sk.SketchLines.AddByTwoPoints(P(a[0], a[1]), P(b[0], b[1]))
                    created["lines"] += 1
            elif t == "spline":
                pts = g["points"]
                if g.get("closed", False) and pts[0] != pts[-1]:
                    pts = list(pts) + [pts[0]]
                col = ic.transients().CreateObjectCollection()
                for p in pts:
                    col.Add(P(p[0], p[1]))
                sk.SketchSplines.Add(col)
                created["splines"] += 1
            elif t == "point":
                sk.SketchPoints.Add(P(g["x"], g["y"]), False)
                created["points"] += 1
            else:
                raise ValueError("Tipo de geometria desconocido: %r" % t)

        return ok(sketch=sk.Name, plane=plane, offset_mm=offset_mm,
                  created=created, note="usa este nombre en inv_extrude/inv_revolve")
    return guard(lambda: com(work))


@mcp.tool()
def inv_list_sketches() -> str:
    """Lista los sketches de la pieza activa."""
    def work():
        c = ic.comp()
        out = [{"name": c.Sketches.Item(i).Name}
               for i in range(1, c.Sketches.Count + 1)]
        return ok(count=len(out), sketches=out)
    return guard(lambda: com(work))


# ==========================================================================
# 4. Features
# ==========================================================================
@mcp.tool()
def inv_extrude(sketch: str, distance_mm: float, operation: str = "join",
                direction: str = "positive", name: str = "",
                taper_deg: float = 0.0) -> str:
    """Extruye el perfil cerrado de un sketch.

    operation: join | cut | intersect | newbody
    direction: positive | negative | symmetric
    Consejo: extruye SIEMPRE en positive; los cuerpos negativos hacen que los
    taladros 'through all' no corten nada.
    """
    def work():
        c = ic.comp()
        sk = ic.find_sketch(sketch)
        prof = sk.Profiles.AddForSolid()
        ef = c.Features.ExtrudeFeatures
        d = ef.CreateExtrudeDefinition(prof, OPERATION[operation.lower()])
        d.SetDistanceExtent(mm(distance_mm), DIRECTION[direction.lower()])
        if abs(float(taper_deg)) > 1e-9:
            try:
                d.TaperAngle = deg(taper_deg)
            except Exception:
                pass
        feat = ef.Add(d)
        if name:
            feat.Name = name
        return ok(feature=feat.Name,
                  volume_mm3=round(c.MassProperties.Volume * 1000.0, 3))
    return guard(lambda: com(work))


@mcp.tool()
def inv_revolve(sketch: str, axis: str = "X", angle_deg: float = 360.0,
                operation: str = "join", name: str = "") -> str:
    """Revoluciona el perfil de un sketch alrededor de un eje de origen (X|Y|Z).

    Usa el WorkAxis del origen: no hace falta linea de construccion en el sketch.
    """
    def work():
        c = ic.comp()
        sk = ic.find_sketch(sketch)
        prof = sk.Profiles.AddForSolid()
        ax = c.WorkAxes.Item(AXIS_INDEX[axis.upper()])
        rf = c.Features.RevolveFeatures
        op = OPERATION[operation.lower()]
        if abs(float(angle_deg) - 360.0) < 1e-6:
            feat = rf.AddFull(prof, ax, op)
        else:
            feat = rf.AddByAngle(prof, ax, deg(angle_deg),
                                 DIRECTION["positive"], op)
        if name:
            feat.Name = name
        return ok(feature=feat.Name,
                  volume_mm3=round(c.MassProperties.Volume * 1000.0, 3))
    return guard(lambda: com(work))


@mcp.tool()
def inv_list_edges(body_index: int = 1) -> str:
    """Lista las aristas del cuerpo con indice y punto medio en mm.

    IMPORTANTE: los indices se renumeran despues de CADA feature. Listar,
    elegir y aplicar en la misma tanda; nunca reutilizar indices viejos.
    """
    def work():
        b = ic.solid_body(body_index)
        edges = ic.edge_info(b)
        return ok(count=len(edges), edges=edges)
    return guard(lambda: com(work))


@mcp.tool()
def inv_fillet(radius_mm: float, which: str = "all",
               indices: str = "", name: str = "") -> str:
    """Redondeo. which: all | circular | linear. indices: '3,7,12' (prioritario).

    Mete TODAS las aristas en una sola llamada: cada fillet mueve a sus vecinas.
    """
    def work():
        c = ic.comp()
        b = ic.solid_body()
        idx = [int(x) for x in indices.replace(" ", "").split(",") if x] or None
        ec = ic.select_edges(b, which, idx)
        ff = c.Features.FilletFeatures
        fd = ff.CreateFilletDefinition()
        # 2027: la firma es (EdgeCollection, Radius). Un tercer argumento
        # (el viejo 'Tangency') hace TypeError.
        fd.AddConstantRadiusEdgeSet(ec, mm(radius_mm))
        feat = ff.Add(fd)
        if name:
            feat.Name = name
        return ok(feature=feat.Name, edges=ec.Count)
    return guard(lambda: com(work))


@mcp.tool()
def inv_chamfer(distance_mm: float, which: str = "all",
                indices: str = "", name: str = "") -> str:
    """Chaflan por distancia. En 2026+ CreateChamferDefinition ya no existe:
    esta tool usa AddUsingDistance con una EdgeCollection."""
    def work():
        c = ic.comp()
        b = ic.solid_body()
        idx = [int(x) for x in indices.replace(" ", "").split(",") if x] or None
        ec = ic.select_edges(b, which, idx)
        feat = c.Features.ChamferFeatures.AddUsingDistance(ec, mm(distance_mm))
        if name:
            feat.Name = name
        return ok(feature=feat.Name, edges=ec.Count)
    return guard(lambda: com(work))


@mcp.tool()
def inv_hole(sketch: str, diameter_mm: float, depth_mm: float = 0.0,
             through_all: bool = True, direction: str = "positive",
             auto_flip: bool = True, name: str = "") -> str:
    """Taladra en los puntos de un sketch. Ese sketch debe tener SOLO puntos.

    depth_mm solo se usa si through_all=False.
    La direccion de taladrado NO es predecible desde la normal del sketch
    (medido: un sketch en XY con material en +Z necesita direction='negative').
    Con auto_flip=True, si no se removio material la feature se borra y se
    reintenta con la direccion contraria, recreando el sketch si hizo falta:
    borrar una HoleFeature tambien borra el sketch que consumio.
    """
    def work():
        c = ic.comp()
        sk = ic.find_sketch(sketch)
        if sk.SketchPoints.Count == 0:
            raise RuntimeError("El sketch '%s' no tiene SketchPoints." % sketch)

        sk_name = sk.Name
        plane_ent = sk.PlanarEntity                       # sobrevive al Delete
        pts_cm = [(sk.SketchPoints.Item(i).Geometry.X,
                   sk.SketchPoints.Item(i).Geometry.Y)
                  for i in range(1, sk.SketchPoints.Count + 1)]
        hf = c.Features.HoleFeatures

        def drill(sk_obj, dir_key):
            col = ic.transients().CreateObjectCollection()
            for i in range(1, sk_obj.SketchPoints.Count + 1):
                col.Add(sk_obj.SketchPoints.Item(i))
            pl = hf.CreateSketchPlacementDefinition(col)
            if through_all:
                return hf.AddDrilledByThroughAllExtent(
                    pl, mm(diameter_mm), DIRECTION[dir_key]), col.Count
            return hf.AddDrilledByDistanceExtent(
                pl, mm(diameter_mm), mm(depth_mm), DIRECTION[dir_key]), col.Count

        def restore_sketch():
            try:
                return c.Sketches.Item(sk_name)
            except Exception:
                pass
            tg = ic.app().TransientGeometry
            sk2 = c.Sketches.Add(plane_ent)
            sk2.Name = sk_name
            for (x, y) in pts_cm:
                sk2.SketchPoints.Add(tg.CreatePoint2d(x, y), False)
            return sk2

        used = direction.lower()
        v0 = c.MassProperties.Volume
        feat, n = drill(sk, used)
        v1 = c.MassProperties.Volume
        flipped = False

        if v1 >= v0 - 1e-9 and auto_flip:
            feat.Delete()
            other = "negative" if used == "positive" else "positive"
            feat, n = drill(restore_sketch(), other)
            v1 = c.MassProperties.Volume
            used, flipped = other, True

        if name:
            feat.Name = name
        removed = round((v0 - v1) * 1000.0, 3)
        return ok(feature=feat.Name, holes=n, direction_used=used,
                  flipped=flipped, volume_removed_mm3=removed,
                  warning=None if removed > 0 else
                  "No se removio material en ninguna direccion: revisa que los "
                  "puntos caigan dentro del cuerpo.")
    return guard(lambda: com(work))


@mcp.tool()
def inv_pattern_circular(feature: str, axis: str = "Z", count: int = 6,
                         angle_deg: float = 360.0, name: str = "") -> str:
    """Patron circular de una feature alrededor de un eje de origen (X|Y|Z).

    Util para pines de rodillo, agujeros de brida, lobulos, etc.
    """
    def work():
        c = ic.comp()
        f = ic.find_feature(feature)
        col = ic.transients().CreateObjectCollection()
        col.Add(f)
        ax = c.WorkAxes.Item(AXIS_INDEX[axis.upper()])
        cpf = c.Features.CircularPatternFeatures
        feat = cpf.Add(col, ax, True, str(int(count)),
                       "%s deg" % float(angle_deg), True)
        if name:
            feat.Name = name
        return ok(feature=feat.Name, count=int(count))
    return guard(lambda: com(work))


@mcp.tool()
def inv_list_features() -> str:
    """Lista el arbol de features de la pieza activa."""
    def work():
        c = ic.comp()
        out = []
        for i in range(1, c.Features.Count + 1):
            f = c.Features.Item(i)
            out.append({"index": i, "name": f.Name,
                        "type": type(f).__name__,
                        "suppressed": bool(getattr(f, "Suppressed", False))})
        return ok(count=len(out), features=out)
    return guard(lambda: com(work))


@mcp.tool()
def inv_delete_feature(name: str) -> str:
    """Borra una feature por nombre (para deshacer un paso concreto)."""
    def work():
        f = ic.find_feature(name)
        f.Delete()
        return ok(deleted=name)
    return guard(lambda: com(work))


@mcp.tool()
def inv_mass_properties(density_g_cm3: float = 0.0) -> str:
    """Volumen, masa, area y centro de masa de la pieza activa."""
    def work():
        c = ic.comp()
        if density_g_cm3 > 0:
            try:
                ic.doc().ComponentDefinition.Material.Density = density_g_cm3
            except Exception:
                pass
        mp = c.MassProperties
        com_pt = mp.CenterOfMass
        return ok(volume_mm3=round(mp.Volume * 1000.0, 3),
                  area_mm2=round(mp.Area * 100.0, 3),
                  mass_g=round(mp.Mass * 1000.0, 4),
                  center_of_mass_mm=[round(cm2mm(com_pt.X), 3),
                                     round(cm2mm(com_pt.Y), 3),
                                     round(cm2mm(com_pt.Z), 3)],
                  bodies=c.SurfaceBodies.Count)
    return guard(lambda: com(work))


@mcp.tool()
def inv_update() -> str:
    """Fuerza el recalculo del documento activo."""
    def work():
        ic.doc().Update()
        return ok(updated=True)
    return guard(lambda: com(work))


# ==========================================================================
# 5. Ensamblajes
# ==========================================================================
@mcp.tool()
def inv_new_assembly(name: str = "") -> str:
    """Crea un ensamble nuevo (.iam) con la plantilla por defecto y lo activa.

    Guardalo con inv_save antes de colocar componentes si vas a usar rutas
    relativas; Inventor guarda los enlaces respecto del .iam.
    Ojo: SaveAs falla con E_INVALIDARG si ya hay otro documento abierto con ese
    mismo nombre de archivo. Cerra el viejo o usa otro nombre.
    """
    def work():
        a = ic.app()
        tpl = a.FileManager.GetTemplateFile(ic.kAssemblyDocumentObject)
        d = a.Documents.Add(ic.kAssemblyDocumentObject, tpl, True)
        if name:
            d.DisplayName = name
        return ok(document=d.DisplayName, type="assembly")
    return guard(lambda: com(work))


@mcp.tool()
def inv_place(path: str, x_mm: float = 0.0, y_mm: float = 0.0, z_mm: float = 0.0,
              rx_deg: float = 0.0, ry_deg: float = 0.0, rz_deg: float = 0.0,
              grounded: bool = False, name: str = "",
              report_faces: bool = False) -> str:
    """Coloca una pieza (.ipt) o subensamble (.iam) en el ensamble activo.

    path: ruta ABSOLUTA al archivo. El documento activo debe ser un .iam.
    Rotaciones: se aplican en orden Z -> Y -> X y despues la traslacion.
    grounded: True para fijar el primer componente (base del ensamble).
    report_faces: devuelve la lista de caras (indice, tipo, centro, radio) para
    poder armar los selectores 'face:N' de inv_constrain_mate.
    """
    def work():
        a = ic.asm()
        target = os.path.abspath(path)
        if not os.path.exists(target):
            raise RuntimeError("No existe el archivo '%s'." % target)
        m = ic.matrix_from(x_mm, y_mm, z_mm, rx_deg, ry_deg, rz_deg)
        occ = a.Occurrences.Add(target, m)
        if name:
            occ.Name = name
        if grounded:
            occ.Grounded = True
        res = {"occurrence": occ.Name, "path": target,
               "grounded": bool(occ.Grounded),
               "occurrences": a.Occurrences.Count}
        if report_faces:
            try:
                d = occ.Definition
                if d.SurfaceBodies.Count:
                    fl = ic.face_info(d.SurfaceBodies.Item(1))
                    for f in fl:
                        f["selector"] = ("cyl:%d" % f["index"]
                                         if f["kind"] == "cylinder"
                                         else "face:%d" % f["index"])
                    res["faces"] = fl
            except Exception as exc:  # noqa: BLE001
                res["faces_error"] = str(exc)
        return ok(**res)
    return guard(lambda: com(work))


@mcp.tool()
def inv_constrain_mate(component1: str, entity1: str,
                       component2: str, entity2: str,
                       offset_mm: float = 0.0, solution: str = "mate",
                       name: str = "") -> str:
    """Restriccion de coincidencia/nivelacion entre dos ocurrencias.

    component1/2: nombre de la ocurrencia (el que devolvio inv_place).
    entity1/2: 'XY'|'XZ'|'YZ' plano de origen, 'X'|'Y'|'Z' eje de origen,
               'origin' punto de origen, 'face:N' cara PLANA, 'edge:N' arista,
               'cyl:N' eje de la cara cilindrica N, 'plane:<nombre>',
               'axis:<nombre>'.
    solution: 'mate'  -> normales enfrentadas (caras que se tocan)
              'flush' -> normales en el mismo sentido (caras alineadas)
    offset_mm: separacion entre las entidades.

    COAXIAL (eje dentro de agujero): AddMateConstraint rechaza caras curvas.
    Usa 'cyl:N' en ambos lados; la tool crea un work axis sobre el eje de esa
    cara en la pieza fuente y restringe eje contra eje.
    Los indices de cara se renumeran si editas la pieza fuente: listalos con
    inv_place(report_faces=True) y usalos en la misma tanda.
    """
    def work():
        a = ic.asm()
        o1 = ic.find_occurrence(component1)
        o2 = ic.find_occurrence(component2)
        e1 = ic.occ_entity(o1, entity1)
        e2 = ic.occ_entity(o2, entity2)
        sol = str(solution).strip().lower()
        if sol == "mate":
            cons = a.Constraints.AddMateConstraint(e1, e2, mm(offset_mm))
        elif sol == "flush":
            cons = a.Constraints.AddFlushConstraint(e1, e2, mm(offset_mm))
        else:
            raise RuntimeError("solution invalida '%s'. Usa 'mate' o 'flush'."
                               % solution)
        if name:
            cons.Name = name
        d = ic.doc(None)
        d.Update()
        return ok(constraint=cons.Name, solution=sol, offset_mm=offset_mm,
                  between=[o1.Name, o2.Name], entities=[entity1, entity2],
                  constraints=a.Constraints.Count,
                  health=int(getattr(cons, "HealthStatus", 0)))
    return guard(lambda: com(work))


# ==========================================================================
# 6. Escotilla de escape
# ==========================================================================
@mcp.tool()
def inv_execute(code: str) -> str:
    """Ejecuta Python arbitrario contra la API COM en el hilo de Inventor.

    Namespace persistente entre llamadas. Disponibles: app, doc, comp, tg
    (TransientGeometry), to (TransientObjects), mm(), deg(), ic (modulo),
    y NS (dict persistente). Devolve valores asignando a la variable `result`
    o con print(). Unidades: cm y radianes (usa mm()/deg() para convertir).
    """
    def work():
        import io
        import contextlib
        a = ic.app()
        g = ic.NS
        g.update({"app": a, "ic": ic, "mm": mm, "deg": deg, "cm2mm": cm2mm,
                  "tg": a.TransientGeometry, "to": a.TransientObjects,
                  "OPERATION": OPERATION, "DIRECTION": DIRECTION, "NS": ic.NS})
        try:
            g["doc"] = a.ActiveDocument
            g["comp"] = a.ActiveDocument.ComponentDefinition
        except Exception:
            pass
        buf = io.StringIO()
        g.pop("result", None)
        with contextlib.redirect_stdout(buf):
            exec(code, g)          # noqa: S102 - escotilla intencional
        return ok(stdout=buf.getvalue()[:MAX_CHARS],
                  result=repr(g.get("result"))[:MAX_CHARS] if "result" in g else None)
    return guard(lambda: com(work))


if __name__ == "__main__":
    mcp.run()
