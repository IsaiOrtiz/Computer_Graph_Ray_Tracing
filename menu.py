"""Menú interactivo: configura la escena, renderiza y abre el visor 3D OpenGL."""
import subprocess
import sys
import time
from dataclasses import dataclass

from raytracer.materials import Material
from raytracer.primitives import Sphere
from raytracer.renderer import Renderer
from raytracer.scenes import SCENES

MENU = """
=========== MOTOR DE RAY TRACING ===========
 Escena actual: {scene}  ({n_spheres} esferas, {n_lights} luces)
 Render: {width}x{height} | rebotes: {depth} | antialiasing: x{ss}
--------------------------------------------
 1. Elegir escena
 2. Configurar calidad (resolución, rebotes, antialiasing)
 3. Agregar una esfera
 4. Cambiar la reflectividad de un objeto
 5. Renderizar y guardar PNG
 6. Abrir visor 3D (OpenGL)
 7. Ejecutar pruebas automáticas
 0. Salir
============================================"""


@dataclass
class Settings:
    width: int = 640
    height: int = 480
    depth: int = 3
    supersampling: int = 1
    output: str = "renders/output.png"


def ask(prompt, cast=str, default=None, valid=None):
    """Pide un dato hasta que sea válido; Enter acepta el valor por defecto."""
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = input(f"{prompt}{suffix}: ").strip()
        if raw == "" and default is not None:
            return default
        try:
            value = cast(raw)
        except ValueError:
            print("  Valor inválido, intenta de nuevo.")
            continue
        if valid is None or valid(value):
            return value
        print("  Valor fuera de rango, intenta de nuevo.")


def choose_scene(state):
    names = list(SCENES)
    for i, name in enumerate(names, 1):
        print(f"  {i}. {name}")
    index = ask("Número de escena", int, valid=lambda v: 1 <= v <= len(names))
    state["scene_name"] = names[index - 1]
    state["scene"], state["camera"] = SCENES[names[index - 1]]()


def configure_quality(settings):
    settings.width = ask("Ancho en píxeles", int, settings.width, lambda v: 16 <= v <= 4000)
    settings.height = ask("Alto en píxeles", int, settings.height, lambda v: 16 <= v <= 4000)
    settings.depth = ask("Rebotes máximos de reflexión", int, settings.depth, lambda v: 0 <= v <= 10)
    settings.supersampling = ask("Antialiasing (1 = apagado, 2-4)", int,
                                 settings.supersampling, lambda v: 1 <= v <= 4)


def add_sphere(scene):
    print("Posición del centro (x, y, z); el piso está en y = -1.")
    x = ask("  x", float, 0.0)
    y = ask("  y", float, 0.0)
    z = ask("  z", float, -1.0)
    radius = ask("Radio", float, 0.8, lambda v: v > 0)
    r = ask("Rojo (0-1)", float, 0.9, lambda v: 0 <= v <= 1)
    g = ask("Verde (0-1)", float, 0.6, lambda v: 0 <= v <= 1)
    b = ask("Azul (0-1)", float, 0.1, lambda v: 0 <= v <= 1)
    reflectivity = ask("Reflectividad (0-1)", float, 0.2, lambda v: 0 <= v <= 1)
    shininess = ask("Brillo especular (1-500)", float, 80.0, lambda v: 1 <= v <= 500)
    material = Material(color=(r, g, b), reflectivity=reflectivity, shininess=shininess)
    scene.objects.append(Sphere((x, y, z), radius, material))
    print(f"Esfera agregada (objeto #{len(scene.objects)}).")


def change_reflectivity(scene):
    for i, obj in enumerate(scene.objects, 1):
        print(f"  {i}. {type(obj).__name__} (reflectividad {obj.material.reflectivity})")
    index = ask("Número de objeto", int, valid=lambda v: 1 <= v <= len(scene.objects))
    scene.objects[index - 1].material.reflectivity = ask(
        "Nueva reflectividad (0-1)", float, valid=lambda v: 0 <= v <= 1)


def render_to_file(state, settings):
    renderer = Renderer(state["scene"], state["camera"], max_depth=settings.depth)
    print("Renderizando...")
    start = time.perf_counter()
    image = renderer.render(settings.width, settings.height, settings.supersampling)
    settings.output = ask("Archivo de salida", str, settings.output)
    image.save(settings.output)
    print(f"Imagen guardada en {settings.output} ({time.perf_counter() - start:.1f} s)")


def open_viewer(state, settings):
    try:
        from raytracer.viewer_gl import Viewer
    except ImportError:
        print("Faltan dependencias del visor: pip install pygame PyOpenGL")
        return
    print("Visor abierto. Arrastra para orbitar, rueda para zoom, R = ray tracing, "
          "T = alternar vista, S = guardar, flechas = mover luz, ESC = cerrar.")
    Viewer(state["scene"], render_width=min(settings.width, 640),
           render_height=min(settings.height, 480), depth=settings.depth,
           supersampling=settings.supersampling).run()


def main():
    settings = Settings()
    state = {}
    state["scene_name"] = next(iter(SCENES))
    state["scene"], state["camera"] = SCENES[state["scene_name"]]()
    actions = {
        "1": lambda: choose_scene(state),
        "2": lambda: configure_quality(settings),
        "3": lambda: add_sphere(state["scene"]),
        "4": lambda: change_reflectivity(state["scene"]),
        "5": lambda: render_to_file(state, settings),
        "6": lambda: open_viewer(state, settings),
        "7": lambda: subprocess.run([sys.executable, "-m", "pytest", "-q"]),
    }
    while True:
        print(MENU.format(
            scene=state["scene_name"],
            n_spheres=sum(isinstance(o, Sphere) for o in state["scene"].objects),
            n_lights=len(state["scene"].lights),
            width=settings.width, height=settings.height,
            depth=settings.depth, ss=settings.supersampling))
        try:
            choice = input("Opción: ").strip()
        except EOFError:
            break
        if choice == "0":
            break
        action = actions.get(choice)
        if action is None:
            print("Opción no válida.")
            continue
        try:
            action()
        except (EOFError, KeyboardInterrupt):
            print("\nOperación cancelada.")


if __name__ == "__main__":
    main()
