# Servidor PMChat

Servidor de chat TCP desarrollado en C para el Trabajo Practico 4 de Programacion de Sockets.

**Materia:** IF019 - Redes y Transmision de Datos  
**Alumno:** Melisa Pacheco  
**Año:** 2026

---

# Descripcion

El servidor implementa una arquitectura Cliente-Servidor usando sockets TCP.

Sus responsabilidades son:

* Aceptar conexiones de clientes.
* Registrar usuarios con nombres unicos.
* Mantener una lista de usuarios conectados.
* Reenviar mensajes privados.
* Reenviar archivos entre usuarios.
* Gestionar desconexiones.
* Responder errores del protocolo.

El servidor no guarda mensajes ni archivos. Solo coordina y reenvia la informacion entre clientes conectados.

---

# Requisitos

Sistema operativo Linux.

Compilador GCC.

Verificar instalacion:

```bash
gcc --version
```

---

# Archivos relacionados

```text
servidor.c
cliente_pmchat.py
tests/test_pmchat.py
README_SERVIDOR.md
README_CLIENTE.md
```

---

# Compilacion

Desde la carpeta del proyecto:

```bash
gcc servidor.c -o servidor
```

Esto genera el ejecutable:

```text
servidor
```

Para compilar con advertencias estrictas:

```bash
gcc -Wall -Wextra -pedantic servidor.c -o servidor
```

---

# Ejecucion

Iniciar el servidor:

```bash
./servidor
```

Salida esperada:

```text
Servidor escuchando en puerto 5000
```

El servidor queda escuchando conexiones TCP en:

```text
0.0.0.0:5000
```

---

# Protocolo PMChat

El protocolo usa texto UTF-8 para comandos y TCP para transporte.

Formato general:

```text
COMANDO|PARAMETRO1|PARAMETRO2|...\n
```

El separador de campos es:

```text
|
```

El fin de comando es:

```text
\n
```

Los archivos se envian como bytes binarios luego del encabezado `FILE`.

---

# Comandos

## CONNECT

Registra el nombre de usuario de una conexion.

Solicitud:

```text
CONNECT|Meli
```

Respuesta correcta:

```text
OK|Bienvenido
```

Errores posibles:

```text
ERROR|Usuario existente
ERROR|Comando invalido
```

Notas:

* El nombre no puede estar vacio.
* No puede repetirse un usuario conectado.
* El cliente debe ejecutar `CONNECT` antes de usar `LIST`, `MSG` o `FILE`.

---

## LIST

Solicita la lista de usuarios conectados.

Solicitud:

```text
LIST
```

Respuesta:

```text
USERS|Meli,Juan,Ana
```

Si solo hay un usuario:

```text
USERS|Meli
```

Error posible:

```text
ERROR|Comando invalido
```

---

## MSG

Envia un mensaje privado a otro usuario conectado.

Solicitud:

```text
MSG|Juan|Hola Juan
```

Reenvio al destinatario:

```text
MSG|Meli|Hola Juan
```

Errores posibles:

```text
ERROR|Usuario no encontrado
ERROR|Comando invalido
```

Notas:

* El servidor no envia una confirmacion al emisor si el mensaje se reenvio correctamente.
* El cliente grafico muestra el mensaje propio localmente luego de enviarlo.

---

## FILE

Inicia la transferencia de un archivo.

Solicitud:

```text
FILE|Juan|foto.jpg|20480
```

Campos:

```text
Juan    -> destinatario
foto.jpg -> nombre del archivo
20480   -> tamanio en bytes
```

Respuesta del servidor al emisor:

```text
READY
```

Luego el emisor envia exactamente:

```text
20480 bytes binarios
```

El destinatario recibe primero:

```text
FILE|Meli|foto.jpg|20480
```

Luego recibe:

```text
20480 bytes binarios
```

Errores posibles:

```text
ERROR|Usuario no encontrado
ERROR|Archivo no encontrado
ERROR|Comando invalido
```

Notas importantes:

* El tamanio debe ser mayor que cero.
* El servidor reenvia exactamente la cantidad de bytes indicada.
* El contenido del archivo no se interpreta como texto.
* TCP puede entregar el encabezado y parte del archivo juntos; el servidor conserva los bytes sobrantes y los reenvia correctamente.

---

## QUIT

Finaliza la conexion.

Solicitud:

```text
QUIT
```

Respuesta:

```text
BYE
```

Luego el servidor cierra el socket del cliente.

---

# Errores

Mensajes de error utilizados:

```text
ERROR|Usuario existente
ERROR|Usuario no encontrado
ERROR|Archivo no encontrado
ERROR|Comando invalido
ERROR|Servidor lleno
```

---

# Funcionamiento interno

El servidor usa:

* `socket()` para crear el socket TCP.
* `bind()` para asociar el puerto 5000.
* `listen()` para escuchar conexiones.
* `accept()` para aceptar clientes.
* `select()` para atender multiples sockets sin crear hilos.
* `recv()` para recibir datos.
* `send()` para enviar datos.
* `close()` para cerrar sockets.

Cada cliente se guarda en una estructura:

```c
typedef struct {
    int socket;
    char nombre[50];
    estado_t estado;
    char buf[8192];
    int buf_len;
    struct sockaddr_in addr;
} Cliente;
```

El buffer permite acumular datos recibidos por TCP hasta encontrar comandos completos terminados en `\n`.

---

# Pruebas automaticas

Ejecutar:

```bash
python3 -m unittest tests/test_pmchat.py -v
```

Las pruebas verifican:

* Conexion y desconexion.
* Usuarios duplicados.
* Listado de usuarios.
* Mensajes privados.
* Errores de protocolo.
* Transferencia de archivos.
* Archivos grandes.
* Encabezado `FILE` y bytes llegando juntos.

---

# Prueba manual con cliente grafico

Terminal 1:

```bash
gcc servidor.c -o servidor
./servidor
```

Terminal 2:

```bash
python3 cliente_pmchat.py
```

Terminal 3:

```bash
python3 cliente_pmchat.py
```

Conectar un cliente como `Meli` y otro como `Juan`.

---

# Problemas comunes

## El puerto 5000 esta ocupado

Buscar el proceso:

```bash
ss -ltnp sport = :5000
```

Cerrar el servidor anterior antes de ejecutar uno nuevo.

## El cliente no aparece en la lista

Presionar **Actualizar** en el cliente grafico.

## El servidor se cierra al iniciar

Revisar si aparece:

```text
bind: Address already in use
```

Eso significa que ya hay otro proceso usando el puerto.

---

# Autor

Melisa Pacheco

Universidad Nacional de la Patagonia San Juan Bosco  
Facultad de Ingenieria - IF019 Redes y Transmision de Datos
