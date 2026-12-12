

#### 13.12.2 Identificadores y eliminación explícita (COR-015.1)

`validar_confirmacion` empieza por `_validar_identificadores`, bajo el mismo bloqueo y antes de escribir: (1) todo `id` no nulo debe ser un `obj-NNN` de ESTA cotización (los códigos son por cotización, así que uno ajeno o inventado simplemente no existe aquí) y no repetirse; (2) `ids_eliminados` solo puede contener ids existentes, sin duplicados y ausentes del inventario; (3) todo objeto existente que no esté en el inventario debe estar en `ids_eliminados`. Solo después se aplican las reglas de datos de COR-015. `ids_eliminados` forma parte de `model_dump_json()` y por tanto de la huella de la solicitud idempotente (mismo cuerpo salvo `ids_eliminados` con la misma clave → 422 `idempotency_key_reutilizada`). `confirmar_inventario` de P2 no cambió: sigue reemplazando el inventario, pero solo recibe cuerpos ya validados.
