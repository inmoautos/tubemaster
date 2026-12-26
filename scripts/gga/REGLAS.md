# Reglas de revisión GGA — tubemaster

Respondé SIEMPRE con la primera línea `STATUS: PASSED` o `STATUS: FAILED`.
Si es FAILED, listá cada hallazgo como `archivo:línea - regla - problema`.
Los puntos PREFER se listan después, pero NUNCA causan FAILED.

REJECT if:
- Hay un secreto en el código: clave, token, contraseña o llave escritos en el archivo (leer una variable de entorno por nombre está bien).
- Se registran o muestran tokens de OAuth, cookies o datos personales en logs, respuestas o mensajes de error.
- Una ruta de API, herramienta MCP o comando que escribe en YouTube no exige autenticación o se salta la confirmación previa del usuario.
- Se pide un permiso (scope) de OAuth más amplio que lo que la función necesita.
- Se construye un comando de shell o una ruta de archivo con entrada del usuario sin validar.
- Hay un comando destructivo sin guarda: `rm -rf` sobre una variable sin validar, `git push --force`, `DROP`, `DELETE` o `UPDATE` sin `WHERE`.
- La sintaxis está rota y el archivo no se puede ejecutar o importar.

PREFER:
- Que el cambio tenga una prueba.
- Manejo de errores explícito (sin `catch` vacío ni `any` innecesario).
- Estilo consistente con el archivo vecino.
