"""Visor 3D interactivo con OpenGL (pygame + PyOpenGL, tubería fija, sin GLU).

Muestra la geometría de la escena en tiempo real y, desde el punto de vista
actual de la cámara orbital, lanza el trazador de rayos y muestra su resultado.

Controles:
    Arrastrar botón izquierdo   orbitar          Rueda del ratón   acercar / alejar
    R   renderizar con ray tracing desde la vista actual
    T   alternar entre vista 3D (OpenGL) e imagen ray tracing
    S   guardar la última imagen ray tracing      Flechas / Re Pág / Av Pág   mover la luz 1
    ESC cerrar
"""
import math

import numpy as np
import pygame
from OpenGL.GL import *  # noqa: F401,F403  (API de OpenGL en estilo C)

from .camera import Camera
from .primitives import Plane, Sphere
from .renderer import Renderer

FOV_DEGREES = 45.0
NEAR, FAR = 0.1, 200.0
SPHERE_STACKS, SPHERE_SLICES = 24, 36
PLANE_EXTENT = 20.0


class Viewer:
    def __init__(self, scene, render_width=480, render_height=360, depth=3,
                 supersampling=1, window_size=(1000, 700)):
        self.scene = scene
        self.render_size = (render_width, render_height)
        self.depth = depth
        self.supersampling = supersampling
        self.window_size = window_size
        self.yaw, self.pitch, self.distance = 0.0, 18.0, 9.0
        self.target = np.array([0.0, 0.0, -1.0])
        self.last_image = None
        self.show_raytraced = False
        self.texture = None

    # ----------------------------------------------------------- ciclo
    def run(self):
        pygame.init()
        pygame.display.set_mode(self.window_size, pygame.OPENGL | pygame.DOUBLEBUF)
        self._setup_gl()
        clock, dragging, running = pygame.time.Clock(), False, True
        while running:
            for event in pygame.event.get():
                running = self._handle_event(event) and running
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    dragging = True
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    dragging = False
                elif event.type == pygame.MOUSEMOTION and dragging:
                    self.yaw -= event.rel[0] * 0.4
                    self.pitch = float(np.clip(self.pitch + event.rel[1] * 0.4, -85, 85))
            self._move_light(pygame.key.get_pressed())
            self._draw()
            pygame.display.flip()
            clock.tick(60)
        pygame.quit()

    def _handle_event(self, event):
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.MOUSEWHEEL:
            self.distance = float(np.clip(self.distance * (0.9 ** event.y), 1.5, 60.0))
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return False
            if event.key == pygame.K_r:
                self.raytrace_current_view()
            elif event.key == pygame.K_t and self.last_image is not None:
                self.show_raytraced = not self.show_raytraced
            elif event.key == pygame.K_s:
                self.save_last_image()
        return True

    def _move_light(self, keys):
        if not self.scene.lights:
            return
        step = np.zeros(3)
        step[0] = (keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]) * 0.1
        step[2] = (keys[pygame.K_DOWN] - keys[pygame.K_UP]) * 0.1
        step[1] = (keys[pygame.K_PAGEUP] - keys[pygame.K_PAGEDOWN]) * 0.1
        self.scene.lights[0].position = self.scene.lights[0].position + step

    # ------------------------------------------------------- ray tracing
    def eye_position(self):
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        offset = self.distance * np.array([math.sin(yaw) * math.cos(pitch),
                                           math.sin(pitch),
                                           math.cos(yaw) * math.cos(pitch)])
        return self.target + offset

    def raytrace_current_view(self):
        """Lanza el ray tracing con la misma cámara que muestra OpenGL."""
        pygame.display.set_caption("Renderizando con ray tracing...")
        camera = Camera(self.eye_position(), self.target, fov_degrees=FOV_DEGREES)
        renderer = Renderer(self.scene, camera, max_depth=self.depth)
        self.last_image = renderer.render(*self.render_size, self.supersampling)
        self._upload_texture(self.last_image)
        self.show_raytraced = True
        pygame.display.set_caption("Ray tracing listo (T alterna vista, S guarda)")

    def save_last_image(self, path="renders/viewer_capture.png"):
        if self.last_image is not None:
            self.last_image.save(path)
            pygame.display.set_caption(f"Guardado en {path}")

    def _upload_texture(self, image):
        data = np.asarray(image, dtype=np.uint8)
        if self.texture is None:
            self.texture = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.texture)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, image.width, image.height, 0,
                     GL_RGB, GL_UNSIGNED_BYTE, data.tobytes())

    # ----------------------------------------------------------- dibujo
    def _setup_gl(self):
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_NORMALIZE)
        glEnable(GL_COLOR_MATERIAL)
        glColorMaterial(GL_FRONT_AND_BACK, GL_AMBIENT_AND_DIFFUSE)
        glShadeModel(GL_SMOOTH)

    def _draw(self):
        width, height = self.window_size
        glViewport(0, 0, width, height)
        sky = self.scene.sky_bottom
        glClearColor(sky[0], sky[1], sky[2], 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
        if self.show_raytraced and self.last_image is not None:
            self._draw_raytraced_quad()
            return
        self._apply_camera(width / height)
        self._apply_lights()
        for obj in self.scene.objects:
            if isinstance(obj, Plane):
                self._draw_plane(obj)
            elif isinstance(obj, Sphere):
                self._draw_sphere(obj)
        self._draw_light_markers()

    def _apply_camera(self, aspect):
        top = NEAR * math.tan(math.radians(FOV_DEGREES) / 2)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        glFrustum(-top * aspect, top * aspect, -top, top, NEAR, FAR)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        glTranslatef(0, 0, -self.distance)
        glRotatef(self.pitch, 1, 0, 0)
        glRotatef(-self.yaw, 0, 1, 0)
        glTranslatef(*(-self.target))

    def _apply_lights(self):
        glEnable(GL_LIGHTING)
        glLightModelfv(GL_LIGHT_MODEL_AMBIENT, (0.25, 0.25, 0.25, 1.0))
        for i in range(8):
            glDisable(GL_LIGHT0 + i)
        for i, light in enumerate(self.scene.lights[:8]):
            color = tuple(light.color * light.intensity) + (1.0,)
            glEnable(GL_LIGHT0 + i)
            glLightfv(GL_LIGHT0 + i, GL_POSITION, tuple(light.position) + (1.0,))
            glLightfv(GL_LIGHT0 + i, GL_DIFFUSE, color)
            glLightfv(GL_LIGHT0 + i, GL_SPECULAR, color)

    def _draw_sphere(self, sphere):
        m = sphere.material
        glColor3f(*m.color)
        glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, (m.specular,) * 3 + (1.0,))
        glMaterialf(GL_FRONT_AND_BACK, GL_SHININESS, min(m.shininess, 128.0))
        glPushMatrix()
        glTranslatef(*sphere.center)
        for i in range(SPHERE_STACKS):
            phi0, phi1 = math.pi * i / SPHERE_STACKS, math.pi * (i + 1) / SPHERE_STACKS
            glBegin(GL_QUAD_STRIP)
            for j in range(SPHERE_SLICES + 1):
                theta = 2 * math.pi * j / SPHERE_SLICES
                for phi in (phi0, phi1):
                    n = (math.sin(phi) * math.cos(theta), math.cos(phi),
                         math.sin(phi) * math.sin(theta))
                    glNormal3f(*n)
                    glVertex3f(*(sphere.radius * c for c in n))
            glEnd()
        glPopMatrix()

    def _draw_plane(self, plane):
        m = plane.material
        n = plane.normal
        helper = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        u = np.cross(n, helper)
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        size = m.checker_size
        cells = int(PLANE_EXTENT / size)
        glMaterialfv(GL_FRONT_AND_BACK, GL_SPECULAR, (0.0, 0.0, 0.0, 1.0))
        glNormal3f(*n)
        glBegin(GL_QUADS)
        for i in range(-cells, cells):
            for j in range(-cells, cells):
                even = (i + j) % 2 == 0
                glColor3f(*(m.color if even or m.checker is None else m.checker))
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    glVertex3f(*(plane.point + (i + di) * size * u + (j + dj) * size * v))
        glEnd()

    def _draw_light_markers(self):
        glDisable(GL_LIGHTING)
        glPointSize(12)
        glBegin(GL_POINTS)
        for light in self.scene.lights:
            glColor3f(1.0, 0.95, 0.4)
            glVertex3f(*light.position)
        glEnd()

    def _draw_raytraced_quad(self):
        glDisable(GL_LIGHTING)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        glEnable(GL_TEXTURE_2D)
        glBindTexture(GL_TEXTURE_2D, self.texture)
        glColor3f(1, 1, 1)
        aspect_image = self.last_image.width / self.last_image.height
        aspect_window = self.window_size[0] / self.window_size[1]
        sx, sy = (1.0, aspect_window / aspect_image) if aspect_image > aspect_window \
            else (aspect_image / aspect_window, 1.0)
        glBegin(GL_QUADS)
        for (x, y), (s, t) in zip(((-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)),
                                  ((0, 1), (1, 1), (1, 0), (0, 0))):
            glTexCoord2f(s, t)
            glVertex2f(x, y)
        glEnd()
        glDisable(GL_TEXTURE_2D)
