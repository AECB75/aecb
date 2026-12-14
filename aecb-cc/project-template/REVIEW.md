# Contrato de revisión del módulo (`REVIEW.md`)

Plantilla base por módulo para orientar revisiones humanas y asistidas sin ruido. Copia este archivo en la raíz del proyecto o en subcarpetas sensibles (auth, pagos, migraciones, infraestructura) y adapta las reglas locales de ese módulo.

## 1. Bloqueantes

- Fallos lógicos, condiciones de carrera, manejo incorrecto de errores o regresiones funcionales.
- Vulnerabilidades de seguridad: secretos en claro, inyecciones, permisos expuestos, bypass de autenticación o degradación *fail-open* en guardas críticas.
- Rotura de contratos públicos, esquemas de datos o compatibilidad hacia atrás sin ruta de migración ni rollback (`< 2 min`).
- Cambios en código de producción sin pruebas unitarias o de integración para casos límite y rutas de error.

## 2. Nits ignorables

- Estilo, formato, espaciado u orden de importaciones ya cubiertos por linters y CI local.
- Preferencias subjetivas de nombres locales o reorganización menor que no afecte a claridad, mantenimiento ni corrección.
- Tope por revisión: reportar como máximo `5` nits informativos y no bloquear la fusión por nits.

## 3. Evidencia exigida

- Comando y resultado real de la suite de pruebas ejecutada tras el último cambio (`pytest`, cobertura `>= 80 %` en lógica nueva o modificada).
- Compuerta local en verde (`ci_local.py` o validadores equivalentes del módulo) sin afirmaciones sin verificar.
- En cambios de riesgo `medio` o `alto`, verificación explícita de rutas sensibles, plan de rollback y caso de regresión si procede.
