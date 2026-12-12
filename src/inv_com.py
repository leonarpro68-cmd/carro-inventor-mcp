"""
Capa COM para Autodesk Inventor (2025-2027) via pywin32 dynamic dispatch.

Reglas duras de esta capa:
  * NUNCA usar win32com.client.gencache.EnsureDispatch -> rompe GetActiveObject
    con KeyError '_dispobj_' hasta borrar %LOCALAPPDATA%\\Temp\\gen_py.
  * Todo COM corre en UN solo hilo con CoInitialize (apartment estable).
  * La API interna de Inventor trabaja en CENTIMETROS y RADIANES.
    Esta capa expone milimetros y grados hacia afuera.
"""
from __future__ import annotations

import math
import os
import queue
import threading
from typing import Any, Callable, Optional

# --------------------------------------------------------------------------
# Enums verificados empiricamente en Inventor 2026 (validos en 2027)
# --------------------------------------------------------------------------
kPartDocumentObject = 12290          # ojo: NO 12289
kAssemblyDocumentObject = 12291
kDrawingDocumentObject = 12292

OPERATION = {
    "join": 20481,
    "cut": 20482,
    "intersect": 20483,
    "surface": 20484,
    "newbody": 20485,
}

DIRECTION = {
    "positive": 20993,
    "negative": 20994,
    "symmetric": 20995,
}

# WorkPlanes.Item(n) en una pieza nueva
PLANE_INDEX = {"YZ": 1, "XZ": 2, "XY": 3}
# WorkAxes.Item(n)
AXIS_INDEX = {"X": 1, "Y": 2, "Z": 3}

SURFACE_TYPE = {5890: "plane", 5891: "cylinder", 5892: "cone",
                5893: "cone", 5894: "sphere", 5895: "torus"}

# Edge.GeometryType observados en Inventor 2027 (2026-09, medidos, no de la doc)
CIRCULAR_EDGE_TYPES = {5124, 5125, 5701, 5702}   # circulo / arco
LINEAR_EDGE_TYPES = {5100, 5123}                 # segmento de linea

MM = 10.0  # cm = mm / MM


def mm(v: float) -> float:
    """milimetros -> centimetros (unidad interna de la API)."""
    return float(v) / MM


def cm2mm(v: float) -> float:
    return float(v) * MM


def deg(v: float) -> float:
    """grados -> radianes."""
    return math.radians(float(v))


# --------------------------------------------------------------------------
# Worker COM de hilo unico
# --------------------------------------------------------------------------
class _ComWorker:
    """Ejecuta todas las llamadas COM en un unico hilo con CoInitialize."""

    def __init__(self) -> None:
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._t = threading.Thread(target=self._loop, daemon=True,
                                   name="inventor-com")
        self._t.start()

    def _loop(self) -> None:
        init_error = None
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except BaseException as exc:  # noqa: BLE001
            init_error = RuntimeError(
                "No pude inicializar COM (%s). Este servidor solo corre en "
                "Windows con pywin32 instalado." % exc)
        while True:
            fn, box = self._q.get()
            try:
                if init_error is not None:
                    raise init_error
                box["result"] = fn()
            except BaseException as exc:  # noqa: BLE001 - se re-lanza al caller
                box["error"] = exc
            finally:
                box["event"].set()

    def call(self, fn: Callable[[], Any], timeout: float = 300.0) -> Any:
        if not self._t.is_alive():
            raise RuntimeError("El hilo COM murio; reinicia el servidor MCP.")
        box: dict = {"event": threading.Event()}
        self._q.put((fn, box))
        if not box["event"].wait(timeout):
            raise TimeoutError(
                "Inventor no respondio en %ss. Suele ser un dialogo modal "
                "abierto en Inventor: revisalo y cerralo." % timeout)
        if "error" in box:
            raise box["error"]
        return box["result"]


_worker = _ComWorker()


def com(fn: Callable[[], Any], timeout: float = 300.0) -> Any:
    return _worker.call(fn, timeout)


# --------------------------------------------------------------------------
# Conexion
# --------------------------------------------------------------------------
_app = None
# namespace persistente para la escotilla de escape execute()
NS: dict = {}


def app(launch: bool = False):
    """Devuelve la Application de Inventor. Solo llamar dentro del worker."""
    global _app
    import win32com.client as wc

    if _app is not None:
        try:
            _ = _app.SoftwareVersion.DisplayVersion
            return _app
        except Exception:
            _app = None

    try:
        _app = wc.GetActiveObject("Inventor.Application")
    except Exception:
        if not launch:
            raise RuntimeError(
                "No encuentro Inventor corriendo. Abri Autodesk Inventor y "
                "volve a intentar (o usa inv_connect con launch=true).")
        _app = wc.Dispatch("Inventor.Application")
        _app.Visible = True
    _app.SilentOperation = True
    return _app


