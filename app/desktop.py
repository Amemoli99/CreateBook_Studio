"""
Icona sul desktop per avviare l'app con un doppio clic, senza finestre di terminale.

  python -m app.desktop install     crea o aggiorna l'icona (la lancia avvia.bat / avvia.command)

- Windows: collegamento sulla Scrivania e nel menu Start, che avvia l'app con pythonw (nessuna finestra).
- macOS: app "Coloring Book Studio.app" in ~/Applications (Spotlight, Launchpad, Dock) e collegamento
  sulla Scrivania. È creata su questo computer, quindi macOS non chiede di sbloccarla.
- Linux: voce nel menu applicazioni e sulla Scrivania.
L'icona punta sempre alla cartella da cui è stato lanciato l'ultimo avvio: dopo un aggiornamento basta
avviare una volta la nuova versione con avvia.bat / avvia.command.
"""
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

APP_NAME = "Coloring Book Studio"
APP_ID = "Local.ColoringBookStudio"  # deve coincidere con APP_ID in run.py
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def _venv_python(windowless: bool = False) -> Path:
    if os.name == "nt":
        return ROOT / ".venv" / "Scripts" / ("pythonw.exe" if windowless else "python.exe")
    return ROOT / ".venv" / "bin" / "python"


def _desktop_dir() -> Path:
    if os.name == "nt":
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    for name in ("Desktop", "Scrivania"):
        p = Path.home() / name
        if p.is_dir():
            return p
    return Path.home() / "Desktop"


# --- Windows ------------------------------------------------------------------------------

def install_windows() -> str:
    script = r"""
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  $lnk = $ws.CreateShortcut((Join-Path $dir ($env:CBS_NAME + '.lnk')))
  $lnk.TargetPath = $env:CBS_TARGET
  $lnk.Arguments = '"' + $env:CBS_RUN + '"'
  $lnk.WorkingDirectory = $env:CBS_ROOT
  $lnk.IconLocation = $env:CBS_ICON + ',0'
  $lnk.Description = 'Crea libri da colorare con Claude e ChatGPT'
  $lnk.Save()
}
"""
    env = {**os.environ, "CBS_NAME": APP_NAME, "CBS_TARGET": str(_venv_python(windowless=True)),
           "CBS_RUN": str(ROOT / "run.py"), "CBS_ROOT": str(ROOT), "CBS_ICON": str(ASSETS / "icon.ico")}
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "PowerShell non è riuscito a creare il collegamento.")
    _set_shortcut_app_id(env)
    return "Icona creata sulla Scrivania e nel menu Start."


# Imposta System.AppUserModel.ID sui collegamenti: così la finestra dell'app (che usa lo stesso ID)
# e l'icona fissata sulla barra delle applicazioni sono lo stesso pulsante, con la nostra icona.
_APPID_CS = r"""
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore {
  int GetCount(out uint c);
  int GetAt(uint i, out PropertyKey k);
  int GetValue(ref PropertyKey k, out PropVariant v);
  int SetValue(ref PropertyKey k, ref PropVariant v);
  int Commit();
}
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct PropertyKey { public Guid fmtid; public uint pid; }
[StructLayout(LayoutKind.Explicit, Size = 24)]
public struct PropVariant { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
public static class CbsShortcut {
  [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
  static extern int SHGetPropertyStoreFromParsingName(string path, IntPtr pbc, int flags, ref Guid riid, out IPropertyStore ps);
  public static void SetAppId(string path, string id) {
    Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
    IPropertyStore ps;
    Marshal.ThrowExceptionForHR(SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out ps));
    PropertyKey key = new PropertyKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
    PropVariant v = new PropVariant { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
    try { Marshal.ThrowExceptionForHR(ps.SetValue(ref key, ref v)); Marshal.ThrowExceptionForHR(ps.Commit()); }
    finally { Marshal.FreeCoTaskMem(v.p); Marshal.ReleaseComObject(ps); }
  }
}
"""


