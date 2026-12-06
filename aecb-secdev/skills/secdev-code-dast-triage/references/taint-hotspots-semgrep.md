# Triaje Taint en 8 Pasos, Security Hotspots y Semgrep Local

## 1. Flujo de análisis de taint en 8 pasos

1. Identificar el **Source** (parámetro HTTP, cabecera, archivo, mensaje de cola, variable de entorno externa).
2. Trazar el flujo de datos hasta el **Sink** crítico (SQL, comando SO, ruta de archivo, plantilla HTML, URL HTTP saliente).
3. Localizar todos los puntos intermedios de validación o transformación.
4. Verificar si la sanitización es específica para el contexto del *sink* (parametrización ≠ escape genérico).
5. Comprobar controles previos en ruta (AuthN/AuthZ, esquemas estrictos, tamaño máximo).
6. Evaluar alcanzabilidad en tiempo de ejecución y condiciones de explotación real.
7. Clasificar con evidencia reproducible como **Verdadero Positivo** (fix + prueba de regresión negativa) o **Falso Positivo** (explicando la invariante que lo impide).
8. Re-auditar si otro punto del repositorio comparte el mismo patrón (*variant analysis*).

## 2. Priorización de Security Hotspots

- Revisar primero puntos que combinan **exposición sin AuthN** + **escritura de estado, ejecución o secreto**.
- Documentar en cada Hotspot descartado qué precondición impide el abuso; nunca silenciar sin justificación.

## 3. Reglas Semgrep YAML locales (`$0`)

- Para patrones repetitivos propios (p. ej. uso de endpoint sin middleware o wrapper inseguro), definir reglas locales en `.semgrep/*.yml` manteniendo `languages`, `pattern` acotado, `severity` y mensaje de remediación claro.
- Delegar la ejecución del adaptador a `scripts/py/sast_adapters.py` cuando `DOC-18` esté instalado.