def doc(required_type: Optional[int] = kPartDocumentObject):
    a = app()
    d = a.ActiveDocument
    if d is None:
        raise RuntimeError("No hay ningun documento activo en Inventor.")
    if required_type is not None and d.DocumentType != required_type:
        raise RuntimeError(
            "El documento activo no es una pieza (.ipt). DocumentType=%s"
            % d.DocumentType)
    return d


def comp():
    """ComponentDefinition de la pieza activa."""
    return doc().ComponentDefinition


def transients():
    return app().TransientObjects


# --------------------------------------------------------------------------
# Utilidades de topologia
# --------------------------------------------------------------------------
def solid_body(index: int = 1):
    c = comp()
    if c.SurfaceBodies.Count < index:
        raise RuntimeError("La pieza no tiene cuerpo solido todavia.")
    return c.SurfaceBodies.Item(index)


def edge_info(body) -> list[dict]:
    """Lista aristas con su punto medio en mm. Los indices se renumeran
    despues de CADA feature: no cachearlos entre operaciones."""
    out = []
    for i in range(1, body.Edges.Count + 1):
        e = body.Edges.Item(i)
        try:
            box = e.Evaluator.RangeBox
            mid = ((box.MinPoint.X + box.MaxPoint.X) / 2,
                   (box.MinPoint.Y + box.MaxPoint.Y) / 2,
                   (box.MinPoint.Z + box.MaxPoint.Z) / 2)
        except Exception:
            mid = (0.0, 0.0, 0.0)
        gt = int(getattr(e, "GeometryType", 0))
        if gt in CIRCULAR_EDGE_TYPES:
            kind = "circular"
        elif gt in LINEAR_EDGE_TYPES:
            kind = "linear"
        else:
            kind = "other"
        out.append({
            "index": i,
            "kind": kind,
            "geometry_type": gt,
            "mid_mm": [round(cm2mm(v), 3) for v in mid],
        })
    return out


def select_edges(body, which: str = "all",
                 indices: Optional[list[int]] = None,
                 circular_only: bool = False):
    """Devuelve una EdgeCollection (NO ObjectCollection: chamfer/fillet la exigen)."""
    ec = transients().CreateEdgeCollection()
    if indices:
        for i in indices:
            ec.Add(body.Edges.Item(int(i)))
        return ec
    for i in range(1, body.Edges.Count + 1):
        e = body.Edges.Item(i)
        gt = int(getattr(e, "GeometryType", 0))
        if which == "circular" and gt not in CIRCULAR_EDGE_TYPES:
            continue
        if which == "linear" and gt in CIRCULAR_EDGE_TYPES:
            continue
        ec.Add(e)
    if ec.Count == 0:
        raise RuntimeError("El filtro de aristas no selecciono ninguna.")
    return ec


def find_feature(name: str):
    c = comp()
    try:
        return c.Features.Item(name)
    except Exception:
        raise RuntimeError("No existe la feature '%s'." % name)


def find_sketch(name: str):
    c = comp()
    try:
        return c.Sketches.Item(name)
    except Exception:
        raise RuntimeError("No existe el sketch '%s'." % name)


def work_plane(plane: str, offset_mm: float = 0.0):
    c = comp()
    key = str(plane).upper()
    if key not in PLANE_INDEX:
        raise RuntimeError("Plano invalido '%s'. Usa XY, XZ o YZ." % plane)
    wp = c.WorkPlanes.Item(PLANE_INDEX[key])
    if abs(float(offset_mm)) > 1e-9:
        wp = c.WorkPlanes.AddByPlaneAndOffset(wp, mm(offset_mm))
        wp.Visible = False
    return wp


def ensure_saved_dir(path: str) -> str:
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


# --------------------------------------------------------------------------
# Ensamblajes
# --------------------------------------------------------------------------
def asm():
    """ComponentDefinition del ensamble activo (.iam)."""
    return doc(kAssemblyDocumentObject).ComponentDefinition


def find_occurrence(name: str):
    a = asm()
    low = str(name).strip().lower()
    for i in range(1, a.Occurrences.Count + 1):
        o = a.Occurrences.Item(i)
        if o.Name.lower() == low:
            return o
    names = [a.Occurrences.Item(i).Name for i in range(1, a.Occurrences.Count + 1)]
    raise RuntimeError("No existe la ocurrencia '%s'. Hay: %s" % (name, names))


def matrix_from(x_mm=0.0, y_mm=0.0, z_mm=0.0,
                rx_deg=0.0, ry_deg=0.0, rz_deg=0.0):
    """Matriz de colocacion: rota en Z, luego Y, luego X, y traslada.

    Medido en 2027: TransientGeometry NO expone CreatePoint3d/CreateVector3d
    por late binding; los constructores 3D son CreatePoint/CreateVector.
    Y Matrix.Translation NO es asignable: hay que usar SetTranslation()."""
    tg = app().TransientGeometry
    m = tg.CreateMatrix()
    origin = tg.CreatePoint(0, 0, 0)
    for ang, vec in ((rz_deg, (0, 0, 1)), (ry_deg, (0, 1, 0)), (rx_deg, (1, 0, 0))):
        if abs(float(ang)) > 1e-9:
            r = tg.CreateMatrix()
            r.SetToRotation(deg(ang), tg.CreateVector(*vec), origin)
            m.TransformBy(r)
    m.SetTranslation(tg.CreateVector(mm(x_mm), mm(y_mm), mm(z_mm)))
    return m


