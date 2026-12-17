"""Maskdown (antes «Anonimizador local»): pseudonimiza documentos antes de que
lleguen a Claude. El paquete conserva el nombre interno «anonimizador».

Modulos sin dependencias externas (los usan los hooks, deben arrancar rapido):
    config, mapa, sensibles
Modulos pesados (solo se cargan dentro del entorno virtual):
    conversion, motor, tuberia
"""

__version__ = "1.0.0"
