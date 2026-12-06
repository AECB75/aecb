# Parsers Seguros, Condiciones TOCTOU y Seguridad de Memoria

## 1. Parsers (XML, YAML, JSON y archivos comprimidos)

- **XML**: deshabilitar DTD, DOCTYPE y entidades externas (`defusedxml` en Python; `FEATURE_SECURE_PROCESSING` / `disallow-doctype-decl` en Java) para bloquear XXE y *billion laughs*.
- **YAML / Serialización**: usar cargadores seguros (`yaml.safe_load`, JSON tipado); prohibido `pickle`, `yaml.unsafe_load` o `ObjectInputStream` sobre entrada no confiable.
- **Subida y descompresión (`ZipSlip`)**: validar extensión/MIME real por contenido, tope de tamaño/ratio de compresión y verificar `(dest / member).resolve()` dentro del directorio destino antes de escribir.

## 2. Carreras TOCTOU (*Time-of-Check to Time-of-Use*) y concurrencia

- No comprobar permisos/existencia por ruta antes de abrir: abrir con flags atómicos (`O_CREAT | O_EXCL` o descriptor ya abierto) y operar sobre el descriptor (`O_NOFOLLOW` contra enlaces simbólicos en POSIX).
- Balances, cuotas y cupos: usar bloqueo transaccional (`SELECT ... FOR UPDATE`) o actualización condicional optimista con clave de idempotencia única.

## 3. Memoria no segura (`C/C++/FFI`)

- Preferir contenedores con comprobación de límites; prohibir `strcpy`, `sprintf`, `gets` o aritmética de punteros sin comprobación de desbordamiento entero antes de reservar memoria.
- Compilar/probar componentes nativos con `-fstack-protector-strong`, PIE/ASLR y sanitizadores en CI local (`ASan`, `UBSan`).
