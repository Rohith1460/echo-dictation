"""Build dist/Echo: Echo.exe plus its own runtime and models.
Usage: python scripts/build_exe.py"""
import hashlib, json, importlib.metadata as md
import shutil, subprocess, sys, zipfile
from pathlib import Path
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "dist" / "Echo"
BASE = Path(sys.base_prefix)
NEEDS = ["faster-whisper", "ctranslate2", "tokenizers", "numpy", "scipy", "sounddevice",
         "pywebview", "pystray", "pillow", "psutil", "onnxruntime", "sherpa-onnx", "packaging"]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "tests", "test")


def closure(names):
    """Installed distributions needed at run time (no extras, no training libraries)."""
    seen, todo = {}, list(names)
    while todo:
        name = todo.pop()
        key = name.lower().replace("_", "-")
        if key in seen or key in ("torch", "torchaudio"):
            continue
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            print("  not installed, skipped:", name)
            continue
        seen[key] = dist
        for r in dist.requires or []:
            req = Requirement(r)
            if not req.marker or req.marker.evaluate({"extra": ""}):
                todo.append(req.name)
    return seen


def copy_packages(dest):
    dists = closure(NEEDS)
    for dist in dists.values():
        site = Path(dist.locate_file(""))
        for f in dist.files or []:
            if ".." in f.parts or "__pycache__" in f.parts:
                continue
            src = site / f
            if src.is_file():
                (dest / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / f)
    return len(dists)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)          # only ever dist/Echo, which this script creates
    run, app = OUT / "runtime", OUT / "app"
    run.mkdir(parents=True)
    for f in list(BASE.glob("*.exe")) + list(BASE.glob("*.dll")) + [BASE / "LICENSE.txt"]:
        shutil.copy2(f, run / f.name)
    shutil.copytree(BASE / "DLLs", run / "DLLs", ignore=SKIP)
    shutil.copytree(BASE / "Lib", run / "Lib", ignore=shutil.ignore_patterns("__pycache__", "site-packages", "test", "tests", "idlelib", "ensurepip", "venv", "tkinter", "turtledemo"))
    print("packages:", copy_packages(run / "Lib" / "site-packages"))
    for d in ("echo", "phraser", "app", "server"):
        shutil.copytree(ROOT / d, app / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.log", "*.err"))
    for f in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(ROOT / f, OUT / f)
    m = ROOT / "models"
    packed = m / "phraser.echomodel"        # scripts/pack_model.py; without it, an unpacked model you trained
    for d in ["whisper-base.en", "audio"] + ([] if packed.exists() else ["phraser-t5-ct2", "phraser-t5"]):
        if (m / d).is_dir():
            shutil.copytree(m / d, app / "models" / d, ignore=shutil.ignore_patterns(".cache", ".gitattributes", "*.safetensors"))
    if packed.exists():
        shutil.copy2(packed, app / "models" / "phraser.echomodel")
    icon = make_icon(ROOT / "dist" / "echo.ico")
    compile_cs(OUT / "Echo.exe", "launcher.cs", icon, ["System.Windows.Forms.dll"])
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"built {OUT} ({size / 1e6:.0f} MB)")


def make_icon(path):
    from PIL import Image, ImageDraw
    art = ROOT / "app" / "assets" / "mascot.png"
    if art.exists():
        Image.open(art).convert("RGBA").resize((256, 256), Image.LANCZOS).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return path
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.ellipse((16, 24, 240, 240), fill=(184, 164, 237, 255))
    d.ellipse((80, 104, 112, 152), fill=(10, 10, 10, 255)); d.ellipse((144, 104, 176, 152), fill=(10, 10, 10, 255))
    d.arc((88, 136, 168, 192), 20, 160, fill=(10, 10, 10, 255), width=12)
    img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
    return path


def compile_cs(out, source, icon, references):
    csc = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
    subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{out}", f"/win32icon:{icon}",
                    *(f"/reference:{r}" for r in references),
                    *([f"/resource:{ROOT / 'app' / 'assets' / 'mascot.png'},mascot.png"] if source == "setup.cs" else []),
                    str(ROOT / "packaging" / source)], check=True)


if __name__ == "__main__":
    main()