def face_info(body) -> list[dict]:
    """Caras del cuerpo con tipo, indice, centro y radio (si es cilindro).

    Los indices se renumeran despues de cada feature en la pieza fuente."""
    out = []
    for i in range(1, body.Faces.Count + 1):
        f = body.Faces.Item(i)
        st = int(getattr(f, "SurfaceType", 0))
        kind = SURFACE_TYPE.get(st, "other")
        try:
            box = f.Evaluator.RangeBox
            mid = ((box.MinPoint.X + box.MaxPoint.X) / 2,
                   (box.MinPoint.Y + box.MaxPoint.Y) / 2,
                   (box.MinPoint.Z + box.MaxPoint.Z) / 2)
        except Exception:
            mid = (0.0, 0.0, 0.0)
        rec = {"index": i, "kind": kind, "surface_type": st,
               "mid_mm": [round(cm2mm(v), 3) for v in mid]}
        if kind == "cylinder":
            try:
                rec["radius_mm"] = round(cm2mm(f.Geometry.Radius), 3)
            except Exception:
                pass
        out.append(rec)
    return out


ENTITY_HELP = ("Selectores validos: 'XY'|'XZ'|'YZ' (plano de origen), "
               "'X'|'Y'|'Z' (eje de origen), 'origin' (punto de origen), "
               "'face:N' (cara PLANA N del cuerpo 1), 'cyl:N' (eje de la cara "
               "CILINDRICA N, para coaxialidad), 'edge:N', "
               "'plane:<nombre>', 'axis:<nombre>'.")


def cyl_axis(defn, face_index: int):
    """Work axis del eje de una cara cilindrica, creado en la PIEZA FUENTE.

    AddMateConstraint rechaza caras cilindricas (E_INVALIDARG): para dejar dos
    piezas coaxiales hay que restringir ejes. Este work axis se crea una sola
    vez por cara y se reutiliza por nombre."""
    body = defn.SurfaceBodies.Item(1)
    face = body.Faces.Item(int(face_index))
    if int(getattr(face, "SurfaceType", 0)) != 5891:
        raise RuntimeError("La cara %s no es cilindrica (SurfaceType=%s)."
                           % (face_index, getattr(face, "SurfaceType", "?")))
    nm = "_cyl_axis_%d" % int(face_index)
    for i in range(1, defn.WorkAxes.Count + 1):
        if defn.WorkAxes.Item(i).Name == nm:
            return defn.WorkAxes.Item(i)
    wa = defn.WorkAxes.AddByRevolvedFace(face, False)
    wa.Name = nm
    wa.Visible = False
    return wa


def occ_entity(occ, selector: str):
    """Resuelve un selector de entidad y devuelve su PROXY dentro del ensamble.

    Sin proxy, AddMateConstraint restringe la geometria del documento fuente y
    tira 'entidad invalida'."""
    d = occ.Definition
    s = str(selector).strip()
    key = s.upper()
    if key in PLANE_INDEX:
        native = d.WorkPlanes.Item(PLANE_INDEX[key])
    elif key in AXIS_INDEX:
        native = d.WorkAxes.Item(AXIS_INDEX[key])
    elif key in ("ORIGIN", "CENTER", "POINT"):
        native = d.WorkPoints.Item(1)
    elif ":" in s:
        kind, val = s.split(":", 1)
        kind, val = kind.strip().lower(), val.strip()
        if kind in ("face", "edge", "cyl"):
            if d.SurfaceBodies.Count < 1:
                raise RuntimeError("La pieza de '%s' no tiene cuerpo solido."
                                   % occ.Name)
            body = d.SurfaceBodies.Item(1)
            if kind == "cyl":
                native = cyl_axis(d, int(val))
            elif kind == "edge":
                native = body.Edges.Item(int(val))
            else:
                native = body.Faces.Item(int(val))
                if int(getattr(native, "SurfaceType", 0)) == 5891:
                    raise RuntimeError(
                        "La cara %s de '%s' es cilindrica y AddMateConstraint "
                        "no acepta caras curvas. Usa 'cyl:%s' para restringir "
                        "su eje." % (val, occ.Name, val))
        elif kind == "plane":
            native = d.WorkPlanes.Item(val)
        elif kind == "axis":
            native = d.WorkAxes.Item(val)
        else:
            raise RuntimeError("Selector desconocido '%s'. %s" % (selector, ENTITY_HELP))
    else:
        raise RuntimeError("Selector desconocido '%s'. %s" % (selector, ENTITY_HELP))
    return occ.CreateGeometryProxy(native)
