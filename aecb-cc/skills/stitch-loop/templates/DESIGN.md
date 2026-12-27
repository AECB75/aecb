# DESIGN.md: `<nombre del producto>`

> **Fuente de los tokens**: `<ruta al JSON de tokens o a las variables CSS>`

## 1. Identidad y principios

`<Ambiente, densidad y temperatura visual, en dos frases.>`

## 2. Colores y roles

| Rol | Nombre y valor | Uso |
| :--- | :--- | :--- |
| Fondo | `<nombre>` (`#ffffff`) | Lienzo |
| Texto | `<nombre>` (`#0f172a`) | Lectura |
| Marca | `<nombre>` (`#1d4ed8`) | Acción principal |

## 3. Tipografía

- **Familia**: `<familia con fallback de sistema>`
- **Escala**: `<tamaños y pesos de título, cuerpo y etiqueta, en rem>`

## 4. Layout y espaciado

- **Rejilla**: `<ancho máximo y columnas>`
- **Espaciado**: base de 4 px; objetivo táctil mínimo de 44×44 px.

## 5. Componentes y accesibilidad

- **Botones, tarjetas y formularios**: `<forma, borde, sombra y estados>`
- **Contraste**: 4.5:1 en texto normal, foco visible y `prefers-reduced-motion`.

## 6. Notas para Stitch

Bloque que se copia entero en cada testigo:

```text
Platform: <web, desktop-first | mobile-first>
Theme: <claro u oscuro, ambiente>
Colors: <Nombre (#hex) for role; ...>
Typography: <familia, pesos>
Components: <botones, tarjetas, campos>
```
