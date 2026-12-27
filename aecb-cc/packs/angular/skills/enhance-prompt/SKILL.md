---
name: enhance-prompt
description: "Turn a vague UI idea into a precise Google Stitch prompt with page structure and the DESIGN.md block."
metadata:
  origin: AECB
  cost: free
---

# enhance-prompt

Convierte "quiero una página de precios" en un prompt que Stitch entiende a la primera. Adaptación propia
de la skill `enhance-prompt` de `google-labs-code/stitch-skills` (Apache-2.0).

## Cuándo usarlo

- La petición de interfaz es corta, ambigua o le faltan estructura, tono o colores.
- Al escribir el siguiente testigo de `stitch-loop`.
- No para prompts que no sean de interfaz.

## Uso

Entrada: la idea y, si existe, `.stitch/DESIGN.md` o `DESIGN.md`. Salida: texto o `.stitch/next-prompt.md`.

```markdown
<Una frase: qué es la página y para quién.>

**DESIGN SYSTEM (REQUIRED):**
<Bloque de notas para Stitch copiado de DESIGN.md>

**Page Structure:**
1. **Header:** <navegación y acción principal>
2. **<Sección>:** <componente, contenido y estados>
```

## Qué hacer

1. **Detectar lo que falta**: plataforma, tipo de página, público, estructura, tono, colores y estados.
2. **Usar el vocabulario de interfaz**: "tarjeta con acción principal" en vez de "cuadro con botón".
3. **Numerar las secciones** de arriba abajo, con carga, vacío y error donde toque.
4. **Pegar el sistema de diseño**. Si no hay `DESIGN.md`, propón crearlo con `design-md`.
5. **Enseñar el resultado** antes de gastar una generación.

## Reglas

1. Cambia un aspecto por iteración: un prompt que lo pide todo a la vez da resultados difíciles de corregir.
2. No inventes requisitos: marca con `<...>` lo que el usuario tiene que decidir.
3. Sin secretos ni datos personales: el prompt sale hacia un servicio externo.

## Paridad

Misma skill en `aecb-agy` y `aecb-cc` (`enhance-prompt`, paquete `angular` en Claude Code).