def _set_shortcut_app_id(env: dict) -> None:
    script = """
Add-Type -TypeDefinition $env:CBS_CS
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  [CbsShortcut]::SetAppId((Join-Path $dir ($env:CBS_NAME + '.lnk')), $env:CBS_APPID)
}
"""
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, env={**env, "CBS_CS": _APPID_CS, "CBS_APPID": APP_ID})
    if r.returncode != 0:
        # Il collegamento funziona comunque; solo l'icona fissata sulla barra resterà un pulsante separato.
        print(f"  [!] Identità del collegamento non impostata: {r.stderr.strip()[:300]}")


# --- macOS --------------------------------------------------------------------------------

def _mac_launcher() -> str:
    root = shlex.quote(str(ROOT))
    python = shlex.quote(str(_venv_python()))
    return f"""#!/bin/bash
# Avviatore di {APP_NAME}: creato da avvia.command, punta alla cartella dell'app.
for d in /opt/homebrew/bin /usr/local/bin "$HOME/.local/bin" "$HOME/.npm-global/bin" "$HOME/.volta/bin"; do
  [ -d "$d" ] && PATH="$d:$PATH"
done
# shellcheck disable=SC1091
if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh" >/dev/null 2>&1; fi
export PATH APP_NO_CONSOLE=1
if [ ! -x {python} ]; then
  # shellcheck disable=SC1112
  osascript -e 'display alert "{APP_NAME}" message "Non trovo più la cartella dell’app. Apri avvia.command dalla cartella nuova: l’icona si aggiornerà."'
  exit 1
fi
cd {root} || exit 1
exec {python} run.py
"""


def install_mac() -> str:
    apps = Path.home() / "Applications"
    bundle = apps / f"{APP_NAME}.app"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "Contents" / "MacOS").mkdir(parents=True)
    (bundle / "Contents" / "Resources").mkdir(parents=True)
    exe = bundle / "Contents" / "MacOS" / "coloring-book-studio"
    exe.write_text(_mac_launcher(), encoding="utf-8")
    exe.chmod(0o755)
    shutil.copy(ASSETS / "icon.icns", bundle / "Contents" / "Resources" / "icon.icns")
    with open(bundle / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleIdentifier": "local.coloring-book-studio",
            "CFBundleExecutable": "coloring-book-studio",
            "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0",
            "LSUIElement": True,  # nessuna icona che rimbalza nel Dock: si apre direttamente il browser
        }, f)
    # Aggiorna la cache di Finder/Launchpad perché mostri subito l'icona giusta.
    lsregister = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
    if os.path.exists(lsregister):
        subprocess.run([lsregister, "-f", str(bundle)], capture_output=True)
    os.utime(bundle)

    link = _desktop_dir() / f"{APP_NAME}.app"
    if link.is_symlink() or link.exists():
        if link.is_symlink():
            link.unlink()
        else:
            shutil.rmtree(link)
    link.symlink_to(bundle)
    return f"App creata in Applicazioni (~/Applications/{APP_NAME}.app) e sulla Scrivania."


# --- Linux --------------------------------------------------------------------------------

def install_linux() -> str:
    entry = f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment=Crea libri da colorare con Claude e ChatGPT
Exec={shlex.quote(str(_venv_python()))} {shlex.quote(str(ROOT / 'run.py'))}
Path={ROOT}
Icon={ASSETS / 'icon.png'}
Terminal=false
Categories=Graphics;Office;
"""
    targets = [Path.home() / ".local" / "share" / "applications" / "coloring-book-studio.desktop"]
    if _desktop_dir().is_dir():
        targets.append(_desktop_dir() / "coloring-book-studio.desktop")
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(entry, encoding="utf-8")
        t.chmod(0o755)
    return "Icona creata nel menu applicazioni" + (" e sulla Scrivania." if len(targets) > 1 else ".")


def install() -> str:
    if os.name == "nt":
        return install_windows()
    if sys.platform == "darwin":
        return install_mac()
    return install_linux()


if __name__ == "__main__":
    if sys.argv[1:] == ["install"]:
        try:
            print(f"  [ok] {install()}")
        except Exception as e:  # noqa: BLE001 - l'app parte comunque
            print(f"  [!] Icona non creata: {e}")
    else:
        print(__doc__)
