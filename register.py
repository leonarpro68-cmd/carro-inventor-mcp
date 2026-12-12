"""
Registra carro-inventor en ~/.claude.json (el config que usa la app con Cowork).
Hace backup antes de tocar nada. Idempotente: corriendo dos veces no duplica.

Uso:
  %LOCALAPPDATA%\\carro-inventor-mcp\\.venv\\Scripts\\python.exe register.py
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "src", "server.py")
VENV_PY = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                       "carro-inventor-mcp", ".venv", "Scripts", "python.exe")
CFG = os.path.join(os.path.expanduser("~"), ".claude.json")

ENTRY = {
    "type": "stdio",
    "command": VENV_PY,
    "args": [SERVER],
    "cwd": os.path.join(HERE, "src"),
    "env": {},
}


def main() -> int:
    print("interprete :", VENV_PY, "" if os.path.exists(VENV_PY) else "  <-- NO EXISTE")
    print("server     :", SERVER, "" if os.path.exists(SERVER) else "  <-- NO EXISTE")
    print("config     :", CFG)
    if not (os.path.exists(VENV_PY) and os.path.exists(SERVER)):
        print("\nFaltan archivos. Corre install.ps1 primero.")
        return 1

    if os.path.exists(CFG):
        with open(CFG, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        shutil.copyfile(CFG, CFG + ".bak")
        print("backup     :", CFG + ".bak")
    else:
        data = {}
        print("(el config no existia, lo creo)")

    if not isinstance(data, dict):
        print("El config no es un objeto JSON. Abortando.")
        return 1

    print("\nclaves de nivel 1 :", ", ".join(sorted(data.keys())) or "(ninguna)")

    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        print("mcpServers no es un objeto. Abortando.")
        return 1
    antes = sorted(servers.keys())
    servers["carro-inventor"] = ENTRY

    # tambien a nivel de proyecto, por si la app resuelve por carpeta
    projects = data.get("projects")
    tocados = []
    if isinstance(projects, dict):
        for path, pdata in projects.items():
            if not isinstance(pdata, dict):
                continue
            if "carro" in path.lower():
                psrv = pdata.setdefault("mcpServers", {})
                if isinstance(psrv, dict):
                    psrv["carro-inventor"] = ENTRY
                    tocados.append(path)

    with open(CFG, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)

    print("mcpServers antes  :", ", ".join(antes) or "(ninguno)")
    print("mcpServers ahora  :", ", ".join(sorted(servers.keys())))
    if tocados:
        print("proyectos tocados :", "; ".join(tocados))
    print("\nLISTO. Cerra Claude del todo y volve a abrirlo:")
    print("  Get-Process Claude | Stop-Process -Force")
    return 0


if __name__ == "__main__":
    sys.exit(main())
